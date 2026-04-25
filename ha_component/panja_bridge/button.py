"""Button platform — Landmark IMS/DMS keypad remote-press HA button entities.

Creates 7 HA button entities per keypad.
Also creates one reset button per announced device (PanjaDeviceResetButton).

IMS physical engraving layout (3 columns):
    [ Music    ] [ Menu Enter ] [ Up ↑   ]
    [ Intercom ] [    Off     ] [ Down ↓ ]
    [               Bar                  ]

DMS layout (LCD line-select buttons, no fixed engravings):
    [ Line 1 ] [ Line 2 ] [ Line 3 ]
    [ Line 4 ] [ Line 5 ] [ Line 6 ]
    [              Bar              ]

Pressing a HA button fires a simulated key-press to the MCU via the
KEYPAD_FUNCTION_GET_KEY_STATE command with key_state=1 (press).
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_DMS,
    DMS_BUTTON_IDS,
    DOMAIN,
    IMS_BUTTON_IDS,
    KEYPAD_DEVICE_TYPES,
    KEYPAD_FUNCTION_GET_KEY_STATE,
    KEY_STATE_PRESS,
    MANUFACTURER,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces a keypad device (IMS or DMS) 7 button entities are created,
    one per Landmark button layout position.  Additionally, one reset button
    is created for *every* announced device (any type).
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    _added: set[tuple[int, int, int]] = set()

    def _discovery_callback(announce: dict[str, Any]) -> None:
        device_type: int = announce.get("device_type", -1)
        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", -1)

        key = (device_type, subnet, node_id)
        if key in _added:
            return

        _added.add(key)
        _LOGGER.debug(
            "panja_bridge: button discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )

        new_entities: list[ButtonEntity] = []

        # --- Reset button for every device type ---
        new_entities.append(
            PanjaDeviceResetButton(coordinator, entry, device_type, subnet, node_id)
        )

        # --- Keypad buttons (IMS / DMS only) ---
        if device_type in KEYPAD_DEVICE_TYPES:
            button_ids = DMS_BUTTON_IDS if device_type == DEVICE_TYPE_DMS else IMS_BUTTON_IDS
            new_entities.extend(
                PanjaKeypardButton(
                    coordinator,
                    entry,
                    device_type,
                    subnet,
                    node_id,
                    button_id,
                    label,
                    icon,
                )
                for button_id, label, icon in button_ids
            )

        async_add_entities(new_entities)

    coordinator.async_register_discovery(_discovery_callback)


class PanjaKeypardButton(ButtonEntity):
    """A single Landmark keypad button as a HA button entity.

    Pressing the entity sends a remote key-press command (key_state=1) to
    the physical keypad MCU, which triggers the keypad's macro as if a user
    had pressed the physical button.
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
        button_id: int,
        button_label: str,
        icon: str,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._device_type = device_type
        self._subnet = subnet
        self._node_id = node_id
        self._button_id = button_id

        model_name = DEVICE_MODEL_NAMES.get(device_type, f"Device{device_type}")

        # Determine device / area name from cache
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None
        device_name = cached_name or f"Panja {model_name} {node_id}"

        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}_btn{button_id}"
        )
        self._attr_name = button_label
        self._attr_icon = icon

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
    # HA button entity interface
    # ------------------------------------------------------------------

    async def async_press(self) -> None:
        """Fire a simulated key-press to the physical keypad MCU.

        The MCU receives the same message it would from a physical button
        press (function code 0x02, [key_id, key_state=1]) and executes the
        button's configured macro.
        """
        _LOGGER.debug(
            "panja_bridge: remote press type=%d node=%d button=%d",
            self._device_type,
            self._node_id,
            self._button_id,
        )
        await self._coordinator.async_send_command(
            self._device_type,
            self._node_id,
            KEYPAD_FUNCTION_GET_KEY_STATE,
            [self._button_id, KEY_STATE_PRESS],
        )


# ===========================================================================
# PanjaDeviceResetButton — soft-reset the PHAST link for one device
# ===========================================================================

class PanjaDeviceResetButton(ButtonEntity):
    """A HA button that triggers a PHAST link reset for a single device.

    Pressing the entity sends ``{"type":"command","action":"reset_device",
    "subnet":<s>,"node_id":<n>}`` to the daemon.  The daemon unicasts
    FUNCTION_LINK_STATE{kNotLinked} to the device, which causes it to
    drop its link and re-announce via FUNCTION_VERSION.  The daemon will
    then send FUNCTION_LINK_STATE{kNormalReadyMode} back, restoring the
    link.  The connectivity binary_sensor for the device will reflect the
    intermediate Degraded → NormalReady transition.
    """

    _attr_should_poll     = False
    _attr_has_entity_name = True
    _attr_icon            = "mdi:link-variant-off"

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        entry: ConfigEntry,
        device_type: int,
        subnet: int,
        node_id: int,
    ) -> None:
        self._coordinator = coordinator
        self._device_type = device_type
        self._subnet      = subnet
        self._node_id     = node_id

        model_name = DEVICE_MODEL_NAMES.get(device_type, f"Device {device_type}")

        cache_entry    = lookup_by_node(subnet, node_id)
        cached_name    = cache_entry.get("name") if cache_entry else None
        suggested_area = cache_entry.get("area") if cache_entry else None
        device_name    = cached_name or f"Panja {model_name} {node_id}"

        self._attr_unique_id = f"panja_reset_{subnet}_{node_id}"
        self._attr_name      = "Reset Link"

        device_info_kwargs: dict = {
            "identifiers": {(DOMAIN, f"{subnet}_{node_id}")},
            "name": device_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

    async def async_press(self) -> None:
        """Send the reset_device command to the daemon."""
        _LOGGER.debug(
            "panja_bridge: reset link device_type=%d subnet=%d node_id=%d",
            self._device_type, self._subnet, self._node_id,
        )
        await self._coordinator.async_send_reset_device(self._subnet, self._node_id)
