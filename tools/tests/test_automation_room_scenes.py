"""The Room Lighting Scenes section must state its own absence, in valid YAML.

This file used to test `build_room_lighting_scene`, which turned a button's
"press scene" and "hold scene" into Home Assistant automations. Those ids were
withdrawn: a controlled change in the Landmark editor showed the fields they
came from do not hold a button's action, so the generator no longer builds the
section and the builder is gone.

What survives from the old file is the property that outlived two separate
defects in this one section -- both of which printed a heading over nothing:

  * the filter once read `press_scene_info`/`hold_scene_info`, keys the
    extractor had stopped writing, so it matched nothing every time; and
  * the scene ids it later filtered on were never scene ids.

A quietly empty section reads as "this installation has no room lighting
buttons", which is a false statement about the house. So the section must
name what it did not generate and why, and must stay parseable YAML while
doing it.
"""

import json

import pytest

yaml = pytest.importorskip('yaml')

import generate_automations as G


def _write(tmp_path, occurrences):
    """Write the minimal inputs `generate` reads, and return (macros, devices)."""
    macros = tmp_path / 'macros.json'
    macros.write_text(json.dumps({
        'metadata': {'what_this_does_not_say': []},
        'button_name_occurrences': occurrences,
    }))
    devices = tmp_path / 'devices.json'
    devices.write_text(json.dumps({'devices': []}))
    return macros, devices


def _generate(tmp_path, occurrences):
    macros, devices = _write(tmp_path, occurrences)
    out = tmp_path / 'automations.yaml'
    G.generate(str(macros), str(devices), str(out))
    return out.read_text()


def _occ(name, count, first='0x1000'):
    return {name: {'count': count, 'offsets_hex': [first],
                   'offsets_truncated': False, 'raw_vals_first': [0] * 8}}


class TestTheSectionStatesItsAbsence:
    def test_the_heading_is_present(self, tmp_path):
        text = _generate(tmp_path, _occ('LIGHTS', 51))
        assert 'Room Lighting Scenes' in text

    def test_it_says_nothing_was_generated(self, tmp_path):
        text = _generate(tmp_path, _occ('LIGHTS', 51))
        assert 'Not generated' in text, (
            'a heading over nothing reads as "no such buttons here", which is '
            'a false claim about the installation')

    def test_it_says_why_not_just_that(self, tmp_path):
        text = _generate(tmp_path, _occ('LIGHTS', 51))
        low = text.lower()
        assert 'command frame' in low, (
            'the reason must point at where actions really live, so a reader '
            'can act on it instead of re-deriving the dead end')

    def test_it_admits_the_earlier_output_was_wrong(self, tmp_path):
        # Not cosmetic. Anyone holding a previously generated automations.yaml
        # needs to know those automations were wrong, not merely unverified.
        text = _generate(tmp_path, _occ('LIGHTS', 51))
        assert 'wrong, not merely unverified' in text


class TestTheNamesAreStillReported:
    def test_each_name_is_listed_with_its_count(self, tmp_path):
        text = _generate(tmp_path, {
            **_occ('LIGHTS', 51), **_occ('EXIT', 679)})
        assert '#   EXIT -- 679 occurrence(s)' in text
        assert '#   LIGHTS -- 51 occurrence(s)' in text

    def test_names_are_ordered_by_descending_count(self, tmp_path):
        text = _generate(tmp_path, {
            **_occ('LIGHTS', 51), **_occ('EXIT', 679)})
        assert text.index('EXIT -- 679') < text.index('LIGHTS -- 51'), (
            'the spread is the point: a name occurring once is different '
            'evidence from one occurring hundreds of times')

    def test_an_absent_key_is_not_an_error(self, tmp_path):
        macros = tmp_path / 'macros.json'
        macros.write_text(json.dumps({'metadata': {}}))
        devices = tmp_path / 'devices.json'
        devices.write_text(json.dumps({'devices': []}))
        out = tmp_path / 'automations.yaml'
        G.generate(str(macros), str(devices), str(out))
        assert 'Not generated' in out.read_text()


class TestTheOutputIsStillYaml:
    def test_the_explanation_parses_as_yaml(self, tmp_path):
        text = _generate(tmp_path, {
            **_occ('LIGHTS', 51), **_occ("Guest's Room", 3)})
        # An apostrophe in a name inside an unquoted comment is fine; inside a
        # generated scalar it would not be. Parsing is the only honest check.
        yaml.safe_load(text)

    def test_every_explanatory_line_is_a_comment(self, tmp_path):
        text = _generate(tmp_path, _occ('LIGHTS', 51))
        # Slice from the START of the heading line: text.index() lands after
        # the leading '# ── ', so the first line would look uncommented.
        lines = text.splitlines()
        start = next(i for i, ln in enumerate(lines)
                     if 'Room Lighting Scenes' in ln)
        section = '\n'.join(lines[start:])
        for line in section.splitlines():
            if not line.strip():
                continue
            if line.lstrip().startswith('- id:'):
                break
            assert line.lstrip().startswith('#'), (
                f'explanatory prose must be a comment or the YAML breaks: {line!r}')


class TestTheWithdrawnBuilderIsGone:
    def test_build_room_lighting_scene_is_removed(self):
        assert not hasattr(G, 'build_room_lighting_scene'), (
            'its only input was the withdrawn press/hold decode; keeping it '
            'invites a caller back')

    def test_no_scene_semantics_are_read(self):
        import inspect
        src = inspect.getsource(G.generate)
        for token in ('press_scene', 'hold_scene', 'ambiguous_buttons'):
            assert token not in src, f'{token} is a withdrawn input'
