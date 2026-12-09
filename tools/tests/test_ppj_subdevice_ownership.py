"""Sub-device names belong to the card the project file says they belong to.

Landmark does not store a card's contacts or relay channels inside the card's
own record.  It stores each *load* -- a door, a lamp, a heater -- as a logical
object, and follows it with one object per card that serves it.  A load that is
both watched by a contact card and driven by a relay card is followed by two
such objects; one that is only driven is followed by one.  That trailing object is the
ownership link, and it is the only thing in the file that says which card a
name belongs to.

The parser used to discard those objects as noise and recover ownership from
byte positions instead: a card took whichever names happened to sit between the
previous card's record and its own header.  That is what these tests pin
against, because it failed in three different directions at once --

  * a contact card was given the relay card's whole list, including loads it
    does not sense, because the two were simply handed the same byte range;
  * a second card of the same kind took names belonging to no card at all,
    because unrelated objects fell inside its byte range;
  * loads sitting past the last header were dropped, because no range covered
    them.

Each failure produced a plausible-looking list, which is why none was caught by
reading the output.  Fixture names are NATO phonetic; nothing here describes a
real installation.
"""

import struct

import pytest

import parse_landmark as M


def _lenstr(text: str) -> bytes:
    raw = text.encode() + b"\x00"
    return struct.pack("<I", len(raw)) + raw


def _load(name: str, *owners: str) -> bytes:
    """A logical object, followed by one object per card that serves it."""
    out = _lenstr(name) + _lenstr("Unknown") + b"\x00" * 24
    for owner in owners:
        out += _lenstr(owner) + _lenstr("Unknown") + b"\x00" * 24
    return out


def _section(dev_type_id: int, type_code: str, dev_name: str,
             subnet: int, slot: int) -> bytes:
    """A section header followed by its PHAST device record."""
    return (struct.pack("<II", dev_type_id, 7)
            + _lenstr(dev_name) + _lenstr(type_code) + _lenstr("PHAST")
            + struct.pack("<II", subnet, slot))


RELAY = "Tango Relay Controller"
CONTACT = "Tango Contact Switch"


def _build(loads_before: bytes, loads_after: bytes = b"") -> bytes:
    """A project file with two relay cards and one contact card."""
    return (b"\x00" * 0x9000
            + loads_before
            + _section(M._PPJ_DEV_TYPE_RL8, "PLC-RL8", "Tango Relay Card", 1, 10)
            + b"\x00" * 64
            + _section(M._PPJ_DEV_TYPE_IN7, "PLC-IN7", "Tango Contact Card", 1, 30)
            + b"\x00" * 64
            + loads_after
            + _section(M._PPJ_DEV_TYPE_RL8, "PLC-RL8", "Victor Relay Card", 1, 20)
            + b"\x00" * 64)


def _devices():
    return [
        {"name": "Tango Relay Card", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 10},
        {"name": "Victor Relay Card", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 20},
        {"name": "Tango Contact Card", "type_code": "PLC-IN7", "subnet": 1, "bus_slot": 30},
    ]


def _enrich(data):
    devs = _devices()
    M.enrich_ppj_devices(devs, data, do_zones=False)
    return {d["name"]: d for d in devs}


class TestOwnershipComesFromTheFileNotTheByteRange:

    def test_a_load_served_by_two_cards_appears_on_both(self):
        data = _build(_load("Whiskey Door", RELAY, CONTACT))
        by_name = _enrich(data)
        assert [c["name"] for c in by_name["Tango Relay Card"]["channels"]] == ["Whiskey Door"]
        assert [c["name"] for c in by_name["Tango Contact Card"]["contacts"]] == ["Whiskey Door"]

    def test_a_load_served_by_one_card_appears_only_there(self):
        """The old code handed the contact card the relay card's entire list."""
        data = _build(_load("Whiskey Door", RELAY, CONTACT)
                      + _load("Xray Burner", RELAY))
        by_name = _enrich(data)
        assert [c["name"] for c in by_name["Tango Relay Card"]["channels"]] == [
            "Whiskey Door", "Xray Burner"]
        assert [c["name"] for c in by_name["Tango Contact Card"]["contacts"]] == [
            "Whiskey Door"]

    def test_an_unowned_name_is_claimed_by_nobody(self):
        """A name with no trailing card object is not a sub-device of any card."""
        data = _build(_load("Whiskey Door", RELAY, CONTACT)
                      + _load("Yankee Lamp"))
        by_name = _enrich(data)
        every_name = [c["name"]
                      for d in by_name.values()
                      for c in (d.get("channels") or []) + (d.get("contacts") or [])]
        assert "Yankee Lamp" not in every_name


class TestLoadsSpillOntoTheNextCardOfTheSameKind:
    """One logical controller can drive more loads than a single card has
    outputs; Landmark fills one card, then continues onto the next."""

    def test_the_ninth_relay_load_lands_on_the_second_card(self):
        loads = b"".join(_load(f"Zulu Load {i}", RELAY) for i in range(1, 9))
        data = _build(loads, _load("Zulu Load 9", RELAY))
        by_name = _enrich(data)
        first = [c["name"] for c in by_name["Tango Relay Card"]["channels"]]
        second = [c["name"] for c in by_name["Victor Relay Card"]["channels"]]
        assert len(first) == 8
        assert first[0] == "Zulu Load 1"
        assert second == ["Zulu Load 9"]

    def test_channel_indexes_restart_on_the_second_card(self):
        loads = b"".join(_load(f"Zulu Load {i}", RELAY) for i in range(1, 9))
        data = _build(loads, _load("Zulu Load 9", RELAY))
        by_name = _enrich(data)
        assert by_name["Victor Relay Card"]["channels"][0]["index"] == 1


class TestARepeatedTypeMarkerDoesNotStealOwnership:
    """Some records carry a second 'Unknown' type marker.

    Reading backwards from that second marker recovers the type string itself,
    not a name.  Admitted to the list it became a load called 'Unknown' and,
    as the nearest preceding load, captured the owner object belonging to the
    real load in front of it -- so the real load lost its card and 'Unknown'
    took the channel.  Found against a real project file, where three loads
    were replaced by 'Unknown' in the middle of an otherwise correct list.
    """

    def _doubled_marker_load(self, name: str, owner: str) -> bytes:
        return (_lenstr(name) + _lenstr("Unknown")
                + _lenstr("Unknown")              # the second marker
                + b"\x00" * 24
                + _lenstr(owner) + _lenstr("Unknown") + b"\x00" * 24)

    def test_the_real_load_keeps_its_channel(self):
        data = _build(_load("Whiskey Door", RELAY)
                      + self._doubled_marker_load("Xray Burner", RELAY))
        by_name = _enrich(data)
        names = [c["name"] for c in by_name["Tango Relay Card"]["channels"]]
        assert names == ["Whiskey Door", "Xray Burner"]

    def test_unknown_never_becomes_a_channel(self):
        data = _build(self._doubled_marker_load("Xray Burner", RELAY))
        by_name = _enrich(data)
        names = [c["name"] for c in by_name["Tango Relay Card"]["channels"]]
        assert "Unknown" not in names


class TestTwoCardsOnOneSlotAreToldApartByName:
    """A bus slot is shared by construction, so it cannot identify a card.

    Enrichment keyed the project file's section headers to devices by
    ``(subnet, bus_slot, type_code)``.  Two cards of one kind on one slot
    collapse to a single key, so one device dict received BOTH headers'
    sub-devices and the second header's list overwrote the first's -- leaving
    one card holding the other's channels and the other holding none.

    The device record carries the card's NAME, and the parser already reads it
    out of the file before discarding it.  A name tells the two apart where an
    address cannot, which is the same join the cache merge settled on.
    """

    def _data(self) -> bytes:
        return (b"\x00" * 0x9000
                + _load("Whiskey Door", RELAY) + _load("Xray Burner", RELAY)
                + _section(M._PPJ_DEV_TYPE_RL8, "PLC-RL8", "Tango Relay Card", 1, 10)
                + b"\x00" * 64
                + _load("Yankee Pump", "Victor Relay Controller")
                + _section(M._PPJ_DEV_TYPE_RL8, "PLC-RL8", "Victor Relay Card", 1, 10)
                + b"\x00" * 64)

    def _enrich_same_slot(self):
        devs = [
            {"name": "Tango Relay Card", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 10},
            {"name": "Victor Relay Card", "type_code": "PLC-RL8", "subnet": 1, "bus_slot": 10},
        ]
        M.enrich_ppj_devices(devs, self._data(), do_zones=False)
        return {d["name"]: d for d in devs}

    def test_each_card_keeps_its_own_channels(self):
        by_name = self._enrich_same_slot()
        assert [c["name"] for c in by_name["Tango Relay Card"]["channels"]] == [
            "Whiskey Door", "Xray Burner"]
        assert [c["name"] for c in by_name["Victor Relay Card"]["channels"]] == [
            "Yankee Pump"]

    def test_neither_card_is_left_empty(self):
        by_name = self._enrich_same_slot()
        for name, dev in by_name.items():
            assert dev.get("channels"), f"{name} was given no channels"


class TestACardThatOwnsNoLoadsTakesNothingFromTheNext:
    """An idle card creates no ownership group, which desyncs a positional handout.

    Recovered groups were handed to the cards of their type in header order,
    one apiece.  That assumes every card owns at least one load, and a spare
    RL8 or IN7 with nothing wired to it owns none -- so it produces no group,
    and the queue slides by one: the idle card absorbs the next controller's
    entire list, and the controller's own card is left empty.

    Both halves are silent and both read as plausible, which is the same
    failure shape as the byte-range inference this file was written against --
    only at per-controller instead of per-channel granularity.  So ownership
    has to say *which* card a group belongs to, not merely that some card of
    that type does.
    """

    def test_the_loaded_relay_card_keeps_its_own_channels(self):
        data = _build(b"", _load("Yankee Pump", "Victor Relay Controller"))
        by_name = _enrich(data)
        assert [c["name"] for c in by_name["Victor Relay Card"]["channels"]] == [
            "Yankee Pump"]

    def test_the_idle_relay_card_is_given_nothing(self):
        data = _build(b"", _load("Yankee Pump", "Victor Relay Controller"))
        by_name = _enrich(data)
        assert not by_name["Tango Relay Card"].get("channels")

    def _two_contact_cards(self) -> bytes:
        """An idle IN7 ahead of a loaded one, so the contact path is covered too."""
        return (b"\x00" * 0x9000
                + _section(M._PPJ_DEV_TYPE_IN7, "PLC-IN7", "Sierra Contact Card", 1, 40)
                + b"\x00" * 64
                + _load("Whiskey Door", CONTACT)
                + _section(M._PPJ_DEV_TYPE_IN7, "PLC-IN7", "Tango Contact Card", 1, 30)
                + b"\x00" * 64)

    def _enrich_contacts(self):
        devs = [
            {"name": "Sierra Contact Card", "type_code": "PLC-IN7", "subnet": 1, "bus_slot": 40},
            {"name": "Tango Contact Card", "type_code": "PLC-IN7", "subnet": 1, "bus_slot": 30},
        ]
        M.enrich_ppj_devices(devs, self._two_contact_cards(), do_zones=False)
        return {d["name"]: d for d in devs}

    def test_the_loaded_contact_card_keeps_its_own_contacts(self):
        by_name = self._enrich_contacts()
        assert [c["name"] for c in by_name["Tango Contact Card"]["contacts"]] == [
            "Whiskey Door"]

    def test_the_idle_contact_card_is_given_nothing(self):
        by_name = self._enrich_contacts()
        assert not by_name["Sierra Contact Card"].get("contacts")


class TestAnEmptySubDeviceListIsReported:
    """Silent success with an empty list is the shape of the original bug.

    The AS16 and the old positional IN7 scan both warned when they recovered
    nothing.  The ownership path did not, so a card losing its whole list --
    whether because it genuinely owns nothing or because a match failed --
    passed without a word, and a regenerated overlay would simply be missing
    the names.
    """

    def test_a_warning_names_the_card_left_empty(self, capsys):
        data = _build(b"", _load("Yankee Pump", "Victor Relay Controller"))
        _enrich(data)
        err = capsys.readouterr().err
        assert "Tango Relay Card" in err
        assert "no owned loads" in err

    def test_no_warning_when_every_card_has_its_own_loads(self, capsys):
        data = _build(_load("Whiskey Door", RELAY, CONTACT),
                      _load("Yankee Pump", "Victor Relay Controller"))
        _enrich(data)
        assert "no owned loads" not in capsys.readouterr().err
