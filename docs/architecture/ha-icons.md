# HA Entity Icon Mapping — Panja Bridge

**Date:** 2026-04-17  
**Status:** Implemented

---

## Summary

Each `panja_bridge` entity class exposes a `_attr_icon` that maps the physical AMX/Panja
device type to the most semantically appropriate [Material Design Icons (MDI)][mdi] name.
HA renders MDI icons natively — no image file assets are needed in the integration.

---

## Mapping Table

| Platform | Class | Device Types | `_attr_icon` | Rationale |
|---|---|---|---|---|
| `event` | `PanjaKeypardEvent` | IMS (type 10) | `mdi:gesture-tap-button` | IMS = simple button-only wall keypad; gesture-tap-button conveys "press a button" |
| `event` | `PanjaKeypardEvent` | DMS (type 20) | `mdi:monitor-dashboard` | DMS = keypad with built-in LCD display; monitor-dashboard conveys a small screen + controls |
| `switch` | `PanjaRelaySwitch` | RL6 / RL8 (type 27) | `mdi:electric-switch` | Relay = electrically-switched circuit; electric-switch is the literal MDI match |
| `media_player` | `PanjaAudioSwitcher` | AS8 (type 23) / AS16 (type 34) | `mdi:audio-video` | Audio switcher routes audio+video signals between zones; audio-video is MDI's matrix-switcher symbol |
| `light` | `PanjaMlcLight` | MLC (type 35) | `mdi:brightness-6` | MLC dimmer controls brightness level; brightness-6 conveys a dimmer at mid-point |

---

## How the Icon Is Set

### Class-level (single icon for entire entity type)

For `switch`, `media_player`, and `light` the icon is constant and is set as a class
attribute so HA never calls an instance method:

```python
class PanjaRelaySwitch(SwitchEntity):
    _attr_icon = "mdi:electric-switch"
```

### Instance-level (icon depends on device subtype)

For `event`, IMS and DMS are both `PanjaKeypardEvent` instances but carry different
icons because they are physically different hardware.  The icon is set in `__init__`
based on `device_type`:

```python
self._attr_icon = (
    "mdi:monitor-dashboard" if device_type == DEVICE_TYPE_DMS
    else "mdi:gesture-tap-button"
)
```

---

## Icon Candidates Considered

| Device | Candidates evaluated | Chosen | Reason |
|---|---|---|---|
| IMS keypad | `mdi:keyboard`, `mdi:gesture-tap-button`, `mdi:remote` | `mdi:gesture-tap-button` | Captures "press a discrete button"; keyboard implies text input |
| DMS keypad | `mdi:gesture-tap-button`, `mdi:monitor-dashboard`, `mdi:tablet` | `mdi:monitor-dashboard` | DMS has an LCD screen with menu navigation |
| RL relay | `mdi:toggle-switch`, `mdi:electric-switch`, `mdi:power-plug` | `mdi:electric-switch` | Relays are wired switching elements, not consumer-facing toggle switches |
| AS8/AS16 | `mdi:speaker-multiple`, `mdi:audio-video`, `mdi:matrix` | `mdi:audio-video` | Closest MDI symbol for an AV matrix switcher |
| MLC dimmer | `mdi:lightbulb`, `mdi:brightness-6`, `mdi:tune` | `mdi:brightness-6` | Specifically communicates "adjustable brightness" rather than a generic bulb |

---

## Reference: Extracted Landmark Icons

The Panja Landmark Designer application (`Landmark.exe`) embeds 24×24 bitmap icons for
each device type.  These were extracted as a reference archive; they are **not** used by
the HA integration (MDI icons are preferred).

Extraction procedure and the device → bitmap ID correlation are documented in
[`Landmark/icons/README.md`](../../Landmark/icons/README.md).

Key correlation (via `System Items` table in `Landmark.mdb`):

| Device | Landmark ItemID | PHASTObjectTypeID | PE BitmapID |
|---|---|---|---|
| IMS keypad | 2177 | 1004 | 1004 ✓ |
| DMS keypad | 2262 | 1046 | 1046 ✓ |
| RL8 Relay Card | 2179 | 2006 | 2006 ✓ |
| AS8 Audio Switcher | 2318 | 2057 | 2057 ✓ |
| AS16 Audio Switcher | 2171 | 2058 | 2057 (proxy — 2058 absent in PE) |
| AMP8 Amplifier | 2205 | 2023 | 2023 ✓ |
| MLC Dimmer/Switch | 2446 | 2018 | 2032 (proxy — 2018 absent; used PHAST Smart Dimmer icon) |

The extracted PNGs live in `Landmark/icons/`:

```
Landmark/icons/
├── ims-keypad.png          # BMP 1004 (IMS keypad)
├── dms-keypad.png          # BMP 1046 (DMS keypad)
├── rl8-relay.png           # BMP 2006 (RL8 relay card)
├── as8-audio-switcher.png  # BMP 2057 (AS8)
├── as16-audio-switcher.png # BMP 2057 (proxy for AS16)
├── amp8-amplifier.png      # BMP 2023 (AMP8)
├── mlc-dimmer.png          # BMP 2032 (PHAST Smart Dimmer — proxy for MLC)
└── README.md               # Full extraction notes
```

[mdi]: https://materialdesignicons.com/
