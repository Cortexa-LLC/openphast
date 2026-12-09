# Landmark Software — PPJ/PPD Binary File Format

**Status:** Reverse-engineered (2026-04-17)  
**Project:** example  
**Files analysed:** `example.ppj` (1.2 MB), `example.ppd` (73 KB), backup copies for differential analysis.

---

## Overview

Landmark uses two companion binary formats:

| Extension | Purpose | Magic bytes |
|-----------|---------|-------------|
| `.ppd` | Device type catalog (templates) | `09 BA DC FE` at offset 0 |
| `.ppj` | Project file (installed devices, rooms, floor plans) | `09 BA DC FE` at offset 8 |

All multi-byte integers are **little-endian**.  
Strings are **length-prefixed** (`u32` byte count including the null terminator) followed by the null-terminated ASCII/Latin-1 string.

---

## PPD — Device Catalog Format

### Overall Layout

```
Offset  Size  Description
------  ----  -----------
0x0000     4  Magic: 09 BA DC FE
0x0004     4  Version / flags (0x6262 in example)
0x0008     4  Unknown counter (0xc1 = 193)
0x000C     4  Unknown (0x19 = 25)
0x0010     4  num_categories (7)
0x0014    12  Unknown header fields
0x0020   var  Category entries (num_categories × variable-length records)
0x00D5    16  Section header:
               [total_count u32] [u32] [u32] [num_categories u32]
0x00E5    16  [num_device_types u32] [u32] [u32] [u32]  (0x81=129 in example)
0x00F5   var  Device type entries (num_device_types × variable-length records)
```

### Category Entry Structure

Each category entry immediately follows the previous one:

```
Offset  Size  Description
------  ----  -----------
  0      4+n  Length-prefixed string: [str_len u32][name bytes][null]
  4+n    4    Category val1 (used as cat_id key in device records)
  8+n    4    Unknown u32
 12+n    4    Unknown u32
```

**Category val1 → name mapping (example):**

| val1 | Category name |
|------|--------------|
| 1    | Lighting |
| 4    | Accessories |
| 5    | Security |
| 6    | Audio / Video |
| 8    | Temperature |
| 9    | Control |

### Device Type Entry Structure

```
Offset  Size  Description
------  ----  -----------
  0      4    Lead u32 (usually 0 or 1; non-zero/non-one values indicate extended blob)
  4    varies Length-prefixed name string (repeated 3×)
  4+3s   4    blob_len u32
  8+3s   n    Variable binary blob (n = blob_len bytes)
              Standard entries: blob_len=1, blob=[0x00]
              Extended entries: larger blob with binary data
 8+3s+n  4    type_id  u32  — Landmark type identifier
12+3s+n  4    cat_id   u32  — Category identifier (matches a category val1)
16+3s+n  4    type_id2 u32  — Secondary type identifier
20+3s+n  4    flags1   u32
24+3s+n  4    flags2   u32
28+3s+n 12    Trailing bytes (often zeros, sometimes non-zero)
```

Where `s` = size of one string including its 4-byte length prefix.

**Total footer size** for standard entries (blob_len=1):
`4(blob_len) + 1(blob) + 4+4+4+4+4+12 = 37 bytes`

### Known Device Type IDs (example PPD)

| type_id | Category      | Name |
|---------|--------------|------|
| 2171    | Lighting      | Card Cage |
| 2177    | Audio / Video | 16 x 16 Audio Switcher |
| 2179    | Audio / Video | Gas Fireplace |
| 2188    | Accessories   | Relay Card |
| 2189    | Lighting      | MLC Dimmer/Switch |
| 2190    | Control       | DMS Keypad |
| 2247    | Audio / Video | Contact Switch Card |
| 2262    | Audio / Video | Speaker Pair |
| 2263    | Audio / Video | 7 Button LCD Keypad |
| 2293    | Audio / Video | PHAST Television Controller |
| 2383    | Audio / Video | IR Projector (extended entry) |
| 5011    | Lighting      | Generic Audio Input |

---

## PPJ — Project File Format

### Overall Layout

```
Offset  Size  Description
------  ----  -----------
0x0000     4  Unknown u32 (0xE5 = 229 in example)
0x0004     4  Unknown u32 (0x01)
0x0008     4  Magic: 09 BA DC FE
0x000C     4  Unknown u32 (0x04)
0x0010    12  Unknown header fields
0x001C    var Project metadata (name, location strings, coordinates)
~0x00E5  var  Floor plan sections
var       var Device configuration section
```

### Floor Plan Sections

Each floor plan view (Equipment, Main, Exterior, etc.) contains:

```
[section_prefix u32...]                 — section header bytes
[name_len u32] [view_name\0]            — e.g. "Equipment\0" (len=10)
[path_len u32] [bmp_path\0]             — full path to background BMP
[room records...]                       — room entries for this view
```

Each room record within a floor plan:
```
[section_type_id u32]                   — room type (0xB7–0xBE range)
[room_section_id u32]                   — sequential room ID (0x90, 0x91, ...)
[flags u32]
[zeros u32×2]
[name_len u32] [room_name\0]            — e.g. "Dining\0"
[additional metadata...]                — image refs, layout info
```

**Room section IDs (example):**

| room_section_id | Room name |
|----------------|-----------|
| 0x90 = 144 | Dining |
| 0x91 = 145 | Garage |
| 0x92 = 146 | Kitchen |
| 0x93 = 147 | Living Room |
| 0x94 = 148 | Office |
| 0x95 = 149 | Bonus |
| 0x96 = 150 | Bedroom 3 |
| 0x97 = 151 | Hobby Room |
| 0x98 = 152 | Guest Bed |
| 0x9B = 155 | Bedroom 4 |
| 0x9C = 156 | Master Bath |
| 0x9D = 157 | Master Bed |

### Device Configuration Records

Installed device records appear as a large flat list in the PPJ file (around offset 0x9C000 in example). Each record follows this structure:

```
[record_header u32×8...]                — device ID, type ref, etc.
[name_len u32] [device_name\0]          — e.g. "Dining Chandelier\0"
[type_len u8+3zeros u32] [type_code\0]  — e.g. 0x08000000 "PLL-MLC\0"
[brand_len u32] [brand\0]              — e.g. "PHAST\0"
[subnet u32]                           — network subnet (1 in example)
[bus_slot u32]                         — hub bus slot, NOT a node address
[reserved u32]                         — always 0
[zone_id u32]                          — channel/zone within device
[additional fields...]
```

### PHAST Network Addressing

> **The extracted field is a bus slot, not the device's PHAST node address.**
> It is published as `bus_slot` for exactly that reason. See
> [Slot values are not node addresses](#slot-values-are-not-node-addresses)
> below before using this field for anything.

In the example installation, all devices are on **subnet 1**. The values below correspond to physical card slots in the equipment rack (slot × 8):

| Bus slot | Device | Notes |
|------|--------|-------|
| 8    | PLL-MLC Dimmer Card | 96 output channels (zones 57–152+) |
| 8    | PLK-DMS Keypads | Shared slot; keypads addressed by zone |
| 8    | PLK-IMS Keypads | Shared slot |
| 8    | PLK-SB1 Single Button | Shared slot |
| 24   | PLC-RL8 Relay Card | 2 relay cards |
| 40   | PLB-HUB Hub | |
| 56   | PLC-IROUT IR Output, PLB-BTC | |
| 72   | PLR-IR1 IR Receiver | |
| 88   | PLB-CF10 | |
| 104  | PLH-MIC Microphone | |
| 136  | PLH-MIC, PLC-RL8 | Second relay card |
| 456  | PLB-AS16 Audio Switcher | 16×16 matrix |

#### Slot values are not node addresses

The value this parser extracts as `bus_slot`, and the table above, describe a
device's **position on the bus** -- a hub slot. That is not the node address
the device answers to on the wire. The two were easy to conflate for as long as
the field was published under the name `node`, and a caveat here did not stop
that happening twice in the code; the field is named `bus_slot` so that the
name itself cannot be read as an address.

This was established by comparing an extraction against a capture of the same
bus, matching devices by name. For the overwhelming majority, the extracted
`(subnet, bus_slot)` did not match the wire's `(subnet, node)`; the few that
did were coincidences, since every `PLL-MLC` is extracted with its shared slot
value and some device does answer there.
Every extracted value is a multiple of 8, which node addresses on a real bus
are generally not.

Keypads collapse the same way -- the `PLK-DMS`, `PLK-IMS` and `PLK-SB1` entries
share a slot, which is what the table's "shared slot" annotations record.

Two consequences:

* **Do not use this field to address a device.** The PHAST node address can be
  read from the bus, where every device announces it periodically in a
  `LINK VERSION` response, or recovered from the project's attachment data via
  the device's neuron ID. It is not derivable from the slot value.
* **Do not read a changed value as a device having moved.** Deleting or adding
  project objects shifts records and therefore shifts these values. An object's
  extracted value has been observed to change across a project repair in which
  its hardware never changed, and two cards sharing one slot can both be
  extracted with that slot's value while answering at unrelated addresses.

The field was once published as `node` for compatibility with already
generated data, with the rename noted here as worth doing but breaking. It has
since been renamed to `bus_slot`: the caveat above had already failed to stop
two pieces of code from joining on the value as if it were an address, so the
schema break was the cheaper of the two costs. Regenerate any overlay's
`devices.json` / `devices_ppj.json` that still carries the old key.

### Device Type Code Pattern

All installed device type codes follow the pattern `PL{bus}-{type}`:

| Prefix | Bus type |
|--------|---------|
| PLL | Powerline Lighting |
| PLK | Powerline Keypad |
| PLC | Powerline Control |
| PLB | Powerline Bus peripheral |
| PLH | Powerline Hub peripheral |
| PLR | Powerline Receiver |

---

## Parser Usage

```bash
# Parse device type catalog (PPD)
python3 tools/parse_landmark.py Landmark/Projects/example/example.ppd

# Parse installed devices (PPJ)
python3 tools/parse_landmark.py Landmark/Projects/example/example.ppj

# Parse both files and combine output
python3 tools/parse_landmark.py \
    --ppd Landmark/Projects/example/example.ppd \
    --ppj Landmark/Projects/example/example.ppj \
    --output tools/example_devices.json
```

### Output JSON Schema

**Device type entry** (`device_types[]`):
```json
{
  "index":    0,
  "name":     "MLC Dimmer/Switch",
  "type_id":  2189,
  "type_id2": 1016,
  "category": "Lighting",
  "cat_id":   1,
  "flags1":   3,
  "flags2":   95
}
```

**Installed device entry** (`devices[]`):
```json
{
  "name":      "Dining Chandelier",
  "type":      "MLC Dimmer",
  "type_code": "PLL-MLC",
  "subnet":    1,
  "bus_slot":  8,
  "zone":      66,
  "room":      "Dining"
}
```

---

## Implementation Notes

- The PPD parser stops gracefully at entries with non-standard blob formats  
  (e.g., the "IR Projector that works" test entry uses a 156-byte blob).  
- Room assignment in PPJ is inferred from device name prefixes (not stored as a numeric field).  
  The numeric room_section_id in the floor plan section headers is cross-referenced by the  
  graphical positioning records, not embedded directly in the device config records.  
- `zone_id` for MLC dimmer channels represents the output zone on the card, not a subnet address.

---

*Reverse-engineered by static analysis of binary diff between backup files.*
