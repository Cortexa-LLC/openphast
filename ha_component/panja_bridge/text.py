"""Text platform — IMS/DMS keypad LCD display as a HA text entity.

Allows sending arbitrary multi-line text to a Panja IMS or DMS keypad LCD
using the DISPLAY_INFORMATION command (function code 0x06).

LCD packet format (derived from Premise PanjaDriver.cpp):
    DMS: for each line: [font_byte][justify_byte][text_chars...][0x0a]
    IMS: for each line: [justify_byte][text_chars...][0x0a]
    After all lines: [0x00] (EOT)
    Blank line padding: [0xDD][0x20][0x0a] (small font + space + newline)

Function codes:
    0x06 — FUNCTION_CODE_DMS_DISPLAY_INFORMATION (send text)
    0x09 — FUNCTION_CODE_DMS_FILL_SCREEN (clear screen, payload [0x00])
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_DMS,
    DOMAIN,
    DMS_FONT_LARGE,
    DMS_FONT_SMALL,
    FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
    FUNCTION_CODE_DMS_FILL_SCREEN,
    JUSTIFY_CENTER,
    JUSTIFY_LEFT,
    JUSTIFY_RIGHT,
    KEYPAD_DEVICE_TYPES,
    MANUFACTURER,
    MAX_PACKET_LENGTH,
    MSG_TYPE_EVENT,
    PHAST_DEVICE_DMS_MENULINECOUNT,
    PHAST_DEVICE_IMS_MENULINECOUNT,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up text entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces a keypad device (IMS or DMS) the listener creates a
    :class:`PanjaKeypardDisplay` entity and adds it to HA.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    _added: set[tuple[int, int, int]] = set()

    def _discovery_callback(announce: dict[str, Any]) -> None:
        device_type: int = announce.get("device_type", -1)
        if device_type not in KEYPAD_DEVICE_TYPES:
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return

        _added.add(key)
        _LOGGER.debug(
            "panja_bridge: text discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )
        async_add_entities(
            [PanjaKeypardDisplay(coordinator, entry, device_type, subnet, node_id)]
        )

    coordinator.async_register_discovery(_discovery_callback)


def _encode_display_payload(
    text: str,
    device_type: int,
) -> list[int]:
    """Encode a multi-line string into an IMS/DMS display payload.

    Lines are separated by ``\\n``.  Lines are padded / truncated to the
    device's menu line count.  Total payload is capped at
    ``MAX_PACKET_LENGTH`` bytes.

    Args:
        text: Display text.  Use ``\\n`` to separate lines.
        device_type: DEVICE_TYPE_DMS or DEVICE_TYPE_IMS constant.

    Returns:
        Flat list of byte values suitable for passing to
        ``coordinator.async_send_command``.
    """
    is_dms = device_type == DEVICE_TYPE_DMS
    menu_line_count = (
        PHAST_DEVICE_DMS_MENULINECOUNT if is_dms else PHAST_DEVICE_IMS_MENULINECOUNT
    )

    lines = text.split("\n")

    payload: list[int] = []

    for i in range(menu_line_count):
        if i < len(lines):
            line_text = lines[i]
        else:
            line_text = ""

        if line_text:
            encoded = list(line_text.encode("latin-1", errors="replace"))
        else:
            # Blank line padding: small font + space (DMS) or just space (IMS)
            encoded = [0x20]

        if is_dms:
            if line_text:
                # DMS default: large font + right justify
                line_bytes = [DMS_FONT_LARGE, JUSTIFY_RIGHT] + encoded + [0x0A]
            else:
                # DMS blank line: small font + space + EOL
                line_bytes = [DMS_FONT_SMALL, 0x20, 0x0A]
        else:
            if line_text:
                # IMS default: left justify (no font byte)
                line_bytes = [JUSTIFY_LEFT] + encoded + [0x0A]
            else:
                # IMS blank line: left justify + space + EOL
                line_bytes = [JUSTIFY_LEFT, 0x20, 0x0A]

        payload.extend(line_bytes)

    # EOT marker
    payload.append(0x00)

    # Enforce hard packet length cap (leave some room for the wrapper)
    if len(payload) > MAX_PACKET_LENGTH - 8:
        payload = payload[: MAX_PACKET_LENGTH - 8]
        # Ensure EOT is still present
        if payload[-1] != 0x00:
            payload.append(0x00)

    return payload


class PanjaKeypardDisplay(TextEntity):
    """A Panja IMS/DMS keypad LCD as a HA text entity.

    Writing a value to this entity sends the text to the physical keypad
    display via the DISPLAY_INFORMATION command.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_mode = TextMode.TEXT
    _attr_native_min = 0
    _attr_native_max = 120  # safe multi-line limit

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

        # Determine device / area name from cache
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None
        device_name = cached_name or f"Panja {model_name} {node_id}"

        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}_display"
        )
        self._attr_name = "Display"
        self._attr_native_value = ""

        device_info_kwargs: dict = {
            "identifiers": {(DOMAIN, f"{entry.entry_id}_{device_type}_{subnet}_{node_id}")},
            "name": device_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

    # ------------------------------------------------------------------
    # HA text entity interface
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to inbound display events from the daemon."""
        self._coordinator.async_register(
            self._device_type, self._node_id, self._handle_display_event
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from display events when entity is removed."""
        self._coordinator.async_unregister(
            self._device_type, self._node_id, self._handle_display_event
        )

    def _handle_display_event(self, message: dict) -> None:
        """Handle an inbound display event from the daemon.

        The daemon emits events for kDisplayInformation (FC=0x06) and
        kFillScreen (FC=0x09) packets captured from MCU→keypad traffic.

        For kDisplayInformation the message contains a ``lines`` list of
        strings.  For kFillScreen the ``lines`` list is absent/empty —
        the display was cleared.
        """
        if message.get("type") != MSG_TYPE_EVENT:
            return

        fn = message.get("function")
        if fn == FUNCTION_CODE_DMS_FILL_SCREEN:
            # Screen cleared — reset state to empty.
            self._attr_native_value = ""
            self.async_write_ha_state()
        elif fn == FUNCTION_CODE_DMS_DISPLAY_INFORMATION:
            lines = message.get("lines")
            if lines is None:
                return
            self._attr_native_value = "\n".join(lines)
            self.async_write_ha_state()

    @property
    def native_value(self) -> str | None:
        """Return the last text value sent to the display."""
        return self._attr_native_value

    async def async_set_value(self, value: str) -> None:
        """Send *value* to the keypad LCD display.

        The string is split on newline characters, encoded per the IMS/DMS
        wire format, and dispatched via the coordinator.
        """
        payload = _encode_display_payload(value, self._device_type)
        _LOGGER.debug(
            "panja_bridge: sending display payload to type=%d node=%d len=%d",
            self._device_type,
            self._node_id,
            len(payload),
        )
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            FUNCTION_CODE_DMS_DISPLAY_INFORMATION,
            payload,
        )
        self._attr_native_value = value
        self.async_write_ha_state()

    async def async_clear_display(self) -> None:
        """Clear the keypad LCD (fill screen with black)."""
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            FUNCTION_CODE_DMS_FILL_SCREEN,
            [0x00],
        )
        self._attr_native_value = ""
        self.async_write_ha_state()
