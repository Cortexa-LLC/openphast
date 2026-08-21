"""Tests for PanjaAudioZoneEQ (number platform — balance, bass, treble).

Key behaviours under test
--------------------------
* Zone filtering — only events with ``data[0] == zone_index`` are processed.
* Settings parsing — correct SETTINGS struct offsets for balance, bass, treble.
* Commands — zone_index in data[0]; value clamped/rounded to 0..100.
* async_setup_entry — creates 3 EQ entities per zone per AS16/AS8 device.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from panja_bridge.number import PanjaAudioZoneEQ, _EQ_DESCRIPTIONS, async_setup_entry
from panja_bridge.const import (
    AS_FUNCTION_SET_BALANCE,
    AS_FUNCTION_SET_BASS,
    AS_FUNCTION_SET_TREBLE,
    AS_FUNCTION_SETTINGS,
    DEVICE_TYPE_AS16,
    DEVICE_TYPE_AS8,
    DOMAIN,
    MSG_TYPE_EVENT,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_coordinator(send_calls: list) -> MagicMock:
    coord = MagicMock()
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()

    async def fake_send(dt, nid, fn, data):
        send_calls.append((dt, nid, fn, data))

    coord.async_send_command = fake_send
    return coord


def make_eq_entity(
    coord,
    description=None,
    device_type=DEVICE_TYPE_AS8,
    node_id=1,
    zone_index=3,
    zone_name="Kitchen",
) -> PanjaAudioZoneEQ:
    """Create a PanjaAudioZoneEQ for the balance parameter by default."""
    if description is None:
        description = _EQ_DESCRIPTIONS[0]  # balance
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaAudioZoneEQ(
        coordinator=coord,
        entry=entry,
        device_type=device_type,
        subnet=1,
        node_id=node_id,
        zone_index=zone_index,
        zone_name=zone_name,
        description=description,
    )


def _settings_event(
    zone_index: int,
    balance: int = 50,
    bass: int = 50,
    treble: int = 50,
    loudness: int = 0,
    muted: int = 0,
) -> dict:
    """Return a full 12-byte AS_FUNCTION_SETTINGS event."""
    return {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [
            zone_index,  # [0]  OutputChannel
            1,           # [1]  InputChannel[0]
            1,           # [2]  InputChannel[1]
            60,          # [3]  Volume
            balance,     # [4]  Balance
            60,          # [5]  ChannelVolume[0]
            60,          # [6]  ChannelVolume[1]
            bass,        # [7]  Bass
            treble,      # [8]  Treble
            loudness,    # [9]  Loudness
            muted,       # [10] Mute[0]
            muted,       # [11] Mute[1]
        ],
    }


# ---------------------------------------------------------------------------
# Descriptions
# ---------------------------------------------------------------------------

def test_eq_descriptions_cover_all_three_parameters():
    keys = {d.key for d in _EQ_DESCRIPTIONS}
    assert keys == {"balance", "bass", "treble"}


def test_each_description_has_correct_function_code():
    codes = {d.key: d.function_code for d in _EQ_DESCRIPTIONS}
    assert codes["balance"] == AS_FUNCTION_SET_BALANCE
    assert codes["bass"]    == AS_FUNCTION_SET_BASS
    assert codes["treble"]  == AS_FUNCTION_SET_TREBLE


def test_each_description_range_is_0_to_100():
    for desc in _EQ_DESCRIPTIONS:
        assert desc.native_min_value == 0
        assert desc.native_max_value == 100
        assert desc.native_step == 1


# ---------------------------------------------------------------------------
# Event handling
# ---------------------------------------------------------------------------

def test_balance_entity_reads_from_data_offset_4():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "balance")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=2)
    entity.async_write_ha_state = MagicMock()

    entity._handle_event(_settings_event(zone_index=2, balance=30))

    assert entity.native_value == 30.0
    entity.async_write_ha_state.assert_called_once()


def test_bass_entity_reads_from_data_offset_7():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "bass")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=4)
    entity.async_write_ha_state = MagicMock()

    entity._handle_event(_settings_event(zone_index=4, bass=75))

    assert entity.native_value == 75.0


def test_treble_entity_reads_from_data_offset_8():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "treble")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=1)
    entity.async_write_ha_state = MagicMock()

    entity._handle_event(_settings_event(zone_index=1, treble=40))

    assert entity.native_value == 40.0


def test_entity_ignores_wrong_zone():
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=3)
    entity.async_write_ha_state = MagicMock()

    entity._handle_event(_settings_event(zone_index=5))

    entity.async_write_ha_state.assert_not_called()
    assert entity.native_value is None


def test_entity_ignores_short_payload():
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=3)
    entity.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [3, 1, 1, 50],  # only 4 bytes
    }
    entity._handle_event(msg)

    entity.async_write_ha_state.assert_not_called()


def test_entity_ignores_non_settings_function():
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=3)
    entity.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "function": 0x03,  # switch channel — not SETTINGS
        "data": _settings_event(3)["data"],
    }
    entity._handle_event(msg)

    entity.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_set_balance_sends_correct_command():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "balance")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=5)
    entity.async_write_ha_state = MagicMock()

    await entity.async_set_native_value(30.0)

    assert len(sends) == 1
    dt, nid, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_BALANCE
    assert data[0] == 5    # zone_index
    assert data[1] == 30   # value


@pytest.mark.asyncio
async def test_set_bass_sends_correct_function_code():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "bass")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=2)
    entity.async_write_ha_state = MagicMock()

    await entity.async_set_native_value(80.0)

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_BASS
    assert data[1] == 80


@pytest.mark.asyncio
async def test_set_treble_sends_correct_function_code():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "treble")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=7)
    entity.async_write_ha_state = MagicMock()

    await entity.async_set_native_value(65.0)

    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_TREBLE
    assert data[1] == 65


@pytest.mark.asyncio
async def test_set_value_optimistically_updates_state():
    """Native value must be updated immediately after the command is sent."""
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=1)
    entity.async_write_ha_state = MagicMock()

    await entity.async_set_native_value(45.0)

    assert entity.native_value == 45.0


# ---------------------------------------------------------------------------
# Unique ID and name
# ---------------------------------------------------------------------------

def test_unique_id_contains_key_and_zone():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "treble")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=9, device_type=DEVICE_TYPE_AS16)

    assert "treble" in entity.unique_id
    assert "9" in entity.unique_id
    assert "as16" in entity.unique_id


def test_entity_name_includes_zone_and_parameter():
    desc = next(d for d in _EQ_DESCRIPTIONS if d.key == "bass")
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, description=desc, zone_index=3, zone_name="Living Room")

    assert "Living Room" in entity.name
    assert "Bass" in entity.name


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_entity_registers_on_add_to_hass():
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=2)

    await entity.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, entity._handle_event
    )


@pytest.mark.asyncio
async def test_entity_unregisters_on_remove_from_hass():
    sends = []
    coord = make_coordinator(sends)
    entity = make_eq_entity(coord, zone_index=2)

    await entity.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, entity._handle_event
    )


# ---------------------------------------------------------------------------
# async_setup_entry — 3 EQ entities per zone
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_setup_entry_creates_3_eq_entities_per_zone():
    """Three EQ entities (balance, bass, treble) must be created per zone."""
    fake_zones = [
        {"index": 1, "name": "Zone 1"},
        {"index": 2, "name": "Zone 2"},
    ]

    sends = []
    coord = make_coordinator(sends)
    coord.async_register_discovery = MagicMock()

    entry = MagicMock()
    entry.entry_id = "test_entry"
    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []

    def fake_add(entities, **kw):
        added.extend(entities)

    with patch("panja_bridge.number.lookup_zones", return_value=fake_zones):
        await async_setup_entry(hass, entry, fake_add)

        callback = coord.async_register_discovery.call_args[0][0]
        callback({
            "device_type": DEVICE_TYPE_AS8,
            "subnet": 1,
            "node_id": 1,
        })

    # 2 zones × 3 EQ parameters = 6 entities
    assert len(added) == 6
    keys = {e.entity_description.key for e in added}
    assert keys == {"balance", "bass", "treble"}


@pytest.mark.asyncio
async def test_setup_entry_uses_generic_zones_when_no_cache():
    """Fall back to 16 generic zones for an AS16 with no cache."""
    sends = []
    coord = make_coordinator(sends)
    coord.async_register_discovery = MagicMock()

    entry = MagicMock()
    entry.entry_id = "test_entry"
    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []

    def fake_add(entities, **kw):
        added.extend(entities)

    with patch("panja_bridge.number.lookup_zones", return_value=None):
        await async_setup_entry(hass, entry, fake_add)

        callback = coord.async_register_discovery.call_args[0][0]
        callback({
            "device_type": DEVICE_TYPE_AS16,
            "subnet": 1,
            "node_id": 2,
        })

    # 16 zones × 3 parameters = 48 entities
    assert len(added) == 48


@pytest.mark.asyncio
async def test_setup_entry_ignores_non_audio_switcher_devices():
    """Non-AS devices (e.g. relays) must not create any EQ entities."""
    DEVICE_TYPE_RL8 = 5  # arbitrary non-AS type
    sends = []
    coord = make_coordinator(sends)
    coord.async_register_discovery = MagicMock()

    entry = MagicMock()
    entry.entry_id = "test_entry"
    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []

    def fake_add(entities, **kw):
        added.extend(entities)

    with patch("panja_bridge.number.lookup_zones", return_value=None):
        await async_setup_entry(hass, entry, fake_add)

        callback = coord.async_register_discovery.call_args[0][0]
        callback({
            "device_type": DEVICE_TYPE_RL8,
            "subnet": 1,
            "node_id": 1,
        })

    assert len(added) == 0
