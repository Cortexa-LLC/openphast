"""Tests for PanjaKeypardEvent (event platform)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from panja_bridge.event import PanjaKeypardEvent, EVENT_TYPE_BUTTON_PRESS, EVENT_TYPE_BUTTON_RELEASE, EVENT_TYPE_BUTTON_HOLD
from panja_bridge.const import (
    DEVICE_TYPE_IMS,
    DEVICE_TYPE_DMS,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEY_STATE_HOLD,
    MSG_TYPE_EVENT,
)


def make_coordinator() -> MagicMock:
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()
    return coord


def make_keypad(coord, device_type=DEVICE_TYPE_IMS, node_id=1) -> PanjaKeypardEvent:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaKeypardEvent(coord, entry, device_type, 1, node_id)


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
    """Button press event should fire button_press with button id."""
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    # data layout: [key_state, button_id]
    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "data": [KEY_STATE_PRESS, 3],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_called_once_with(
        EVENT_TYPE_BUTTON_PRESS, {"button": 3}
    )


def test_keypad_fires_release_event():
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "data": [KEY_STATE_RELEASE, 3],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_called_once_with(
        EVENT_TYPE_BUTTON_RELEASE, {"button": 3}
    )


def test_keypad_fires_hold_event():
    """Button hold (key_state=2) should fire button_hold with button id."""
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp._trigger_event = MagicMock()
    kp.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "data": [KEY_STATE_HOLD, 5],
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_called_once_with(
        EVENT_TYPE_BUTTON_HOLD, {"button": 5}
    )


def test_keypad_ignores_unknown_state():
    """Unknown key_state values should not fire any event."""
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp._trigger_event = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "data": [0x99, 0],  # not PRESS or RELEASE
    }
    kp._handle_event(msg)

    kp._trigger_event.assert_not_called()


def test_keypad_ignores_empty_data():
    """Empty data should not fire any event."""
    coord = make_coordinator()
    kp = make_keypad(coord)
    kp._trigger_event = MagicMock()

    kp._handle_event({"type": MSG_TYPE_EVENT, "data": []})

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
