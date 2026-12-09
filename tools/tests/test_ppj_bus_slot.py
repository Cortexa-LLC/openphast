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


class TestPhastOnlyDevicesJoinTheirRealDevice:
    """Phase 2 of the cache merge: attach sub-device data, never duplicate it.

    IN7 / AS16 / RL8 modules normally appear twice over: once in the wire data
    with their neuron ID and the node address the hardware answers to, and once
    in the project file with their contacts, zones or channels but only a bus
    slot.  Joining those two records on the slot is what produced the damage
    this guards against -- a duplicate entry addressed by a slot, and, when a
    slot happened to equal another device's node, that device being handed the
    module's type and sub-devices.  The join is by name.

    Nothing covered this path before, which is how a NameError in it survived a
    passing suite.
    """

    def _merge(self, monkeypatch):
        import merge_device_cache as mdc
        neuron = {"devices": [
            {"name": "Equipment Room Contact Card", "subnet": 3, "node": 83,
             "neuron_id": "01005B4A1A00", "fw_version": "3.12"},
            {"name": "Alpha Light", "subnet": 1, "node": 56,
             "neuron_id": "01004FD8E200", "fw_version": "3.12"},
        ]}
        ppj_full = {"devices": [
            # Same module, spelled with different spacing, and carrying a bus
            # slot that collides with Alpha Light's real node address.
            {"name": "Equipment  Room Contact Card", "type_code": "PLC-IN7",
             "subnet": 1, "bus_slot": 56,
             "contacts": [{"index": 1, "name": "Door One"}]},
        ]}
        cache, _ = mdc.build_cache(neuron, {"devices": []}, ppj_full)
        return {e["name"]: e for e in cache}

    def test_the_contacts_land_on_the_real_device(self, monkeypatch):
        by_name = self._merge(monkeypatch)
        entry = by_name["Equipment Room Contact Card"]
        assert entry["node"] == 83
        assert entry["neuron_id"] == "01005B4A1A00"
        assert entry["contacts"] == [{"index": 1, "name": "Door One"}]

    def test_no_duplicate_entry_is_created(self, monkeypatch):
        by_name = self._merge(monkeypatch)
        assert len(by_name) == 2

    def test_the_colliding_device_is_left_alone(self, monkeypatch):
        """Alpha Light's node equals the module's slot; it must not be touched."""
        by_name = self._merge(monkeypatch)
        alpha = by_name["Alpha Light"]
        assert alpha["node"] == 56
        assert "contacts" not in alpha
        assert alpha.get("type_code") != "PLC-IN7"
