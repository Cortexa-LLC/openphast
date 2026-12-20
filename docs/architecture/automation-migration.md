# Landmark → Home Assistant Automation Migration

**Project:** example Home  
**Source system:** PHAST Landmark v1.x  
**Target system:** Home Assistant (HA)  
**Date:** 2026-04-17  

---

> ## ⚠ Withdrawn in part — the button→scene decode in this document is false
>
> **Everything below about reading a button's press and hold scene from the
> DWORDs after its name is withdrawn**, including the field-interpretation
> table, the "confirmed via direct binary analysis" claim, and every automation
> generated from them.
>
> A controlled change in the Landmark editor refuted it: one push action was
> added to a named menu and the project saved, and every record of that shape
> stayed byte-identical at identical offsets while the action was written
> almost a megabyte away as a command frame — owner container, object id,
> command number, payload. **A button's action is not stored beside its name.**
>
> See `landmark-file-format.md` → *Keypad button names, and why a match is
> neither a button nor an action* for the measurement and for what would
> actually decode a button action (the container-to-keypad binding, which is
> not decoded).
>
> This document is kept as the record of how the migration was first attempted.
> Do not use its button tables as a specification, and do not regenerate
> automations from them: they point real devices at numbers that were never
> scene ids.

---

## Overview

This document describes the reverse-engineering and migration of automation
programming from the Landmark home-control system (stored in `example.ppj`)
to Home Assistant automations.

---

## Landmark Project File Format

### File Types

| Extension | Description |
|-----------|-------------|
| `.ppj`    | Project file — contains device instances, button layouts, macro/scene assignments, and keypad programming. 1.2 MB binary file. |
| `.ppd`    | Programming data — IR device driver codes, audio firmware, and device-type catalog. Used for PPD compatibility and IR blasting. |

### PPJ Binary Layout

The example.ppj file (0x12E5CD bytes) contains several interleaved sections:

```
Offset       Size     Description
──────────── ──────── ────────────────────────────────────────────────────────
0x0000       0x0100   File header (version, magic: 0xfedcba09 at 0x08, room count)
0x0100       0x04F0   Room and floorplan layout data (positions, zone refs)
0x04F0       0x1400   Keypad button records — AV navigation (MUSIC, LIGHTS, EXIT)
0x1400       0x19B0   Device zone table and keypad region padding
0x19B0       0x2AE6   Primary lighting nav keypad buttons (ROOM OFF, INTERCOM, rooms)
0x2AE6       0x7C2F   AV transport and source selection button records
0x7C2F       0x92E0   Additional keypad button sets (other rooms/zones)
0x9C980      0x9CDB0  Section directory index
0x9CB00      0x9CC00  Landmark UI section names ("House Modes", "Macros", etc.)
0xDD000      0xE2000  Device command block ("Default" scheduling macro)
0xDF000      0xE2000  Zone preset command sequences ([0, 16, zone_id, preset] tuples)
```

### Button Record Format

Button records use a length-prefixed string format:

```
Offset  Size   Field
──────── ────── ───────────────────────────────────────────────────
+0x00    4      name_len  (u32 LE, includes null terminator)
+0x04    …      name      (ASCII, null-terminated, name_len bytes)
+name_len+4  32+  8 DWORD fields containing action types and scene zone IDs
```

**Field interpretation (8 DWORDs after name): WITHDRAWN.**

The table that stood here mapped a "button type" in field[0] to the field
positions holding the press and hold scene. It was refuted by controlled
change (see the banner at the top of this document) and has been removed
rather than left to be read as a specification. What those eight fields do
hold is not known.

### Scene Zone ID Scheme

Landmark uses a sequential internal zone numbering that differs between the
PPD hardware address space and the PPJ programming zone space:

| Range        | Hex        | Meaning |
|-------------|-----------|---------|
| 57–83        | 0x39–0x53 | Physical lighting circuit zones (MLC Dimmer channels) |
| 87–140       | 0x57–0x8C | Keypad button layout zones |
| 141–181      | 0x8D–0xB5 | Scene/macro trigger zones (automation presets) |
| 162–215      | 0xA2–0xD7 | Room context zones (AV/navigation) |
| 400–500      | 0x190–0x1F4 | Audio zone IDs |
| 1000–1010    | 0x3E8–0x3F2 | Special AV device zones |

---

## Confirmed Binary Anchors — WITHDRAWN

Three button→scene mappings were listed here as "confirmed via direct binary
analysis". They were not. Every row's own evidence column read *"Confirmed from
task brief"* — that is, confirmed against the document that asserted them,
which is circular. The scene ids came from the withdrawn decode (see the banner
at the top), and the offsets were first-match-by-file-position, which the
extractor itself no longer treats as meaningful: a generic button name occurs
in the tens or hundreds across a project.

None of the three is restated here as confirmed. What a button does is
recoverable only by reading the command frames an action list holds and
resolving the container that owns them back to a keypad — a binding that is
not decoded. The frame format itself is in `landmark-file-format.md`.

---

## Macro/Scene Zone Mapping — WITHDRAWN

A table of scene ids stood here, twenty rows giving each id a name, a type, an
action and a level percentage — seventeen marked *Inferred*, three marked
✅ Confirmed. Every row came from the withdrawn decode. The ids were read out
of the DWORDs following a button name, and the percentages from the press/hold
convention that the controlled change in the banner above refuted. The three
Confirmed rows were the binary anchors struck in the section above, whose
evidence column cited the brief that asserted them.

Nothing replaces it. A scene id is assigned per Landmark project, and what a
scene does is recoverable only by controlled change: set one scene to a
distinctive level in Landmark, save, and diff the project file.

---

## Button → Scene → HA Automation Mapping — WITHDRAWN

Two tables stood here: a house-level one pairing each keypad button with a
press scene and a hold scene, and a room-lighting one giving the shape of a
per-room press/hold pair. Both state the button→scene binding this document
withdraws, so both are struck.

`tools/generate_automations.py` still emits automations named for these
buttons, but it keys them on the **button name** alone and asserts nothing
about scenes or levels — see the header it writes into its output. The binding
from a button to what Landmark actually ran is not decoded;
`landmark-file-format.md` records what would decode it.

---

## Tool Pipeline

```
example.ppj
    │
    ├─[tools/parse_landmark.py --macros]──────────────────▶ tools/example_macros.json
    │                                                               │
    ├─[tools/parse_landmark.py --ppj/--ppd]───────────────▶ tools/example_devices.json
    │                                                               │
    └──────────────────────────────────────────────────────────────┘
                                                                    │
                                              [tools/generate_automations.py]
                                                                    │
                                                                    ▼
                                        ha_component/automations/example_automations.yaml
```

### Commands

```bash
# Extract scene/macro mappings
python3 tools/parse_landmark.py \
    --ppj Landmark/Projects/example/example.ppj \
    --macros \
    -o tools/example_macros.json

# Extract device list (if not already present)
python3 tools/parse_landmark.py \
    --ppj Landmark/Projects/example/example.ppj \
    -o tools/example_devices.json

# Generate HA automations
python3 tools/generate_automations.py \
    -m tools/example_macros.json \
    -d tools/example_devices.json \
    -o ha_component/automations/example_automations.yaml
```

---

## HA Integration Notes

### MQTT Topics

Automations expect keypad presses published to:
```
example/keypad/<button_slug>/<press_type>
```

Examples:
```
example/keypad/house_all_off/single
example/keypad/dining/single
example/keypad/dining/hold
example/keypad/intercom/single
example/keypad/+/room_off        ← wildcard, payload = area_id
```

Adapt to your HA MQTT integration, ESPHome keypad firmware, or physical keypad bridge.

### Entity Naming

Light entities follow the convention `light.<slugified_device_name>`.
For example:
- "Parlour Cans" → `light.parlour_cans`
- "Parlour Chandelier" → `light.parlour_chandelier`

Update entity IDs in the YAML to match your actual HA configuration using
`grep -n "light\." ha_component/automations/example_automations.yaml`.

### Room Off Dynamic Targeting

The "ROOM OFF" automation uses an MQTT payload-driven area_id:
```yaml
action:
  - service: light.turn_off
    target:
      area_id: "{{ trigger.payload }}"
```
Ensure keypads publish the HA area_id (snake_case room name) as payload when
ROOM OFF is pressed.

### Intercom

The `script.example_intercom_activate` is a stub. Implement based on your
intercom hardware:
- **SIP/VoIP:** Call a SIP extension via the VoIP integration
- **Doorbird:** Use the Doorbird integration's ring/open actions  
- **ESPHome:** Fire an ESPHome script on the intercom MCU

### Fireplace

The fireplace is connected to a relay card. The automation uses:
```yaml
service: switch.toggle
entity_id: switch.family_room_fireplace
```
Verify the relay entity ID in HA Devices & Entities.

---

## Known Limitations

1. **What a button or a scene does is not decoded.** That is the gap the
   withdrawn decode claimed to close. Reading a button's action means reading
   the command frames an action list holds and resolving the container that
   owns them back to a keypad; that binding is undecoded, so no scene id,
   level or button→scene row in this repo rests on a measurement. See
   `landmark-file-format.md`.

2. **Exact light levels:** Landmark stores preset brightness in device-side
   programming that the commercial PC software decodes and this repo cannot.
   No percentage here was read out of a project file.

3. **Multi-keypad same-button:** a known button name occurs at many offsets in
   one project, one per keypad that carries it and more besides.
   `parse_ppj_macros` reports **every** occurrence — a count and the offsets,
   per name, under `button_name_occurrences` — and makes no claim about which
   occurrence belongs to which keypad. It once kept only the first, which
   dropped the rest silently; resolving an occurrence to a keypad needs the
   container binding in item 1.

4. **Audio zone routing:** The Landmark audio switcher matrix (16×16) mapping
   cannot be recovered without the AV zone definition section, which requires
   further binary analysis of offsets 0x400–0x2700 in the PPJ.

---

## Files Changed

| File | Description |
|------|-------------|
| `tools/parse_landmark.py` | Extended with `--macros` flag and PPJ scene extraction |
| `tools/example_macros.json` | **Does not exist.** It held the withdrawn button→scene mappings; the extractor now reports only where known button names occur. |
| `tools/generate_automations.py` | New tool: converts macros + devices → HA YAML |
| `ha_component/automations/example_automations.yaml` | **Not in the repo** — the default path the tool writes to. It holds 5 automations: the five house-level ones. The 37 this row claimed counted the room-lighting scenes, which came from the withdrawn decode and are no longer generated at all. |
| `docs/architecture/automation-migration.md` | This document |
