"""Tests for step lists, step records and the macro name table.

A trigger -- a macro, an astronomical event, a keypad button -- owns an
ordered list of steps: commands, and delays between them.  Until now nothing
in this repo read one, so a project's macros extracted as names at best and
its triggers as a time and a place with no programme attached.

    container  [u32 total][u32 1][u32 owner_kind][u32 owner_id][u32 1][u32 0]
               [u32 step_count][steps]

    command    [u32 len][u32 0][u32 kind][u32 owner][u32 1]
               [u32 step_id][u32 object_id][u32 command]
               [u32 payload_len][payload]        len == 36 + payload_len

    delay      [u32 32][u32 8][u32 kind][u32 owner][u32 1]
               [u32 step_id][u32 value][u32 unit]

The self-describing lengths are what make this safe to read, and they are what
these tests pin hardest: ``total`` must equal the bytes the steps consume and
``len`` must equal 36 + payload_len.  A candidate failing either is not this
record -- which matters, because a scan trusting a byte pattern alone mints
records out of noise in a megabyte of project data.  That is not hypothetical:
scanning one real project throws up 171 structural candidates, so the macro
reader corroborates against the macro table instead of trusting the scan.

TWO EARLIER READINGS, published and then corrected, are pinned here so they
cannot quietly come back:

  * ``[10][1001]`` is NOT a constant in every record.  It is
    ``[owner_kind][owner_id]`` and only looked constant because the first list
    measured had one owner.  Macros carry ``[9][macro_id]``.
  * The sixth word is NOT a position in the list.  It is a step id: one
    macro's twelve steps carry ids 13, 2, 9, 1, 4, 5, 6, 7, 8, 12, 10, 11 in
    the order the editor displays them.  Display order is file order.

Also asserted, because the evidence demands it: a command number means
nothing without the target's class.  1002 is "turn on to last setting" on a
load and renders "Turn ... Off" on a gas fireplace; 1000 selects a scene on
one object and calls a macro on another.  The decoder names a command only
when the caller states the class, and only 'load' is known.

Fixtures are synthetic.  Object ids are arbitrary small numbers and names are
invented; no installation data is needed to exercise a layout.
"""
from __future__ import annotations

import struct

import pytest

import parse_landmark as P


def _cmd(step_id: int, object_id: int, command: int,
         payload: bytes = b'', kind: int = 9, owner: int = 8) -> bytes:
    """One command step, as the .ppj stores it."""
    return (
        struct.pack('<I', 36 + len(payload))
        + struct.pack('<I', 0)                      # node type: command
        + struct.pack('<III', kind, owner, 1)
        + struct.pack('<III', step_id, object_id, command)
        + struct.pack('<I', len(payload))
        + payload
    )


def _delay(step_id: int, value: int, unit: int,
           kind: int = 9, owner: int = 8) -> bytes:
    """One delay step: a fixed 32 bytes with no payload length."""
    return (
        struct.pack('<II', 32, 8)                   # node type: delay
        + struct.pack('<III', kind, owner, 1)
        + struct.pack('<III', step_id, value, unit)
    )


def _container(*steps: bytes, kind: int = 9, owner: int = 8) -> bytes:
    """A step container; total counts from its own word to the last step."""
    body = b''.join(steps)
    return (struct.pack('<IIIIII', 28 + len(body), 1, kind, owner, 1, 0)
            + struct.pack('<I', len(steps)) + body)


def _macro_table(entries: list[tuple[str, int, int]], hi: int = 21) -> bytes:
    """The macro name table: a four-word header then a linked entry chain."""
    body = b''.join(
        struct.pack('<I', len(n) + 1) + n.encode('latin-1') + b'\0'
        + struct.pack('<II', mid, nxt)
        for n, mid, nxt in entries
    )
    head = entries[0][1] if entries else 0
    # total counts from the word after it to the end of the entries
    total = 12 + len(body)
    return struct.pack('<IIII', total, hi, len(entries), head) + body


# --------------------------------------------------------------------------
# the command step
# --------------------------------------------------------------------------

class TestCommandStep:

    def test_a_step_reads_its_fields(self):
        rec = _cmd(step_id=13, object_id=266, command=1004, payload=b'\x32')
        got = P.decode_ppj_step(rec, 0)
        assert got['node'] == 'command'
        assert got['step_id'] == 13
        assert got['object_id'] == 266
        assert got['command'] == 1004
        assert got['payload'] == '32'
        assert got['length'] == 37

    def test_the_owner_is_read_not_assumed(self):
        """[owner_kind][owner_id] was once mistaken for a constant."""
        got = P.decode_ppj_step(_cmd(1, 5, 1008, b'\x64', kind=9, owner=11), 0)
        assert (got['owner_kind'], got['owner_id']) == (9, 11)
        got = P.decode_ppj_step(_cmd(1, 5, 1008, b'\x64', kind=10, owner=1001), 0)
        assert (got['owner_kind'], got['owner_id']) == (10, 1001)

    def test_a_step_with_no_payload_is_36_bytes(self):
        rec = _cmd(1, 5, 1004)
        assert len(rec) == 36
        assert P.decode_ppj_step(rec, 0)['payload'] == ''

    def test_length_must_equal_36_plus_payload_len(self):
        """The self-check is the whole defence against false positives."""
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 0, 40)
        assert P.decode_ppj_step(bytes(rec), 0) is None

    def test_a_truncated_step_is_rejected(self):
        rec = _cmd(1, 5, 1009, b'\x32\x58\x02\x00\x00')
        assert P.decode_ppj_step(rec[:-2], 0) is None

    def test_an_absurd_length_is_rejected(self):
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 0, 0xffffff)
        struct.pack_into('<I', rec, 32, 0xffffff - 36)
        assert P.decode_ppj_step(bytes(rec), 0) is None

    def test_an_unknown_node_type_is_rejected_rather_than_guessed(self):
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 4, 5)
        assert P.decode_ppj_step(bytes(rec), 0) is None


# --------------------------------------------------------------------------
# the delay step
# --------------------------------------------------------------------------

class TestDelayStep:

    @pytest.mark.parametrize('unit, name, seconds', [
        (1, 'tenths', 0.5), (2, 'seconds', 5.0), (3, 'minutes', 300.0),
    ])
    def test_the_three_delay_units_the_editor_renders(self, unit, name, seconds):
        got = P.decode_ppj_step(_delay(8, 5, unit), 0)
        assert got['node'] == 'delay'
        assert got['value'] == 5
        assert got['unit'] == name
        assert got['seconds'] == seconds

    def test_an_unknown_unit_is_left_undecided(self):
        got = P.decode_ppj_step(_delay(8, 5, 9), 0)
        assert got['unit'] is None and got['seconds'] is None
        assert got['unit_raw'] == 9

    def test_a_delay_is_exactly_32_bytes(self):
        assert len(_delay(1, 5, 2)) == 32
        rec = bytearray(_delay(1, 5, 2))
        struct.pack_into('<I', rec, 0, 36)
        assert P.decode_ppj_step(bytes(rec), 0) is None

    def test_a_delay_carries_no_payload_length(self):
        """Reading one as a command would take its unit for a payload size."""
        assert 'payload' not in P.decode_ppj_step(_delay(1, 5, 2), 0)


# --------------------------------------------------------------------------
# the container
# --------------------------------------------------------------------------

class TestStepContainer:

    def test_a_container_reads_its_steps_in_file_order(self):
        blob = _container(
            _cmd(13, 266, 1004, b'\x03'),
            _cmd(2, 4, 1000, struct.pack('<I', 1)),
            _delay(8, 5, 2),
            _cmd(11, 38, 1008, b'\x00'),
        )
        got = P.decode_ppj_step_container(blob, 0)
        assert got['step_count'] == 4
        assert [s['node'] for s in got['steps']] == [
            'command', 'command', 'delay', 'command']

    def test_step_ids_are_ids_and_need_not_ascend(self):
        """Display order is file order; the id is a creation tag."""
        blob = _container(_cmd(13, 1, 1002), _cmd(2, 2, 1002), _cmd(9, 3, 1002))
        got = P.decode_ppj_step_container(blob, 0)
        assert [s['step_id'] for s in got['steps']] == [13, 2, 9]

    def test_the_total_must_match_the_bytes_the_steps_consume(self):
        blob = bytearray(_container(_cmd(1, 2, 1002), _delay(2, 5, 2)))
        struct.pack_into('<I', blob, 0, 99)
        assert P.decode_ppj_step_container(bytes(blob), 0) is None

    def test_a_step_owned_by_someone_else_rejects_the_container(self):
        """A run of plausible bytes next to a header is not its contents."""
        blob = _container(_cmd(1, 2, 1002, kind=9, owner=8),
                          _cmd(2, 3, 1002, kind=9, owner=77))
        assert P.decode_ppj_step_container(blob, 0) is None

    def test_an_empty_container_is_empty_not_a_failure(self):
        got = P.decode_ppj_step_container(_container(), 0)
        assert got is not None and got['steps'] == []

    def test_an_absurd_count_is_rejected_without_reading(self):
        blob = bytearray(_container(_cmd(1, 2, 1002)))
        struct.pack_into('<I', blob, 24, 10 ** 9)
        assert P.decode_ppj_step_container(bytes(blob), 0) is None

    def test_a_partial_list_is_never_returned(self):
        good, bad = _cmd(1, 2, 1002), bytearray(_cmd(2, 3, 1002))
        struct.pack_into('<I', bad, 4, 5)
        blob = (struct.pack('<IIIIII', 28 + 72, 1, 9, 8, 1, 0)
                + struct.pack('<I', 2) + good + bytes(bad))
        assert P.decode_ppj_step_container(blob, 0) is None


# --------------------------------------------------------------------------
# naming a command -- only where there is evidence
# --------------------------------------------------------------------------

class TestLoadCommandNames:

    @pytest.mark.parametrize('command, name', [
        (1002, 'turn on to last setting'),
        (1004, 'dimmer press'),
        (1005, 'dimmer release'),
        (1006, 'LED'),
        (1008, 'set level'),
        (1009, 'ramp to level over time'),
    ])
    def test_the_six_observed_load_commands_are_named(self, command, name):
        rec = _cmd(1, 217, command, b'\0' * P.ppj_load_payload_len(command))
        got = P.decode_ppj_step(rec, 0, target_class='load')
        assert got['command_name'] == name

    def test_a_command_is_not_named_without_a_stated_target_class(self):
        rec = _cmd(1, 217, 1008, b'\x32')
        assert P.decode_ppj_step(rec, 0)['command_name'] is None

    def test_an_unobserved_load_command_is_not_guessed(self):
        for command in (1001, 1003, 1007, 1010):
            got = P.decode_ppj_step(_cmd(1, 217, command), 0,
                                    target_class='load')
            assert got['command_name'] is None, command

    def test_the_load_table_is_not_applied_to_another_class(self):
        """1002 is "on to last setting" on a load and "off" on a fireplace."""
        got = P.decode_ppj_step(_cmd(1, 156, 1002), 0, target_class='contact')
        assert got['command_name'] is None


class TestLoadPayloads:

    def test_set_level_reads_a_percentage(self):
        got = P.decode_ppj_step(_cmd(1, 217, 1008, b'\x32'), 0,
                                target_class='load')
        assert got['level'] == 50

    def test_level_zero_and_one_hundred_are_what_the_editor_calls_off_and_on(self):
        for raw, level in ((b'\x00', 0), (b'\x64', 100)):
            got = P.decode_ppj_step(_cmd(1, 217, 1008, raw), 0,
                                    target_class='load')
            assert got['level'] == level

    def test_led_uses_ff_and_00_not_a_percentage(self):
        on = P.decode_ppj_step(_cmd(1, 217, 1006, b'\xff'), 0,
                               target_class='load')
        off = P.decode_ppj_step(_cmd(1, 217, 1006, b'\x00'), 0,
                                target_class='load')
        assert on['led'] is True and off['led'] is False
        assert 'level' not in on

    def test_an_led_payload_that_is_neither_ff_nor_00_is_left_undecided(self):
        got = P.decode_ppj_step(_cmd(1, 217, 1006, b'\x07'), 0,
                                target_class='load')
        assert got['led'] is None

    def test_ramp_reads_a_level_and_a_duration(self):
        rec = _cmd(1, 217, 1009, bytes([0x32]) + struct.pack('<I', 600))
        got = P.decode_ppj_step(rec, 0, target_class='load')
        assert got['level'] == 50
        assert got['duration_tenths'] == 600
        assert got['duration_seconds'] == 60.0

    def test_a_payload_of_the_wrong_size_is_not_decoded(self):
        got = P.decode_ppj_step(_cmd(1, 217, 1009, b'\x32'), 0,
                                target_class='load')
        assert 'duration_tenths' not in got
        assert got['payload'] == '32'


# --------------------------------------------------------------------------
# the macro name table
# --------------------------------------------------------------------------

class TestMacroTable:

    def test_the_table_is_found_and_read(self):
        blob = b'\0' * 64 + _macro_table([
            ('Arrive', 8, 9), ('Movie Night', 9, 11), ('Shut Down', 11, 0),
        ])
        got = P.parse_ppj_macro_table(blob)
        assert got['count'] == 3
        assert [m['name'] for m in got['macros']] == [
            'Arrive', 'Movie Night', 'Shut Down']
        assert [m['id'] for m in got['macros']] == [8, 9, 11]

    def test_the_id_chain_is_checked_and_reported(self):
        blob = _macro_table([('Arrive', 8, 9), ('Movie Night', 9, 0)])
        assert P.parse_ppj_macro_table(blob)['chain_consistent'] is True

    def test_a_broken_chain_is_reported_not_hidden(self):
        """The names are still right; only the linkage claim is weakened."""
        blob = _macro_table([('Arrive', 8, 77), ('Movie Night', 9, 0)])
        got = P.parse_ppj_macro_table(blob)
        assert got['chain_consistent'] is False
        assert [m['name'] for m in got['macros']] == ['Arrive', 'Movie Night']

    def test_a_total_that_does_not_match_the_entries_is_rejected(self):
        blob = bytearray(_macro_table([('Arrive', 8, 9), ('Movie Night', 9, 0)]))
        struct.pack_into('<I', blob, 0, 999)
        assert P.parse_ppj_macro_table(bytes(blob))['macros'] == []

    def test_no_table_means_an_empty_result_not_an_exception(self):
        got = P.parse_ppj_macro_table(b'\x11' * 4096)
        assert got['macros'] == [] and got['count'] is None

    def test_macro_steps_are_not_claimed(self):
        """The table holds names and ids only; a step list is not in it."""
        blob = _macro_table([('Arrive', 8, 0)])
        assert 'steps' not in P.parse_ppj_macro_table(blob)['macros'][0]


# --------------------------------------------------------------------------
# macros with their steps -- the scan corroborated against the table
# --------------------------------------------------------------------------

class TestMacroSteps:

    def _project(self, *, container_owner: int = 8, extra: bytes = b'') -> bytes:
        """A table naming one macro, plus a container claiming to be its steps."""
        return (
            _macro_table([('Arrive', 8, 0)])
            + b'\0' * 32
            + _container(_cmd(13, 266, 1004, b'\x03'),
                         _delay(8, 5, 2),
                         kind=9, owner=container_owner)
            + extra
        )

    def test_a_macro_reports_the_steps_of_its_own_container(self):
        got = P.parse_ppj_macro_steps(self._project())
        assert len(got) == 1
        assert got[0]['name'] == 'Arrive' and got[0]['id'] == 8
        assert got[0]['step_count'] == 2
        assert [s['node'] for s in got[0]['steps']] == ['command', 'delay']

    def test_a_container_owned_by_an_id_the_table_does_not_list_is_ignored(self):
        """The table is the anchor; a bare structural match is not enough."""
        got = P.parse_ppj_macro_steps(self._project(container_owner=99))
        assert got[0]['steps'] is None and got[0]['step_count'] is None

    def test_a_macro_with_no_container_is_reported_not_omitted(self):
        """A gap in the decode must stay visible, not look like an empty macro."""
        got = P.parse_ppj_macro_steps(_macro_table([('Arrive', 8, 0)]))
        assert len(got) == 1 and got[0]['steps'] is None

    def test_two_containers_for_one_macro_are_flagged_ambiguous(self):
        blob = self._project(extra=b'\0' * 16 + _container(
            _cmd(1, 2, 1002), kind=9, owner=8))
        got = P.parse_ppj_macro_steps(blob)
        assert got[0].get('ambiguous') is True
        assert got[0]['steps'] is None

    def test_a_container_of_another_owner_kind_is_not_a_macro(self):
        """Astronomical triggers use kind 10 and must not be read as macros."""
        blob = (_macro_table([('Arrive', 8, 0)]) + b'\0' * 32
                + _container(_cmd(1, 4, 1000, struct.pack('<I', 3)),
                             kind=10, owner=8))
        assert P.parse_ppj_macro_steps(blob)[0]['steps'] is None

    def test_no_macro_table_means_no_macros(self):
        assert P.parse_ppj_macro_steps(b'\x11' * 2048) == []
