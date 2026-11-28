"""Make tools/ importable for its own test suite.

The tools are invoked as ``python3 tools/<name>.py``, which puts ``tools/`` on
sys.path automatically.  Under pytest the rootdir is the repo root instead, so
the same path has to be added here — doing it in conftest keeps the test
modules free of import-order lint suppressions.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
