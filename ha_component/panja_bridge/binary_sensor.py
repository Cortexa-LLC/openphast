"""Binary sensor platform for Panja/AMX PHAST devices.

Supported device types:

**Apex Destiny 6100 security panel** (device_type=122)
    Each physical zone is exposed as a separate binary_sensor with an
    appropriate device_class (motion, door, window, heat, sound).

    The MCU wraps raw RS-232 bytes from the Apex panel in PHAST application
    packets (FC=0x04, kSerialData).  Payload format (23 bytes):

        [0x00][ACCT(4)][MT(2)][ZONE_HEX(3)][EXTRA(9)][CSUM(2)][CR][LF]

    MT "2B" = zone fault, MT "2C" = zone restore.  ZONE_HEX is a 3-digit
    upper-case hexadecimal zone number (e.g. "005" = zone 5).

**IN7 7-contact binary input module** (device_type=6)
    Each of the 7 contacts is exposed as a separate binary_sensor.
    Contact state is carried in a 1-byte bitmask (bit 0 = contact 1,
    bit 6 = contact 7; '1' means contact closed/active).
    FC=0x02 (kContactState) triggers unsolicited events.

    Example contact assignments (see example_device_cache.json):
        contacts 0-2: Garage Door 1/2/3  → device_class garage_door
        contact  3:   Front Door          → device_class door
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    APEX6100_FUNCTION_SERIAL_DATA,
    APEX6100_ZONE_MAP,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_APEX6100,
    DEVICE_TYPE_IN7,
    DOMAIN,
    IN7_FUNCTION_CONTACT_STATE,
    LINK_STATE_NORMAL_READY,
    MANUFACTURER,
    MSG_TYPE_ANNOUNCE,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_apex_zones, lookup_contacts

_LOGGER = logging.getLogger(__name__)

# Default number of IN7 contact inputs when no cache data is available.
_IN7_DEFAULT_NUM_CONTACTS = 7


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensor entities from a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    added_keys: set[tuple[int, int, int]] = set()  # (device_type, subnet, node_id) already set up
    # Connectivity sensors keyed by (device_type, subnet, node_id) — always added once.
    connectivity_sensors: dict[tuple[int, int, int], "PanjaDeviceConnectivity"] = {}

    @callback
    def _on_announce(msg: dict[str, Any]) -> None:
        """Handle device-announce messages; create binary sensors for known device types."""
        device_type = msg.get("device_type")
        subnet      = int(msg.get("subnet",  0))
        node_id     = int(msg.get("node_id", 0))
        link_state  = int(msg.get("link_state", 0))
        key         = (device_type, subnet, node_id)

        # Always update the link state on already-existing connectivity sensors.
        if key in connectivity_sensors:
            connectivity_sensors[key].update_link_state(link_state)

        if key in added_keys:
            return
        added_keys.add(key)

        # --- Connectivity sensor (one per device, all types) ---
        conn_sensor = PanjaDeviceConnectivity(coordinator, device_type, subnet, node_id, link_state)
        connectivity_sensors[key] = conn_sensor
        async_add_entities([conn_sensor])

        if device_type == DEVICE_TYPE_APEX6100:
            # Project overlay (apex_zones.json) wins; the bundled example
            # map is only a fallback for installations without one.
            zone_map = lookup_apex_zones() or APEX6100_ZONE_MAP
            _LOGGER.info(
                "Apex Destiny 6100 found at s=%d n=%d — adding %d zone sensors",
                subnet, node_id, len(zone_map),
            )
            entities = [
                Apex6100ZoneSensor(coordinator, subnet, node_id, zone_num, name, dev_class)
                for zone_num, (name, dev_class) in zone_map.items()
            ]
            async_add_entities(entities)

        elif device_type == DEVICE_TYPE_IN7:
            contacts = lookup_contacts(subnet, node_id)
            if contacts is not None:
                # index in cache is 1-based; convert to 0-based bit position.
                contact_iter = [
                    (c["index"] - 1, c["name"], c.get("device_class"))
                    for c in contacts
                ]
                # Pad with generic entries if fewer names than physical contacts.
                named = {c["index"] - 1 for c in contacts}
                for bit in range(_IN7_DEFAULT_NUM_CONTACTS):
                    if bit not in named:
                        contact_iter.append((bit, f"Contact {bit + 1}", None))
                contact_iter.sort(key=lambda t: t[0])
                num_contacts = len(contact_iter)
            else:
                # No cache data — fall back to generic contact names.
                num_contacts = _IN7_DEFAULT_NUM_CONTACTS
                contact_iter = [
                    (i, f"Contact {i + 1}", None)
                    for i in range(num_contacts)
                ]
            _LOGGER.info(
                "IN7 contact module found at s=%d n=%d — adding %d contact sensors",
                subnet, node_id, num_contacts,
            )
            entities = [
                In7ContactSensor(coordinator, subnet, node_id, contact_idx, name, dev_class)
                for contact_idx, name, dev_class in contact_iter
            ]
            async_add_entities(entities)

    # async_register_discovery replays already-discovered devices automatically.
    coordinator.async_register_discovery(_on_announce)


class Apex6100ZoneSensor(BinarySensorEntity):
    """Binary sensor entity for a single Apex Destiny 6100 security zone.

    The entity subscribes to kSerialData (FC=0x04) events from the daemon and
    parses the 23-byte ASCII Contact ID frame to determine whether this specific
    zone is faulted (MT "2B") or restored (MT "2C").
    """

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        subnet: int,
        node_id: int,
        zone_num: int,
        display_name: str,
        device_class_str: str,
    ) -> None:
        self._coordinator = coordinator
        self._subnet      = subnet
        self._node_id     = node_id
        self._zone_num    = zone_num  # 1-based, matches panel labelling

        self._attr_name              = display_name
        self._attr_unique_id         = (
            f"{DOMAIN}_apex6100_s{subnet}_n{node_id}_zone{zone_num}"
        )
        self._attr_device_class      = BinarySensorDeviceClass(device_class_str)
        self._attr_is_on             = False
        self._attr_available         = False  # Until first state report.

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to serial-data events once the entity is added to HA."""
        self._coordinator.async_register(
            DEVICE_TYPE_APEX6100, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Clean up subscription when entity is removed."""
        self._coordinator.async_unregister(
            DEVICE_TYPE_APEX6100, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # Event handler
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle a kSerialData event from the daemon.

        Payload: [0x00][ACCT(4)][MT(2)][ZONE_HEX(3)][EXTRA(9)][CSUM(2)][CR][LF] = 23 bytes.
        """
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != APEX6100_FUNCTION_SERIAL_DATA:
            return

        raw_data: list[int] = msg.get("data", [])
        if len(raw_data) < 23:
            _LOGGER.warning(
                "Apex 6100 s=%d n=%d: short serial-data payload (%d bytes, need 23)",
                self._subnet, self._node_id, len(raw_data),
            )
            return

        # ASCII chars start at index 1 (skip the leading 0x00 byte).
        ascii_str = bytes(raw_data[1:21]).decode("ascii", errors="ignore")

        mt = ascii_str[4:6]
        if mt not in ("2B", "2C"):
            return  # arm/disarm or unrecognised event type — ignore

        try:
            zone_num = int(ascii_str[6:9], 16)
        except ValueError:
            _LOGGER.debug(
                "Apex 6100 s=%d n=%d: unparseable zone hex '%s'",
                self._subnet, self._node_id, ascii_str[6:9],
            )
            return

        if zone_num != self._zone_num:
            return

        faulted = mt == "2B"
        self._attr_is_on     = faulted
        self._attr_available = True
        self.async_write_ha_state()

        _LOGGER.debug(
            "Apex 6100 zone %d (%s): %s",
            self._zone_num, self._attr_name,
            "FAULTED" if faulted else "OK",
        )

    # ------------------------------------------------------------------
    # DeviceInfo — all zones share one HA device entry
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the Apex Destiny 6100 panel."""
        model_name = DEVICE_MODEL_NAMES.get(DEVICE_TYPE_APEX6100, "Apex 6100")
        return DeviceInfo(
            identifiers={(DOMAIN, f"apex6100_s{self._subnet}_n{self._node_id}")},
            name=f"Apex Destiny 6100 (s={self._subnet} n={self._node_id})",
            manufacturer="Ademco/Honeywell",
            model=model_name,
        )


class In7ContactSensor(BinarySensorEntity):
    """Binary sensor entity for a single IN7 contact input channel.

    The entity subscribes to kContactState (FC=0x02) events from the daemon.
    Each event carries a 1-byte bitmask; bit N (0-based) represents contact N+1.
    A '1' bit means the contact is closed (active/on); '0' means open.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        subnet: int,
        node_id: int,
        contact_idx: int,
        display_name: str,
        device_class_str: str | None,
    ) -> None:
        self._coordinator  = coordinator
        self._subnet       = subnet
        self._node_id      = node_id
        self._contact_idx  = contact_idx  # 0-based, matches bit position in bitmask

        self._attr_name      = display_name
        self._attr_unique_id = (
            f"{DOMAIN}_in7_s{subnet}_n{node_id}_contact{contact_idx}"
        )
        self._attr_device_class = (
            BinarySensorDeviceClass(device_class_str) if device_class_str else None
        )
        self._attr_is_on    = False
        self._attr_available = False  # Until first state report.

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to contact-state events once the entity is added to HA."""
        self._coordinator.async_register(
            DEVICE_TYPE_IN7, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Clean up subscription when entity is removed."""
        self._coordinator.async_unregister(
            DEVICE_TYPE_IN7, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # Event handler
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle a kContactState event from the daemon.

        Payload: single byte — bitmask where bit N=1 means contact N+1 is closed.
        """
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != IN7_FUNCTION_CONTACT_STATE:
            return

        raw_data: list[int] = msg.get("data", [])
        if not raw_data:
            _LOGGER.warning(
                "IN7 s=%d n=%d: empty contact-state payload",
                self._subnet, self._node_id,
            )
            return

        contact_mask: int = raw_data[0]
        is_closed = bool(contact_mask & (1 << self._contact_idx))

        self._attr_is_on     = is_closed
        self._attr_available = True
        self.async_write_ha_state()

        _LOGGER.debug(
            "IN7 contact %d (%s): %s (mask=0x%02x)",
            self._contact_idx, self._attr_name,
            "CLOSED" if is_closed else "OPEN",
            contact_mask,
        )

    # ------------------------------------------------------------------
    # DeviceInfo — all contacts share one HA device entry per IN7 module
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the IN7 contact input module."""
        model_name = DEVICE_MODEL_NAMES.get(DEVICE_TYPE_IN7, "IN7")
        return DeviceInfo(
            identifiers={(DOMAIN, f"in7_s{self._subnet}_n{self._node_id}")},
            name=f"IN7 Contact Module (s={self._subnet} n={self._node_id})",
            manufacturer="AMX/Panja",
            model=model_name,
        )


# ===========================================================================
# PanjaDeviceConnectivity — per-device link-state binary sensor
# ===========================================================================

class PanjaDeviceConnectivity(BinarySensorEntity):
    """Binary sensor that tracks the PHAST link state of one device.

    ``is_on`` is True when the daemon has confirmed link state = NormalReady.
    The device_class is 'connectivity', so Home Assistant renders it as
    Connected / Disconnected in the UI.
    """

    _attr_should_poll     = False
    _attr_has_entity_name = True
    _attr_device_class    = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        device_type: int,
        subnet: int,
        node_id: int,
        link_state: int,
    ) -> None:
        self._coordinator = coordinator
        self._device_type = device_type
        self._subnet      = subnet
        self._node_id     = node_id
        self._link_state  = link_state

        self._attr_name       = "Connectivity"
        self._attr_unique_id  = f"panja_connectivity_{subnet}_{node_id}"
        self._attr_is_on      = (link_state == LINK_STATE_NORMAL_READY)
        self._attr_available  = True

    # ------------------------------------------------------------------
    # Connectivity-state update (called by the announce handler)
    # ------------------------------------------------------------------

    @callback
    def update_link_state(self, link_state: int) -> None:
        """Update entity state from a fresh kAnnounce link_state value."""
        self._link_state  = link_state
        self._attr_is_on  = (link_state == LINK_STATE_NORMAL_READY)
        self.async_write_ha_state()

    # ------------------------------------------------------------------
    # HA properties
    # ------------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        return self._attr_is_on

    @property
    def device_info(self) -> DeviceInfo:
        model_name = DEVICE_MODEL_NAMES.get(self._device_type, f"Device {self._device_type}")
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._subnet}_{self._node_id}")},
            name=f"{model_name} s{self._subnet} n{self._node_id}",
            manufacturer=MANUFACTURER,
            model=model_name,
        )
