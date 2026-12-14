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


def _require_file_content(data: object, what: str) -> None:
    """Refuse anything that is not the file's bytes.

    Every documented invocation of these parsers passes a FILENAME on the
    command line, so handing the function a path instead of its content is the
    natural mistake. Caught here it names the problem; left to the first slice
    it surfaces later as an AttributeError inside the magic-number check,
    which points at the wrong line and says nothing about what was wanted.
    """
    if isinstance(data, str):
        raise TypeError(
            f"{what} takes the file's content, not a path: got a str. "
            f"Pass Path(<file>).read_bytes() instead."
        )
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError(
            f"{what} takes the file's content as bytes, not "
            f"{type(data).__name__}. Pass Path(<file>).read_bytes()."
        )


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
    _require_file_content(data, 'parse_ppd_device_types')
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

# MLC load_type values as stored in the PPJ's MLC config blocks.  A value
# outside this map is not a load type, which is how _build_mlc_load_type_index
# tells a real config block from a coincidental byte pattern -- so this table
# is load-bearing for the scan, not decoration.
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


# The fewest stem characters that can identify a card; see
# _ppj_card_matches_owner.
_PPJ_MIN_OWNER_STEM = 3


def _ppj_owner_stem(owner: str) -> list[str]:
    """Return the words of an owner object's name that name the *card*.

    An owner object is named "<card> <kind>" -- the kind being the phrase that
    identified it as an owner at all.  Dropping that phrase leaves the part
    that says which card, which is what matches the card's own device record.

    Words, not a string, because the match has to respect word boundaries: as
    a character prefix a shorter stem claims a longer card ('Tang' matches
    'Tango Relay Card'), and with both cards present the two lists simply swap
    -- a plausible-looking wrong list, which is what this join exists to stop.
    """
    stem = owner
    for pattern, _type_code in _LO_OWNER_PATTERNS:
        stem = stem.replace(pattern, ' ')
    return _ppj_norm_name(stem).split()


def _ppj_card_matches_owner(rec_name: str, stem: list[str]) -> bool:
    """True if *rec_name* is the card an owner with *stem* names."""
    if not stem or sum(len(word) for word in stem) < _PPJ_MIN_OWNER_STEM:
        # Too little left to be evidence of anything: it would match cards it
        # has nothing to do with, and a wrong match is worse than none because
        # the positional fallback at least warns.
        return False
    return _ppj_norm_name(rec_name).split()[:len(stem)] == stem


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


def _ppj_resolve_subdevice_owners(data: bytes, headers: list,
                                  warn_for: frozenset[str] = frozenset()
                                  ) -> dict[int, list[str]]:
    """Map each capacity-card header index to the load names it owns.

    *warn_for* names the card types whose problems the caller cares about.
    A regen asking only for audio zones has no use for a complaint about a
    relay card, and printing one reads as unrelated noise.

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
        warn = type_code in warn_for
        claimed: dict[int, list[str]] = {}

        # Assign the groups whose stem fits exactly one unclaimed card, and
        # repeat while that keeps narrowing the rest.  One card's name can be
        # a word-prefix of another's -- 'Tango' fits both 'Tango Relays' and
        # 'Tango Lower Relays' -- and taking the first match would pick by
        # header order, silently, because a match was found and was merely the
        # wrong one.  The narrower stem settles it: 'Tango Lower' fits one
        # card only, so claiming it first leaves 'Tango' a single candidate.
        waiting = list(type_groups)
        while waiting:
            deferred: list[tuple[str, list[str]]] = []
            for owner, group in waiting:
                stem = _ppj_owner_stem(owner)
                hits = [idx for idx, rec_name in type_cards
                        if idx not in claimed
                        and _ppj_card_matches_owner(rec_name, stem)]
                if len(hits) == 1:
                    claimed[hits[0]] = group
                else:
                    deferred.append((owner, group))
            if len(deferred) == len(waiting):
                # No group narrowed this round, so none ever will.
                break
            waiting = deferred

        # Whatever is still waiting cannot be settled from the file, so it
        # keeps the old positional handout -- the only reading left -- and says
        # which of the two reasons it is, because an unrecognised naming
        # convention and a name collision call for different corrections.
        for owner, group in waiting:
            stem = _ppj_owner_stem(owner)
            rival = [rec_name for idx, rec_name in type_cards
                     if idx not in claimed
                     and _ppj_card_matches_owner(rec_name, stem)]
            free = next((idx for idx, _rec_name in type_cards
                         if idx not in claimed), None)
            if free is None:
                if warn:
                    print(f"[PPJ] WARNING: owner object {owner!r} names "
                          f"{len(group)} load(s) but no {type_code} card is "
                          f"left to hold them; they are dropped. Check the "
                          f"card's name in the project file.", file=sys.stderr)
                continue
            if warn and len(rival) > 1:
                print(f"[PPJ] WARNING: owner object {owner!r} matches more "
                      f"than one {type_code} card by name "
                      f"({', '.join(repr(n) for n in rival)}); nothing in the "
                      f"file says which, so file order decides. Verify the "
                      f"resulting lists.", file=sys.stderr)
            elif warn:
                # Distinguish the two ways a lone candidate can be missing: no
                # card is named for this owner at all, or one is but another
                # owner with the same stem reached it first.  They call for
                # different corrections, so the diagnostic names the cause
                # rather than blaming the naming in both cases.
                taken_match = [rec_name for idx, rec_name in type_cards
                               if idx in claimed
                               and _ppj_card_matches_owner(rec_name, stem)]
                if taken_match:
                    print(f"[PPJ] WARNING: owner object {owner!r} names "
                          f"{type_code} card(s) "
                          f"({', '.join(repr(n) for n in taken_match)}) that "
                          f"another owner with the same stem claimed first; "
                          f"falling back to file order. Two controllers share "
                          f"a name prefix -- verify the resulting lists.",
                          file=sys.stderr)
                else:
                    print(f"[PPJ] WARNING: owner object {owner!r} matches no "
                          f"{type_code} card by name; falling back to file "
                          f"order. Verify the resulting list.",
                          file=sys.stderr)
            claimed[free] = group

        # Serve the cards in header order, carrying a controller's overflow
        # forward onto the unclaimed cards that follow it.
        pending: list[str] = []
        for idx, rec_name in type_cards:
            if idx in claimed:
                if pending and warn:
                    print(f"[PPJ] WARNING: {len(pending)} load(s) overflowed "
                          f"onto {type_code} card {rec_name!r}, which has an "
                          f"owner of its own; the overflow is dropped: "
                          f"{', '.join(pending)}", file=sys.stderr)
                pending = list(claimed[idx])
            resolved[idx] = pending[:capacity]
            pending = pending[capacity:]
        if pending and warn:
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
    # devices of the SAME target type on one slot are not separable by address
    # at all, since the project file holds none that differs -- but the name
    # join below does separate them, and only two that ALSO share a name are
    # left ambiguous.  Those fall back to this key and collapse onto one
    # entry, as they did before.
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
    #
    # Scoped to the sub-devices the caller actually asked for: a zones-only
    # regen has no use for the whole-file scan, nor for a complaint about a
    # relay card it is not collecting.
    wanted = frozenset(
        type_code for type_code, flag in (('PLC-IN7', do_contacts),
                                          ('PLC-RL8', do_channels)) if flag)
    owned_by_header = (_ppj_resolve_subdevice_owners(data, headers, wanted)
                       if wanted else {})

    # For each section header, find the device record that follows it, join it
    # to the device it describes, and hand the device its sub-devices: the
    # ownership link's verdict for a relay or contact card, and -- for the
    # AS16 alone, whose zone names carry no owner object -- the names of the
    # logical-object section identified below.
    for i, (h_pos, dev_type_id, type_code) in enumerate(headers):
        rec_pos, rec_name, rec_tc = _ppj_find_device_record(data, h_pos, scan=256)
        if rec_pos is None or rec_tc != type_code:
            continue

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

        if type_code in _SUBDEVICE_CAPACITY:
            # Relay channels and contact inputs come from the ownership link,
            # settled across the whole file before any card was served; read
            # this card's share off rather than take a turn in a queue.
            taken = owned_by_header.get(i, [])
            if not taken and type_code in wanted:
                # Silent success with an empty list is the shape of the
                # original bug, so a card that ends up holding nothing says
                # so -- whether it genuinely owns no loads or a match failed.
                print(f"[PPJ] WARNING: {type_code} card {rec_name!r} "
                      f"(s={subnet} slot={bus_slot}): no owned loads in the "
                      f"project file; its list is left empty. Expected names "
                      f"here means the ownership link or the card's name "
                      f"needs checking.", file=sys.stderr)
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

        # Only the AS16 reaches here.  Relay channels and contact inputs are
        # settled above from the ownership link, which every RL8 and IN7 goes
        # through; the positional scans those two used to need are gone with
        # it.  Zone names carry no owner object, so the AS16 still has to find
        # the section holding them.
        if type_code != 'PLB-AS16':
            continue

        rl8_positions = [hp for hp, _, tc in headers if tc == 'PLC-RL8']
        if not rl8_positions:
            continue

        # Zone names live in the Equipment Room RL8's section, which is NOT
        # reliably the nearest preceding RL8.  Once the AS16 object sorts
        # after a second RL8 -- adding a single keypad object was enough --
        # nearest-preceding selects that second section, which holds no zone
        # names, and every zone is silently dropped.  So identify the section
        # by what it contains, not by position.
        #
        # "Contains a zone name" is too weak a test on its own.  'Zone' is
        # overloaded across PHAST -- MLC dimmer channels carry a zone_id --
        # and a relay channel named "Pool Zone" or "HVAC Zone 1" is entirely
        # plausible.  Taking the FIRST section with any match would adopt such
        # a section wholesale and hand the AS16 the wrong zone list: a worse
        # failure than the empty list this replaced, and just as silent.  So
        # score every section and take the strongest, which a lone decoy name
        # cannot win.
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
            continue

        if not do_zones:
            continue

        # Only the names that read as audio zones are the AS16's; the rest of
        # the section is the RL8's relay channels, which it is served from the
        # ownership link instead.
        dev['zones'] = [
            {
                'index': idx,
                'name':  name,
                'room':  _zone_room_from_name(name),
            }
            for idx, name in enumerate(
                (n for n in lo_names if _is_zone_name(n)), start=1)
        ]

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

    Both are set to ``None`` when the record does not resolve, leaving the
    device unplaced rather than inventing a location for it: a value that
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
        # An unresolved record writes None, so a device the project places
        # nowhere stays placed nowhere. Nothing stands in for an assignment
        # the project did not make.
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

    The device name, type code, subnet, and bus slot are extracted. Room and
    floor are left unset here and filled in by enrich_ppj_locations, which
    reads the project's own record of where each device lives.

    For MLC devices (type_code == 'PLL-MLC'), the load_type field is also
    extracted from the config block (second name occurrence in the binary):
      'dimmer' → Incandescent/halogen dimmer (HA light entity)
      'switch' → Switch-configured MLC (HA switch entity)
      'mlv_elv' → Magnetic/Electronic Low Voltage dimmer
    """
    _require_file_content(data, 'parse_ppj_devices')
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

        room = None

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

# Button names that are Landmark's own vocabulary rather than any one
# installation's.  House controls, navigation and AV transport are what the
# editor and its keypad templates call these functions everywhere.
#
# A ROOM LIST USED TO SIT HERE and has been removed: sixteen names
# describing the rooms of the installation they were read from.  A comment
# claimed they came from
# "binary analysis of example.ppj", but no such file is in this repo and none
# of them appear in the bundled example device cache, while they do match a
# real project's device tree.  Room lists are named in CLAUDE.md as site data
# that must not live here.
#
# Nothing is lost by the removal: every one of those names was ALSO in the
# overlay's rooms.json, which _load_project_buttons merges below, so a
# configured project sees the identical set.  Without an overlay the result is
# fewer button names, which is the behaviour the note in that function already
# describes.  Site-specific button names belong in the overlay, not here --
# and because they are site-specific, no replacement list is added.
KNOWN_BUTTON_NAMES: set[str] = {
    # Core house controls
    'ROOM OFF', 'INTERCOM', 'House All Off', 'AUDIO OFF', 'FIREPLACE',
    # Navigation
    '-EXIT-', 'EXIT',
    # AV scene buttons
    'MUSIC', 'LIGHTS', 'OTHER',
    # AV transport
    'PLAY', 'STOP', 'PAUSE', 'MUTE', 'VOLUME',
    'PREV DISC', 'NEXT DISC', 'TRACK FWD', 'TRACK REV',
}

def _load_project_buttons() -> None:
    """Merge site-specific button names from the project overlay.

    rooms.json carries two lexicons. The room half fed the name-based room
    guess and retired with it; the button half is still the only source of
    site-specific keypad button names, so it is loaded on its own here.

    Optional enrichment, so an unresolved overlay is not fatal -- but it is
    reported, because parsing with only the generic lexicon produced
    confusingly generic output before.
    """
    proj = project_dir()
    if proj is None:
        print(
            'NOTE: no project overlay resolved; using generic button names only.\n'
            '      Select one with: python3 tools/use_project.py <name>',
            file=sys.stderr,
        )
        return
    rooms_file = proj / 'rooms.json'
    if not rooms_file.exists():
        return
    data = json.loads(rooms_file.read_text(encoding='utf-8'))
    KNOWN_BUTTON_NAMES.update(data.get('buttons', []))


_load_project_buttons()


# A scene id in a .ppj is a bare number, and that is all the file gives.
#
# This module used to carry a SCENE_SEMANTICS table assigning every id a name,
# an action and a brightness. It was removed because none of it was measured.
# Names like "Full Bright" and "Intercom Activate" are strings that appear in
# no project file -- the extractor wrote them -- and the level percentages were
# labelled "inferred from button press/hold semantics" in a comment while being
# emitted as data. The automation generator then turned a guessed 30% into a
# device actually set to 30%.
#
# Two ways of recovering the semantics honestly were tried and failed:
#
#   * No fixed offset links a name to its scene id. The rule that works for one
#     record (name + name_len + 12) yields the right id for ROOM OFF and the
#     wrong one for House All Off and INTERCOM. Positional rules read off a
#     single record type do not transfer -- the same lesson the device and
#     variable records taught.
#   * Scene ids are per-installation. What one site programs as scene 144
#     another programs as something else, so no table could be right for every
#     project even in principle.
#
# What the file does support is the mapping: this button, pressed or held,
# references this scene id. That is what extraction reports. Recovering what a
# scene actually does needs a controlled change -- set one scene to a
# distinctive level, save, and diff -- not a lookup table.


def _scene_entry(scene_id: int, referenced_by: list[dict]) -> dict:
    """Build a scene record carrying only what the project file states."""
    return {
        'scene_id': scene_id,
        'referenced_by': referenced_by,
    }


def _is_scene_id(val: int) -> bool:
    """Return True if val falls in the Landmark scene zone ID range."""
    return SCENE_ZONE_MIN <= val <= SCENE_ZONE_MAX


def _button_name_at(data: bytes, pos: int) -> str | None:
    """Return the known button name whose record starts at pos, if any."""
    if pos + 8 > len(data):
        return None
    try:
        name_len = struct.unpack_from('<I', data, pos)[0]
        if not (3 <= name_len <= 30):
            return None
        raw = data[pos + 4: pos + 4 + name_len]
        if len(raw) != name_len or raw[-1] != 0:
            return None
        name = raw[:-1].decode('ascii')
    except (struct.error, UnicodeDecodeError):
        return None
    return name if name in KNOWN_BUTTON_NAMES else None


def _button_vals_at(data: bytes, pos: int, name_len: int) -> list[int]:
    """The eight u32 fields following a button's name, or [] if truncated."""
    after = pos + 4 + name_len
    try:
        return [struct.unpack_from('<I', data, after + i * 4)[0]
                for i in range(8)]
    except struct.error:
        return []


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
    """Census the known button names in a PPJ, and the scene ids they reach.

    Scans every byte offset for a length-prefixed known button name. That
    search is not selective: a project stores the same name once per keypad
    page, menu reference and label mentioning it, so one name routinely
    matches tens or hundreds of times. A match is a candidate, not an
    identified button, and nothing here reports which record a keypad uses --
    that needs the button-to-keypad binding, which is not decoded.

    Nothing is annotated with semantic meaning: a scene id is a bare number
    in the file, and what the scene DOES is not recorded in a .ppj at all.

    Returns a dict with:
      - metadata:           extraction info, including what this cannot say
      - buttons:            names whose candidates agree on the scene ids,
                            each with the candidate_count behind it
      - ambiguous_buttons:  names whose candidates disagree; no id is chosen
      - unresolved_buttons: names found from which no candidate yielded an id
      - scenes:             scene_id → which unambiguous button reaches it
    """
    _require_file_content(data, 'parse_ppj_macros')
    if data[8:12] != PPJ_MAGIC:
        raise ValueError(f"Not a valid PPJ file (bad magic at offset 8: {data[8:12].hex()})")

    # Every candidate for every name, in file order.
    #
    # A name match is a place to look, not an identified button. This scan
    # tries all 1-byte offsets for a length-prefixed known name, and a real
    # project stores the same name once per keypad page, menu reference and
    # label that mentions it -- so one generic name matches tens or hundreds
    # of times, scattered across the whole file.
    #
    # This loop used to keep the FIRST match per name and drop the rest with
    # no trace, for resolved and unresolved names alike. Two defects came out
    # of that. The pick was arbitrary: lowest file offset is evidence of
    # nothing, and the winner can sit hundreds of kilobytes from the record a
    # keypad references. And the drop was silent: one record per name reads
    # as "the buttons of this installation" when it is really "one candidate
    # per name, out of however many there were".
    #
    # There is no measured rule that picks the real record out of a name's
    # candidates -- finding one needs the button-to-keypad binding, which is
    # not decoded. So this does not tie-break harder. It counts every
    # candidate, and declines to name a button unless the choice is forced.
    candidates: dict[str, list[tuple[int, dict | None]]] = {}

    pos = 0
    while pos < len(data) - 8:
        name = _button_name_at(data, pos)
        if name is not None:
            candidates.setdefault(name, []).append(
                (pos, _parse_button_record(data, pos)))
        pos += 1

    buttons: list[dict] = []

    # Names whose candidates disagree about the scene ids. Reporting either
    # one as "the" button would assert a fact the file does not support, so
    # the disagreement is the finding.
    ambiguous: list[dict] = []

    # Names found in the file from which no candidate yielded a scene id.
    # Non-empty means extraction is incomplete, not that the project is.
    unresolved: list[dict] = []

    for name, cands in sorted(candidates.items()):
        resolving = [(at, rec) for at, rec in cands if rec is not None]

        if not resolving:
            first = cands[0][0]
            vals = _button_vals_at(data, first, len(name) + 1)
            unresolved.append({
                'name': name,
                'offset_hex': f'0x{first:x}',
                'candidate_count': len(cands),
                'resolving_count': 0,
                'raw_vals': vals,
                'scene_range_values': [v for v in vals if _is_scene_id(v)],
            })
            continue

        # Whether a choice is needed at all is decided by the answers, not by
        # the number of records: many candidates that all report the same
        # (press, hold) pair make the selection irrelevant.
        #
        # The answer is the WHOLE (press, hold) tuple, deliberately. Comparing
        # the two fields independently would resolve more names, and it is the
        # obvious-looking "fix" to make here -- don't make it without first
        # decoding what a differing field means. `_parse_button_record` leaves
        # `hold_scene` as None for an action_type it has no hold path for
        # (0x02 is one), so a name whose candidates are a 0x02 record and a
        # 0x8e record can disagree on the tuple while agreeing on press.
        # Calling that unanimous reads the None as "this button has no hold
        # action", when it can equally mean "this record type's hold field is
        # not decoded" -- and if the two records describe different buttons,
        # the agreeing press id is a coincidence, not a measurement. So this
        # under-resolves on purpose: a name sent to `ambiguous_buttons`
        # carries its offsets and is reported, never dropped.
        answers = {(rec['press_scene'], rec['hold_scene'])
                   for _, rec in resolving}
        if len(answers) > 1:
            ambiguous.append({
                'name': name,
                'candidate_count': len(cands),
                'resolving_count': len(resolving),
                'offsets_hex': [f'0x{at:x}' for at, _ in resolving],
                'scene_ids': sorted({sid for pair in answers for sid in pair
                                     if sid is not None}),
            })
            continue

        # One answer: report it, with the census that produced it.
        rec = dict(resolving[0][1])
        rec['candidate_count'] = len(cands)
        rec['resolving_count'] = len(resolving)
        buttons.append(rec)

    # Collect all referenced scene IDs
    referenced_ids: set[int] = set()
    for btn in buttons:
        if btn.get('press_scene'):
            referenced_ids.add(btn['press_scene'])
        if btn.get('hold_scene'):
            referenced_ids.add(btn['hold_scene'])

    # Which button reaches each scene, and how it is triggered. Press and
    # hold are distinct macros, so both are recorded against the id.
    refs: dict[int, list[dict]] = {}
    for btn in buttons:
        for key, trigger in (('press_scene', 'press'), ('hold_scene', 'hold')):
            sid = btn.get(key)
            if sid is not None:
                refs.setdefault(sid, []).append(
                    {'button': btn['name'], 'trigger': trigger})

    scenes = {
        str(sid): _scene_entry(sid, refs.get(sid, []))
        for sid in sorted(referenced_ids)
    }

    buttons.sort(key=lambda b: b['name'])

    return {
        "metadata": {
            "source_format": "Landmark PPJ",
            "scene_id_range": f"0x{SCENE_ZONE_MIN:02x}–0x{SCENE_ZONE_MAX:02x} ({SCENE_ZONE_MIN}–{SCENE_ZONE_MAX})",
            "what_this_does_not_say": [
                "What a scene DOES. A scene id is a bare number in the file; "
                "its name, action and brightness are not recorded here and "
                "cannot be read from the project. Recovering one needs a "
                "controlled change: set a scene to a distinctive level, save, "
                "and diff the two files.",
                "Scene ids are per-installation. An id means whatever this "
                "project programmed it to mean, and nothing about any other "
                "site.",
                "PPJ internal scene zone ids differ from PPD device zone ids.",
                "Which record a keypad actually uses. A button name occurs "
                "many times in a project -- once per page, menu reference "
                "and label that mentions it -- and a matched name is a "
                "candidate, not an identified button. candidate_count says "
                "how many were found; a name whose candidates disagree is "
                "reported under ambiguous_buttons rather than resolved by "
                "guessing.",
            ],
        },
        "buttons": buttons,
        "scenes": scenes,
        # Names whose candidates resolve to different scene ids. The file
        # does not say which record a keypad uses, so none is reported as
        # the button -- the disagreement is what was measured.
        "ambiguous_buttons": ambiguous,
        "unresolved_buttons": unresolved,
    }



# ──────────────────────────────────────────────────────────────────────────────
# PPJ PARSER — Scheduled Events
# ──────────────────────────────────────────────────────────────────────────────

# The only fixed bytes in a scheduled-event record, and therefore the scan's
# anchor: u32 2 followed by u32 0x20, sitting between the clock time and the
# event's name.  Eight constant bytes recur by chance in a megabyte of project
# data, so every candidate is validated field by field before it counts --
# an anchor hit is a place to look, not a finding.
_EVENT_ANCHOR = struct.pack('<II', 2, 0x20)

# Bytes behind the anchor, in the order the record stores them.
_EVENT_BACK = 16          # object_a, object_b, day_mask, pad+time
_EVENT_DATE_BACK = 20     # the optional date sits one u32 further back

_DAY_MASK_ALL = 0x7f      # all seven days

# Bit position -> weekday, measured by controlled change on 2026-12-11 rather
# than assumed.  One event was saved three times from the Landmark editor --
# all seven days, then Monday alone, then Tuesday alone -- and each save
# differed from the previous one by the save timestamp, the save counter and a
# single byte: 0x7f -> 0x02 -> 0x04.
#
# Monday on bit 1 and Tuesday on bit 2 fixes the anchor and the direction
# together: bit 0 is Sunday and the week ascends from the least significant
# bit.  Monday alone would not have settled it, being equally consistent with
# a Sunday-first week ascending and a Saturday-first week descending.
_WEEKDAYS = ('Sunday', 'Monday', 'Tuesday', 'Wednesday',
             'Thursday', 'Friday', 'Saturday')


def _day_names(day_mask: int) -> list[str]:
    """The weekdays a day mask selects, in calendar order."""
    return [name for bit, name in enumerate(_WEEKDAYS)
            if day_mask & (1 << bit)]


def _describe_days(day_mask: int) -> str:
    """A human reading of a day mask.

    'all' for the full week, otherwise the day names.  Deliberately no
    'weekdays'/'weekends' shorthand: the file records which bits are set, and
    collapsing five of them into a word asserts an intent it does not carry.
    """
    if day_mask == _DAY_MASK_ALL:
        return 'all'
    return ', '.join(_day_names(day_mask)) or f'mask:0x{day_mask:02x}'


def _decode_ppj_date(raw: bytes) -> str | None:
    """Decode Landmark's packed date: [u8 day][u8 month<<4][u16 year LE].

    Confirmed against 26 saves of one project spanning 2014-2026: the month
    occupies the high nibble of the second byte (February 0x20, June 0x60,
    July 0x70, December 0xc0) and its low nibble is always zero.  Returns None
    for an all-zero field -- which is how the records after the first in a
    table store it -- and for anything that is not a real calendar date, so a
    coincidental byte run is never reported as a timestamp.
    """
    if len(raw) != 4 or raw == b'\0\0\0\0':
        return None
    day, packed = raw[0], raw[1]
    year = int.from_bytes(raw[2:4], 'little')
    month = packed >> 4
    if packed & 0x0f:
        return None
    if not (1 <= day <= 31 and 1 <= month <= 12 and 1980 <= year <= 2100):
        return None
    return f'{year:04d}-{month:02d}-{day:02d}'


def _decode_ppj_timestamp(data: bytes) -> str | None:
    """Decode the .ppj header's save timestamp at offset 0x1d.

    Layout: [u8 sec][u8 min][u8 hour][u8 day][u8 month<<4][u16 year LE] -- the
    packed date documented above with a time in front of it.

    Confirmed across 26 saves of one project: the live project's decoded stamp
    equals its file mtime to the second, and each backup's decoded stamp equals
    the mtime of the file it was taken from, which is what a
    backup-before-save chain produces. Returns None unless the whole stamp is
    a real instant, so a coincidental run of bytes is never reported as one.
    """
    if len(data) < 0x24:
        return None
    sec, minute, hour, day, packed = data[0x1d:0x22]
    year = int.from_bytes(data[0x22:0x24], 'little')
    month = packed >> 4
    if packed & 0x0f:
        return None
    if not (0 <= sec <= 59 and 0 <= minute <= 59 and 0 <= hour <= 23):
        return None
    if not (1 <= day <= 31 and 1 <= month <= 12 and 1980 <= year <= 2100):
        return None
    return (f'{year:04d}-{month:02d}-{day:02d} '
            f'{hour:02d}:{minute:02d}:{sec:02d}')


def parse_ppj_events(data: bytes) -> dict:
    """Extract Landmark's timed events -- a macro name plus when it fires.

    These run on the Landmark PC, not on the MCU, which is why they cannot be
    recovered from a packet capture: an event that has not fired yet puts
    nothing on the wire.  For a bridge replacing Landmark they are the only
    record of the installation's time-of-day programme.

    Record layout, reading forward to the name:

        [u32 object_a][u32 object_b][u32 day_mask][u16 zero]
        [u8 minute][u8 hour][u32 2][u32 0x20][u32 name_len][name\\0]

    Returns a dict with:
      - project_date: the .ppj header's own date (offset 0x20)
      - events:       one record per event, in file order
      - metadata:     what was measured, and what is left uninterpreted

    ``days`` names the weekdays for ANY mask, not just a full one.  This
    docstring used to say the opposite -- that the bit order was unknowable
    because every event measured ran all seven days -- and that stopped being
    true earlier in this branch, when a controlled change measured it: one
    event was saved Monday-only and then Tuesday-only, and the mask byte read
    0x7f, 0x02, 0x04.  See ``_WEEKDAYS`` and ``metadata['day_mask_bit_order']``,
    which have said so since.

    ``last_modified`` is still reported rather than interpreted: it is present
    only on the first record of a table and is null elsewhere.
    """
    _require_file_content(data, 'parse_ppj_events')
    if data[8:12] != PPJ_MAGIC:
        raise ValueError(
            f"Not a valid PPJ file (bad magic at offset 8: {data[8:12].hex()})")

    events: list[dict] = []
    pos = 0
    while True:
        hit = data.find(_EVENT_ANCHOR, pos)
        if hit < 0:
            break
        pos = hit + 1

        if hit < _EVENT_BACK:
            continue
        name_len_at = hit + len(_EVENT_ANCHOR)
        if name_len_at + 4 > len(data):
            continue

        minute, hour = data[hit - 2], data[hit - 1]
        pad = int.from_bytes(data[hit - 4:hit - 2], 'little')
        day_mask = int.from_bytes(data[hit - 8:hit - 4], 'little')
        object_b = int.from_bytes(data[hit - 12:hit - 8], 'little')
        object_a = int.from_bytes(data[hit - 16:hit - 12], 'little')

        # Every one of these is a real constraint on a real record, and
        # together they are what separate an event from eight lucky bytes.
        if pad != 0:
            continue
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            continue
        if not (1 <= day_mask <= _DAY_MASK_ALL):
            continue

        name_len = int.from_bytes(data[name_len_at:name_len_at + 4], 'little')
        if not (2 <= name_len <= 200):
            continue
        name_at = name_len_at + 4
        if name_at + name_len > len(data):
            continue
        raw = data[name_at:name_at + name_len - 1]
        if data[name_at + name_len - 1] != 0:
            continue
        if not raw or any(b < 0x20 or b > 0x7e for b in raw):
            continue

        date_raw = (data[hit - _EVENT_DATE_BACK:hit - _EVENT_BACK]
                    if hit >= _EVENT_DATE_BACK else b'')

        events.append({
            'name':          raw.decode('latin-1'),
            'offset_hex':    f'0x{name_at:x}',
            'time':          f'{hour:02d}:{minute:02d}',
            'hour':          hour,
            'minute':        minute,
            'day_mask':      day_mask,
            'days':          _describe_days(day_mask),
            'day_names':     _day_names(day_mask),
            'object_a':      object_a,
            'object_b':      object_b,
            'last_modified': _decode_ppj_date(date_raw),
        })

    return {
        'project_date': _decode_ppj_date(data[0x20:0x24]),
        'project_saved': _decode_ppj_timestamp(data),
        'events': events,
        'metadata': {
            'source_format': 'Landmark PPJ',
            'record': ('[u32 object_a][u32 object_b][u32 day_mask][u16 zero]'
                       '[u8 minute][u8 hour][u32 2][u32 0x20]'
                       '[u32 name_len][name\\0]'),
            'how_identified': (
                'Diffed two saves of one project. The date field changed with '
                'the save date and nothing else did, which fixed the record '
                'boundary; the layout then read the same in both files at '
                'different offsets.'),
            'offsets_are_not_stable': (
                'The region moves between saves -- it shifted by ~130 KiB when '
                'one project shrank -- so this scans for the anchor rather '
                'than reading a fixed offset.'),
            'day_mask_bit_order': (
                'Measured by controlled change on 2026-12-11, not inferred. '
                'One event was saved three times -- all seven days, then '
                'Monday alone, then Tuesday alone -- and each save differed '
                'from the one before it by the save timestamp, the save '
                'counter and a single byte: 0x7f, then 0x02, then 0x04. Bit 0 '
                'is Sunday and the week ascends from the least significant '
                'bit. The byte changed in place, so a day-of-week edit shifts '
                'nothing after it.'),
            'not_established': [
                'What object_a and object_b point at. They are small and equal '
                'to each other in the events measured, consistent with an '
                'object id, but nothing here resolves them.',
                'Why an astronomical event never appears in this scan. '
                'Landmark supports them and this record has no field for one, '
                'so they live in a separate structure -- see '
                'parse_ppj_astronomical, which decodes it. They carry no name '
                'string either: deleting a named clock event between two '
                'saves removed its string and added none, so an astronomical '
                'event references its target by id. Finding none here '
                'therefore means this scan does not reach them, NOT that a '
                'project has none.',
            ],
        },
    }

# ─────────────────────────────────────────────────────────────────────────────
# PPJ PARSER — Astronomical Clock
# ─────────────────────────────────────────────────────────────────────────────

# The object that owns the astronomical configuration. Located by name, never
# by offset: across 31 saves of one project this record moved between 0x8a902
# and 0xa07c4, so any hardcoded offset would be wrong for most of them.
_ASTRO_OBJECT = b'Astronomical Clock Manager'

# Bytes between the object's type string and its payload.
_ASTRO_HEADER_GAP = 13

# The geographic fix sits in the .ppj header, not in the object.
_GEO_LEN_AT = 0x58

# Entry field meanings, read off the Landmark UI rather than guessed. The
# manager renders an entry of [1, N, 1, 0] as "N minutes before sunset",
# and its editor offers "At N minutes / before|after / sunrise|sunset". That
# fixes 1 -> sunset and 0 -> before. The OTHER value of each pair is inferred
# from the dialog being a two-way radio button, not observed in a file, so an
# unrecognised value decodes to None instead of to the remaining name.
_ASTRO_SOLAR = {1: 'sunset', 0: 'sunrise'}
_ASTRO_DIRECTION = {0: 'before', 1: 'after'}
_ASTRO_OBSERVED = {'solar': 1, 'direction': 0}


def parse_ppj_astronomical(data: bytes) -> dict:
    """Extract the astronomical clock's location and its offset entries.

    Landmark computes sunrise and sunset from a stored latitude and longitude
    and holds a small table of minute offsets measured against them. Both
    halves are needed to reproduce an astronomically-driven event outside
    Landmark: an offset is meaningless without the place it is measured at.

    Geographic fix, in the .ppj header:

        0x58  [u32 name_len][name\0][double longitude][double latitude]

    Offset table, in the Astronomical Clock Manager object's payload:

        [u32 total_bytes][u32 entry_count][entry x entry_count]
        entry = [u32 field_0][u32 offset_minutes][u32 field_2][u32 field_3]

    ``offset_minutes`` is the field established by experiment: a project's
    sunset offset was edited to a different number of minutes and saved, and
    exactly this field moved to match while every other byte of the record
    held still.  The numbers a particular installation uses are that
    installation's configuration and are deliberately not recorded here. The length and count words are established
    structurally -- one save carries two entries and reads total=40 count=2
    where every other save reads total=24 count=1, and 8 + 16*count predicts
    both.

    The remaining fields were named from the Landmark UI, not from a hunch.
    The manager renders an entry of the form [1, N, 1, 0] as "N minutes
    before sunset", and its editor offers "At N minutes / before|after /
    sunrise|sunset" -- so field_2 == 1 is sunset and field_3 == 0 is
    before. Each complement (0 -> sunrise, 1 -> after) is
    inferred from the dialog being a two-way radio, NOT observed in a file, so
    an entry carrying one is flagged ``inferred: True`` and any unrecognised
    value decodes to None rather than to the remaining name. The raw numbers
    stay in the output beside the names.

    An entry count is NOT an event count. The manager offers "At sunrise",
    "At sunset" and "At event" as three separate triggers, and only "At event"
    needs a row here -- so a project running a sunrise trigger plus one custom
    event reads entry_count 1 while having two astronomical events.

    Returns location, latitude, longitude and entries; location is None when
    the header holds no plausible fix.
    """
    _require_file_content(data, 'parse_ppj_astronomical')
    if data[8:12] != PPJ_MAGIC:
        raise ValueError(
            f"Not a valid PPJ file (bad magic at offset 8: {data[8:12].hex()})")

    out: dict = {
        'location': None,
        'latitude': None,
        'longitude': None,
        'entry_count_declared': None,
        'entries': [],
    }

    # --- geographic fix ----------------------------------------------------
    if len(data) >= _GEO_LEN_AT + 4:
        nlen = struct.unpack_from('<I', data, _GEO_LEN_AT)[0]
        at = _GEO_LEN_AT + 4
        if 2 <= nlen <= 64 and at + nlen + 16 <= len(data):
            raw = data[at:at + nlen - 1]
            if raw and all(0x20 <= b <= 0x7e for b in raw):
                lon, lat = struct.unpack_from('<2d', data, at + nlen)
                if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                    out['location'] = raw.decode('latin-1')
                    out['latitude'] = lat
                    out['longitude'] = lon

    # --- offset table ------------------------------------------------------
    i = data.find(_ASTRO_OBJECT)
    if i < 0:
        return out

    pos = i + len(_ASTRO_OBJECT) + 1
    if pos + 4 > len(data):
        return out
    tlen = struct.unpack_from('<I', data, pos)[0]
    if not (1 <= tlen <= 200):
        return out
    pos += 4 + tlen + _ASTRO_HEADER_GAP
    if pos + 8 > len(data):
        return out

    total, count = struct.unpack_from('<2I', data, pos)
    out['entry_count_declared'] = count
    # 8 bytes of header plus 16 per entry is the relation that identified this
    # layout. A record failing it is not this record, so report nothing rather
    # than slicing whatever happens to follow.
    if not (0 <= count <= 64) or total != 8 + 16 * count:
        return out
    if pos + total > len(data):
        return out

    for e in range(count):
        at = pos + 8 + e * 16
        f0, offset, f2, f3 = struct.unpack_from('<4I', data, at)
        solar = _ASTRO_SOLAR.get(f2)
        direction = _ASTRO_DIRECTION.get(f3)
        entry = {
            'index': e,
            'entry_id': f0,
            'offset_minutes': offset,
            'solar_event': solar,
            'direction': direction,
            'field_2_raw': f2,
            'field_3_raw': f3,
            'inferred': (solar is not None
                         and f2 != _ASTRO_OBSERVED['solar']) or
                        (direction is not None
                         and f3 != _ASTRO_OBSERVED['direction']),
        }
        if solar and direction:
            entry['description'] = (f'{offset} minutes {direction} {solar}'
                                    if offset else f'at {solar}')
        else:
            entry['description'] = None
        out['entries'].append(entry)

    return out



# ──────────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────────

# ---------------------------------------------------------------------------
# Step lists: what a trigger actually does
# ---------------------------------------------------------------------------
#
# A trigger -- a macro, an astronomical event, a keypad button -- owns an
# ordered list of steps.  Each step is either a COMMAND (a target object and
# an operation on it) or a DELAY.  The container:
#
#     [u32 total][u32 1][u32 owner_kind][u32 owner_id][u32 1][u32 0]
#     [u32 step_count][step x step_count]
#
# ``total`` counts from its own word to the end of the last step, so the
# container self-checks.  A step's second word is its NODE TYPE:
#
#     type 0, command:  [u32 len][u32 0][u32 kind][u32 owner][u32 1]
#                       [u32 step_id][u32 object_id][u32 command]
#                       [u32 payload_len][payload]      len == 36 + payload_len
#
#     type 8, delay:    [u32 32][u32 8][u32 kind][u32 owner][u32 1]
#                       [u32 step_id][u32 value][u32 unit]
#
# This was established by parsing a project's macros and checking every one
# against the Landmark editor's own display: nine macros, step counts and
# contents matching throughout, and the container-total check satisfied in all
# seventeen containers found in the file with no false positives.
#
# TWO EARLIER READINGS IN THIS MODULE WERE WRONG and are corrected here:
#
#   * ``[10][1001]`` was documented as a constant present in every record.  It
#     is ``[owner_kind][owner_id]`` -- constant across ONE list because a list
#     has one owner.  Macros carry [9][macro_id].  Treating it as a constant
#     is why a scan of a whole project found exactly one list and concluded
#     macro programming was stored "in some other shape": it was not.
#   * The sixth word was called a sequence, "1-based position in the list".
#     It is a step ID.  One macro's twelve steps carry ids 13, 2, 9, 1, 4, 5,
#     6, 7, 8, 12, 10, 11 in the order the editor displays them, so DISPLAY
#     ORDER IS FILE ORDER and the id is a creation tag.  It read 1..n in the
#     list first measured only because those steps were added in one sitting.

_STEP_FIXED = 36                 # command-step bytes before the payload
_STEP_DELAY_LEN = 32
_NODE_COMMAND = 0
_NODE_DELAY = 8
_STEP_MAX_LEN = 4096
_STEP_MAX_COUNT = 512
_CONTAINER_HEADER = 28
_CONTAINER_MAX_TOTAL = 1 << 16

# Delay units, from the editor rendering the same field three ways.
_DELAY_UNITS = {1: 'tenths', 2: 'seconds', 3: 'minutes'}
_DELAY_SECONDS = {1: 0.1, 2: 1.0, 3: 60.0}

# Command numbers are a PER-CLASS enumeration: the same number means
# different things depending on what the target is, and no global table
# exists.  The project measured shows this directly -- 1002 is "turn on to
# last setting" on a load and renders "Turn ... Off" on a gas fireplace, and
# 1000 selects a scene on the scene manager while calling a macro on the macro
# manager.  So nothing here names a command unless the caller states the
# class, and only 'load' is known.
_LOAD_COMMANDS = {
    1002: 'turn on to last setting',
    1004: 'dimmer press',
    1005: 'dimmer release',
    1006: 'LED',
    1008: 'set level',
    1009: 'ramp to level over time',
}

# Payload size per load command.  Encoding is per command, not per file: 1006
# stores a boolean as 0xff/0x00 while 1008 stores a level as 0-100, so one
# convention applied to both reads an LED as 255% brightness.
_LOAD_PAYLOAD_LEN = {1002: 0, 1004: 0, 1005: 0, 1006: 1, 1008: 1, 1009: 5}

_LED_ON, _LED_OFF = 0xff, 0x00
_TENTHS_PER_SECOND = 10


def ppj_load_payload_len(command: int) -> int:
    """Payload size in bytes for a known load command, else 0."""
    return _LOAD_PAYLOAD_LEN.get(command, 0)


def _decode_load_payload(command: int, payload: bytes) -> dict:
    """Named fields for a load command whose payload is the expected size.

    A payload of the wrong size decodes to nothing: the raw bytes are already
    reported, and slicing fields out of a record that does not match the
    layout would dress a mismatch up as data.
    """
    if len(payload) != _LOAD_PAYLOAD_LEN.get(command, -1):
        return {}
    if command == 1008:
        return {'level': payload[0]}
    if command == 1006:
        led = True if payload[0] == _LED_ON else (
            False if payload[0] == _LED_OFF else None)
        return {'led': led}
    if command == 1009:
        tenths = struct.unpack_from('<I', payload, 1)[0]
        return {
            'level': payload[0],
            'duration_tenths': tenths,
            'duration_seconds': tenths / _TENTHS_PER_SECOND,
        }
    return {}


def decode_ppj_step(data: bytes, pos: int,
                    target_class: str | None = None) -> dict | None:
    """Decode one step -- a command or a delay -- or None if there is none.

    ``target_class`` names what a command's target is, and only ``'load'`` is
    understood.  Without it the command number is reported raw and
    ``command_name`` is None, because these enumerations are per class and
    applying the one table available to an unknown target would invent a
    meaning.
    """
    if pos < 0 or pos + _STEP_DELAY_LEN > len(data):
        return None
    length, node_type = struct.unpack_from('<2I', data, pos)
    owner_kind, owner_id, one = struct.unpack_from('<3I', data, pos + 8)
    if one != 1:
        return None

    if node_type == _NODE_DELAY:
        if length != _STEP_DELAY_LEN or pos + length > len(data):
            return None
        step_id, value, unit = struct.unpack_from('<3I', data, pos + 20)
        seconds = _DELAY_SECONDS.get(unit)
        return {
            'offset': pos, 'length': length, 'node': 'delay',
            'owner_kind': owner_kind, 'owner_id': owner_id,
            'step_id': step_id, 'value': value,
            'unit_raw': unit, 'unit': _DELAY_UNITS.get(unit),
            'seconds': None if seconds is None else value * seconds,
        }

    if node_type != _NODE_COMMAND:
        return None
    if pos + _STEP_FIXED > len(data):
        return None
    payload_len, = struct.unpack_from('<I', data, pos + 32)
    if not (_STEP_FIXED <= length <= _STEP_MAX_LEN):
        return None
    if length != _STEP_FIXED + payload_len or pos + length > len(data):
        return None
    step_id, object_id, command = struct.unpack_from('<3I', data, pos + 20)
    payload = data[pos + _STEP_FIXED:pos + length]
    out: dict = {
        'offset': pos, 'length': length, 'node': 'command',
        'owner_kind': owner_kind, 'owner_id': owner_id,
        'step_id': step_id, 'object_id': object_id, 'command': command,
        'command_name': None, 'target_class': target_class,
        'payload': payload.hex(),
    }
    if target_class == 'load':
        out['command_name'] = _LOAD_COMMANDS.get(command)
        out.update(_decode_load_payload(command, payload))
    return out


def parse_ppj_step_list(data: bytes, pos: int, count: int,
                        target_class: str | None = None) -> list | None:
    """Read ``count`` consecutive steps starting at ``pos``.

    Returns None if any step fails to parse.  Partial results are not
    returned: a half-read list looks exactly like a complete one to a caller,
    and would under-report a trigger's programming rather than failing
    visibly.
    """
    if pos < 0 or count < 0 or count > _STEP_MAX_COUNT:
        return None
    out, at = [], pos
    for _ in range(count):
        step = decode_ppj_step(data, at, target_class=target_class)
        if step is None:
            return None
        out.append(step)
        at += step['length']
    return out


def decode_ppj_step_container(data: bytes, pos: int) -> dict | None:
    """Read a step container at ``pos``, or None if this is not one.

    The total-length check is what makes a whole-file scan safe: it ties the
    header to the exact bytes its steps consume, so a chance byte pattern has
    to agree with a sum it cannot control.
    """
    if pos < 0 or pos + _CONTAINER_HEADER > len(data):
        return None
    total, one_a, owner_kind, owner_id, one_b, zero, count = \
        struct.unpack_from('<7I', data, pos)
    if one_a != 1 or one_b != 1 or zero != 0:
        return None
    if not (_CONTAINER_HEADER <= total <= _CONTAINER_MAX_TOTAL):
        return None
    if pos + total > len(data) or not (0 <= count <= _STEP_MAX_COUNT):
        return None
    steps = parse_ppj_step_list(data, pos + _CONTAINER_HEADER, count)
    if steps is None:
        return None
    end = pos + _CONTAINER_HEADER + sum(s['length'] for s in steps)
    if end != pos + total:
        return None
    if any(s['owner_kind'] != owner_kind or s['owner_id'] != owner_id
           for s in steps):
        return None
    return {
        'offset': pos, 'total': total, 'owner_kind': owner_kind,
        'owner_id': owner_id, 'step_count': count, 'steps': steps,
    }


_OWNER_KIND_MACRO = 9


def _scan_step_containers(data: bytes) -> list:
    """Step containers found by scanning, INCLUDING false positives.

    Private, and private for a reason.  The container check ties a header to
    the bytes its steps consume, which is strong for a list of several steps
    and weak for a list of one: a single-step container constrains only a
    couple of words, and a megabyte of project data throws those up by chance.
    Scanning one project yields 171 candidates where the corroborated count is
    far lower, so this must not be exposed as "the project's step lists".

    Scans byte by byte rather than on a word grid: a one-byte payload leaves
    the stream out of 4-byte alignment, so a container following one does not
    sit on a word boundary.
    """
    if not data:
        return []
    out, pos, end = [], 0, len(data) - _CONTAINER_HEADER
    while pos < end:
        found = decode_ppj_step_container(data, pos)
        if found is None:
            pos += 1
            continue
        out.append(found)
        pos += found['total']
    return out


def parse_ppj_macro_steps(data: bytes) -> list:
    """Every macro in the project, with the steps it runs.

    Anchored on the macro table rather than on the scan alone.  The table
    self-checks twice over -- its total must match the bytes its entries
    consume, and each entry names the next by id -- so the set of real macro
    ids is known before any scanning happens.  A candidate container counts
    only if it is owned by kind 9 and by an id that table lists, which turns a
    weak structural match into a corroborated one.

    Each macro reports ``steps``, or None where no container was found and
    ``ambiguous: True`` where more than one matched.  A macro with no steps is
    reported as such rather than omitted, so a gap in the decode stays visible
    instead of looking like a macro that does nothing.
    """
    table = parse_ppj_macro_table(data)
    if not table['macros']:
        return []
    by_id: dict[int, list] = {}
    for found in _scan_step_containers(data):
        if found['owner_kind'] == _OWNER_KIND_MACRO:
            by_id.setdefault(found['owner_id'], []).append(found)
    out = []
    for macro in table['macros']:
        matches = by_id.get(macro['id'], [])
        entry = {
            'id': macro['id'],
            'name': macro['name'],
            'steps': matches[0]['steps'] if len(matches) == 1 else None,
            'step_count': matches[0]['step_count'] if len(matches) == 1 else None,
        }
        if len(matches) > 1:
            entry['ambiguous'] = True
        out.append(entry)
    return out


# ---------------------------------------------------------------------------
# The macro table
# ---------------------------------------------------------------------------
#
#     [u32 total][u32 high_id][u32 count][u32 head_id]
#     entry = [u32 name_len][name\0][u32 id][u32 next_id]
#
# ``total`` counts from the word after it to the end of the last entry, and
# each entry names the next by id, so the table self-checks twice over.  Both
# checks are applied: scanning a megabyte project for this shape finds the
# table and nothing else.
#
# The table holds names and ids ONLY.  A macro's steps are not in it and have
# not been located, so nothing here reports what a macro does.

_MACRO_MIN_TOTAL = 16
_MACRO_MAX_TOTAL = 1 << 16
_MACRO_MAX_COUNT = 512
_MACRO_MAX_NAME = 128
_MACRO_HEADER = 16


def _read_macro_table_at(data: bytes, pos: int) -> dict | None:
    """Read the table at ``pos``, or None if this is not one."""
    if pos + _MACRO_HEADER > len(data):
        return None
    total, high_id, count, head_id = struct.unpack_from('<4I', data, pos)
    if not (_MACRO_MIN_TOTAL <= total <= _MACRO_MAX_TOTAL):
        return None
    if not (1 <= count <= _MACRO_MAX_COUNT):
        return None
    macros, at = [], pos + _MACRO_HEADER
    for _ in range(count):
        if at + 4 > len(data):
            return None
        nlen, = struct.unpack_from('<I', data, at)
        if not (2 <= nlen <= _MACRO_MAX_NAME) or at + 4 + nlen + 8 > len(data):
            return None
        raw = data[at + 4:at + 4 + nlen - 1]
        if data[at + 4 + nlen - 1] != 0:
            return None
        if not raw or not all(0x20 <= b <= 0x7e for b in raw):
            return None
        mid, nxt = struct.unpack_from('<2I', data, at + 4 + nlen)
        macros.append({'name': raw.decode('latin-1'), 'id': mid,
                       'next_id': nxt})
        at += 4 + nlen + 8
    if at != pos + 4 + total:
        return None
    # NOT a termination check. This compares each entry's next_id against the
    # NEXT ENTRY IN THE TABLE, so the final entry's next_id is never read: a
    # tail pointing back into the middle of the list leaves chain True. What
    # it asserts is "the table is stored in forward-chain order from
    # head_id", and nothing about where the chain ends. Real projects do have
    # a tail next_id naming an earlier entry; whether that is a stale field,
    # a free-list pointer or a real wrap is unmeasured.
    chain = all(macros[i]['next_id'] == macros[i + 1]['id']
                for i in range(len(macros) - 1))
    return {
        'offset': pos,
        'count': count,
        'high_id': high_id,
        'head_id': head_id,
        'chain_consistent': chain and macros[0]['id'] == head_id,
        'macros': macros,
    }


def parse_ppj_macro_table(data: bytes) -> dict:
    """Find and read the project's macro name table.

    Returns the macros with their ids. An absent or unreadable table gives an
    empty list rather than raising: a project need not define a macro.

    ``chain_consistent`` means "stored in forward-chain order from head_id".
    It is not a termination check -- the last entry's ``next_id`` is never
    examined -- so do not read the result as a linked list that ends.
    """
    empty = {'offset': None, 'count': None, 'high_id': None, 'head_id': None,
             'chain_consistent': None, 'macros': []}
    if not data:
        return empty
    for pos in range(0, max(0, len(data) - _MACRO_HEADER), 4):
        found = _read_macro_table_at(data, pos)
        if found is not None:
            return found
    return empty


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
    parser.add_argument('--events', action='store_true',
                        help='Extract Landmark timed events from PPJ (requires --ppj)')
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

        if args.events:
            # Scheduled-event extraction mode
            event_result = parse_ppj_events(data)
            result.update(event_result)
            astro = parse_ppj_astronomical(data)
            result['astronomical'] = astro
            print(f"[PPJ] Project saved: {event_result['project_saved']}",
                  file=sys.stderr)
            print(f"[PPJ] Extracted {len(event_result['events'])} "
                  f"scheduled event(s)", file=sys.stderr)
            for ev in event_result['events']:
                print(f"       {ev['time']}  days={ev['days']:<12} "
                      f"{ev['name']}", file=sys.stderr)
            if astro['location'] or astro['entries']:
                print(f"[PPJ] Astronomical clock: {astro['location']} "
                      f"lat={astro['latitude']} lon={astro['longitude']}",
                      file=sys.stderr)
                for en in astro['entries']:
                    desc = en['description'] or (
                        f"offset {en['offset_minutes']} min, "
                        f"unrecognised flags "
                        f"({en['field_2_raw']}, {en['field_3_raw']})")
                    flag = '  [complement inferred]' if en['inferred'] else ''
                    print(f"       {desc}{flag}", file=sys.stderr)
                if not astro['entries']:
                    print("       no offset entries", file=sys.stderr)
        elif args.macros:
            # Macro extraction mode
            macro_result = parse_ppj_macros(data)
            result.update(macro_result)
            print(f"[PPJ] Extracted {len(macro_result['buttons'])} button→scene mappings",
                  file=sys.stderr)
            # Report the names NOT resolved as loudly as the ones that were.
            # A count of what was extracted, printed alone, reads as a count
            # of what the project holds.
            if macro_result['ambiguous_buttons']:
                amb = macro_result['ambiguous_buttons']
                print(f"[PPJ] WARNING: {len(amb)} known button name(s) matched "
                      f"several records that disagree about the scene id, so "
                      f"none was chosen -- a name is a candidate, not a "
                      f"button, see ambiguous_buttons:", file=sys.stderr)
                for b in amb:
                    print(f"       {b['name']}: {b['resolving_count']} of "
                          f"{b['candidate_count']} records resolve, to scenes "
                          f"{b['scene_ids']}", file=sys.stderr)
            if macro_result['unresolved_buttons']:
                print(f"[PPJ] WARNING: "
                      f"{len(macro_result['unresolved_buttons'])} known "
                      f"button(s) yielded no scene id -- extraction is "
                      f"incomplete, see unresolved_buttons:", file=sys.stderr)
                for b in macro_result['unresolved_buttons']:
                    inr = b['scene_range_values']
                    hint = (f" (scene-range value(s) present at unread "
                            f"positions: {inr})" if inr else '')
                    print(f"       {b['name']} @{b['offset_hex']}"
                          f" vals={b['raw_vals']}{hint}", file=sys.stderr)
            print(f"[PPJ] Referenced {len(macro_result['scenes'])} unique scene zones",
                  file=sys.stderr)
            # The macro table is a separate structure from the button/scene
            # mapping above: it names the project's macros, and anchors the
            # step lists that parse_ppj_macro_steps then reads.
            macro_table = parse_ppj_macro_table(data)
            result['macro_table'] = macro_table
            if macro_table['macros']:
                print(f"[PPJ] Macro table at "
                      f"0x{macro_table['offset']:06x}: "
                      f"{macro_table['count']} macro(s) defined",
                      file=sys.stderr)
                steps = parse_ppj_macro_steps(data)
                result['macro_steps'] = steps
                for m in steps:
                    if m['steps'] is None:
                        note = ('ambiguous -- more than one container'
                                if m.get('ambiguous') else 'steps not found')
                        print(f"       id {m['id']:<4} {m['name']:<22} "
                              f"[{note}]", file=sys.stderr)
                        continue
                    print(f"       id {m['id']:<4} {m['name']:<22} "
                          f"{m['step_count']} step(s)", file=sys.stderr)
                    for s in m['steps']:
                        if s['node'] == 'delay':
                            unit = s['unit'] or f"unit:{s['unit_raw']}"
                            print(f"           delay {s['value']} {unit}",
                                  file=sys.stderr)
                        else:
                            pay = s['payload'] or '-'
                            print(f"           object {s['object_id']:<6} "
                                  f"command {s['command']:<6} payload {pay}",
                                  file=sys.stderr)
            else:
                print("[PPJ] No macro table found", file=sys.stderr)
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

            # Floor and room come from the project's own records.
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
