"""No tracked file may carry a real installation's device address.

CLAUDE.md: "No installation-specific data ever goes in this repo -- no device
names, room lists, security-zone maps, network addresses, or credentials." A
subnet/node pair is a network address, and a node number is specific to one
house's bus.

This is not theoretical tidiness. Three places described the Apex Destiny 6100
as sitting at ``s=1 n=98``, and that is exactly where it sits in the private
overlay -- two comments in ``src/panja/device_types.h`` and one in
``tests/unit/test_ipx_port.cpp``. The device type ID (122) is protocol
knowledge and belongs here; the address it answers on belongs in the overlay.

The ``s=N n=N`` shorthand is banned outright rather than checked against a
list, because a public test cannot know which addresses are real -- only the
private overlay can, and this suite must pass without it. Banning the notation
is a guard that works from inside the public repo alone.

If a genuine protocol example needs an address, take one from the bundled
fictional installation (``ha_component/panja_bridge/example_device_cache.json``)
and write it in words -- "subnet 1, node 2" -- so it reads as the example data
it is rather than as a record of somebody's house.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# The shorthand as it appeared in the leak: s=1 n=98, with optional spacing.
_ADDRESS_SHORTHAND = re.compile(r"\bs\s*=\s*\d+\s*,?\s*n\s*=\s*\d+")

# Binary and vendor material is not ours to rewrite; the overlay is private and
# is not tracked by this repo anyway.
_SKIP_SUFFIXES = {".pcapng", ".ppj", ".ppd", ".mdb", ".png", ".jpg", ".pdf",
                  ".ico", ".gz", ".zip"}


def _tracked_text_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split("\n")
    files = []
    for name in out:
        if not name.strip():
            continue
        path = REPO_ROOT / name
        if path.suffix.lower() in _SKIP_SUFFIXES or not path.is_file():
            continue
        files.append(path)
    return files


class TestNoDeviceAddressShorthand:
    """The notation that carried the leak must not come back."""

    def test_no_tracked_file_uses_the_address_shorthand(self) -> None:
        offenders = []
        for path in _tracked_text_files():
            if path.name == Path(__file__).name:
                continue  # this file documents the pattern it bans
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                if _ADDRESS_SHORTHAND.search(line):
                    rel = path.relative_to(REPO_ROOT).as_posix()
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
        assert not offenders, (
            "installation device addresses found in tracked files:\n  "
            + "\n  ".join(offenders)
            + "\nThe device type is protocol knowledge and belongs here; the "
              "address it answers on belongs in the private overlay."
        )

    def test_the_sweep_actually_looks_at_the_files_it_should(self) -> None:
        """Guard the guard: a silent empty file list would pass vacuously."""
        files = _tracked_text_files()
        assert len(files) > 50, f"only {len(files)} files swept"
        names = {p.name for p in files}
        assert "device_types.h" in names
        assert "CLAUDE.md" in names

    @pytest.mark.parametrize("sample", [
        "s=1 n=98",
        "s = 1 n = 98",
        "(type=122, s=1 n=98)",
        "s=1, n=98",
    ])
    def test_the_pattern_catches_the_shapes_it_must(self, sample: str) -> None:
        assert _ADDRESS_SHORTHAND.search(sample), sample

    @pytest.mark.parametrize("sample", [
        "subnet 1, node 2",
        "sizeof=1 and n=2 elements",
        "stats=1 nodes=98",
    ])
    def test_the_pattern_does_not_catch_ordinary_prose(self, sample: str) -> None:
        assert not _ADDRESS_SHORTHAND.search(sample), sample
