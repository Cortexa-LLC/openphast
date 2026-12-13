#!/usr/bin/env python3
"""
Landmark→Home Assistant Automation Generator
Converts example.ppj button→macro/scene mappings to HA automation YAML.

Usage:
    python3 tools/generate_automations.py
    python3 tools/generate_automations.py -m tools/example_macros.json \
                                          -d tools/example_devices.json \
                                          -o ha_component/automations/example_automations.yaml

Pipeline:
    example.ppj  ─[parse_landmark.py --macros]─▶  example_macros.json
                                                           │
    example_devices.json ──────────────────────────────── ┤
                                                           ▼
                                              example_automations.yaml
"""

import argparse
import json
import sys
from pathlib import Path
from textwrap import dedent

from _project import project_dir


# ──────────────────────────────────────────────────────────────────────────────
# HA entity naming helpers
# ──────────────────────────────────────────────────────────────────────────────

class UnknownSceneAction(Exception):
    """Raised when a scene's behaviour is not known and must not be guessed.

    Generating automations from a Landmark project can only be as specific as
    the project file. The file records which button references which scene id;
    it does not record what that scene does. Emitting a plausible default here
    produced automations that set real devices to brightnesses no one had
    measured, indistinguishable from extracted ones. Failing loudly keeps the
    gap visible and names the experiment that closes it.
    """


def slugify(name: str) -> str:
    """Convert a display name to a snake_case HA entity slug."""
    return (name.lower()
            .replace(' ', '_')
            .replace('-', '_')
            .replace('/', '_')
            .replace(':', '_')
            .replace("'", '')
            .strip('_'))


def light_entity(name: str) -> str:
    return f"light.{slugify(name)}"


def switch_entity(name: str) -> str:
    return f"switch.{slugify(name)}"


def media_entity(name: str) -> str:
    return f"media_player.{slugify(name)}"


# ──────────────────────────────────────────────────────────────────────────────
# Room → device mapping
# ──────────────────────────────────────────────────────────────────────────────

LIGHTING_TYPES = {'MLC Dimmer', 'MLC Switch', 'MLC Dimmer/Switch'}

# Project load_type values that Home Assistant serves from the switch domain.
# The component decides this, not us: light.py skips an MLC whose cache
# load_type is 'switch' and switch.py claims it, so light.<slug> names nothing
# for those loads.  Everything else is dimmable and stays a light → including
# 'mlv_elv' (magnetic/electronic low voltage), which dims.
SWITCH_LOAD_TYPES = {'switch'}


def lighting_entity(device: dict) -> str:
    """HA entity id for a lighting device, in the domain HA will give it.

    A device with no load_type gets the dimmer default, which is what the
    component assumes when the cache is silent.
    """
    name = device.get('name', '')
    if device.get('load_type') in SWITCH_LOAD_TYPES:
        return switch_entity(name)
    return light_entity(name)


def build_room_lighting_map(devices: list[dict]) -> dict[str, list[str]]:
    """Map room name → list of HA entity IDs for its lighting loads.

    Entities may be in either the light or the switch domain; callers must not
    assume one.  ``generate_light_off_action`` and ``generate_light_on_action``
    split whatever they are handed.
    """
    room_map: dict[str, list[str]] = {}
    for d in devices:
        room = d.get('room', '')
        dtype = d.get('type', '')
        if not room or not any(t in dtype for t in LIGHTING_TYPES):
            continue
        room_map.setdefault(room, [])
        entity = lighting_entity(d)
        if entity not in room_map[room]:
            room_map[room].append(entity)
    return room_map


def build_room_audio_map(devices: list[dict]) -> dict[str, list[str]]:
    """Map room name → list of HA media_player entity IDs."""
    room_map: dict[str, list[str]] = {}
    for d in devices:
        room = d.get('room', '')
        dtype = d.get('type', '')
        dname = d.get('name', '')
        if not room or 'Speaker' not in dtype:
            continue
        room_map.setdefault(room, [])
        entity = media_entity(dname)
        if entity not in room_map[room]:
            room_map[room].append(entity)
    return room_map


# ──────────────────────────────────────────────────────────────────────────────
# Scene zone → HA scene YAML
# ──────────────────────────────────────────────────────────────────────────────

# Maps scene zone action → HA service + data template
ACTION_TO_HA = {
    'all_off':   ('light.turn_off', {}),
    'room_off':  ('light.turn_off', {}),
    'set_level': ('light.turn_on',  {}),   # brightness_pct filled in per scene
    'audio_off': ('media_player.turn_off', {}),
    'intercom':  ('script.example_intercom_activate', {}),
    'relay_toggle': ('switch.toggle', {}),
    'media_play':   ('media_player.media_play', {}),
    'media_pause':  ('media_player.media_pause', {}),
    'media_stop':   ('media_player.media_stop', {}),
    'media_mute':   ('media_player.volume_mute', {'is_volume_muted': True}),
    'media_next_track':     ('media_player.media_next_track', {}),
    'media_previous_track': ('media_player.media_previous_track', {}),
    'media_next_disc':      ('media_player.media_next_track', {}),   # best HA equivalent
    'volume':     ('media_player.volume_up', {}),
    'navigate':   None,   # navigation-only, no HA action
}


# ──────────────────────────────────────────────────────────────────────────────
# Button category assignment
# ──────────────────────────────────────────────────────────────────────────────

# Room name → which rooms' lights to affect
# When a room button is pressed on the nav keypad, it can affect the primary room
# and adjacent spaces (e.g., Dining also covers Breakfast Nook).
# This table describes a fictional example installation.  Site-specific
# values are overridden by $PANJA_PROJECT_DIR/automation_config.json:
#   {"room_light_scope": {...}, "fireplace_switch": "...",
#    "intercom_script": "...", "all_audio_entities": [...]}
ROOM_LIGHT_SCOPE: dict[str, list[str]] = {
    'Dining':       ['Dining', 'Breakfast Nook'],
    'Kitchen':      ['Kitchen'],
    'Living Room':  ['Living Room'],
    'Master Bed':   ['Master Bed'],
    'Master Bath':  ['Master Bath'],
    'Garage':       ['Garage'],
    'Office':       ['Office'],
    'Bonus':        ['Bonus'],
    'Guest Bed':    ['Guest Bed'],
    'Back Yard':    ['Back Yard'],
    'Entry':        ['Entry'],
    'Family Room':  ['Family Room'],
    'Breakfast Nook': ['Breakfast Nook'],
    'Kids Room':    ['Kids Room', 'Kids'],
    'Media Room':   ['Media Room', 'Media'],
}

# Fireplace switch entity in HA
FIREPLACE_SWITCH = 'switch.family_room_fireplace'

# Intercom script — generated as a stub
INTERCOM_SCRIPT = 'script.example_intercom_activate'

# All audio zones media_player entities
ALL_AUDIO_ENTITIES = [
    'media_player.family_room_speaker_pair',
    'media_player.living_room_speaker_pair',
    'media_player.master_bed_speaker_pair',
    'media_player.master_bath_speaker_pair',
    'media_player.kitchen_speaker_pair',
    'media_player.office_speaker_pair',
    'media_player.bonus_speaker_pair',
    'media_player.dining_speaker_pair',
    'media_player.back_yard_speaker_pair',
]


def _load_project_automation_config() -> None:
    """Override the example tables from the project overlay (if configured).

    Optional enrichment, so an unresolved overlay is not fatal here — but it is
    reported, because generating automations against the fictional example
    entity names looks plausible and is useless.
    """
    global FIREPLACE_SWITCH, INTERCOM_SCRIPT, ALL_AUDIO_ENTITIES
    proj = project_dir()
    if proj is None:
        print(
            'NOTE: no project overlay resolved; using example light scopes and '
            'audio entities.\n'
            '      Select one with: python3 tools/use_project.py <name>',
            file=sys.stderr,
        )
        return
    cfg_file = proj / 'automation_config.json'
    if not cfg_file.exists():
        return
    cfg = json.loads(cfg_file.read_text(encoding='utf-8'))
    ROOM_LIGHT_SCOPE.update(cfg.get('room_light_scope', {}))
    FIREPLACE_SWITCH = cfg.get('fireplace_switch', FIREPLACE_SWITCH)
    INTERCOM_SCRIPT = cfg.get('intercom_script', INTERCOM_SCRIPT)
    ALL_AUDIO_ENTITIES = cfg.get('all_audio_entities', ALL_AUDIO_ENTITIES)


_load_project_automation_config()


# ──────────────────────────────────────────────────────────────────────────────
# YAML generation
# ──────────────────────────────────────────────────────────────────────────────

def yaml_indent(text: str, spaces: int = 2) -> str:
    """Indent every line of text by `spaces` spaces."""
    pad = ' ' * spaces
    return '\n'.join(pad + line if line.strip() else line
                     for line in text.splitlines())


def entity_list_yaml(entities: list[str], key: str = 'entity_id') -> str:
    if not entities:
        return f'{key}: []'
    if len(entities) == 1:
        return f'{key}: {entities[0]}'
    lines = [f'{key}:']
    for e in entities:
        lines.append(f'  - {e}')
    return '\n'.join(lines)


def split_by_domain(entities: list[str]) -> tuple[list[str], list[str]]:
    """Partition entity ids into (light domain, switch domain), order kept.

    A room's lighting loads can span both domains, and a service call is
    domain-specific: light.turn_off does not accept a switch entity, and HA
    fails the call rather than skipping that entity, so one switch in the list
    would silently disable the whole action.
    """
    lights = [e for e in entities if e.startswith('light.')]
    switches = [e for e in entities if e.startswith('switch.')]
    return lights, switches


def generate_light_off_action(entities: list[str]) -> str:
    """Turn every given load off, one service call per domain present."""
    if not entities:
        return ''
    lights, switches = split_by_domain(entities)
    blocks = []
    if lights:
        blocks.append(
            '- service: light.turn_off\n'
            f'  {entity_list_yaml(lights)}'
        )
    if switches:
        blocks.append(
            '- service: switch.turn_off\n'
            f'  {entity_list_yaml(switches)}'
        )
    return '\n'.join(blocks)


def generate_light_on_action(entities: list[str], brightness_pct: int) -> str:
    """Set every given load to a scene level, in each load's own domain.

    A switch load has no brightness, so the level is interpreted rather than
    passed through: any level above zero means on, and zero means off.  Sending
    brightness_pct to the switch domain would make the call fail.
    """
    if not entities:
        return ''
    lights, switches = split_by_domain(entities)
    blocks = []
    if lights:
        blocks.append(
            '- service: light.turn_on\n'
            f'  {entity_list_yaml(lights)}\n'
            '  data:\n'
            f'    brightness_pct: {brightness_pct}'
        )
    if switches:
        service = 'switch.turn_on' if brightness_pct > 0 else 'switch.turn_off'
        blocks.append(
            f'- service: {service}\n'
            f'  {entity_list_yaml(switches)}'
        )
    return '\n'.join(blocks)


def generate_area_off_action(area: str) -> str:
    """Turn off an area's lighting in both domains an MLC can land in.

    Home Assistant resolves an area target only to entities in the called
    service's domain, so ``light.turn_off`` on an area leaves that area's
    switch-configured loads on. This is the same defect
    generate_light_off_action() fixes for entity lists, reached by a different
    route -- the area path is used when the room is resolved at runtime, or
    when no entities could be resolved for it.

    ``area`` is inserted as written, so a caller may pass a plain slug or a
    quoted Jinja template.
    """
    return (
        f'- service: light.turn_off\n'
        f'  target:\n'
        f'    area_id: {area}\n'
        f'- service: switch.turn_off\n'
        f'  target:\n'
        f'    area_id: {area}'
    )


def generate_area_on_action(area: str, brightness_pct: int) -> str:
    """Set an area's lighting level, in both domains.

    A switch has no brightness, so the level is interpreted for it exactly as
    generate_light_on_action() does for a switch entity: above zero is on,
    zero is off. brightness_pct is passed only to the light call, because a
    switch service rejects it and a rejected service call fails the whole
    action.
    """
    switch_service = 'switch.turn_on' if brightness_pct > 0 else 'switch.turn_off'
    return (
        f'- service: light.turn_on\n'
        f'  target:\n'
        f'    area_id: {area}\n'
        f'  data:\n'
        f'    brightness_pct: {brightness_pct}\n'
        f'- service: {switch_service}\n'
        f'  target:\n'
        f'    area_id: {area}'
    )


def generate_automation(
    automation_id: str,
    alias: str,
    description: str,
    trigger: str,
    condition: str,
    action: str,
) -> str:
    """Render a complete HA automation YAML block."""
    parts = [
        f'- id: {automation_id!r}',
        f'  alias: {alias!r}',
        f'  description: {description!r}',
        f'  trigger:',
        yaml_indent(trigger, 4),
        f'  condition: {condition}' if condition else None,
        f'  action:',
        yaml_indent(action, 4),
    ]
    return '\n'.join(p for p in parts if p is not None)


def mqtt_trigger(topic: str) -> str:
    return f'- platform: mqtt\n  topic: {topic!r}'


def button_trigger(device_name: str, button_type: str = 'single') -> str:
    """Generate an MQTT trigger for a Landmark keypad button press."""
    topic = f'example/keypad/{slugify(device_name)}/{button_type}'
    return mqtt_trigger(topic)


def all_lights_in_rooms(
    rooms: list[str],
    room_lighting_map: dict[str, list[str]],
) -> list[str]:
    """Return combined list of HA light entities for the given rooms."""
    entities: list[str] = []
    for room in rooms:
        for e in room_lighting_map.get(room, []):
            if e not in entities:
                entities.append(e)
    return entities


# ──────────────────────────────────────────────────────────────────────────────
# Core automation builders
# ──────────────────────────────────────────────────────────────────────────────

def build_house_all_off(room_lighting_map: dict) -> str:
    """macro_id=142 — Turn off every light in the house."""
    all_lights = []
    for lights in room_lighting_map.values():
        for e in lights:
            if e not in all_lights:
                all_lights.append(e)

    action_parts = [generate_light_off_action(all_lights)]
    for audio in ALL_AUDIO_ENTITIES:
        action_parts.append(
            f'- service: media_player.turn_off\n'
            f'  entity_id: {audio}'
        )

    return generate_automation(
        automation_id='landmark_house_all_off',
        alias='Landmark — House All Off',
        description=(
            'Migrated from Landmark macro 142 (0x8e). '
            'Turns off all lighting and audio throughout the house. '
            'Triggered by keypad "House All Off" button.'
        ),
        trigger=button_trigger('house_all_off'),
        condition='',
        action='\n'.join(action_parts),
    )


def build_room_off(room_lighting_map: dict, audio_map: dict) -> str:
    """macro_id=161 — Turn off current room's devices."""
    # Room-off resolves the room at runtime from the MQTT payload, so it
    # cannot use an entity list and must target the area instead. That makes
    # it domain-specific: see generate_area_off_action for why one call per
    # domain is required.
    area = '"{{ trigger.payload }}"'
    action = (
        generate_area_off_action(area)
        + f'\n- service: media_player.turn_off\n'
          f'  target:\n'
          f'    area_id: {area}'
    )

    return generate_automation(
        automation_id='landmark_room_off',
        alias='Landmark — Room Off',
        description=(
            'Migrated from Landmark macro 161 (0xa1). '
            'Turns off all lights and audio in the room whose area_id is sent as the MQTT payload. '
            'Triggered by any keypad "ROOM OFF" button press.'
        ),
        trigger=mqtt_trigger('example/keypad/+/room_off'),
        condition='',
        action=action,
    )


def build_intercom() -> str:
    """macro_id=143 — Activate house intercom."""
    action = dedent("""\
        - service: script.example_intercom_activate
          data: {}
        - service: notify.mobile_app_example
          data:
            title: "Intercom"
            message: "Someone pressed the intercom button"
    """).rstrip()

    return generate_automation(
        automation_id='landmark_intercom',
        alias='Landmark — Intercom Activate',
        description=(
            'Migrated from Landmark macro 143 (0x8f). '
            'Activates house intercom when keypad INTERCOM button is pressed.'
        ),
        trigger=button_trigger('intercom'),
        condition='',
        action=action,
    )


def build_room_lighting_scene(
    button_name: str,
    press_scene_id: int | None,
    hold_scene_id: int | None,
    scenes: dict,
    room_lighting_map: dict,
) -> list[str]:
    """Build the automations for whichever of press/hold are set.

    Call it with one at a time. Passing both is well defined -- the body
    loops over the pair, and this module's tests cover a direct call with
    both set -- but it is a trap: this function raises
    ``UnknownSceneAction`` as soon as EITHER trigger is unmeasured, past its
    own ``return``, so a call given both silently loses a fully measured
    trigger whenever its sibling is unmeasured. That is why the only caller
    passes one per call.
    """
    automations = []
    rooms = ROOM_LIGHT_SCOPE.get(button_name, [button_name])
    slug = slugify(button_name)

    for scene_id, trigger_type, trigger_topic in [
        (press_scene_id, 'short press', f'example/keypad/{slug}/single'),
        (hold_scene_id,  'hold',        f'example/keypad/{slug}/hold'),
    ]:
        if scene_id is None:
            continue
        scene_info = scenes.get(str(scene_id), {})
        # A scene id is a bare number in the .ppj: the file does not say what
        # the scene does or how bright it is. This used to default to
        # set_level at 50%, which emitted a confident brightness nobody had
        # measured -- an invented value that looked extracted once it reached
        # a Home Assistant automation. Refuse instead.
        why = None
        if 'action' not in scene_info:
            why = 'no measured action'
        elif scene_info['action'] == 'set_level' and 'level_pct' not in scene_info:
            # Only a level-setting scene needs a level: demanding one for an
            # off action would reject a scene that is fully specified.
            why = 'a set_level action but no measured level'
        if why is not None:
            raise UnknownSceneAction(
                f'scene {scene_id} (0x{scene_id:02x}), referenced by the '
                f'"{button_name}" button on {trigger_type}, has {why}. '
                f'Extraction reports which button reaches a scene, not what '
                f'the scene does. Determine it by controlled change -- set '
                f'that scene to a distinctive level in Landmark, save, and '
                f'diff the two project files -- then put the measured value '
                f'in the macros file. Guessing it here would set real lights '
                f'to a made-up brightness.'
            )
        action_type = scene_info['action']
        level_pct = scene_info.get('level_pct')
        scene_name = scene_info.get('name', f'Scene {scene_id}')

        entities = all_lights_in_rooms(rooms, room_lighting_map)
        if not entities:
            # Fallback: use area-based targeting
            area_entities_yaml = f'target:\n  area_id: {slug}'

        automation_id = f'landmark_{slug}_{trigger_type.replace(" ", "_")}'
        alias = f'Landmark — {button_name} ({trigger_type})'
        description = (
            f'Migrated from Landmark macro {scene_id} (0x{scene_id:02x}). '
            f'{scene_name}. Triggered by {trigger_type} of keypad "{button_name}" button.'
        )

        if action_type in ('set_level',):
            if entities:
                action = generate_light_on_action(entities, level_pct)
            else:
                action = generate_area_on_action(slug, level_pct)
        elif action_type in ('room_off', 'all_off'):
            if entities:
                action = generate_light_off_action(entities)
            else:
                action = generate_area_off_action(slug)
        else:
            continue   # Skip non-lighting scenes in this pass

        automations.append(generate_automation(
            automation_id=automation_id,
            alias=alias,
            description=description,
            trigger=mqtt_trigger(trigger_topic),
            condition='',
            action=action,
        ))

    return automations


def build_fireplace_automation() -> str:
    """Fireplace toggle — macro_id=180/181."""
    action = (
        '- service: switch.toggle\n'
        f'  entity_id: {FIREPLACE_SWITCH}'
    )
    return generate_automation(
        automation_id='landmark_fireplace_toggle',
        alias='Landmark — Fireplace Toggle',
        description=(
            'Migrated from Landmark macro 180/181. '
            'Toggles the family room fireplace relay.'
        ),
        trigger=button_trigger('fireplace'),
        condition='',
        action=action,
    )


def build_audio_off_automation(audio_map: dict) -> str:
    """Audio Off — macro_id=157."""
    all_audio = list(ALL_AUDIO_ENTITIES)
    action_parts = []
    for e in all_audio:
        action_parts.append(f'- service: media_player.turn_off\n  entity_id: {e}')

    return generate_automation(
        automation_id='landmark_audio_off',
        alias='Landmark — Audio Off',
        description=(
            'Migrated from Landmark macro 157 (0x9d). '
            'Turns off all audio zones throughout the house.'
        ),
        trigger=button_trigger('audio_off'),
        condition='',
        action='\n'.join(action_parts),
    )


# ──────────────────────────────────────────────────────────────────────────────
# Main entry
# ──────────────────────────────────────────────────────────────────────────────

HEADER = """\
# ══════════════════════════════════════════════════════════════════════════════
# example Home — HA Automations  (migrated from Landmark)
# Generated by tools/generate_automations.py
#
# Source:   Landmark/Projects/example/example.ppj
# Macros:   tools/example_macros.json
# Devices:  tools/example_devices.json
#
# Migration notes:
#   • Macro IDs 142, 143, 161 are confirmed from binary anchor analysis.
#   • Light brightness levels (30%, 100%) are inferred from Landmark button
#     press/hold semantics (short-press = dim, hold = full/alt scene).
#     Tune brightness_pct values to match original Landmark presets.
#   • MQTT topics follow: example/keypad/<button_slug>/<press_type>
#     Integrate with HA MQTT broker or adapt to your keypad integration.
#   • Audio entity IDs use the HA Speaker Pair convention; update to match
#     your actual media_player entity names.
#   • The example_intercom_activate script is a stub — implement per your
#     intercom hardware (SIP, Doorbird, Commax, etc.).
# ══════════════════════════════════════════════════════════════════════════════

"""


def generate(macros_path: str, devices_path: str, output_path: str) -> None:
    macros_data = json.loads(Path(macros_path).read_text())
    devices_data = json.loads(Path(devices_path).read_text())

    devices = devices_data.get('devices', devices_data)  # handle both formats
    room_lighting_map = build_room_lighting_map(devices)
    audio_map = build_room_audio_map(devices)
    scenes = macros_data.get('scenes', {})
    buttons = macros_data.get('buttons', [])

    all_automations: list[str] = []

    # ── 1. House-level controls ──────────────────────────────────────────────
    all_automations.append(
        '# ── House-Level Controls ─────────────────────────────────────────────────────'
    )
    all_automations.append(build_house_all_off(room_lighting_map))
    all_automations.append('')
    all_automations.append(build_room_off(room_lighting_map, audio_map))
    all_automations.append('')
    all_automations.append(build_intercom())
    all_automations.append('')
    all_automations.append(build_audio_off_automation(audio_map))
    all_automations.append('')
    all_automations.append(build_fireplace_automation())

    # ── 2. Room lighting scenes ──────────────────────────────────────────────
    all_automations.append('')
    all_automations.append(
        '# ── Room Lighting Scenes ────────────────────────────────────────────────────'
    )
    # Select every button that actually points at a scene.  The filter here
    # used to read `press_scene_info` / `hold_scene_info`, keys the extractor
    # stopped writing when the invented SCENE_SEMANTICS table was removed --
    # so it matched nothing, every time, and this heading was printed over an
    # empty section.  That reads as "no room lighting buttons here", which is
    # false: the buttons are in the extraction with real scene ids.  What is
    # missing is what a scene DOES, which a .ppj never says.
    room_buttons = [
        b for b in buttons
        if b.get('press_scene') is not None or b.get('hold_scene') is not None
    ]
    unmeasured: list[str] = []
    for btn in sorted(room_buttons, key=lambda b: b['name']):
        # ONE TRIGGER AT A TIME, deliberately.  build_room_lighting_scene
        # builds press and hold in a single loop and raises as soon as either
        # is unmeasured, discarding whatever it had already appended for the
        # other.  Driving it once per button therefore threw away a fully
        # measured press automation whenever the same button's hold was
        # unmeasured, and then reported the whole button as unmeasured,
        # listing both scene ids -- the same "silently absent" failure this
        # block exists to prevent, one trigger over.
        for trigger, scene_id in (('press', btn.get('press_scene')),
                                  ('hold', btn.get('hold_scene'))):
            if scene_id is None:
                continue
            try:
                automations = build_room_lighting_scene(
                    button_name=btn['name'],
                    press_scene_id=scene_id if trigger == 'press' else None,
                    hold_scene_id=scene_id if trigger == 'hold' else None,
                    scenes=scenes,
                    room_lighting_map=room_lighting_map,
                )
            except UnknownSceneAction:
                # Report it rather than skipping it.  A trigger silently
                # absent from the output is indistinguishable from one that
                # does not exist.  Only the button, the trigger and its scene
                # id go here: the exception explains itself at length, and
                # repeating that paragraph once per line would bury the list.
                unmeasured.append(
                    f"#   {btn['name']} -- {trigger} scene {scene_id}")
                continue
            for auto in automations:
                all_automations.append(auto)
                all_automations.append('')
    if unmeasured:
        all_automations.append(
            '# Not generated -- a .ppj records a scene as a bare id and never says'
        )
        all_automations.append(
            '# what the scene does.  Recovering that needs a controlled change in'
        )
        all_automations.append(
            '# Landmark (set one scene to a distinctive level, save, diff), not a'
        )
        all_automations.append(
            '# lookup table.  Until then these buttons are listed, not guessed:'
        )
        all_automations.extend(unmeasured)
        all_automations.append('')

    # Buttons the extractor would not identify.  A name matches many records
    # in a .ppj -- once per page, menu reference and label mentioning it --
    # and when those candidates disagree about the scene ids, parse_ppj_macros
    # reports the disagreement instead of picking by file offset.  Such names
    # never reach `buttons`, so reading only `buttons` drops them silently:
    # the same failure as the empty section above, one level up.  An output
    # that is quietly short reads as "no such button here", when the truth is
    # "dozens of candidate records and no way yet to tell them apart".
    ambiguous = macros_data.get('ambiguous_buttons', [])
    if ambiguous:
        all_automations.append(
            '# Not generated -- the project holds several records for each of these'
        )
        all_automations.append(
            '# names and they disagree about the scene id, so which one a keypad'
        )
        all_automations.append(
            '# uses is unknown.  Picking by file position would be a guess wearing'
        )
        all_automations.append(
            '# the clothes of a measurement.  Resolving this needs the'
        )
        all_automations.append(
            '# button-to-keypad binding, which is not decoded:'
        )
        for amb in sorted(ambiguous, key=lambda b: b['name']):
            ids = ', '.join(str(i) for i in amb.get('scene_ids', []))
            all_automations.append(
                f"#   {amb['name']} -- {amb.get('resolving_count')} of "
                f"{amb.get('candidate_count')} records resolve, to scenes {ids}"
            )
        all_automations.append('')

    # Write output
    content = HEADER + '\n'.join(all_automations) + '\n'

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content)
    print(f"[OK] Generated {len([a for a in all_automations if a.startswith('- id:')])} automations",
          file=sys.stderr)
    print(f"[OK] Written to {output_path}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(
        description='Generate HA automations from Landmark macro/scene data'
    )
    parser.add_argument(
        '-m', '--macros',
        default='tools/example_macros.json',
        help='example_macros.json produced by parse_landmark.py --macros'
    )
    parser.add_argument(
        '-d', '--devices',
        default='tools/example_devices.json',
        help='example_devices.json produced by parse_landmark.py'
    )
    parser.add_argument(
        '-o', '--output',
        default='ha_component/automations/example_automations.yaml',
        help='Output YAML path'
    )
    args = parser.parse_args()
    generate(args.macros, args.devices, args.output)


if __name__ == '__main__':
    main()
