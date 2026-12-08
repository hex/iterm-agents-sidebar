# ABOUTME: Where every measurement file goes: the spike's results folder, made on first use, each file named by a bare name.
# ABOUTME: A name with a folder in it is refused, so no script here reads or writes a measurement outside results/.
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"


def results_path(name):
    if not name or "/" in name or name in (".", ".."):
        raise SystemExit(f"{name!r} is not a bare file name; results go in {RESULTS}")
    RESULTS.mkdir(exist_ok=True)
    return RESULTS / name


def open_new(name):
    """A results file that must not exist yet, so a run never mixes its lines with an earlier run's."""
    return open(results_path(name), "x")
