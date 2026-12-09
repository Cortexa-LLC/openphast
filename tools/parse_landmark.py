#!/usr/bin/env python3
"""
Landmark .ppj/.ppd Project File Parser
Reverse-engineered format to extract device names, subnet/bus-slot values, room assignments,
button→macro mappings, and sub-device metadata (contacts, zones, channels) for HA migration.

Usage:
    python3 tools/parse_landmark.py Landmark/Projects/example/example.ppd
    python3 tools/parse_landmark.py Landmark/Projects/example/example.ppj
    python3 tools/parse_landmark.py --ppd Landmark/Projects/example/example.ppd \
                                    --ppj Landmark/Projects/example/example.ppj
    python3 tools/parse_landmark.py --ppj Landmark/Projects/example/example.ppj --macros
    python3 tools/parse_landmark.py --ppj Landmark/Projects/example/example.ppj --macros \
                                    -o projects/example/macros.json
    python3 tools/parse_landmark.py Landmark/Projects/example/example.ppj --contacts
    python3 tools/parse_landmark.py Landmark/Projects/example/example.ppj --zones
    python3 tools/parse_landmark.py Landmark/Projects/example/example.ppj --channels

Sub-device Extraction (--contacts, --zones, --channels flags):
    Scans the PPJ binary for device section headers that precede PLC-IN7, PLB-AS16, and
    PLC-RL8 PHAST device records, then extracts the "logical object" names that correspond
    to contact inputs, audio zones, and relay output channels respectively.

    --contacts  : Adds 'contacts': [{index, name, device_class}, ...] to PLC-IN7 entries.
    --zones     : Adds 'zones':    [{index, name, room}, ...] to PLB-AS16 entries.
    --channels  : Adds 'channels': [{index, name}, ...]      to PLC-RL8 entries.

    The parser is generic — it works on any Landmark .ppj file, not just example.

Caveat on the 'bus_slot' field:
    The extracted 'subnet'/'bus_slot' pair is a bus SLOT, not the PHAST node address
    the device answers to on the wire. Every extracted value is a multiple of 8,
    and devices sharing a hub slot collapse onto one number - every PLL-MLC
    comes out with that slot's value. Compared against a capture of the same
    bus, the overwhelming majority of name-matched devices disagreed with the
    address the hardware actually announces.

    Read the real node address from the bus, where each device reports it in a
    LINK VERSION response, rather than from this field; and do not read a change
    in these values across project edits as a device having moved. See
    docs/architecture/landmark-file-format.md, "Slot values are not node
    addresses".

Macro Extraction (--macros flag):
    Scans the PPJ binary for button records that contain scene zone references.
    Button records follow a length-prefixed name format followed by 8+ DWORDs of data.
    Scene zone IDs (0x8d–0xb5 = 141–181) in these DWORDs indicate which Landmark
    internal scene zones each button activates.

    Confirmed anchors (from binary analysis):
      - ROOM OFF  at 0x19b2 → scene_id=0xa1 (161)
      - INTERCOM  at 0x1a3f → scene_id=0x8f (143)
      - House All Off at 0x10055 → scene_id=0x8e (142)

    Note: Light level percentages (30%, 100%) are inferred from press/hold semantics.
    Exact scene levels require Landmark programming software to decode fully.
"""

import sys
import struct
import re
import json
import argparse
from collections import Counter
from pathlib import Path

from _project import project_dir

# Magic bytes
PPD_MAGIC = bytes([0x09, 0xBA, 0xDC, 0xFE])  # at offset 0 in .ppd
PPJ_MAGIC = bytes([0x09, 0xBA, 0xDC, 0xFE])  # at offset 8 in .ppj

# Device type code → human-readable type name mapping
DEVICE_TYPE_NAMES = {
    'PLL-MLC':  'MLC Dimmer',
    'PMB-TCC':  'Basic TV Manager',
    'PLK-DMS':  'DMS Keypad',
    'PLK-IMS':  'IMS Keypad (7-Button LCD)',
    'PLK-SB1':  'Single Button Keypad',
    'PLC-MCU':  'PHAST MCU',
    'PLB-AS16': 'Audio Switcher 16x16',
    'PLB-BTC':  'Basic Television Controller',
    'PLB-CF10': 'CF10 Controller',
    'PLB-HUB':  'Hub',
    'PLC-IN7':  'Input Card 7-zone',
    'PLC-IROUT':'IR Output Card',
    'PLC-RL8':  'Relay Card 8-ch',
    'PLH-BLANK':'Blank Plate',
    'PLH-MIC':  'Microphone',
    'PLR-IR1':  'IR Receiver',
}

# Generic room-name lexicon used for prefix matching (longest-first).
# Site-specific room names are merged in from the project overlay:
# $PANJA_PROJECT_DIR/rooms.json  →  {"rooms": [...], "buttons": [...]}
KNOWN_ROOMS = [
    'Breakfast Nook', 'Back Yard', 'Equipment Room',
    'Front Yard', 'Guest Bed', 'Living Room', 'Master Bath', 'Master Bed',
    'Family Room', 'Front Patio', 'Guest Bath', 'Master Closet',
    'Mud Room', 'Powder Room', 'Laundry Room',
    'Dining', 'Garage', 'Kitchen', 'Office', 'Bonus',
    'Main', 'Exterior', 'Entry', 'Media', 'Kids',
    # Additional prefixes inferred from names like "Living Fire Place"
    'Living', 'Family', 'Master',
]

def _load_project_rooms() -> None:
    """Merge site-specific room/button names from the project overlay.

    Optional enrichment, so an unresolved overlay is not fatal here — but it is
    reported, because silently parsing with only the generic lexicon produced
    confusingly generic output before.
    """
    proj = project_dir()
    if proj is None:
        print(
            'NOTE: no project overlay resolved; using generic room/button names only.\n'
            '      Select one with: python3 tools/use_project.py <name>',
            file=sys.stderr,
        )
        return
    rooms_file = proj / 'rooms.json'
    if not rooms_file.exists():
        return
    data = json.loads(rooms_file.read_text(encoding='utf-8'))
    for room in data.get('rooms', []):
        if room not in KNOWN_ROOMS:
            KNOWN_ROOMS.append(room)
    KNOWN_ROOMS.sort(key=len, reverse=True)
    KNOWN_BUTTON_NAMES.update(data.get('buttons', []))


# ──────────────────────────────────────────────────────────────────────────────
# PPD PARSER — Device Type Catalog
# ──────────────────────────────────────────────────────────────────────────────

def read_lenstr(data: bytes, offset: int) -> tuple[str, int]:
    """Read a length-prefixed, null-terminated string.
    
    Format: [u32 length (including null)] [string bytes] [null byte]
    Returns (string, next_offset).
    """
    if offset + 4 > len(data):
        raise ValueError(f"Truncated lenstr at 0x{offset:04x}")
    slen = struct.unpack_from('<I', data, offset)[0]
    if slen == 0 or slen > 10000:
        raise ValueError(f"Invalid string length {slen} at 0x{offset:04x}")
    end = offset + 4 + slen
    if end > len(data):
        raise ValueError(f"String extends past end of data at 0x{offset:04x}")
    s = data[offset + 4:end - 1].decode('latin-1') if slen > 1 else ''
    return s, end


def parse_ppd_categories(data: bytes, offset: int) -> tuple[list, int]:
    """Parse the 7 device categories from the PPD header.
    
    Each category entry:
      [str_len u32] [name\0]  — length-prefixed string
      [val1 u32]               — category val used as cat_id key in device records
      [u32] [u32]              — additional fields (offsets / counts)
    
    Returns (categories_list, next_offset).
    """
    cat_count = struct.unpack_from('<I', data, 0x10)[0]
    categories = []
    for _ in range(cat_count):
        str_len = struct.unpack_from('<I', data, offset)[0]
        name = data[offset + 4:offset + 4 + str_len - 1].decode('latin-1')
        val1 = struct.unpack_from('<I', data, offset + 4 + str_len)[0]
        categories.append({'name': name, 'id': val1})
        offset += 4 + str_len + 12  # 12 bytes: val1(4) + u32(4) + u32(4)
    return categories, offset


def parse_ppd_device_types(data: bytes) -> list[dict]:
    """Parse all device type entries from a PPD file.

    PPD File Layout:
      0x0000: magic (4 bytes: 09 BA DC FE)
      0x0004: version/flags (4 bytes)
      0x0008–0x001f: header fields (counts, offsets)
      0x0010: num_categories (u32)
      0x0020: category entries (variable length)
      0xd5:   section header with device_type_count at offset 0xe5
      0xf5:   device type entries

    Device Type Entry Structure:
      [lead u32]                         — typically 0 or 1
      [str_len u32] [name\0]  × 3        — three copies of the type name
      [blob_len u32] [blob bytes]        — variable binary data (usually 1 byte = 0x00)
      [type_id u32]                      — Landmark type ID
      [cat_id u32]                       — category identifier (matches categories[n].id)
      [type_id2 u32]                     — secondary type ID
      [flags1 u32]                       — flags
      [flags2 u32]                       — flags
      [12 bytes]                         — trailing data (often zeros)
    """
    if data[:4] != PPD_MAGIC:
        raise ValueError(f"Not a valid PPD file (bad magic: {data[:4].hex()})")

    # Build category lookup: val1 → name
    cat_count = struct.unpack_from('<I', data, 0x10)[0]
    categories, _ = parse_ppd_categories(data, 0x20)
    cat_map = {c['id']: c['name'] for c in categories}

    # Device type section header at 0xe5: count
    num_device_types = struct.unpack_from('<I', data, 0xe5)[0]

    device_types = []
    offset = 0xf5  # First device type entry

    for i in range(num_device_types):
        entry_start = offset
        try:
            # Lead u32
            offset += 4

            # Three copies of the name string
            name, offset = read_lenstr(data, offset)
            _, offset = read_lenstr(data, offset)
            _, offset = read_lenstr(data, offset)

            # Variable blob: [blob_len u32] [blob_len bytes]
            blob_len = struct.unpack_from('<I', data, offset)[0]
            if blob_len > 10000:
                raise ValueError(f"Bad blob_len={blob_len}")
            offset += 4 + blob_len

            # Fixed 32-byte tail
            type_id  = struct.unpack_from('<I', data, offset)[0];     offset += 4
            cat_id   = struct.unpack_from('<I', data, offset)[0];     offset += 4
            type_id2 = struct.unpack_from('<I', data, offset)[0];     offset += 4
            flags1   = struct.unpack_from('<I', data, offset)[0];     offset += 4
            flags2   = struct.unpack_from('<I', data, offset)[0];     offset += 4
            offset += 12  # trailing bytes

            # Skip placeholder / corrupted entries
            if not name or type_id > 0x7FFF:
                continue

            category = cat_map.get(cat_id, f'unknown({cat_id})')
            device_types.append({
                'index':    i,
                'name':     name,
                'type_id':  type_id,
                'type_id2': type_id2,
                'category': category,
                'cat_id':   cat_id,
                'flags1':   flags1,
                'flags2':   flags2,
            })

        except (struct.error, ValueError) as exc:
            # Remaining entries may use different/extended formats; stop gracefully
            break

    return device_types


# ──────────────────────────────────────────────────────────────────────────────
# PPJ PARSER — Installed Device Instances
# ──────────────────────────────────────────────────────────────────────────────

def guess_room(device_name: str, known_rooms: list[str] = KNOWN_ROOMS) -> str | None:
    """Infer room from device name prefix (longest match first)."""
    name_lower = device_name.lower()
    for room in sorted(known_rooms, key=len, reverse=True):
        if name_lower.startswith(room.lower()):
            return room
    return None


_MLC_LOAD_TYPE_NAMES: dict[int, str] = {
    6: 'dimmer',    # Incandescent dimmer
    7: 'switch',    # Switch (relay-like, full on/off only)
    8: 'mlv_elv',   # Magnetic/Electronic Low Voltage
}


def _build_mlc_load_type_index(data: bytes) -> dict[bytes, str]:
    """Scan the PPJ binary for MLC config blocks and extract load_type values.

    Each MLC device appears twice in the PPJ binary:
      - First occurrence: device record with type_code (e.g. PLL-MLC) and
        address info (subnet/bus slot/zone).
      - Second occurrence: config block with load_type encoded at offset +12
        from the byte after the name's null terminator.

    The config block is identified by the signature pattern where bytes +4
    through +11 (after the name null terminator) are all zeros — distinguishing
    it from the first occurrence which has the PL?-??? type code there.

    Config block layout after name\0:
      +0  : u32 = 8 (fixed field count or block size)
      +4  : u32 = 0 (padding/reserved)
      +8  : u32 = 0 (padding/reserved)
      +12 : u32 = load_type  (6=dimmer, 7=switch, 8=MLV/ELV)
      +16 : u32 = default_level (0–100)
      ...

    Returns a dict mapping name bytes (without null) to load_type string.
    """
    # Find every null-terminated ASCII name occurrence
    name_pattern = re.compile(rb'([\x20-\x7e]{3,60})\x00')
    load_type_index: dict[bytes, str] = {}

    for m in name_pattern.finditer(data):
        name_bytes = m.group(1)
        after_null = m.end()

        # Config block signature: bytes +4 to +11 are all zeros
        try:
            if data[after_null + 4: after_null + 12] != b'\x00' * 8:
                continue
            load_type_val = struct.unpack_from('<I', data, after_null + 12)[0]
        except (struct.error, IndexError):
            continue

        if load_type_val not in _MLC_LOAD_TYPE_NAMES:
            continue

        load_type_index[name_bytes] = _MLC_LOAD_TYPE_NAMES[load_type_val]

    return load_type_index


# ──────────────────────────────────────────────────────────────────────────────
# PPJ SUB-DEVICE EXTRACTION — contacts, zones, channels
# ──────────────────────────────────────────────────────────────────────────────

# Landmark binary device-type IDs embedded in section headers.
# These constants are used to locate each device type's section header.
_PPJ_DEV_TYPE_RL8   = 0x0883   # PLC-RL8  relay output card (8 channels)
_PPJ_DEV_TYPE_IN7   = 0x088C   # PLC-IN7  contact-input card (7 inputs)
_PPJ_DEV_TYPE_AS16  = 0x087B   # PLB-AS16 audio switcher (16 zones)

# Objects whose names match these patterns are Landmark "device object" placeholders
# (they back a physical device but carry no user-assigned name), not named channels.
_LO_SKIP_PATTERNS = (
    'Relay Controller', 'Contact Switch', 'Audio Switcher', 'Card Cage',
    'Sequence Controller', 'Controller',
    'Home Lighting', 'Home Audio', 'Home ',
    'House Modes', 'House Intercom', 'House ',
    'Variables', 'Macros', 'Clock Manager',
)

# HA binary_sensor device_class inference from contact name keywords.
_CONTACT_CLASS_MAP = (
    (('garage door', 'overhead door'), 'garage_door'),
    (('fireplace', ' gas ',), 'gas'),
    (('smoke',), 'smoke'),
    (('co ', 'carbon monox',), 'carbon_monoxide'),
    (('motion',), 'motion'),
    (('window',), 'window'),
    (('lock',), 'lock'),
    (('flood', 'water', 'leak'), 'moisture'),
    (('glass break',), 'vibration'),
    (('door',), 'door'),
)


def _ppj_read_lenstr(data: bytes, pos: int) -> tuple[str | None, int]:
    """Read a length-prefixed null-terminated ASCII string at *pos*.

    Returns ``(string, next_pos)`` on success or ``(None, pos)`` on failure.
    The length prefix is a little-endian u32 that *includes* the null terminator.
    """
    try:
        length = struct.unpack_from('<I', data, pos)[0]
        if length < 2 or length > 512:
            return None, pos
        raw = data[pos + 4 : pos + 4 + length - 1]
        if not all(0x1F < b < 0x7F for b in raw):
            return None, pos
        return raw.decode('ascii'), pos + 4 + length
    except Exception:
        return None, pos


def _ppj_find_device_record(data: bytes, header_pos: int, scan: int = 256
                             ) -> tuple[int | None, str | None, str | None]:
    """Scan forward from *header_pos* for the first PHAST device record.

    A PHAST device record has the form:
      [device_name_len u32] [device_name\\0]
      [type_code_len u32]   [type_code\\0]   ← starts with 'PL'
      [brand_len u32]       ['PHAST\\0']

    Returns ``(record_pos, device_name, type_code)`` or ``(None, None, None)``.
    """
    for offset in range(scan):
        rec_pos = header_pos + offset
        name, np1 = _ppj_read_lenstr(data, rec_pos)
        if not name or len(name) < 3:
            continue
        type_code, np2 = _ppj_read_lenstr(data, np1)
        if not type_code or not type_code.startswith('PL'):
            continue
        brand, _ = _ppj_read_lenstr(data, np2)
        if brand == 'PHAST':
            return rec_pos, name, type_code
    return None, None, None


def _ppj_find_section_headers(data: bytes) -> list[tuple[int, int, str]]:
    """Locate all device section headers in the PPJ binary.

    Each section header embeds a 4-byte device-type ID immediately followed
    by a 4-byte channel count (1–20).  We verify each candidate by confirming
    a PHAST device record appears within 256 bytes.

    Returns a list of ``(header_pos, device_type_id, type_code)`` tuples,
    sorted by file position.
    """
    results: list[tuple[int, int, str]] = []
    scan_start = _PPJ_SECTION_SCAN_START
    scan_end   = len(data) - 16

    for dev_type_id, type_code in (
        (_PPJ_DEV_TYPE_RL8,  'PLC-RL8'),
        (_PPJ_DEV_TYPE_IN7,  'PLC-IN7'),
        (_PPJ_DEV_TYPE_AS16, 'PLB-AS16'),
    ):
        marker = struct.pack('<I', dev_type_id)
        pos = scan_start
        while True:
            p = data.find(marker, pos, scan_end)
            if p == -1:
                break
            num_ch = struct.unpack_from('<I', data, p + 4)[0]
            if 1 <= num_ch <= 20:
                rec_pos, _, rec_tc = _ppj_find_device_record(data, p, scan=256)
                if rec_pos and rec_tc == type_code:
                    results.append((p, dev_type_id, type_code))
            pos = p + 1

    results.sort(key=lambda x: x[0])
    return results


def _ppj_extract_lo_names(data: bytes, start: int, end: int) -> list[str]:
    """Extract logical-object names from the binary region [start, end).

    A logical object is a lenstr + ``'Unknown'`` type pair.  Objects whose
    names match ``_LO_SKIP_PATTERNS`` (generic device-object placeholders) are
    omitted.  Names are returned in file order.
    """
    names: list[str] = []
    pos = start
    while pos < end - 8:
        name, np1 = _ppj_read_lenstr(data, pos)
        if name and len(name) >= 4:
            typ, np2 = _ppj_read_lenstr(data, np1)
            if typ == 'Unknown':
                if not any(pat in name for pat in _LO_SKIP_PATTERNS):
                    names.append(name)
                pos = np2
                continue
        pos += 1
    return names


# A logical object is written as a name followed by the literal type string
# 'Unknown'.  Finding that marker and reading backwards is what makes a
# whole-file sweep cheap: one bounded backward read per hit, rather than
# attempting a string read at every byte.
_PPJ_LO_TYPE_MARKER = struct.pack('<I', 8) + b'Unknown\x00'

# Neither section headers nor logical objects appear in the file header, and
# both sweeps start past it.  One constant, so the two cannot drift apart.
_PPJ_SECTION_SCAN_START = 0x08000

# How a card announces itself as the owner of the load named just before it.
# These are the objects the positional parser discarded as noise; they are in
# fact the only statement of ownership the file makes.
_LO_OWNER_PATTERNS = (
    ('Relay Controller', 'PLC-RL8'),
    ('Contact Switch',   'PLC-IN7'),
)

# Outputs per card.  A logical controller can drive more loads than one card
# carries, and Landmark fills a card before continuing onto the next of the
# same kind -- so the capacity is what separates one card's list from the
# next's.  Named for the hardware: an RL8 has eight relays, an IN7 seven
# inputs.
_SUBDEVICE_CAPACITY = {'PLC-RL8': 8, 'PLC-IN7': 7}


def _ppj_norm_name(name: str) -> str:
    """Normalise a device name for joining across sources.

    Runs of whitespace are collapsed and case is dropped, because the project
    file and the wire data do not always agree on either.
    """
    return ' '.join(name.split()).lower()


def _ppj_subdevice_owner_type(name: str) -> str | None:
    """Return the card type *name* identifies as an owner, or None."""
    for pattern, type_code in _LO_OWNER_PATTERNS:
        if pattern in name:
            return type_code
    return None


# An owner stem shorter than this is not evidence of anything: it would match
# cards it has nothing to do with, and a wrong match is worse than none
# because the positional fallback at least warns.
_PPJ_MIN_OWNER_STEM = 3


def _ppj_owner_stem(owner: str) -> str:
    """Return the part of an owner object's name that names the *card*.

    An owner object is named "<card> <kind>" -- the kind being the phrase that
    identified it as an owner at all.  Dropping that phrase leaves the part
    that says which card, which is what matches the card's own device record.
    """
    stem = owner
    for pattern, _type_code in _LO_OWNER_PATTERNS:
        stem = stem.replace(pattern, ' ')
    return _ppj_norm_name(stem)


def _ppj_extract_owned_loads(data: bytes, start: int, end: int
                              ) -> list[tuple[str, tuple[str, ...]]]:
    """Return ``[(load_name, (owner_object_names, ...))]`` in file order.

    Landmark does not store a card's sub-devices inside the card's record.  It
    stores each load as a logical object and follows it with one object per
    card that serves it -- a door watched by a contact card and driven by a
    relay card is followed by both, a load driven only is followed by one, and
    a name that is not a load at all is followed by neither.

    Reading that link is what replaced guessing ownership from byte ranges.
    The guess could not express a load on two cards, could not tell a load from
    an unrelated name sitting in the same range, and silently dropped loads
    stored past the last section header.
    """
    seq: list[tuple[str, list[str]]] = []
    pos = data.find(_PPJ_LO_TYPE_MARKER, start, end)
    while pos != -1:
        name, _ = _ppj_lenstr_ending_at(data, pos)
        # Some records carry a second type marker, and reading back from it
        # recovers the type string itself rather than a name.  Left in, that
        # phantom entered the list as a load called 'Unknown' and, being the
        # nearest preceding load, captured the owner object belonging to the
        # real load before it -- costing that load its card and seating
        # 'Unknown' in its place.
        if name and len(name) >= 4 and name != 'Unknown':
            if _ppj_subdevice_owner_type(name) is not None:
                # An owner object attaches to the load it follows.  With no
                # preceding load it owns nothing and is dropped, which is the
                # right reading of a stray marker.
                if seq:
                    seq[-1][1].append(name)
            else:
                seq.append((name, []))
        pos = data.find(_PPJ_LO_TYPE_MARKER, pos + 1, end)
    return [(name, tuple(owners)) for name, owners in seq]


def _derive_contact_device_class(name: str) -> str | None:
    """Return an HA ``binary_sensor`` device_class for a contact *name*, or None."""
    nl = name.lower()
    for keywords, cls in _CONTACT_CLASS_MAP:
        if any(kw in nl for kw in keywords):
            return cls
    return None


def _is_zone_name(name: str) -> bool:
    """True if *name* is an AS16 audio-zone name rather than a relay/contact name.

    Landmark names zones "<Room> audio zone"; a few older projects use a bare
    "<Room> zone".  This is also how the correct logical-object section is
    identified, so it has to stay in one place.
    """
    nl = name.lower()
    return 'audio zone' in nl or nl.endswith(' zone')


def _zone_room_from_name(zone_name: str) -> str:
    """Strip common audio-zone suffixes to derive a room name.

    ``'Front Yard audio zone'`` → ``'Front Yard'``
    """
    for suffix in (' audio zone', ' audio', ' zone'):
        if zone_name.lower().endswith(suffix):
            return zone_name[: len(zone_name) - len(suffix)]
    return zone_name


def _ppj_rl8_section_lo_names(data: bytes, headers: list, rl8_header_pos: int
                              ) -> list[str]:
    """Logical-object names in the section ending at *rl8_header_pos*.

    IN7 contact names and AS16 zone names are not stored with their own device
    record -- they sit in the run of logical objects that precedes an RL8
    section header, so both device types read them from here.
    """
    rl8_idx = next((j for j, (hp, _, tc) in enumerate(headers)
                    if hp == rl8_header_pos), None)
    if rl8_idx is not None and rl8_idx >= 1:
        prev_rec, _, _ = _ppj_find_device_record(data, headers[rl8_idx - 1][0], 256)
        start = (prev_rec + 600) if prev_rec else max(0, rl8_header_pos - 60000)
    else:
        start = max(0, rl8_header_pos - 60000)
    return _ppj_extract_lo_names(data, start, rl8_header_pos)


def _ppj_resolve_subdevice_owners(data: bytes, headers: list
                                  ) -> dict[int, list[str]]:
    """Map each capacity-card header index to the load names it owns.

    Ownership is recovered in two steps, and the order matters.

    *Grouping.*  Loads are grouped by the OWNER object, not merely by card
    type.  A card serves one controller, so two independent relay controllers
    must not have their loads poured into one list: the first card would
    swallow the second controller's loads up to its capacity and the second
    would be left with the remainder.

    *Assignment.*  Each group goes to the card its owner object NAMES.  An
    owner is named "<card> <kind>", so dropping the kind leaves a stem that
    matches the card's own device record.  Assignment used to be positional --
    the groups of a type handed to the cards of that type in header order, one
    apiece -- which silently assumed every card owns at least one load.  An
    idle card owns none and so produces no group, sliding the queue by one:
    the idle card absorbed the next controller's entire list and that
    controller's own card was left empty.  Both halves are silent and both
    read as plausible, which is the byte-range failure this code replaced,
    promoted from per-channel to per-controller granularity.

    Spill survives assignment: a controller driving more loads than one card
    carries fills its own card, then continues onto the following cards of the
    same type that no owner claims -- which is the order Landmark writes.
    """
    owned = _ppj_extract_owned_loads(data, _PPJ_SECTION_SCAN_START,
                                     headers[-1][0])

    groups: dict[str, list[tuple[str, list[str]]]] = {
        tc: [] for tc in _SUBDEVICE_CAPACITY}
    group_index: dict[tuple[str, str], list[str]] = {}
    for name, owners in owned:
        for owner in owners:
            type_code = _ppj_subdevice_owner_type(owner)
            if type_code is None:
                continue
            group = group_index.get((type_code, owner))
            if group is None:
                group = []
                group_index[(type_code, owner)] = group
                groups[type_code].append((owner, group))
            group.append(name)

    # The cards of each capacity type, in header order, with the name their
    # device record carries -- the thing an owner stem is matched against.
    cards: dict[str, list[tuple[int, str]]] = {tc: [] for tc in _SUBDEVICE_CAPACITY}
    for idx, (h_pos, _dev_type_id, type_code) in enumerate(headers):
        if type_code not in _SUBDEVICE_CAPACITY:
            continue
        rec_pos, rec_name, rec_tc = _ppj_find_device_record(data, h_pos, scan=256)
        if rec_pos is None or rec_tc != type_code:
            continue
        cards[type_code].append((idx, rec_name or ''))

    resolved: dict[int, list[str]] = {}
    for type_code, type_groups in groups.items():
        capacity = _SUBDEVICE_CAPACITY[type_code]
        type_cards = cards[type_code]
        claimed: dict[int, list[str]] = {}
        unmatched: list[tuple[str, list[str]]] = []

        for owner, group in type_groups:
            stem = _ppj_owner_stem(owner)
            hit = None
            if len(stem) >= _PPJ_MIN_OWNER_STEM:
                hit = next((idx for idx, rec_name in type_cards
                            if idx not in claimed
                            and _ppj_norm_name(rec_name).startswith(stem)), None)
            if hit is None:
                unmatched.append((owner, group))
            else:
                claimed[hit] = group

        # A group whose owner names no card present keeps the old positional
        # handout -- it is the only reading left -- but says so, because an
        # unrecognised naming convention would otherwise look like success.
        for owner, group in unmatched:
            free = next((idx for idx, _rec_name in type_cards
                         if idx not in claimed), None)
            if free is None:
                print(f"[PPJ] WARNING: owner object {owner!r} names loads "
                      f"({len(group)}) but no {type_code} card is left to hold "
                      f"them; they are dropped. Check the card's name in the "
                      f"project file.", file=sys.stderr)
                continue
            print(f"[PPJ] WARNING: owner object {owner!r} matches no "
                  f"{type_code} card by name; falling back to file order. "
                  f"Verify the resulting list.", file=sys.stderr)
            claimed[free] = group

        # Serve the cards in header order, carrying a controller's overflow
        # forward onto the unclaimed cards that follow it.
        pending: list[str] = []
        for idx, rec_name in type_cards:
            if idx in claimed:
                if pending:
                    print(f"[PPJ] WARNING: {len(pending)} load(s) overflowed "
                          f"onto {type_code} card {rec_name!r}, which has an "
                          f"owner of its own; the overflow is dropped: "
                          f"{', '.join(pending)}", file=sys.stderr)
                pending = list(claimed[idx])
            resolved[idx] = pending[:capacity]
            pending = pending[capacity:]
        if pending:
            print(f"[PPJ] WARNING: {len(pending)} {type_code} load(s) did not "
                  f"fit on any card and are dropped: {', '.join(pending)}",
                  file=sys.stderr)

    return resolved


def enrich_ppj_devices(devices: list[dict], data: bytes,
                        do_contacts: bool = True,
                        do_zones: bool = True,
                        do_channels: bool = True) -> None:
    """Mutate *devices* in place, adding 'contacts', 'zones', and 'channels' sub-lists.

    Scans *data* (the raw PPJ binary) to locate each device-type section header
    and the logical-object records that precede it.  Those records carry the
    user-assigned names for the IN7 contact inputs, AS16 audio zones, and RL8
    relay output channels.

    Parameters
    ----------
    devices:      list returned by ``parse_ppj_devices`` — mutated in place.
    data:         raw bytes of the .ppj file.
    do_contacts:  if True, add 'contacts' to PLC-IN7 entries.
    do_zones:     if True, add 'zones' to PLB-AS16 entries.
    do_channels:  if True, add 'channels' to PLC-RL8 entries.
    """
    if not (do_contacts or do_zones or do_channels):
        return

    # Build lookup: (subnet, bus_slot, type_code) → device dict
    target_tc = set()
    if do_contacts:
        target_tc.add('PLC-IN7')
    if do_zones:
        target_tc.add('PLB-AS16')
    if do_channels:
        target_tc.add('PLC-RL8')

    if not target_tc:
        return

    # Keyed on (subnet, bus_slot, type_code), not (subnet, bus_slot).  A bus
    # slot is shared by every device on that hub -- a real project has an IN7,
    # an IROUT and a BTC all sitting on one -- so a slot-only key keeps just
    # the last of them and can hand it another device's contacts or zones.
    # Adding the type code separates the kinds that actually collide.  Two
    # devices of the SAME target type on one slot would still be ambiguous;
    # that is not known to occur, and nothing here can distinguish them,
    # because the project file holds no address to tell them apart.
    by_sn: dict[tuple, dict] = {}
    for dev in devices:
        if dev.get('type_code') in target_tc:
            key = (dev.get('subnet', 0), dev.get('bus_slot', 0),
                   dev.get('type_code'))
            by_sn[key] = dev

    # Preferred join: the device record carries the card's NAME, which tells
    # apart two cards of one kind on one slot where the slot cannot.  Keyed
    # with the type code so a name shared across kinds cannot cross over, and
    # only for names claimed once -- two cards of one kind sharing a name are
    # no more separable than two sharing a slot, and the slot key remains the
    # fallback for them and for any record whose name does not match.
    name_claims: Counter[tuple[str | None, str]] = Counter(
        (dev.get('type_code'), _ppj_norm_name(dev.get('name', '')))
        for dev in devices if dev.get('type_code') in target_tc
    )
    by_name: dict[tuple, dict] = {
        (dev.get('type_code'), _ppj_norm_name(dev.get('name', ''))): dev
        for dev in devices
        if dev.get('type_code') in target_tc
        and name_claims[(dev.get('type_code'),
                         _ppj_norm_name(dev.get('name', '')))] == 1
    }

    if not by_sn:
        return

    # Locate all section headers in the binary, sorted by position
    headers = _ppj_find_section_headers(data)
    if not headers:
        return

    # Ownership is stated across the whole file, not within any one section, so
    # it is resolved once here rather than per header.  The result is final:
    # the header loop below only reads off what each card was given.
    owned_by_header = _ppj_resolve_subdevice_owners(data, headers)

    # For each section header, find the device record that follows it, then
    # extract logical-object names from the binary section that precedes it.
    #
    # Key design: each header's "section" starts just after the *previous*
    # section header's device record.  We give a generous 600-byte offset to
    # skip past the previous device record (name + type_code + PHAST + channel
    # list), ensuring we start in clean territory.
    for i, (h_pos, dev_type_id, type_code) in enumerate(headers):
        rec_pos, rec_name, rec_tc = _ppj_find_device_record(data, h_pos, scan=256)
        if rec_pos is None or rec_tc != type_code:
            continue

        # This card's share was settled across the whole file, by name, before
        # any card was served; read it off rather than take a turn in a queue.
        taken: list[str] | None = None
        if type_code in _SUBDEVICE_CAPACITY:
            taken = owned_by_header.get(i, [])
            if not taken:
                # Silent success with an empty list is the shape of the
                # original bug, so a card that ends up holding nothing says
                # so -- whether it genuinely owns no loads or a match failed.
                print(f"[PPJ] WARNING: {type_code} card {rec_name!r}: no owned "
                      f"loads in the project file; its list is left empty. "
                      f"Expected names here means the ownership link or the "
                      f"card's name needs checking.", file=sys.stderr)

        # Parse subnet + bus slot from the PHAST device record
        brand_end = rec_pos
        # skip: name_len+name, type_code_len+type_code, brand_len+brand
        for _ in range(3):
            slen = struct.unpack_from('<I', data, brand_end)[0]
            if slen < 2 or slen > 512:
                brand_end = None
                break
            brand_end += 4 + slen
        if brand_end is None:
            continue
        try:
            subnet   = struct.unpack_from('<I', data, brand_end)[0]
            bus_slot = struct.unpack_from('<I', data, brand_end + 4)[0]
        except Exception:
            continue

        dev = None
        if rec_name:
            dev = by_name.get((type_code, _ppj_norm_name(rec_name)))
        if dev is None:
            dev = by_sn.get((subnet, bus_slot, type_code))
        if dev is None:
            continue  # this device is not in the target list

        if taken is not None:
            # Relay channels and contact inputs come from the ownership link.
            # The positional scan below is now only the AS16's, whose zone
            # names carry no owner object and are identified by their own
            # naming convention instead.
            if type_code == 'PLC-IN7' and do_contacts:
                dev['contacts'] = [
                    {
                        'index':        idx,
                        'name':         name,
                        'device_class': _derive_contact_device_class(name),
                    }
                    for idx, name in enumerate(taken, start=1)
                ]
            elif type_code == 'PLC-RL8' and do_channels:
                dev['channels'] = [
                    {'index': idx, 'name': name}
                    for idx, name in enumerate(taken, start=1)
                ]
            continue

        # Determine the scan range for logical objects preceding this header.
        #
        # Binary layout insight: in Landmark's PPJ format, the logical-object
        # records for the Equipment Room RL8, IN7, and AS16 all appear in the
        # same large "pre-RL8-header" section.  Specifically:
        #
        #   [audio-zone LOs] [relay/contact LOs] → RL8 section header → RL8 device record
        #                                        → IN7 section header → IN7 device record
        #                                        → AS16 section header → AS16 device record
        #
        # Therefore:
        # - PLC-RL8 (Equipment Room): scan the section ending at the RL8 header
        # - PLC-IN7: use the same RL8 section (contacts share names with RL8 outputs)
        # - PLB-AS16: use the same RL8 section (zones are embedded there)
        # - PLC-RL8 (other instances, e.g. Garage RL8): scan their own section
        #   (between the previous device's record end and their section header)
        #
        # The zone/contact split is handled by downstream filtering (zone_lo vs other_lo).

        if type_code in ('PLC-IN7', 'PLB-AS16'):
            rl8_positions = [hp for hp, _, tc in headers if tc == 'PLC-RL8']
            if not rl8_positions:
                continue

            if type_code == 'PLB-AS16':
                # Zone names live in the Equipment Room RL8's section, which is
                # NOT reliably the nearest preceding RL8.  Once the AS16 object
                # sorts after a second RL8 -- adding a single keypad object was
                # enough -- nearest-preceding selects that second section, which
                # holds no zone names, and every zone is silently dropped.
                # So identify the section by what it contains, not by position.
                #
                # "Contains a zone name" is too weak a test on its own.  'Zone'
                # is overloaded across PHAST -- MLC dimmer channels carry a
                # zone_id -- and a relay channel named "Pool Zone" or "HVAC
                # Zone 1" is entirely plausible.  Taking the FIRST section with
                # any match would adopt such a section wholesale and hand the
                # AS16 the wrong zone list: a worse failure than the empty list
                # this replaced, and just as silent.  So score every section
                # and take the strongest, which a lone decoy name cannot win.
                scored = []
                for rl8_pos in rl8_positions:
                    candidate = _ppj_rl8_section_lo_names(data, headers, rl8_pos)
                    hits = sum(1 for n in candidate if _is_zone_name(n))
                    if hits:
                        scored.append((hits, candidate))
                scored.sort(key=lambda s: s[0], reverse=True)
                if len(scored) > 1:
                    print(f"[PPJ] WARNING: AS16 s={subnet} slot={bus_slot}: "
                          f"{len(scored)} RL8 sections contain zone-like names "
                          f"({', '.join(str(h) for h, _ in scored)} matches); "
                          f"using the section with the most. Check the result "
                          f"if a relay channel is named like an audio zone.",
                          file=sys.stderr)
                if scored and scored[0][0] == 1:
                    print(f"[PPJ] WARNING: AS16 s={subnet} slot={bus_slot}: the chosen "
                          f"RL8 section contains only ONE zone-like name; that is "
                          f"weak evidence it is the right section. Verify the "
                          f"zone list.", file=sys.stderr)
                lo_names = scored[0][1] if scored else []
                if not lo_names:
                    print(f"[PPJ] WARNING: AS16 s={subnet} slot={bus_slot}: no zone "
                          f"names in any of {len(rl8_positions)} RL8 section(s); "
                          f"zones left empty. If this project names zones "
                          f"differently, _is_zone_name needs to learn that form.",
                          file=sys.stderr)
            else:
                # Contact names are not self-identifying, so the IN7 keeps the
                # nearest-preceding rule.  It carries the same latent fragility
                # if an IN7 ever sorts after a second RL8.
                preceding = [hp for hp in rl8_positions if hp < h_pos]
                if not preceding:
                    continue
                lo_names = _ppj_rl8_section_lo_names(
                    data, headers, preceding[-1])

        elif type_code == 'PLC-RL8':
            # For RL8: use the section between the previous device record and this header.
            if i == 0:
                sect_start = max(0, h_pos - 60000)
            else:
                prev_rec, _, _ = _ppj_find_device_record(data, headers[i - 1][0], 256)
                # Account for the full previous device record (name + channels can be large)
                if prev_rec:
                    # Find the end of the previous device record by reading its channel list
                    prev_brand_end = prev_rec
                    for _ in range(3):
                        sl = struct.unpack_from('<I', data, prev_brand_end)[0]
                        if sl < 2 or sl > 512:
                            prev_brand_end = None
                            break
                        prev_brand_end += 4 + sl
                    if prev_brand_end:
                        try:
                            pnc = struct.unpack_from('<I', data, prev_brand_end + 8)[0]
                            if 0 <= pnc <= 64:
                                prev_brand_end += 12 + pnc * 16
                        except Exception:
                            pass
                    sect_start = (prev_brand_end + 200) if prev_brand_end else (prev_rec + 600)
                else:
                    sect_start = max(0, h_pos - 60000)
            lo_names = _ppj_extract_lo_names(data, sect_start, h_pos)
        else:
            lo_names = []

        if not lo_names:
            # Silent success with an empty list is the shape of the original
            # bug; say so rather than let a regenerated overlay lose names.
            if type_code == 'PLC-IN7':
                print(f"[PPJ] WARNING: IN7 s={subnet} slot={bus_slot}: no logical-object "
                      f"names in the preceding RL8 section; contacts left empty",
                      file=sys.stderr)
            continue

        # Split lo_names into zone names and non-zone names.
        # Landmark audio zone names consistently end in "audio zone" or " zone".
        zone_lo  = [n for n in lo_names if _is_zone_name(n)]
        other_lo = [n for n in lo_names if n not in zone_lo]

        if type_code == 'PLC-IN7' and do_contacts:
            # IN7 contacts share names with the preceding RL8 relay outputs.
            # Zone names are excluded — they belong to the AS16.
            contacts = [
                {
                    'index':        idx,
                    'name':         name,
                    'device_class': _derive_contact_device_class(name),
                }
                for idx, name in enumerate(other_lo, start=1)
            ]
            dev['contacts'] = contacts

        elif type_code == 'PLB-AS16' and do_zones:
            # Filter: keep only names that look like audio-zone names.
            # Landmark consistently names zones "<Room> audio zone".
            zones = [
                {
                    'index': idx,
                    'name':  name,
                    'room':  _zone_room_from_name(name),
                }
                for idx, name in enumerate(zone_lo, start=1)
            ]
            dev['zones'] = zones

        elif type_code == 'PLC-RL8' and do_channels:
            # RL8 relay channel names are the non-zone logical objects in the section.
            channels = [
                {'index': idx, 'name': name}
                for idx, name in enumerate(other_lo, start=1)
            ]
            dev['channels'] = channels


# ---------------------------------------------------------------------------
# Floor and room assignment
#
# Landmark records where every device lives; it does not have to be inferred
# from the device's name.  Three structures carry it:
#
#   floor   a name immediately followed by its floorplan '.bmp' path.  Floors
#           are numbered by file order, 1-based.
#   room    three u32 fields -- room index, floor index, tag -- immediately
#           preceding the room's name.
#   device  its floor index and room index, 32 and 36 bytes past the end of
#           the 'PHAST' brand string that follows its type code.
#
# 'tag' is the one field here that invites a wrong reading.  It is 2 for some
# rooms and 0 for others, and treating "tag == 2" as the room marker returns a
# strict subset of the rooms with no error -- on a real project, only those
# rooms that have an audio zone.  Every device in the rest then resolves to no
# room, which reads as a device-side bug and is not one.  Rooms are the
# records tagged 0 or 2; the decoys are rejected on the other three fields
# instead.
# ---------------------------------------------------------------------------

_PPJ_ROOM_TAGS = (0, 2)
_PPJ_MAX_ROOM_INDEX = 40
# A room name starts with a letter.  This is what rejects the punctuation
# fragments ('(', ',') that otherwise satisfy every numeric field.
_PPJ_ROOM_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 &'./-]*$")

# A device record: printable name, then a 1-byte type length, then the type code.
_PPJ_DEVICE_RE = re.compile(
    rb'([\x20-\x7e]{3,60})\x00'      # device name (ASCII printable)
    rb'([\x01-\x1f])\x00\x00\x00'    # type_len (1 byte) + 3 pad zeros
    rb'(PL[A-Z]-[A-Z0-9]+)\x00'      # device type code
)


def _ppj_read_lenstr_bounded(data: bytes, pos: int, max_len: int = 200):
    """Read a length-prefixed ASCII string at *pos*, capped at *max_len*.

    Returns ``(text, end)``, or ``(None, None)`` if *pos* does not begin one.

    Deliberately a separate function from ``_ppj_read_lenstr`` above, not a
    duplicate of it.  The floor and room scans behind this reader walk the
    file byte by byte hunting for a record, so they need a caller-set length
    cap (a floor name and a room name have very different plausible lengths)
    and a strict null-terminator check to hold the false-positive rate down.
    ``_ppj_read_lenstr`` is driven from known record offsets instead and keeps
    its wider 2..512 range.  The two must not be collapsed under one name:
    that rebinds the module global and silently re-points every
    device-record caller at whichever definition the module loaded last.
    """
    if pos < 0 or pos + 4 > len(data):
        return None, None
    length = struct.unpack_from("<I", data, pos)[0]
    if not (1 <= length <= max_len) or pos + 4 + length > len(data):
        return None, None
    raw = data[pos + 4: pos + 4 + length]
    if not raw.endswith(b"\x00") or not all(0x20 <= c < 0x7f for c in raw[:-1]):
        return None, None
    return raw[:-1].decode("ascii"), pos + 4 + length


def _ppj_lenstr_ending_at(data: bytes, end: int, max_len: int = 200):
    """Find the length-prefixed string whose record ends exactly at *end*.

    Returns ``(text, start)`` or ``(None, None)``.  Searching backwards from a
    known end is what lets a record be found from a marker in its middle.
    """
    # Cost: the window is bounded by max_len and does not widen with the
    # input, so one call is constant-bounded regardless of file size and a
    # caller running it once per hit is linear in hits, never quadratic in
    # file length.  This is why no file-size ceiling is stated: there is no
    # size at which the scan's behaviour changes.
    # Nearest start wins: the scan returns the first candidate that resolves
    # to *end*, which is the shortest lenstr ending there.  That is deliberate
    # -- .ppj records are packed back to back, so the nearest valid start is
    # the record that actually precedes *end* -- but it does mean a longer
    # start that also resolves is never considered.
    # end - 6 is the shortest record worth trying: 4 length bytes, one
    # character, one terminator.  Starting at end - 5 only ever offers a
    # zero-length string, which is never a name this looks for.
    for start in range(end - 6, max(0, end - max_len - 8) - 1, -1):
        text, stop = _ppj_read_lenstr_bounded(data, start, max_len)
        if text is not None and stop == end:
            return text, start
    return None, None


def parse_ppj_floors(data: bytes) -> list[str]:
    """Return the project's floor names, in file order.

    A floor's index is its 1-based position in this list, which is what device
    and room records refer to.
    """
    # Cost: one regex pass for the floorplan hits, plus a bounded backward
    # scan per hit.  Hits are floorplan records, so this is linear in file
    # length.
    floors: list[str] = []
    for m in re.finditer(rb"\.[bB][mM][pP]\x00", data):
        path, path_start = _ppj_lenstr_ending_at(data, m.end(), 140)
        if path is None:
            continue
        name, _ = _ppj_lenstr_ending_at(data, path_start, 60)
        if name and not name.lower().endswith(".bmp") and name not in floors:
            floors.append(name)
    return floors


def _ppj_is_room_name(text: str) -> bool:
    return text == text.strip() and bool(_PPJ_ROOM_NAME_RE.match(text))


def parse_ppj_rooms(data: bytes, floor_count: int) -> dict[tuple[int, int], str]:
    """Map ``(floor_index, room_index)`` to a room name.

    A record qualifies when its tag is 0 or 2, its floor index names a real
    floor, its room index is in range, and its name reads as a room name.  The
    first record for a given key wins; later repeats of a room's name are menu
    labels and navigation entries, not further rooms.
    """
    # Cost: a single forward pass doing constant work per position -- a match
    # advances past the record it read, a non-match advances one byte, so no
    # byte is examined twice.  Linear in file length and independent of how
    # many rooms or devices the project holds.
    rooms: dict[tuple[int, int], str] = {}
    pos = 12
    limit = len(data) - 8
    while pos < limit:
        text, end = _ppj_read_lenstr_bounded(data, pos, 40)
        if text is None:
            pos += 1
            continue
        room_index, floor_index, tag = struct.unpack_from("<III", data, pos - 12)
        if (tag in _PPJ_ROOM_TAGS
                and 1 <= floor_index <= floor_count
                and 1 <= room_index <= _PPJ_MAX_ROOM_INDEX
                and _ppj_is_room_name(text)):
            rooms.setdefault((floor_index, room_index), text)
        pos = end
    return rooms


def _ppj_device_header(data: bytes, pos: int
                       ) -> tuple[int, int, int, int] | None:
    """Read the address fields of the device record whose brand begins at *pos*.

    *pos* is the end of a ``_PPJ_DEVICE_RE`` match, i.e. the brand string's
    length prefix.  Returns ``(subnet, bus_slot, zone_id, addr_base)``, or
    ``None`` if the record fails the brand-length or address sanity checks.

    The second field is the device's *bus slot* -- where it sits on a hub --
    and not the node address it answers to on the wire, which the file does
    not contain.  It is named ``bus_slot`` here, and published under that name
    by ``parse_ppj_devices``, so that no caller can read it as an address.

    Shared by ``parse_ppj_devices`` and ``_build_ppj_location_index`` for the
    same reason those two share ``_PPJ_DEVICE_RE``: both scans must agree on
    which matches count as devices.  With these bounds written twice, widening
    one of them -- a future installation needing a subnet above 15, say --
    silently desynchronises the device list from the location index, and
    devices start getting another record's room or no room at all.  One
    definition is what makes that divergence impossible.
    """
    try:
        brand_len = struct.unpack_from('<I', data, pos)[0]
        if not (0 < brand_len < 20):
            return None
        addr_base = pos + 4 + brand_len
        subnet   = struct.unpack_from('<I', data, addr_base)[0]
        bus_slot = struct.unpack_from('<I', data, addr_base + 4)[0]
        zone_id  = struct.unpack_from('<I', data, addr_base + 12)[0]
    except struct.error:
        return None
    # Sanity filter: subnet 0–15, bus slot 0–2000
    if not (0 <= subnet <= 15 and 0 <= bus_slot <= 2000):
        return None
    return subnet, bus_slot, zone_id, addr_base


def _build_ppj_location_index(data: bytes) -> dict[tuple, tuple[int, int]]:
    """Map a device's identity to its ``(floor_index, room_index)``.

    This deliberately walks the *same* record pattern as ``parse_ppj_devices``
    rather than scanning for the 'PHAST' brand directly.  A bare brand scan
    matches many more places than there are devices -- the
    literal appears in records that are not device records -- and the surplus
    hits read their floor and room fields from bytes that mean something else,
    silently handing devices another room's assignment.  Keying off the device
    pattern keeps this index one-to-one with the parsed device list.

    The key is the same device identity ``parse_ppj_devices`` dedupes on,
    zone/channel included.  Dropping zone would let two records that share a
    name, type and address but differ by channel collide here, handing the
    second channel the first one's room.
    """
    index: dict[tuple, tuple[int, int]] = {}
    for m in _PPJ_DEVICE_RE.finditer(data):
        name      = m.group(1).decode('latin-1')
        type_code = m.group(3).decode('latin-1')
        header = _ppj_device_header(data, m.end())
        if header is None:
            continue
        subnet, bus_slot, zone_id, addr_base = header
        try:
            floor_index, room_index = struct.unpack_from('<II', data, addr_base + 32)
        except struct.error:
            continue
        index.setdefault((name, type_code, subnet, bus_slot, zone_id),
                         (floor_index, room_index))
    return index


def enrich_ppj_locations(devices: list[dict], data: bytes) -> list[str]:
    """Set each device's ``floor`` and ``room`` from the project's own records.

    Both are set to ``None`` when the record does not resolve, overwriting any
    name-derived guess rather than leaving a stale one in place: a guess that
    silently stands in for the real assignment is the failure this replaces.

    Returns the floor names it resolved, so a caller that wants to report on
    them need not re-scan the whole file for what was just computed here.
    """
    floors = parse_ppj_floors(data)
    rooms = parse_ppj_rooms(data, len(floors))
    index = _build_ppj_location_index(data)

    for device in devices:
        key = (device.get("name"), device.get("type_code"),
               device.get("subnet"), device.get("bus_slot"), device.get("zone"))
        floor_index, room_index = index.get(key, (None, None))
        # Keep whatever the name-based guess produced, but under its own key:
        # it is evidence, not an answer, and must never stand in silently for
        # an assignment the project did not make.
        device["room_guess"] = device.get("room")
        device["floor"] = (floors[floor_index - 1]
                           if floor_index and 1 <= floor_index <= len(floors)
                           else None)
        device["room"] = rooms.get((floor_index, room_index))

    return floors


def parse_ppj_devices(data: bytes) -> list[dict]:
    """Extract installed devices from a PPJ project file.

    Device records are identified by the pattern:
      [device_name\0]
      [type_len u8 + 3 zeros]  [type_code\0]   ← e.g., PLL-MLC\0
      [brand_len u32]           [brand\0]        ← e.g., PHAST\0
      [subnet u32]
      [bus_slot u32]                             ← hub slot, NOT a node address
      [u32 (reserved)]
      [zone_id u32]                              ← channel/zone within device
      ...

    The device name, type code, subnet, and bus slot are extracted. Room is
    inferred from the device name prefix using KNOWN_ROOMS.

    For MLC devices (type_code == 'PLL-MLC'), the load_type field is also
    extracted from the config block (second name occurrence in the binary):
      'dimmer' → Incandescent/halogen dimmer (HA light entity)
      'switch' → Switch-configured MLC (HA switch entity)
      'mlv_elv' → Magnetic/Electronic Low Voltage dimmer
    """
    if data[8:12] != PPJ_MAGIC:
        raise ValueError(f"Not a valid PPJ file (bad magic at offset 8: {data[8:12].hex()})")

    # Pre-build the load_type index for all MLC config blocks
    mlc_load_type_index = _build_mlc_load_type_index(data)

    devices = []
    seen: set[tuple] = set()

    # The device-record pattern lives in _PPJ_DEVICE_RE, shared with
    # _build_ppj_location_index: both scans must walk the exact same
    # records.  A second copy of the pattern here could drift from its
    # sibling and hand a device the floor and room of another one.
    for m in _PPJ_DEVICE_RE.finditer(data):
        name      = m.group(1).decode('latin-1')
        type_code = m.group(3).decode('latin-1')

        # Brand length, address fields and their sanity bounds live in
        # _ppj_device_header, shared with _build_ppj_location_index so both
        # scans accept exactly the same records.
        header = _ppj_device_header(data, m.end())
        if header is None:
            continue
        subnet, bus_slot, zone_id, _addr_base = header

        key = (name, type_code, subnet, bus_slot, zone_id)
        if key in seen:
            continue
        seen.add(key)

        room = guess_room(name)

        entry: dict = {
            'name':      name,
            'type':      DEVICE_TYPE_NAMES.get(type_code, type_code),
            'type_code': type_code,
            'subnet':    subnet,
            'bus_slot':  bus_slot,
            'zone':      zone_id,
            'room':      room,
        }

        # For MLC devices, add load_type from config block scan
        if type_code == 'PLL-MLC':
            name_key = m.group(1)  # raw bytes without null terminator
            load_type = mlc_load_type_index.get(name_key)
            if load_type is not None:
                entry['load_type'] = load_type
            else:
                # Default to dimmer if config block not found
                entry['load_type'] = 'dimmer'

        devices.append(entry)

    devices.sort(key=lambda d: (d['subnet'], d['bus_slot'], d['zone'], d['name']))
    return devices


# ──────────────────────────────────────────────────────────────────────────────
# PPJ MACRO PARSER — Button→Scene Zone Extraction
# ──────────────────────────────────────────────────────────────────────────────

# Scene zone ID range for Landmark internal zone numbering
SCENE_ZONE_MIN = 0x8d   # 141
SCENE_ZONE_MAX = 0xb5   # 181

# Known button names to extract (from binary analysis of example.ppj)
KNOWN_BUTTON_NAMES: set[str] = {
    # Core house controls
    'ROOM OFF', 'INTERCOM', 'House All Off', 'AUDIO OFF', 'FIREPLACE',
    # Navigation
    '-EXIT-', 'EXIT',
    # Room lighting
    'Dining', 'Garage', 'Kitchen', 'Living Room', 'Office', 'Bonus',
    'Guest Bed', 'Master Bath',
    'Master Bed', 'Back Yard', 'Entry', 'Family Room', 'Breakfast Nook',
    'Kids Room', 'Media Room', 'Mud Room',
    # AV scene buttons
    'MUSIC', 'LIGHTS', 'OTHER',
    # AV transport
    'PLAY', 'STOP', 'PAUSE', 'MUTE', 'VOLUME',
    'PREV DISC', 'NEXT DISC', 'TRACK FWD', 'TRACK REV',
}

# Merge site-specific rooms/buttons from the project overlay (if configured).
_load_project_rooms()

# Scene zone semantic definitions — derived from binary analysis
# Light levels are inferred from button press/hold semantics
# (confirmed mappings: IDs 142, 143, 161 per task brief)
SCENE_SEMANTICS: dict[int, dict] = {
    141: {"name": "Scene 141", "type": "lighting", "action": "room_off",   "level_pct": 0},
    142: {"name": "House All Off", "type": "lighting", "action": "all_off", "level_pct": 0,
          "confirmed": True},
    143: {"name": "Intercom Activate", "type": "intercom", "action": "intercom",
          "confirmed": True},
    144: {"name": "Garage Full",     "type": "lighting", "action": "set_level", "level_pct": 100},
    145: {"name": "Dining Dim",      "type": "lighting", "action": "set_level", "level_pct": 30},
    146: {"name": "Living Room Dim", "type": "lighting", "action": "set_level", "level_pct": 30},
    147: {"name": "Kitchen Dim",     "type": "lighting", "action": "set_level", "level_pct": 30},
    148: {"name": "Master Bed Dim",  "type": "lighting", "action": "set_level", "level_pct": 30},
    149: {"name": "Scene 149",       "type": "lighting", "action": "set_level", "level_pct": 50},
    150: {"name": "Bonus Dim",       "type": "lighting", "action": "set_level", "level_pct": 30},
    151: {"name": "Dining Full",     "type": "lighting", "action": "set_level", "level_pct": 100},
    152: {"name": "Garage Scene",    "type": "lighting", "action": "set_level", "level_pct": 60},
    153: {"name": "Kitchen Full",    "type": "lighting", "action": "set_level", "level_pct": 100},
    154: {"name": "Living Room Full","type": "lighting", "action": "set_level", "level_pct": 100},
    155: {"name": "Low Scene",       "type": "lighting", "action": "set_level", "level_pct": 10},
    156: {"name": "Office Dim",      "type": "lighting", "action": "set_level", "level_pct": 30},
    157: {"name": "Audio Off",       "type": "audio",    "action": "audio_off"},
    158: {"name": "Volume Control",  "type": "audio",    "action": "volume"},
    159: {"name": "Audio Away",      "type": "audio",    "action": "audio_standby"},
    160: {"name": "Navigate Exit",   "type": "navigation","action": "navigate"},
    161: {"name": "Room Off",        "type": "lighting", "action": "room_off",   "level_pct": 0,
          "confirmed": True},
    162: {"name": "CD Music Context","type": "audio",    "action": "audio_source"},
    163: {"name": "CD List",         "type": "audio",    "action": "audio_nav"},
    164: {"name": "Audio Setting",   "type": "audio",    "action": "audio_config"},
    165: {"name": "Full Bright",     "type": "lighting", "action": "set_level",  "level_pct": 100},
    166: {"name": "Audio Play",      "type": "audio",    "action": "media_play"},
    167: {"name": "Audio Mute",      "type": "audio",    "action": "media_mute"},
    168: {"name": "AV Play",         "type": "av",       "action": "media_play"},
    169: {"name": "Audio Stop",      "type": "audio",    "action": "media_stop"},
    170: {"name": "Audio Pause",     "type": "audio",    "action": "media_pause"},
    171: {"name": "Track Forward",   "type": "audio",    "action": "media_next_track"},
    172: {"name": "Track Reverse",   "type": "audio",    "action": "media_previous_track"},
    173: {"name": "Next Disc",       "type": "audio",    "action": "media_next_disc"},
    174: {"name": "Volume Zone",     "type": "audio",    "action": "volume"},
    180: {"name": "Fireplace Toggle","type": "relay",    "action": "relay_toggle"},
    181: {"name": "IR TV Control",   "type": "av",       "action": "ir_command"},
}


def _is_scene_id(val: int) -> bool:
    """Return True if val falls in the Landmark scene zone ID range."""
    return SCENE_ZONE_MIN <= val <= SCENE_ZONE_MAX


def _parse_button_record(data: bytes, pos: int) -> dict | None:
    """Parse a single button record at the given offset.

    Button record format:
      [name_len u32]  — length of name including null terminator
      [name bytes]    — name string + null byte
      [vals DWORDs]   — 8+ fields containing scene zone refs and layout data

    Button structure (8 fields after name):
      Context-based buttons (context=0x8e): [ctx, 0, press_scene, hold_scene, ctx, ...]
      Action buttons (ROOM OFF, type=0x04):  [action, 0, 0, scene, action, ...]
      Single-tap (INTERCOM, type=0x01):      [action, scene, action, hold_t, hold_s, ...]
      Navigation buttons (type=0x03):        [type, 0, press, hold, ...]
    Returns a dict with name, offset_hex, press_scene, hold_scene, raw_vals,
    or None if the record is not a valid known button.
    """
    if pos + 8 > len(data):
        return None
    try:
        name_len = struct.unpack_from('<I', data, pos)[0]
        if not (3 <= name_len <= 30):
            return None
        name_bytes = data[pos + 4: pos + 4 + name_len]
        if len(name_bytes) != name_len or name_bytes[-1] != 0:
            return None
        name = name_bytes[:-1].decode('ascii')
    except (struct.error, UnicodeDecodeError):
        return None

    if name not in KNOWN_BUTTON_NAMES:
        return None

    after = pos + 4 + name_len
    try:
        vals = [struct.unpack_from('<I', data, after + i * 4)[0] for i in range(8)]
    except struct.error:
        return None

    # Determine press and hold scenes based on button type (first field)
    action_type = vals[0]
    press_scene: int | None = None
    hold_scene: int | None = None

    if action_type == 0x8e:       # Room navigation context button
        press_scene = vals[2] if _is_scene_id(vals[2]) else None
        hold_scene  = vals[3] if _is_scene_id(vals[3]) else None
    elif action_type == 0x04:     # Single action button (ROOM OFF / House All Off pattern)
        # Field[2] takes priority when non-zero (House All Off: [4,0,142,143,...])
        # Fall back to field[3] when field[2] is zero (ROOM OFF: [4,0,0,161,...])
        if _is_scene_id(vals[2]):
            press_scene = vals[2]
            hold_scene  = vals[3] if _is_scene_id(vals[3]) else None
        else:
            press_scene = vals[3] if _is_scene_id(vals[3]) else None
    elif action_type == 0x01:     # Single-tap (INTERCOM pattern)
        press_scene = vals[1] if _is_scene_id(vals[1]) else None
        hold_scene  = vals[4] if _is_scene_id(vals[4]) else None
    elif action_type == 0x03:     # Navigation / AV
        press_scene = vals[2] if _is_scene_id(vals[2]) else None
        hold_scene  = vals[3] if _is_scene_id(vals[3]) else None
    elif action_type == 0x02:     # Two-action button
        press_scene = vals[3] if _is_scene_id(vals[3]) else None
    else:
        # Fallback: take first scene-range value
        for v in vals:
            if _is_scene_id(v):
                press_scene = v
                break

    if press_scene is None and hold_scene is None:
        return None

    return {
        "name": name,
        "offset_hex": f"0x{pos:x}",
        "action_type": action_type,
        "press_scene": press_scene,
        "hold_scene": hold_scene,
        "raw_vals": vals,
    }


def parse_ppj_macros(data: bytes) -> dict:
    """Extract all button→scene zone mappings from a PPJ project file.

    Scans the entire PPJ for known button name strings, parses their
    associated scene zone IDs, and annotates each with semantic meaning.

    Returns a dict with:
      - metadata: extraction info
      - buttons:  list of button records with press/hold scene IDs
      - scenes:   dict of scene_id → semantic definition
    """
    if data[8:12] != PPJ_MAGIC:
        raise ValueError(f"Not a valid PPJ file (bad magic at offset 8: {data[8:12].hex()})")

    # Find all button records (keeping first occurrence of each name)
    found_names: set[str] = set()
    buttons: list[dict] = []

    pos = 0
    while pos < len(data) - 8:
        rec = _parse_button_record(data, pos)
        if rec is not None and rec['name'] not in found_names:
            found_names.add(rec['name'])
            # Annotate press scene
            if rec['press_scene']:
                rec['press_scene_info'] = SCENE_SEMANTICS.get(rec['press_scene'], {})
            if rec['hold_scene']:
                rec['hold_scene_info'] = SCENE_SEMANTICS.get(rec['hold_scene'], {})
            buttons.append(rec)
        pos += 1

    # Collect all referenced scene IDs
    referenced_ids: set[int] = set()
    for btn in buttons:
        if btn.get('press_scene'):
            referenced_ids.add(btn['press_scene'])
        if btn.get('hold_scene'):
            referenced_ids.add(btn['hold_scene'])

    scenes = {
        str(sid): SCENE_SEMANTICS[sid]
        for sid in sorted(referenced_ids)
        if sid in SCENE_SEMANTICS
    }

    buttons.sort(key=lambda b: b['name'])

    return {
        "metadata": {
            "source_format": "Landmark PPJ",
            "confirmed_anchors": [
                {"name": "ROOM OFF",      "offset": "0x19b2", "scene_id": 161},
                {"name": "INTERCOM",      "offset": "0x1a3f", "scene_id": 143},
                {"name": "House All Off", "offset": "0x10055","scene_id": 142},
            ],
            "scene_id_range": f"0x{SCENE_ZONE_MIN:02x}–0x{SCENE_ZONE_MAX:02x} ({SCENE_ZONE_MIN}–{SCENE_ZONE_MAX})",
            "notes": [
                "Light level percentages are inferred from button press/hold semantics",
                "Scene IDs 142, 143, 161 confirmed from binary anchor analysis",
                "PPJ internal scene zone IDs differ from PPD device zone IDs",
            ],
        },
        "buttons": buttons,
        "scenes": scenes,
    }


# ──────────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='Parse Landmark .ppj/.ppd project files'
    )
    parser.add_argument('file', nargs='?',
                        help='.ppj or .ppd file to parse')
    parser.add_argument('--ppd', help='.ppd device catalog file')
    parser.add_argument('--ppj', help='.ppj project file')
    parser.add_argument('--macros', action='store_true',
                        help='Extract button→macro/scene mappings from PPJ (requires --ppj)')
    parser.add_argument('--contacts', action='store_true',
                        help='Extract IN7 contact names from PPJ into "contacts" sub-list')
    parser.add_argument('--zones', action='store_true',
                        help='Extract AS16 zone names from PPJ into "zones" sub-list')
    parser.add_argument('--channels', action='store_true',
                        help='Extract RL8 relay channel names from PPJ into "channels" sub-list')
    parser.add_argument('--output', '-o', help='Output JSON file (default: stdout)')
    parser.add_argument('--indent', type=int, default=2,
                        help='JSON indent (default: 2)')
    args = parser.parse_args()

    result = {}

    # Determine files to parse
    ppd_path = args.ppd
    ppj_path = args.ppj

    if args.file:
        p = Path(args.file)
        if p.suffix.lower() == '.ppd':
            ppd_path = args.file
        elif p.suffix.lower() == '.ppj':
            ppj_path = args.file
        else:
            print(f"Unknown file extension: {p.suffix}", file=sys.stderr)
            sys.exit(1)

    if ppd_path:
        data = Path(ppd_path).read_bytes()
        device_types = parse_ppd_device_types(data)
        result['device_types'] = device_types
        print(f"[PPD] Parsed {len(device_types)} device type definitions",
              file=sys.stderr)

    if ppj_path:
        data = Path(ppj_path).read_bytes()

        if args.macros:
            # Macro extraction mode
            macro_result = parse_ppj_macros(data)
            result.update(macro_result)
            print(f"[PPJ] Extracted {len(macro_result['buttons'])} button→scene mappings",
                  file=sys.stderr)
            print(f"[PPJ] Referenced {len(macro_result['scenes'])} unique scene zones",
                  file=sys.stderr)
        else:
            # Default device extraction mode
            devices = parse_ppj_devices(data)
            result['devices'] = devices
            print(f"[PPJ] Parsed {len(devices)} installed devices",
                  file=sys.stderr)

            # Summary by type
            by_type = Counter(d['type_code'] for d in devices)
            for tc, count in sorted(by_type.items()):
                print(f"       {tc:12} × {count}", file=sys.stderr)

            # Floor and room come from the project's own records; the
            # name-based guess is kept alongside as 'room_guess'.
            floors_found = enrich_ppj_locations(devices, data)
            located = sum(1 for d in devices if d.get('room'))
            print(f"[PPJ] Locations: {len(floors_found)} floors, "
                  f"{located}/{len(devices)} devices placed in a room",
                  file=sys.stderr)

            # Sub-device enrichment (--contacts, --zones, --channels)
            do_contacts = args.contacts
            do_zones    = args.zones
            do_channels = args.channels
            if do_contacts or do_zones or do_channels:
                enrich_ppj_devices(devices, data,
                                   do_contacts=do_contacts,
                                   do_zones=do_zones,
                                   do_channels=do_channels)
                for dev in devices:
                    tc = dev.get('type_code', '')
                    if tc == 'PLC-IN7' and do_contacts:
                        n = len(dev.get('contacts', []))
                        print(f"[PPJ] IN7  s={dev['subnet']} slot={dev['bus_slot']}: "
                              f"{n} contacts extracted", file=sys.stderr)
                    elif tc == 'PLB-AS16' and do_zones:
                        n = len(dev.get('zones', []))
                        print(f"[PPJ] AS16 s={dev['subnet']} slot={dev['bus_slot']}: "
                              f"{n} zones extracted", file=sys.stderr)
                    elif tc == 'PLC-RL8' and do_channels:
                        n = len(dev.get('channels', []))
                        print(f"[PPJ] RL8  s={dev['subnet']} slot={dev['bus_slot']}: "
                              f"{n} channels extracted", file=sys.stderr)

    if not result:
        parser.print_help()
        sys.exit(1)

    output_json = json.dumps(result, indent=args.indent, ensure_ascii=False)

    if args.output:
        Path(args.output).write_text(output_json)
        print(f"Output written to {args.output}", file=sys.stderr)
    else:
        print(output_json)


if __name__ == '__main__':
    main()
