"""Tests for PanjaGarageDoor (cover platform)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest

from panja_bridge.cover import PanjaGarageDoor
from panja_bridge.const import (
    DEVICE_TYPE_IN7,
    DEVICE_TYPE_RL8,
    IN7_FUNCTION_CONTACT_STATE,
    MSG_TYPE_EVENT,
    RL_FUNCTION_SET_STATE,
)
from panja_bridge.relay_state import with_channel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_coordinator(send_calls: list | None = None,
                     relay_bits: int = 0) -> MagicMock:
    """Return a mock coordinator that records the commands it is given.

    *relay_bits* is the card's current relay bit-field.  The fake
    ``async_write_relay_channel`` performs the real read-modify-write --
    the actual ``with_channel`` over whatever ``relay_bits`` answers -- so
    these tests still assert the bit-field byte that reaches the wire.  The
    locking around that sequence belongs to the coordinator and is tested
    in ``test_coordinator.py``.
    """
    coord = MagicMock()
    coord.relay_bits = MagicMock(return_value=relay_bits)
    _calls = send_calls if send_calls is not None else []
    coord.async_register = MagicMock()
    coord.async_unregister = MagicMock()
    coord.async_request_relay_state = AsyncMock()

    async def _send(device_type, node_id, function_code, data):
        _calls.append((device_type, node_id, function_code, data))

    coord.async_send_command = AsyncMock(side_effect=_send)

    async def _write(device_type, node_id, channel, on):
        field = with_channel(
            coord.relay_bits(device_type, node_id), channel, on
        )
        _calls.append((device_type, node_id, RL_FUNCTION_SET_STATE, [field]))
        return field

    coord.async_write_relay_channel = AsyncMock(side_effect=_write)
    return coord


def make_garage_door(
    coord=None,
    in7_subnet: int = 1,
    in7_node: int = 56,
    contact_idx: int = 0,
    rl8_subnet: int = 1,
    rl8_node: int = 136,
    relay_channel: int = 1,
    name: str = "Garage Door 1",
    send_calls: list | None = None,
) -> PanjaGarageDoor:
    """Construct a PanjaGarageDoor entity for testing."""
    if coord is None:
        coord = make_coordinator(send_calls)
    return PanjaGarageDoor(
        coordinator=coord,
        in7_subnet=in7_subnet,
        in7_node=in7_node,
        contact_idx=contact_idx,
        rl8_subnet=rl8_subnet,
        rl8_node=rl8_node,
        relay_channel=relay_channel,
        name=name,
    )


def in7_contact_event(
    contact_mask: int,
    node_id: int = 56,
) -> dict:
    """Build a kContactState event dict for IN7."""
    return {
        "type":        MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IN7,
        "node_id":     node_id,
        "function":    IN7_FUNCTION_CONTACT_STATE,
        "data":        [contact_mask],
    }


# ---------------------------------------------------------------------------
# Registration / unregistration
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_garage_door_registers_on_add():
    """Entity should register with coordinator on async_added_to_hass."""
    coord = make_coordinator()
    door = make_garage_door(coord=coord, in7_node=56, contact_idx=0)
    door.hass = MagicMock()

    await door.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_IN7, 56, door._handle_contact_event
    )


@pytest.mark.asyncio
async def test_garage_door_unregisters_on_remove():
    """Entity should unregister from coordinator on async_will_remove_from_hass."""
    coord = make_coordinator()
    door = make_garage_door(coord=coord, in7_node=56, contact_idx=0)
    door.hass = MagicMock()

    await door.async_added_to_hass()
    await door.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_IN7, 56, door._handle_contact_event
    )


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------

def test_initial_state_unavailable():
    """Entity should start unavailable before any contact event."""
    door = make_garage_door()
    assert door.is_closed is None
    assert door.available is False


# ---------------------------------------------------------------------------
# Contact state events → is_closed
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_contact_closed_when_bit_set():
    """Door is closed when its contact bit is set in the bitmask."""
    door = make_garage_door(contact_idx=0)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    door._handle_contact_event(in7_contact_event(contact_mask=0x01))  # bit 0 set

    assert door.is_closed is True
    assert door.available is True


@pytest.mark.asyncio
async def test_contact_open_when_bit_clear():
    """Door is open when its contact bit is clear in the bitmask."""
    door = make_garage_door(contact_idx=0)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    door._handle_contact_event(in7_contact_event(contact_mask=0x00))

    assert door.is_closed is False
    assert door.available is True


@pytest.mark.asyncio
async def test_contact_idx_1_door_2_closed():
    """Door 2 (contact_idx=1) tracks bit 1 of the bitmask."""
    door = make_garage_door(contact_idx=1)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    door._handle_contact_event(in7_contact_event(contact_mask=0x02))  # bit 1

    assert door.is_closed is True


@pytest.mark.asyncio
async def test_contact_idx_2_door_3_closed():
    """Door 3 (contact_idx=2) tracks bit 2 of the bitmask."""
    door = make_garage_door(contact_idx=2)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    door._handle_contact_event(in7_contact_event(contact_mask=0x04))  # bit 2

    assert door.is_closed is True


@pytest.mark.asyncio
async def test_contact_idx_2_unaffected_by_bit0():
    """Door 3 should not report closed when only bits 0-1 are set."""
    door = make_garage_door(contact_idx=2)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    door._handle_contact_event(in7_contact_event(contact_mask=0x03))  # bits 0+1 only

    assert door.is_closed is False


@pytest.mark.asyncio
async def test_wrong_function_code_ignored():
    """Events with a non-kContactState function code must be ignored."""
    door = make_garage_door(contact_idx=0)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    event = in7_contact_event(contact_mask=0xFF)
    event["function"] = 0x01  # wrong function

    door._handle_contact_event(event)

    assert door.is_closed is None
    assert door.available is False


@pytest.mark.asyncio
async def test_non_event_type_ignored():
    """Non-event messages must be ignored."""
    door = make_garage_door(contact_idx=0)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    event = in7_contact_event(contact_mask=0xFF)
    event["type"] = "command"

    door._handle_contact_event(event)

    assert door.is_closed is None
    assert door.available is False


@pytest.mark.asyncio
async def test_empty_payload_ignored():
    """Events with empty data payload must not change state."""
    door = make_garage_door(contact_idx=0)
    door.hass = MagicMock()
    door.async_write_ha_state = MagicMock()
    await door.async_added_to_hass()

    event = in7_contact_event(contact_mask=0x00)
    event["data"] = []

    door._handle_contact_event(event)

    assert door.available is False


# ---------------------------------------------------------------------------
# open_cover / close_cover relay pulse
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_open_cover_sends_relay_pulse():
    """open_cover sends RL8 ON then OFF after 500 ms."""
    calls: list = []
    coord = make_coordinator(calls)
    door = make_garage_door(
        coord=coord,
        rl8_node=136,
        relay_channel=1,
        send_calls=calls,
    )
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await door.async_open_cover()

    assert len(calls) == 2, "Expected exactly 2 send_command calls (ON + OFF)"
    on_call = calls[0]
    off_call = calls[1]

    # Set Relays takes ONE absolute bit-field byte: channel 1 is bit 0.
    assert on_call == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x01])
    assert off_call == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x00])
    mock_sleep.assert_awaited_once_with(0.5)


@pytest.mark.asyncio
async def test_close_cover_sends_relay_pulse():
    """close_cover sends the same RL8 ON then OFF pulse (toggle mechanism)."""
    calls: list = []
    coord = make_coordinator(calls)
    door = make_garage_door(
        coord=coord,
        rl8_node=136,
        relay_channel=2,
        send_calls=calls,
    )
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await door.async_close_cover()

    assert len(calls) == 2
    on_call = calls[0]
    off_call = calls[1]

    assert on_call == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x02])
    assert off_call == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x00])
    mock_sleep.assert_awaited_once_with(0.5)


@pytest.mark.asyncio
async def test_relay_channel_3_pulse():
    """Door 3 uses relay_channel=3; verify channel index in relay command."""
    calls: list = []
    coord = make_coordinator(calls)
    door = make_garage_door(
        coord=coord,
        rl8_node=136,
        relay_channel=3,
        contact_idx=2,
        name="Garage Door 3",
        send_calls=calls,
    )
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock):
        await door.async_open_cover()

    # Channel 3 is bit 2 (0x04).  The old payload [3, ...] read as bit-field
    # 0x03 on the wire, which pulsed relays 1 and 2 and never touched 3.
    assert calls[0] == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x04])
    assert calls[1] == (DEVICE_TYPE_RL8, 136, RL_FUNCTION_SET_STATE, [0x00])


# ---------------------------------------------------------------------------
# Unique ID, name, device_class
# ---------------------------------------------------------------------------

def test_unique_id_encodes_all_parameters():
    """Unique ID must embed all identifying parameters."""
    door = make_garage_door(
        in7_subnet=1, in7_node=56, contact_idx=0,
        rl8_subnet=1, rl8_node=136, relay_channel=1,
    )
    uid = door.unique_id
    assert "cover" in uid
    assert "in7" in uid
    assert "s1" in uid
    assert "n56" in uid
    assert "contact0" in uid


def test_entity_name():
    """Entity name should match the display name."""
    door = make_garage_door(name="Garage Door 2")
    assert door.name == "Garage Door 2"


def test_device_class_garage():
    """Cover entity must have device_class=garage."""
    from homeassistant.components.cover import CoverDeviceClass
    door = make_garage_door()
    assert door.device_class == CoverDeviceClass.GARAGE


# ---------------------------------------------------------------------------
# async_setup_entry — IN7 announce triggers entity creation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_setup_entry_creates_garage_door_entities():
    """async_setup_entry creates PanjaGarageDoor entities when an IN7 announces.

    The address used is the bundled example installation's: subnet 1, node 56.
    """
    from homeassistant.const import Platform
    from panja_bridge.cover import async_setup_entry
    from panja_bridge.device_names import lookup_contacts, lookup_channels

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"
    entry.options = {}

    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    hass.data = {"panja_bridge": {"test": coord}}

    added_entities: list = []

    def _add(entities, **kwargs):
        added_entities.extend(entities)

    async_add_entities = MagicMock(side_effect=_add)

    await async_setup_entry(hass, entry, async_add_entities)

    # Get the registered discovery callback
    assert coord.async_register_discovery.call_count == 1
    discovery_cb = coord.async_register_discovery.call_args[0][0]

    # Simulate IN7 announce for subnet=1, node=56
    announce_msg = {
        "type": "announce",
        "device_type": DEVICE_TYPE_IN7,
        "subnet": 1,
        "node_id": 56,
    }
    discovery_cb(announce_msg)

    assert len(added_entities) > 0, "Expected garage door entities to be created"
    names = [e.name for e in added_entities]
    assert "Garage Door 1" in names
    assert "Garage Door 2" in names
    assert "Garage Door 3" in names


@pytest.mark.asyncio
async def test_setup_entry_non_garage_door_contacts_not_created():
    """async_setup_entry should only create cover entities for garage_door device_class contacts."""
    from panja_bridge.cover import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"
    entry.options = {}

    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    hass.data = {"panja_bridge": {"test": coord}}

    added_entities: list = []

    def _add(entities, **kwargs):
        added_entities.extend(entities)

    async_add_entities = MagicMock(side_effect=_add)

    await async_setup_entry(hass, entry, async_add_entities)
    discovery_cb = coord.async_register_discovery.call_args[0][0]

    # Simulate IN7 announce
    discovery_cb({
        "type": "announce",
        "device_type": DEVICE_TYPE_IN7,
        "subnet": 1,
        "node_id": 56,
    })

    # Only garage_door device_class contacts should become cover entities
    names = [e.name for e in added_entities]
    # Gas fireplace contacts should NOT be in cover entities
    assert "Living Room Gas Fireplace" not in names
    assert "Family Room Gas Fireplace" not in names


@pytest.mark.asyncio
async def test_setup_entry_non_in7_announce_ignored():
    """async_setup_entry should not create entities for non-IN7 device announces."""
    from panja_bridge.cover import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"
    entry.options = {}

    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    hass.data = {"panja_bridge": {"test": coord}}

    added_entities: list = []

    def _add(entities, **kwargs):
        added_entities.extend(entities)

    async_add_entities = MagicMock(side_effect=_add)

    await async_setup_entry(hass, entry, async_add_entities)
    discovery_cb = coord.async_register_discovery.call_args[0][0]

    # Simulate non-IN7 announce (e.g. RL8)
    discovery_cb({
        "type": "announce",
        "device_type": DEVICE_TYPE_RL8,
        "subnet": 1,
        "node_id": 136,
    })

    assert len(added_entities) == 0, "RL8 announce must not create cover entities"


@pytest.mark.asyncio
async def test_setup_entry_duplicate_announce_ignored():
    """Second announce for the same IN7 must not add duplicate entities."""
    from panja_bridge.cover import async_setup_entry

    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test"
    entry.options = {}

    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    hass.data = {"panja_bridge": {"test": coord}}

    added_entities: list = []

    def _add(entities, **kwargs):
        added_entities.extend(entities)

    async_add_entities = MagicMock(side_effect=_add)

    await async_setup_entry(hass, entry, async_add_entities)
    discovery_cb = coord.async_register_discovery.call_args[0][0]

    announce_msg = {
        "type": "announce",
        "device_type": DEVICE_TYPE_IN7,
        "subnet": 1,
        "node_id": 56,
    }

    discovery_cb(announce_msg)
    first_count = len(added_entities)

    discovery_cb(announce_msg)  # second time — should be ignored

    assert len(added_entities) == first_count, "Duplicate announce must not add more entities"

# ---------------------------------------------------------------------------
# A pulse must not disturb the rest of the card
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pulsing_a_door_leaves_the_cards_other_relays_alone():
    """Set Relays is absolute, so a pulse is read-modify-write.

    On a real card the eight relays can carry unrelated loads: three garage
    doors on 1-3 and gas fireplace valves on 4-6.  Writing a bare channel bit
    would switch the fireplaces off as a side effect of opening a door.
    """
    calls: list = []
    # Channels 4, 5 and 6 are already energised (0x38).
    coord = make_coordinator(calls, relay_bits=0x38)
    door = make_garage_door(coord=coord, relay_channel=1)
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock):
        await door.async_open_cover()

    on_field = calls[0][3][0]
    off_field = calls[1][3][0]

    assert on_field == 0x39, "door 1 energised on top of the existing field"
    assert off_field == 0x38, "released back to exactly what was there"
    for channel_bit in (0x08, 0x10, 0x20):
        assert on_field & channel_bit, "other load switched off during the pulse"
        assert off_field & channel_bit, "other load switched off after the pulse"


@pytest.mark.asyncio
async def test_a_higher_channel_addresses_its_own_relay_only():
    """Channel 3 is bit 2.  The old payload [3, state] read as 0x03 instead,
    pulsing relays 1 and 2 -- two other doors -- and never relay 3."""
    calls: list = []
    door = make_garage_door(coord=make_coordinator(calls), relay_channel=3)
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock):
        await door.async_open_cover()

    assert calls[0][3] == [0x04]
    assert calls[0][3] != [0x03]


@pytest.mark.asyncio
async def test_garage_door_asks_the_relay_card_for_its_field_on_add():
    """A cover-only card is never otherwise asked for its bit-field.

    A cover registers for IN7 contact events, not RL8 ones, so on a card
    with no switch entity nothing would ever report the field the pulse is
    built from -- and the first press would compute its payload from 0 and
    clear every other relay on the card.
    """
    calls: list = []
    coord = make_coordinator(calls)
    door = make_garage_door(coord=coord, rl8_node=9, relay_channel=1)
    door.hass = MagicMock()

    await door.async_added_to_hass()

    coord.async_request_relay_state.assert_awaited_once_with(
        DEVICE_TYPE_RL8, 9
    )
    assert calls == [], "the query is the coordinator's to send, once per card"


@pytest.mark.asyncio
async def test_release_is_built_from_the_field_as_it_stands():
    """The release must not revert a change made during the pulse.

    The relay is held for half a second.  If another controller switches a
    different load on the card in that window, releasing from the pre-pulse
    snapshot would undo it -- the same "disturbs another load" failure the
    read-modify-write exists to prevent, just moved into a race window.
    """
    calls: list = []
    coord = make_coordinator(calls, relay_bits=0x38)  # relays 4, 5, 6 on
    # Relay 7 is energised by something else while the door relay is held,
    # so the field read for the release differs from the one read to press.
    coord.relay_bits = MagicMock(side_effect=[0x38, 0x78])
    door = make_garage_door(coord=coord, rl8_node=9, relay_channel=1)
    door.hass = MagicMock()

    with patch("panja_bridge.cover.asyncio.sleep", new_callable=AsyncMock):
        await door.async_open_cover()

    assert calls[0][3] == [0x39], "pulse built on the field at press time"
    assert calls[1][3] == [0x78], "release keeps the mid-pulse change"
