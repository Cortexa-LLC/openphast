"""Tests for PanjaKeypardDisplay (text platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.text import PanjaKeypardDisplay
from panja_bridge.const import (
    DEVICE_TYPE_DMS,
    DEVICE_TYPE_IMS,
    FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
    FUNCTION_CODE_DMS_FILL_SCREEN,
    MSG_TYPE_EVENT,
)


def make_coordinator() -> MagicMock:
    """Return a mock coordinator for testing."""
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()

    async def fake_send(dt, nid, fn, data):
        pass

    coord.async_send_command = fake_send
    return coord


def make_display(coord, device_type: int = DEVICE_TYPE_DMS, node_id: int = 3) -> PanjaKeypardDisplay:
    """Create a PanjaKeypardDisplay test instance."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaKeypardDisplay(
        coord, entry, device_type, subnet=1, node_id=node_id,
    )


# ---------------------------------------------------------------------------
# Registration / lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_display_registers_on_add():
    """Display entity should register its callback on async_added_to_hass."""
    coord = make_coordinator()
    display = make_display(coord)

    display.hass = MagicMock()
    await display.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_DMS, 3, display._handle_display_event
    )


@pytest.mark.asyncio
async def test_display_unregisters_on_remove():
    """Display entity should unregister its callback on removal."""
    coord = make_coordinator()
    display = make_display(coord)

    display.hass = MagicMock()
    await display.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_DMS, 3, display._handle_display_event
    )


# ---------------------------------------------------------------------------
# _handle_display_event — kDisplayInformation (FC=0x06)
# ---------------------------------------------------------------------------

def test_handle_display_event_updates_state_with_lines():
    """kDisplayInformation event with lines → native_value updated to joined text."""
    coord = make_coordinator()
    display = make_display(coord, device_type=DEVICE_TYPE_DMS, node_id=3)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_DMS,
        "node_id": 3,
        "function": FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
        "lines": ["Hello", "World"],
    }
    display._handle_display_event(msg)

    assert display.native_value == "Hello\nWorld"
    display.async_write_ha_state.assert_called_once()


def test_handle_display_event_single_line():
    """kDisplayInformation with a single line → no trailing newline."""
    coord = make_coordinator()
    display = make_display(coord, device_type=DEVICE_TYPE_IMS, node_id=7)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 7,
        "function": FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
        "lines": ["IMS Line"],
    }
    display._handle_display_event(msg)

    assert display.native_value == "IMS Line"
    display.async_write_ha_state.assert_called_once()


def test_handle_display_event_ignores_missing_lines_field():
    """kDisplayInformation without 'lines' field → state unchanged."""
    coord = make_coordinator()
    display = make_display(coord)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    # Pre-set a value.
    display._attr_native_value = "previous"

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_DMS,
        "node_id": 3,
        "function": FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
        # 'lines' key absent
    }
    display._handle_display_event(msg)

    # State must not be modified.
    assert display.native_value == "previous"
    display.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# _handle_display_event — kFillScreen (FC=0x09)
# ---------------------------------------------------------------------------

def test_handle_fill_screen_event_clears_state():
    """kFillScreen event → native_value reset to empty string."""
    coord = make_coordinator()
    display = make_display(coord, device_type=DEVICE_TYPE_DMS, node_id=5)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    # Pre-set a value.
    display._attr_native_value = "Some text"

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_DMS,
        "node_id": 5,
        "function": FUNCTION_CODE_DMS_FILL_SCREEN,
        "lines": [],
    }
    display._handle_display_event(msg)

    assert display.native_value == ""
    display.async_write_ha_state.assert_called_once()


# ---------------------------------------------------------------------------
# _handle_display_event — non-event messages are ignored
# ---------------------------------------------------------------------------

def test_handle_non_event_message_is_ignored():
    """Messages with type != 'event' should be silently ignored."""
    coord = make_coordinator()
    display = make_display(coord)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    display._attr_native_value = "original"

    msg = {
        "type": "command",  # Not an event
        "device_type": DEVICE_TYPE_DMS,
        "node_id": 3,
        "function": FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
        "lines": ["Changed"],
    }
    display._handle_display_event(msg)

    assert display.native_value == "original"
    display.async_write_ha_state.assert_not_called()


def test_handle_unknown_function_code_is_ignored():
    """Events with an unrecognised FC should leave state unchanged."""
    coord = make_coordinator()
    display = make_display(coord)
    display.hass = MagicMock()
    display.async_write_ha_state = MagicMock()

    display._attr_native_value = "original"

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_DMS,
        "node_id": 3,
        "function": 0x01,  # Not a display FC
        "lines": ["Changed"],
    }
    display._handle_display_event(msg)

    assert display.native_value == "original"
    display.async_write_ha_state.assert_not_called()
