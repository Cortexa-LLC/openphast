"""The Room Lighting Scenes section must explain itself, not be silently empty.

`generate()` emits a "Room Lighting Scenes" heading and then selects the
buttons to generate under it.  That selection used to read
``press_scene_info`` / ``hold_scene_info`` — keys the extractor stopped
writing when the invented ``SCENE_SEMANTICS`` table was removed earlier in
this branch.  The filter therefore matched nothing, every time, and the
generator printed the heading over an empty section.

An empty section is the worst of the available outcomes.  It reads as "this
installation has no room lighting buttons", which is false: the buttons are
right there in the extraction with real scene ids.  What is missing is what a
scene *does* — a `.ppj` records a scene only as a bare number — and that is
recoverable only by controlled change, never by a lookup table.

So the contract these tests pin is: when a button references a scene whose
action was never measured, say so, naming the button, in the generated file.
When a scene's action *is* measured, generate the automation as before.
"""
from __future__ import annotations

import json
import re

import pytest

import generate_automations as G


def _macros(buttons, scenes=None, ambiguous=None):
    return {'buttons': buttons, 'scenes': scenes or {},
            'ambiguous_buttons': ambiguous or []}


def _button(name, press=None, hold=None):
    return {'name': name, 'press_scene': press, 'hold_scene': hold,
            'action_type': 1, 'offset_hex': '0x0', 'raw_vals': []}


def _devices():
    return {'devices': [
        {'name': 'Hall Cans', 'room': 'Hall', 'load_type': 'dimmer'},
    ]}


def _run(tmp_path, macros, devices=None):
    m = tmp_path / 'macros.json'
    d = tmp_path / 'devices.json'
    o = tmp_path / 'automations.yaml'
    m.write_text(json.dumps(macros), encoding='utf-8')
    d.write_text(json.dumps(devices or _devices()), encoding='utf-8')
    G.generate(str(m), str(d), str(o))
    return o.read_text(encoding='utf-8')


def _section(text):
    """Everything after the Room Lighting Scenes heading."""
    head = [ln for ln in text.splitlines() if 'Room Lighting Scenes' in ln]
    assert head, 'the Room Lighting Scenes heading is missing entirely'
    return text.split(head[0], 1)[1]


class TestUnmeasuredScenes:

    def test_a_button_with_an_unmeasured_scene_is_named_not_dropped(self, tmp_path):
        out = _run(tmp_path, _macros([_button('Hall', press=141)]))
        section = _section(out)
        assert 'Hall' in section

    def test_the_reason_is_given_not_just_the_name(self, tmp_path):
        out = _run(tmp_path, _macros([_button('Hall', press=141)]))
        section = _section(out).lower()
        assert 'scene' in section
        assert 'measur' in section or 'controlled change' in section

    def test_the_section_is_not_silently_empty(self, tmp_path):
        """The regression this file exists for."""
        out = _run(tmp_path, _macros([_button('Hall', press=141),
                                      _button('Study', hold=142)]))
        section = _section(out)
        assert 'Hall' in section and 'Study' in section

    def test_the_explanation_is_a_comment_so_the_yaml_still_parses(self, tmp_path):
        out = _run(tmp_path, _macros([_button('Hall', press=141)]))
        section = _section(out)
        body = [ln for ln in section.splitlines()
                if ln.strip() and 'Hall' in ln]
        assert body and all(ln.lstrip().startswith('#') for ln in body), body

    def test_a_button_referencing_no_scene_is_not_mentioned(self, tmp_path):
        """Only buttons that actually point at a scene are relevant here."""
        out = _run(tmp_path, _macros([_button('Nothing')]))
        assert 'Nothing' not in _section(out)

    def test_generation_does_not_raise_on_unmeasured_scenes(self, tmp_path):
        """UnknownSceneAction is raised deep in the builder and must be caught."""
        _run(tmp_path, _macros([_button('Hall', press=141)]))


class TestMeasuredScenes:

    def test_a_measured_scene_still_generates_its_automation(self, tmp_path):
        macros = _macros(
            [_button('Hall', press=141)],
            {'141': {'scene_id': 141, 'action': 'set_level', 'level_pct': 60,
                     'rooms': ['Hall']}},
        )
        section = _section(_run(tmp_path, macros))
        assert 'automation' in section or 'alias' in section
        assert 'not measured' not in section.lower()


class TestTriggersAreIndependent:
    """A measured trigger must not be lost because its sibling is unmeasured.

    `build_room_lighting_scene` builds press and hold in one loop and raises
    as soon as *either* is unmeasured, discarding whatever it had already
    appended for the other.  Driving it once per button therefore threw away
    a fully measured press automation whenever the same button's hold was
    unmeasured -- and then reported the whole button as unmeasured, listing
    both scene ids.  That is the same "silently absent" failure this file
    exists to prevent, one trigger over.
    """

    def _mixed(self):
        """press 141 is measured; hold 142 is not."""
        return _macros(
            [_button('Hall', press=141, hold=142)],
            {'141': {'scene_id': 141, 'action': 'set_level', 'level_pct': 60,
                     'rooms': ['Hall']}},
        )

    def test_the_measured_trigger_still_generates(self, tmp_path):
        section = _section(_run(tmp_path, self._mixed()))
        assert 'alias' in section or 'automation' in section

    def test_only_the_unmeasured_trigger_is_reported(self, tmp_path):
        section = _section(_run(tmp_path, self._mixed()))
        reported = [ln for ln in section.splitlines()
                    if ln.lstrip().startswith('#') and 'Hall' in ln
                    and 'scene' in ln]
        assert reported, 'the unmeasured hold was not reported at all'
        joined = ' '.join(reported)
        assert '142' in joined, 'the unmeasured hold scene id is missing'
        assert '141' not in joined, (
            'the measured press scene id is listed as unmeasured: ' + joined)

    def test_both_unmeasured_triggers_are_both_reported(self, tmp_path):
        macros = _macros([_button('Hall', press=141, hold=142)])
        section = _section(_run(tmp_path, macros))
        assert '141' in section and '142' in section


class TestCallingWithBothTriggers:
    """Drive build_room_lighting_scene directly with BOTH triggers set.

    Nothing did before: the production caller passes one per call, and every
    direct test call in test_automation_area_domains.py leaves the other
    None.  The docstring claimed the two-trigger path was exercised, which
    was not true -- an unverified coverage claim inside the very fix for
    inaccurate docstrings.  These tests make it true and pin the hazard the
    docstring warns about.
    """

    _MEASURED = {
        '141': {'scene_id': 141, 'action': 'set_level', 'level_pct': 60,
                'rooms': ['Hall']},
        '142': {'scene_id': 142, 'action': 'room_off', 'rooms': ['Hall']},
    }

    def test_both_measured_builds_both(self):
        out = G.build_room_lighting_scene(
            button_name='Hall', press_scene_id=141, hold_scene_id=142,
            scenes=self._MEASURED, room_lighting_map={'Hall': ['light.hall']},
        )
        joined = chr(10).join(out)
        assert 'single' in joined, 'the press automation is missing'
        assert 'hold' in joined, 'the hold automation is missing'

    def test_one_unmeasured_sibling_raises(self):
        """The documented hazard, asserted rather than described."""
        scenes = {'141': self._MEASURED['141']}      # 142 absent => unmeasured
        with pytest.raises(G.UnknownSceneAction):
            G.build_room_lighting_scene(
                button_name='Hall', press_scene_id=141, hold_scene_id=142,
                scenes=scenes, room_lighting_map={'Hall': ['light.hall']},
            )

    def test_the_measured_trigger_is_lost_when_its_sibling_raises(self):
        """Why the caller must pass one at a time.

        The raise happens past `return automations`, so the measured press
        work is discarded with it.  This is the behaviour, not an endorsement
        of it -- it is exactly why generate() calls once per trigger.
        """
        scenes = {'141': self._MEASURED['141']}
        try:
            G.build_room_lighting_scene(
                button_name='Hall', press_scene_id=141, hold_scene_id=142,
                scenes=scenes, room_lighting_map={'Hall': ['light.hall']},
            )
        except G.UnknownSceneAction as exc:
            assert 'light.hall' not in str(exc), (
                'the exception leaks the built automation; if it ever carries '
                'the partial result, the caller could recover it and this '
                'test should be rewritten to assert that instead')
        else:
            pytest.fail('expected UnknownSceneAction')


class TestTheDeadKeysAreGone:

    def test_the_orphaned_scene_info_keys_are_no_longer_read(self):
        """press_scene_info/hold_scene_info are written by nothing.

        Checks for a *read*, not for the strings: the comment that records
        this bug names them on purpose, and a test forbidding the names
        outright would forbid documenting the mistake.
        """
        import inspect
        import re
        src = inspect.getsource(G)
        for key in ('press_scene_info', 'hold_scene_info'):
            pattern = r"(?:\.get\(\s*|\[)\s*['\"]" + key + r"['\"]"
            reads = re.findall(pattern, src)
            assert not reads, f'{key} is still read: {reads}'


class TestAmbiguousButtonsAreReported:
    """A button the extractor refused to identify must still be visible.

    `parse_ppj_macros` reports a name under ``ambiguous_buttons`` when its
    candidate records disagree about the scene ids -- it will not pick one,
    because file offset is not evidence of which record a keypad uses. Those
    names are therefore absent from ``buttons``, and a generator that reads
    only ``buttons`` drops them without a word.

    That is the same defect as the empty section this file was written for,
    one level up: output that is silently short reads as "this installation
    has no such button", when the truth is "the extractor found many
    candidate records for it and would not guess between them".
    """

    def _amb(self, name, candidates, resolving, ids):
        return {'name': name, 'candidate_count': candidates,
                'resolving_count': resolving, 'scene_ids': ids,
                'offsets_hex': ['0x0'] * resolving}

    def test_an_ambiguous_button_is_named_in_the_output(self, tmp_path):
        out = _run(tmp_path, _macros(
            [], ambiguous=[self._amb('ROOM OFF', 9, 7, [141, 161])]))
        assert 'ROOM OFF' in _section(out)

    def test_the_candidate_census_is_given_not_just_the_name(self, tmp_path):
        """The numbers are the whole point: they say why no id was chosen."""
        section = _section(_run(tmp_path, _macros(
            [], ambiguous=[self._amb('ROOM OFF', 9, 7, [141, 161])])))
        line = [ln for ln in section.splitlines() if 'ROOM OFF' in ln]
        assert line, 'ROOM OFF must appear on its own line'
        joined = ' '.join(line)
        assert re.search(r'\b7 of 9 records resolve\b', joined), (
            'the resolving/candidate counts must be reported as counts, not '
            'merely as digits occurring somewhere on the line (an offset or '
            'a scene id would satisfy that): ' + joined
        )

    def test_the_conflicting_scene_ids_are_listed(self, tmp_path):
        section = _section(_run(tmp_path, _macros(
            [], ambiguous=[self._amb('ROOM OFF', 9, 7, [141, 161])])))
        line = ' '.join(ln for ln in section.splitlines() if 'ROOM OFF' in ln)
        assert '141' in line and '161' in line

    def test_no_automation_is_generated_for_an_ambiguous_button(self, tmp_path):
        """Reporting it must not become acting on it."""
        out = _run(tmp_path, _macros(
            [], ambiguous=[self._amb('ROOM OFF', 9, 7, [141, 161])]))
        section = _section(out)
        assert '- id:' not in section, (
            'an ambiguous button has no known scene id; generating an '
            'automation for it would act on a guess'
        )

    def test_a_measured_button_still_generates_alongside(self, tmp_path):
        """The new reporting must not displace the existing output."""
        macros = _macros(
            [_button('Hall', press=141)],
            scenes={'141': {'id': 141, 'action': 'set_level',
                            'level_pct': 60, 'room': 'Hall'}},
            ambiguous=[self._amb('EXIT', 20, 4, [141, 142])])
        section = _section(_run(tmp_path, macros))
        assert '- id:' in section, 'the measured Hall button must still generate'
        assert 'EXIT' in section, 'the ambiguous EXIT button must still be named'

    def test_an_absent_key_is_not_an_error(self, tmp_path):
        """Older extractions have no ambiguous_buttons key at all."""
        out = _run(tmp_path, {'buttons': [_button('Hall', press=141)],
                              'scenes': {}})
        assert 'Hall' in _section(out)

