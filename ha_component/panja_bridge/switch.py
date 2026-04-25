"""Switch platform — Panja RL6/RL8 relay channels and switch-configured MLC channels as HA switch entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_MODEL_NAMES,
    DOMAIN,
    MANUFACTURER,
    MLC_DEVICE_TYPES,
    MLC_FUNCTION_BASIC_STATUS,
    MLC_FUNCTION_GET_STATUS,
    MLC_FUNCTION_GOTO_LEVEL,
    RELAY_DEVICE_TYPES,
    RELAY_STATE_OFF,
    RELAY_STATE_ON,
    RL_FUNCTION_GET_STATE,
    RL_FUNCTION_SET_STATE,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switch entities via dynamic device discovery.

    Registers discovery listeners with the coordinator for two device classes:

    1. **Relay switches (RL6/RL8)** — device_type 27, use RL_FUNCTION_SET_STATE
       to control relay channels.

    2. **Switch-configured MLCs** — device_type 35 (same as dimmer MLCs), but
       with load_type == 'switch' in the device cache.  These are fan
       controllers and switched lighting loads that were configured as
       switch-type in the Landmark project.  They use MLC_FUNCTION_GOTO_LEVEL
       with level 0 (off) or 100 (full on) — identical to how the MLC light
       platform drives dimmers, but with no brightness steps.

    Entities already added in this session are de-duplicated by tracking their
    (device_type, subnet, node_id) tuples.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Track which (device_type, subnet, node_id) tuples we have already added
    # in this setup session so we do not add duplicates on replay.
    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        """Called by the coordinator when a device is announced."""
        device_type: int = announce.get("device_type", -1)
        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return  # already registered in this session

        if device_type in RELAY_DEVICE_TYPES:
            _added.add(key)
            _LOGGER.debug(
                "panja_bridge: switch discovery (relay) – type=%d subnet=%d node_id=%d",
                device_type,
                subnet,
                node_id,
            )
            async_add_entities(
                [PanjaRelaySwitch(coordinator, entry, device_type, subnet, node_id)]
            )

        elif device_type in MLC_DEVICE_TYPES:
            # Only claim switch-configured MLCs; dimmer MLCs belong to light.py
            cache_entry = lookup_by_node(subnet, node_id)
            if not cache_entry or cache_entry.get("load_type") != "switch":
                return

            _added.add(key)
            _LOGGER.debug(
                "panja_bridge: switch discovery (mlc-switch) – type=%d subnet=%d node_id=%d name=%s",
                device_type,
                subnet,
                node_id,
                cache_entry.get("name", "?"),
            )
            async_add_entities(
                [PanjaMLCSwitch(coordinator, entry, device_type, subnet, node_id)]
            )

    coordinator.async_register_discovery(_discovery_callback)



class PanjaMLCSwitch(SwitchEntity):
    """A switch-configured Panja MLC channel represented as a HA switch entity.

    Some MLC channels are wired to fans or switched loads that must operate at
    full-on or full-off only (load_type == 'switch' in the device cache).
    This entity uses MLC_FUNCTION_GOTO_LEVEL with level 0 (off) or 100 (full
    on) rather than the relay SET_STATE command.

    Status is tracked via MLC_FUNCTION_BASIC_STATUS events, treating any
    non-zero level as ON.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = None  # entity name derives from the device name only
    _attr_icon = "mdi:ceiling-fan"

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

        # Unique ID is stable across restarts: entry_id + device coordinates
        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}"
        )

        # Enrich name and area from device cache when available
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None

        # Default name: prefer human-readable name from cache, fall back to coords
        self._attr_name = cached_name or f"Panja {model_name} {node_id}"

        device_info_kwargs: dict = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_{device_type}_{subnet}_{node_id}")},
            "name": self._attr_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

        self._is_on: bool = False

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Register event callback with the coordinator and request status."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Request current status so the entity shows the right state on startup.
        # FunctionMlcGetStatus: [IncludeConfiguration=1]
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            MLC_FUNCTION_GET_STATUS,
            [0x01],
        )

    async def async_will_remove_from_hass(self) -> None:
        """Deregister event callback."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # SwitchEntity interface
    # ------------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        """Return True if the MLC channel is at a non-zero level."""
        return self._is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Ramp the MLC channel to full-on (level 100)."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            MLC_FUNCTION_GOTO_LEVEL,
            [100, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00],
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ramp the MLC channel to off (level 0)."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            MLC_FUNCTION_GOTO_LEVEL,
            [0, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00],
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an inbound MLC status event.

        MLC_FUNCTION_BASIC_STATUS data[0] carries the current brightness level
        (0–100).  Any value > 0 means the switch is ON.
        """
        func = msg.get("function")
        if func != MLC_FUNCTION_BASIC_STATUS:
            return

        data: list[int] = msg.get("data", [])
        if data:
            self._is_on = data[0] > 0
            self.async_write_ha_state()


class PanjaRelaySwitch(SwitchEntity):
    """A single Panja RL6/RL8 relay device represented as a HA switch.

    The entity name and unique_id are deterministic, allowing users to rename
    the device and assign it to a room via the HA device registry UI.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = None  # entity name derives from the device name only
    _attr_icon = "mdi:electric-switch"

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

        # Unique ID is stable across restarts: entry_id + device coordinates
        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}"
        )

        # Enrich name and area from device cache when available
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None

        # Default name: prefer human-readable name from cache, fall back to coords
        self._attr_name = cached_name or f"Panja {model_name} {node_id}"

        device_info_kwargs: dict = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_{device_type}_{subnet}_{node_id}")},
            "name": self._attr_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

        self._is_on: bool = False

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
    # SwitchEntity interface
    # ------------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        """Return True if the relay is ON."""
        return self._is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the relay on."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            RL_FUNCTION_SET_STATE,
            [RELAY_STATE_ON],
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the relay off."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            RL_FUNCTION_SET_STATE,
            [RELAY_STATE_OFF],
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an inbound event message."""
        data: list[int] = msg.get("data", [])
        if data:
            self._is_on = bool(data[0])
            self.async_write_ha_state()
