"""The weekday bit order in a scheduled event's day mask.

Measured by controlled change on 2026-12-11, not inferred.  One event was
saved three times from the Landmark editor -- all seven days, then Monday
only, then Tuesday only -- and each save differed from the one before it by
the save timestamp, the save counter and a single byte:

    0x7f  (all seven)  ->  0x02  (Monday)  ->  0x04  (Tuesday)

Monday landing on bit 1 and Tuesday on bit 2 fixes both the anchor and the
direction: bit 0 is Sunday and the week ascends from the least significant
bit.  One save alone could not have settled it -- Monday on bit 1 is equally
consistent with a Sunday-first week ascending and with a Saturday-first week
descending; the second day is what rules the alternative out.

The mask changed in place, so a day-of-week edit shifts nothing after it.
"""

import struct

from test_ppj_scheduled_events import _event, _ppj

import parse_landmark as P


def _one(mask: int) -> dict:
    """Parse a single event carrying the given mask."""
    result = P.parse_ppj_events(_ppj(_event('Porch Light', 18, 30, mask=mask)))
    assert len(result['events']) == 1, result
    return result['events'][0]


# --- the two bits the controlled change actually measured ----------------

def test_monday_only_is_bit_1():
    """0x02 was read off a save made with Monday alone ticked."""
    ev = _one(0x02)
    assert ev['day_names'] == ['Monday']
    assert ev['days'] == 'Monday'


def test_tuesday_only_is_bit_2():
    """0x04 was read off a save made with Tuesday alone ticked."""
    ev = _one(0x04)
    assert ev['day_names'] == ['Tuesday']
    assert ev['days'] == 'Tuesday'


# --- what those two bits imply for the rest of the week ------------------

def test_bit_0_is_sunday():
    assert _one(0x01)['day_names'] == ['Sunday']


def test_bit_6_is_saturday():
    assert _one(0x40)['day_names'] == ['Saturday']


def test_all_seven_bits_report_every_day_in_calendar_order():
    ev = _one(0x7f)
    assert ev['day_names'] == ['Sunday', 'Monday', 'Tuesday', 'Wednesday',
                               'Thursday', 'Friday', 'Saturday']
    assert ev['days'] == 'all'


def test_a_partial_mask_names_its_days_in_calendar_order():
    # 0x15 = bits 0, 2, 4
    assert _one(0x15)['day_names'] == ['Sunday', 'Tuesday', 'Thursday']
    assert _one(0x15)['days'] == 'Sunday, Tuesday, Thursday'


def test_weekdays_and_weekends_are_named_not_abbreviated():
    """No 'weekdays' shorthand: the file says which bits, so say which days.

    A mask of 0x3e is Monday through Friday, but calling it "weekdays" asserts
    an intent the file does not carry -- the owner ticked five boxes, and a
    reader may want to know which five.
    """
    assert _one(0x3e)['day_names'] == ['Monday', 'Tuesday', 'Wednesday',
                                       'Thursday', 'Friday']
    assert _one(0x41)['day_names'] == ['Sunday', 'Saturday']


def test_day_mask_is_still_reported_raw_alongside_the_names():
    """The raw value stays, so a caller can see what was decoded."""
    ev = _one(0x02)
    assert ev['day_mask'] == 0x02


# --- the guard rails that were already there must still hold -------------

def test_zero_mask_is_still_rejected():
    """An event that fires on no day is not a valid record."""
    data = _ppj(_event('Nowhere', 1, 2, mask=0))
    assert P.parse_ppj_events(data)['events'] == []


def test_mask_above_seven_bits_is_still_rejected():
    """Bit 7 has never been observed set; a record carrying it is not one."""
    data = _ppj(_event('Nowhere', 1, 2, mask=0x80))
    assert P.parse_ppj_events(data)['events'] == []


def test_the_parser_no_longer_claims_the_bit_order_is_unknown():
    """The 'not_established' list must not still disclaim what we measured."""
    meta = P.parse_ppj_events(_ppj(_event('Porch Light', 18, 30)))['metadata']
    unknowns = ' '.join(meta['not_established']).lower()
    assert 'weekday' not in unknowns
    assert 'which bit of day_mask' not in unknowns
