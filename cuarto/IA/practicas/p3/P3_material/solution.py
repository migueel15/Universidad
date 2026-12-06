"""Practice P3. Surrogate models for an expensive digital twin.

Fill in the five places marked TODO_1 to TODO_5. Everything else works.
Run it with:   python3 initial_solution.py
"""

import csv
import json
import os
import random
import time
import tracemalloc

import numpy as np
from scipy import stats
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error

import heat2d

# ---------------------------------------------------------------------------
# Constants. Change them only where the handout says so.
# ---------------------------------------------------------------------------

SEED = 42                              # master seed
GENOME_LENGTH = heat2d.GENOME_LENGTH   # 28 bits, 7 per coordinate

TWIN_BUDGET = 128         # evaluations allowed when searching on the twin
TWIN_SEEDS = 3            # independent runs of the expensive experiment
SURROGATE_BUDGET = 2048   # evaluations allowed when searching on a surrogate
STAT_SEEDS = 30           # independent runs of the statistical comparison
STAT_BUDGET = 256         # evaluations allowed to each run of the comparison

PROGRESS = 16             # print a line every this many calls to the twin

POOL = 320                # measurements of the twin available in total
VALIDATION = 64           # last measurements, never used for training
TREE_BUDGETS = [16, 64, 256]          # trees in the forest, the training budget

# Everything below is computed, so that no combination of the constants above
# can produce a silently wrong experiment.

TRAINABLE = POOL - VALIDATION         # measurements that may be trained with
SAMPLE_SIZES = sorted(TRAINABLE // 2 ** k for k in range(4))
POPULATION = min(TWIN_BUDGET, SURROGATE_BUDGET) // 4
CROSSOVER_RATE = 0.9      # probability of recombining two parents
MUTATION_RATE = 1.0 / GENOME_LENGTH   # probability of flipping each bit

SAMPLES = "samples.csv"       # written the first time, reused afterwards
PHASE_A = "phase_a.json"      # written the first time, reused afterwards
REGISTRY = "registry.csv"

# ---------------------------------------------------------------------------
# Search algorithms. Both stop at exactly the same number of evaluations.
# ---------------------------------------------------------------------------


def random_search(fitness_of, budget, rng):
    """Draw random genomes and keep the best one. The honest baseline."""
    best_genome, best_fitness = None, float("-inf")
    for _ in range(budget):
        genome = [rng.randint(0, 1) for _ in range(GENOME_LENGTH)]
        value = fitness_of(genome)
        if value > best_fitness:
            best_genome, best_fitness = genome, value
    return best_genome, best_fitness


def ssga(fitness_of, budget, rng, progress=None):
    """Steady state genetic algorithm.

    One child is produced per step and it replaces the worst individual of the
    population when it is better than or equal to it. Accepting equality is
    what lets the population drift across flat regions of the landscape.
    """
    population = [[rng.randint(0, 1) for _ in range(GENOME_LENGTH)]
                  for _ in range(POPULATION)]
    scores = [fitness_of(genome) for genome in population]
    used = POPULATION

    while used < budget:
        parents = []
        for _ in range(2):
            a, b = rng.randrange(POPULATION), rng.randrange(POPULATION)
            parents.append(population[a] if scores[a] >= scores[b] else population[b])

        child = list(parents[0])
        if rng.random() < CROSSOVER_RATE:
            cut = rng.randrange(1, GENOME_LENGTH)
            child = parents[0][:cut] + parents[1][cut:]
        child = [1 - bit if rng.random() < MUTATION_RATE else bit for bit in child]

        value = fitness_of(child)
        used += 1
        if progress and used % PROGRESS == 0:
            print("   %s: %d of %d evaluations, best so far %.6f"
                  % (progress, used, budget, max(scores)), flush=True)
        worst = min(range(POPULATION), key=lambda i: scores[i])
        if value >= scores[worst]:
            population[worst], scores[worst] = child, value

    best = max(range(POPULATION), key=lambda i: scores[i])
    return population[best], scores[best]


# ---------------------------------------------------------------------------
# The two fitness functions
# ---------------------------------------------------------------------------


def coordinates(genome):
    """The four numbers the twin and the surrogate both work with."""
    return [value for pair in heat2d.decode(genome) for value in pair]


def twin_fitness(genome):
    """Ask the digital twin. Slow: seconds per call."""
    return heat2d.evaluate(heat2d.decode(genome))


def make_surrogate_fitness(model):
    """Ask a trained surrogate. Fast: microseconds per call.

    The surrogate is asked about the placement, not about the bits. The bits
    are how the search writes a solution down; the plate only knows where the
    heaters are.
    """
    def fitness_of(genome):
        row = np.array(coordinates(genome), dtype=float).reshape(1, -1)
        return float(model.predict(row)[0])
    return fitness_of


# ---------------------------------------------------------------------------
# Phase A. What the problem costs without a surrogate
# ---------------------------------------------------------------------------


def phase_a():
    """The expensive experiment. Its result is written to disk after every run,
    so a second execution of the program does not pay for it again and an
    interrupted execution only loses the run it was in the middle of."""
    print("\n=== Phase A. Searching directly on the digital twin ===")
    cache = {}
    if os.path.exists(PHASE_A):
        stored = json.load(open(PHASE_A))
        if stored.get("twin") == heat2d.parameters():
            cache = {int(k): v for k, v in stored["runs"].items()}

    for run in range(TWIN_SEEDS):
        if run in cache:
            row = cache[run]
            print("run %d: best fitness %.6f, %d evaluations, %.1f seconds, read from %s"
                  % (run, row["best"], row["evaluations"], row["seconds"], PHASE_A))
            continue
        rng = random.Random(SEED + run)
        heat2d.reset_counter()
        started = time.perf_counter()
        _, best = ssga(twin_fitness, TWIN_BUDGET, rng, progress="run %d" % run)
        elapsed = time.perf_counter() - started
        cache[run] = {"best": best, "evaluations": heat2d.evaluations(),
                      "seconds": elapsed}
        json.dump({"twin": heat2d.parameters(),
                   "runs": {str(k): v for k, v in cache.items()}},
                  open(PHASE_A, "w"), indent=1)
        print("run %d: best fitness %.6f, %d evaluations, %.1f seconds"
              % (run, best, heat2d.evaluations(), elapsed))

    results = [cache[run]["best"] for run in range(TWIN_SEEDS)]
    print("mean %.6f, range %.6f to %.6f"
          % (sum(results) / len(results), min(results), max(results)))
    return results


# ---------------------------------------------------------------------------
# The measurements, paid once
# ---------------------------------------------------------------------------


def cost_of_one_call():
    """Time one call to the twin. Every cost in the registry rests on this."""
    genome = [0] * GENOME_LENGTH
    started = time.perf_counter()
    twin_fitness(genome)
    seconds = time.perf_counter() - started
    print("one call to the twin costs %.2f seconds on this machine" % seconds)
    return seconds


def load_or_measure(rng, path=SAMPLES):
    """Read the measurements if they exist, otherwise ask the twin for them.

    The file records the twin it was measured with. Measurements of a different
    plate are refused instead of being mixed in silence.
    """
    if os.path.exists(path):
        first = open(path).readline().strip()
        if first != heat2d.parameters():
            raise SystemExit(
                "%s was measured with %s and this twin is %s.\n"
                "Delete %s and run again to measure this plate."
                % (path, first, heat2d.parameters(), path))
        table = np.loadtxt(path, delimiter=",", skiprows=2)
        print("read %d measurements from %s, no calls to the twin needed"
              % (len(table), path))
        return table[:, :-1], table[:, -1], 0.0

    heat2d.reset_counter()
    started = time.perf_counter()
    inputs, targets = [], []
    for index in range(POOL):
        genome = [rng.randint(0, 1) for _ in range(GENOME_LENGTH)]
        inputs.append(coordinates(genome))
        targets.append(twin_fitness(genome))
        if (index + 1) % PROGRESS == 0:
            print("   measuring: %d of %d" % (index + 1, POOL), flush=True)
    elapsed = time.perf_counter() - started
    print("%d measurements took %d calls to the twin and %.1f seconds"
          % (POOL, heat2d.evaluations(), elapsed))
    np.savetxt(path, np.column_stack([inputs, targets]), delimiter=",",
               header=heat2d.parameters() + "\nx1,y1,x2,y2,fitness",
               comments="", fmt="%.6f")
    return np.array(inputs, dtype=float), np.array(targets, dtype=float), elapsed


# ---------------------------------------------------------------------------
# Phase B. Build one surrogate and search on it
# ---------------------------------------------------------------------------


def build_surrogate(inputs, targets, n_samples, n_trees, cost_per_call):
    """Train one surrogate and measure what it cost and what it is worth.

    The validation part is always the same last VALIDATION measurements, so
    the errors of two surrogates can be compared with each other.
    """
    x_train, y_train = inputs[:n_samples], targets[:n_samples]
    x_valid, y_valid = inputs[-VALIDATION:], targets[-VALIDATION:]

    tracemalloc.start()
    started = time.perf_counter()
    model = RandomForestRegressor(n_estimators=n_trees, random_state=SEED)
    model.fit(x_train, y_train)
    training_seconds = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    error = mean_absolute_error(y_valid, model.predict(x_valid))

    return model, {
        "samples": n_samples,
        "trees": n_trees,
        "twin_calls": n_samples,
        "sampling_seconds": n_samples * cost_per_call,
        "training_seconds": training_seconds,
        "build_seconds": n_samples * cost_per_call + training_seconds,
        "peak_mb": peak / 1e6,
        "valid_error": error,
    }


def phase_b(inputs, targets, cost_per_call):
    print("\n=== Phase B. One surrogate, one search ===")
    model, record = build_surrogate(inputs, targets, max(SAMPLE_SIZES),
                                    TREE_BUDGETS[1], cost_per_call)
    print("validation error %.6f, built in %.1f seconds using %.1f MB"
          % (record["valid_error"], record["build_seconds"], record["peak_mb"]))

    started = time.perf_counter()
    genome, promised = ssga(make_surrogate_fitness(model), SURROGATE_BUDGET,
                            random.Random(SEED))
    print("%d evaluations on the surrogate took %.2f seconds"
          % (SURROGATE_BUDGET, time.perf_counter() - started))

    true_value = twin_fitness(genome)
    print("the surrogate promised %.6f, the twin says %.6f, gap %.6f"
          % (promised, true_value, promised - true_value))

    return model


# ---------------------------------------------------------------------------
# Phase C. How good a surrogate needs to be, and what it costs
# ---------------------------------------------------------------------------


def phase_c(inputs, targets, cost_per_call):
    print("\n=== Phase C. Surrogates of different quality ===")
    rows = []
    for n_samples in SAMPLE_SIZES:
        for n_trees in TREE_BUDGETS:
            _, record = build_surrogate(inputs, targets, n_samples, n_trees,
                                        cost_per_call)
            rows.append(record)
            print("%3d samples, %4d trees: error %.6f, built in %.1f s, %.1f MB"
                  % (n_samples, n_trees, record["valid_error"],
                     record["build_seconds"], record["peak_mb"]))
    write_registry(rows)
    return rows


def write_registry(rows):
    """One line per surrogate version. This is a model registry by hand."""
    fields = ["samples", "trees", "twin_calls", "sampling_seconds",
              "training_seconds", "build_seconds", "peak_mb", "valid_error"]
    with open(REGISTRY, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["version"] + fields)
        for index, row in enumerate(rows, start=1):
            values = ["%.4f" % row[f] if isinstance(row[f], float) else row[f]
                      for f in fields]
            writer.writerow(["s%02d" % index] + values)
    print("registry written to %s with %d versions" % (REGISTRY, len(rows)))


# ---------------------------------------------------------------------------
# Phase D. Is the genetic algorithm actually better than chance
# ---------------------------------------------------------------------------


def phase_d(model):
    print("\n=== Phase D. Random search against the genetic algorithm ===")
    print("%d runs of each algorithm, %d evaluations each, same for both"
          % (STAT_SEEDS, STAT_BUDGET))
    fitness_of = make_surrogate_fitness(model)
    random_results, ssga_results = [], []

    for run in range(STAT_SEEDS):
        rng = random.Random(1000 + run)
        _, value = random_search(fitness_of, STAT_BUDGET, rng)
        random_results.append(value)

        rng = random.Random(1000 + run)
        _, value = ssga(fitness_of, STAT_BUDGET, rng)
        ssga_results.append(value)

    for name, values in (("random", random_results), ("ssga", ssga_results)):
        print("%s: mean %.6f, standard deviation %.6f"
              % (name, float(np.mean(values)), float(np.std(values))))

    _, p_random = stats.shapiro(random_results)
    _, p_ssga = stats.shapiro(ssga_results)
    print("random, Shapiro-Wilk p-value %.4f" % p_random)
    print("ssga, Shapiro-Wilk p-value %.4f" % p_ssga)
    if p_random >= 0.05 and p_ssga >= 0.05:
        _, p_value = stats.ttest_ind(random_results, ssga_results,
                                     equal_var=False)
        test_name = "Welch t"
    else:
        _, p_value = stats.mannwhitneyu(random_results, ssga_results)
        test_name = "Mann-Whitney U"
    print("comparison with %s, p-value %.3e" % (test_name, p_value))
    print("below 0.05: %s" % (p_value < 0.05))
    print("below 0.01: %s" % (p_value < 0.01))

    return random_results, ssga_results


# ---------------------------------------------------------------------------


def plan(cost_per_call):
    """Say what the run is about to cost, before it starts costing it."""
    phase_a_seconds = TWIN_SEEDS * TWIN_BUDGET * cost_per_call
    measure_seconds = POOL * cost_per_call
    print("\n=== What this run is about to cost ===")
    print("phase A, %d runs of %d calls to the twin: about %.0f minutes"
          % (TWIN_SEEDS, TWIN_BUDGET, phase_a_seconds / 60))
    print("the measurements, %d calls to the twin: about %.0f minutes"
          % (POOL, measure_seconds / 60))
    print("phases B, C and D, all on surrogates: about 3 minutes")
    print("total the first time: about %.0f minutes"
          % ((phase_a_seconds + measure_seconds) / 60 + 3))
    print("Both expensive parts are written to disk as they finish, so running")
    print("this program a second time reads them back and takes three minutes.")


if __name__ == "__main__":
    np.random.seed(SEED)
    print("twin: %s" % heat2d.parameters())
    print("genome: %d bits, %d per coordinate" % (GENOME_LENGTH, heat2d.BITS))
    print("training sizes: %s, validation: %d, population: %d"
          % (SAMPLE_SIZES, VALIDATION, POPULATION))

    cost_per_call = cost_of_one_call()
    plan(cost_per_call)

    try:
        phase_a()

        print("\n=== The measurements, taken once ===")
        pool_inputs, pool_targets, _ = load_or_measure(random.Random(SEED))

        phase_b(pool_inputs, pool_targets, cost_per_call)
        phase_c(pool_inputs, pool_targets, cost_per_call)

        # sixty searches are affordable only on the cheapest surrogate of all
        cheap, _ = build_surrogate(pool_inputs, pool_targets, max(SAMPLE_SIZES),
                                   TREE_BUDGETS[0], cost_per_call)
        phase_d(cheap)
    except KeyboardInterrupt:
        print("\nStopped by you. This is not an error and nothing is broken.")
        print("What had finished is on disk, %s and %s, and running the program"
              % (PHASE_A, SAMPLES))
        print("again continues from there instead of starting over.")
        raise SystemExit(1)

    print("\nDone. Copy this whole output into execution.txt")
