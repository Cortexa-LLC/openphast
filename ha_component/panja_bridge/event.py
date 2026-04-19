"""Event platform — IMS/DMS keypad button presses as HA event entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_DMS,
    DOMAIN,
    MANUFACTURER,
    KEYPAD_DEVICE_TYPES,
    KEY_STATE_HOLD,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    KEYPAD_FUNCTION_GET_KEY_STATE,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)

# Event type names exposed in HA event entities
EVENT_TYPE_BUTTON_PRESS = "button_press"
EVENT_TYPE_BUTTON_RELEASE = "button_release"
EVENT_TYPE_BUTTON_HOLD = "button_hold"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up event entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces a keypad device (IMS or DMS) the listener creates a
    :class:`PanjaKeypardEvent` entity and adds it to HA.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        """Called by the coordinator when a device is announced."""
        device_type: int = announce.get("device_type", -1)
        if device_type not in KEYPAD_DEVICE_TYPES:
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return

        _added.add(key)
        _LOGGER.debug(
            "panja_bridge: event discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )
        async_add_entities(
            [PanjaKeypardEvent(coordinator, entry, device_type, subnet, node_id)]
        )

    coordinator.async_register_discovery(_discovery_callback)


class PanjaKeypardEvent(EventEntity):
    """A Panja IMS/DMS keypad device as a HA event entity.

    Each button press or release on the physical keypad fires a HA event that
    automations can react to.  The entity name and unique_id are deterministic;
    users can rename/reassign the device through the HA device registry.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_event_types = [EVENT_TYPE_BUTTON_PRESS, EVENT_TYPE_BUTTON_RELEASE, EVENT_TYPE_BUTTON_HOLD]

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        entry: ConfigEntry,
        device_type: int,
        subnet: int,
        node_id: int,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id

        model_name = DEVICE_MODEL_NAMES.get(device_type, f"Device{device_type}")

        # DMS has a built-in LCD display; IMS is a simpler button-only keypad
        self._attr_icon = (
            "mdi:monitor-dashboard" if device_type == DEVICE_TYPE_DMS
            else "mdi:gesture-tap-button"
        )

        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}"
        )
        self._attr_name = f"Panja {model_name} {node_id}"

        # Enrich name and area from device cache when available
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None

        self._attr_name = cached_name or self._attr_name

        device_info_kwargs: dict = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_{device_type}_{subnet}_{node_id}")},
            "name": self._attr_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Register event callback with the coordinator."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Deregister event callback."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Fire a HA event when a keypad button state changes."""
        data: list[int] = msg.get("data", [])
        if not data:
            return

        key_state = data[0]
        button_id = data[1] if len(data) > 1 else 0

        if key_state == KEY_STATE_PRESS:
            event_type = EVENT_TYPE_BUTTON_PRESS
        elif key_state == KEY_STATE_RELEASE:
            event_type = EVENT_TYPE_BUTTON_RELEASE
        elif key_state == KEY_STATE_HOLD:
            event_type = EVENT_TYPE_BUTTON_HOLD
        else:
            return

        self._trigger_event(event_type, {"button": button_id})
        self.async_write_ha_state()
