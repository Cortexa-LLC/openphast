"""Tests for PanjaRelaySwitch (switch platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.switch import PanjaRelaySwitch
from panja_bridge.const import (
    DEVICE_TYPE_RL6,
    RL_FUNCTION_SET_STATE,
    RELAY_STATE_ON,
    RELAY_STATE_OFF,
    MSG_TYPE_EVENT,
)


def make_coordinator(send_calls: list) -> MagicMock:
    """Return a mock coordinator that tracks send_command calls."""
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()

    async def fake_send(dt, nid, fn, data):
        send_calls.append((dt, nid, fn, data))

    coord.async_send_command = fake_send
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
        "data": [RELAY_STATE_ON],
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
        "data": [RELAY_STATE_OFF],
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

    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [RELAY_STATE_ON])]


@pytest.mark.asyncio
async def test_switch_turn_off_sends_command():
    sends = []
    coord = make_coordinator(sends)
    sw = make_switch(coord)

    await sw.async_turn_off()

    assert sends == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [RELAY_STATE_OFF])]
