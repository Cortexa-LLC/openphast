"""The button->scene decode is withdrawn: a name's neighbouring DWORDs are not its action.

`_parse_button_record` used to read a press and a hold scene id out of the
DWORDs that follow a known button name, selecting field positions from a
`action_type` taken from the first DWORD:

    if action_type == 0x8e:
        press_scene = vals[2] if _is_scene_id(vals[2]) else None
        hold_scene  = vals[3] if _is_scene_id(vals[3]) else None
    ...
    else:
        # Fallback: take first scene-range value
        for v in vals:
            if _is_scene_id(v):
                press_scene = v
                break

Two independent defects, both measured against a real project:

1.  The premise is false.  A controlled change in the Landmark editor -- adding
    one push action to a named menu, then saving -- left every one of these
    records byte-identical, at identical offsets, while the action itself was
    written almost a megabyte away as a validated 37-byte command frame
    (`decode_ppj_step`, owner container + object id + command + payload).
    Actions are not stored beside the name.  A field that merely sits next to
    a name and happens to fall in the scene-id range is not that name's action.

2.  `_is_scene_id` is a range test, not a type test.  It asks only whether a
    number lies in SCENE_ZONE_MIN..SCENE_ZONE_MAX, a window that record ids,
    widget geometry and genuine scene zones all occupy.  The `else` fallback
    then applied it to records whose `action_type` was not a recognised type at
    all -- including values that decode as Windows COLORREF palette entries,
    i.e. records where that field holds a UI colour.

So no press_scene or hold_scene is reported any more, and neither is any index
built from them.  What a known name's occurrences are is still reported, because
that is a fact about the file; what they DO is not, because the file does not
say it here.
"""

import inspect
import struct

import pytest

import parse_landmark as P


def _record(name: str, vals) -> bytes:
    nb = name.encode('ascii') + b'\x00'
    return struct.pack('<I', len(nb)) + nb + struct.pack('<8I', *vals)


FILLER = b'\xff' * 64


def _ppj(*records: bytes):
    """Build a PPJ and return (data, offsets) -- the offset of each record.

    Returning the offsets is not a convenience.  A record placed in a PPJ does
    NOT start at 0, so `_parse_button_record(data, 0)` returns None whatever the
    record says, and any assertion of the form "None, or no scene claim" passes
    without testing anything.  Two assertions in the first draft of this file
    passed exactly that way.
    """
    out = bytearray(bytes(8) + P.PPJ_MAGIC + FILLER)
    offsets = []
    for rec in records:
        offsets.append(len(out))
        out += rec + FILLER
    return bytes(out), offsets


# A mid-range scene id, so the range test would accept it.
SCENE = (P.SCENE_ZONE_MIN + P.SCENE_ZONE_MAX) // 2


class TestTheDecodeHelpersAreGone:
    """The three helpers existed only to make the refuted claim."""

    @pytest.mark.parametrize('helper', [
        '_parse_button_record',   # read press/hold out of name-adjacent DWORDs
        '_is_scene_id',           # the range test those reads relied on
        '_scene_entry',           # built the reverse index of those reads
    ])
    def test_helper_is_removed(self, helper):
        assert not hasattr(P, helper), (
            f'{helper} supported reading a button action from the fields next '
            'to its name. A controlled change showed the action is not stored '
            'there, so the helper has no sound use -- keeping it invites the '
            'decode back.')

    def test_no_module_level_scene_decode_remains(self):
        src = inspect.getsource(P)
        for token in ('press_scene', 'hold_scene'):
            assert f"'{token}'" not in src and f'"{token}"' not in src, (
                f'{token} is a withdrawn claim and must not be published under '
                'any key')


class TestTheOutputMakesNoSceneClaim:
    def test_no_scene_index_is_published(self):
        data, _ = _ppj(
            _record('LIGHTS', (0x8e, 0, SCENE, SCENE, 0x8e, 0, 0, 0)),
            _record('MUTE', (0x01, SCENE, 0x01, 0, SCENE, 0, 0, 0)),
        )
        out = P.parse_ppj_macros(data)
        assert 'scenes' not in out, (
            "the scene index was a reverse mapping of per-button scene claims; "
            "with the claims withdrawn it cannot be published either")
        for key in ('buttons', 'ambiguous_buttons'):
            assert key not in out, (
                f"{key!r} reported names as identified buttons with agreed or "
                "disagreeing scene ids -- both are scene claims")

    def test_name_occurrences_are_still_reported(self):
        # The census itself is a fact about the file and must survive.
        data, _ = _ppj(
            _record('LIGHTS', (0x8e, 0, SCENE, SCENE, 0x8e, 0, 0, 0)),
            _record('LIGHTS', (0x008080, 4, 5, 5, SCENE, 5, SCENE, SCENE)),
            _record('MUTE', (0x01, SCENE, 0x01, 0, SCENE, 0, 0, 0)),
        )
        out = P.parse_ppj_macros(data)
        occ = out['button_name_occurrences']
        assert occ['LIGHTS']['count'] == 2, occ
        assert occ['MUTE']['count'] == 1, occ
        assert len(occ['LIGHTS']['offsets_hex']) == 2, occ

    def test_metadata_says_actions_are_not_decoded(self):
        data, _ = _ppj(
            _record('LIGHTS', (0x8e, 0, SCENE, SCENE, 0x8e, 0, 0, 0)))
        out = P.parse_ppj_macros(data)
        said = ' '.join(out['metadata']['what_this_does_not_say']).lower()
        assert 'action' in said and 'command frame' in said, (
            'the metadata must point a reader at where actions really live, '
            'not merely decline to report them: ' + said)


class TestTheRemovedCodeIsGone:
    """Structural guards -- the specific constructs must not come back."""

    def test_no_scene_range_fallback(self):
        # The fallback took any number in the scene-id range from a record
        # whose action_type it did not recognise. Guard the construct, not the
        # function: the function is gone, and a reinstated decode would most
        # likely arrive under a new name.
        src = inspect.getsource(P)
        assert 'Fallback: take first scene-range value' not in src, (
            'the undocumented-action_type fallback must not return')

    def test_the_census_publishes_no_scene_keys(self):
        src = inspect.getsource(P.parse_ppj_macros)
        for token in ('press_scene', 'hold_scene', 'scene_ids'):
            assert token not in src, (
                f'{token!r} is a withdrawn claim and must not be republished')


class TestNothingIsDroppedSilently:
    """Carried over from the candidate-census tests this file replaces.

    The census existed because an earlier version kept one record per name and
    discarded the rest without a trace. The scene claims are gone now, but that
    guarantee still has to hold for what remains: a capped offset list must
    announce that it is capped.
    """

    def test_a_capped_offset_list_says_so(self):
        many = P._MAX_REPORTED_OFFSETS + 3
        data, _ = _ppj(*[_record('PLAY', (0x8e, 0, SCENE, SCENE, 0x8e, 0, 0, 0))
                         for _ in range(many)])
        entry = P.parse_ppj_macros(data)['button_name_occurrences']['PLAY']
        assert entry['count'] == many, 'count must be the true total'
        assert len(entry['offsets_hex']) == P._MAX_REPORTED_OFFSETS
        assert entry['offsets_truncated'] is True, (
            'a short offset list that does not say it is short is the silent '
            'drop this whole change exists to prevent')

    def test_an_uncapped_list_is_not_flagged(self):
        data, _ = _ppj(_record('PLAY', (0x8e, 0, SCENE, SCENE, 0x8e, 0, 0, 0)))
        entry = P.parse_ppj_macros(data)['button_name_occurrences']['PLAY']
        assert entry['offsets_truncated'] is False, entry
