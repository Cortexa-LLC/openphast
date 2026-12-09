"""A device's area comes from the project file, not from its name.

Until now the HA area was inferred from the device's name by matching a prefix
table (`areas.json`), and the parser carried a second guess of its own
(`guess_room`). Both were inference dressed as data: a fixture named for what
it lights was placed in the room its name mentioned, while the project file
recorded it somewhere else entirely -- a stair light named for the stairs
belongs to the landing, and only the file knows that.

The project file records each device's room directly, so the guessing is
retired. The join is by NAME, exactly as `load_type` already was: the project
file's address field is a bus slot, not a node, so joining these two sources
on an address is unsound (see the bus_slot tests).

A device the project file places in no room now gets no area, rather than one
invented from its name. That is a real loss of coverage and a deliberate one:
an area nobody recorded is a guess, and a wrong guess in Home Assistant is
harder to notice than a missing one.
"""

import merge_device_cache as M


def _cache(ppj_devices, neuron_devices=None):
    neuron = {"devices": neuron_devices or [
        {"name": "Whiskey Cans", "subnet": 1, "node": 7,
         "neuron_id": "0100000000D1", "fw_version": "3.12"},
    ]}
    cache, unmapped = M.build_cache(
        neuron, {"devices": []}, {"devices": ppj_devices})
    return {e["name"]: e for e in cache}, unmapped


class TestTheAreaIsTheRecordedRoom:

    def test_the_room_from_the_file_becomes_the_area(self):
        by_name, _ = _cache([
            {"name": "Whiskey Cans", "type_code": "PLL-MLC",
             "room": "Tango", "floor": "Victor"},
        ])
        assert by_name["Whiskey Cans"]["area"] == "Tango"

    def test_the_name_does_not_override_the_file(self):
        """The decisive case: the name says one room, the file says another."""
        by_name, _ = _cache([
            {"name": "Whiskey Cans", "type_code": "PLL-MLC", "room": "Xray"},
        ])
        assert by_name["Whiskey Cans"]["area"] == "Xray"

    def test_the_recorded_floor_is_carried_too(self):
        by_name, _ = _cache([
            {"name": "Whiskey Cans", "type_code": "PLL-MLC",
             "room": "Tango", "floor": "Victor"},
        ])
        assert by_name["Whiskey Cans"]["floor"] == "Victor"

    def test_a_device_in_no_room_gets_no_area(self):
        by_name, unmapped = _cache([
            {"name": "Whiskey Cans", "type_code": "PLL-MLC"},
        ])
        assert "area" not in by_name["Whiskey Cans"]
        assert "Whiskey Cans" in unmapped

    def test_a_device_absent_from_the_file_gets_no_area(self):
        by_name, unmapped = _cache([])
        assert "area" not in by_name["Whiskey Cans"]
        assert "Whiskey Cans" in unmapped


class TestTheGuessingIsGone:
    """Pins the retirement, so neither mechanism can quietly return."""

    def test_no_prefix_table_remains(self):
        assert not hasattr(M, "AREA_PREFIX_TABLE")
        assert not hasattr(M, "infer_area")
        assert not hasattr(M, "_load_project_areas")

    def test_the_parser_no_longer_guesses_a_room(self):
        import parse_landmark as P
        assert not hasattr(P, "guess_room")
        assert not hasattr(P, "KNOWN_ROOMS")
        assert not hasattr(P, "_load_project_rooms")

    def test_no_guess_is_published_alongside_the_room(self):
        """'room_guess' existed to compare the two sources; there is one now."""
        import parse_landmark as P
        import inspect
        assert "room_guess" not in inspect.getsource(P)
