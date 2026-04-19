"""Media player platform — AS8/AS16/AMP8 audio switchers as HA media_player entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AS_FUNCTION_GET_SETTINGS,
    AS_FUNCTION_SETTINGS,
    AS_FUNCTION_SWITCH_CHANNEL,
    AS_FUNCTION_SET_VOLUME,
    AUDIO_SWITCHER_DEVICE_TYPES,
    DEVICE_MODEL_NAMES,
    DOMAIN,
    MANUFACTURER,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)

# Supported features for each audio zone
_SUPPORTED_FEATURES = (
    MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up media_player entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces an audio device (AS8, AS16, or AMP8) the listener creates a
    :class:`PanjaAudioSwitcher` entity and adds it to HA.  Entities are
    de-duplicated by tracking which (device_type, subnet, node_id) tuples have
    already been added in this session.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        """Called by the coordinator when a device is announced."""
        device_type: int = announce.get("device_type", -1)
        if device_type not in AUDIO_SWITCHER_DEVICE_TYPES:
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return

        _added.add(key)
        _LOGGER.debug(
            "panja_bridge: media_player discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )
        async_add_entities(
            [PanjaAudioSwitcher(coordinator, entry, device_type, subnet, node_id)]
        )

    coordinator.async_register_discovery(_discovery_callback)


class PanjaAudioSwitcher(MediaPlayerEntity):
    """A Panja AS8/AS16/AMP8 audio switcher as a HA media_player entity.

    Wire protocol (Settings response):
      {"type":"event","device_type":2|10|23,"node_id":<n>,"function":2,
       "data":[<zone>,<source>,<volume>,<mute>]}

    Source select command:
      {"type":"command","device_type":2|10|23,"node_id":<n>,"function":3,
       "data":[<zone>,<source>]}

    Volume command:
      {"type":"command","device_type":2|10|23,"node_id":<n>,"function":4,
       "data":[<zone>,<volume>]}

    Entity naming and unique_id are deterministic so users can rename and
    assign a room via the HA device registry UI without losing the entity.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_supported_features = _SUPPORTED_FEATURES
    _attr_icon = "mdi:audio-video"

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

        # Default source list; in future this could be persisted per device
        self._attr_source_list: list[str] = [f"Source {i}" for i in range(8)]
        self._attr_source: str | None = None
        self._attr_volume_level: float | None = None
        self._attr_is_volume_muted: bool | None = None
        self._attr_state: MediaPlayerState = MediaPlayerState.IDLE

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Register event callback and request current settings."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Request current state from the device (zone 0 by default)
        await self._coordinator.async_send_command(
            self._device_type, self._node_id, AS_FUNCTION_GET_SETTINGS, [0]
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
        """Handle an incoming event for this audio switcher."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != AS_FUNCTION_SETTINGS:
            return

        data: list[int] = msg.get("data", [])
        # data layout: [zone, source, volume_0_255, muted_0_1]
        if len(data) < 4:
            return

        source_idx = data[1]
        volume_raw = data[2]  # 0-255
        muted = bool(data[3])

        if 0 <= source_idx < len(self._attr_source_list):
            self._attr_source = self._attr_source_list[source_idx]
        else:
            self._attr_source = str(source_idx)

        self._attr_volume_level = volume_raw / 255.0
        self._attr_is_volume_muted = muted
        self._attr_state = MediaPlayerState.IDLE
        self.async_write_ha_state()

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def async_select_source(self, source: str) -> None:
        """Switch to *source*."""
        try:
            source_idx = self._attr_source_list.index(source)
        except ValueError:
            _LOGGER.warning("panja_bridge: unknown source %r", source)
            return
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SWITCH_CHANNEL,
            [0, source_idx],
        )

    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume (0.0–1.0)."""
        volume_raw = max(0, min(255, int(volume * 255)))
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_VOLUME,
            [0, volume_raw],
        )

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute by setting volume to 0; unmute by requesting current settings."""
        if mute:
            await self.async_set_volume_level(0.0)
        else:
            await self._coordinator.async_send_command(
                self._device_type,
                self._node_id,
                AS_FUNCTION_GET_SETTINGS,
                [0],
            )
