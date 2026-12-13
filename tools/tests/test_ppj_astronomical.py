"""Tests for astronomical-clock extraction from a Landmark .ppj binary.

Landmark computes sunrise and sunset from a stored latitude and longitude and
keeps a table of minute offsets measured against them. Both halves matter to a
bridge replacing Landmark: an offset of N minutes means nothing without the
place it is measured at, and an astronomically-driven event cannot be
reproduced from a packet capture because it leaves no trace until it fires.

How the layout was established, and how far that evidence reaches:

  * ``offset_minutes`` -- by experiment. A project's sunset offset was edited
    to a different number of minutes and saved; exactly this field moved to
    match while every other byte of the record held still.
  * The length and count words -- structurally. One save of that project
    carries two entries and reads total=40 count=2 where every other save
    reads total=24 count=1, and ``8 + 16 * count`` predicts both. The parser
    requires that relation, so a record failing it is treated as not being
    this record at all.
  * ``solar_event`` and ``direction`` -- from the Landmark UI, for the values
    observed. The manager was seen rendering an entry of the form
    ``[1, N, 1, 0]`` as "N minutes before sunset", and its editor as
    "At N minutes / before|after / sunrise|sunset". That fixes
    ``1 -> sunset`` and ``0 -> before``. Each complement is inferred from the
    radio buttons rather than seen in a file, so an entry using one is flagged
    ``inferred``, and a value seen in neither decodes to None -- nothing
    proves the field is boolean. The raw numbers are kept either way, so a
    later correction can be checked against already-extracted data.

The record is found by object name, never by offset: across 31 saves of one
project it moved between 0x8a902 and 0xa07c4.

Fixtures are synthetic. The coordinates below are a round number in the middle
of the Atlantic, chosen so they cannot be mistaken for any installation's.
"""
from __future__ import annotations

import struct

import parse_landmark as P

ASTRO_NAME = b'Astronomical Clock Manager'
TEST_LAT = 10.5
TEST_LON = -20.25


def _lenstr(raw: bytes) -> bytes:
    return struct.pack('<I', len(raw) + 1) + raw + b'\0'


def _entry(field_0: int, offset: int, field_2: int, field_3: int) -> bytes:
    return struct.pack('<4I', field_0, offset, field_2, field_3)


def _ppj(entries: list[bytes] | None,
         location: bytes | None = b'Nowhere',
         lat: float = TEST_LAT, lon: float = TEST_LON,
         total_override: int | None = None) -> bytes:
    """A buffer with the .ppj magic, a header geo fix, and an astro object."""
    head = bytearray(0x80)
    head[8:12] = P.PPJ_MAGIC
    if location is not None:
        head[0x58:0x5c] = struct.pack('<I', len(location) + 1)
        head[0x5c:0x5c + len(location) + 1] = location + b'\0'
        at = 0x5c + len(location) + 1
        head[at:at + 16] = struct.pack('<2d', lon, lat)

    body = b''
    if entries is not None:
        total = total_override if total_override is not None \
            else 8 + 16 * len(entries)
        body = (ASTRO_NAME + b'\0' + _lenstr(b'Unknown')
                + b'\0' * P._ASTRO_HEADER_GAP
                + struct.pack('<2I', total, len(entries))
                + b''.join(entries))
    return bytes(head) + body


# ---------------------------------------------------------------------------
# The geographic fix
# ---------------------------------------------------------------------------

def test_location_and_coordinates_are_decoded():
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 15, 1, 0)]))
    assert got['location'] == 'Nowhere'
    assert got['latitude'] == TEST_LAT
    assert got['longitude'] == TEST_LON


def test_longitude_precedes_latitude():
    """Confirmed from the editor's own header-writing code.

    The routine that writes the .ppj header stores the longitude member before
    the latitude member, so this is measured rather than inferred from one
    file's values. It is still worth a test: a swap is silent for any site
    whose latitude and longitude are both small, so the fixture uses values
    differing in sign and magnitude.
    """
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 15, 1, 0)]))
    assert got['longitude'] < 0 < got['latitude']


def test_impossible_coordinates_are_refused():
    got = P.parse_ppj_astronomical(
        _ppj([_entry(1, 15, 1, 0)], lat=999.0, lon=0.0))
    assert got['location'] is None
    assert got['latitude'] is None


def test_missing_geo_fix_leaves_location_none_without_failing():
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 15, 1, 0)], location=None))
    assert got['location'] is None
    # The offset table is independent of the fix and must still be read.
    assert got['entries'][0]['offset_minutes'] == 15


# ---------------------------------------------------------------------------
# The offset table
# ---------------------------------------------------------------------------

def test_single_entry_offset_is_extracted():
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 15, 1, 0)]))
    assert got['entry_count_declared'] == 1
    assert [e['offset_minutes'] for e in got['entries']] == [15]


def test_two_entries_are_both_extracted():
    """The two-entry case is what revealed 8 + 16 * count."""
    got = P.parse_ppj_astronomical(
        _ppj([_entry(1, 20, 1, 0), _entry(2, 20, 1, 1)]))
    assert got['entry_count_declared'] == 2
    assert [(e['entry_id'], e['offset_minutes'],
             e['field_2_raw'], e['field_3_raw'])
            for e in got['entries']] == [(1, 20, 1, 0), (2, 20, 1, 1)]


def test_the_observed_entry_renders_as_the_ui_renders_it():
    """[1, N, 1, 0] is what Landmark shows as "N minutes before sunset".

    This is the one field combination with ground truth behind it: the manager
    was seen rendering an entry of this shape in exactly those words. The
    minute count is the installation's own configuration and plays no part in
    the decode, so a fictional 20 stands in for it here. If the decode ever
    drifts, this is the test that should fail.
    """
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 20, 1, 0)]))
    entry = got['entries'][0]
    assert entry['solar_event'] == 'sunset'
    assert entry['direction'] == 'before'
    assert entry['description'] == '20 minutes before sunset'
    assert entry['inferred'] is False


def test_complement_values_are_flagged_as_inferred():
    """0 -> sunrise and 1 -> after come from the dialog's radio buttons.

    Neither has been seen in a file paired with a known rendering, so an entry
    using one is decoded but marked, rather than presented as measured.
    """
    got = P.parse_ppj_astronomical(_ppj([_entry(2, 15, 0, 1)]))
    entry = got['entries'][0]
    assert entry['description'] == '15 minutes after sunrise'
    assert entry['inferred'] is True


def test_an_unobserved_value_is_not_given_a_name():
    """A third value for either flag must decode to None, not to a guess.

    The radio buttons imply two values each, but nothing proves the field is
    boolean -- a mode this project never used could carry a third. Guessing
    would be invisible once it reached a JSON file.
    """
    got = P.parse_ppj_astronomical(_ppj([_entry(1, 25, 7, 9)]))
    entry = got['entries'][0]
    assert entry['solar_event'] is None
    assert entry['direction'] is None
    assert entry['description'] is None
    # The raw values survive so the unknown case is still diagnosable.
    assert (entry['field_2_raw'], entry['field_3_raw']) == (7, 9)


def test_raw_values_are_kept_beside_the_decoded_names():
    """A decoded name must never be the only record of what the file said.

    The names rest on a photograph of one UI rendering. Keeping the raw numbers
    means a later correction can be checked against extracted data instead of
    requiring every project to be re-parsed.
    """
    got = P.parse_ppj_astronomical(_ppj([_entry(2, 25, 1, 1)]))
    entry = got['entries'][0]
    assert set(entry) == {'index', 'entry_id', 'offset_minutes', 'solar_event',
                          'direction', 'field_2_raw', 'field_3_raw',
                          'inferred', 'description'}


def test_length_word_inconsistent_with_count_yields_no_entries():
    """A record that fails 8 + 16*count is not this record; report nothing."""
    got = P.parse_ppj_astronomical(
        _ppj([_entry(1, 15, 1, 0)], total_override=36))
    assert got['entries'] == []
    # The declared count is still surfaced, so the mismatch is visible rather
    # than looking like an empty table.
    assert got['entry_count_declared'] == 1


def test_absent_astro_object_is_not_an_error():
    got = P.parse_ppj_astronomical(_ppj(None))
    assert got['entries'] == []
    assert got['entry_count_declared'] is None
    assert got['location'] == 'Nowhere'


def test_zero_entries_is_a_valid_empty_table():
    got = P.parse_ppj_astronomical(_ppj([]))
    assert got['entry_count_declared'] == 0
    assert got['entries'] == []


# ---------------------------------------------------------------------------
# Guard rails shared with the other parsers
# ---------------------------------------------------------------------------

def test_rejects_a_path_instead_of_bytes():
    try:
        P.parse_ppj_astronomical('some/file.ppj')
    except TypeError as exc:
        assert 'not a path' in str(exc) or 'content' in str(exc)
    else:
        raise AssertionError('expected TypeError')


def test_rejects_a_file_without_the_ppj_magic():
    try:
        P.parse_ppj_astronomical(b'\0' * 256)
    except ValueError as exc:
        assert 'PPJ' in str(exc)
    else:
        raise AssertionError('expected ValueError')
