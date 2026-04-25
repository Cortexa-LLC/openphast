"""Tests for PanjaMLCLight (light platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, call

import pytest

from panja_bridge.light import PanjaMLCLight, _ha_to_mlc, _mlc_to_ha
from panja_bridge.const import (
    DEVICE_TYPE_MLC,
    MLC_FUNCTION_BASIC_STATUS,
    MLC_FUNCTION_GET_STATUS,
    MLC_FUNCTION_GOTO_LEVEL,
    MSG_TYPE_EVENT,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_coordinator() -> MagicMock:
    coord = MagicMock()
    coord.async_register   = MagicMock()
    coord.async_unregister = MagicMock()
    coord.async_send_command = AsyncMock()
    return coord


def make_entry(entry_id: str = "test_entry") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = entry_id
    return entry


def make_light(coord=None, node_id: int = 108, subnet: int = 1) -> PanjaMLCLight:
    if coord is None:
        coord = make_coordinator()
    entry = make_entry()
    return PanjaMLCLight(coord, entry, DEVICE_TYPE_MLC, subnet, node_id)


def basic_status_event(level: int, node_id: int = 108) -> dict:
    """Build a kBasicStatus event as the coordinator delivers it."""
    return {
        "type":        MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_MLC,
        "node_id":     node_id,
        "function":    MLC_FUNCTION_BASIC_STATUS,  # 0x0b
        "data":        [level],
    }


# ---------------------------------------------------------------------------
# Scale conversion helpers
# ---------------------------------------------------------------------------

def test_mlc_to_ha_full():
    assert _mlc_to_ha(100) == 255


def test_mlc_to_ha_zero():
    assert _mlc_to_ha(0) == 0


def test_mlc_to_ha_half():
    assert _mlc_to_ha(50) == round(50 * 255 / 100)


def test_ha_to_mlc_full():
    assert _ha_to_mlc(255) == 100


def test_ha_to_mlc_zero():
    assert _ha_to_mlc(0) == 0


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------

def test_initial_state():
    light = make_light()
    assert light.is_on is False
    assert light.brightness == 0


# ---------------------------------------------------------------------------
# HA lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_added_to_hass_registers_and_polls():
    coord = make_coordinator()
    light = make_light(coord)
    light.async_write_ha_state = MagicMock()

    await light.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, light._handle_event
    )
    coord.async_send_command.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, MLC_FUNCTION_GET_STATUS, [0x01]
    )


@pytest.mark.asyncio
async def test_will_remove_unregisters():
    coord = make_coordinator()
    light = make_light(coord)
    light.async_write_ha_state = MagicMock()

    await light.async_added_to_hass()
    await light.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, light._handle_event
    )


# ---------------------------------------------------------------------------
# Event handling — _handle_event uses "function" key (not "function_code")
# ---------------------------------------------------------------------------

def test_basic_status_event_turns_on():
    light = make_light()
    light.async_write_ha_state = MagicMock()

    light._handle_event(basic_status_event(level=75))

    assert light.is_on is True
    assert light.brightness == round(75 * 255 / 100)
    light.async_write_ha_state.assert_called_once()


def test_basic_status_event_at_zero_turns_off():
    light = make_light()
    light.async_write_ha_state = MagicMock()

    # First turn on
    light._handle_event(basic_status_event(level=50))
    assert light.is_on is True

    # Then turn off
    light._handle_event(basic_status_event(level=0))
    assert light.is_on is False
    assert light.brightness == 0


def test_basic_status_event_full_brightness():
    light = make_light()
    light.async_write_ha_state = MagicMock()

    light._handle_event(basic_status_event(level=100))

    assert light.is_on is True
    assert light.brightness == 255


def test_wrong_function_code_ignored():
    """Events with function != 0x0b must be ignored."""
    light = make_light()
    light.async_write_ha_state = MagicMock()

    light._handle_event({
        "type":     MSG_TYPE_EVENT,
        "function": MLC_FUNCTION_GET_STATUS,   # 0x01 — not a status event
        "data":     [80],
    })

    assert light.is_on is False
    light.async_write_ha_state.assert_not_called()


def test_wrong_key_name_function_code_ignored():
    """Old bug: event keyed 'function_code' instead of 'function' must NOT update state."""
    light = make_light()
    light.async_write_ha_state = MagicMock()

    light._handle_event({
        "type":          MSG_TYPE_EVENT,
        "function_code": MLC_FUNCTION_BASIC_STATUS,  # wrong key name
        "data":          [80],
    })

    assert light.is_on is False
    light.async_write_ha_state.assert_not_called()


def test_empty_data_ignored():
    light = make_light()
    light.async_write_ha_state = MagicMock()

    light._handle_event({
        "type":     MSG_TYPE_EVENT,
        "function": MLC_FUNCTION_BASIC_STATUS,
        "data":     [],
    })

    assert light.is_on is False
    light.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# Turn on / turn off commands
# ---------------------------------------------------------------------------

_GOTO_LEVEL_SUFFIX = [0x01, 0x01, 0x00, 0x00, 0x00, 0x00]  # EnableFeedback+DefaultRamp+zeros


@pytest.mark.asyncio
async def test_turn_on_sends_goto_level_100():
    coord = make_coordinator()
    light = make_light(coord)

    await light.async_turn_on()

    coord.async_send_command.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, MLC_FUNCTION_GOTO_LEVEL, [100] + _GOTO_LEVEL_SUFFIX
    )


@pytest.mark.asyncio
async def test_turn_on_with_brightness():
    coord = make_coordinator()
    light = make_light(coord)

    await light.async_turn_on(brightness=128)

    mlc_level = round(128 * 100 / 255)
    coord.async_send_command.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, MLC_FUNCTION_GOTO_LEVEL, [mlc_level] + _GOTO_LEVEL_SUFFIX
    )


@pytest.mark.asyncio
async def test_turn_off_sends_goto_level_0():
    coord = make_coordinator()
    light = make_light(coord)

    await light.async_turn_off()

    coord.async_send_command.assert_called_once_with(
        DEVICE_TYPE_MLC, 108, MLC_FUNCTION_GOTO_LEVEL, [0] + _GOTO_LEVEL_SUFFIX
    )


@pytest.mark.asyncio
async def test_turn_on_restores_previous_brightness():
    """If brightness is known, turn_on without args restores that level."""
    coord = make_coordinator()
    light = make_light(coord)
    light.async_write_ha_state = MagicMock()

    # Set a known brightness via status event
    light._handle_event(basic_status_event(level=60))
    assert light.brightness == round(60 * 255 / 100)

    # Turn off then on — should restore to 60%
    await light.async_turn_on()

    last_call = coord.async_send_command.call_args_list[-1]
    _, _, _, data = last_call[0]
    assert data[0] == 60  # MLC level restored
    assert data[1:] == _GOTO_LEVEL_SUFFIX
