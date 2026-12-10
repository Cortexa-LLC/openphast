"""No tracked file may carry a real installation's device address.

CLAUDE.md: "No installation-specific data ever goes in this repo -- no device
names, room lists, security-zone maps, network addresses, or credentials." A
subnet/node pair is a network address, and a node number is specific to one
house's bus.

This is not theoretical tidiness. Three places -- two comments in
``src/panja/device_types.h`` and one in ``tests/unit/test_ipx_port.cpp`` --
recorded one installation's real subnet and node for its security panel. The
device type ID (122) is protocol knowledge and belongs here; the address it
answers on does not. The addresses are gone and the value is deliberately not
repeated here: a guard that quotes what it is guarding against, in the one
file exempt from its own sweep, is where a leak goes to survive. That is not
hypothetical -- it is what the first version of this file did.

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

# The banned notation: an s=<digits> n=<digits> pair, with optional spacing
# and an optional comma between the halves.
_ADDRESS_SHORTHAND = re.compile(r"\bs\s*=\s*\d+\s*,?\s*n\s*=\s*\d+")

def _shorthand(subnet: int, node: int, *, spaced: bool = False,
               comma: bool = False) -> str:
    """Build the banned notation without this file containing an instance.

    Subnet and node default to 0 at every call site, which is not a valid bus
    address on any installation -- the protocol and the simulator both require
    1..255 -- so no fixture here can be mistaken for, or collide with, a real
    device. The characters are built from chr() so that even this function's
    source does not match the pattern.
    """
    s, n = chr(115), chr(110)
    sep = ", " if comma else " "
    if spaced:
        return f"{s} = {subnet}{sep}{n} = {node}"
    return f"{s}={subnet}{sep}{n}={node}"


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
        _shorthand(0, 0),
        _shorthand(0, 0, spaced=True),
        f"(type=122, {_shorthand(0, 0)})",
        _shorthand(0, 0, comma=True),
    ])
    def test_the_pattern_catches_the_shapes_it_must(self, sample: str) -> None:
        assert _ADDRESS_SHORTHAND.search(sample), sample

    def test_this_file_holds_no_instance_of_the_notation_it_bans(self) -> None:
        """The reason no exemption is needed, asserted rather than assumed.

        The first version of this file exempted itself from the sweep so it
        could write the banned notation in its fixtures -- and a real address
        survived in it, in the one file nothing checked. The fixtures are now
        assembled by _shorthand() at runtime, so the source contains no match
        and is swept like any other file. If someone writes one literally
        again, this fails and the exemption does not come back.
        """
        source = Path(__file__).read_text(encoding="utf-8")
        hits = [f"line {i}: {line.strip()}"
                for i, line in enumerate(source.splitlines(), 1)
                if _ADDRESS_SHORTHAND.search(line)]
        assert not hits, (
            "this file now contains the notation it bans:\n  "
            + "\n  ".join(hits)
            + "\nAssemble it with _shorthand() instead of writing it out."
        )

    @pytest.mark.parametrize("sample", [
        "subnet 1, node 2",
        "sizeof=1 and n=2 elements",
        "stats=1 nodes=98",
    ])
    def test_the_pattern_does_not_catch_ordinary_prose(self, sample: str) -> None:
        assert not _ADDRESS_SHORTHAND.search(sample), sample
