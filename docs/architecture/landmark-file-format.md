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
[name_len u32] [room_name\0]            — e.g. "Parlour\0"
[additional metadata...]                — image refs, layout info
```

**Room section IDs:** sequential from `0x90`, in the order the rooms appear in
the project file, with occasional gaps where a room was deleted during design.
The name follows the header as a length-prefixed string, so the IDs never need
to be mapped to names by hand.

### Device Configuration Records

Installed device records appear as a large flat list in the PPJ file (around offset 0x9C000 in example). Each record follows this structure:

```
[record_header u32×8...]                — device ID, type ref, etc.
[name_len u32] [device_name\0]          — e.g. "Parlour Chandelier\0"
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

### Logical Objects and Card Ownership

A card's sub-devices — an IN7's contact inputs, an RL8's relay channels — are
**not** stored inside the card's own record. Landmark stores each *load* as a
logical object, and writes after it one object per card that serves that load:

```
[lenstr load_name] [lenstr "Unknown"] [24 bytes]      <- the load
[lenstr owner_name] [lenstr "Unknown"] [24 bytes]     <- a card that serves it
[lenstr owner_name] [lenstr "Unknown"] [24 bytes]     <- ...and another
```

The owner object's name identifies the card *kind* by substring:
`"... Relay Controller"` for an RL8, `"... Contact Switch"` for an IN7. A load
both sensed and driven carries two owner objects; a load only driven carries
one; a name with no owner object is not a sub-device of any card.

**This link is the only statement of ownership the file makes.** Recovering it
from byte ranges instead — giving a card whichever names sit between the
previous card's record and its own section header — fails in three directions
at once, and each failure produces a plausible-looking list:

- a load on two cards cannot be expressed, so one card is handed the other's
  entire list, including loads it does not sense;
- unrelated names falling inside a card's byte range are adopted as its
  sub-devices;
- loads stored past the last section header are dropped, because no range
  covers them.

#### Capacity and spill

One logical controller can drive more loads than a single card has outputs.
Landmark fills a card, then continues onto the next card of the same kind, so
capacity is what separates one card's list from the next's: **8 outputs per
RL8, 7 inputs per IN7.** A card draws from one controller only — when that
controller's loads run out the card stops there, however much capacity remains,
and the next card begins the next controller's loads.

#### Repeated type markers

Some records carry a second `"Unknown"` marker. Reading backwards from it
recovers the type string rather than a name, so a sweep that keys on the marker
must discard a recovered name of `"Unknown"`. Left in, it enters the list as a
load of that name and — being the nearest preceding load — captures the owner
object belonging to the real load in front of it, costing that load its card.

#### Audio zones are different

AS16 zone names carry **no** owner object. They are identified by Landmark's
naming convention instead (`"<Room> audio zone"`), which is why the zone lookup
keeps its own section-scoring rule rather than using the ownership link.

### Commissioning Table

A fixed-stride table lists every commissioned device's **neuron ID** (the
6-byte LonWorks identifier). Records are **17 bytes**, packed back to back:

```
offset  size  field
  0      6    neuron ID
  6      1    subnet-like byte
  8      2    sequential object id
 12      1    device type id (matches the IDs above)
```

The table is a useful cross-check on wire-derived data, since it ties a neuron
ID to a device type independently of any name.

**The runtime node address is not in the `.ppj`.** It appears neither in this
table nor at any consistent offset elsewhere in the file, which is consistent
with the node being assigned when the project is downloaded to the controller
rather than stored in the design file. See *PHAST Network Addressing* above for
why the address-like field in a device record is a bus slot, not a node.

**Record phase.** A 17-byte repeating table has no inherent starting point, and
the same bytes are also described elsewhere as
`[object_id u32 LE][device_type u32 LE][sub_count u8][neuron_id 6][u16]`,
which is this layout read 9 bytes later in the cycle. The two are the same
table, not a disagreement: shift every field above by +9 (mod 17) and they
coincide. Either phase works provided the walk starts on a real record
boundary, so a parser must find that boundary rather than assume it.

**The table's offset moves between saves.** It sat at 940348 in one save of a
project and 939227 in the next, when the file shrank. Anchor on a known
neuron ID and walk back on the stride; never hardcode the offset.

### Scheduled Events

Landmark fires named macros at wall-clock times. These events run on the
**Landmark PC**, not on the MCU, so they leave no trace on the bus until they
fire — a capture cannot recover them, and for a bridge replacing Landmark the
`.ppj` is the only record of the installation's time-of-day programme.

Reading forward to the name:

```
offset  size  field
  -20     4   date, [u8 day][u8 month<<4][u16 year LE]  (first record only)
  -16     4   object_a
  -12     4   object_b
   -8     4   day_mask  (bit 0 = Sunday .. bit 6 = Saturday; 0x7f = all)
   -4     2   zero
   -2     1   minute
   -1     1   hour
    0     4   constant 2        ─┐ the only fixed bytes:
    4     4   constant 0x20     ─┘ the scan anchor
    8     4   name length, including the terminating null
   12   var   name, null-terminated
```

Only the eight anchor bytes are constant, and eight constant bytes recur by
chance in a megabyte of project data, so each candidate must be validated
field by field — zero padding word, hour ≤ 23, minute ≤ 59, non-zero day mask,
printable null-terminated name — before it counts as an event. An anchor hit
is a place to look, not a finding.

**The packed date.** `[u8 day][u8 month<<4][u16 year LE]`, with the month in
the high nibble and its low nibble always zero. Confirmed across 26 saves of
one project spanning 2014–2026, which covered February (`0x20`), June
(`0x60`), July (`0x70`) and December (`0xc0`). The same field appears in the
`.ppj` header at offset `0x20`, where it carries the date the project was last
saved. Only the first record of an event table carries its own copy; the rest
hold zeros there.

**The weekday bit order, measured.** `day_mask` is a bitfield whose bit 0 is
**Sunday**, ascending to bit 6 for Saturday, so `0x7f` is the whole week:

```
bit    0    1    2    3    4    5    6
day   Sun  Mon  Tue  Wed  Thu  Fri  Sat
```

This was settled by controlled change on 2026-12-11, not inferred. One event
was saved three times from the Landmark editor — all seven days, then Monday
alone, then Tuesday alone — and each save differed from the one before it by
the save timestamp, the save counter and **a single byte**: `0x7f`, then
`0x02`, then `0x04`.

Two details of that method are worth keeping. **One day would not have been
enough**: Monday on bit 1 is equally consistent with a Sunday-first week
ascending and a Saturday-first week descending, and it is the second day that
rules the alternative out. And **the byte changed in place** — nothing after
it moved — which is the opposite of what an inserted action list does, where
four enclosing lengths grew by `+37`.

A first attempt produced no change at all: the Monday and Tuesday saves came
out byte-identical apart from the timestamp and counter, because the editor's
dialog had not been committed with **Apply** before saving. That is a useful
negative signature — a save whose only differences are the timestamp and the
save counter means the edit never reached the project.

**What this layout still does not say.** `object_a` and `object_b` are small
and equal to each other in every event measured, which is consistent with an
object id, but nothing in this record resolves them. Astronomical events are
not stored here at all — this record has no field for one, so a null result
from this scan is not evidence that a project has none. They are decoded
separately; see **Astronomical Clock** below.

### Command ids, and why there is no single opcode table

The values that sit in a command's opcode position — 1001, 1002, 1003, 1008 —
are **per-context enumerations, each based at 1001**. The same number means
different things depending on what kind of object the command targets, so a
single global opcode table is not merely unknown, it does not exist.

The editor binary settles this. Each enumeration has a function that turns an
id into the label the UI displays, and decompiling those yields the tables
directly:

```
astronomical trigger       1001 At Sunrise   1002 At Sunset
                           1003+n  the nth entry of the offset table
contact / door function    1001 Open         1002 Close        1003 Toggle
                           anything else -> "Unknown Function"
conditional test           1001 is On        else "Unknown Conditional"
```

The astronomical row is worth noting twice over: it confirms from the binary
what the **Astronomical Clock** section below established from the UI — three
trigger slots, of which only "At event" consumes an offset-table entry — and
it explains how a project reads `entry_count: 1` while running an event at
sunrise too. The sunrise event carries trigger id 1001 and needs no entry.

The audio enumeration is the largest found so far, at 22 entries:

```
1001 Play/Pause  1002 Inc Vol    1003 Dec Vol     1004 Inc Bass
1005 Dec Bass    1006 Inc Treble 1007 Dec Treble  1008 Mute
1009 Loudness    1010 Bal Left   1011 Bal Right   1016 Bal %d
1018 Vol %d      1022 Bass %d    1023 Treble %d   1024 Loud Flat
1025 Mute On     1045 Match Audio 1046 Audio Off  1047 DND On
1048 DND Off     1049 Auto Answer On              1050 Auto Answer Off
```

The `%d` entries take a numeric argument, so an id alone does not fix a
command's length — another reason position rather than value has to drive a
parser here.

**How these were found, since the method generalises.** A dense enum based at
1001 compiles to a chain of `sub eax, 3E9h` / `dec eax` / `jz` under MSVC6,
and `sub eax, 3E9h` occurs 67 times in `.text` with `cmp eax, 3E9h` a further
98. Decompiling the containing functions and pairing each comparison with the
string constant assigned beside it recovers a table per function. Unlike the
virtual-dispatch dead end this document records elsewhere, nothing here needs
the call graph.

**A caution about 1008.** In the audio enumeration it is `Mute`. It was
reported here as *absent* from that table for one commit, which was a tooling
artefact worth recording: the harvesting script paired each `case` label with
a neighbouring `s_`-prefixed string symbol, and the decompiler had named this
one `DAT_00d21a88` instead, so the entry was skipped silently. A script that
finds 21 of 22 entries looks like it worked.

`Mute` is not what the file's 1008 means, though, because the command observed
carrying it targeted a load, not an audio device. Most of 1008's appearances
in `.text` are a third thing again: an MFC resource id passed to `LoadBitmapA`
and `AfxFindResourceHandle`. Resource ids, command ids and container tags all
share the 1000-based range and cannot be told apart by value.

One hypothesis is ruled out. 1008 is **not** an object id: across a project
holding 52 occurrences of it, only 2 are followed by a length-prefixed name,
against 22 for a known device's id of 217. It behaves like a value, not a
reference.

That enumeration was then looked for and does not exist. See **1008 is the
record type, not the command** below: a controlled change showed 1008 holding
constant while a trailing byte carried the state, so no table needs to map
1008 to "off".

**The load/lighting labels, and a second id space.** The editor's renderer for
load commands yields this table, where `%s` is the target's name:

```
1028  Start Ramp Up on %s          5301  Turn %s on
1029  Start Ramp Down on %s        5302  Turn %s off
1030  Stop Ramp on %s              5303  Toggle %s
                                   5304  Set %s to %d%%
                                   5305  Ramp %s to %d%% over %d seconds
                                         ... over %d minute(s)
```

The renderer also exposes the command's payload: byte 1 carries the level,
bytes 2 and 3 the timing, and the choice between "over %d seconds" and
"over %d minutes" is made by which of those two is zero rather than by a
separate unit field.

**One opcode, reinterpreted by device class.** Under the `Set %s to %d%%`
branch sits a flag test on the target, and when it is set the *level* byte is
decoded as a motor command instead of a percentage:

```
0x00 Stop    0x10 Raise    0x23 Lower    0x30 Stage Up
0x3d Stage Down          0x50 Jog Up     0x57 Jog Down
```

This is the per-context principle at its sharpest. The same opcode and the
same payload byte mean a brightness on one device and "Jog Up" on another, and
nothing in the command itself distinguishes them — only the target's class
does. A decoder that reads commands without first resolving the target will be
confidently wrong rather than merely incomplete.

**The file's opcode space is not the editor's.** The ids above belong to the
editor's command layer, and a project file does not store them: `5302` occurs
**zero** times in a project whose action list contains a "turn this load off"
command. What that command stores instead was fixed by controlled change —
adding one command to an action list and diffing — which gives the record as:

```
offset  size  field
  0       4   record length, counting this word; always 36 + payload_len
  4       4   node type: 0 = command, 8 = delay
  8       4   owner kind
 12       4   owner id
 16       4   1
 20       4   step id
 24       4   object id — the target
 28       4   command — a per-class enum
 32       4   payload_len — bytes of payload following
 36    var   payload
```

The record is **self-describing**: `record_len == 36 + payload_len` held for
every record in every list measured, so a reader never has to guess where one
ends. The payload is a **byte** string, not words — a one-byte payload makes
the record 37 bytes, and 37 is not a multiple of 4, so everything after it is
out of word alignment. Reading these as aligned words silently reframes every
field downstream.

Steps live in a container that states how many there are:

```
[u32 total][u32 1][u32 owner_kind][u32 owner_id][u32 1][u32 0]
[u32 step_count][step x step_count]
```

`total` counts from its own word to the end of the last step, so the container
self-checks against the sum of its contents.

A step whose node type is **8** is a delay, not a command, and has a different
shape — a fixed 32 bytes with no payload length:

```
[u32 32][u32 8][owner_kind][owner_id][u32 1][step_id][value][unit]

unit:  1 = tenths of a second    2 = seconds    3 = minutes
```

Each unit was confirmed against the editor rendering the same field as
`5 (1/10ths sec.)`, `5 (sec.)` and `2 (min.)`.

**Two corrections to earlier versions of this table.** Both were published
here and both were wrong:

* Offsets 8-16 were given as the constant `[10][1001][1]`. They are
  `[owner_kind][owner_id][1]`, and only looked constant because the first list
  measured had a single owner. A macro's steps carry `[9][macro_id]`. The
  error had a visible consequence: a scan of a whole project for the supposed
  constant found exactly one list, and this document concluded that macro and
  keypad programming must be "stored in some other shape". It is not — the
  scan was looking for the wrong thing.
* Offset 20 was called a sequence, "1-based position in the list". It is a
  **step id**. One macro's twelve steps carry ids 13, 2, 9, 1, 4, 5, 6, 7, 8,
  12, 10, 11 in the order the editor displays them, so display order is file
  order and the id is a creation tag. It read 1..n in the first list measured
  only because those steps had been added in one sitting — a freshly built
  example is the worst place to decide whether a number is an index or an id.

So two id spaces exist and no static table joins them — searching `.rdata`,
`.data` and `.text` for `5302` within 32 bytes of `1008` returns nothing. But
no table is needed, because 1008 is not a command id at all.

**1008 does not mean "off". It means "set level".** Two controlled changes
settled this. The first saved one command as *off* and then as *on*: the
record kept its length, its object id and its `1008`, and a single trailing
byte moved `0x00` -> `0x64`. The second put seven commands covering the load
vocabulary into one list and saved once — and the command the editor renders
as *Set to 50* stores a payload byte of `0x32`, which is 50.

So the payload is a genuine level, 0-100, not a boolean that happens to use
those two values. `Turn on` and `Turn off` are the editor's labels for a level
of 100 and of 0, which is why no static table ever joined `5302` to `1008`:
there was nothing to join.

That seven-command save is worth more than its headline, because it yields the
per-class command enum from a single file:

```
1002  Turn on to last setting        (no payload)
1004  Dimmer press                   (no payload)
1005  Dimmer release                 (no payload)
1006  LED                            (1 byte: 0xff on, 0x00 off)
1008  Set level                      (1 byte: 0-100; 0 and 100 render as off/on)
1009  Ramp to level over time        (5 bytes: level, then two u16s)
```

`1001`, `1003`, `1007` and `1010` were not exercised and are unknown. The
`1009` payload read `32 58 02 00 00`: level `0x32` = 50, then `0x0258` = 600
and `0x0000` = 0, against an editor display of `00:01:00`. 600 tenths of a
second is 60 seconds, which fits; one sample cannot separate that from other
units, and the second u16 being zero matches the binary's note that the choice
between two time units is made by which of the pair is zero.

Note also that `1006 LED` encodes its boolean as `0xff`/`0x00` while `1008`
uses `0`-`100`. Payload encoding is per command, not a property of the file.

**A correction to an earlier reading in this document.** After the first of
those two saves, this section called `1008` a record-type tag rather than a
command. That was wrong. It is the command id, in a per-class enum based at
1001 exactly as the rest of this document predicts. What was mistaken for a
constant `[10][1001][1]` lead at offsets 8-16 is in fact
`[owner_kind][owner_id][1]`, as the corrections above this table record, and
conflating a command id with that lead produced the mistake. The useful half
of the earlier claim stands: `1008` is not "off", and the state lives in the
payload.

### Macros

The project's macros are named in a linked table:

```
[u32 total][u32 high_id][u32 count][u32 head_id]
entry = [u32 name_len][name + NUL][u32 id][u32 next_id]
```

`total` counts from the word after it to the end of the last entry, and each
entry names the next by id, so the table self-checks twice over. Scanning a
megabyte project for this shape finds the table and nothing else.

**The chain is not known to terminate.** Checking that each entry's
`next_id` matches the next entry in the table never examines the *last*
entry's `next_id`, and in a real project that tail field names an entry
earlier in the list. Whether it is a stale field, a free-list pointer or a
real wrap is unmeasured, so read a passing chain check as "stored in
forward-chain order from `head_id`" and nothing more.

Each macro's steps are a container owned by kind **9** with the macro's id.
That pairing is what makes the steps safe to extract: the container check
alone is strong for a list of several steps and weak for a list of one, and a
raw scan of a real project throws up 171 structural candidates. Keeping only
those owned by an id the table lists reduces that to exactly one container per
macro, with no misses and no extras.

**Two generic facts worth recording from reading real macros.** A step
calling another macro targets the macro-manager object with a payload holding
the called macro's id — which is also how the editor comes to display
`Unknown` for a step: in one project a step called a macro id that the table
no longer lists, so Landmark itself cannot name it. And a keypad-message step
carries its text as a **plain null-terminated string at the end of its
payload**, not length-prefixed like the rest of the format, preceded by a byte
holding the message's clear-after delay in seconds.

### Keypad button names, and why a match is neither a button nor an action

Button names are stored in the same length-prefixed shape as everything
else, followed by eight fields:

```
[u32 name_len][name + NUL][8 x u32]
```

`name_len` counts the null terminator. **What those eight fields mean is not
known, and they do not hold the button's action.**

An earlier reading of this structure took the first field as a button type
and, depending on its value, read a press and a hold scene id out of two of
the others. That reading is **withdrawn**, refuted by controlled change:

> One push action was added to a named menu in the Landmark editor and the
> project saved. Every record of this shape stayed byte-identical, at
> identical offsets. The action was written almost a megabyte away, as a
> 37-byte command frame — owner container, object id, command number and
> payload, the same shape documented under *Action lists* above and read by
> `decode_ppj_step`.

Two further reasons it could not have been sound, both visible without the
editor:

- **The test was a range test, not a type test.** It asked only whether a
  number fell inside the scene-zone range. That window is also occupied by
  record ids and by widget geometry, so a number passing it says nothing
  about what the number is.
- **It had a fallback for unrecognised types.** Where the first field was
  not a recognised type, it scanned all eight for any number in range and
  took the first. Some of those first-field values decode as Windows
  `COLORREF` palette entries (`0x008080` olive, `0x800000` navy,
  `0x800080` purple, `0x00ffff` aqua) — in those records the field is a UI
  colour, and the harvested "scene ids" were geometry.

**A name that parses is a place to look, nothing more.** A project stores a
button name once per keypad page, menu reference and label that mentions
it, so scanning a megabyte project for one generic name such as `EXIT` or
`VOLUME` returns matches in the tens or hundreds, spread across the whole
file rather than gathered into a button table. File position decides
nothing between them: an extractor keeping the first match per name is
choosing by offset, and the record it keeps can sit hundreds of kilobytes
from the one a keypad references.

So `tools/parse_landmark.py --macros` reports **only where known names
occur** — a count per name, the offsets, and the raw fields — and makes no
claim about what any of them does.

**What would decode a button action.** The command frames are already
readable. What is missing is the binding from a frame's *owner container*
to a physical keypad and button, which is **not decoded**. That is the gap
to close; a name-adjacent field is not a shortcut around it.

### Astronomical Clock

Landmark computes sunrise and sunset from a stored geographic fix and keeps a
table of minute offsets measured against them. Both halves are needed to
reproduce an astronomically-driven event elsewhere: an offset of 45 minutes
means nothing without the place it is measured at.

**Geographic fix**, in the `.ppj` header:

```
offset  size  field
 0x58     4   name length, including the terminating null
 0x5c   var   location name, null-terminated
    *     8   longitude, IEEE-754 double, little-endian
    *     8   latitude,  IEEE-754 double, little-endian
```

Longitude comes first. This is confirmed from the editor's own header-writing
code, not merely inferred from a file: that routine writes the magic to
`param[2]` (offset 8), the name length to `param[0x16]` (offset 0x58) and the
name immediately after, then stores the longitude member *before* the latitude
member. A parser should still sanity-check the ranges, because the swap is
silent for any site whose latitude and longitude are both small.

**Offset table**, in the payload of the object named `Astronomical Clock
Manager`:

```
[u32 total_bytes][u32 entry_count][entry x entry_count]

entry = [u32 field_0][u32 offset_minutes][u32 field_2][u32 field_3]
```

`total_bytes` counts itself: `8 + 16 * entry_count`. A record failing that
relation is not this record, and should be rejected rather than sliced.

Find the object **by name**. Across 31 saves of one project it moved between
`0x8a902` and `0xa07c4`, so a hardcoded offset would be wrong for most of them.

**What is established, and how.** `offset_minutes` was pinned by a controlled
change: a project's sunset offset was edited to a different number of minutes
and saved, and exactly this field moved to match while every other byte of the
record held still. The length and count words were established structurally —
one save carries two entries and reads `total=40 count=2` where every other
save reads `total=24 count=1`.

`field_2` and `field_3` were then named from Landmark's own UI rather than
inferred. The manager renders an entry of the form `[1, N, 1, 0]` as
**"N minutes before sunset"**, and its New/Edit dialog offers
*At N minutes / before|after / sunrise|sunset*. So `field_2 == 1` is sunset and
`field_3 == 0` is before.

The minutes a particular installation uses are that installation's
configuration, so no real value appears here; `N` stands for whichever number
the controlled change moved.

**What is not.** Each complement — `0` for sunrise, `1` for after — follows
from the dialog being a two-way radio, not from any file in which it was seen
beside a known rendering. A parser should decode them but mark them, and should
decode a *third* value to nothing at all: the radio buttons imply two values,
but nothing proves the field is boolean. Keep the raw numbers in the output
either way, so a later correction can be checked against already-extracted data
instead of requiring every project to be re-parsed.

**An entry count is not an event count.** The manager offers **three** separate
triggers — *At sunrise*, *At sunset*, and *At event* — and only *At event*
needs a row in this table. A project running an action list on sunrise plus one
custom offset event therefore reads `entry_count = 1` while having two
astronomical events. Reading this table enumerates a project's custom offsets,
not its astronomical events.

**Found by anchoring on a constant, not by walking the call graph.** The magic
`0xFEDCBA09` appears four times in `.text` — twice compared against, twice
written — and one of those is `mov dword ptr [ebx+8], 0FEDCBA09h`, writing it
at structure offset 8, exactly where the file carries it. Decompiling the
function containing that instruction yields the whole header writer, and it
lines up field for field with the layout above.

This is the technique worth reusing. Walking the call graph does **not** work
on this binary: essentially everything is reached through virtual dispatch, so
the only caller of the header writer is its own vtable thunk, and the same is
true of the object accessors. Taking a value already known from a project file
and finding it as an immediate in `.text` sidesteps that entirely.

The same routine confirms that `[u32 length][bytes]` really is MFC `CString`
serialisation: it writes a length of `strlen + 1` and then block-copies the
buffer, repeatedly, for a run of consecutive string members.

**A hypothesis this disproved.** The writer stores two further values straight
after the coordinates, which looked like a third double — plausibly the time
zone, which an astronomical clock needs alongside latitude and longitude. It
is not: they are two independent u32s reading `4` and `1`, unchanged across
saves spanning 2014 to 2026. There is no stored time zone here.

**The header's leading fields, from the matching reader.** The function that
validates the magic is the mirror of the writer — it reads offsets 0x0c, 0x10
and 0x14 into exactly the members the writer stores them from — so the two
cross-check each other:

```
offset  value seen        meaning
 0x00   227 / 228         computed; varies with the embedded string lengths
 0x04   1                 constant
 0x08   0xFEDCBA09        magic
 0x0c   4                  0x10   0                  |  treated as a version tuple by the loader
 0x14   0                  |
 0x18   67                /
```

The four words at 0x0c–0x18 are a version: the loader compares them against
the constants `1.0.12`, `2.2.0.4` and `3.1.0.14`, and gates fields on the
result — reading 0x18 at all is conditional on the first of those. Every
project measured here reads **4.0.0.67**, in saves from 2014 and from 2026
alike, so all three gates pass and every version-conditional field is present.

Two consequences for a parser. A `.ppj` from an older Landmark may legitimately
omit fields this repo treats as always present, so a short or shifted header is
not necessarily corrupt. And the version is worth recording with any extracted
data, because it is the only thing that says which shape the file is in.

### Action Lists

Every trigger — a clock event, a sunrise or sunset slot, a custom offset event
— owns a list of commands, and those lists share one container grammar.

The containers are **length-prefixed, self-counting and nested**. Adding a
single command to a sunrise trigger's list grew four enclosing length words by
exactly +37 each and incremented an item count from 1 to 2, while inserting 37
bytes and removing none:

```
[u32 total_bytes][...][u32 item_count][item x item_count]
```

A later save took the same list to eight items and the count read 8, with
the eight records consuming exactly the bytes between the count and the
next structure — so the container is a plain counted array, not a linked
or sentinel-terminated one.

The inserted command itself was 37 bytes:

```
25 00 00 00  00 00 00 00  0a 00 00 00  e9 03 00 00  01 00 00 00
02 00 00 00  d9 00 00 00  f0 03 00 00  01 00 00 00  00

  37 = the record's own byte length, counting itself
 217 = 0xd9, the target device's object id
1008 = 0x3f0, the record-type tag
  00 = the trailing level byte: this command was "off"
```

Note 37 is **not** a multiple of 4. The stream is a byte stream carrying mostly
u32 fields, not a u32 array, and everything after an inserted command shifts out
of 4-byte alignment. Reading one of these regions as aligned words silently
reframes every field past the first insertion.

**Objects are referenced by id, never by name.** A command names its target
only as a number: the id is the leading field of that object's own records. Ids
are dense — three dimmers in one room read 216, 217 and 218 — so an id is a
table index, not a hash, and must be resolved against the project it came from.

There is no general "the id sits N words before the name" rule. That holds for
some record types and not others; a device record and a variable record place
their fields differently, and a rule read off one of them does not transfer.

**What is established, and what is not.** The framing is settled: containers,
command steps and delay steps all parse end to end, checked against the
editor's own display for every macro in a project. What is *not* established
is the command vocabulary beyond loads. A command number carries no meaning
until the target object's class is resolved, and the same project shows why:
`1002` is "turn on to last setting" on a load while the editor renders it
"Turn ... Off" on a gas fireplace, and `1000` selects a scene on one object
and calls a macro on another. An IR device's command field does not even hold
a small enum — one reads `0x01DC9A07`. Naming a command from the one table
available would invent a meaning rather than extend one.

### What the Landmark executable says about the format

The editor itself answers structural questions that the data files cannot, and
answers some of them cheaply. These findings came from reading the shipped
binary's headers, resources and embedded identifiers — no disassembly.

**Build identity.** PE32 x86, MSVC 6.0 linker, GUI subsystem, built 2002-02-14,
~13.5 MB with a ~2.9 MB resource section. It is an MFC application.

**The `.ppj` is MFC `Serialize()` output, not a `CArchive` class-tagged
stream.** This is the single most useful structural fact, and it is decidable
without a disassembler: a `CArchive` stream that serialises polymorphic objects
writes each class's *name* the first time it appears, and no class name from
the binary occurs anywhere in a project file. What the format does use is
`CString` serialisation — `[u32 length][bytes]`, exactly the length-prefixed
strings seen throughout.

The consequence is the thing to plan around: **field order in the file is
member order in the C++ class**, with no tags, no names and no per-field
lengths to resynchronise on. Nothing in the file marks where one object's
fields end and the next begin, which is why positional rules read off one
record type keep failing on another, and why container byte-lengths are the
only reliable way to step through a region.

**The object model is recoverable in full.** The binary carries MSVC RTTI
descriptors (`.?AV<class>@@`) for ~1950 classes. Among them are names that map
directly onto structures already measured in the file — `CAstronomicalClock
Manager` is the object the astronomical offset table lives in, and
`CAstronClockEvent` / `CAstronClockEventManager` name the astronomical events
themselves. Most relevant to action lists: the binary uses a pervasive
`…CommandList` / `…CommandNode` pair per device family, which is the same
shape the action-list grammar showed — a self-counting container holding
self-counting items.

**Dialog resources give the UI vocabulary with control ids**, parsed from
`RT_DIALOG` with the standard library. They are useful for enumerating what a
command *can* be, but note the negative result below before trying to use the
ids as opcodes.

**Hypotheses tested against the binary and rejected.** Each was plausible and
each is cheap to retry by mistake, so all three are recorded:

| Hypothesis | Result |
|---|---|
| The stored opcodes are dialog control ids (MFC ids start at 1000, and the file carries 1001/1002/1003/1008/1011) | **No.** The Light Commands radio group uses 1381–1385, 1817, 1896–1897, 2578–2579, 3795–3796. `Off` is 1384, not 1008. |
| The opcodes are `RT_STRING` string-table ids | **No.** The binary has no string-table entries in 995–1020 at all. |
| The shipped `Empty.mdb` carries a schema naming the object model | **No.** It is a genuinely empty Jet template; its only identifiers are `DAO` and VBA boilerplate. |

**What the binary cannot give without disassembly.** The opcode vocabulary and
the field order of any individual record both live in compiled `Serialize()`
methods. String and resource extraction cannot recover them; a decompiler
could, by reading those methods directly. Until then, controlled change — make
one edit in the editor, save, diff — remains the method that produces
measurements rather than guesses.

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

# Extract the scheduled events -- name, time and day mask per event, plus
# the project's own save date.  One summary line per event goes to stderr.
python3 tools/parse_landmark.py \
    --ppj Landmark/Projects/example/example.ppj --events \
    --output events.json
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
  "name":      "Parlour Chandelier",
  "type":      "MLC Dimmer",
  "type_code": "PLL-MLC",
  "subnet":    1,
  "bus_slot":  8,
  "zone":      66,
  "room":      "Parlour"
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
