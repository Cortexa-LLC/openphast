"""Media player platform — AS8/AS16 audio switchers as HA media_player entities.

Each output zone of an AS8 or AS16 audio switcher is exposed as a separate
:class:`PanjaAudioZone` entity.  This mirrors how :mod:`binary_sensor` creates
one entity per IN7 contact rather than one entity per device.

Zone names are looked up from the example device cache via
:func:`~.device_names.lookup_zones`.  When no cache data is available the
platform falls back to generic names ("Zone 1", "Zone 2", …) using the
hardware maximum (16 for AS16, 8 for AS8).
"""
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
    AS_FUNCTION_SET_VOLUME,
    AS_FUNCTION_SWITCH_CHANNEL,
    AS_SETTINGS_IDX_BALANCE,
    AS_SETTINGS_IDX_BASS,
    AS_SETTINGS_IDX_LOUDNESS,
    AS_SETTINGS_IDX_MUTE,
    AS_SETTINGS_IDX_SOURCE,
    AS_SETTINGS_IDX_TREBLE,
    AS_SETTINGS_IDX_VOLUME,
    AS_SETTINGS_IDX_ZONE,
    AS_SETTINGS_MIN_LEN,
    AUDIO_SWITCHER_DEVICE_TYPES,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_AS16,
    DEVICE_TYPE_AS8,
    DOMAIN,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_zones

_LOGGER = logging.getLogger(__name__)

# Supported features for each audio zone
_SUPPORTED_FEATURES = (
    MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
)

# Maximum number of output zones per device type when no cache data is available.
_AS16_DEFAULT_NUM_ZONES = 16
_AS8_DEFAULT_NUM_ZONES = 8


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up media_player entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces an audio device (AS8 or AS16) the listener looks up zone names
    from the device cache and creates one :class:`PanjaAudioZone` entity per
    output zone.  Entities are de-duplicated by tracking which
    (device_type, subnet, node_id) tuples have already been added in this
    session.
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

        # Determine the list of (zone_index, zone_name) tuples.
        # zone_index is 1-based to match the cache and the wire protocol.
        zones_from_cache = lookup_zones(subnet, node_id)
        if zones_from_cache is not None:
            zone_iter = [(z["index"], z["name"]) for z in zones_from_cache]
            _LOGGER.info(
                "panja_bridge: AS%s found at s=%d n=%d — adding %d audio zones"
                " (from cache)",
                "16" if device_type == DEVICE_TYPE_AS16 else "8",
                subnet,
                node_id,
                len(zone_iter),
            )
        else:
            # No cache data — fall back to generic zone names.
            num_zones = (
                _AS16_DEFAULT_NUM_ZONES
                if device_type == DEVICE_TYPE_AS16
                else _AS8_DEFAULT_NUM_ZONES
            )
            zone_iter = [(i, f"Zone {i}") for i in range(1, num_zones + 1)]
            _LOGGER.info(
                "panja_bridge: AS%s found at s=%d n=%d — adding %d audio zones"
                " (no cache, using defaults)",
                "16" if device_type == DEVICE_TYPE_AS16 else "8",
                subnet,
                node_id,
                num_zones,
            )

        entities = [
            PanjaAudioZone(coordinator, entry, device_type, subnet, node_id, zone_index, zone_name)
            for zone_index, zone_name in zone_iter
        ]
        async_add_entities(entities)

    # async_register_discovery replays already-discovered devices automatically.
    coordinator.async_register_discovery(_discovery_callback)


class PanjaAudioZone(MediaPlayerEntity):
    """Media player entity for a single output zone of an AS8 or AS16 audio switcher.

    Each zone represents one output channel (speaker zone) in the audio matrix.
    The entity subscribes to :data:`~.const.AS_FUNCTION_SETTINGS` events from
    the coordinator and only processes those where ``data[0]`` matches this
    zone's 1-based index.

    Wire protocol — event data layout for AS_FUNCTION_SETTINGS (FunctionAsSettings, 12 bytes):
        ``[zone, input_L, input_R, volume, balance, ch_vol_L, ch_vol_R, bass, treble, loudness, mute_L, mute_R]``

    Wire protocol — command data layout:
        :data:`~.const.AS_FUNCTION_SWITCH_CHANNEL`:  ``[zone_index, source_idx]``
        :data:`~.const.AS_FUNCTION_SET_VOLUME`:      ``[zone_index, volume_0_100]``
        :data:`~.const.AS_FUNCTION_SET_BALANCE`:     ``[zone_index, balance_0_100]``
        :data:`~.const.AS_FUNCTION_SET_BASS`:        ``[zone_index, bass_0_100]``
        :data:`~.const.AS_FUNCTION_SET_TREBLE`:      ``[zone_index, treble_0_100]``
        :data:`~.const.AS_FUNCTION_SET_LOUDNESS`:    ``[zone_index, 0_or_1]``
        :data:`~.const.AS_FUNCTION_SET_MUTE`:        ``[zone_index, 0_or_100]``

    EQ state is published as attributes so companion number/switch entities
    (PanjaAudioZoneEQ, PanjaAudioZoneLoudness, PanjaAudioZoneMute) can read it.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_supported_features = _SUPPORTED_FEATURES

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
        """Initialise the audio zone entity.

        Args:
            coordinator: The shared :class:`~.coordinator.PanjaBridgeCoordinator`.
            entry: The config entry that owns this entity.
            device_type: Numeric device type (e.g. :data:`~.const.DEVICE_TYPE_AS16`).
            subnet: PHAST subnet number of the device.
            node_id: PHAST node ID of the device.
            zone_index: 1-based output zone index (matches the cache and wire protocol).
            zone_name: Human-readable zone name (e.g. "Grill Room").
        """
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id
        self._zone_index = zone_index
        self._zone_name = zone_name

        # State
        self._source: str | None = None
        self._source_list: list[str] = []
        self._volume: float | None = None  # 0.0–1.0
        self._muted: bool = False
        self._attr_state: MediaPlayerState = MediaPlayerState.IDLE

        # EQ state (raw 0..100 device values; None until first SETTINGS event)
        self._balance: int | None = None   # 0..100, 50 = centre
        self._bass: int | None = None      # 0..100, 50 = flat
        self._treble: int | None = None    # 0..100, 50 = flat
        self._loudness: bool = False       # True = loudness on

        # Request initial settings from the device on startup.
        # Unique ID: <entry_id>_as<type>_s<subnet>_n<node>_z<zone>
        type_tag = "as16" if device_type == DEVICE_TYPE_AS16 else "as8"
        self._attr_unique_id = (
            f"{entry.entry_id}_{type_tag}_s{subnet}_n{node_id}_z{zone_index}"
        )
        self._attr_name = zone_name

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator events and request initial state."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_event
        )
        # Ask the device to report its current settings.
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_GET_SETTINGS,
            [self._zone_index],
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from coordinator events."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # MediaPlayerEntity properties
    # ------------------------------------------------------------------

    @property
    def state(self) -> MediaPlayerState:
        """Return the state of this audio zone."""
        return self._attr_state

    @property
    def volume_level(self) -> float | None:
        """Return the volume level (0.0–1.0)."""
        return self._volume

    @property
    def is_volume_muted(self) -> bool:
        """Return True when the zone is muted."""
        return self._muted

    @property
    def source(self) -> str | None:
        """Return the current source name."""
        return self._source

    @property
    def source_list(self) -> list[str]:
        """Return the list of available source names."""
        return self._source_list

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    async def async_select_source(self, source: str) -> None:
        """Route *source* to this zone."""
        if source not in self._source_list:
            _LOGGER.warning("PanjaAudioZone: unknown source %r", source)
            return
        source_idx = self._source_list.index(source)
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SWITCH_CHANNEL,
            [self._zone_index, source_idx],
        )

    async def async_set_volume_level(self, volume: float) -> None:
        """Set zone volume (0.0–1.0 → 0–100)."""
        raw = round(volume * 100)
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_VOLUME,
            [self._zone_index, raw],
        )

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute the zone via the dedicated AS mute function."""
        from .const import AS_FUNCTION_SET_MUTE  # avoid circular at module level
        mute_value = 100 if mute else 0
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            AS_FUNCTION_SET_MUTE,
            [self._zone_index, mute_value],
        )

    # ------------------------------------------------------------------
    # Event handler
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle an incoming event for this audio zone.

        Only processes :data:`~.const.AS_FUNCTION_SETTINGS` events whose
        ``data[0]`` matches this zone's index.

        Full 12-byte SETTINGS payload (``FunctionAsSettings`` struct):
            ``[zone, input_L, input_R, volume, balance, ch_vol_L, ch_vol_R, bass, treble, loudness, mute_L, mute_R]``
        """
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != AS_FUNCTION_SETTINGS:
            return

        data: list[int] = msg.get("data", [])
        if len(data) < AS_SETTINGS_MIN_LEN:
            return

        # Filter: only handle events for this zone.
        if data[AS_SETTINGS_IDX_ZONE] != self._zone_index:
            return

        source_idx = data[AS_SETTINGS_IDX_SOURCE]    # data[1]  left input channel
        volume_raw = data[AS_SETTINGS_IDX_VOLUME]     # data[3]  0..100
        muted      = bool(data[AS_SETTINGS_IDX_MUTE]) # data[10] left mute (0=off)

        # EQ fields
        self._balance  = data[AS_SETTINGS_IDX_BALANCE]  # data[4]  0..100
        self._bass     = data[AS_SETTINGS_IDX_BASS]      # data[7]  0..100
        self._treble   = data[AS_SETTINGS_IDX_TREBLE]    # data[8]  0..100
        self._loudness = bool(data[AS_SETTINGS_IDX_LOUDNESS])  # data[9]

        # Map source index to name.
        if self._source_list and 0 <= source_idx < len(self._source_list):
            self._source = self._source_list[source_idx]
        else:
            self._source = None

        self._volume = volume_raw / 100.0
        self._muted = muted
        self._attr_state = (
            MediaPlayerState.IDLE if muted else MediaPlayerState.PLAYING
        )
        self.async_write_ha_state()

    # ------------------------------------------------------------------
    # EQ state accessors (used by companion number / switch entities)
    # ------------------------------------------------------------------

    @property
    def eq_balance(self) -> int | None:
        """Balance value 0..100 (50 = centre); None until first SETTINGS event."""
        return self._balance

    @property
    def eq_bass(self) -> int | None:
        """Bass value 0..100 (50 = flat); None until first SETTINGS event."""
        return self._bass

    @property
    def eq_treble(self) -> int | None:
        """Treble value 0..100 (50 = flat); None until first SETTINGS event."""
        return self._treble

    @property
    def eq_loudness(self) -> bool:
        """True if loudness compensation is enabled."""
        return self._loudness

    # ------------------------------------------------------------------
    # DeviceInfo — all zones share one HA device entry per AS module
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the AS8/AS16 module."""
        model_name = DEVICE_MODEL_NAMES.get(self._device_type, "Audio Switcher")
        return DeviceInfo(
            identifiers={(DOMAIN, f"s{self._subnet}_n{self._node_id}")},
            name=f"{model_name} (s={self._subnet} n={self._node_id})",
            manufacturer="AMX/Panja",
            model=model_name,
        )

