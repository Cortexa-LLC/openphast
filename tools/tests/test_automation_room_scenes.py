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

import generate_automations as G


def _macros(buttons, scenes=None):
    return {'buttons': buttons, 'scenes': scenes or {}}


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
