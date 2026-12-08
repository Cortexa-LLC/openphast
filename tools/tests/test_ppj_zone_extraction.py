"""Tests for AS16 audio-zone extraction from a Landmark .ppj binary.

Zone, contact and relay-channel names are not stored with the device record
they belong to.  They sit in the run of logical objects that *precedes* the
Equipment Room RL8 section header, and ``enrich_ppj_devices`` has to find that
run to name an AS16's zones.

The original implementation located it as "the nearest RL8 header preceding the
AS16".  That is only coincidentally the Equipment Room RL8: once the AS16
object sorts after a *second* RL8 (adding one keypad object to a project was
enough to do it), the nearest-preceding rule selects that second RL8 instead
and scans a region with no zone names in it, returning zero zones while the
names sit untouched earlier in the file.

Silent truncation to an empty list is the dangerous shape of this bug: the
extraction reports success, and a regenerated overlay loses every zone name.
So these tests pin the extraction against both object orders, built here as
synthetic fixtures — no installation data is needed to reproduce it.
"""
from __future__ import annotations

import struct

import parse_landmark as P

# Fourteen zones, deliberately avoiding substrings in _LO_SKIP_PATTERNS
# ('Home ', 'House ', 'Controller', ...) which mark generic placeholders.
ZONE_NAMES = [
    "Front Yard audio zone", "Back Yard audio zone", "Dining audio zone",
    "Kitchen audio zone", "Living Room audio zone", "Office audio zone",
    "Master Bath audio zone", "Master Bed audio zone", "Guest Bed audio zone",
    "Patio audio zone", "Garage audio zone", "Gym audio zone",
    "Study audio zone", "Workshop audio zone",
]
EQUIPMENT_CHANNELS = ["Wine Rope Light", "Stair Rope Light"]
GARAGE_CHANNELS = ["Garage Bay Lights", "Garage Side Door Light"]


def _lenstr(text: str) -> bytes:
    """A Landmark length-prefixed string: u32 length (including NUL), then ASCII."""
    raw = text.encode("ascii") + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def _logical_object(name: str) -> bytes:
    """A logical object record: its name followed by the literal type 'Unknown'."""
    return _lenstr(name) + _lenstr("Unknown")


def _section(dev_type_id: int, num_channels: int, name: str,
             type_code: str, subnet: int, node: int) -> bytes:
    """A section header plus the PHAST device record that follows it."""
    return (
        struct.pack("<II", dev_type_id, num_channels)
        + b"\x00" * 16                      # filler: the record is found by scanning
        + _lenstr(name) + _lenstr(type_code) + _lenstr("PHAST")
        + struct.pack("<II", subnet, node)
    )


def _build_ppj(*, as16_after_second_rl8: bool) -> bytes:
    """Build a .ppj holding two RL8s, an IN7 and an AS16.

    ``as16_after_second_rl8`` places the AS16 section after the second RL8,
    which is the object order that broke nearest-preceding lookup.
    """
    as16 = _section(P._PPJ_DEV_TYPE_AS16, 16, "Equipment Room Audio",
                    "PLB-AS16", 1, 456)
    parts = [b"\x00" * 0x8000]              # section headers are only sought past 0x8000

    # The Equipment Room RL8's logical objects: every audio zone name, plus
    # that RL8's own channel names.
    parts += [_logical_object(z) for z in ZONE_NAMES]
    parts += [_logical_object(c) for c in EQUIPMENT_CHANNELS]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Equipment Room Relays",
                          "PLC-RL8", 1, 24))
    parts.append(_section(P._PPJ_DEV_TYPE_IN7, 7, "Equipment Room Contacts",
                          "PLC-IN7", 1, 56))
    if not as16_after_second_rl8:
        parts.append(as16)

    # A second RL8 elsewhere in the house, with its own channel names.
    parts.append(b"\x00" * 900)             # clear the 600-byte skip past the IN7 record
    parts += [_logical_object(c) for c in GARAGE_CHANNELS]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Garage Relays",
                          "PLC-RL8", 1, 136))
    if as16_after_second_rl8:
        parts.append(as16)

    parts.append(b"\x00" * 64)              # headers are not sought in the last 16 bytes
    return b"".join(parts)


def _enrich(*, as16_after_second_rl8: bool) -> dict[tuple[str, int], dict]:
    devices = [
        {"name": "Equipment Room Relays", "type_code": "PLC-RL8", "subnet": 1, "node": 24},
        {"name": "Equipment Room Contacts", "type_code": "PLC-IN7", "subnet": 1, "node": 56},
        {"name": "Garage Relays", "type_code": "PLC-RL8", "subnet": 1, "node": 136},
        {"name": "Equipment Room Audio", "type_code": "PLB-AS16", "subnet": 1, "node": 456},
    ]
    data = _build_ppj(as16_after_second_rl8=as16_after_second_rl8)
    P.enrich_ppj_devices(devices, data, do_contacts=True, do_zones=True,
                         do_channels=True)
    return {(d["type_code"], d["node"]): d for d in devices}


class TestFixtureShape:
    """The fixture must reproduce the real layout, or the tests prove nothing."""

    def test_both_orders_place_the_sections_as_intended(self):
        for after in (False, True):
            headers = P._ppj_find_section_headers(
                _build_ppj(as16_after_second_rl8=after))
            codes = [tc for _, _, tc in headers]
            expected = (["PLC-RL8", "PLC-IN7", "PLC-RL8", "PLB-AS16"] if after
                        else ["PLC-RL8", "PLC-IN7", "PLB-AS16", "PLC-RL8"])
            assert codes == expected


class TestAs16Zones:
    def test_zones_found_when_as16_precedes_the_second_rl8(self):
        dev = _enrich(as16_after_second_rl8=False)[("PLB-AS16", 456)]
        assert [z["name"] for z in dev["zones"]] == ZONE_NAMES

    def test_zones_found_when_as16_follows_the_second_rl8(self):
        """The regression: this order made the extractor return zero zones."""
        dev = _enrich(as16_after_second_rl8=True)[("PLB-AS16", 456)]
        assert [z["name"] for z in dev["zones"]] == ZONE_NAMES

    def test_zone_indexes_are_one_based_and_contiguous(self):
        dev = _enrich(as16_after_second_rl8=True)[("PLB-AS16", 456)]
        assert [z["index"] for z in dev["zones"]] == list(range(1, len(ZONE_NAMES) + 1))

    def test_zone_room_is_the_name_without_its_suffix(self):
        dev = _enrich(as16_after_second_rl8=True)[("PLB-AS16", 456)]
        rooms = {z["name"]: z["room"] for z in dev["zones"]}
        assert rooms["Front Yard audio zone"] == "Front Yard"
        assert rooms["Living Room audio zone"] == "Living Room"


class TestNeighbouringDevicesUnaffected:
    """The AS16's position must not change what the RL8s and IN7 report."""

    def test_rl8_channels_are_their_own_section_names(self):
        for after in (False, True):
            devs = _enrich(as16_after_second_rl8=after)
            assert [c["name"] for c in devs[("PLC-RL8", 24)]["channels"]] \
                == EQUIPMENT_CHANNELS
            assert [c["name"] for c in devs[("PLC-RL8", 136)]["channels"]] \
                == GARAGE_CHANNELS

    def test_in7_contacts_exclude_zone_names(self):
        for after in (False, True):
            dev = _enrich(as16_after_second_rl8=after)[("PLC-IN7", 56)]
            names = [c["name"] for c in dev["contacts"]]
            assert names == EQUIPMENT_CHANNELS
            assert not any("audio zone" in n for n in names)
