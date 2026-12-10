"""An area target reaches only one domain, so it needs one call per domain.

The entity-list emitters were taught to split by domain (see
test_automation_entity_domains.py). Three emitters do not use an entity list at
all: they target ``area_id`` instead, either because the room is resolved at
runtime from the MQTT payload, or as a fallback when no entities could be
resolved for a room.

Home Assistant resolves an area target only to entities in the called service's
domain. ``light.turn_off`` with ``area_id: kitchen`` therefore turns off the
area's lights and silently leaves its switch-configured loads on -- the same
defect the entity-list emitters had, reached by a different route. A keypad
"ROOM OFF" button that leaves a load on is exactly the failure a user notices
and the generator cannot see.

These tests pin one call per affected domain on every area-targeted action.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import generate_automations as G


def _services(yaml_text: str) -> list[str]:
    """Every ``service:`` value in emitted YAML, in order."""
    return re.findall(r"service:\s*(\S+)", yaml_text)


def _blocks_by_service(yaml_text: str) -> dict[str, str]:
    """Split emitted YAML into one chunk per ``- service:`` block."""
    chunks = re.split(r"(?m)^\s*-\s+service:\s*", yaml_text)[1:]
    out = {}
    for chunk in chunks:
        name = chunk.split("\n", 1)[0].strip()
        out[name] = chunk
    return out


class TestRoomOffReachesSwitchLoads:
    """macro 161, the keypad ROOM OFF button."""

    def test_it_turns_off_the_areas_switches_too(self) -> None:
        yaml_text = G.build_room_off({}, {})
        assert "switch.turn_off" in _services(yaml_text), (
            "ROOM OFF emits no switch.turn_off, so a switch-configured load in "
            "the room stays on when the button is pressed"
        )

    def test_the_switch_call_targets_the_same_area(self) -> None:
        yaml_text = G.build_room_off({}, {})
        block = _blocks_by_service(yaml_text).get("switch.turn_off", "")
        assert "area_id:" in block and "trigger.payload" in block, (
            "the switch call must resolve the same runtime area as the light "
            f"call, got: {block!r}"
        )

    def test_it_still_turns_off_lights_and_audio(self) -> None:
        services = _services(G.build_room_off({}, {}))
        assert "light.turn_off" in services
        assert "media_player.turn_off" in services


class TestAreaFallbackReachesSwitchLoads:
    """The fallback taken when a room resolves to no known entities."""

    @staticmethod
    def _fallback(action: str, level_pct: int = 50) -> str:
        """Emit a scene automation through the no-entities fallback path."""
        scenes = {"7": {"action": action, "level_pct": level_pct,
                        "name": "Test Scene"}}
        out = G.build_room_lighting_scene(
            button_name="Nowhere",       # resolves to no room entities
            press_scene_id=7,
            hold_scene_id=None,
            scenes=scenes,
            room_lighting_map={},        # forces the area fallback
        )
        assert out, "fallback produced no automation at all"
        return "\n".join(out)

    def test_the_fallback_is_actually_being_exercised(self) -> None:
        """Guard the test: if entities resolved, these tests prove nothing."""
        yaml_text = self._fallback("room_off")
        assert "area_id:" in yaml_text, (
            "expected the area-targeted fallback, but got an entity list -- "
            "this test is no longer testing the fallback"
        )

    def test_turning_a_room_off_reaches_switches(self) -> None:
        services = _services(self._fallback("room_off"))
        assert "switch.turn_off" in services

    def test_all_off_reaches_switches(self) -> None:
        services = _services(self._fallback("all_off"))
        assert "switch.turn_off" in services

    def test_setting_a_level_above_zero_turns_switches_on(self) -> None:
        """A switch has no brightness, so a level becomes on/off."""
        services = _services(self._fallback("set_level", level_pct=60))
        assert "switch.turn_on" in services

    def test_setting_a_level_of_zero_turns_switches_off(self) -> None:
        services = _services(self._fallback("set_level", level_pct=0))
        assert "switch.turn_off" in services
        assert "switch.turn_on" not in services

    def test_a_switch_never_receives_brightness(self) -> None:
        """brightness_pct on a switch service fails the call in HA."""
        yaml_text = self._fallback("set_level", level_pct=60)
        for name, block in _blocks_by_service(yaml_text).items():
            if name.startswith("switch."):
                assert "brightness_pct" not in block, (
                    f"{name} was given brightness_pct, which a switch cannot "
                    f"accept: {block!r}"
                )

    def test_lights_keep_their_brightness(self) -> None:
        yaml_text = self._fallback("set_level", level_pct=60)
        block = _blocks_by_service(yaml_text).get("light.turn_on", "")
        assert "brightness_pct: 60" in block


class TestNoAreaTargetedLightCallStandsAlone:
    """A sweep, so a fourth site added later cannot reintroduce the defect."""

    @pytest.mark.parametrize("emitted", [
        G.build_room_off({}, {}),
        "\n".join(G.build_room_lighting_scene(
            "Nowhere", 7, None,
            {"7": {"action": "room_off", "name": "s"}}, {})),
        "\n".join(G.build_room_lighting_scene(
            "Nowhere", 7, None,
            {"7": {"action": "set_level", "level_pct": 40, "name": "s"}}, {})),
    ])
    def test_an_area_targeted_light_call_has_a_switch_counterpart(
        self, emitted: str
    ) -> None:
        blocks = _blocks_by_service(emitted)
        light_on_area = any(
            name.startswith("light.") and "area_id:" in block
            for name, block in blocks.items()
        )
        if not light_on_area:
            pytest.skip("no area-targeted light call in this output")
        assert any(name.startswith("switch.") for name in blocks), (
            "an area-targeted light call with no switch counterpart leaves "
            f"switch-configured loads untouched: {sorted(blocks)}"
        )
