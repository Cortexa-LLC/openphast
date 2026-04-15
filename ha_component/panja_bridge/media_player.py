"""Media player platform — AS8/AS16 audio switchers as HA media_player entities."""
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
    DOMAIN,
    DEVICE_TYPE_AS8,
    DEVICE_TYPE_AS16,
    AS_FUNCTION_GET_SETTINGS,
    AS_FUNCTION_SETTINGS,
    AS_FUNCTION_SWITCH_CHANNEL,
    AS_FUNCTION_SET_VOLUME,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)

# Supported features for an AS zone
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
    """Set up Panja audio switcher media_player entities from a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    as_configs: list[dict[str, Any]] = entry.options.get("audio_switcher_devices", [])
    entities = [
        PanjaAudioZone(
            coordinator=coordinator,
            device_type=cfg["device_type"],
            node_id=cfg["node_id"],
            zone=cfg.get("zone", 0),
            name=cfg.get("name", f"Audio Zone {cfg['node_id']}/{cfg.get('zone', 0)}"),
            unique_id=f"{entry.entry_id}_{cfg['device_type']}_{cfg['node_id']}_{cfg.get('zone', 0)}",
            source_list=cfg.get("source_list", []),
        )
        for cfg in as_configs
    ]
    async_add_entities(entities)


class PanjaAudioZone(MediaPlayerEntity):
    """One zone on a Panja AS8/AS16 audio switcher.

    Wire protocol (Settings response):
      {"type":"event","device_type":23|34,"node_id":<n>,"function":2,
       "data":[<zone>,<source>,<volume>,<mute>]}

    Source select command:
      {"type":"command","device_type":23|34,"node_id":<n>,"function":3,
       "data":[<zone>,<source>]}

    Volume command:
      {"type":"command","device_type":23|34,"node_id":<n>,"function":4,
       "data":[<zone>,<volume>]}
    """

    _attr_should_poll = False
    _attr_supported_features = _SUPPORTED_FEATURES

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        device_type: int,
        node_id: int,
        zone: int,
        name: str,
        unique_id: str,
        source_list: list[str],
    ) -> None:
        self._coordinator = coordinator
        self._device_type = device_type
        self._node_id = node_id
        self._zone = zone
        self._attr_name = name
        self._attr_unique_id = unique_id
        self._attr_source_list = source_list if source_list else [f"Source {i}" for i in range(8)]
        self._attr_source: str | None = None
        self._attr_volume_level: float | None = None
        self._attr_is_volume_muted: bool | None = None
        self._attr_state: MediaPlayerState = MediaPlayerState.IDLE

    @property
    def device_info(self) -> DeviceInfo:
        model = "AS8" if self._device_type == DEVICE_TYPE_AS8 else "AS16"
        return DeviceInfo(
            identifiers={(DOMAIN, f"{model.lower()}_{self._node_id}")},
            name=f"Panja {model} #{self._node_id}",
            manufacturer="Panja",
            model=model,
        )

    async def async_added_to_hass(self) -> None:
        """Register callback and request current settings."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Request current state
        await self._coordinator.async_send_command(
            self._device_type, self._node_id, AS_FUNCTION_GET_SETTINGS, [self._zone]
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unregister event callback."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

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
        if data[0] != self._zone:
            return

        source_idx = data[1]
        volume_raw = data[2]   # 0-255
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
        """Switch zone to *source*."""
        try:
            source_idx = self._attr_source_list.index(source)
        except ValueError:
            _LOGGER.warning("panja_bridge: unknown source %r", source)
            return
        await self._coordinator.async_send_command(
            self._device_type, self._node_id,
            AS_FUNCTION_SWITCH_CHANNEL, [self._zone, source_idx]
        )

    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume (0.0–1.0) on this zone."""
        volume_raw = max(0, min(255, int(volume * 255)))
        await self._coordinator.async_send_command(
            self._device_type, self._node_id,
            AS_FUNCTION_SET_VOLUME, [self._zone, volume_raw]
        )

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute/unmute by setting volume to 0 or restoring last known level."""
        if mute:
            await self.async_set_volume_level(0.0)
        else:
            await self._coordinator.async_send_command(
                self._device_type, self._node_id,
                AS_FUNCTION_GET_SETTINGS, [self._zone]
            )
