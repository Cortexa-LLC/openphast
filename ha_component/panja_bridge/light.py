"""Light platform — Panja MLC dimmer channels as HA light entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .device_names import lookup_by_node

from .const import (
    DEVICE_MODEL_NAMES,
    DOMAIN,
    MANUFACTURER,
    MLC_DEVICE_TYPES,
    MLC_FUNCTION_BASIC_STATUS,
    MLC_FUNCTION_GET_STATUS,
    MLC_FUNCTION_GOTO_LEVEL,
)
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)

# MLC brightness range: device uses 0–100, HA uses 0–255
_MLC_MAX = 100


def _mlc_to_ha(level: int) -> int:
    """Convert MLC 0–100 brightness to HA 0–255 scale."""
    return round(level * 255 / _MLC_MAX)


def _ha_to_mlc(brightness: int) -> int:
    """Convert HA 0–255 brightness to MLC 0–100 scale."""
    return round(brightness * _MLC_MAX / 255)


def _mlc_goto_level_payload(level: int) -> list[int]:
    """Build a FunctionMlcGotoLevel 7-byte payload.

    Wire format (FunctionMlcGotoLevel, 7 bytes):
        [TargetLevel, EnableTargetFeedback=1, DefaultRampRate=1,
         RampTimeSeconds(2LE), RampTimeMilliseconds(2LE)]
    EnableTargetFeedback=1 causes the MCU to emit a BasicStatus (0x0b) event
    once the target level is reached, which updates HA state.
    """
    return [level, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up light entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces an MLC dimmer device (device_type 35) the listener creates a
    :class:`PanjaMLCLight` entity for the device and adds it to HA.
    Entities that have already been added in this session are de-duplicated by
    tracking their unique IDs.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Track which (device_type, subnet, node_id) tuples we have already added
    # in this setup session so we do not add duplicates on replay.
    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        """Called by the coordinator when a device is announced."""
        device_type: int = announce.get("device_type", -1)
        if device_type not in MLC_DEVICE_TYPES:
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return  # already registered in this session

        # Skip switch-configured MLCs — they are handled by the switch platform.
        cache_entry = lookup_by_node(subnet, node_id)
        if cache_entry and cache_entry.get("load_type") == "switch":
            _LOGGER.debug(
                "panja_bridge: light skipping switch-type MLC – type=%d subnet=%d node_id=%d name=%s",
                device_type,
                subnet,
                node_id,
                cache_entry.get("name", "?"),
            )
            return

        _added.add(key)
        _LOGGER.debug(
            "panja_bridge: light discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )
        async_add_entities(
            [PanjaMLCLight(coordinator, entry, device_type, subnet, node_id)]
        )

    coordinator.async_register_discovery(_discovery_callback)


class PanjaMLCLight(LightEntity):
    """A single Panja MLC dimmer represented as a HA light entity.

    Supports brightness control (0–255) mapped to the MLC's native 0–100 scale.
    The entity name and unique_id are deterministic, allowing users to rename
    the device and assign it to a room via the HA device registry UI.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = None  # entity name derives from the device name only
    _attr_icon = "mdi:brightness-6"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_supported_features = LightEntityFeature(0)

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

        # Internal state
        self._brightness: int = 0   # HA scale (0–255)
        self._is_on: bool = False

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Register event callback and request current state from device."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Request the current brightness so we start with accurate state.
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
    # LightEntity interface
    # ------------------------------------------------------------------

    @property
    def is_on(self) -> bool:
        """Return True if the dimmer is on (brightness > 0)."""
        return self._is_on

    @property
    def brightness(self) -> int | None:
        """Return current brightness on the HA 0–255 scale."""
        return self._brightness

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on, optionally to a specific brightness."""
        if ATTR_BRIGHTNESS in kwargs:
            ha_brightness: int = kwargs[ATTR_BRIGHTNESS]
        else:
            # Restore previous level or default to full brightness
            ha_brightness = self._brightness if self._brightness > 0 else 255

        mlc_level = _ha_to_mlc(ha_brightness)
        # Clamp to valid MLC range
        mlc_level = max(1, min(_MLC_MAX, mlc_level))

        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            MLC_FUNCTION_GOTO_LEVEL,
            _mlc_goto_level_payload(mlc_level),
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off (goto level 0)."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            MLC_FUNCTION_GOTO_LEVEL,
            _mlc_goto_level_payload(0),
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an inbound MLC_BASIC_STATUS event message.

        The bridge emits function=MLC_FUNCTION_BASIC_STATUS (0x0b) events
        when the device brightness changes.  The first byte of the data payload
        is the current brightness on the MLC 0–100 scale.
        """
        function_code: int = msg.get("function", -1)
        if function_code != MLC_FUNCTION_BASIC_STATUS:
            return

        data: list[int] = msg.get("data", [])
        if not data:
            return

        mlc_level: int = data[0]
        self._brightness = _mlc_to_ha(mlc_level)
        self._is_on = mlc_level > 0
        self.async_write_ha_state()
