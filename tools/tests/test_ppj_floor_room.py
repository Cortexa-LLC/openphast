"""Tests for floor/room extraction from a Landmark .ppj binary.

Until now a device's room was *guessed* from its name with ``guess_room`` --
a longest-prefix match against a list of known room names.  The Landmark
project file actually records the assignment, and the guess disagrees with it
for roughly a fifth of a real installation's devices: fixtures whose names
carry no room prefix at all, lights named for what they illuminate rather than
where they are, and devices deliberately filed under a different room than
their name suggests.  Those cases are not fixable by extending the prefix
list, because the information is simply not in the name.

The structures involved:

* A **floor** is a name immediately followed by its floorplan ``.bmp`` path.
  Floors are numbered by file order, 1-based.
* A **room** record carries ``room_index``, ``floor_index`` and a ``tag`` in
  the three u32 fields *preceding* its name.
* A **device** record carries its floor index and room index 32 and 36 bytes
  past the end of its ``PHAST`` brand string.

``tag`` is the trap, and the regression this file exists to pin.  It takes the
value 2 for some rooms and 0 for others, and reading it as a room marker in its
own right -- "rooms are the records with tag == 2" -- silently yields only a
*subset* of the rooms: on a real project, just those rooms that have an audio
zone.  Every device in the remaining rooms then resolves to no room at all,
which looks like a device-side failure and is not.  Rooms are the records whose tag is 0 *or* 2.

All names here are synthetic (phonetic alphabet), so no installation data is
needed to reproduce any of it.
"""
from __future__ import annotations

import struct

import parse_landmark as P

FLOOR_NAMES = ["Tango", "Victor"]
# Tango's rooms deliberately mix the two tag values, so a tag == 2 rule fails.
TANGO_ROOMS = [(1, "Whiskey", 2), (2, "Xray", 0)]
VICTOR_ROOMS = [(1, "Yankee", 0), (2, "Zulu", 2)]


def _lenstr(text: str) -> bytes:
    raw = text.encode("ascii") + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def _floor(name: str) -> bytes:
    """A floor: its name, then its floorplan path."""
    return _lenstr(name) + _lenstr(f"Plans/{name}.bmp")


def _room(room_index: int, floor_index: int, name: str, tag: int = 0) -> bytes:
    """A room record: room index, floor index and tag, then the room name."""
    return struct.pack("<III", room_index, floor_index, tag) + _lenstr(name)


def _device(name: str, type_code: str, subnet: int, node: int,
            floor_index: int, room_index: int, zone: int = 0) -> bytes:
    """A PHAST device record carrying its floor and room assignment.

    *zone* is the channel within the device, 12 bytes past the address pair --
    part of a record's identity, because one physical device can carry several
    independently assigned channels.
    """
    return (
        _lenstr(name) + _lenstr(type_code) + _lenstr("PHAST")
        + struct.pack("<II", subnet, node)
        + struct.pack("<I", 0) + struct.pack("<I", zone)
        + struct.pack("<4I", 0, 0, 0, 0)
        + struct.pack("<II", floor_index, room_index)
    )


def _build_ppj() -> bytes:
    parts = [b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000]

    parts.append(_floor(FLOOR_NAMES[0]))
    for idx, name, tag in TANGO_ROOMS:
        parts.append(_room(idx, 1, name, tag))

    # Decoys that a looser rule would adopt as rooms, each rejected for a
    # different reason: a tag outside {0, 2}, a room index far out of range,
    # a name that is punctuation, and a floor index that names no floor.
    parts.append(_room(1, 1, "%name%", tag=1))
    parts.append(_room(71, 1, "VOLUME", tag=0))
    parts.append(_room(3, 1, "(", tag=0))
    parts.append(_room(4, 97, "Nowhere", tag=0))

    parts.append(_floor(FLOOR_NAMES[1]))
    for idx, name, tag in VICTOR_ROOMS:
        parts.append(_room(idx, 2, name, tag))

    parts.append(_device("Whiskey Cans", "PLL-MLC", 1, 11, 1, 1))
    # Named for one room, recorded in another: the record must win.
    parts.append(_device("Yankee Lamp", "PLL-MLC", 1, 12, 1, 2))
    parts.append(_device("Zulu Sconce", "PLL-MLC", 1, 13, 2, 2))
    # No room prefix in the name at all -- unguessable, but recorded.
    parts.append(_device("Sierra Fixture", "PLL-MLC", 1, 14, 2, 1))
    # Points at a room index that does not exist.
    parts.append(_device("Orphan Light", "PLL-MLC", 1, 15, 1, 9))

    parts.append(b"\x00" * 64)
    return b"".join(parts)


def _located() -> dict[str, dict]:
    data = _build_ppj()
    devices = P.parse_ppj_devices(data)
    P.enrich_ppj_locations(devices, data)
    return {d["name"]: d for d in devices}


class TestFloors:

    def test_floors_are_read_in_file_order(self):
        assert P.parse_ppj_floors(_build_ppj()) == FLOOR_NAMES

    def test_a_floorplan_path_is_not_itself_a_floor(self):
        assert not any(f.lower().endswith(".bmp")
                       for f in P.parse_ppj_floors(_build_ppj()))


class TestRooms:

    def test_every_room_is_found_on_every_floor(self):
        rooms = P.parse_ppj_rooms(_build_ppj(), len(FLOOR_NAMES))
        assert rooms == {
            (1, 1): "Whiskey", (1, 2): "Xray",
            (2, 1): "Yankee", (2, 2): "Zulu",
        }

    def test_rooms_tagged_zero_are_not_dropped(self):
        """The regression: a tag == 2 rule silently returns only a subset."""
        rooms = P.parse_ppj_rooms(_build_ppj(), len(FLOOR_NAMES))
        tagged_zero = {(1, 2): "Xray", (2, 1): "Yankee"}
        assert tagged_zero.items() <= rooms.items()

    def test_decoy_records_are_not_adopted_as_rooms(self):
        names = set(P.parse_ppj_rooms(_build_ppj(), len(FLOOR_NAMES)).values())
        assert names.isdisjoint({"%name%", "VOLUME", "(", "Nowhere"})

    def test_room_indexes_are_one_based_and_contiguous_per_floor(self):
        rooms = P.parse_ppj_rooms(_build_ppj(), len(FLOOR_NAMES))
        for floor in (1, 2):
            found = sorted(r for f, r in rooms if f == floor)
            assert found == list(range(1, len(found) + 1))


class TestDeviceLocations:

    def test_device_resolves_to_its_floor_and_room(self):
        d = _located()["Whiskey Cans"]
        assert (d["floor"], d["room"]) == ("Tango", "Whiskey")

    def test_the_record_wins_over_the_name(self):
        """'Yankee Lamp' is recorded in Xray; the name must not override it."""
        d = _located()["Yankee Lamp"]
        assert (d["floor"], d["room"]) == ("Tango", "Xray")

    def test_a_device_with_no_room_prefix_still_gets_its_room(self):
        d = _located()["Sierra Fixture"]
        assert (d["floor"], d["room"]) == ("Victor", "Yankee")

    def test_room_index_on_the_right_floor(self):
        d = _located()["Zulu Sconce"]
        assert (d["floor"], d["room"]) == ("Victor", "Zulu")

    def test_an_unresolvable_room_is_left_unset_rather_than_guessed(self):
        """A stale name-derived guess must not survive as the device's room."""
        data = _build_ppj()
        devices = P.parse_ppj_devices(data)
        for device in devices:
            device["room"] = "Guessed Room"
        P.enrich_ppj_locations(devices, data)
        d = {x["name"]: x for x in devices}["Orphan Light"]
        assert d["floor"] == "Tango"
        assert d["room"] is None


class TestTheRecordWinsOutright:

    def test_a_device_the_file_does_not_place_is_left_unplaced(self):
        """There is no second source to fall back to, and that is the point.

        This replaces a test that pinned the name-based guess being kept
        alongside the record under 'room_guess'. The guess is retired: a
        device the project file places in no room now has no room, rather
        than one inferred from what its name happens to contain.
        """
        data = _build_ppj()
        devices = P.parse_ppj_devices(data)
        P.enrich_ppj_locations(devices, data)
        by_name = {d["name"]: d for d in devices}
        assert by_name["Orphan Light"]["room"] is None
        assert "room_guess" not in by_name["Orphan Light"]
        assert by_name["Yankee Lamp"]["room"] == "Xray"


class TestKnownLimitation:
    """A record that satisfies every field a room record satisfies is adopted.

    The four numeric fields plus a name that reads like a room name are all
    that distinguishes a room here.  A non-room record that happens to match on
    all of them is indistinguishable, and a real project contains one: a single
    extra entry on the equipment floor.  It is harmless in practice -- no
    device refers to it, because device records carry their own room index and
    none points at it -- but the room table is one entry longer than the
    project's own floor plan shows, so a caller that enumerates rooms (rather
    than looking them up by index) will see it.  Pinned here so the behaviour
    is a documented limit rather than a surprise.
    """

    def test_a_non_room_record_matching_every_field_is_adopted(self):
        parts = [b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
                 _floor("Tango"), _room(1, 1, "Whiskey", 0),
                 _room(2, 1, "Not A Room", 0), b"\x00" * 64]
        rooms = P.parse_ppj_rooms(b"".join(parts), 1)
        assert rooms[(1, 2)] == "Not A Room"

    def test_such_a_record_still_captures_no_device(self):
        """The limitation stays contained: devices resolve by their own index."""
        data = _build_ppj()
        devices = P.parse_ppj_devices(data)
        P.enrich_ppj_locations(devices, data)
        orphan = {d["name"]: d for d in devices}["Orphan Light"]
        assert orphan["room"] is None


class TestTheOriginalLenstrReaderIsNotShadowed:
    """The floor/room code must not rebind the device-record string reader.

    ``_ppj_read_lenstr`` already existed for device-record and logical-object
    scanning, with a 2..512 byte length range.  Defining a second function of
    the same name later in the module rebinds the module global, so those
    pre-existing callers silently run under the newer function's narrower
    bounds instead -- a string in the 201..512 range stops parsing, with no
    error.  These pin the original contract so a future re-shadowing fails
    loudly here.
    """

    def test_a_long_string_inside_the_original_range_still_parses(self):
        text = "Alfa" * 60  # 240 chars: inside 2..512, past the newer 200 cap
        blob = struct.pack("<I", len(text) + 1) + text.encode() + b"\x00"
        assert P._ppj_read_lenstr(blob, 0) == (text, len(blob))

    def test_a_failed_read_returns_the_unchanged_position(self):
        """Callers chain reads on the returned offset, so it must stay an int."""
        assert P._ppj_read_lenstr(b"\x00" * 8, 2) == (None, 2)


class TestChannelsOfOneDeviceDoNotShareARoom:
    """Two channels of one device are two records, and may be in two rooms.

    ``parse_ppj_devices`` treats the zone/channel as part of a device record's
    identity, so a relay with two generically-named outputs yields two entries
    that differ only by zone.  The location index has to key on that same
    identity: without the zone both channels hash to one entry and the second
    silently inherits the first one's floor and room.
    """

    @staticmethod
    def _data() -> bytes:
        parts = [b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000]
        parts.append(_floor("Tango"))
        parts.append(_room(1, 1, "Whiskey", 0))
        parts.append(_room(2, 1, "Xray", 0))
        # Same name, type and address; different channel, different room.
        parts.append(_device("Spare", "PLL-RL8", 1, 21, 1, 1, zone=1))
        parts.append(_device("Spare", "PLL-RL8", 1, 21, 1, 2, zone=2))
        parts.append(b"\x00" * 64)
        return b"".join(parts)

    def test_both_channels_are_parsed_as_separate_devices(self):
        devices = P.parse_ppj_devices(self._data())
        spares = [d for d in devices if d["name"] == "Spare"]
        assert sorted(d["zone"] for d in spares) == [1, 2]

    def test_each_channel_keeps_its_own_room(self):
        data = self._data()
        devices = P.parse_ppj_devices(data)
        P.enrich_ppj_locations(devices, data)
        by_zone = {d["zone"]: d for d in devices if d["name"] == "Spare"}
        assert by_zone[1]["room"] == "Whiskey"
        assert by_zone[2]["room"] == "Xray"


class TestFloorBitmapPairsAreTakenAtFaceValue:
    """A documented limit: any name followed by a .bmp path reads as a floor.

    Floors are found by their floorplan bitmap, and nothing distinguishes a
    floor's ``name`` + ``path.bmp`` pair from another record of the same shape.
    Across every Landmark project file available to check -- the vendor's own
    stock template projects included -- each length-prefixed ``.bmp`` path is
    a floorplan, so no other record of this shape occurs in practice and no
    filter is applied for one.  This pins the behaviour so that if such a
    record ever does turn up the result is a documented limit rather than a
    surprise: the decoy joins the floor list and shifts the 1-based index of
    every floor after it.
    """

    def test_a_non_floor_name_and_bmp_pair_is_adopted(self):
        parts = [b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
                 _floor("Tango"),
                 _lenstr("PowerButton") + _lenstr("Icons/power.bmp"),
                 _floor("Victor"), b"\x00" * 64]
        assert P.parse_ppj_floors(b"".join(parts)) == [
            "Tango", "PowerButton", "Victor"]

    def test_an_empty_name_is_never_adopted_as_a_floor(self):
        """The backward search must not settle for a zero-length record."""
        parts = [b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
                 _floor("Tango"), b"\x00" * 64]
        assert "" not in P.parse_ppj_floors(b"".join(parts))


class TestBothScansAgreeOnWhatCountsAsADevice:
    """The device list and the location index must accept the same records.

    They share ``_PPJ_DEVICE_RE`` for the regex and ``_ppj_device_header`` for
    the brand-length and address bounds, so a record either is a device to
    both scans or to neither.  Were the two to drift apart, a record could
    land in the device list with no index entry (no room at all) or in the
    index without a device -- the silent misassignment the sharing exists to
    rule out.  These pin the agreement itself, not just the regex.
    """

    @staticmethod
    def _data() -> bytes:
        return b"".join([
            b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
            _floor("Tango"), _room(1, 1, "Whiskey", 0),
            _device("Romeo Light", "PLL-MLC", 1, 31, 1, 1),
            # Subnet past the 0..15 sanity bound: a device to neither scan.
            _device("Bogus Light", "PLL-MLC", 99, 32, 1, 1),
            b"\x00" * 64,
        ])

    def test_a_record_failing_the_bounds_is_in_neither(self):
        data = self._data()
        names = [d["name"] for d in P.parse_ppj_devices(data)]
        assert names == ["Romeo Light"]
        assert not any(k[0] == "Bogus Light"
                       for k in P._build_ppj_location_index(data))

    def test_every_parsed_device_has_an_index_entry(self):
        data = self._data()
        index = P._build_ppj_location_index(data)
        for d in P.parse_ppj_devices(data):
            assert (d["name"], d["type_code"], d["subnet"],
                    d["bus_slot"], d["zone"]) in index


def _single_room_ppj(room_index: int) -> bytes:
    """A .ppj with one floor and one room record at *room_index*."""
    return b"".join([
        b"\x00" * 8 + P.PPJ_MAGIC + b"\x00" * 0x8000,
        _floor("Tango"),
        _room(room_index, 1, "Whiskey", 0),
        b"\x00" * 64,
    ])


class TestRoomIndexBoundary:
    """Pin the exact edges of the accepted room-index range.

    The range is what rejects menu labels and other look-alike records whose
    index runs far past any real room count.  A decoy well outside the range
    proves the rule fires at all; only these pin where it fires, so widening
    or narrowing the constant cannot pass unnoticed.
    """

    def test_the_highest_allowed_index_is_accepted(self):
        rooms = P.parse_ppj_rooms(_single_room_ppj(P._PPJ_MAX_ROOM_INDEX), 1)
        assert rooms == {(1, P._PPJ_MAX_ROOM_INDEX): "Whiskey"}

    def test_one_past_the_highest_allowed_index_is_rejected(self):
        rooms = P.parse_ppj_rooms(_single_room_ppj(P._PPJ_MAX_ROOM_INDEX + 1), 1)
        assert rooms == {}

    def test_the_lowest_allowed_index_is_accepted(self):
        assert P.parse_ppj_rooms(_single_room_ppj(1), 1) == {(1, 1): "Whiskey"}

    def test_a_zero_index_is_rejected(self):
        """Room indexes are 1-based; 0 is a look-alike, not the first room."""
        assert P.parse_ppj_rooms(_single_room_ppj(0), 1) == {}
