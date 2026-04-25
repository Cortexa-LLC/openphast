"""Tests for Apex6100AlarmPanel (alarm_control_panel platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, call

import pytest

from panja_bridge.alarm_control_panel import Apex6100AlarmPanel
from panja_bridge.const import (
    APEX6100_FUNCTION_SERIAL_DATA,
    APEX6100_FUNCTION_SERIAL_WRITE,
    APEX6100_KEY_ARM,
    APEX6100_KEY_HOME,
    APEX6100_KEY_NIGHT,
    DEVICE_TYPE_APEX6100,
    MSG_TYPE_ANNOUNCE,
    MSG_TYPE_EVENT,
)

try:
    from homeassistant.components.alarm_control_panel.const import AlarmControlPanelState
except ImportError:  # pragma: no cover — fallback for older HA stubs
    class AlarmControlPanelState:  # type: ignore[no-redef]
        DISARMED    = "disarmed"
        ARMED_AWAY  = "armed_away"
        ARMED_HOME  = "armed_home"
        ARMED_NIGHT = "armed_night"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_coordinator() -> MagicMock:
    coord = MagicMock()
    coord.async_register          = MagicMock()
    coord.async_unregister        = MagicMock()
    coord.async_register_discovery = MagicMock()
    coord.async_send_command      = AsyncMock()
    return coord


def make_panel(
    coord,
    subnet: int = 1,
    node_id: int = 0x62,
) -> Apex6100AlarmPanel:
    return Apex6100AlarmPanel(coord, subnet, node_id)


def apex_system_event(
    mt: str,
    user: int = 5,
    node_id: int = 0x62,
) -> dict:
    """Build a Contact ID system-status event (arm/disarm, user number).

    Format mirrors zone events but with an arm/disarm MT code and user number
    in the ZONE_HEX field.
    """
    csum = "30"
    zone_hex = f"{user:03X}"
    ascii_body = f"14NQ{mt}{zone_hex}315230400{csum}"
    assert len(ascii_body) == 20, f"ASCII body wrong length: {len(ascii_body)}"
    data = [0x00] + list(ascii_body.encode("ascii")) + [0x0D, 0x0A]
    return {
        "type":        MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_APEX6100,
        "node_id":     node_id,
        "function":    APEX6100_FUNCTION_SERIAL_DATA,
        "data":        data,
    }


# ---------------------------------------------------------------------------
# Registration / unregistration
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_panel_registers_on_add():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()

    await panel.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_APEX6100, 0x62, panel._handle_event
    )


@pytest.mark.asyncio
async def test_panel_unregisters_on_remove():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()

    await panel.async_added_to_hass()
    await panel.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_APEX6100, 0x62, panel._handle_event
    )


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------

def test_panel_initially_unavailable():
    coord = make_coordinator()
    panel = make_panel(coord)
    assert panel.available is False
    assert panel.alarm_state is None


# ---------------------------------------------------------------------------
# State decoding — arm / disarm events
# ---------------------------------------------------------------------------

def test_disarm_event_sets_disarmed():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event(apex_system_event("16"))

    assert panel.alarm_state == AlarmControlPanelState.DISARMED
    assert panel.available is True
    panel.async_write_ha_state.assert_called_once()


def test_arm_away_event_sets_armed_away():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event(apex_system_event("18"))

    assert panel.alarm_state == AlarmControlPanelState.ARMED_AWAY
    assert panel.available is True


def test_arm_home_event_sets_armed_home():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event(apex_system_event("19"))

    assert panel.alarm_state == AlarmControlPanelState.ARMED_HOME
    assert panel.available is True


def test_arm_night_event_sets_armed_night():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event(apex_system_event("1D"))

    assert panel.alarm_state == AlarmControlPanelState.ARMED_NIGHT
    assert panel.available is True


def test_state_transitions():
    """Panel transitions correctly between arm/disarm cycles."""
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event(apex_system_event("18"))
    assert panel.alarm_state == AlarmControlPanelState.ARMED_AWAY

    panel._handle_event(apex_system_event("16"))
    assert panel.alarm_state == AlarmControlPanelState.DISARMED

    panel._handle_event(apex_system_event("19"))
    assert panel.alarm_state == AlarmControlPanelState.ARMED_HOME

    panel._handle_event(apex_system_event("16"))
    assert panel.alarm_state == AlarmControlPanelState.DISARMED


# ---------------------------------------------------------------------------
# Zone events are ignored by the alarm panel
# ---------------------------------------------------------------------------

def test_zone_fault_event_ignored():
    """Zone fault (MT "2B") must not update alarm panel state."""
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    zone_event = {
        "type":     MSG_TYPE_EVENT,
        "function": APEX6100_FUNCTION_SERIAL_DATA,
        "data": [0x00] + list(b"14NQ2B003315230400031") + [0x0D, 0x0A],
    }
    panel._handle_event(zone_event)

    assert panel.alarm_state is None
    assert panel.available is False
    panel.async_write_ha_state.assert_not_called()


def test_zone_restore_event_ignored():
    """Zone restore (MT "2C") must not update alarm panel state."""
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    zone_event = {
        "type":     MSG_TYPE_EVENT,
        "function": APEX6100_FUNCTION_SERIAL_DATA,
        "data": [0x00] + list(b"14NQ2C003315230400030") + [0x0D, 0x0A],
    }
    panel._handle_event(zone_event)

    assert panel.alarm_state is None
    panel.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# Edge cases — bad / ignored messages
# ---------------------------------------------------------------------------

def test_short_payload_ignored():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    short_event = {
        "type":     MSG_TYPE_EVENT,
        "function": APEX6100_FUNCTION_SERIAL_DATA,
        "data": [0x00] + list(b"14NQ16005315230400") + [0x0D],  # 22 bytes
    }
    panel._handle_event(short_event)

    assert panel.available is False
    panel.async_write_ha_state.assert_not_called()


def test_wrong_function_code_ignored():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event({
        "type":     MSG_TYPE_EVENT,
        "function": 0x02,
        "data": [0x00] + list(b"14NQ16005315230400030") + [0x0D, 0x0A],
    })

    assert panel.available is False
    panel.async_write_ha_state.assert_not_called()


def test_wrong_message_type_ignored():
    coord = make_coordinator()
    panel = make_panel(coord)
    panel.hass = MagicMock()
    panel.async_write_ha_state = MagicMock()

    panel._handle_event({"type": MSG_TYPE_ANNOUNCE, "device_type": DEVICE_TYPE_APEX6100})

    assert panel.available is False
    panel.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# Outbound commands — disarm
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_disarm_sends_code_keypresses():
    """alarm_disarm with code "1234" sends four digit keypress commands."""
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_disarm(code="1234")

    expected_calls = [
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("1"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("2"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("3"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("4"), 0x0D, 0x0A]),
    ]
    coord.async_send_command.assert_has_calls(expected_calls, any_order=False)
    assert coord.async_send_command.call_count == 4


@pytest.mark.asyncio
async def test_disarm_with_no_code_does_nothing():
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_disarm(code=None)

    coord.async_send_command.assert_not_called()


# ---------------------------------------------------------------------------
# Outbound commands — arm away
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_arm_away_sends_code_plus_arm_key():
    """alarm_arm_away sends code digits then the 'A' (Arm) key."""
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_arm_away(code="5678")

    expected_calls = [
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("5"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("6"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("7"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, ord("8"), 0x0D, 0x0A]),
        call(DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
             [0x00, APEX6100_KEY_ARM, 0x0D, 0x0A]),
    ]
    coord.async_send_command.assert_has_calls(expected_calls, any_order=False)
    assert coord.async_send_command.call_count == 5


@pytest.mark.asyncio
async def test_arm_away_with_no_code_does_nothing():
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_arm_away(code=None)

    coord.async_send_command.assert_not_called()


# ---------------------------------------------------------------------------
# Outbound commands — arm home
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_arm_home_sends_code_plus_home_key():
    """alarm_arm_home sends code digits then the 'H' (Home) key."""
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_arm_home(code="1111")

    # Verify the last call is the Home key
    last_call = coord.async_send_command.call_args_list[-1]
    assert last_call == call(
        DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
        [0x00, APEX6100_KEY_HOME, 0x0D, 0x0A],
    )
    assert coord.async_send_command.call_count == 5  # 4 digits + H


@pytest.mark.asyncio
async def test_arm_night_sends_code_plus_night_key():
    """alarm_arm_night sends code digits then the 'N' (Night) key."""
    coord = make_coordinator()
    panel = make_panel(coord)

    await panel.async_alarm_arm_night(code="9999")

    last_call = coord.async_send_command.call_args_list[-1]
    assert last_call == call(
        DEVICE_TYPE_APEX6100, 0x62, APEX6100_FUNCTION_SERIAL_WRITE,
        [0x00, APEX6100_KEY_NIGHT, 0x0D, 0x0A],
    )
    assert coord.async_send_command.call_count == 5  # 4 digits + N
