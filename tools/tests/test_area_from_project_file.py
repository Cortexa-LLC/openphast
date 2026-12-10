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


class TestTheDefaultWorkflowPlacesDevices:
    """The documented two-command workflow must place devices on its own.

    ``parse_landmark.py <file>.ppj -o devices.json`` -- no sub-device flags --
    then ``merge_device_cache.py``. The parser sets room and floor in that
    default path, so devices.json carries them; devices_ppj.json is the
    optional extra that adds contacts/zones/channels. Resolving the area from
    the optional file alone left every device unplaced for exactly this
    workflow, which is the one these tests pin.
    """

    _NEURON = {"devices": [
        {"name": "Whiskey Cans", "subnet": 1, "node": 7,
         "neuron_id": "0100000000D1", "fw_version": "3.12"},
    ]}
    _PPJ = {"devices": [
        {"name": "Whiskey Cans", "type_code": "PLL-MLC",
         "room": "Tango", "floor": "Victor"},
    ]}

    def test_the_area_resolves_without_the_enriched_file(self):
        """The third argument is not passed at all, as main() does not when
        devices_ppj.json is absent."""
        cache, unmapped = M.build_cache(self._NEURON, self._PPJ)
        assert cache[0]["area"] == "Tango"
        assert unmapped == []

    def test_the_floor_resolves_without_the_enriched_file(self):
        cache, _ = M.build_cache(self._NEURON, self._PPJ)
        assert cache[0]["floor"] == "Victor"

    def test_an_explicitly_absent_enriched_file_is_the_same(self):
        """main() passes ppj_full_data=None rather than omitting it."""
        cache, unmapped = M.build_cache(self._NEURON, self._PPJ, None)
        assert cache[0]["area"] == "Tango"
        assert cache[0]["floor"] == "Victor"
        assert unmapped == []

    def test_the_enriched_file_takes_precedence_where_both_place_it(self):
        """Both files come from one project file, so they normally agree. If
        they ever disagree, the enriched one is the later extraction."""
        cache, _ = M.build_cache(self._NEURON, self._PPJ, {"devices": [
            {"name": "Whiskey Cans", "type_code": "PLL-MLC",
             "room": "Xray", "floor": "Yankee"},
        ]})
        assert cache[0]["area"] == "Xray"
        assert cache[0]["floor"] == "Yankee"

    def test_the_mandatory_file_fills_a_gap_in_the_enriched_one(self):
        """A device the enriched file does not place is still placed by the
        mandatory one, rather than falling through to unmapped."""
        cache, unmapped = M.build_cache(self._NEURON, self._PPJ, {"devices": [
            {"name": "Whiskey Cans", "type_code": "PLL-MLC"},
        ]})
        assert cache[0]["area"] == "Tango"
        assert cache[0]["floor"] == "Victor"
        assert unmapped == []


class TestPhastOnlyDevicesCarryTheirFloor:
    """Phase 2 recorded the room but dropped the floor, so a module's
    location was half-reported compared with a phase-1 device's."""

    def test_a_phast_only_module_carries_room_and_floor(self):
        cache, _ = M.build_cache(
            {"devices": []},
            {"devices": []},
            {"devices": [
                {"name": "Zulu Relay", "type_code": "PLC-RL8",
                 "subnet": 2, "bus_slot": 4,
                 "room": "Tango", "floor": "Victor"},
            ]})
        by_name = {e["name"]: e for e in cache}
        assert by_name["Zulu Relay"]["area"] == "Tango"
        assert by_name["Zulu Relay"]["floor"] == "Victor"

    def test_a_phast_only_module_with_no_floor_omits_the_key(self):
        cache, _ = M.build_cache(
            {"devices": []},
            {"devices": []},
            {"devices": [
                {"name": "Zulu Relay", "type_code": "PLC-RL8",
                 "subnet": 2, "bus_slot": 4, "room": "Tango"},
            ]})
        by_name = {e["name"]: e for e in cache}
        assert "floor" not in by_name["Zulu Relay"]
