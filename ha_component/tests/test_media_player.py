"""Tests for PanjaAudioZone (media_player platform)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.media_player import PanjaAudioZone
from panja_bridge.const import (
    DEVICE_TYPE_AS8,
    DEVICE_TYPE_AS16,
    AS_FUNCTION_GET_SETTINGS,
    AS_FUNCTION_SETTINGS,
    AS_FUNCTION_SWITCH_CHANNEL,
    AS_FUNCTION_SET_VOLUME,
    MSG_TYPE_EVENT,
)


def make_coordinator(send_calls: list) -> MagicMock:
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()

    async def fake_send(dt, nid, fn, data):
        send_calls.append((dt, nid, fn, data))

    coord.async_send_command = fake_send
    return coord


def make_zone(coord, device_type=DEVICE_TYPE_AS8, node_id=1, zone=0,
              source_list=None) -> PanjaAudioZone:
    if source_list is None:
        source_list = ["Radio", "CD", "TV", "AUX"]
    return PanjaAudioZone(
        coordinator=coord,
        device_type=device_type,
        node_id=node_id,
        zone=zone,
        name=f"Test Zone {node_id}/{zone}",
        unique_id=f"test_{device_type}_{node_id}_{zone}",
        source_list=source_list,
    )


# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_zone_registers_and_requests_settings_on_add():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)
    zone.hass = MagicMock()

    await zone.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, zone._handle_event
    )
    assert sends == [(DEVICE_TYPE_AS8, 1, AS_FUNCTION_GET_SETTINGS, [0])]


@pytest.mark.asyncio
async def test_zone_unregisters_on_remove():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, zone._handle_event
    )


def test_zone_handles_settings_event():
    """Settings event should update source, volume, and mute state."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, source_list=["Radio", "CD", "TV", "AUX"])
    zone.async_write_ha_state = MagicMock()

    # zone=0, source=2 (TV), volume=128 (≈0.50), muted=0
    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_AS8,
        "node_id": 1,
        "function": AS_FUNCTION_SETTINGS,
        "data": [0, 2, 128, 0],
    }
    zone._handle_event(msg)

    assert zone.source == "TV"
    assert abs(zone.volume_level - (128 / 255.0)) < 0.01
    assert zone.is_volume_muted is False
    zone.async_write_ha_state.assert_called_once()


def test_zone_handles_muted_event():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)
    zone.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_AS8,
        "node_id": 1,
        "function": AS_FUNCTION_SETTINGS,
        "data": [0, 0, 100, 1],   # muted=1
    }
    zone._handle_event(msg)

    assert zone.is_volume_muted is True


def test_zone_ignores_wrong_zone():
    """Events for a different zone should be ignored."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone=2)
    zone.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_AS8,
        "node_id": 1,
        "function": AS_FUNCTION_SETTINGS,
        "data": [5, 0, 100, 0],   # zone 5, not 2
    }
    zone._handle_event(msg)

    assert zone.source is None  # unchanged
    zone.async_write_ha_state.assert_not_called()


def test_zone_ignores_wrong_function():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)
    zone.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_AS8,
        "node_id": 1,
        "function": AS_FUNCTION_SWITCH_CHANNEL,  # not Settings
        "data": [0, 1, 100, 0],
    }
    zone._handle_event(msg)

    zone.async_write_ha_state.assert_not_called()


@pytest.mark.asyncio
async def test_zone_select_source():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, source_list=["Radio", "CD", "TV"])

    await zone.async_select_source("TV")

    assert sends == [(DEVICE_TYPE_AS8, 1, AS_FUNCTION_SWITCH_CHANNEL, [0, 2])]


@pytest.mark.asyncio
async def test_zone_select_unknown_source_does_not_send():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, source_list=["Radio", "CD"])

    await zone.async_select_source("NonExistent")

    assert sends == []


@pytest.mark.asyncio
async def test_zone_set_volume():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_set_volume_level(0.5)

    assert len(sends) == 1
    dt, nid, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_VOLUME
    assert data[0] == 0   # zone
    assert data[1] == 127  # round(0.5 * 255) = 127


@pytest.mark.asyncio
async def test_zone_set_volume_full():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_set_volume_level(1.0)

    _, _, _, data = sends[0]
    assert data[1] == 255


@pytest.mark.asyncio
async def test_zone_set_volume_zero():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_set_volume_level(0.0)

    _, _, _, data = sends[0]
    assert data[1] == 0


@pytest.mark.asyncio
async def test_zone_mute_sends_zero_volume():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_mute_volume(True)

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_VOLUME
    assert data[1] == 0


@pytest.mark.asyncio
async def test_zone_unmute_requests_settings():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord)

    await zone.async_mute_volume(False)

    assert sends[-1][2] == AS_FUNCTION_GET_SETTINGS


def test_as16_zone_device_info():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, device_type=DEVICE_TYPE_AS16)
    assert zone.device_info["model"] == "AS16"


def test_as8_zone_device_info():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, device_type=DEVICE_TYPE_AS8)
    assert zone.device_info["model"] == "AS8"
