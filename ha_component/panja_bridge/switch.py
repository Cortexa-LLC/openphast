"""Switch platform — Panja RL6 relay channels as HA switch entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    DEVICE_TYPE_RL6,
    RL_FUNCTION_SET_STATE,
    RL_FUNCTION_GET_STATE,
    RELAY_STATE_OFF,
    RELAY_STATE_ON,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Panja relay switches from a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    relay_configs: list[dict[str, Any]] = entry.options.get("relay_devices", [])
    entities = [
        PanjaRelaySwitch(
            coordinator=coordinator,
            device_type=cfg["device_type"],
            node_id=cfg["node_id"],
            channel=cfg.get("channel", 0),
            name=cfg.get("name", f"Relay {cfg['node_id']}/{cfg.get('channel', 0)}"),
            unique_id=f"{entry.entry_id}_{cfg['device_type']}_{cfg['node_id']}_{cfg.get('channel', 0)}",
        )
        for cfg in relay_configs
    ]
    async_add_entities(entities)


class PanjaRelaySwitch(SwitchEntity):
    """A single relay channel on an RL6 module.

    Wire protocol:
      Event  → {"type":"event","device_type":27,"node_id":<n>,"function":1,
                 "data":[<channel>,<state>]}
      Command→ {"type":"command","device_type":27,"node_id":<n>,"function":1,
                 "data":[<channel>,0|1]}
    """

    _attr_should_poll = False

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        device_type: int,
        node_id: int,
        channel: int,
        name: str,
        unique_id: str,
    ) -> None:
        self._coordinator = coordinator
        self._device_type = device_type
        self._node_id = node_id
        self._channel = channel
        self._attr_name = name
        self._attr_unique_id = unique_id
        self._attr_is_on: bool | None = None

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, f"rl6_{self._node_id}")},
            name=f"Panja RL6 #{self._node_id}",
            manufacturer="Panja",
            model="RL6",
        )

    async def async_added_to_hass(self) -> None:
        """Register event callback and request current state."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Request current state from the daemon
        await self._coordinator.async_send_command(
            self._device_type, self._node_id, RL_FUNCTION_GET_STATE, [self._channel]
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unregister event callback."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle an incoming event for this node."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        data: list[int] = msg.get("data", [])
        if len(data) < 2:
            return
        if data[0] != self._channel:
            return
        self._attr_is_on = bool(data[1])
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the relay on."""
        await self._coordinator.async_send_command(
            self._device_type, self._node_id,
            RL_FUNCTION_SET_STATE, [self._channel, RELAY_STATE_ON]
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the relay off."""
        await self._coordinator.async_send_command(
            self._device_type, self._node_id,
            RL_FUNCTION_SET_STATE, [self._channel, RELAY_STATE_OFF]
        )
