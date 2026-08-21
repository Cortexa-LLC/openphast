"""Tests for PanjaAudioZone (media_player platform).

The platform creates one :class:`PanjaAudioZone` entity per output zone of an
AS8 or AS16 audio switcher.  This mirrors the IN7 binary_sensor pattern.

Key behaviours under test
--------------------------
* Zone filtering — only events with ``data[0] == zone_index`` are processed.
* Commands — zone_index is always the first element of the data payload.
* async_setup_entry — creates the correct number of entities from lookup_zones().

SETTINGS payload layout (FunctionAsSettings, 12 bytes):
  [0] zone, [1] input_L, [2] input_R, [3] volume, [4] balance,
  [5] ch_vol_L, [6] ch_vol_R, [7] bass, [8] treble, [9] loudness,
  [10] mute_L, [11] mute_R
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from panja_bridge.media_player import PanjaAudioZone
from panja_bridge.const import (
    AS_FUNCTION_GET_SETTINGS,
    AS_FUNCTION_SET_MUTE,
    AS_FUNCTION_SET_VOLUME,
    AS_FUNCTION_SETTINGS,
    AS_FUNCTION_SWITCH_CHANNEL,
    AS_SETTINGS_MIN_LEN,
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


def make_zone(
    coord,
    device_type=DEVICE_TYPE_AS8,
    node_id=1,
    zone_index=3,
    zone_name="Grill Room",
) -> PanjaAudioZone:
    """Create a :class:`PanjaAudioZone` with sensible defaults."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    return PanjaAudioZone(coord, entry, device_type, subnet=1, node_id=node_id,
                          zone_index=zone_index, zone_name=zone_name)


def _settings_event(
    zone_index: int,
    source_idx: int = 2,
    volume: int = 50,       # 0..100
    balance: int = 50,      # 0..100, 50=centre
    bass: int = 50,         # 0..100, 50=flat
    treble: int = 50,       # 0..100, 50=flat
    loudness: int = 0,      # 0=off, 1=on
    muted: int = 0,         # 0=unmuted, >0=muted
) -> dict:
    """Return a well-formed AS_FUNCTION_SETTINGS event (12-byte FunctionAsSettings).

    Data layout:
      [0]  OutputChannel   = zone_index
      [1]  InputChannel[0] = source_idx (left input)
      [2]  InputChannel[1] = source_idx (right input, same for stereo)
      [3]  Volume          = volume (0..100)
      [4]  Balance         = balance (0..100)
      [5]  ChannelVolume[0]= volume (left, same as master)
      [6]  ChannelVolume[1]= volume (right, same as master)
      [7]  Bass            = bass (0..100)
      [8]  Treble          = treble (0..100)
      [9]  Loudness        = loudness (0/1)
      [10] Mute[0]         = muted (0/1)
      [11] Mute[1]         = muted (0/1)
    """
    return {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [
            zone_index,    # [0]  OutputChannel
            source_idx,    # [1]  InputChannel[0] (left = source)
            source_idx,    # [2]  InputChannel[1] (right, stereo = same)
            volume,        # [3]  Volume 0..100
            balance,       # [4]  Balance 0..100
            volume,        # [5]  ChannelVolume[0]
            volume,        # [6]  ChannelVolume[1]
            bass,          # [7]  Bass 0..100
            treble,        # [8]  Treble 0..100
            loudness,      # [9]  Loudness 0/1
            muted,         # [10] Mute[0] (left)
            muted,         # [11] Mute[1] (right)
        ],
    }


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_zone_registers_and_requests_settings_on_add():
    """async_added_to_hass must register the listener and request zone settings."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=3)
    zone.hass = MagicMock()

    await zone.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, zone._handle_event
    )
    # GET_SETTINGS must carry the zone index.
    assert sends == [(DEVICE_TYPE_AS8, 1, AS_FUNCTION_GET_SETTINGS, [3])]


@pytest.mark.asyncio
async def test_zone_unregisters_on_remove():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=3)

    await zone.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_AS8, 1, zone._handle_event
    )


# ---------------------------------------------------------------------------
# Entity metadata
# ---------------------------------------------------------------------------

def test_zone_name_from_constructor():
    """The entity name must match the zone_name passed to the constructor."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_name="Grill Room")
    assert zone.name == "Grill Room"


def test_zone_unique_id_includes_zone_index():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, device_type=DEVICE_TYPE_AS16, zone_index=5, zone_name="Bonus")
    assert "5" in zone.unique_id
    assert "as16" in zone.unique_id


def test_as16_zone_device_info_model():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, device_type=DEVICE_TYPE_AS16)
    assert zone.device_info["model"] == "AS16"


def test_as8_zone_device_info_model():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, device_type=DEVICE_TYPE_AS8)
    assert zone.device_info["model"] == "AS8"


# ---------------------------------------------------------------------------
# Event handling — zone filtering (the critical new behaviour)
# ---------------------------------------------------------------------------

def test_zone_handles_matching_zone_event():
    """Events where data[0] == zone_index must update state."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=3)
    zone.async_write_ha_state = MagicMock()

    # Populate a source list so source resolution works.
    zone._source_list = ["Radio", "TV", "CD", "Aux"]

    zone._handle_event(_settings_event(zone_index=3, source_idx=2, volume=50, muted=0))

    assert zone.source == "CD"
    assert abs(zone.volume_level - 0.50) < 0.01   # 50/100 = 0.50
    assert zone.is_volume_muted is False
    zone.async_write_ha_state.assert_called_once()


def test_zone_ignores_different_zone_event():
    """Events where data[0] != zone_index must be silently dropped."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=3)
    zone.async_write_ha_state = MagicMock()

    # This event is for zone 5, not zone 3.
    zone._handle_event(_settings_event(zone_index=5, source_idx=1, volume=80, muted=0))

    zone.async_write_ha_state.assert_not_called()


def test_zone_ignores_zone_0_event_when_index_is_3():
    """Zone index 3 must not process a zone 0 event."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=3)
    zone.async_write_ha_state = MagicMock()

    zone._handle_event(_settings_event(zone_index=0))

    zone.async_write_ha_state.assert_not_called()


def test_zone_handles_muted_event():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=1)
    zone.async_write_ha_state = MagicMock()

    zone._handle_event(_settings_event(zone_index=1, source_idx=0, volume=50, muted=1))

    assert zone.is_volume_muted is True


def test_zone_ignores_short_data():
    """Events with fewer than AS_SETTINGS_MIN_LEN data bytes must be ignored."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=1)
    zone.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SETTINGS,
        "data": [1, 2],  # only 2 bytes — need at least 12
    }
    zone._handle_event(msg)

    zone.async_write_ha_state.assert_not_called()


def test_zone_ignores_wrong_function():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=1)
    zone.async_write_ha_state = MagicMock()

    msg = {
        "type": MSG_TYPE_EVENT,
        "function": AS_FUNCTION_SWITCH_CHANNEL,  # not SETTINGS
        "data": _settings_event(1)["data"],
    }
    zone._handle_event(msg)

    zone.async_write_ha_state.assert_not_called()


def test_zone_eq_state_populated_from_settings_event():
    """EQ properties must reflect the values in the SETTINGS event."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=2)
    zone.async_write_ha_state = MagicMock()

    zone._handle_event(_settings_event(
        zone_index=2,
        balance=30, bass=70, treble=60, loudness=1,
    ))

    assert zone.eq_balance == 30
    assert zone.eq_bass == 70
    assert zone.eq_treble == 60
    assert zone.eq_loudness is True


# ---------------------------------------------------------------------------
# Commands — zone_index in data[0]
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_select_source_sends_zone_index():
    """select_source must include zone_index as data[0]."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=5)
    zone._source_list = ["Radio", "TV", "CD"]

    await zone.async_select_source("TV")

    assert sends == [(DEVICE_TYPE_AS8, 1, AS_FUNCTION_SWITCH_CHANNEL, [5, 1])]


@pytest.mark.asyncio
async def test_select_source_unknown_does_not_send():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=5)
    zone._source_list = ["Radio", "TV"]

    await zone.async_select_source("NonExistent")

    assert sends == []


@pytest.mark.asyncio
async def test_set_volume_sends_zone_index():
    """set_volume_level must include zone_index as data[0] and scale 0.0–1.0 to 0–100."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=7)

    await zone.async_set_volume_level(0.5)

    assert len(sends) == 1
    dt, nid, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_VOLUME
    assert data[0] == 7        # zone_index
    assert data[1] == 50       # round(0.5 * 100) = 50


@pytest.mark.asyncio
async def test_set_volume_full():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=2)

    await zone.async_set_volume_level(1.0)

    _, _, _, data = sends[0]
    assert data[0] == 2
    assert data[1] == 100


@pytest.mark.asyncio
async def test_set_volume_zero():
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=2)

    await zone.async_set_volume_level(0.0)

    _, _, _, data = sends[0]
    assert data[0] == 2
    assert data[1] == 0


@pytest.mark.asyncio
async def test_mute_sends_mute_command_with_zone_index():
    """Muting must send AS_FUNCTION_SET_MUTE with mute level 100."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=4)

    await zone.async_mute_volume(True)

    assert len(sends) == 1
    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_MUTE
    assert data[0] == 4    # zone_index
    assert data[1] == 100  # mute value


@pytest.mark.asyncio
async def test_unmute_sends_mute_command_with_zero():
    """Unmuting must send AS_FUNCTION_SET_MUTE with mute level 0."""
    sends = []
    coord = make_coordinator(sends)
    zone = make_zone(coord, zone_index=4)

    await zone.async_mute_volume(False)

    assert len(sends) == 1
    _, _, fn, data = sends[0]
    assert fn == AS_FUNCTION_SET_MUTE
    assert data[0] == 4  # zone_index
    assert data[1] == 0  # unmute


# ---------------------------------------------------------------------------
# async_setup_entry — one entity per zone from lookup_zones()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_setup_entry_creates_one_entity_per_zone_from_cache():
    """When lookup_zones returns N zones, N PanjaAudioZone entities are created."""
    from panja_bridge.media_player import async_setup_entry

    fake_zones = [
        {"index": 1, "name": "Grill Room", "room": "Outdoor"},
        {"index": 2, "name": "Family Room", "room": "Main"},
        {"index": 3, "name": "Kitchen", "room": "Main"},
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

    with patch(
        "panja_bridge.media_player.lookup_zones", return_value=fake_zones
    ):
        await async_setup_entry(hass, entry, fake_add)

        # Invoke the discovery callback manually (the coordinator stores it)
        callback = coord.async_register_discovery.call_args[0][0]
        callback({
            "device_type": DEVICE_TYPE_AS8,
            "subnet": 1,
            "node_id": 1,
        })

    assert len(added) == 3
    names = [e.name for e in added]
    assert "Grill Room" in names
    assert "Family Room" in names
    assert "Kitchen" in names


@pytest.mark.asyncio
async def test_setup_entry_uses_generic_names_when_no_cache():
    """When lookup_zones returns None, fall back to 'Zone N' names for AS8."""
    from panja_bridge.media_player import async_setup_entry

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

    with patch(
        "panja_bridge.media_player.lookup_zones", return_value=None
    ):
        await async_setup_entry(hass, entry, fake_add)

        callback = coord.async_register_discovery.call_args[0][0]
        callback({
            "device_type": DEVICE_TYPE_AS8,
            "subnet": 1,
            "node_id": 1,
        })

    assert len(added) == 8
    assert added[0].name == "Zone 1"
    assert added[7].name == "Zone 8"
