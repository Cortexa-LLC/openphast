"""The generated automations must address each load in the domain HA gives it.

An MLC whose project ``load_type`` is ``switch`` is claimed by the component's
switch platform, not by light: ``light.py`` skips it and ``switch.py`` creates
it.  So ``light.<slug>`` names nothing for those loads, and a generated
automation that lists one under ``service: light.turn_off`` is inert -- HA
cannot turn a switch entity off through the light domain, so the call fails for
the whole list rather than skipping the one entity.

That made every such reference in a real overlay's generated automations dead,
twelve of them in one flat list, and renaming the domain alone would not have
fixed it: the service has to change with the entity.  These tests pin both
halves -- the entity id carries the right domain, and the emitted service
matches the domain of the entities it is given.
"""
from __future__ import annotations

import generate_automations as G


def _device(name: str, room: str, load_type: str | None) -> dict:
    """A parse_landmark device record, as devices.json carries it."""
    dev = {
        "name": name,
        "room": room,
        "type": "MLC Dimmer",      # the hardware is a dimmer either way
        "type_code": "PLL-MLC",
        "subnet": 1,
        "bus_slot": 8,
    }
    if load_type is not None:
        dev["load_type"] = load_type
    return dev


class TestEntityDomainFollowsLoadType:
    """A switch load is a switch entity, whatever the hardware is."""

    def test_a_dimmer_load_is_a_light_entity(self) -> None:
        rooms = G.build_room_lighting_map([_device("Hall Cans", "Hall", "dimmer")])
        assert rooms["Hall"] == ["light.hall_cans"]

    def test_a_switch_load_is_a_switch_entity(self) -> None:
        rooms = G.build_room_lighting_map([_device("Hall Fan", "Hall", "switch")])
        assert rooms["Hall"] == ["switch.hall_fan"]

    def test_a_missing_load_type_defaults_to_light(self) -> None:
        """Absent load_type means the project said nothing; dimmer is default."""
        rooms = G.build_room_lighting_map([_device("Hall Cans", "Hall", None)])
        assert rooms["Hall"] == ["light.hall_cans"]

    def test_mlv_elv_is_dimmable_and_so_a_light(self) -> None:
        rooms = G.build_room_lighting_map([_device("Cove", "Hall", "mlv_elv")])
        assert rooms["Hall"] == ["light.cove"]

    def test_both_kinds_in_one_room_keep_their_own_domains(self) -> None:
        rooms = G.build_room_lighting_map([
            _device("Hall Cans", "Hall", "dimmer"),
            _device("Hall Fan", "Hall", "switch"),
        ])
        assert rooms["Hall"] == ["light.hall_cans", "switch.hall_fan"]


class TestTurnOffSplitsByDomain:
    """``light.turn_off`` cannot target a switch entity, so it must not be asked to."""

    def test_lights_only_uses_the_light_domain(self) -> None:
        out = G.generate_light_off_action(["light.a", "light.b"])
        assert "service: light.turn_off" in out
        assert "switch.turn_off" not in out

    def test_switches_only_uses_the_switch_domain(self) -> None:
        out = G.generate_light_off_action(["switch.a"])
        assert "service: switch.turn_off" in out
        assert "light.turn_off" not in out

    def test_a_mixed_list_emits_both_services(self) -> None:
        out = G.generate_light_off_action(["light.a", "switch.b"])
        assert "service: light.turn_off" in out
        assert "service: switch.turn_off" in out

    def test_no_switch_entity_is_ever_listed_under_a_light_service(self) -> None:
        """The actual defect: a switch id inside the light call's entity list."""
        out = G.generate_light_off_action(["light.a", "switch.b", "light.c"])
        blocks = [b for b in out.split("- service: ") if b.strip()]
        for block in blocks:
            domain = block.split(".", 1)[0]
            listed = [w.strip("- ") for w in block.split()
                      if w.strip("- ").startswith(("light.", "switch."))
                      and "turn_o" not in w]
            for entity in listed:
                assert entity.startswith(domain + "."), (
                    f"{entity} listed under a {domain} service"
                )

    def test_an_empty_list_emits_nothing(self) -> None:
        assert G.generate_light_off_action([]) == ""


class TestSetLevelRespectsWhatASwitchCanDo:
    """A switch has no brightness; a scene level still has to mean something."""

    def test_brightness_goes_only_to_the_light_call(self) -> None:
        out = G.generate_light_on_action(["light.a", "switch.b"], 30)
        light_block, switch_block = _split_services(out, "light.turn_on", "switch.turn_on")
        assert "brightness_pct: 30" in light_block
        assert "brightness_pct" not in switch_block

    def test_a_dim_level_turns_a_switch_fully_on(self) -> None:
        """30% of a non-dimmable load is on, not off and not an error."""
        out = G.generate_light_on_action(["switch.b"], 30)
        assert "service: switch.turn_on" in out
        assert "brightness_pct" not in out

    def test_a_zero_level_turns_a_switch_off(self) -> None:
        out = G.generate_light_on_action(["switch.b"], 0)
        assert "service: switch.turn_off" in out
        assert "switch.turn_on" not in out

    def test_a_zero_level_still_dims_a_light_rather_than_switching_it(self) -> None:
        out = G.generate_light_on_action(["light.a"], 0)
        assert "service: light.turn_on" in out
        assert "brightness_pct: 0" in out


def _split_services(out: str, first: str, second: str) -> tuple[str, str]:
    """Return the YAML block for each named service, in the order given."""
    parts = {}
    current = None
    for line in out.splitlines():
        stripped = line.strip()
        if stripped.startswith("- service: "):
            current = stripped[len("- service: "):]
            parts[current] = []
        elif current is not None:
            parts[current].append(line)
    assert first in parts, f"{first} not emitted; got {sorted(parts)}"
    assert second in parts, f"{second} not emitted; got {sorted(parts)}"
    return "\n".join(parts[first]), "\n".join(parts[second])
