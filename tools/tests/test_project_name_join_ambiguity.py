"""Two project records with one name must not silently join to a device.

The project-to-cache join is by name: ``build_ppj_name_lookup`` builds
``{name.strip().lower(): record}``.  A plain dict keeps the LAST record for a
repeated name, so when a project holds two records with the same name, one of
them quietly decides the device's area, floor and load_type and nothing says
so.

This is not hypothetical.  A real project holds two ``PLC-IROUT`` records both
named "Equipment Room IR Output Card", distinguished only by bus slot, and two
IR cards answer on the wire.  There the two records happen to agree on every
field the join consumes, so the outcome is the same either way -- but the
mechanism is indifferent to that, and the next duplicate may not agree.

``build_cache`` already warns when two project records contest ONE device by
address.  This is the other direction: one name, two records, no contest
detected because the dict collapsed them before anything could look.

The rule tested here distinguishes harm from noise. Duplicates that agree on
the joined fields (room, floor, load_type) are applied, because which one wins
cannot matter. Duplicates that disagree are applied to nothing and reported,
because picking one would attach a value the inputs do not support.
"""
from __future__ import annotations

import merge_device_cache as M


def _neuron(name: str) -> dict:
    return {"devices": [{
        "name": name,
        "neuron_id": "010000000001",
        "subnet": 1,
        "node": 9,
        "fw": "3.4",
    }]}


def _ppj(*records: dict) -> dict:
    return {"devices": list(records)}


def _record(name: str, **fields) -> dict:
    base = {"name": name, "type_code": "PLC-IROUT", "subnet": 1, "bus_slot": 56}
    base.update(fields)
    return base


class TestAgreeingDuplicatesAreHarmless:
    """If both records say the same thing, the join is unambiguous in effect."""

    def test_identical_records_still_supply_the_area(self) -> None:
        ppj = _ppj(
            _record("IR Output Card", room="Equipment", bus_slot=56),
            _record("IR Output Card", room="Equipment", bus_slot=72),
        )
        cache, _ = M.build_cache(_neuron("IR Output Card"), ppj)
        assert cache[0]["area"] == "Equipment"

    def test_records_differing_only_outside_the_joined_fields_agree(self) -> None:
        """bus_slot and zone are not consumed by the join, so they cannot clash."""
        ppj = _ppj(
            _record("IR Output Card", room="Equipment", bus_slot=56, zone=0),
            _record("IR Output Card", room="Equipment", bus_slot=72, zone=1),
        )
        cache, _ = M.build_cache(_neuron("IR Output Card"), ppj)
        assert cache[0]["area"] == "Equipment"

    def test_agreeing_duplicates_are_not_reported(self, capsys) -> None:
        ppj = _ppj(
            _record("IR Output Card", room="Equipment"),
            _record("IR Output Card", room="Equipment"),
        )
        M.build_cache(_neuron("IR Output Card"), ppj)
        assert "ambiguous" not in capsys.readouterr().out.lower()


class TestDisagreeingDuplicatesJoinToNothing:
    """Picking the last record would attach a value the inputs do not support."""

    def test_a_clashing_room_is_not_applied(self) -> None:
        ppj = _ppj(
            _record("Relay Card", room="Equipment"),
            _record("Relay Card", room="Garage"),
        )
        cache, unmapped = M.build_cache(_neuron("Relay Card"), ppj)
        assert "area" not in cache[0], (
            "one of two disagreeing project records was applied anyway"
        )
        assert "Relay Card" in unmapped

    def test_a_clashing_floor_is_not_applied(self) -> None:
        ppj = _ppj(
            _record("Relay Card", room="Equipment", floor="Main"),
            _record("Relay Card", room="Equipment", floor="Upper"),
        )
        cache, _ = M.build_cache(_neuron("Relay Card"), ppj)
        assert "floor" not in cache[0]

    def test_a_clashing_load_type_is_not_applied(self) -> None:
        ppj = _ppj(
            _record("Hall Light", type_code="PLL-MLC", room="Hall",
                    load_type="dimmer"),
            _record("Hall Light", type_code="PLL-MLC", room="Hall",
                    load_type="switch"),
        )
        cache, _ = M.build_cache(_neuron("Hall Light"), ppj)
        assert "load_type" not in cache[0], (
            "a load_type was guessed between two project records that disagree; "
            "this decides whether HA makes a light or a switch entity"
        )

    def test_the_clash_is_reported_by_name(self, capsys) -> None:
        ppj = _ppj(
            _record("Relay Card", room="Equipment"),
            _record("Relay Card", room="Garage"),
        )
        M.build_cache(_neuron("Relay Card"), ppj)
        out = capsys.readouterr().out
        assert "Relay Card" in out
        assert "Equipment" in out and "Garage" in out, (
            "the warning should name the values that disagree, or it cannot be acted on"
        )

    def test_names_differing_only_in_case_or_spacing_are_the_same_name(self) -> None:
        """The lookup lowercases and strips, so the clash must be seen there too."""
        ppj = _ppj(
            _record("Relay Card", room="Equipment"),
            _record("  relay card ", room="Garage"),
        )
        cache, _ = M.build_cache(_neuron("Relay Card"), ppj)
        assert "area" not in cache[0]


class TestASingleRecordIsUnaffected:
    """Regression guard: the ordinary one-record join must not change."""

    def test_one_record_supplies_area_floor_and_load_type(self) -> None:
        ppj = _ppj(_record("Hall Light", type_code="PLL-MLC", room="Hall",
                           floor="Main", load_type="switch"))
        cache, unmapped = M.build_cache(_neuron("Hall Light"), ppj)
        assert cache[0]["area"] == "Hall"
        assert cache[0]["floor"] == "Main"
        assert cache[0]["load_type"] == "switch"
        assert unmapped == []
