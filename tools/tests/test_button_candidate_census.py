"""A button name occurs many times in a .ppj; the scan must not pick one.

`parse_ppj_macros` finds button records by scanning every byte offset for a
length-prefixed known button name. That search is not selective: a real
project stores the same name once per keypad page, menu reference and label
that mentions it, so a single generic name can match hundreds of times.

The scan used to keep the FIRST match for each name, by ascending file
offset, and drop the rest without a trace -- for `buttons` and for
`unresolved_buttons` alike:

    if rec is not None and rec['name'] not in found_names:
    elif rec is None:
        if seen is not None and seen not in unresolved:

Two separate defects came out of that, and these tests pin both:

  * The pick was arbitrary. Lowest offset is not evidence of anything; the
    record that wins can sit hundreds of kilobytes from the one a keypad
    actually references, and nothing in the output said which was chosen or
    that a choice had been made at all.
  * The drop was silent. An output listing one record per name reads as "the
    buttons of this installation" when it is really "one candidate per name,
    out of however many there were".

The fix is not a better tie-break -- there is no measured rule that
identifies the real record, and inventing one would repeat the mistake the
module's own `what_this_does_not_say` warns about. The fix is to count every
candidate, and to decline to name a button whenever the choice is not forced.
"""
from __future__ import annotations

import struct

import parse_landmark as P

# Far outside the scene id range and not a plausible name length, so filler
# never parses as a record of its own.
FILLER = b'\xff' * 64


def _record(name: str, vals: tuple[int, ...]) -> bytes:
    """One button record: [name_len u32][name + NUL][8 u32]."""
    nb = name.encode('ascii') + b'\x00'
    return struct.pack('<I', len(nb)) + nb + struct.pack('<8I', *vals)


def _ppj(*records: bytes) -> bytes:
    """A buffer with a valid .ppj magic and the given records, well separated."""
    out = bytearray(bytes(8) + P.PPJ_MAGIC + FILLER)
    for rec in records:
        out += rec + FILLER
    return bytes(out)


# action_type 0x8e reads press from vals[2] and hold from vals[3].
def _resolving(press: int, hold: int = 0) -> tuple[int, ...]:
    return (0x8e, 0, press, hold, 0x8e, 0, 0, 0)


# No field lands in the scene range, so no branch yields an id.
NON_RESOLVING: tuple[int, ...] = (0x8e, 0, 2, 3, 0x8e, 0, 0, 0)


def _by_name(entries: list[dict]) -> dict[str, dict]:
    return {e['name']: e for e in entries}


class TestCandidatesAreCounted:
    """Nothing is dropped without a number saying so."""

    def test_every_candidate_offset_is_counted(self):
        data = _ppj(
            _record('MUSIC', NON_RESOLVING),
            _record('MUSIC', _resolving(142)),
            _record('MUSIC', _resolving(150)),
        )
        out = P.parse_ppj_macros(data)
        entry = (_by_name(out['buttons']) | _by_name(out['unresolved_buttons'])
                 | _by_name(out['ambiguous_buttons'])).get('MUSIC')
        assert entry is not None, 'MUSIC was seen three times and must appear'
        assert entry['candidate_count'] == 3, (
            'all three candidate records must be counted, not just the one '
            f'that was reported: {entry}'
        )

    def test_a_single_occurrence_still_reports_its_count(self):
        data = _ppj(_record('FIREPLACE', _resolving(144)))
        out = P.parse_ppj_macros(data)
        entry = _by_name(out['buttons'])['FIREPLACE']
        assert entry['candidate_count'] == 1
        assert entry['press_scene'] == 144


class TestAmbiguityIsNotCollapsed:
    """Two records that both resolve means the extractor cannot choose."""

    def test_two_resolving_candidates_do_not_become_one_button(self):
        data = _ppj(
            _record('LIGHTS', _resolving(141)),
            _record('LIGHTS', _resolving(160)),
        )
        out = P.parse_ppj_macros(data)
        assert 'LIGHTS' not in _by_name(out['buttons']), (
            'two records resolve to different scene ids; naming either one '
            'the LIGHTS button asserts a fact the file does not support'
        )
        amb = _by_name(out['ambiguous_buttons'])['LIGHTS']
        assert amb['resolving_count'] == 2
        assert sorted(amb['scene_ids']) == [141, 160]

    def test_ambiguous_candidates_do_not_reach_the_scenes_map(self):
        """A scene id is only claimed when some button definitely reaches it."""
        data = _ppj(
            _record('LIGHTS', _resolving(141)),
            _record('LIGHTS', _resolving(160)),
        )
        out = P.parse_ppj_macros(data)
        assert out['scenes'] == {}, (
            'scenes records which button reaches an id; an ambiguous button '
            f'cannot support that claim: {out["scenes"]}'
        )

    def test_identical_resolving_records_are_not_ambiguous(self):
        """Same id from every candidate: the answer does not depend on choosing."""
        data = _ppj(
            _record('ROOM OFF', _resolving(161)),
            _record('ROOM OFF', _resolving(161)),
            _record('ROOM OFF', _resolving(161)),
        )
        out = P.parse_ppj_macros(data)
        btn = _by_name(out['buttons'])['ROOM OFF']
        assert btn['press_scene'] == 161
        assert btn['candidate_count'] == 3
        assert 'ROOM OFF' not in _by_name(out['ambiguous_buttons'])


class TestLowestOffsetDoesNotWin:
    """File position is not evidence; a later record must be reachable."""

    def test_the_only_resolving_record_is_used_whatever_its_offset(self):
        data = _ppj(
            _record('OTHER', NON_RESOLVING),
            _record('OTHER', NON_RESOLVING),
            _record('OTHER', _resolving(170)),
        )
        out = P.parse_ppj_macros(data)
        btn = _by_name(out['buttons'])['OTHER']
        assert btn['press_scene'] == 170, (
            'the first two candidates yield no scene id; the choice is forced '
            'and must land on the third'
        )
        assert btn['candidate_count'] == 3

    def test_no_candidate_resolving_reports_the_whole_census(self):
        data = _ppj(
            _record('MUTE', NON_RESOLVING),
            _record('MUTE', NON_RESOLVING),
        )
        out = P.parse_ppj_macros(data)
        entry = _by_name(out['unresolved_buttons'])['MUTE']
        assert entry['candidate_count'] == 2
        assert entry['resolving_count'] == 0


class TestTheOutputSaysWhatItDidNotDo:
    """The caveat travels with the data, not only in a commit message."""

    def test_metadata_warns_that_a_name_is_not_a_location(self):
        out = P.parse_ppj_macros(_ppj(_record('FIREPLACE', _resolving(144))))
        joined = ' '.join(out['metadata']['what_this_does_not_say']).lower()
        assert 'candidate' in joined, (
            'the output must carry the ambiguity caveat: a matched name is a '
            'place to look, not an identified button'
        )

    def test_the_first_occurrence_rule_is_gone_from_the_source(self):
        """Pinned structurally: the dedup sets must not come back."""
        import inspect
        src = inspect.getsource(P.parse_ppj_macros)
        assert 'found_names' not in src, (
            'found_names was the first-occurrence-wins set; keeping it alive '
            'reintroduces the arbitrary pick'
        )
