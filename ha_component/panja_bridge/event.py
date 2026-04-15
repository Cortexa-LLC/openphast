"""Event platform — IMS/DMS keypad button presses as HA event entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    KEYPAD_DEVICE_TYPES,
    KEYPAD_FUNCTION_GET_KEY_STATE,
    KEY_STATE_PRESS,
    KEY_STATE_RELEASE,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)

_KEYPAD_DESCRIPTION = EventEntityDescription(
    key="keypad_button",
    translation_key="keypad_button",
    event_types=["press", "release"],
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Panja keypad event entities from a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    keypad_configs: list[dict[str, Any]] = entry.options.get("keypad_devices", [])
    entities = [
        PanjaKepadEvent(
            coordinator=coordinator,
            device_type=cfg["device_type"],
            node_id=cfg["node_id"],
            button=cfg.get("button", 0),
            name=cfg.get("name", f"Keypad {cfg['node_id']}/Button {cfg.get('button', 0)}"),
            unique_id=f"{entry.entry_id}_{cfg['device_type']}_{cfg['node_id']}_{cfg.get('button', 0)}",
        )
        for cfg in keypad_configs
    ]
    async_add_entities(entities)


class PanjaKepadEvent(EventEntity):
    """A single keypad button on an IMS/DMS keypad.

    Wire protocol:
      Event → {"type":"event","device_type":10|20,"node_id":<n>,
               "function":2,"data":[<button>,<state>]}
      state: 0=release, 1=press
    """

    entity_description = _KEYPAD_DESCRIPTION
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        device_type: int,
        node_id: int,
        button: int,
        name: str,
        unique_id: str,
    ) -> None:
        self._coordinator = coordinator
        self._device_type = device_type
        self._node_id = node_id
        self._button = button
        self._attr_name = name
        self._attr_unique_id = unique_id

    @property
    def device_info(self) -> DeviceInfo:
        model = "IMS" if self._device_type == 10 else "DMS"
        return DeviceInfo(
            identifiers={(DOMAIN, f"{model.lower()}_{self._node_id}")},
            name=f"Panja {model} #{self._node_id}",
            manufacturer="Panja",
            model=model,
        )

    async def async_added_to_hass(self) -> None:
        """Register event callback."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unregister event callback."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle an incoming event for this keypad."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != KEYPAD_FUNCTION_GET_KEY_STATE:
            return
        data: list[int] = msg.get("data", [])
        if len(data) < 2:
            return
        if data[0] != self._button:
            return

        event_type = "press" if data[1] == KEY_STATE_PRESS else "release"
        self._trigger_event(event_type, {"button": self._button, "state": data[1]})
        self.async_write_ha_state()
