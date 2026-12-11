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


def test_generator_refuses_to_invent_a_brightness():
    """generate_automations must fail loudly rather than default to 50%.

    A silent default is the failure mode this whole change exists to remove:
    it produces a confident, wrong brightness that looks extracted.
    """
    src = (REPO / 'tools' / 'generate_automations.py').read_text(
        encoding='utf-8')
    assert "get('level_pct', 50)" not in src, (
        'a defaulted brightness is an invented brightness'
    )
    assert "level_pct" not in src or 'UnknownSceneAction' in src, (
        'any remaining level_pct use must go through the explicit '
        'unknown-scene path'
    )


def test_extracted_scene_entry_reports_only_measured_fields():
    """A scene entry carries its id and who references it. Nothing else."""
    scene = P._scene_entry(149, [{'button': 'X', 'trigger': 'press'}])
    assert set(scene) == {'scene_id', 'referenced_by'}
    for invented in ('level_pct', 'action', 'name', 'type'):
        assert invented not in scene


def test_referenced_by_records_both_triggers():
    """Press and hold are different macros; collapsing them loses a mapping."""
    scene = P._scene_entry(161, [
        {'button': 'ROOM OFF', 'trigger': 'press'},
        {'button': '-EXIT-', 'trigger': 'hold'},
    ])
    assert scene['referenced_by'] == [
        {'button': 'ROOM OFF', 'trigger': 'press'},
        {'button': '-EXIT-', 'trigger': 'hold'},
    ]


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


def test_parse_ppj_macros_runs_and_annotates_nothing():
    """Exercise the whole extractor, not just its helpers.

    The first cut of this change removed the semantics table but left two
    lookups against it inside parse_ppj_macros. Every unit test passed,
    because none of them called the function -- the failure only appeared
    when the extractor was run against a real project. This test closes that
    gap: it asserts on the shape of a full extraction.
    """
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    # action_type 0x04 with a scene id in vals[2]: the House All Off shape.
    data = _button_ppj(name, [0x04, 0, 161, 0, 0, 0, 0, 0])

    out = P.parse_ppj_macros(data)

    assert out['buttons'], 'the synthetic button should parse'
    btn = out['buttons'][0]
    assert btn['press_scene'] == 161
    for annotation in ('press_scene_info', 'hold_scene_info'):
        assert annotation not in btn, (
            f'{annotation} carried invented scene semantics onto the button'
        )
    assert out['scenes']['161'] == {
        'scene_id': 161,
        'referenced_by': [{'button': name.decode(), 'trigger': 'press'}],
    }


def test_metadata_states_what_it_cannot_say():
    """The artifact must carry its own limits, since it outlives this session."""
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    out = P.parse_ppj_macros(_button_ppj(name, [0x04, 0, 161, 0, 0, 0, 0, 0]))
    meta = out['metadata']
    assert 'what_this_does_not_say' in meta
    assert not any('inferred' in n.lower() for n in meta.get('notes', [])), (
        'an extraction should not ship notes admitting it inferred its data'
    )


def test_a_known_button_with_no_readable_scene_is_reported_not_dropped():
    """Silent omission is the failure this guards against.

    The type-to-field-position mapping in _parse_button_record is itself
    heuristic, fitted to a handful of named buttons. A real project contains
    a button (MUSIC) whose scene id sits at a field position no branch
    inspects, so it was dropped with nothing recording that it had been seen
    -- and a short list of buttons looks exactly like a complete one.
    """
    import struct
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    # action_type 1 routes to vals[1]/vals[4]; put the scene id at vals[2],
    # where that branch does not look. This is the MUSIC shape.
    data = _button_ppj(name, [1, 12, 161, 2, 2, 0, 0, 0])

    out = P.parse_ppj_macros(data)

    assert out['buttons'] == [], 'this record should not resolve'
    unresolved = {b['name']: b for b in out['unresolved_buttons']}
    assert name.decode() in unresolved, (
        'a known button that yielded no scene id must be reported'
    )
    entry = unresolved[name.decode()]
    assert entry['raw_vals'][:3] == [1, 12, 161]
    # The in-range value is surfaced so the gap is actionable, not just noted.
    assert entry['scene_range_values'] == [161]


def test_a_resolved_button_is_not_also_listed_unresolved():
    name = next(iter(P.KNOWN_BUTTON_NAMES)).encode()
    out = P.parse_ppj_macros(_button_ppj(name, [0x04, 0, 161, 0, 0, 0, 0, 0]))
    assert out['buttons'], 'precondition: this shape resolves'
    assert out['unresolved_buttons'] == []
