#!/usr/bin/env python3
"""
tools/deploy.py — sync changed source files to the panja-bridge VM and rebuild.

Usage:
    python3 tools/deploy.py [--host HOST] [--user USER] [--dry-run]

Defaults:
    HOST  192.168.1.100
    USER  user

What it does:
    1. rsyncs src/ and tests/ to ~/HomeControl/ on the remote host
    2. CMake builds the panja-bridge target on the remote host
    3. Optionally runs ctest on the remote host (--test flag)

Requirements:
    - ssh key-based auth to the target host (or SSH agent running)
    - cmake already configured on the remote (cmake -B build done previously)
"""

import argparse
import pathlib
import shlex
import subprocess
import sys

from _project import env_value

# Project root is the parent of the directory containing this script.
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent

REMOTE_DIR = "~/HomeControl"
RSYNC_SOURCES = [
    "src/",
    "tests/",
]
CMAKE_BUILD_CMD = "cd ~/HomeControl && cmake --build build 2>&1"
CTEST_CMD = "cd ~/HomeControl/build && ctest --output-on-failure 2>&1"


def run(cmd: list[str], *, dry_run: bool = False) -> int:
    """Print and optionally execute a shell command. Returns exit code."""
    print(f"  $ {shlex.join(cmd)}")
    if dry_run:
        return 0
    result = subprocess.run(cmd, check=False, cwd=PROJECT_ROOT)
    return result.returncode


def rsync(src: str, host: str, user: str, *, dry_run: bool) -> int:
    """rsync a local source tree to the remote HomeControl directory."""
    dest = f"{user}@{host}:{REMOTE_DIR}/{src}"
    cmd = [
        "rsync", "-avz", "--delete",
        "--exclude=__pycache__",
        "--exclude=*.o", "--exclude=*.a",
        src, dest,
    ]
    return run(cmd, dry_run=dry_run)


def ssh(host: str, user: str, remote_cmd: str, *, dry_run: bool) -> int:
    """Run a command on the remote host via SSH."""
    cmd = ["ssh", f"{user}@{host}", remote_cmd]
    return run(cmd, dry_run=dry_run)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--host",
        default=env_value("PANJA_DEPLOY_HOST"),
        help="Remote hostname/IP (env or .env: PANJA_DEPLOY_HOST)",
    )
    parser.add_argument(
        "--user",
        default=env_value("PANJA_DEPLOY_USER"),
        help="SSH username (env or .env: PANJA_DEPLOY_USER)",
    )
    parser.add_argument("--test", action="store_true",    help="Run ctest after build")
    parser.add_argument("--dry-run", action="store_true", help="Print commands, do not run")
    args = parser.parse_args()

    # No fallback target: this rsyncs a source tree and runs a remote build, so
    # a hardcoded default host/user would deploy to whatever machine happens to
    # answer at that address.  Make the caller say where.
    missing = [
        name
        for name, value in (("--host", args.host), ("--user", args.user))
        if not value
    ]
    if missing:
        print(
            f"error: no deploy target: {', '.join(missing)} not given and "
            "PANJA_DEPLOY_HOST / PANJA_DEPLOY_USER are unset.\n"
            "       Set them in .env (python3 tools/use_project.py <name>) or "
            "pass --host/--user.",
            file=sys.stderr,
        )
        return 2

    print(f"Deploying to {args.user}@{args.host} …")

    # Step 1: rsync source trees
    print("\n[1/2] Syncing source …")
    for src in RSYNC_SOURCES:
        rc = rsync(src, args.host, args.user, dry_run=args.dry_run)
        if rc != 0:
            print(f"ERROR: rsync {src} failed (exit {rc})", file=sys.stderr)
            return rc

    # Step 2: remote cmake build
    print("\n[2/2] Building on remote …")
    rc = ssh(args.host, args.user, CMAKE_BUILD_CMD, dry_run=args.dry_run)
    if rc != 0:
        print(f"ERROR: cmake build failed (exit {rc})", file=sys.stderr)
        return rc

    # Optional step: run tests
    if args.test:
        print("\n[+] Running tests …")
        rc = ssh(args.host, args.user, CTEST_CMD, dry_run=args.dry_run)
        if rc != 0:
            print(f"ERROR: ctest failed (exit {rc})", file=sys.stderr)
            return rc

    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
