#!/usr/bin/env python3
"""Create the local Python environment for running the test suites.

There are two independent Python environments in this repo, deliberately:

    tools/requirements-dev.txt         pytest only — tools/ must stay runnable
                                       without Home Assistant installed
    ha_component/requirements-dev.txt  pytest-homeassistant-custom-component,
                                       which pulls in Home Assistant itself

Home Assistant does not support Windows, so the component suite cannot be
installed on every host.  This script installs what it can, reports what it
could not, and never pretends a suite is runnable when it is not.

Usage:
    python3 tools/setup_dev.py             # create .venv and install both
    python3 tools/setup_dev.py --tools-only
    python3 tools/setup_dev.py --check     # report status, install nothing
"""
from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from pathlib import Path

from _project import ENV_FILE_NAME, overlay_candidates, project_dir, repo_root

VENV_DIR = ".venv"
TOOLS_REQS = Path("tools") / "requirements-dev.txt"
HA_REQS = Path("ha_component") / "requirements-dev.txt"


def venv_python(root: Path) -> Path:
    """Path to the interpreter inside the local virtualenv."""
    if platform.system() == "Windows":
        return root / VENV_DIR / "Scripts" / "python.exe"
    return root / VENV_DIR / "bin" / "python"


def run(cmd: list[str]) -> int:
    print(f"  $ {' '.join(cmd)}")
    return subprocess.call(cmd)


def ensure_venv(root: Path) -> Path:
    python = venv_python(root)
    if python.exists():
        print(f"virtualenv already present: {root / VENV_DIR}")
        return python
    print(f"Creating virtualenv at {root / VENV_DIR}")
    if run([sys.executable, "-m", "venv", str(root / VENV_DIR)]) != 0:
        sys.exit("error: could not create the virtualenv")
    return python


def install(python: Path, reqs: Path, root: Path) -> bool:
    path = root / reqs
    if not path.is_file():
        print(f"  skipped: {reqs} not found")
        return False
    print(f"Installing {reqs}")
    return run([str(python), "-m", "pip", "install", "--quiet", "-r", str(path)]) == 0


def report_config(root: Path) -> None:
    """Print how the overlay and environment currently resolve."""
    print("\nConfiguration")
    env_file = root / ENV_FILE_NAME
    print(f"  {ENV_FILE_NAME}: {'present' if env_file.exists() else 'absent'}")

    candidates = overlay_candidates(root)
    names = ", ".join(p.name for p in candidates) or "none cloned"
    print(f"  overlays under projects/: {names}")

    resolved = project_dir(root)
    if resolved is None:
        print("  active overlay: none — example data will be used")
        if len(candidates) > 1:
            print("    (ambiguous; select one with tools/use_project.py <name>)")
    else:
        exists = "" if resolved.is_dir() else "  [MISSING]"
        print(f"  active overlay: {resolved}{exists}")

    print("\nThe test suites never read a real overlay: ha_component/tests")
    print("pins PANJA_PROJECT_DIR, and the tools tests build their own fixtures.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--tools-only", action="store_true",
                        help="skip the Home Assistant component requirements")
    parser.add_argument("--check", action="store_true",
                        help="report status without creating or installing anything")
    args = parser.parse_args()

    root = repo_root()

    if args.check:
        python = venv_python(root)
        print(f"virtualenv: {'present' if python.exists() else 'absent'} ({root / VENV_DIR})")
        report_config(root)
        return 0

    python = ensure_venv(root)
    tools_ok = install(python, TOOLS_REQS, root)

    ha_ok = False
    if args.tools_only:
        print("Skipping Home Assistant requirements (--tools-only)")
    else:
        ha_ok = install(python, HA_REQS, root)
        if not ha_ok:
            print(
                "\nNOTE: the Home Assistant test requirements did not install.\n"
                "      Home Assistant does not support Windows, and needs a\n"
                "      Python version it has pins for. The tools suite is\n"
                "      unaffected; CI runs the component suite on Linux.",
                file=sys.stderr,
            )

    report_config(root)

    rel = venv_python(root).relative_to(root)
    print("\nRun the suites with:")
    if tools_ok:
        print(f"  {rel} -m pytest tools/tests")
    if ha_ok:
        print(f"  cd ha_component && ../{rel} -m pytest")

    return 0 if tools_ok else 1


if __name__ == "__main__":
    sys.exit(main())
