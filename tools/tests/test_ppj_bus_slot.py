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
        """Survival only: *which* channels land where is not decidable here.

        Two devices of one type on one slot share the enrichment key, so the
        project file gives no way to tell their channels apart -- see the
        comment on the key in ``enrich_ppj_devices``.  The claim under test is
        the one the old slot-keyed index broke: that neither device is
        displaced by the other.  An assertion about channel ownership would
        be asserting a fact the input does not contain.
        """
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

    def test_no_address_keyed_subdev_lookup_remains(self):
        """Its sibling: same unsound key, and keyed on a field now renamed."""
        assert not hasattr(M, "build_ppj_subdev_lookup")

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

    def test_the_join_survives_inserted_spaces_too(self):
        """The squash fallback: the sources disagree on spacing two ways.

        One source writes a module's matrix size closed up and the other
        spaces it out, which collapsing runs of whitespace cannot reconcile.
        """
        import merge_device_cache as mdc
        neuron = {"devices": [
            {"name": "Golf 8x8 Audio Switcher", "subnet": 1, "node": 91,
             "neuron_id": "0100000000A3", "fw_version": "3.12"},
        ]}
        ppj_full = {"devices": [
            {"name": "Golf 8 x 8 Audio Switcher", "type_code": "PLB-AS16",
             "subnet": 1, "bus_slot": 40,
             "zones": [{"index": 1, "name": "Zone One"}]},
        ]}
        cache, _ = mdc.build_cache(neuron, {"devices": []}, ppj_full)
        assert len(cache) == 1
        assert cache[0]["node"] == 91
        assert cache[0]["zones"] == [{"index": 1, "name": "Zone One"}]

    def _merge(self):
        import merge_device_cache as mdc
        neuron = {"devices": [
            {"name": "Hotel Contact Card", "subnet": 3, "node": 83,
             "neuron_id": "0100000000A1", "fw_version": "3.12"},
            {"name": "Alpha Light", "subnet": 1, "node": 56,
             "neuron_id": "0100000000A2", "fw_version": "3.12"},
        ]}
        ppj_full = {"devices": [
            # Same module, spelled with different spacing, and carrying a bus
            # slot that collides with Alpha Light's real node address.
            {"name": "Hotel  Contact Card", "type_code": "PLC-IN7",
             "subnet": 1, "bus_slot": 56,
             "contacts": [{"index": 1, "name": "Door One"}]},
        ]}
        cache, _ = mdc.build_cache(neuron, {"devices": []}, ppj_full)
        return {e["name"]: e for e in cache}

    def test_the_contacts_land_on_the_real_device(self):
        by_name = self._merge()
        entry = by_name["Hotel Contact Card"]
        assert entry["node"] == 83
        assert entry["neuron_id"] == "0100000000A1"
        assert entry["contacts"] == [{"index": 1, "name": "Door One"}]

    def test_no_duplicate_entry_is_created(self):
        by_name = self._merge()
        assert len(by_name) == 2

    def test_the_colliding_device_is_left_alone(self):
        """Alpha Light's node equals the module's slot; it must not be touched."""
        by_name = self._merge()
        alpha = by_name["Alpha Light"]
        assert alpha["node"] == 56
        assert "contacts" not in alpha
        assert alpha.get("type_code") != "PLC-IN7"


class TestAnUnmatchedModuleOnlyGetsTheSlotWhenNothingElseClaimsIt:
    """The guard that decides whether a bus slot may be published as "node".

    A module absent from the wire data has no known address anywhere, so the
    slot is the only number on offer.  Publishing it is safe exactly when no
    other device resolves at that address, because every consumer indexes the
    cache by ``(subnet, node)`` and the last entry loaded wins.  Two ways for
    something else to claim it, and both end with no ``node`` written:
    a phase-1 device already answers there, or a second module absent from the
    wire data sits on the same slot.
    """

    _FOXTROT = {"name": "Foxtrot Light", "subnet": 1, "node": 24,
                "neuron_id": "0100000000F1", "fw_version": "3.12"}

    @staticmethod
    def _relay(name: str, bus_slot: int) -> dict:
        return {"name": name, "type_code": "PLC-RL8", "subnet": 1,
                "bus_slot": bus_slot,
                "channels": [{"index": 1, "name": name + " One"}]}

    def _merge(self, wire: list[dict], modules: list[dict]) -> dict:
        import merge_device_cache as mdc
        cache, _ = mdc.build_cache({"devices": wire}, {"devices": []},
                                   {"devices": modules})
        return {e["name"]: e for e in cache}

    # ── a free slot is publishable ────────────────────────────────────────
    def test_a_slot_nothing_claims_is_published_as_node(self):
        """The control: the guard must not simply withhold every address."""
        by_name = self._merge([self._FOXTROT],
                              [self._relay("Charlie Relays", 56)])
        assert by_name["Charlie Relays"]["node"] == 56

    # ── claimed by a phase-1 wire address ─────────────────────────────────
    def test_a_slot_equal_to_a_wire_node_is_not_published(self):
        by_name = self._merge([self._FOXTROT],
                              [self._relay("Charlie Relays", 24)])
        entry = by_name["Charlie Relays"]
        assert "node" not in entry
        assert entry["bus_slot"] == 24

    def test_the_wire_device_keeps_its_own_entry_intact(self):
        by_name = self._merge([self._FOXTROT],
                              [self._relay("Charlie Relays", 24)])
        foxtrot = by_name["Foxtrot Light"]
        assert foxtrot["node"] == 24
        assert "channels" not in foxtrot
        assert foxtrot.get("type_code") != "PLC-RL8"

    def test_the_wire_collision_is_reported(self, capsys):
        self._merge([self._FOXTROT], [self._relay("Charlie Relays", 24)])
        out = capsys.readouterr().out
        assert "WARNING" in out
        assert "Charlie Relays" in out

    # ── claimed by a second module absent from the wire data ──────────────
    def test_two_modules_sharing_a_slot_get_no_node_either(self):
        """Writing it to both would have them resolve to one another."""
        by_name = self._merge(
            [self._FOXTROT],
            [self._relay("Charlie Relays", 56),
             self._relay("Delta Relays", 56)],
        )
        assert sorted(by_name) == ["Charlie Relays", "Delta Relays",
                                   "Foxtrot Light"]
        assert "node" not in by_name["Charlie Relays"]
        assert "node" not in by_name["Delta Relays"]

    def test_both_shared_slot_modules_keep_their_own_channels(self):
        by_name = self._merge(
            [self._FOXTROT],
            [self._relay("Charlie Relays", 56),
             self._relay("Delta Relays", 56)],
        )
        assert by_name["Charlie Relays"]["channels"][0]["name"] == "Charlie Relays One"
        assert by_name["Delta Relays"]["channels"][0]["name"] == "Delta Relays One"

    def test_both_shared_slot_modules_are_reported(self, capsys):
        """Not just the loser: neither one owns the slot."""
        self._merge(
            [self._FOXTROT],
            [self._relay("Charlie Relays", 56),
             self._relay("Delta Relays", 56)],
        )
        out = capsys.readouterr().out
        assert out.count("WARNING") == 2
        assert "Charlie Relays" in out
        assert "Delta Relays" in out


class TestTwoProjectRecordsClaimingOneDeviceAreRefused:
    """The name join had the silent half of a guard the slot join has.

    Phase 2 matches a project record to a wire device by name.  When two
    records matched the SAME device the second simply overwrote the first's
    type_code and sub-devices and said nothing -- while the slot path, for the
    same class of collision, publishes for neither and reports both.

    Which record is right is not a question the inputs answer, and the squashed
    fallback join can over-match, so the honest reading of two claims is that
    neither is trustworthy.  Counting claims up front keeps that
    order-independent: the answer cannot depend on which record the parser
    happened to emit first.
    """

    def _merge(self):
        neuron = {"devices": [
            {"name": "Tango Module", "subnet": 1, "node": 9,
             "neuron_id": "0100000000C1", "fw_version": "3.12"},
            {"name": "Victor Module", "subnet": 1, "node": 11,
             "neuron_id": "0100000000C2", "fw_version": "3.12"},
        ]}
        ppj_full = {"devices": [
            {"name": "Tango Module", "type_code": "PLC-IN7", "subnet": 1,
             "bus_slot": 16, "contacts": [{"index": 1, "name": "Alpha"}]},
            # Same device by the whitespace-insensitive join.
            {"name": "Tango  Module", "type_code": "PLC-RL8", "subnet": 1,
             "bus_slot": 24, "channels": [{"index": 1, "name": "Bravo"}]},
            # A single, unambiguous claim: the control.
            {"name": "Victor Module", "type_code": "PLC-RL8", "subnet": 1,
             "bus_slot": 32, "channels": [{"index": 1, "name": "Charlie"}]},
        ]}
        cache, _ = M.build_cache(neuron, {"devices": []}, ppj_full)
        return {e["name"]: e for e in cache}

    def test_a_doubly_claimed_device_gets_neither_record(self):
        by_name = self._merge()
        entry = by_name["Tango Module"]
        assert "contacts" not in entry
        assert "channels" not in entry
        assert not entry.get("type_code")

    def test_the_doubly_claimed_device_keeps_its_wire_identity(self):
        """Refusing the project data must not damage what phase 1 established."""
        by_name = self._merge()
        entry = by_name["Tango Module"]
        assert entry["node"] == 9
        assert entry["neuron_id"] == "0100000000C1"

    def test_a_singly_claimed_device_is_unaffected(self):
        by_name = self._merge()
        entry = by_name["Victor Module"]
        assert entry["type_code"] == "PLC-RL8"
        assert entry["channels"] == [{"index": 1, "name": "Charlie"}]

    def test_both_claimants_are_reported(self, capsys):
        self._merge()
        out = capsys.readouterr().out
        assert "Tango Module" in out
        assert "PLC-IN7" in out and "PLC-RL8" in out
