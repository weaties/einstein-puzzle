"""Imported first by the runnable scripts: if they were started with a Python other than the
project's .venv (e.g. `python3 make_puzzle.py`), restart them under .venv/bin/python, which has the
packages. Nothing is installed; if there is no .venv, this does nothing."""
import os
import sys
from pathlib import Path

_py = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
if (_py.exists() and Path(sys.prefix).resolve() != _py.parent.parent.resolve()
        and not os.environ.get("EINSTEIN_PUZZLE_NO_REEXEC")):
    os.environ["EINSTEIN_PUZZLE_NO_REEXEC"] = "1"   # never loop
    os.execv(str(_py), [str(_py), *sys.argv])
