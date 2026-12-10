"""The MLC load-type table is load-bearing for the PPJ scan.

`_build_mlc_load_type_index` uses the table two ways: membership decides
whether a byte pattern is a real MLC config block at all, and the lookup
supplies the name.  Deleting the table therefore does not degrade the scan,
it raises NameError on the first candidate block -- which is what happened
when the room-name retirement took it out as collateral and no test noticed,
because nothing exercised this path.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import parse_landmark as P  # noqa: E402


def _config_block(name: bytes, load_type: int) -> bytes:
    """A buffer shaped like one MLC config block the scanner recognises."""
    return (
        name + b'\x00'            # printable name, null-terminated
        + b'\x01\x02\x03\x04'     # +0..+4, not inspected
        + b'\x00' * 8             # +4..+12 must be zero: the block signature
        + struct.pack('<I', load_type)
    )


class TestTheTableIsPresent:
    def test_the_three_known_load_types_are_mapped(self):
        assert P._MLC_LOAD_TYPE_NAMES == {6: 'dimmer', 7: 'switch', 8: 'mlv_elv'}


class TestAConfigBlockIsRead:
    def test_a_dimmer_block_yields_its_load_type(self):
        index = P._build_mlc_load_type_index(_config_block(b'Stair Lights', 6))
        assert index[b'Stair Lights'] == 'dimmer'

    def test_each_known_value_is_named(self):
        for value, name in ((6, 'dimmer'), (7, 'switch'), (8, 'mlv_elv')):
            index = P._build_mlc_load_type_index(_config_block(b'Some Load', value))
            assert index[b'Some Load'] == name

    def test_a_value_outside_the_table_is_not_a_config_block(self):
        index = P._build_mlc_load_type_index(_config_block(b'Not A Load', 99))
        assert index == {}


class TestTheDefaultEntryPointSurvivesAConfigBlock:
    """parse_ppj_devices is what `parse_landmark.py <file>` runs, and it calls
    the scanner unconditionally.  Nothing covered it before, so a NameError on
    this path shipped green."""

    def test_parsing_a_buffer_containing_a_config_block_does_not_raise(self):
        # The magic check runs first, so the header is all the structure needed
        # to reach the scanner.
        data = b'\x00' * 8 + P.PPJ_MAGIC + _config_block(b'Stair Lights', 6)
        devices = P.parse_ppj_devices(data)
        assert isinstance(devices, list)
