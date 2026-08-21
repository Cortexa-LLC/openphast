"""Number platform — AS16/AS8 per-zone EQ controls (balance, bass, treble).

Each audio zone that has a :class:`~.media_player.PanjaAudioZone` entity also
gets three companion :class:`PanjaAudioZoneEQ` number entities:

- **Balance** — 0..100 (50 = centre)
- **Bass**    — 0..100 (50 = flat)
- **Treble**  — 0..100 (50 = flat)

All three entities share the same HA device as the zone media_player so they
appear grouped in the device page.

State is initialised from the :data:`~.const.AS_FUNCTION_SETTINGS` event that
the zone media_player already subscribes to.  Each number entity re-registers
for the same event so it can update independently (the media_player may be
removed without affecting the EQ entities).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AS_FUNCTION_SET_BALANCE,
    AS_FUNCTION_SET_BASS,
    AS_FUNCTION_SET_TREBLE,
    AS_FUNCTION_SETTINGS,
    AS_SETTINGS_IDX_BALANCE,
    AS_SETTINGS_IDX_BASS,
    AS_SETTINGS_IDX_TREBLE,
    AS_SETTINGS_IDX_ZONE,
    AS_SETTINGS_MIN_LEN,
    AUDIO_SWITCHER_DEVICE_TYPES,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_AS16,
    DOMAIN,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_zones

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class AsEqDescription(NumberEntityDescription):
    """Description of an AS16/AS8 EQ number entity."""

    function_code: int = 0       # Bridge function code for set command
    settings_index: int = 0      # Byte index inside FunctionAsSettings data


# Descriptions for the three EQ parameters.
_EQ_DESCRIPTIONS: tuple[AsEqDescription, ...] = (
    AsEqDescription(
        key="balance",
        name="Balance",
        icon="mdi:pan-horizontal",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=None,
        mode=NumberMode.SLIDER,
        function_code=AS_FUNCTION_SET_BALANCE,
        settings_index=AS_SETTINGS_IDX_BALANCE,
    ),
    AsEqDescription(
        key="bass",
        name="Bass",
        icon="mdi:equalizer",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=None,
        mode=NumberMode.SLIDER,
        function_code=AS_FUNCTION_SET_BASS,
        settings_index=AS_SETTINGS_IDX_BASS,
    ),
    AsEqDescription(
        key="treble",
        name="Treble",
        icon="mdi:equalizer-outline",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=None,
        mode=NumberMode.SLIDER,
        function_code=AS_FUNCTION_SET_TREBLE,
        settings_index=AS_SETTINGS_IDX_TREBLE,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EQ number entities via dynamic device discovery.

    Mirrors the media_player discovery logic: one set of EQ entities is created
    per zone when an AS8 or AS16 device is announced.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        device_type: int = announce.get("device_type", -1)
        if device_type not in AUDIO_SWITCHER_DEVICE_TYPES:
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return
        _added.add(key)

        zones_from_cache = lookup_zones(subnet, node_id)
        if zones_from_cache is not None:
            zone_iter: list[tuple[int, str]] = [
                (z["index"], z["name"]) for z in zones_from_cache
            ]
        else:
            num_zones = 16 if device_type == DEVICE_TYPE_AS16 else 8
            zone_iter = [(i, f"Zone {i}") for i in range(1, num_zones + 1)]

        entities: list[PanjaAudioZoneEQ] = []
        for zone_index, zone_name in zone_iter:
            for desc in _EQ_DESCRIPTIONS:
                entities.append(
                    PanjaAudioZoneEQ(
                        coordinator=coordinator,
                        entry=entry,
                        device_type=device_type,
                        subnet=subnet,
                        node_id=node_id,
                        zone_index=zone_index,
                        zone_name=zone_name,
                        description=desc,
                    )
                )
        async_add_entities(entities)

    coordinator.async_register_discovery(_discovery_callback)


class PanjaAudioZoneEQ(NumberEntity):
    """Number entity for a single EQ parameter (balance, bass, or treble) of an AS zone.

    Subscribes to :data:`~.const.AS_FUNCTION_SETTINGS` events to keep the
    displayed value in sync with the device state.  Commands are sent directly
    to the bridge when the value changes in HA.

    Wire protocol — SETTINGS event byte index for each parameter:
        Balance → ``data[4]``, Bass → ``data[7]``, Treble → ``data[8]``

    Wire protocol — command:
        ``[zone_index, value_0_100]``
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        entry: ConfigEntry,
        device_type: int,
        subnet: int,
        node_id: int,
        zone_index: int,
        zone_name: str,
        description: AsEqDescription,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id
        self._zone_index = zone_index
        self._zone_name = zone_name
        self.entity_description = description

        self._value: float | None = None

        type_tag = "as16" if device_type == DEVICE_TYPE_AS16 else "as8"
        self._attr_unique_id = (
            f"{entry.entry_id}_{type_tag}_s{subnet}_n{node_id}"
            f"_z{zone_index}_{description.key}"
        )
        # Name shown under the device; HA prepends the device name automatically
        # because has_entity_name=True.
        self._attr_name = f"{zone_name} {description.name}"

    async def async_added_to_hass(self) -> None:
        """Register event listener with the coordinator."""
        self._coordinator.async_register(
            self._device_type,
            self._node_id,
            self._handle_event,
        )

    async def async_will_remove_from_hass(self) -> None:
        """Deregister event listener."""
        self._coordinator.async_unregister(
            self._device_type,
            self._node_id,
            self._handle_event,
        )

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Update state from an AS_FUNCTION_SETTINGS event for this zone."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != AS_FUNCTION_SETTINGS:
            return

        data: list[int] = msg.get("data", [])
        if len(data) < AS_SETTINGS_MIN_LEN:
            return
        if data[AS_SETTINGS_IDX_ZONE] != self._zone_index:
            return

        raw = data[self.entity_description.settings_index]
        self._value = float(raw)
        self.async_write_ha_state()

    @property
    def native_value(self) -> float | None:
        """Return current EQ value (0..100)."""
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        """Send new EQ value to the device."""
        raw = round(value)
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            self.entity_description.function_code,
            [self._zone_index, raw],
        )
        # Optimistically update state
        self._value = float(raw)
        self.async_write_ha_state()

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info — same device as the zone media_player."""
        model_name = DEVICE_MODEL_NAMES.get(self._device_type, "Audio Switcher")
        return DeviceInfo(
            identifiers={(DOMAIN, f"s{self._subnet}_n{self._node_id}")},
            name=f"{model_name} (s={self._subnet} n={self._node_id})",
            manufacturer="AMX/Panja",
            model=model_name,
        )
