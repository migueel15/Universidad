# Practice P3, quick start

## Files in this package

- `heat2d.py`, the digital twin. Not modified, except the constant `STEPS` if
  one evaluation is much slower or faster than a second on your machine.
- `initial_solution.py`, the program to complete.
- `samples_backup.csv`, 320 measurements of the twin, already taken.

## Requirements

Python 3.10 or later, and three libraries:

    $ python3 --version
    $ pip install --user numpy scikit-learn scipy

## Running

    $ python3 heat2d.py            # how long one evaluation costs here
    $ python3 initial_solution.py

The first phase calls the twin several hundred times and takes a few minutes.
Start it at the beginning of the session and read the rest of the handout while
it runs.

## The measurements

The program looks for `samples.csv`. If it is not there, it asks the twin for
320 measurements and writes the file, which takes a few minutes and happens
once. If your machine is too slow for that, copy `samples_backup.csv` to
`samples.csv` and the program will use it. The first line of both files records
the twin that measured them, and the program refuses a file measured with other
values of `SIDE`, `STEPS`, `HEATERS` or `TARGET`.

## Three files the program writes

`phase_a.json` with the result of the expensive search, `samples.csv` with the
measurements, and `registry.csv` with one line per surrogate you build. None of
them is submitted. The first two are read back on the following executions, so
the expensive parts are paid once.

## How long it takes

The program prints its own estimate before it starts. On a normal laptop the
first execution is between eight and thirty minutes, and every execution after
that is about three, because the expensive parts are read from disk.
