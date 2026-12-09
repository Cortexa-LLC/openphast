"""The .ppj address field is a bus slot, not a PHAST node address.

Landmark stores where a device sits on the bus -- its hub slot -- and not the
node address the device answers to on the wire.  Those are different numbers,
and the file does not contain the second one: compared against a capture of the
same bus, devices parsed at one slot value resolve to dozens of distinct real
node addresses.  Every bus-hub device of a given kind collapses onto its slot's
number, so the great majority of a project's devices share a single value.

This was documented in a module docstring and in the format notes, and it still
misled two separate pieces of work into treating the pair as an address:

* ``merge_device_cache.build_ppj_lookup`` built a ``(subnet, node) -> device``
  index.  An earlier session found it produced false collisions, stopped using
  the result, and left the function and its call in place -- dead code whose
  only effect was to make an unsound lookup look supported.
* ``enrich_ppj_devices`` indexed sub-device enrichment the same way, with
  last-write-wins, so a device could silently take another's contacts or zones
  the moment two of the same target type landed on one slot.

Documentation did not stop either.  The field is therefore named ``bus_slot``:
a name that cannot be mistaken for an address is the fix that a caveat was not.
"""
from __future__ import annotations

import struct

import merge_device_cache as M
import parse_landmark as P


def _lenstr(text: str) -> bytes:
    raw = text.encode("ascii") + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def _device(name: str, type_code: str, subnet: int, bus_slot: int,
            zone: int = 0) -> bytes:
    return (
        _lenstr(name) + _lenstr(type_code) + _lenstr("PHAST")
        + struct.pack("<II", subnet, bus_slot)
        + struct.pack("<I", 0) + struct.pack("<I", zone)
        + struct.pack("<6I", 0, 0, 0, 0, 0, 0)
    )


def _ppj(*devices: bytes) -> bytes:
    return b"".join([b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
                     *devices, b"\x00" * 64])


class TestTheFieldIsNamedForWhatItIs:

    def test_devices_carry_bus_slot(self):
        devs = P.parse_ppj_devices(_ppj(_device("Alpha Light", "PLL-MLC", 1, 8)))
        assert devs[0]["bus_slot"] == 8

    def test_no_device_carries_a_node_field(self):
        """'node' would read as an address; the file holds no address."""
        devs = P.parse_ppj_devices(_ppj(_device("Alpha Light", "PLL-MLC", 1, 8)))
        assert "node" not in devs[0]


class TestDevicesSharingASlotAreAllKept:
    """The normal case, not an edge case: most of a project shares one slot."""

    def test_both_devices_survive_parsing(self):
        devs = P.parse_ppj_devices(_ppj(
            _device("Alpha Light", "PLL-MLC", 1, 8),
            _device("Bravo Light", "PLL-MLC", 1, 8),
        ))
        assert sorted(d["name"].strip() for d in devs) == ["Alpha Light", "Bravo Light"]

    def test_they_are_distinguished_by_identity_not_by_slot(self):
        devs = P.parse_ppj_devices(_ppj(
            _device("Alpha Light", "PLL-MLC", 1, 8),
            _device("Bravo Light", "PLL-MLC", 1, 8),
        ))
        identities = {(d["name"], d["type_code"], d["subnet"], d["bus_slot"], d["zone"])
                      for d in devs}
        assert len(identities) == 2


class TestEnrichmentIsNotKeyedOnTheSlot:
    """Two devices of one target type on a slot must not displace each other."""

    def test_neither_relay_device_is_dropped(self):
        data = _ppj(
            _device("Alpha Relays", "PLC-RL8", 1, 24),
            _device("Bravo Relays", "PLC-RL8", 1, 24),
        )
        devices = P.parse_ppj_devices(data)
        P.enrich_ppj_devices(devices, data, do_contacts=False, do_zones=False,
                             do_channels=True)
        assert len(devices) == 2
        assert sorted(d["name"].strip() for d in devices) == ["Alpha Relays", "Bravo Relays"]


class TestTheUnsoundLookupIsGone:

    def test_no_address_keyed_ppj_lookup_remains(self):
        """Pinned: it was dead code that made an unsound join look supported."""
        assert not hasattr(M, "build_ppj_lookup")

    def test_the_name_keyed_lookup_is_still_there(self):
        """Name is the only sound join between PPJ data and wire data."""
        assert hasattr(M, "build_ppj_name_lookup")
