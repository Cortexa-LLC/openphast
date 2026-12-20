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


class TestAnAreaTargetedOffCallReachesSwitchLoads:
    """Home Assistant resolves an area target only within the called domain.

    These tests used to reach this behaviour through
    ``build_room_lighting_scene``, driving a whole scene automation to observe
    two service calls. That builder is gone -- its inputs were the withdrawn
    press/hold scene ids -- so they now address the function that owns the
    behaviour directly, which is what they should always have done: a test
    routed through a vehicle fails when the vehicle changes, and says nothing
    about whether the property itself still holds.

    ``generate_area_on_action`` was deleted alongside the builder, its only
    caller; the on-path equivalent of this property is covered for entity
    lists by generate_light_on_action's own tests.
    """

    def test_an_area_off_call_turns_off_both_domains(self) -> None:
        out = G.generate_area_off_action('nowhere')
        services = _services(out)
        assert 'light.turn_off' in services, out
        assert 'switch.turn_off' in services, (
            'light.turn_off on an area leaves that area switch-configured '
            f'loads on; the switch call is the fix: {out!r}')

    def test_both_calls_name_the_same_area(self) -> None:
        out = G.generate_area_off_action('nowhere')
        assert out.count('area_id: nowhere') == 2, (
            'a switch call aimed at a different area than the light call '
            f'would silently miss the loads it exists to reach: {out!r}')

    def test_a_switch_never_receives_brightness(self) -> None:
        out = G.generate_area_off_action('nowhere')
        switch_block = out[out.index('switch.turn_off'):]
        assert 'brightness_pct' not in switch_block, (
            'a switch service rejects brightness_pct, and a rejected call '
            f'fails the whole action: {switch_block!r}')

    def test_a_template_area_is_inserted_as_written(self) -> None:
        # The docstring promises this, and the runtime-resolved room path
        # depends on it.
        out = G.generate_area_off_action("\"{{ trigger.payload }}\"")
        assert out.count('area_id: "{{ trigger.payload }}"') == 2, out


class TestNoAreaTargetedLightCallStandsAlone:
    """A sweep, so a fourth site added later cannot reintroduce the defect."""

    # Two cases here drove build_room_lighting_scene, whose inputs were the
    # withdrawn press/hold scene ids; the builder is gone. The sweep keeps its
    # purpose by covering the emitters that remain and can still target an
    # area -- shrinking it to one case would quietly end the sweep.
    # build_house_all_off is deliberately not a member: it emits no
    # area-targeted light call, so it would skip every run and pad the
    # sweep with a case that proves nothing.
    @pytest.mark.parametrize("emitted", [
        G.build_room_off({}, {}),
        G.generate_area_off_action('nowhere'),
        G.build_room_off(
            {"Nowhere": [{"entity_id": "light.nowhere",
                          "area_id": "nowhere"}]}, {}),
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
