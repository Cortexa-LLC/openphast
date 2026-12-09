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

# Fourteen zones named from the phonetic alphabet: unmistakably synthetic, so
# they cannot be mistaken for -- or collide with -- any real installation's room
# list.  The names only have to satisfy _is_zone_name and avoid
# _LO_SKIP_PATTERNS ('Home ', 'House ', 'Controller', ...), which mark generic
# placeholders.
ZONE_NAMES = [
    "Alpha audio zone", "Bravo audio zone", "Charlie audio zone",
    "Delta audio zone", "Echo audio zone", "Foxtrot audio zone",
    "Golf audio zone", "Hotel audio zone", "India audio zone",
    "Juliet audio zone", "Kilo audio zone", "Lima audio zone",
    "Mike audio zone", "November audio zone",
]
EQUIPMENT_CHANNELS = ["Relay One", "Relay Two"]
GARAGE_CHANNELS = ["Relay Three", "Relay Four"]

# The objects Landmark writes after a load to name the cards that serve it.
EQUIPMENT_RELAY_OWNER = "Equipment Room Relay Controller"
EQUIPMENT_CONTACT_OWNER = "Equipment Room Contact Switch"
GARAGE_RELAY_OWNER = "Garage Relay Controller"


def _lenstr(text: str) -> bytes:
    """A Landmark length-prefixed string: u32 length (including NUL), then ASCII."""
    raw = text.encode("ascii") + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def _logical_object(name: str, *owners: str) -> bytes:
    """A logical object record: its name followed by the literal type 'Unknown'.

    *owners* are the card objects Landmark writes after a load to say which
    cards serve it.  A fixture that omits them describes a file that cannot
    occur: with no owner, nothing in the format says the load belongs to any
    card.
    """
    out = _lenstr(name) + _lenstr("Unknown")
    for owner in owners:
        out += _lenstr(owner) + _lenstr("Unknown")
    return out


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
    parts += [_logical_object(c, EQUIPMENT_RELAY_OWNER, EQUIPMENT_CONTACT_OWNER)
              for c in EQUIPMENT_CHANNELS]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Equipment Room Relays",
                          "PLC-RL8", 1, 24))
    parts.append(_section(P._PPJ_DEV_TYPE_IN7, 7, "Equipment Room Contacts",
                          "PLC-IN7", 1, 56))
    if not as16_after_second_rl8:
        parts.append(as16)

    # A second RL8 elsewhere in the house, with its own channel names.
    parts.append(b"\x00" * 900)             # clear the 600-byte skip past the IN7 record
    parts += [_logical_object(c, GARAGE_RELAY_OWNER) for c in GARAGE_CHANNELS]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Garage Relays",
                          "PLC-RL8", 1, 136))
    if as16_after_second_rl8:
        parts.append(as16)

    parts.append(b"\x00" * 64)              # headers are not sought in the last 16 bytes
    return b"".join(parts)


def _enrich(*, as16_after_second_rl8: bool) -> dict[tuple[str, int], dict]:
    devices = [
        {"name": "Equipment Room Relays", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 24},
        {"name": "Equipment Room Contacts", "type_code": "PLC-IN7", "subnet": 1, "bus_slot": 56},
        {"name": "Garage Relays", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 136},
        {"name": "Equipment Room Audio", "type_code": "PLB-AS16", "subnet": 1, "bus_slot": 456},
    ]
    data = _build_ppj(as16_after_second_rl8=as16_after_second_rl8)
    P.enrich_ppj_devices(devices, data, do_contacts=True, do_zones=True,
                         do_channels=True)
    return {(d["type_code"], d["bus_slot"]): d for d in devices}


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
        assert rooms["Alpha audio zone"] == "Alpha"
        assert rooms["November audio zone"] == "November"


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


# ---------------------------------------------------------------------------
# Selecting the right section when more than one looks like a candidate.
#
# Identifying the zone section by content rather than position raises the cost
# of a false positive: "zone" is overloaded across PHAST (MLC dimmer channels
# carry a zone_id), and a relay channel called "Pool Zone" or "HVAC Zone 1" is
# entirely plausible.  Adopting such a section wholesale would assign the WRONG
# zone list to the AS16 -- a worse failure than the empty list this fix was
# written for, and a silent one.
# ---------------------------------------------------------------------------

DECOY_CHANNEL = "Pool Zone"


def _build_ppj_with_decoy(*, zone_names: list[str] = ZONE_NAMES,
                          include_decoy: bool = True) -> bytes:
    """A .ppj whose FIRST RL8 section holds one zone-ish relay channel name.

    The real audio zones sit in the second (Equipment Room) RL8 section, so a
    rule that takes the first section containing any match picks the decoy.
    """
    parts = [b"\x00" * 0x8000]

    # Decoy first: ordinary relay channels, one of which merely reads as a zone.
    garage = GARAGE_CHANNELS + ([DECOY_CHANNEL] if include_decoy else [])
    parts += [_logical_object(c) for c in garage]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Garage Relays",
                          "PLC-RL8", 1, 136))

    # The real Equipment Room section, further along in the file.
    parts.append(b"\x00" * 900)
    parts += [_logical_object(z) for z in zone_names]
    parts += [_logical_object(c, EQUIPMENT_RELAY_OWNER, EQUIPMENT_CONTACT_OWNER)
              for c in EQUIPMENT_CHANNELS]
    parts.append(_section(P._PPJ_DEV_TYPE_RL8, 8, "Equipment Room Relays",
                          "PLC-RL8", 1, 24))
    parts.append(_section(P._PPJ_DEV_TYPE_AS16, 16, "Equipment Room Audio",
                          "PLB-AS16", 1, 456))
    parts.append(b"\x00" * 64)
    return b"".join(parts)


def _enrich_decoy(*, zone_names: list[str] = ZONE_NAMES,
                  include_decoy: bool = True
                  ) -> dict[tuple[str, int], dict]:
    devices = [
        {"name": "Garage Relays", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 136},
        {"name": "Equipment Room Relays", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 24},
        {"name": "Equipment Room Audio", "type_code": "PLB-AS16", "subnet": 1, "bus_slot": 456},
    ]
    data = _build_ppj_with_decoy(zone_names=zone_names,
                                 include_decoy=include_decoy)
    P.enrich_ppj_devices(devices, data, do_contacts=True, do_zones=True,
                         do_channels=True)
    return {(d["type_code"], d["bus_slot"]): d for d in devices}


class TestDecoySectionIsNotAdopted:
    """A lone zone-ish relay name must not win over the real zone section."""

    def test_fixture_puts_the_decoy_section_first(self):
        data = _build_ppj_with_decoy()
        headers = [tc for _, _, tc in P._ppj_find_section_headers(data)]
        assert headers == ["PLC-RL8", "PLC-RL8", "PLB-AS16"]

    def test_real_zones_win_over_a_single_decoy_match(self):
        as16 = _enrich_decoy()[("PLB-AS16", 456)]
        assert [z["name"] for z in as16["zones"]] == ZONE_NAMES

    def test_the_decoy_name_is_never_offered_as_a_zone(self):
        as16 = _enrich_decoy()[("PLB-AS16", 456)]
        assert DECOY_CHANNEL not in [z["name"] for z in as16["zones"]]

    def test_known_limitation_a_zone_like_relay_name_is_read_as_a_zone(self):
        """Within a section the zone/other split is purely name-based.

        So a relay channel genuinely named "Pool Zone" is dropped from its own
        RL8's channel list.  Distinguishing it would need more than the name,
        and this fix is about choosing the right *section*, not re-classifying
        names inside one.  Pinned so the limitation is visible rather than
        discovered later in a regenerated overlay.
        """
        rl8 = _enrich_decoy()[("PLC-RL8", 136)]
        assert DECOY_CHANNEL not in [c["name"] for c in rl8["channels"]]

    def test_the_equipment_card_keeps_the_channels_it_owns(self):
        """The decoy section sits FIRST, so it is served first.

        Only the Equipment Room channels carry an owner object here, so they
        are the only group the file offers.  Handing groups out in header order
        gave that group to the decoy card -- the first RL8 -- and left the card
        that actually owns it empty, and this class asserted nothing about
        either card's list, so the swap went unnoticed.
        """
        devs = _enrich_decoy()
        assert [c["name"] for c in devs[("PLC-RL8", 24)]["channels"]] \
            == EQUIPMENT_CHANNELS
        assert not devs[("PLC-RL8", 136)]["channels"]


class TestEmptyResultIsReported:
    """Silent success with no zones is the shape this fix exists to remove."""

    def test_a_warning_names_the_device_when_no_section_matches(self, capsys):
        # Nothing anywhere satisfies _is_zone_name, so no section can match.
        _enrich_decoy(zone_names=["Hall Sconces", "Porch Lantern"],
                      include_decoy=False)
        err = capsys.readouterr().err
        assert "AS16" in err
        assert "456" in err
        assert "zones left empty" in err

    def test_a_warning_fires_when_the_match_rests_on_one_name(self, capsys):
        # Only the decoy matches, so the section is chosen on a single hit --
        # exactly the false positive worth flagging rather than adopting mutely.
        _enrich_decoy(zone_names=["Hall Sconces", "Porch Lantern"])
        err = capsys.readouterr().err
        assert "only ONE zone-like name" in err

    def test_no_warning_when_zones_are_found(self, capsys):
        _enrich_decoy()
        assert "no zone names" not in capsys.readouterr().err.lower()
