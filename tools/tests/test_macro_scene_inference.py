"""Macro extraction must report measured facts, not invented semantics.

A scene id in a Landmark .ppj is a bare number. The project file says which
button references which id; it does not say what the scene does, what it is
called, or how bright it is. An earlier version of this extractor carried a
hardcoded SCENE_SEMANTICS table supplying all three -- names like
"Full Bright" and "Intercom Activate" that appear nowhere in any project file,
and level_pct values its own comment admitted were "inferred from button
press/hold semantics".

That mattered because the inference did not stay in the JSON. The automation
generator reads level_pct and emits it as a real brightness in a Home
Assistant automation, so a guessed 30% became a device actually set to 30%,
with nothing downstream marking it as a guess.

Two independent attempts to recover the semantics from the file failed, and
both are recorded here so neither is retried casually:

  * There is no fixed offset from a name to its scene id. The rule that works
    for one record (name + name_len + 12) returns 161 for ROOM OFF, which is
    right, and 143 and 2 for House All Off and INTERCOM, which are not.
  * Scene ids are per-installation. What one site programs as scene 144
    another programs as something else, so no table can be correct for every
    project even in principle.

These tests pin the resulting rule: extraction reports ids and references, and
says nothing it cannot support.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import generate_automations as G
import parse_landmark as P

REPO = Path(__file__).resolve().parents[2]

# Names the old table invented. None of these is a string in any .ppj; they
# were written by the extractor, which made them indistinguishable from names
# genuinely read out of a project.
FABRICATED_NAMES = [
    'Full Bright', 'Intercom Activate', 'Fireplace Toggle', 'IR TV Control',
]


def test_no_hardcoded_scene_semantics_table():
    """The table itself must be gone, not merely unused.

    Left in place it would be re-wired by the next change that wants a scene
    name, which is how it reached the generator in the first place.
    """
    assert not hasattr(P, 'SCENE_SEMANTICS'), (
        'SCENE_SEMANTICS is a table of invented scene names and brightness '
        'levels; extraction must not carry one'
    )


def test_no_fabricated_scene_name_survives_as_data():
    """The invented names must not exist as string constants in the module.

    Checked against the parsed AST rather than the raw text, so the comment
    that records WHY they were removed -- which necessarily quotes them -- does
    not itself trip the test. Prose about a removed value is the opposite of
    the problem; a string literal the code can emit is the problem.
    """
    import ast
    tree = ast.parse(
        (REPO / 'tools' / 'parse_landmark.py').read_text(encoding='utf-8'))
    literals = {
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    # Docstrings are prose too, and are the one string kind that may discuss
    # the removal; exclude them the same way comments are excluded.
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                docstrings.add(doc)
    emittable = literals - docstrings
    for name in FABRICATED_NAMES:
        assert not any(name in lit for lit in emittable), (
            f'{name!r} appears in no project file; it was invented by the '
            f'extractor and must not be reintroduced as data'
        )


def test_generator_invents_no_brightness():
    """No automation may carry a brightness nobody measured.

    A silent default is the failure this guards: a confident, wrong brightness
    that looks extracted. The assertion used to read

        assert "level_pct" not in src or 'UnknownSceneAction' in src

    which an orphaned exception class satisfied on its own -- it passed while
    the only code that raised it was being deleted, because the name still
    occurred in the source. `UnknownSceneAction` is now gone, and this asserts
    on the generated output instead of on the presence of a name.
    """
    src = (REPO / 'tools' / 'generate_automations.py').read_text(
        encoding='utf-8')
    assert "get('level_pct', 50)" not in src, (
        'a defaulted brightness is an invented brightness'
    )
    assert 'UnknownSceneAction' not in src, (
        'the exception had no raiser left; an orphaned "refuse to guess" class '
        'is an invitation for a future caller to reach for it'
    )


def test_no_generated_automation_carries_an_unmeasured_brightness(tmp_path):
    """The behavioural half: run the generator and read what it emitted."""
    macros = tmp_path / 'macros.json'
    macros.write_text(json.dumps({
        'metadata': {'what_this_does_not_say': []},
        'button_name_occurrences': {
            'LIGHTS': {'count': 3, 'offsets_hex': ['0x10'],
                       'offsets_truncated': False, 'raw_vals_first': [0] * 8},
        },
    }))
    devices = tmp_path / 'devices.json'
    devices.write_text(json.dumps({'devices': []}))
    out = tmp_path / 'automations.yaml'
    G.generate(str(macros), str(devices), str(out))

    text = out.read_text()
    emitted = [ln for ln in text.splitlines()
               if 'brightness_pct' in ln and not ln.lstrip().startswith('#')]
    assert emitted == [], (
        'a brightness in generated output can only have come from a scene '
        f'whose behaviour the .ppj does not record: {emitted}'
    )


def _run_generator(tmp_path, occurrences):
    """Run generate() over a census of button names and return the output."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    macros = tmp_path / 'macros.json'
    macros.write_text(json.dumps({'button_name_occurrences': occurrences}))
    devices = tmp_path / 'devices.json'
    devices.write_text(json.dumps({'devices': []}))
    out = tmp_path / 'automations.yaml'
    G.generate(str(macros), str(devices), str(out))
    return macros, devices, out.read_text()


def test_the_button_name_census_generates_no_automations(tmp_path):
    '''The room-lighting section is gone, so a bigger census must not grow the
    output.  Before the withdrawal this section emitted one automation per
    scene id read beside a button name, which is what made the count scale
    with the census; a count that still scaled would mean it had come back.
    '''
    few = {'LIGHTS': {'count': 1, 'offsets_hex': ['0x10'],
                      'offsets_truncated': False, 'raw_vals_first': [0] * 8}}
    many = {name: {'count': 7, 'offsets_hex': ['0x10'],
                   'offsets_truncated': False, 'raw_vals_first': [0] * 8}
            for name in ('LIGHTS', 'MUSIC', 'ROOM OFF', 'INTERCOM', 'EXIT')}

    _, _, small = _run_generator(tmp_path / 'a', few)
    _, _, large = _run_generator(tmp_path / 'b', many)

    def ids(text):
        return [ln for ln in text.splitlines() if ln.startswith('- id:')]

    assert ids(small) == ids(large), (
        'the number of automations must not depend on the name census: '
        f'{len(ids(small))} vs {len(ids(large))}'
    )
    assert len(ids(small)) == 5, (
        'generate() emits exactly the five house-level automations; '
        'automation-migration.md quotes this count, so update it too: '
        f'{ids(small)}'
    )
    # The census itself must still reach the output, as comments.
    assert 'MUSIC -- 7 occurrence(s)' in large


def test_the_header_names_the_inputs_actually_read(tmp_path):
    '''The header used to hardcode tools/example_macros.json whatever was read.

    That file does not exist, so the one provenance line in every generated
    output named a path the run had not opened.
    '''
    occurrences = {'EXIT': {'count': 2, 'offsets_hex': ['0x10'],
                            'offsets_truncated': False,
                            'raw_vals_first': [0] * 8}}
    macros, devices, text = _run_generator(tmp_path, occurrences)
    header = text.split('# Migration notes:', 1)[0]

    assert str(macros) in header, header
    assert str(devices) in header, header
    assert 'example_macros.json' not in header, (
        'the header still names a default input the run did not read'
    )

# ---------------------------------------------------------------------------
# End-to-end, on a synthetic project
# ---------------------------------------------------------------------------

def _button_ppj(name: bytes, vals: list[int]) -> bytes:
    """A buffer with the .ppj magic and one parsable button record."""
    import struct
    head = bytearray(0x40)
    head[8:12] = P.PPJ_MAGIC
    rec = (struct.pack('<I', len(name) + 1) + name + b'\0'
           + b''.join(struct.pack('<I', v) for v in vals))
    return bytes(head) + rec


def test_parse_ppj_macros_runs_and_reports_only_occurrences():
    """Exercise the whole extractor, not just its helpers.

    The first cut of an earlier change removed the semantics table but left
    two lookups against it inside parse_ppj_macros. Every unit test passed,
    because none of them called the function -- the failure only appeared when
    the extractor was run against a real project. This test closes that gap:
    it asserts on the shape of a full extraction.
    """
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    # The shape that used to resolve to "press_scene 161" via action_type 0x04.
    data = _button_ppj(name, [0x04, 0, 161, 0, 0, 0, 0, 0])

    out = P.parse_ppj_macros(data)

    assert set(out) == {'metadata', 'button_name_occurrences'}, (
        'the extractor publishes a name census and its own limits, nothing '
        f'else: {sorted(out)}')
    entry = out['button_name_occurrences'][name.decode()]
    assert entry['count'] == 1
    assert 161 in entry['raw_vals_first'], (
        'the raw fields are still reported as raw fields -- withdrawing the '
        'decode must not hide the bytes it was read from')
    for withdrawn in ('press_scene', 'hold_scene', 'press_scene_info',
                      'hold_scene_info', 'scene_ids'):
        assert withdrawn not in entry, (
            f'{withdrawn} asserts an action this record does not carry')


def test_metadata_states_what_it_cannot_say():
    """The artifact must carry its own limits, since it outlives this session."""
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    out = P.parse_ppj_macros(_button_ppj(name, [0x04, 0, 161, 0, 0, 0, 0, 0]))
    meta = out['metadata']
    assert 'what_this_does_not_say' in meta
    assert not any('inferred' in n.lower() for n in meta.get('notes', [])), (
        'an extraction should not ship notes admitting it inferred its data'
    )


def test_a_known_name_is_reported_whatever_its_fields_hold():
    """Silent omission is the failure this guards against.

    The old decode routed by `action_type`, so a record whose scene-range
    value sat at a field position no branch inspected was dropped with nothing
    recording that it had been seen -- and a short list of buttons looks
    exactly like a complete one. The census cannot reproduce that defect,
    because it reports occurrences and never filters on what the fields hold;
    this test pins that property rather than trusting it.
    """
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    # Was the "MUSIC shape": action_type 1 with the in-range value at vals[2],
    # a position the 0x01 branch did not read.
    data = _button_ppj(name, [1, 12, 161, 2, 2, 0, 0, 0])

    out = P.parse_ppj_macros(data)

    occ = out['button_name_occurrences']
    assert name.decode() in occ, 'a known name found in the file must be reported'
    assert occ[name.decode()]['count'] == 1
    assert occ[name.decode()]['raw_vals_first'][:3] == [1, 12, 161], (
        'the fields are surfaced so the record stays inspectable')
