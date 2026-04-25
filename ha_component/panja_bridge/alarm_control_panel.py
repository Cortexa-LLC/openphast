"""Alarm control panel platform — Apex Destiny 6100 security panel.

A single AlarmControlPanel entity is created for each discovered Apex 6100
(PHAST device type=122).  The entity decodes arm/disarm system-status events
from the same FC=0x04 (kSerialData) stream used by the zone binary sensors
and exposes them as HA alarm states:

    disarmed     ← MT "16" (Disarm / Open)
    armed_away   ← MT "18" (Arm to Away)
    armed_home   ← MT "19" (Arm to Home / Stay)
    armed_night  ← MT "1D" (Arm to Night)

Zone fault/restore events (MT "2B"/"2C") are passed through without affecting
the panel state — they are handled exclusively by the binary_sensor platform.

On power-up the Apex panel does not report its current state, so the entity
starts as unavailable until the first arm/disarm event arrives.

Outbound commands (arm/disarm) are sent via FC=0x01 (kSerialWrite) as a
sequence of individual keypress packets, each with the format:
    [0x00, key_byte, 0x0D, 0x0A]
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    CodeFormat,
)
from homeassistant.components.alarm_control_panel.const import AlarmControlPanelState
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    APEX6100_FUNCTION_SERIAL_DATA,
    APEX6100_FUNCTION_SERIAL_WRITE,
    APEX6100_KEY_ARM,
    APEX6100_KEY_HOME,
    APEX6100_KEY_NIGHT,
    APEX6100_MT_ARMED_AWAY,
    APEX6100_MT_ARMED_HOME,
    APEX6100_MT_ARMED_NIGHT,
    APEX6100_MT_DISARMED,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_APEX6100,
    DOMAIN,
    MSG_TYPE_EVENT,
)
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)

# MT codes that this entity cares about — zone events are filtered out.
_ARM_DISARM_MTS: frozenset[str] = (
    APEX6100_MT_DISARMED
    | APEX6100_MT_ARMED_AWAY
    | APEX6100_MT_ARMED_HOME
    | APEX6100_MT_ARMED_NIGHT
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Apex Destiny 6100 alarm control panel entity from a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    added_keys: set[tuple[int, int]] = set()  # (subnet, node_id) already added

    @callback
    def _on_announce(msg: dict[str, Any]) -> None:
        if msg.get("device_type") != DEVICE_TYPE_APEX6100:
            return

        subnet  = int(msg.get("subnet",  0))
        node_id = int(msg.get("node_id", 0))
        key     = (subnet, node_id)

        if key in added_keys:
            return
        added_keys.add(key)

        _LOGGER.info(
            "Apex Destiny 6100 alarm panel found at s=%d n=%d — adding alarm entity",
            subnet, node_id,
        )
        async_add_entities([Apex6100AlarmPanel(coordinator, subnet, node_id)])

    coordinator.async_register_discovery(_on_announce)


class Apex6100AlarmPanel(AlarmControlPanelEntity):
    """Alarm control panel entity for an Apex Destiny 6100 security panel.

    Tracks system arm/disarm state from inbound kSerialData (FC=0x04) events
    and sends arm/disarm commands as individual keypress packets via kSerialWrite
    (FC=0x01).
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Alarm"

    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_AWAY
        | AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_NIGHT
    )
    _attr_code_format = CodeFormat.NUMBER
    _attr_code_arm_required = True

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        subnet: int,
        node_id: int,
    ) -> None:
        self._coordinator = coordinator
        self._subnet      = subnet
        self._node_id     = node_id

        self._attr_unique_id = (
            f"{DOMAIN}_apex6100_s{subnet}_n{node_id}_alarm"
        )
        self._attr_available    = False   # Unavailable until first arm/disarm event.
        self._alarm_state: AlarmControlPanelState | None = None

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to serial-data events once the entity is added to HA."""
        self._coordinator.async_register(
            DEVICE_TYPE_APEX6100, self._node_id, self._handle_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe when the entity is removed."""
        self._coordinator.async_unregister(
            DEVICE_TYPE_APEX6100, self._node_id, self._handle_event
        )

    # ------------------------------------------------------------------
    # AlarmControlPanelEntity interface
    # ------------------------------------------------------------------

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        """Return the current alarm state."""
        return self._alarm_state

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm the panel by sending the user code as individual keypresses."""
        if not code:
            return
        await self._async_send_keysequence(str(code))

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm Away: send code digits then the Arm key ('A')."""
        if not code:
            return
        await self._async_send_keysequence(str(code), APEX6100_KEY_ARM)

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Arm Home/Stay: send code digits then the Home key ('H')."""
        if not code:
            return
        await self._async_send_keysequence(str(code), APEX6100_KEY_HOME)

    async def async_alarm_arm_night(self, code: str | None = None) -> None:
        """Arm Night: send code digits then the Night key ('N')."""
        if not code:
            return
        await self._async_send_keysequence(str(code), APEX6100_KEY_NIGHT)

    # ------------------------------------------------------------------
    # Event handler
    # ------------------------------------------------------------------

    @callback
    def _handle_event(self, msg: dict[str, Any]) -> None:
        """Handle a kSerialData event; update state for arm/disarm MT codes."""
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != APEX6100_FUNCTION_SERIAL_DATA:
            return

        raw_data: list[int] = msg.get("data", [])
        if len(raw_data) < 23:
            _LOGGER.warning(
                "Apex 6100 alarm s=%d n=%d: short payload (%d bytes, need 23)",
                self._subnet, self._node_id, len(raw_data),
            )
            return

        # ASCII chars start at index 1 (skip leading 0x00 byte); MT at [4:6].
        ascii_str = bytes(raw_data[1:21]).decode("ascii", errors="ignore")
        mt = ascii_str[4:6]

        if mt not in _ARM_DISARM_MTS:
            return  # Zone fault/restore or unrecognised event — ignore.

        if mt in APEX6100_MT_DISARMED:
            new_state = AlarmControlPanelState.DISARMED
        elif mt in APEX6100_MT_ARMED_AWAY:
            new_state = AlarmControlPanelState.ARMED_AWAY
        elif mt in APEX6100_MT_ARMED_HOME:
            new_state = AlarmControlPanelState.ARMED_HOME
        else:  # APEX6100_MT_ARMED_NIGHT
            new_state = AlarmControlPanelState.ARMED_NIGHT

        self._alarm_state    = new_state
        self._attr_available = True
        self.async_write_ha_state()

        _LOGGER.debug(
            "Apex 6100 alarm s=%d n=%d: MT=%s → %s",
            self._subnet, self._node_id, mt, new_state,
        )

    # ------------------------------------------------------------------
    # DeviceInfo — shares the HA device entry with the zone binary sensors
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info; uses same identifier as zone binary sensors."""
        model_name = DEVICE_MODEL_NAMES.get(DEVICE_TYPE_APEX6100, "Apex 6100")
        return DeviceInfo(
            identifiers={(DOMAIN, f"apex6100_s{self._subnet}_n{self._node_id}")},
            name=f"Apex Destiny 6100 (s={self._subnet} n={self._node_id})",
            manufacturer="Ademco/Honeywell",
            model=model_name,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _async_send_keysequence(
        self,
        code: str,
        action_key: int | None = None,
    ) -> None:
        """Send *code* digit by digit, optionally followed by *action_key*.

        Each keypress is a separate FC=0x01 (kSerialWrite) packet:
            [0x00, key_byte, CR, LF]
        """
        chars: list[int] = [ord(c) for c in code]
        if action_key is not None:
            chars.append(action_key)

        for key_byte in chars:
            await self._coordinator.async_send_command(
                DEVICE_TYPE_APEX6100,
                self._node_id,
                APEX6100_FUNCTION_SERIAL_WRITE,
                [0x00, key_byte, 0x0D, 0x0A],
            )
