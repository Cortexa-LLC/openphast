"""Switch platform — Panja relay channels, switch-configured MLC channels,
and AS16/AS8 per-zone EQ switches (loudness, mute).
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AS_FUNCTION_SET_LOUDNESS,
    AS_FUNCTION_SET_MUTE,
    AS_FUNCTION_SETTINGS,
    AS_SETTINGS_IDX_LOUDNESS,
    AS_SETTINGS_IDX_MUTE,
    AS_SETTINGS_IDX_ZONE,
    AS_SETTINGS_MIN_LEN,
    AUDIO_SWITCHER_DEVICE_TYPES,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_AS16,
    DOMAIN,
    MANUFACTURER,
    MLC_DEVICE_TYPES,
    MLC_FUNCTION_BASIC_STATUS,
    MLC_FUNCTION_GET_STATUS,
    MLC_FUNCTION_GOTO_LEVEL,
    MSG_TYPE_EVENT,
    RELAY_DEVICE_TYPES,
    RL_FUNCTION_GET_STATE,
    RL_FUNCTION_SET_STATE,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node, lookup_zones
from .relay_state import is_channel_on, with_channel

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switch entities via dynamic device discovery.

    Registers discovery listeners with the coordinator for three device classes:

    1. **Relay switches (RL6/RL8)** — use RL_FUNCTION_SET_STATE to control relay
       channels.

    2. **Switch-configured MLCs** — with load_type == 'switch' in the device
       cache.  These are fan controllers and switched lighting loads.

    3. **AS16/AS8 per-zone EQ switches** — one Loudness switch and one Mute
       switch per output zone, grouped under the same HA device as the zone
       media_player entity.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Track which (device_type, subnet, node_id) tuples we have already added
    # in this setup session so we do not add duplicates on replay.
    _added_relay_mlc: set[tuple[int, int, int]] = set()
    _added_as: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        """Called by the coordinator when a device is announced."""
        device_type: int = announce.get("device_type", -1)
        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)
        key = (device_type, subnet, node_id)

        if device_type in RELAY_DEVICE_TYPES:
            if key in _added_relay_mlc:
                return
            _added_relay_mlc.add(key)
            _LOGGER.debug(
                "panja_bridge: switch discovery (relay) – type=%d subnet=%d node_id=%d",
                device_type, subnet, node_id,
            )
            async_add_entities(
                [PanjaRelaySwitch(coordinator, entry, device_type, subnet, node_id)]
            )

        elif device_type in MLC_DEVICE_TYPES:
            # Only claim switch-configured MLCs; dimmer MLCs belong to light.py
            cache_entry = lookup_by_node(subnet, node_id)
            if not cache_entry or cache_entry.get("load_type") != "switch":
                return
            if key in _added_relay_mlc:
                return
            _added_relay_mlc.add(key)
            _LOGGER.debug(
                "panja_bridge: switch discovery (mlc-switch) – type=%d subnet=%d node_id=%d name=%s",
                device_type, subnet, node_id, cache_entry.get("name", "?"),
            )
            async_add_entities(
                [PanjaMLCSwitch(coordinator, entry, device_type, subnet, node_id)]
            )

        elif device_type in AUDIO_SWITCHER_DEVICE_TYPES:
            if key in _added_as:
                return
            _added_as.add(key)

            zones_from_cache = lookup_zones(subnet, node_id)
            if zones_from_cache is not None:
                zone_iter: list[tuple[int, str]] = [
                    (z["index"], z["name"]) for z in zones_from_cache
                ]
            else:
                num_zones = 16 if device_type == DEVICE_TYPE_AS16 else 8
                zone_iter = [(i, f"Zone {i}") for i in range(1, num_zones + 1)]

            entities: list[SwitchEntity] = []
            for zone_index, zone_name in zone_iter:
                entities.append(PanjaAudioZoneLoudness(
                    coordinator, entry, device_type, subnet, node_id,
                    zone_index, zone_name,
                ))
                entities.append(PanjaAudioZoneMute(
                    coordinator, entry, device_type, subnet, node_id,
                    zone_index, zone_name,
                ))
            async_add_entities(entities)

    coordinator.async_register_discovery(_discovery_callback)


# ===========================================================================
# MLC switch entity
# ===========================================================================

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
        """Handle MLC_FUNCTION_BASIC_STATUS events to track the on/off state."""
        if msg.get("function") != MLC_FUNCTION_BASIC_STATUS:
            return
        data: list[int] = msg.get("data", [])
        if data:
            self._is_on = data[0] > 0
            self.async_write_ha_state()


# ===========================================================================
# Relay switch entity
# ===========================================================================

class PanjaRelaySwitch(SwitchEntity):
    """A single Panja RL6/RL8 relay device represented as a HA switch.

    The entity name and unique_id are deterministic, allowing users to rename
    the device and assign it to a room via the HA device registry UI.

    Scope: this entity drives **relay 1** of the card and reports relay 1's
    state.  One switch cannot express a card whose relays carry unrelated
    loads, and the wire byte is an absolute bit-field over all of them, so
    writes here are read-modify-write and leave relays 2-8 untouched.  Cards
    with named channels are better driven by the entities that know those
    names, such as the cover platform for garage doors.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True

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

        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}"
        )

        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None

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
        """Register event callback with the coordinator and request state."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            RL_FUNCTION_GET_STATE,
            [],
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
        """Return True if the relay is energised."""
        return self._is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Close relay 1, leaving the card's other relays as they are."""
        base = await self._coordinator.async_relay_bits(
            self._device_type, self._node_id
        )
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            RL_FUNCTION_SET_STATE,
            [with_channel(base, 1, True)],
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Open relay 1, leaving the card's other relays as they are.

        Sending a bare 0 here would drop every relay on the card, which on a
        shared card means unrelated loads going dark.
        """
        base = await self._coordinator.async_relay_bits(
            self._device_type, self._node_id
        )
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            RL_FUNCTION_SET_STATE,
            [with_channel(base, 1, False)],
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle relay state events.

        The payload is a bit-field over the whole card, so this entity's
        state is relay 1's bit -- not "any relay is on", which would read as
        on whenever an unrelated load on the same card was energised.
        """
        data: list[int] = msg.get("data", [])
        if data:
            self._is_on = is_channel_on(data[0], 1)
            self.async_write_ha_state()


# ===========================================================================
# AS16/AS8 per-zone EQ switch entities — Loudness and Mute
# ===========================================================================

class PanjaAudioZoneLoudness(SwitchEntity):
    """Switch entity for per-zone loudness compensation on an AS16/AS8.

    When on, the device boosts bass and treble at low volumes to compensate
    for the reduced sensitivity of human hearing (Fletcher-Munson curves).

    Wire protocol — SETTINGS event ``data[9]``: 0 = off, 1 = on.
    Wire protocol — command: ``[zone_index, 0_or_1]`` with
        :data:`~.const.AS_FUNCTION_SET_LOUDNESS`.

    This entity groups under the same HA device as the zone media_player.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:ear-hearing"

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        entry: ConfigEntry,
        device_type: int,
        subnet: int,
        node_id: int,
        zone_index: int,
        zone_name: str,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id
        self._zone_index = zone_index
        self._is_on: bool = False

        type_tag = "as16" if device_type == DEVICE_TYPE_AS16 else "as8"
        self._attr_unique_id = (
            f"{entry.entry_id}_{type_tag}_s{subnet}_n{node_id}_z{zone_index}_loudness"
        )
        self._attr_name = f"{zone_name} Loudness"

    async def async_added_to_hass(self) -> None:
        """Register event listener."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Deregister event listener."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an AS_FUNCTION_SETTINGS event."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != AS_FUNCTION_SETTINGS:
            return
        data: list[int] = msg.get("data", [])
        if len(data) < AS_SETTINGS_MIN_LEN:
            return
        if data[AS_SETTINGS_IDX_ZONE] != self._zone_index:
            return
        self._is_on = bool(data[AS_SETTINGS_IDX_LOUDNESS])
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Return True if loudness is enabled."""
        return self._is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable loudness compensation."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_LOUDNESS,
            [self._zone_index, 1],
        )
        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable loudness compensation."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_LOUDNESS,
            [self._zone_index, 0],
        )
        self._is_on = False
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info — same device as the zone media_player."""
        model_name = DEVICE_MODEL_NAMES.get(self._device_type, "Audio Switcher")
        return DeviceInfo(
            identifiers={(DOMAIN, f"s{self._subnet}_n{self._node_id}")},
            name=f"{model_name} (s={self._subnet} n={self._node_id})",
            manufacturer=MANUFACTURER,
            model=model_name,
        )


class PanjaAudioZoneMute(SwitchEntity):
    """Switch entity for per-zone mute on an AS16/AS8.

    Provides a dedicated mute switch separate from the media_player's
    volume-mute feature, allowing dashboards to show a simple on/off mute
    toggle without needing the full media_player card.

    Wire protocol — SETTINGS event ``data[10]``: 0 = unmuted, >0 = muted.
    Wire protocol — command: ``[zone_index, 0_or_100]`` with
        :data:`~.const.AS_FUNCTION_SET_MUTE`.

    This entity groups under the same HA device as the zone media_player.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:volume-mute"

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        entry: ConfigEntry,
        device_type: int,
        subnet: int,
        node_id: int,
        zone_index: int,
        zone_name: str,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id
        self._zone_index = zone_index
        self._is_on: bool = False

        type_tag = "as16" if device_type == DEVICE_TYPE_AS16 else "as8"
        self._attr_unique_id = (
            f"{entry.entry_id}_{type_tag}_s{subnet}_n{node_id}_z{zone_index}_mute"
        )
        self._attr_name = f"{zone_name} Mute"

    async def async_added_to_hass(self) -> None:
        """Register event listener."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Deregister event listener."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an AS_FUNCTION_SETTINGS event."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != AS_FUNCTION_SETTINGS:
            return
        data: list[int] = msg.get("data", [])
        if len(data) < AS_SETTINGS_MIN_LEN:
            return
        if data[AS_SETTINGS_IDX_ZONE] != self._zone_index:
            return
        self._is_on = bool(data[AS_SETTINGS_IDX_MUTE])
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Return True if the zone is muted."""
        return self._is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Mute the zone."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_MUTE,
            [self._zone_index, 100],
        )
        self._is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Unmute the zone."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_MUTE,
            [self._zone_index, 0],
        )
        self._is_on = False
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info — same device as the zone media_player."""
        model_name = DEVICE_MODEL_NAMES.get(self._device_type, "Audio Switcher")
        return DeviceInfo(
            identifiers={(DOMAIN, f"s{self._subnet}_n{self._node_id}")},
            name=f"{model_name} (s={self._subnet} n={self._node_id})",
            manufacturer=MANUFACTURER,
            model=model_name,
        )
