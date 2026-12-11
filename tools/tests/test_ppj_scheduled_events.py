"""Tests for scheduled-event extraction from a Landmark .ppj binary.

Landmark runs timed events on the PC: each one fires a named macro at a
wall-clock time on a set of weekdays.  Nothing in this repo read them, so a
project's whole time-of-day programme was invisible to the bridge that
replaces Landmark -- the one part of the installation that cannot be recovered
by listening to the bus, because an event that has not fired yet puts nothing
on the wire.

The record was identified by diffing two saves of the same project.  Layout,
reading forward to the name:

    [u32 object_a][u32 object_b][u32 day_mask][u16 zero]
    [u8 minute][u8 hour][u32 2][u32 0x20][u32 name_len][name\\0]

``[u32 2][u32 0x20]`` is the only fixed pair, so it is the anchor; everything
else is read relative to it and then validated, because an eight-byte constant
occurs by chance in a megabyte of project data.  A scan that trusted the
anchor alone would mint events out of noise.

Two things are deliberately NOT asserted here, because the evidence does not
support them:

  * The bit-to-weekday mapping.  Every event in the project that produced this
    layout carries mask 0x7f -- all seven days -- so the file cannot say which
    bit is Monday.  ``days`` is reported as 'all' for 0x7f and left as a raw
    mask otherwise.
  * The per-event date.  Only the first record of the table carries one; the
    rest hold zeros where it sits.  It is reported when non-zero and null
    otherwise, rather than being presented as a field every event has.

Fixtures are synthetic: no installation data is needed to exercise the layout,
and event names are the kind of thing a real project names after its rooms.
"""
from __future__ import annotations

import struct

import parse_landmark as P


def _lenstr(s: str) -> bytes:
    """Landmark's length-prefixed, null-terminated string."""
    raw = s.encode('latin-1')
    return struct.pack('<I', len(raw) + 1) + raw + b'\0'


def _event(name: str, hour: int, minute: int, mask: int = 0x7f,
           a: int = 2, b: int = 2, date: bytes = b'\0\0\0\0') -> bytes:
    """One scheduled-event record, laid out as the .ppj stores it."""
    return (
        date
        + struct.pack('<III', a, b, mask)
        + struct.pack('<H', 0)
        + bytes([minute, hour])
        + struct.pack('<II', 2, 0x20)
        + _lenstr(name)
    )


def _ppj(body: bytes, day: int = 11, month: int = 12, year: int = 2026) -> bytes:
    """A buffer with the .ppj magic and header date, then arbitrary body."""
    head = bytearray(0x40)
    head[8:12] = P.PPJ_MAGIC
    head[0x20] = day
    head[0x21] = month << 4
    head[0x22:0x24] = struct.pack('<H', year)
    return bytes(head) + body


# ---------------------------------------------------------------------------
# The records themselves
# ---------------------------------------------------------------------------

def test_extracts_each_event_with_its_time_and_name():
    data = _ppj(
        b'\0' * 32
        + _event('Alpha Lighting (On)', 18, 30)
        + b'\0' * 12
        + _event('Alpha Lighting (Off)', 23, 30, a=3, b=3)
        + b'\0' * 12
        + _event('Bravo Exterior Lighting (Off)', 6, 5, a=4, b=4)
    )
    events = P.parse_ppj_events(data)['events']

    assert [e['name'] for e in events] == [
        'Alpha Lighting (On)',
        'Alpha Lighting (Off)',
        'Bravo Exterior Lighting (Off)',
    ]
    assert [(e['hour'], e['minute']) for e in events] == [(18, 30), (23, 30), (6, 5)]
    assert [e['time'] for e in events] == ['18:30', '23:30', '06:05']


def test_object_ids_are_reported():
    data = _ppj(_event('Charlie Scene', 7, 0, a=9, b=9))
    ev = P.parse_ppj_events(data)['events'][0]
    assert ev['object_a'] == 9
    assert ev['object_b'] == 9


# ---------------------------------------------------------------------------
# The day mask: reported, not interpreted
# ---------------------------------------------------------------------------

def test_full_mask_reports_all_days():
    data = _ppj(_event('Delta Scene', 12, 0, mask=0x7f))
    ev = P.parse_ppj_events(data)['events'][0]
    assert ev['day_mask'] == 0x7f
    assert ev['days'] == 'all'


def test_partial_mask_names_its_days():
    """The bit order was measured on 2026-12-11, so a partial mask is named.

    This test previously asserted the opposite -- that a partial mask stay
    raw -- because naming days from an unverified bit order would have been a
    guess wearing the costume of an extraction. A controlled change settled
    the order (see test_ppj_day_mask.py), so naming them is now a reading.
    """
    data = _ppj(_event('Echo Scene', 9, 15, mask=0x15))
    ev = P.parse_ppj_events(data)['events'][0]
    assert ev['day_mask'] == 0x15
    assert ev['day_names'] == ['Sunday', 'Tuesday', 'Thursday']
    assert ev['days'] == 'Sunday, Tuesday, Thursday'


# ---------------------------------------------------------------------------
# Rejecting coincidence: the anchor alone is not evidence
# ---------------------------------------------------------------------------

def test_impossible_clock_times_are_rejected():
    data = _ppj(_event('Foxtrot Scene', 25, 30) + _event('Golf Scene', 4, 61))
    assert P.parse_ppj_events(data)['events'] == []


def test_zero_day_mask_is_rejected():
    """An event that runs on no day is not an event."""
    data = _ppj(_event('Hotel Scene', 10, 0, mask=0))
    assert P.parse_ppj_events(data)['events'] == []


def test_non_zero_padding_word_is_rejected():
    bad = (
        struct.pack('<III', 2, 2, 0x7f)
        + struct.pack('<H', 1)          # must be zero in a real record
        + bytes([30, 18])
        + struct.pack('<II', 2, 0x20)
        + _lenstr('India Scene')
    )
    assert P.parse_ppj_events(_ppj(bad))['events'] == []


def test_unprintable_name_is_rejected():
    bad = (
        struct.pack('<III', 2, 2, 0x7f)
        + struct.pack('<H', 0)
        + bytes([30, 18])
        + struct.pack('<II', 2, 0x20)
        + struct.pack('<I', 6) + b'\x01\x02\x03\x04\x05' + b'\0'
    )
    assert P.parse_ppj_events(_ppj(bad))['events'] == []


def test_the_anchor_pair_alone_does_not_produce_an_event():
    """The 8-byte anchor occurs by chance; only a whole valid record counts."""
    data = _ppj(b'\0' * 64 + struct.pack('<II', 2, 0x20) + b'\0' * 64)
    assert P.parse_ppj_events(data)['events'] == []


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

def test_header_date_is_decoded():
    """[u8 day][u8 month<<4][u16 year] -- confirmed across 26 saves, 2014-2026."""
    got = P.parse_ppj_events(_ppj(b'', day=14, month=2, year=2014))
    assert got['project_date'] == '2014-02-14'


def test_event_date_is_reported_only_when_present():
    with_date = _event('Juliet Scene', 18, 30,
                       date=bytes([11, 12 << 4]) + struct.pack('<H', 2026))
    without = _event('Kilo Scene', 23, 30, a=3, b=3)
    events = P.parse_ppj_events(_ppj(b'\0' * 32 + with_date
                                     + b'\0' * 12 + without))['events']
    assert events[0]['last_modified'] == '2026-12-11'
    assert events[1]['last_modified'] is None


def test_implausible_event_date_is_dropped_not_reported():
    data = _ppj(_event('Lima Scene', 18, 30,
                       date=bytes([99, 0xf0]) + struct.pack('<H', 1234)))
    assert P.parse_ppj_events(data)['events'][0]['last_modified'] is None


# ---------------------------------------------------------------------------
# Guard rails shared with the other parsers
# ---------------------------------------------------------------------------

def test_rejects_a_path_instead_of_bytes():
    try:
        P.parse_ppj_events('some/file.ppj')
    except TypeError as exc:
        assert 'not a path' in str(exc) or 'content' in str(exc)
    else:
        raise AssertionError('expected TypeError')


def test_rejects_a_file_without_the_ppj_magic():
    try:
        P.parse_ppj_events(b'\0' * 128)
    except ValueError as exc:
        assert 'PPJ' in str(exc)
    else:
        raise AssertionError('expected ValueError')


# ---------------------------------------------------------------------------
# The header's full save timestamp
# ---------------------------------------------------------------------------

def _ppj_stamped(sec: int, minute: int, hour: int,
                 day: int, month: int, year: int) -> bytes:
    head = bytearray(0x40)
    head[8:12] = P.PPJ_MAGIC
    head[0x1d] = sec
    head[0x1e] = minute
    head[0x1f] = hour
    head[0x20] = day
    head[0x21] = month << 4
    head[0x22:0x24] = struct.pack('<H', year)
    return bytes(head)


def test_header_timestamp_is_decoded():
    """The date at 0x20 is the tail of a timestamp that starts at 0x1d."""
    got = P.parse_ppj_events(_ppj_stamped(21, 22, 8, 11, 12, 2026))
    assert got['project_saved'] == '2026-12-11 08:22:21'
    assert got['project_date'] == '2026-12-11'


def test_header_timestamp_rejects_an_impossible_clock():
    got = P.parse_ppj_events(_ppj_stamped(61, 22, 8, 11, 12, 2026))
    assert got['project_saved'] is None
    # The date half is still readable, and is still reported.
    assert got['project_date'] == '2026-12-11'


def test_header_timestamp_rejects_a_dirty_month_nibble():
    data = bytearray(_ppj_stamped(21, 22, 8, 11, 12, 2026))
    data[0x21] = (12 << 4) | 3          # low nibble is always zero in a real file
    got = P.parse_ppj_events(bytes(data))
    assert got['project_saved'] is None
