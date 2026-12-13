"""Tests for action-list command records and the macro name table.

An action list is what a Landmark trigger actually *does*: an ordered list of
commands, each naming a target object and what to do to it.  Until now nothing
in this repo read one, so a project's astronomical triggers extracted as a time
and a place with no programme attached.

The record was identified by controlled change.  Seven commands covering a
load's vocabulary were added to one trigger's list in the editor and saved
once, which fixed both the framing and six command numbers in a single
observation:

    [u32 len][u32 0][u32 10][u32 1001][u32 1]
    [u32 sequence][u32 object_id][u32 command][u32 payload_len][payload]

``len == 36 + payload_len`` is the property that makes the record safe to read:
it is self-describing, so a reader never guesses a boundary, and a candidate
failing it is simply not this record.  That check is what these tests pin
hardest, because the alternative -- trusting a byte pattern -- mints records
out of noise in a megabyte of project data.

Two deliberate limits are asserted here as well:

  * **Command numbers are per target class.**  ``1008`` means "set level" for
    a load and nothing in particular for anything else; a scene command in the
    same list used ``1011``.  So the decoder names a command only when the
    caller states the target is a load, and reports ``None`` otherwise rather
    than applying the one table it happens to have.
  * **Payload encoding is per command, not per file.**  ``1006`` (LED) stores
    its boolean as 0xff/0x00 while ``1008`` stores a level as 0-100.  A decoder
    that assumed one convention would read an LED as 255% brightness.

Fixtures are synthetic.  Object ids here are arbitrary small numbers and names
are invented; no installation data is needed to exercise a layout.
"""
from __future__ import annotations

import struct

import pytest

import parse_landmark as P


def _cmd(sequence: int, object_id: int, command: int,
         payload: bytes = b'') -> bytes:
    """One action-list command record, as the .ppj stores it."""
    return (
        struct.pack('<I', 36 + len(payload))
        + struct.pack('<III', 0, 10, 1001)
        + struct.pack('<I', 1)
        + struct.pack('<III', sequence, object_id, command)
        + struct.pack('<I', len(payload))
        + payload
    )


def _list(*records: bytes) -> bytes:
    """A counted array of command records."""
    return struct.pack('<I', len(records)) + b''.join(records)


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
# the command record
# --------------------------------------------------------------------------

class TestCommandRecord:

    def test_a_record_reads_its_fields(self):
        rec = _cmd(sequence=3, object_id=217, command=1008, payload=b'\x32')
        got = P.decode_ppj_command(rec, 0)
        assert got is not None
        assert got['sequence'] == 3
        assert got['object_id'] == 217
        assert got['command'] == 1008
        assert got['payload'] == '32'
        assert got['length'] == 37

    def test_a_record_with_no_payload_is_36_bytes(self):
        rec = _cmd(1, 5, 1004)
        assert len(rec) == 36
        got = P.decode_ppj_command(rec, 0)
        assert got is not None and got['payload'] == ''

    def test_length_must_equal_36_plus_payload_len(self):
        """The self-check is the whole defence against false positives."""
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 0, 40)      # claim 40 bytes, payload says 1
        assert P.decode_ppj_command(bytes(rec), 0) is None

    def test_a_wrong_lead_is_rejected(self):
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 12, 999)    # 1001 -> 999
        assert P.decode_ppj_command(bytes(rec), 0) is None

    def test_a_truncated_record_is_rejected(self):
        rec = _cmd(1, 5, 1009, b'\x32\x58\x02\x00\x00')
        assert P.decode_ppj_command(rec[:-2], 0) is None

    def test_an_absurd_length_is_rejected(self):
        rec = bytearray(_cmd(1, 5, 1008, b'\x32'))
        struct.pack_into('<I', rec, 0, 0xffffff)
        struct.pack_into('<I', rec, 32, 0xffffff - 36)
        assert P.decode_ppj_command(bytes(rec), 0) is None


# --------------------------------------------------------------------------
# the counted list
# --------------------------------------------------------------------------

class TestActionList:

    def test_a_list_parses_every_record_in_order(self):
        blob = _list(
            _cmd(1, 4, 1011, struct.pack('<I', 3)),
            _cmd(2, 217, 1008, b'\x32'),
            _cmd(3, 217, 1006, b'\xff'),
        )
        got = P.parse_ppj_action_list(blob, 0)
        assert got is not None
        assert [c['sequence'] for c in got] == [1, 2, 3]
        assert [c['command'] for c in got] == [1011, 1008, 1006]

    def test_an_empty_list_is_an_empty_list_not_a_failure(self):
        assert P.parse_ppj_action_list(struct.pack('<I', 0), 0) == []

    def test_a_list_whose_records_do_not_all_parse_is_rejected(self):
        """Half a list is worse than none: it would be reported as whole."""
        good = _cmd(1, 4, 1011, struct.pack('<I', 3))
        bad = bytearray(_cmd(2, 217, 1008, b'\x32'))
        struct.pack_into('<I', bad, 12, 999)
        assert P.parse_ppj_action_list(struct.pack('<I', 2) + good + bad, 0) is None

    def test_an_absurd_count_is_rejected_without_reading(self):
        assert P.parse_ppj_action_list(struct.pack('<I', 10 ** 9), 0) is None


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
        got = P.decode_ppj_command(rec, 0, target_class='load')
        assert got['command_name'] == name

    def test_a_command_is_not_named_without_a_stated_target_class(self):
        """1008 means "set level" for a load and nothing known otherwise."""
        rec = _cmd(1, 217, 1008, b'\x32')
        assert P.decode_ppj_command(rec, 0)['command_name'] is None

    def test_an_unobserved_load_command_is_not_guessed(self):
        """1001, 1003, 1007 and 1010 were never exercised."""
        for command in (1001, 1003, 1007, 1010):
            rec = _cmd(1, 217, command)
            got = P.decode_ppj_command(rec, 0, target_class='load')
            assert got['command_name'] is None, command

    def test_a_scene_command_is_not_read_with_the_load_table(self):
        """1011 appeared on a scene; naming it from the load table invents."""
        rec = _cmd(1, 4, 1011, struct.pack('<I', 3))
        assert P.decode_ppj_command(rec, 0, target_class='scene')['command_name'] is None


class TestLoadPayloads:

    def test_set_level_reads_a_percentage(self):
        rec = _cmd(1, 217, 1008, b'\x32')
        got = P.decode_ppj_command(rec, 0, target_class='load')
        assert got['level'] == 50

    def test_level_zero_and_one_hundred_are_what_the_editor_calls_off_and_on(self):
        for raw, level in ((b'\x00', 0), (b'\x64', 100)):
            got = P.decode_ppj_command(_cmd(1, 217, 1008, raw), 0,
                                       target_class='load')
            assert got['level'] == level

    def test_led_uses_ff_and_00_not_a_percentage(self):
        """Payload encoding is per command: 1006 is 0xff/0x00, 1008 is 0-100."""
        on = P.decode_ppj_command(_cmd(1, 217, 1006, b'\xff'), 0,
                                  target_class='load')
        off = P.decode_ppj_command(_cmd(1, 217, 1006, b'\x00'), 0,
                                   target_class='load')
        assert on['led'] is True and off['led'] is False
        assert 'level' not in on

    def test_an_led_payload_that_is_neither_ff_nor_00_is_left_undecided(self):
        got = P.decode_ppj_command(_cmd(1, 217, 1006, b'\x07'), 0,
                                   target_class='load')
        assert got['led'] is None

    def test_ramp_reads_a_level_and_a_duration(self):
        """Observed: 32 58 02 00 00 displayed as "to 50 over 00:01:00"."""
        rec = _cmd(1, 217, 1009, bytes([0x32]) + struct.pack('<I', 600))
        got = P.decode_ppj_command(rec, 0, target_class='load')
        assert got['level'] == 50
        assert got['duration_tenths'] == 600
        assert got['duration_seconds'] == 60.0

    def test_a_payload_of_the_wrong_size_is_not_decoded(self):
        """Better to report the raw bytes than to decode the wrong fields."""
        got = P.decode_ppj_command(_cmd(1, 217, 1009, b'\x32'), 0,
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
