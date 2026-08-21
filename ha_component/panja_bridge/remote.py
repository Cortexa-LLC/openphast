"""Remote platform — Panja IROUT/TCC IR output cards as HA remote entities.

Each announced IROUT (device_type=8) or TCC (device_type=24) card becomes one
``PanjaRemote`` entity.  The entity exposes the standard HA remote interface:

  send_command(command)   — fire one stored IR code slot on the device
  turn_on / turn_off      — no-op stubs (IR devices have no on/off state)

Protocol
--------
**TCC** (device_type=24):
  Uses ``FUNCTION_CODE_TCC_EMIT_RESIDENT = 0x05``.
  Payload: ``[target_ir_code, 0]``
    - ``target_ir_code`` — 0-indexed resident code slot (integer).
    - Second byte 0 means "emit as stored" (single-shot, not continuous).

**IROUT** (device_type=8):
  Uses ``FUNCTION_CODE_IROUT_PULSE_CODE = 0x01``.
  Payload: ``[output_byte]``
    - ``output_byte`` encodes generator (bit 0) and port (bits 1-4).
    - For a simple channel number N (1-8) the output byte is ``N << 1``.
  The bridge daemon appends the resident Pronto IR data stored for that
  output zone; this module only passes the channel selector.

Discovery
---------
The platform registers a discovery listener with the coordinator.  When the
bridge announces a device with device_type 8 (IROUT) or 24 (TCC) one
``PanjaRemote`` entity is created for that device.

Known devices (from Landmark project):
  IROUT — Exterior cage (CF-1): Kenwood 6 Disk CD changer
  IROUT — Media cage (CF-2): Optoma HD27 projector
  TCC   — Family Room PHAST TV node: TV, DVD, Receiver
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.remote import RemoteEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_DISCOVERED_DEVICES,
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_IROUT,
    DEVICE_TYPE_TCC,
    DOMAIN,
    MANUFACTURER,
    FUNCTION_CODE_TCC_EMIT_RESIDENT,
    FUNCTION_CODE_IROUT_PULSE_CODE,
)
from .coordinator import PanjaBridgeCoordinator
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up remote entities via dynamic device discovery.

    Registers a discovery listener with the coordinator.  When the bridge
    announces an IROUT (type=8) or TCC (type=24) device one ``PanjaRemote``
    entity is created for that card.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Track which (device_type, subnet, node_id) tuples we have already added
    # so that a device re-announcing on reconnect doesn't create duplicates.
    _added: set[tuple[int, int, int]] = set()

    @callback
    def _discovery_callback(announce: dict[str, Any]) -> None:
        device_type: int = announce.get("device_type", -1)
        if device_type not in (DEVICE_TYPE_IROUT, DEVICE_TYPE_TCC):
            return

        subnet: int = announce.get("subnet", 1)
        node_id: int = announce.get("node_id", 0)
        key = (device_type, subnet, node_id)

        if key in _added:
            return
        _added.add(key)

        _LOGGER.debug(
            "panja_bridge: remote discovery – type=%d subnet=%d node_id=%d",
            device_type,
            subnet,
            node_id,
        )
        async_add_entities(
            [PanjaRemote(coordinator, entry, device_type, subnet, node_id)]
        )

    coordinator.async_register_discovery(_discovery_callback)

    # Replay already-announced devices (bridge may have connected before this
    # platform was set up).
    discovered: list[dict[str, Any]] = entry.data.get(CONF_DISCOVERED_DEVICES, [])
    for dev in discovered:
        _discovery_callback(dev)


class PanjaRemote(RemoteEntity):
    """HA remote entity for a Panja IROUT or TCC IR output card.

    Exposes ``send_command`` to fire a stored IR code slot on the device.
    ``turn_on`` / ``turn_off`` are accepted but are no-ops — IR output cards
    have no meaningful power state.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = None  # entity name derives from the device name only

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

        # Stable unique ID: entry_id + device coordinates
        self._attr_unique_id = (
            f"{entry.entry_id}_{device_type}_{subnet}_{node_id}"
        )

        # Enrich name and area from the device cache when available
        cache_entry = lookup_by_node(subnet, node_id)
        cached_name: str | None = cache_entry.get("name") if cache_entry else None
        suggested_area: str | None = cache_entry.get("area") if cache_entry else None

        self._attr_name = cached_name or f"Panja {model_name} {node_id}"

        device_info_kwargs: dict = {
            "identifiers": {
                (DOMAIN, f"{entry.entry_id}_{device_type}_{subnet}_{node_id}")
            },
            "name": self._attr_name,
            "manufacturer": MANUFACTURER,
            "model": model_name,
        }
        if suggested_area:
            device_info_kwargs["suggested_area"] = suggested_area

        self._attr_device_info = DeviceInfo(**device_info_kwargs)

        # IR output cards default to "on" (they are always ready)
        self._attr_is_on = True

    # ------------------------------------------------------------------
    # HA remote interface
    # ------------------------------------------------------------------

    async def async_turn_on(self, **kwargs: Any) -> None:
        """No-op: IR output cards have no power state."""
        self._attr_is_on = True

    async def async_turn_off(self, **kwargs: Any) -> None:
        """No-op: IR output cards have no power state."""
        self._attr_is_on = False

    async def async_send_command(self, command: list[str], **kwargs: Any) -> None:
        """Fire one or more stored IR code slots on the device.

        Parameters
        ----------
        command:
            List of command strings.  Each string must be parseable as a
            non-negative integer representing the resident IR code slot (for
            TCC) or the output channel index (for IROUT).

        TCC (device_type=24)
        --------------------
        Sends ``FUNCTION_CODE_TCC_EMIT_RESIDENT`` (0x05) with payload
        ``[slot, 0]`` where *slot* is the 0-indexed resident code number stored
        in the TCC flash and 0 means "emit as stored / single-shot".

        IROUT (device_type=8)
        ---------------------
        Sends ``FUNCTION_CODE_IROUT_PULSE_CODE`` (0x01) with payload
        ``[output_byte]`` where *output_byte* encodes the output channel as
        ``channel_index << 1`` (bits 1-4 = port, bit 0 = generator 0).
        The bridge daemon uses the channel to look up and transmit the
        corresponding resident Pronto IR data.
        """
        for cmd in command:
            try:
                slot = int(cmd)
            except (ValueError, TypeError):
                _LOGGER.warning(
                    "panja_bridge: remote send_command – ignoring non-integer "
                    "command %r for device_type=%d node_id=%d",
                    cmd,
                    self._device_type,
                    self._node_id,
                )
                continue

            if slot < 0:
                _LOGGER.warning(
                    "panja_bridge: remote send_command – slot %d is negative, "
                    "skipping for device_type=%d node_id=%d",
                    slot,
                    self._device_type,
                    self._node_id,
                )
                continue

            if self._device_type == DEVICE_TYPE_TCC:
                # EMIT_RESIDENT: [target_ir_code, 0] — 0 = emit as stored
                data = [slot, 0]
                function_code = FUNCTION_CODE_TCC_EMIT_RESIDENT
            else:
                # PULSE_CODE: [output_byte] — output_byte = channel << 1
                # Bit 0 = generator (0), bits 1-4 = port (channel index)
                output_byte = (slot & 0x0F) << 1
                data = [output_byte]
                function_code = FUNCTION_CODE_IROUT_PULSE_CODE

            _LOGGER.debug(
                "panja_bridge: remote send_command type=%d node=%d fn=0x%02x "
                "slot=%d data=%s",
                self._device_type,
                self._node_id,
                function_code,
                slot,
                data,
            )
            await self._coordinator.async_send_command(
                self._device_type,
                self._node_id,
                function_code,
                data,
            )
