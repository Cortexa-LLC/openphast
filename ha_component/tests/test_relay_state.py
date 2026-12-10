"""Tests for relay_state - RL6/RL8 relay bit-field arithmetic.

The RL8 firmware spec (docs/panja/PLC-RL8_firm.md) defines Set Relays as one
data byte: an absolute bit-field, LSB = relay 1.  These tests pin both halves
of that - the bit positions, and the fact that a change to one channel leaves
the others as they were.
"""
from __future__ import annotations

import pytest

from panja_bridge.relay_state import (
    RelayStateTracker,
    channel_bit,
    is_channel_on,
    with_channel,
)


class TestChannelBitPositions:
    def test_channel_one_is_the_least_significant_bit(self):
        assert channel_bit(1) == 0x01

    def test_channel_eight_is_the_most_significant_bit(self):
        assert channel_bit(8) == 0x80

    @pytest.mark.parametrize("channel,expected", [
        (1, 0x01), (2, 0x02), (3, 0x04), (4, 0x08),
        (5, 0x10), (6, 0x20), (7, 0x40), (8, 0x80),
    ])
    def test_each_channel_maps_to_its_own_bit(self, channel, expected):
        assert channel_bit(channel) == expected

    def test_channel_five_is_the_field_seen_on_the_wire(self):
        """A live capture showed 0x10 commanded for channel 5."""
        assert channel_bit(5) == 0x10

    @pytest.mark.parametrize("channel", [0, -1, 9, 100])
    def test_a_channel_off_the_card_is_refused(self, channel):
        with pytest.raises(ValueError):
            channel_bit(channel)


class TestOneChannelChangesWithoutDisturbingTheRest:
    def test_setting_a_channel_on_an_idle_card(self):
        assert with_channel(0x00, 3, True) == 0x04

    def test_setting_a_channel_keeps_the_others_energised(self):
        # Channels 4,5,6 on; add channel 1.
        assert with_channel(0x38, 1, True) == 0x39

    def test_clearing_a_channel_keeps_the_others_energised(self):
        assert with_channel(0x39, 1, False) == 0x38

    def test_clearing_a_channel_that_is_already_off_changes_nothing(self):
        assert with_channel(0x38, 1, False) == 0x38

    def test_setting_a_channel_that_is_already_on_changes_nothing(self):
        assert with_channel(0x38, 5, True) == 0x38

    def test_the_field_never_exceeds_one_byte(self):
        assert with_channel(0xFF, 8, True) == 0xFF
        assert 0 <= with_channel(0xFF, 1, False) <= 0xFF


class TestReadingAChannelBack:
    def test_an_energised_channel_reads_on(self):
        assert is_channel_on(0x10, 5) is True

    def test_a_quiet_channel_reads_off_even_when_others_are_on(self):
        """Relay 1 is off here; a card-level "any bit set" test would say on."""
        assert is_channel_on(0x38, 1) is False


class TestTheTracker:
    def test_a_card_never_heard_from_reads_as_all_off(self):
        assert RelayStateTracker().relay_bits_for(5, 83) == 0

    def test_a_reported_field_is_remembered(self):
        t = RelayStateTracker()
        t.note(5, 83, 0x38)
        assert t.relay_bits_for(5, 83) == 0x38
        assert t.known(5, 83) is True

    def test_cards_are_tracked_separately(self):
        t = RelayStateTracker()
        t.note(5, 83, 0x38)
        t.note(5, 24, 0x01)
        assert t.relay_bits_for(5, 83) == 0x38
        assert t.relay_bits_for(5, 24) == 0x01

    def test_a_later_report_replaces_an_earlier_one(self):
        t = RelayStateTracker()
        t.note(5, 83, 0x38)
        t.note(5, 83, 0x00)
        assert t.relay_bits_for(5, 83) == 0x00
        assert t.known(5, 83) is True

    def test_a_field_wider_than_a_byte_is_masked(self):
        t = RelayStateTracker()
        t.note(5, 83, 0x1FF)
        assert t.relay_bits_for(5, 83) == 0xFF
