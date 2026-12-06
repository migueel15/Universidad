"""Digital twin of a heated metal plate.

The plate is a square divided into a grid of cells. HEATERS heaters (two) are
placed on it, each one at a cell of the grid. The twin computes how heat
spreads during STEPS iterations, and reports how far the final temperature
field is from the target temperature.

Do not modify this file. It is the expensive part of the problem and it must
stay identical for every experiment, otherwise results are not comparable.

The only thing that may be changed is STEPS, and only if a run takes too long
or too short on your machine. Write down the value you used in your report,
because every number you report depends on it.
"""

import numpy as np

# ---------------------------------------------------------------------------
# Constants of the twin
# ---------------------------------------------------------------------------

SIDE = 128          # cells per side of the plate
STEPS = 4096        # iterations of the main loop, controls the running time
DIFFUSIVITY = 0.20  # how fast heat spreads, 0 < value < 0.25 for stability
HEATERS = 2         # number of heaters placed on the plate
HEATER_TEMP = 1.0   # temperature held by a heater cell
AMBIENT = 0.0       # temperature held at the border of the plate
TARGET = 0.25       # temperature the whole plate should reach

# ---------------------------------------------------------------------------
# Evaluation counter
# ---------------------------------------------------------------------------

EVALUATIONS = 0


def reset_counter():
    """Set the evaluation counter back to zero."""
    global EVALUATIONS
    EVALUATIONS = 0


def evaluations():
    """Number of times evaluate() has been called since the last reset."""
    return EVALUATIONS


# ---------------------------------------------------------------------------
# The twin
# ---------------------------------------------------------------------------

def simulate(positions):
    """Run the twin and return the final temperature field.

    positions is a sequence of HEATERS pairs (row, column), each value an
    integer between 0 and SIDE - 1.
    """
    field = np.zeros((SIDE, SIDE), dtype=np.float64)
    rows = np.array([int(r) for r, _ in positions])
    cols = np.array([int(c) for _, c in positions])

    for _ in range(STEPS):
        laplacian = (
            field[:-2, 1:-1] + field[2:, 1:-1] +
            field[1:-1, :-2] + field[1:-1, 2:] -
            4.0 * field[1:-1, 1:-1]
        )
        field[1:-1, 1:-1] += DIFFUSIVITY * laplacian
        field[rows, cols] = HEATER_TEMP
        field[0, :] = AMBIENT
        field[-1, :] = AMBIENT
        field[:, 0] = AMBIENT
        field[:, -1] = AMBIENT
    return field


def evaluate(positions):
    """Return the fitness of a heater placement. Higher is better.

    The plate should reach the temperature TARGET everywhere. Fitness is minus
    the root mean squared distance between the temperature of each interior
    cell and that target, so the best possible placement scores zero and any
    cold or overheated region lowers the score. Every call increments the
    evaluation counter.
    """
    global EVALUATIONS
    EVALUATIONS += 1
    field = simulate(positions)
    inner = field[1:-1, 1:-1]
    return -float(np.sqrt(np.mean((inner - TARGET) ** 2)))


def decode(genome):
    """Turn a list of GENOME_LENGTH bits (28) into HEATERS pairs of grid
    coordinates.

    Each coordinate uses BITS bits, so it takes an integer value between 0 and
    SIDE - 1, which is exactly one cell of the plate. The first bit of each
    group is the most significant one.
    """
    values = []
    for start in range(0, len(genome), BITS):
        value = 0
        for bit in genome[start:start + BITS]:
            value = value * 2 + int(bit)
        values.append(value)
    return list(zip(values[0::2], values[1::2]))


# One coordinate must address exactly one cell, so the number of bits follows
# from the size of the plate. Change SIDE and everything else follows.
assert SIDE & (SIDE - 1) == 0, "SIDE must be a power of two"
BITS = SIDE.bit_length() - 1
GENOME_LENGTH = HEATERS * 2 * BITS


def parameters():
    """The identity of this twin. Measurements taken with other values of these
    numbers describe a different plate and cannot be mixed with these ones."""
    return "SIDE=%d STEPS=%d HEATERS=%d TARGET=%s" % (SIDE, STEPS, HEATERS, TARGET)


if __name__ == "__main__":
    import time
    corners = [(SIDE // 4, SIDE // 4), (3 * SIDE // 4, 3 * SIDE // 4)]
    start = time.perf_counter()
    score = evaluate(corners)
    elapsed = time.perf_counter() - start
    print("grid %d x %d, %d steps" % (SIDE, SIDE, STEPS))
    print("fitness of two heaters on the diagonal: %.6f" % score)
    print("one evaluation took %.2f seconds" % elapsed)
    print("evaluations so far: %d" % evaluations())
