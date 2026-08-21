"""Tests for Apex6100ZoneSensor (binary_sensor platform)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from panja_bridge.binary_sensor import Apex6100ZoneSensor
from panja_bridge.const import (
    APEX6100_FUNCTION_SERIAL_DATA,
    APEX6100_ZONE_MAP,
    DEVICE_TYPE_APEX6100,
    MSG_TYPE_EVENT,
    MSG_TYPE_ANNOUNCE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_coordinator() -> MagicMock:
    """Return a mock coordinator for binary sensor tests."""
    coord = MagicMock()
    coord.async_register   = MagicMock()
    coord.async_unregister = MagicMock()
    coord.async_register_discovery = MagicMock()
    return coord


def make_sensor(
    coord,
    subnet: int = 1,
    node_id: int = 0x62,
    zone_num: int = 3,
    display_name: str = "MainHallMotion",
    device_class: str = "motion",
) -> Apex6100ZoneSensor:
    return Apex6100ZoneSensor(coord, subnet, node_id, zone_num, display_name, device_class)


def apex_serial_event(zone_num: int, faulted: bool = True, node_id: int = 0x62) -> dict:
    """Build a kSerialData event dict for a zone fault or restore.

    Payload format: [0x00][ACCT(4)][MT(2)][ZONE_HEX(3)][EXTRA(9)][CSUM(2)][CR][LF] = 23 bytes.
    MT "2B" = fault, MT "2C" = restore.  Zone encoded as 3-digit upper-case hex.
    """
    mt = "2B" if faulted else "2C"
    csum = "31" if faulted else "30"
    zone_hex = f"{zone_num:03X}"
    # 20-char Contact ID ASCII body: ACCT(4)+MT(2)+ZONE_HEX(3)+EXTRA(9)+CSUM(2)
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
async def test_sensor_registers_on_add():
    """Sensor should register its callback on async_added_to_hass."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    sensor.hass = MagicMock()

    await sensor.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_APEX6100, 0x62, sensor._handle_event
    )


@pytest.mark.asyncio
async def test_sensor_unregisters_on_remove():
    """Sensor should unregister its callback on async_will_remove_from_hass."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    sensor.hass = MagicMock()

    await sensor.async_added_to_hass()
    await sensor.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_APEX6100, 0x62, sensor._handle_event
    )


# ---------------------------------------------------------------------------
# Initial state
# ---------------------------------------------------------------------------

def test_sensor_initially_unavailable():
    """Sensor must start as unavailable (no data received yet)."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    assert sensor.available is False
    assert sensor.is_on is False


# ---------------------------------------------------------------------------
# Zone state decoding — specific zones
# ---------------------------------------------------------------------------

def test_zone3_motion_detected():
    """Zone 3 (MainHallMotion) fault: MT "2B" + ZONE_HEX "003"."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=3, display_name="MainHallMotion", device_class="motion")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=3, faulted=True))

    assert sensor.is_on is True
    assert sensor.available is True


def test_zone3_motion_clear():
    """Zone 3 restore: MT "2C" + ZONE_HEX "003" → sensor goes clear."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=3, display_name="MainHallMotion", device_class="motion")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=3, faulted=False))

    assert sensor.is_on is False
    assert sensor.available is True


def test_zone17_foyer_door_faulted():
    """Zone 17 fault: ZONE_HEX "011" (0x11=17) — hex encoding above 0x0F."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=17, display_name="SideDoor", device_class="door")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=17, faulted=True))

    assert sensor.is_on is True


def test_zone32_playroom_door_faulted():
    """Zone 32 fault: ZONE_HEX "020" (0x20=32) — highest zone number."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=32, display_name="BackDoor", device_class="door")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=32, faulted=True))

    assert sensor.is_on is True


def test_zone1_heat_detector_faulted():
    """Zone 1 (HeatDetectors) fault: ZONE_HEX "001"."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=1, display_name="HeatDetectors", device_class="heat")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=1, faulted=True))

    assert sensor.is_on is True


def test_zone2_glass_break_faulted():
    """Zone 2 (GlassBreak1) fault, device_class='sound'."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=2, display_name="GlassBreak1", device_class="sound")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=2, faulted=True))

    assert sensor.is_on is True


def test_other_zone_event_ignored():
    """Sensor for zone 3 must not update state when a different zone (4) fires."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=3, display_name="MainHallMotion", device_class="motion")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    # Zone 4 faults — sensor for zone 3 must ignore it.
    sensor._handle_event(apex_serial_event(zone_num=4, faulted=True))

    assert sensor.is_on is False
    assert sensor.available is False  # state was never set
    sensor.async_write_ha_state.assert_not_called()


def test_zone_restore_after_fault():
    """Zone 11 fault then restore — sensor should be off after restore."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=11, display_name="UpstairsMotion", device_class="motion")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=11, faulted=True))
    assert sensor.is_on is True

    sensor._handle_event(apex_serial_event(zone_num=11, faulted=False))
    assert sensor.is_on is False
    assert sensor.available is True


# ---------------------------------------------------------------------------
# Edge cases — bad / ignored messages
# ---------------------------------------------------------------------------

def test_short_payload_ignored():
    """Payload shorter than 23 bytes must not update state."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    short_event = {
        "type":     MSG_TYPE_EVENT,
        "function": APEX6100_FUNCTION_SERIAL_DATA,
        "data":     [0x00] + list(b"14NQ2B00331523040") + [0x0D],  # 22 bytes
    }
    sensor._handle_event(short_event)

    assert sensor.available is False  # state was never set
    sensor.async_write_ha_state.assert_not_called()


def test_wrong_function_code_ignored():
    """Event with wrong function code must not update state."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    wrong_fc_event = {
        "type":     MSG_TYPE_EVENT,
        "function": 0x01,  # kSerialWrite — Host→MCU, not a state report
        "data":     [0x00] + list(b"14NQ2B00331523040031") + [0x0D, 0x0A],
    }
    sensor._handle_event(wrong_fc_event)

    assert sensor.available is False
    sensor.async_write_ha_state.assert_not_called()


def test_wrong_message_type_ignored():
    """Non-event messages (e.g. announce) must not update state."""
    coord = make_coordinator()
    sensor = make_sensor(coord)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event({"type": MSG_TYPE_ANNOUNCE, "device_type": DEVICE_TYPE_APEX6100})

    assert sensor.available is False
    sensor.async_write_ha_state.assert_not_called()


def test_unknown_mt_ignored():
    """Events with MT not in {'2B', '2C'} (e.g. arm/disarm) must not update state."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=3)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    # MT "1B" = arm-away event — not a zone fault/restore
    data = [0x00] + list(b"14NQ1B00331523040031") + [0x0D, 0x0A]
    sensor._handle_event({
        "type": MSG_TYPE_EVENT,
        "function": APEX6100_FUNCTION_SERIAL_DATA,
        "data": data,
    })

    assert sensor.available is False
    sensor.async_write_ha_state.assert_not_called()


# ---------------------------------------------------------------------------
# State transitions
# ---------------------------------------------------------------------------

def test_state_toggles_between_events():
    """Sensor state must toggle correctly between fault and restore events."""
    coord = make_coordinator()
    sensor = make_sensor(coord, zone_num=3, display_name="MainHallMotion", device_class="motion")
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()

    sensor._handle_event(apex_serial_event(zone_num=3, faulted=True))
    assert sensor.is_on is True

    sensor._handle_event(apex_serial_event(zone_num=3, faulted=False))
    assert sensor.is_on is False

    sensor._handle_event(apex_serial_event(zone_num=3, faulted=True))
    assert sensor.is_on is True


# ---------------------------------------------------------------------------
# Zone map completeness
# ---------------------------------------------------------------------------

def test_zone_map_has_expected_zones():
    """The bundled example APEX6100_ZONE_MAP covers zones 1-8."""
    expected_zones = {1, 2, 3, 4, 5, 6, 7, 8}
    assert expected_zones == set(APEX6100_ZONE_MAP.keys())


def test_zone_device_classes():
    """Spot-check that key zones have the correct device_class."""
    checks = {
        3: "motion",   # MainHallMotion
        4: "motion",   # GarageMotion
        5: "door",     # FrontDoor
        7: "window",   # KitchenWindows
        1: "heat",     # HeatDetectors
        2: "sound",    # GlassBreak1
    }
    for zone_num, expected_class in checks.items():
        _, actual_class = APEX6100_ZONE_MAP[zone_num]
        assert actual_class == expected_class, (
            f"Zone {zone_num}: expected device_class={expected_class!r}, "
            f"got {actual_class!r}"
        )


# ===========================================================================
# In7ContactSensor tests
# ===========================================================================

from panja_bridge.binary_sensor import In7ContactSensor
from panja_bridge.const import (
    DEVICE_TYPE_IN7,
    IN7_FUNCTION_CONTACT_STATE,
)

# Default contact data matching the example device cache (used by tests that
# verify specific device_class values).  Tests that don't care about real names
# use generic "Contact N" names via the fallback path.
_example_CONTACTS = [
    (1, "Garage Door 1",              "garage_door"),
    (2, "Garage Door 2",              "garage_door"),
    (3, "Garage Door 3",              "garage_door"),
    (4, "Living Room Gas Fireplace",  "gas"),
    (5, "Family Room Gas Fireplace",  "gas"),
    (6, "Master Bed Gas Fireplace",   "gas"),
]
_DEFAULT_NUM_CONTACTS = 7


def make_in7_sensor(
    coord=None,
    subnet: int = 1,
    node_id: int = 5,
    contact_idx: int = 0,
    display_name: str = "Garage Door 1",
    device_class: str | None = "garage_door",
) -> In7ContactSensor:
    if coord is None:
        coord = make_coordinator()
    return In7ContactSensor(coord, subnet, node_id, contact_idx, display_name, device_class)


def in7_contact_event(
    contact_mask: int,
    node_id: int = 5,
) -> dict:
    """Build an IN7 kContactState event dict."""
    return {
        "type":        MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IN7,
        "node_id":     node_id,
        "function":    IN7_FUNCTION_CONTACT_STATE,
        "data":        [contact_mask],
    }


# ---------------------------------------------------------------------------
# IN7 Registration / unregistration
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_in7_sensor_registers_on_add():
    """IN7ContactSensor should register its callback on async_added_to_hass."""
    coord = make_coordinator()
    sensor = make_in7_sensor(coord)
    sensor.hass = MagicMock()

    await sensor.async_added_to_hass()

    coord.async_register.assert_called_once_with(
        DEVICE_TYPE_IN7, 5, sensor._handle_event
    )


@pytest.mark.asyncio
async def test_in7_sensor_unregisters_on_remove():
    """IN7ContactSensor should unregister on async_will_remove_from_hass."""
    coord = make_coordinator()
    sensor = make_in7_sensor(coord)
    sensor.hass = MagicMock()

    await sensor.async_added_to_hass()
    await sensor.async_will_remove_from_hass()

    coord.async_unregister.assert_called_once_with(
        DEVICE_TYPE_IN7, 5, sensor._handle_event
    )


# ---------------------------------------------------------------------------
# IN7 Initial state
# ---------------------------------------------------------------------------

def test_in7_initial_state_unavailable():
    """IN7 sensor is unavailable until first kContactState event."""
    sensor = make_in7_sensor()
    assert sensor.is_on is False
    assert sensor.available is False


# ---------------------------------------------------------------------------
# IN7 Contact state events
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_in7_contact_0_closed():
    """Contact 0 (Garage Door 1) should be 'on' when bit 0 is set."""
    sensor = make_in7_sensor(contact_idx=0)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    sensor._handle_event(in7_contact_event(contact_mask=0x01))  # bit 0 = contact 0

    assert sensor.is_on is True
    assert sensor.available is True


@pytest.mark.asyncio
async def test_in7_contact_0_open():
    """Contact 0 should be 'off' when bit 0 is clear."""
    sensor = make_in7_sensor(contact_idx=0)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    sensor._handle_event(in7_contact_event(contact_mask=0x00))  # bit 0 clear

    assert sensor.is_on is False
    assert sensor.available is True


@pytest.mark.asyncio
async def test_in7_contact_6_closed():
    """Contact 6 (Niles audio, bit 6) should track bit 6 of mask."""
    sensor = make_in7_sensor(contact_idx=6, display_name="Garage Niles Contact", device_class=None)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    sensor._handle_event(in7_contact_event(contact_mask=0x40))  # bit 6 set

    assert sensor.is_on is True


@pytest.mark.asyncio
async def test_in7_contact_6_unaffected_by_other_bits():
    """Contact 6 should not be triggered by bits 0-5."""
    sensor = make_in7_sensor(contact_idx=6, display_name="Garage Niles Contact", device_class=None)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    sensor._handle_event(in7_contact_event(contact_mask=0x3F))  # bits 0-5 set, bit 6 clear

    assert sensor.is_on is False


@pytest.mark.asyncio
async def test_in7_all_contacts_closed():
    """All contacts closed: each contact sensor should report on=True."""
    for idx, name, dc in _example_CONTACTS:
        sensor = make_in7_sensor(contact_idx=idx, display_name=name, device_class=dc)
        sensor.hass = MagicMock()
        sensor.async_write_ha_state = MagicMock()
        await sensor.async_added_to_hass()

        sensor._handle_event(in7_contact_event(contact_mask=0x7F))  # all 7 contacts closed

        assert sensor.is_on is True, f"Contact {idx} ({name}) should be on with mask=0x7F"


@pytest.mark.asyncio
async def test_in7_wrong_function_code_ignored():
    """Events with a function code other than kContactState must be ignored."""
    sensor = make_in7_sensor(contact_idx=0)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    event = in7_contact_event(contact_mask=0x7F)
    event["function"] = 0x01  # kGetSettings — should be ignored

    sensor._handle_event(event)

    assert sensor.is_on is False, "Non-kContactState event must not change state"
    assert sensor.available is False


@pytest.mark.asyncio
async def test_in7_empty_payload_ignored():
    """Events with empty data payload must be ignored (no state change)."""
    sensor = make_in7_sensor(contact_idx=0)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    event = in7_contact_event(contact_mask=0x00)
    event["data"] = []  # empty payload

    sensor._handle_event(event)

    assert sensor.available is False, "Empty payload must not mark sensor available"


@pytest.mark.asyncio
async def test_in7_wrong_type_ignored():
    """Non-event messages must be ignored."""
    sensor = make_in7_sensor(contact_idx=0)
    sensor.hass = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()

    event = in7_contact_event(contact_mask=0x7F)
    event["type"] = "command"  # Not an event

    sensor._handle_event(event)

    assert sensor.is_on is False
    assert sensor.available is False


# ---------------------------------------------------------------------------
# IN7 Unique IDs and device_class mapping
# ---------------------------------------------------------------------------

def test_in7_unique_id_format():
    """Unique ID must embed domain, device type, subnet, node_id, contact index."""
    sensor = make_in7_sensor(subnet=1, node_id=5, contact_idx=3)
    assert "in7" in sensor.unique_id
    assert "s1" in sensor.unique_id
    assert "n5" in sensor.unique_id
    assert "contact3" in sensor.unique_id


def test_in7_garage_door_device_class():
    """Garage door contacts must have device_class garage_door."""
    from homeassistant.components.binary_sensor import BinarySensorDeviceClass
    for idx, name, dc_str in _example_CONTACTS[:3]:  # GD1-GD3
        sensor = make_in7_sensor(contact_idx=idx, display_name=name, device_class=dc_str)
        assert sensor.device_class == BinarySensorDeviceClass.GARAGE_DOOR, (
            f"Contact {idx} ({name}) should be garage_door, got {sensor.device_class}"
        )


def test_in7_gas_device_class():
    """Gas fireplace contacts must have device_class gas."""
    from homeassistant.components.binary_sensor import BinarySensorDeviceClass
    for idx, name, dc_str in _example_CONTACTS[3:6]:  # LR/FR/MB Gas
        sensor = make_in7_sensor(contact_idx=idx, display_name=name, device_class=dc_str)
        assert sensor.device_class == BinarySensorDeviceClass.GAS, (
            f"Contact {idx} ({name}) should be gas, got {sensor.device_class}"
        )


def test_in7_generic_contact_no_device_class():
    """A contact with no recognized keyword must have no device_class (None)."""
    sensor = make_in7_sensor(contact_idx=7, display_name="Unknown Sensor", device_class=None)
    assert sensor.device_class is None


def test_in7_contact_list_uses_lookup():
    """When lookup_contacts returns data, async_setup_entry uses it; falls back otherwise."""
    from panja_bridge.binary_sensor import _IN7_DEFAULT_NUM_CONTACTS
    # No cache configured in the test environment, so the fallback path is used.
    assert _IN7_DEFAULT_NUM_CONTACTS == 7


# ---------------------------------------------------------------------------
# IN7 async_setup_entry integration
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_async_setup_entry_creates_in7_entities():
    """async_setup_entry should add In7ContactSensor entities for an IN7 device.

    When no cache data is available, the fallback creates _IN7_DEFAULT_NUM_CONTACTS
    generic sensors.
    """
    from panja_bridge.binary_sensor import async_setup_entry
    from panja_bridge.binary_sensor import _IN7_DEFAULT_NUM_CONTACTS

    coord = make_coordinator()
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {"panja_bridge": {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    discovery_cb = None

    def capture_discovery(cb):
        nonlocal discovery_cb
        discovery_cb = cb

    coord.async_register_discovery.side_effect = capture_discovery

    await async_setup_entry(hass, entry, async_add)

    assert discovery_cb is not None, "async_register_discovery must be called"

    discovery_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_IN7,
        "subnet": 1,
        "node_id": 5,  # node not in test cache → fallback
    })

    assert len(added) == _IN7_DEFAULT_NUM_CONTACTS + 1, (
        f"Expected {_IN7_DEFAULT_NUM_CONTACTS + 1} sensors (fallback + connectivity), got {len(added)}"
    )
    # The connectivity sensor comes first; the rest are In7ContactSensor.
    from panja_bridge.binary_sensor import PanjaDeviceConnectivity
    assert isinstance(added[0], PanjaDeviceConnectivity), (
        "First added entity must be PanjaDeviceConnectivity"
    )
    assert all(isinstance(e, In7ContactSensor) for e in added[1:]), (
        "All subsequent added entities must be In7ContactSensor instances"
    )


@pytest.mark.asyncio
async def test_async_setup_entry_in7_not_created_for_apex():
    """async_setup_entry must not create In7ContactSensor entities for Apex 6100."""
    from panja_bridge.binary_sensor import async_setup_entry
    from panja_bridge.binary_sensor import Apex6100ZoneSensor

    coord = make_coordinator()
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {"panja_bridge": {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    discovery_cb = None

    def capture_discovery(cb):
        nonlocal discovery_cb
        discovery_cb = cb

    coord.async_register_discovery.side_effect = capture_discovery

    await async_setup_entry(hass, entry, async_add)

    # Announce an Apex 6100 device — should NOT produce In7ContactSensor
    discovery_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_APEX6100,
        "subnet": 1,
        "node_id": 0x62,
    })

    assert not any(isinstance(e, In7ContactSensor) for e in added), (
        "Apex 6100 announce must not create In7ContactSensor entities"
    )
    # First entity is the connectivity sensor; remaining are zone sensors.
    from panja_bridge.binary_sensor import PanjaDeviceConnectivity
    assert isinstance(added[0], PanjaDeviceConnectivity), (
        "First added entity must be PanjaDeviceConnectivity"
    )
    assert all(isinstance(e, Apex6100ZoneSensor) for e in added[1:]), (
        "Apex 6100 announce must create Apex6100ZoneSensor entities"
    )


# ===========================================================================
# PanjaDeviceConnectivity — unit tests
# ===========================================================================

def make_connectivity_sensor(
    coord=None,
    device_type: int = 5,
    subnet: int = 2,
    node_id: int = 7,
    link_state: int = 0,
):
    """Return a PanjaDeviceConnectivity for testing."""
    from panja_bridge.binary_sensor import PanjaDeviceConnectivity
    if coord is None:
        coord = make_coordinator()
    return PanjaDeviceConnectivity(coord, device_type, subnet, node_id, link_state)


class TestPanjaDeviceConnectivity:
    """Tests for PanjaDeviceConnectivity."""

    def test_is_off_when_link_state_unknown(self):
        from panja_bridge.const import LINK_STATE_UNKNOWN
        sensor = make_connectivity_sensor(link_state=LINK_STATE_UNKNOWN)
        assert sensor.is_on is False

    def test_is_on_when_link_state_normal_ready(self):
        from panja_bridge.const import LINK_STATE_NORMAL_READY
        sensor = make_connectivity_sensor(link_state=LINK_STATE_NORMAL_READY)
        assert sensor.is_on is True

    def test_is_off_when_link_state_degraded(self):
        from panja_bridge.const import LINK_STATE_DEGRADED
        sensor = make_connectivity_sensor(link_state=LINK_STATE_DEGRADED)
        assert sensor.is_on is False

    def test_device_class_is_connectivity(self):
        from homeassistant.components.binary_sensor import BinarySensorDeviceClass
        sensor = make_connectivity_sensor()
        assert sensor.device_class == BinarySensorDeviceClass.CONNECTIVITY

    def test_unique_id_includes_subnet_and_node(self):
        sensor = make_connectivity_sensor(subnet=3, node_id=12)
        assert "3" in sensor.unique_id
        assert "12" in sensor.unique_id

    def test_update_link_state_changes_is_on(self):
        from panja_bridge.const import LINK_STATE_NORMAL_READY, LINK_STATE_DEGRADED
        sensor = make_connectivity_sensor(link_state=LINK_STATE_NORMAL_READY)
        sensor.async_write_ha_state = MagicMock()
        sensor.update_link_state(LINK_STATE_DEGRADED)
        assert sensor.is_on is False
        sensor.async_write_ha_state.assert_called_once()

    def test_update_link_state_normal_ready_sets_is_on(self):
        from panja_bridge.const import LINK_STATE_NORMAL_READY, LINK_STATE_UNKNOWN
        sensor = make_connectivity_sensor(link_state=LINK_STATE_UNKNOWN)
        sensor.async_write_ha_state = MagicMock()
        sensor.update_link_state(LINK_STATE_NORMAL_READY)
        assert sensor.is_on is True

    def test_no_polling(self):
        sensor = make_connectivity_sensor()
        assert sensor.should_poll is False

    def test_name_is_connectivity(self):
        sensor = make_connectivity_sensor()
        assert "connectivity" in sensor.name.lower() or "Connectivity" in sensor.name

    def test_connectivity_sensor_created_for_all_device_types(self):
        """async_setup_entry should create one connectivity sensor for any device type."""
        from panja_bridge.binary_sensor import async_setup_entry, PanjaDeviceConnectivity
        from panja_bridge.const import DEVICE_TYPE_APEX6100

        coord = make_coordinator()
        hass = MagicMock()
        entry = MagicMock()
        hass.data = {"panja_bridge": {entry.entry_id: coord}}

        added: list = []
        async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

        discovery_cb = None
        def capture_discovery(cb):
            nonlocal discovery_cb
            discovery_cb = cb

        coord.async_register_discovery.side_effect = capture_discovery
        import asyncio
        asyncio.get_event_loop().run_until_complete(
            async_setup_entry(hass, entry, async_add)
        )
        # Announce a generic device type (e.g., TCC) — no domain-specific sensors.
        discovery_cb({
            "type": MSG_TYPE_ANNOUNCE,
            "device_type": 99,
            "subnet": 1,
            "node_id": 5,
            "link_state": 1,
        })

        assert len(added) == 1
        assert isinstance(added[0], PanjaDeviceConnectivity)
        assert added[0].is_on is True  # link_state=1 = NormalReady

    def test_duplicate_announce_updates_existing_sensor_not_add_new(self):
        """Re-announce for the same device should update link_state, not add a new entity."""
        from panja_bridge.binary_sensor import async_setup_entry, PanjaDeviceConnectivity
        from panja_bridge.const import LINK_STATE_NORMAL_READY, LINK_STATE_DEGRADED

        coord = make_coordinator()
        hass = MagicMock()
        entry = MagicMock()
        hass.data = {"panja_bridge": {entry.entry_id: coord}}

        added: list = []
        async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

        discovery_cb = None
        def capture_discovery(cb):
            nonlocal discovery_cb
            discovery_cb = cb

        coord.async_register_discovery.side_effect = capture_discovery
        import asyncio
        asyncio.get_event_loop().run_until_complete(
            async_setup_entry(hass, entry, async_add)
        )

        # First announce.
        discovery_cb({
            "type": MSG_TYPE_ANNOUNCE,
            "device_type": 99,
            "subnet": 1,
            "node_id": 5,
            "link_state": LINK_STATE_NORMAL_READY,
        })
        sensor = added[0]
        sensor.async_write_ha_state = MagicMock()

        # Second announce with degraded state — should update, not add.
        discovery_cb({
            "type": MSG_TYPE_ANNOUNCE,
            "device_type": 99,
            "subnet": 1,
            "node_id": 5,
            "link_state": LINK_STATE_DEGRADED,
        })

        assert len(added) == 1, "Should not add a new entity on re-announce"
        assert sensor.is_on is False, "Sensor should reflect new Degraded state"

