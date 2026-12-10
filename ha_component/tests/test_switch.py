"""Tests for PanjaRelaySwitch (switch platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.switch import PanjaRelaySwitch
from panja_bridge.const import (
    DEVICE_TYPE_RL6,
    RL_FUNCTION_SET_STATE,
    MSG_TYPE_EVENT,
)
from panja_bridge.relay_state import with_channel


def make_coordinator(send_calls: list, relay_bits: int = 0) -> MagicMock:
    """Return a mock coordinator that tracks send_command calls.

    *relay_bits* is the card's current relay bit-field.  A relay write is a
    read-modify-write over that field, so the mock has to answer with a real
    int: a bare MagicMock turns the computed payload into a MagicMock and the
    assertion then compares mocks instead of protocol bytes.
    """
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()
    coord.relay_bits = MagicMock(return_value=relay_bits)
    coord.async_request_relay_state = AsyncMock()

    async def fake_send(dt, nid, fn, data):
        send_calls.append((dt, nid, fn, data))

    coord.async_send_command = fake_send

    async def fake_write(dt, nid, channel, on):
        field = with_channel(coord.relay_bits(dt, nid), channel, on)
        send_calls.append((dt, nid, RL_FUNCTION_SET_STATE, [field]))
        return field

    coord.async_write_relay_channel = AsyncMock(side_effect=fake_write)
    return coord


def make_switch(coord, node_id: int = 1) -> PanjaRelaySwitch:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaRelaySwitch(coord, entry, DEVICE_TYPE_RL6, 1, node_id)


# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_switch_registers_on_add():
    """Switch should register its callback on async_added_to_hass."""
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)

    sw.hass = MagicMock()
    await sw.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_RL6, 1, sw._handle_event
    )
    # Every write this switch makes is a read-modify-write over the card's
    # bit-field, so the field has to be asked for.  The coordinator sends that
    # query -- once per card, however many entities share it.
    coord.async_request_relay_state.assert_awaited_once_with(DEVICE_TYPE_RL6, 1)
    assert sends == [], "the entity itself puts nothing on the wire here"


@pytest.mark.asyncio
async def test_switch_unregisters_on_remove():
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)

    sw.hass = MagicMock()
    await sw.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_RL6, 1, sw._handle_event
    )


def test_switch_handles_on_event():
    """State should become True on relay-on event."""
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)
    sw.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 1,
        "function": RL_FUNCTION_SET_STATE,
        "data": [0x01],   # bit-field: relay 1 energised
    }
    sw._handle_event(msg)

    assert sw.is_on is True
    sw.async_write_ha_state.assert_called_once()


def test_switch_handles_off_event():
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)
    sw.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 1,
        "function": RL_FUNCTION_SET_STATE,
        "data": [0x00],   # bit-field: every relay released
    }
    sw._handle_event(msg)

    assert sw.is_on is False


def test_switch_handles_empty_data():
    """Empty data should not crash or change state."""
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event({"type": MSG_TYPE_EVENT, "data": []})

    sw.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_switch_turn_on_sends_command():
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)

    await sw.async_turn_on()

    # Set Relays carries one absolute bit-field byte; relay 1 is bit 0.
    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x01])]


@pytest.mark.asyncio
async def test_switch_turn_off_sends_command():
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)

    await sw.async_turn_off()

    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x00])]


@pytest.mark.asyncio
async def test_switch_turn_on_preserves_the_cards_other_relays():
    """Energising relay 1 must leave the card's other relays as they were.

    The byte is absolute, so a bare 0x01 would release relays 2-8.  On a
    shared card those are unrelated loads.
    """
    sends = []
    coord = make_coordinator(sends, relay_bits=0x38)  # relays 4, 5, 6 on
    sw = make_switch(coord)

    await sw.async_turn_on()

    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x39])]


@pytest.mark.asyncio
async def test_switch_turn_off_preserves_the_cards_other_relays():
    """Releasing relay 1 must not drop the card's other relays.

    A bare 0x00 here would switch off all eight.
    """
    sends = []
    coord = make_coordinator(sends, relay_bits=0x39)  # relays 1, 4, 5, 6 on
    sw = make_switch(coord)

    await sw.async_turn_off()

    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x38])]


def test_switch_ignores_another_relay_on_the_same_card():
    """Relay 1's entity reads relay 1's bit, not "any bit set".

    Reading the field as a boolean made the switch report on whenever an
    unrelated load on the same card was energised.
    """
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 1,
        "function": RL_FUNCTION_SET_STATE,
        "data": [0x38],   # relays 4, 5, 6 on; relay 1 off
    })

    assert sw.is_on is False


# ===========================================================================
# Tests for PanjaAudioZoneLoudness and PanjaAudioZoneMute (EQ switches)
# ===========================================================================

from panja_bridge.switch import PanjaAudioZoneLoudness, PanjaAudioZoneMute
from panja_bridge.const import (
    AS_FUNCTION_SET_LOUDNESS,
    AS_FUNCTION_SET_MUTE,
    AS_FUNCTION_SETTINGS,
    AS_SETTINGS_MIN_LEN,
    DEVICE_TYPE_AS16,
    DEVICE_TYPE_AS8,
)


def _settings_event(
    zone_index: int,
    loudness: int = 0,
    muted: int = 0,
) -> dict:
    """Return a full 12-byte AS_FUNCTION_SETTINGS event."""
    return {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [
            zone_index, 1, 1, 60, 50, 60, 60, 50, 50, loudness, muted, muted,
        ],
    }


def make_loudness(coord, zone_index=3, zone_name="Study") -> PanjaAudioZoneLoudness:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaAudioZoneLoudness(coord, entry, DEVICE_TYPE_AS8, 1, 1, zone_index, zone_name)


def make_mute(coord, zone_index=3, zone_name="Study") -> PanjaAudioZoneMute:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaAudioZoneMute(coord, entry, DEVICE_TYPE_AS8, 1, 1, zone_index, zone_name)


# ---------------------------------------------------------------------------
# PanjaAudioZoneLoudness
# ---------------------------------------------------------------------------

def test_loudness_initial_state_is_off():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=1)
    assert sw.is_on is False


def test_loudness_handles_on_event():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=2)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event(_settings_event(zone_index=2, loudness=1))

    assert sw.is_on is True
    sw.async_write_ha_state.assert_called_once()


def test_loudness_handles_off_event():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=2)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event(_settings_event(zone_index=2, loudness=0))

    assert sw.is_on is False


def test_loudness_ignores_wrong_zone():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=3)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event(_settings_event(zone_index=5, loudness=1))

    sw.async_write_ha_state.assert_not_called()


def test_loudness_ignores_short_payload():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=1)
    sw.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [1, 1, 1, 50],
    }
    sw._handle_event(msg)

    sw.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_loudness_turn_on_sends_command():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=4)
    sw.async_write_ha_state = MagicMock()

    await sw.async_turn_on()

    assert len(sends) == 1
    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_LOUDNESS
    assert data == [4, 1]
    assert sw.is_on is True


@pytest.mark.asyncio
async def test_loudness_turn_off_sends_command():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=4)
    sw.async_write_ha_state = MagicMock()
    sw._is_on = True

    await sw.async_turn_off()

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_LOUDNESS
    assert data == [4, 0]
    assert sw.is_on is False


@pytest.mark.asyncio
async def test_loudness_registers_on_add():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=2)

    await sw.async_added_to_hass()

    coord.async_register.assert_called_once_with(DEVICE_TYPE_AS8, 1, sw._handle_event)


@pytest.mark.asyncio
async def test_loudness_unregisters_on_remove():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=2)

    await sw.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(DEVICE_TYPE_AS8, 1, sw._handle_event)


def test_loudness_unique_id_contains_zone_and_loudness():
    sends = []
    coord = make_coordinator(sends)
    sw = make_loudness(coord, zone_index=6)
    assert "6" in sw.unique_id
    assert "loudness" in sw.unique_id


# ---------------------------------------------------------------------------
# PanjaAudioZoneMute
# ---------------------------------------------------------------------------

def test_mute_initial_state_is_off():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=1)
    assert sw.is_on is False


def test_mute_handles_muted_event():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=3)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event(_settings_event(zone_index=3, muted=1))

    assert sw.is_on is True


def test_mute_handles_unmuted_event():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=3)
    sw.async_write_ha_state = MagicMock()
    sw._is_on = True

    sw._handle_event(_settings_event(zone_index=3, muted=0))

    assert sw.is_on is False


def test_mute_ignores_wrong_zone():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=3)
    sw.async_write_ha_state = MagicMock()

    sw._handle_event(_settings_event(zone_index=7, muted=1))

    sw.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_mute_turn_on_sends_command_with_100():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=5)
    sw.async_write_ha_state = MagicMock()

    await sw.async_turn_on()

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_MUTE
    assert data == [5, 100]
    assert sw.is_on is True


@pytest.mark.asyncio
async def test_mute_turn_off_sends_command_with_0():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=5)
    sw.async_write_ha_state = MagicMock()
    sw._is_on = True

    await sw.async_turn_off()

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_MUTE
    assert data == [5, 0]
    assert sw.is_on is False


def test_mute_unique_id_contains_zone_and_mute():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=8)
    assert "8" in sw.unique_id
    assert "mute" in sw.unique_id


def test_mute_name_includes_zone_name():
    sends = []
    coord = make_coordinator(sends)
    sw = make_mute(coord, zone_index=1, zone_name="Master Bedroom")
    assert "Master Bedroom" in sw.name
    assert "Mute" in sw.name
