"""Tests for PanjaKepadEvent (event platform)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from panja_bridge.event import PanjaKepadEvent
from panja_bridge.const import (
    DEVICE_TYPE_IMS,
    DEVICE_TYPE_DMS,
    KEYPAD_FUNCTION_GET_KEY_STATE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    MSG_TYPE_EVENT,
)


def make_coordinator() -> MagicMock:
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()
    return coord


def make_keypad(coord, device_type=DEVICE_TYPE_IMS, node_id=1, button=0) -> PanjaKepadEvent:
    return PanjaKepadEvent(
        coordinator=coord,
        device_type=device_type,
        node_id=node_id,
        button=button,
        name=f"Test Keypad {node_id}/Button {button}",
        unique_id=f"test_{device_type}_{node_id}_{button}",
    )


# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_keypad_registers_on_add():
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp.hass = MagicMock()

    await kp.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_IMS, 1, kp._handle_event
    )


@pytest.mark.asyncio
async def test_keypad_unregisters_on_remove():
    coord = make_coordinator()
    kp = make_keypad(coord)

    await kp.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_IMS, 1, kp._handle_event
    )


def test_keypad_fires_press_event():
    """Button press event should call _trigger_event with 'press'."""
    coord = make_coordinator()
    kp = make_keypad(coord, button=3)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "function": KEYPAD_FUNCTION_GET_KEY_STATE,
        "data": [3, KEY_STATE_PRESS],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_called_once_with(
        "press", {"button": 3, "state": KEY_STATE_PRESS}
    )


def test_keypad_fires_release_event():
    coord = make_coordinator()
    kp = make_keypad(coord, button=3)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "function": KEYPAD_FUNCTION_GET_KEY_STATE,
        "data": [3, KEY_STATE_RELEASE],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_called_once_with(
        "release", {"button": 3, "state": KEY_STATE_RELEASE}
    )


def test_keypad_ignores_wrong_button():
    """Events for a different button should be ignored."""
    coord = make_coordinator()
    kp = make_keypad(coord, button=2)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "function": KEYPAD_FUNCTION_GET_KEY_STATE,
        "data": [5, KEY_STATE_PRESS],   # button 5, not 2
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_not_called()


def test_keypad_ignores_wrong_function():
    """Events with a different function code should be ignored."""
    coord = make_coordinator()
    kp = make_keypad(coord, button=0)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "function": 0x99,   # not GetKeyState
        "data": [0, KEY_STATE_PRESS],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_not_called()


def test_dms_keypad_device_info_model():
    """DMS keypad should show 'DMS' in device info."""
    coord = make_coordinator()
    kp = make_keypad(coord, device_type=DEVICE_TYPE_DMS)
    assert kp.device_info["model"] == "DMS"


def test_ims_keypad_device_info_model():
    """IMS keypad should show 'IMS' in device info."""
    coord = make_coordinator()
    kp = make_keypad(coord, device_type=DEVICE_TYPE_IMS)
    assert kp.device_info["model"] == "IMS"
