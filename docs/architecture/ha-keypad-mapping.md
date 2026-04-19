# HA Device Mapping for Panja/AMX Keypads

**Status:** Architecture Decision  
**Date:** 2026-04-16  
**Source:** ChatGPT architectural analysis + HomeControl project context

---

## Summary

Home Assistant has **no native "keypad" platform** equivalent to the AMX/Phast IMS/DMS
model. The correct pattern is to treat keypads as **event-driven UI surfaces**, not
as collections of static button entities.

---

## Panja Keypad Characteristics

- **IMS (Intelligent Multi-Bus Switch)**: Physical multi-button keypad, button press/release
- **DMS (Display Multi-Bus Switch)**: Like IMS plus an LCD display showing menu pages
- Both devices are **stateful UI surfaces** with dynamic context (pages), not fixed-function buttons

This is fundamentally different from HA's entity model which assumes **stable capabilities**,
not dynamic UI surfaces.

---

## HA Primitive Mapping

### 1. `event` entity (primary — already implemented)

- One `event` entity per physical keypad device (IMS or DMS)
- Fires `button_press` / `button_release` events carrying `{"button": N}`
- This is how ZHA, Z-Wave JS, ESPHome model multi-button remotes
- **Recommended for automation triggers**

```yaml
trigger:
  - platform: event
    event_type: panja_bridge_event
    event_data:
      device_id: "..."
      event_type: button_press
      button: 3
```

### 2. `select` entity (future — DMS page/menu state)

- One `select` entity per DMS keypad showing current menu page
- Options: the Phast page names from Landmark config
- Required for context-aware button interpretation
  - Button 2 on "Source" page ≠ Button 2 on "Volume" page

```
select.kitchen_dms_page:
  options: [Home, Source, Volume, Lighting]
  state: Source
```

### 3. `sensor` / attributes (future — LED feedback state)

- LED backlight state tied to system state (relay on/off, source selected)
- Can be modelled as attributes on an existing sensor or as binary_sensors
- Attribute approach is cleaner for large keypads with many LEDs

```
sensor.kitchen_keypad_state:
  attributes:
    button_1_led: true
    button_2_led: false
```

---

## What NOT to do

**One entity per button** — avoid:

```
# BAD — entity explosion, no page context
button.kitchen_keypad_1
button.kitchen_keypad_2
button.kitchen_keypad_3
```

Problems:
- Entity count explosion (IMS has 20+ buttons)
- No concept of page/context
- Doesn't map to the Phast menu model

---

## Current Implementation (v1)

```
Device: Panja IMS <node_id>
  Entities:
    - event.panja_ims_N   ← fires button_press/button_release
```

Wire protocol event format for IMS/DMS:
```json
{"type":"event","device_type":10,"node_id":2,"function":2,"data":[<state>,<button_id>]}
```
Where `state` = `KEY_STATE_PRESS` (0x01) or `KEY_STATE_RELEASE` (0x00).

---

## Planned v2 (post-Landmark import)

Once Landmark `.lnd` file is parsed to extract page/button definitions:

```
Device: Kitchen IMS Keypad
  Entities:
    - event.kitchen_keypad_button    ← press/release with button + page context
    - select.kitchen_keypad_page     ← current DMS menu page
```

Automation pattern:
```yaml
trigger:
  platform: event
  event_type: panja_bridge_keypad
  event_data:
    button: 2
    page: source_select
action:
  service: media_player.select_source
  target:
    entity_id: media_player.kitchen
  data:
    source: Sonos
```

---

## Precedent in Other Integrations

| Integration    | Pattern Used                              |
|----------------|-------------------------------------------|
| ZHA            | `event` + `binary_sensor` per button      |
| Z-Wave JS      | `event` entity per device                 |
| ESPHome        | `event` entities for remotes              |
| Lutron Pico    | `event` per remote                        |

The `event` entity approach aligns with HA best practices for multi-button remotes.

---

## References

- [HA event entity docs](https://developers.home-assistant.io/docs/core/entity/event)
- `ha_component/panja_bridge/event.py`
- `ha_component/panja_bridge/const.py` — `KEYPAD_DEVICE_TYPES`
