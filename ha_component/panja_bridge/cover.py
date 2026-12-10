"""Cover platform — Panja garage door entities.

Each garage door is controlled via an RL8 relay output (momentary pulse) and
its open/closed state is reported by an IN7 contact input.

Discovery
---------
The platform registers a discovery callback with the coordinator.  When an IN7
device announces (device_type=6), the platform looks up the contacts for that
IN7 in the device cache and creates one ``PanjaGarageDoor`` entity per contact
whose ``device_class`` is ``garage_door``.

The matching RL8 relay channel is found by searching all cached RL8 devices
for a channel whose name matches the contact name (e.g. "Garage Door 1").
This requires no hardcoded subnet/node: any RL8 device in the cache can supply
relay channels for garage doors.

Protocol
--------
Contact state:
    IN7 emits a kContactState (FC=0x02) event with a 1-byte bitmask.
    Bit N (0-based) represents the state of contact N+1.
    1 = contact closed (door closed); 0 = open (door open).

Relay pulse (open/close toggle):
    RL8 command — RL_FUNCTION_SET_STATE (FC=0x01), data=[relay_bit_field].
    The byte is ONE absolute bit-field over the card's relays, not a
    channel/state pair: bit 0 is relay 1.  Every relay the byte leaves
    clear is switched off, so pulsing one door is a read-modify-write on
    the card's current field — a card can carry unrelated loads such
    as gas fireplace valves alongside the doors.
    ``open_cover`` and ``close_cover`` both send ON then OFF (momentary toggle).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.components.cover import CoverDeviceClass, CoverEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_IN7,
    DEVICE_TYPE_RL8,
    DOMAIN,
    IN7_FUNCTION_CONTACT_STATE,
    MANUFACTURER,
    MSG_TYPE_EVENT,
    RL_FUNCTION_GET_STATE,
    RL_FUNCTION_SET_STATE,
)
from .coordinator import PanjaBridgeCoordinator
from .relay_state import with_channel
from .device_names import find_relay_channel_by_name, lookup_by_node, lookup_contacts

_LOGGER = logging.getLogger(__name__)

# Pulse duration for relay toggle (seconds)
_RELAY_PULSE_SECS = 0.5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up cover entities via dynamic device discovery.

    Registers a discovery callback for IN7 devices.  When an IN7 announces,
    the cache is consulted for ``garage_door`` contacts, which are paired with
    RL8 relay channels by matching channel names across all cached RL8 devices.
    """
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Track already-added (subnet, node_id) pairs to prevent duplicate entities.
    added_keys: set[tuple[int, int]] = set()

    @callback
    def _on_announce(msg: dict[str, Any]) -> None:
        """Handle device-announce; create cover entities for garage IN7 contacts."""
        if msg.get("device_type") != DEVICE_TYPE_IN7:
            return

        subnet: int = msg.get("subnet", 0)
        node_id: int = msg.get("node_id", 0)
        key = (subnet, node_id)

        if key in added_keys:
            return
        added_keys.add(key)

        contacts = lookup_contacts(subnet, node_id)
        if not contacts:
            _LOGGER.debug(
                "Cover: no contacts found for IN7 s=%d n=%d — skipping",
                subnet,
                node_id,
            )
            return

        entities: list[PanjaGarageDoor] = []
        for contact in contacts:
            if contact.get("device_class") != "garage_door":
                continue

            contact_idx = contact["index"] - 1  # convert 1-based cache index → 0-based bitmask
            contact_name: str = contact["name"]

            # Pair by name: search all cached RL8 devices for a channel with the same name.
            relay_info = find_relay_channel_by_name(contact_name)
            if relay_info is None:
                _LOGGER.warning(
                    "Cover: no RL8 channel named %r found in device cache — "
                    "skipping garage door entity for contact %d",
                    contact_name,
                    contact_idx,
                )
                continue

            rl8_subnet, rl8_node, relay_channel = relay_info

            entities.append(
                PanjaGarageDoor(
                    coordinator=coordinator,
                    in7_subnet=subnet,
                    in7_node=node_id,
                    contact_idx=contact_idx,
                    rl8_subnet=rl8_subnet,
                    rl8_node=rl8_node,
                    relay_channel=relay_channel,
                    name=contact_name,
                )
            )
            _LOGGER.debug(
                "Cover: created PanjaGarageDoor %r "
                "(IN7 s=%d n=%d contact=%d → RL8 s=%d n=%d channel=%d)",
                contact_name,
                subnet,
                node_id,
                contact_idx,
                rl8_subnet,
                rl8_node,
                relay_channel,
            )

        if entities:
            async_add_entities(entities)

    coordinator.async_register_discovery(_on_announce)


class PanjaGarageDoor(CoverEntity):
    """A Panja garage door cover entity.

    State is derived from an IN7 contact input (bitmask bit).
    Open/close actions send a momentary relay pulse via an RL8 channel.
    """

    _attr_should_poll = False
    _attr_has_entity_name = False  # name is the full entity name
    _attr_device_class = CoverDeviceClass.GARAGE

    def __init__(
        self,
        coordinator: PanjaBridgeCoordinator,
        in7_subnet: int,
        in7_node: int,
        contact_idx: int,
        rl8_subnet: int,
        rl8_node: int,
        relay_channel: int,
        name: str,
    ) -> None:
        self._coordinator   = coordinator
        self._in7_subnet    = in7_subnet
        self._in7_node      = in7_node
        self._contact_idx   = contact_idx   # 0-based bitmask bit position
        self._rl8_subnet    = rl8_subnet
        self._rl8_node      = rl8_node
        self._relay_channel = relay_channel  # 1-based channel index for RL8 command

        self._attr_name      = name
        self._attr_unique_id = (
            f"{DOMAIN}_cover_in7_s{in7_subnet}_n{in7_node}_contact{contact_idx}"
        )
        self._attr_available = False
        self._is_closed: bool | None = None

    # ------------------------------------------------------------------
    # HA lifecycle
    # ------------------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Subscribe to IN7 contact events and ask the RL8 for its field.

        The pulse is a read-modify-write over the card's bit-field, and on a
        card carrying only covers nothing else ever asks for that field: a
        cover registers for IN7 events, not RL8 ones.  Querying here means
        the first press already has the real field to build on instead of
        falling back to 0 and clearing the card's other relays.  The
        coordinator records the reply centrally (see its ``_async_dispatch``),
        so this entity needs no RL8 callback of its own.
        """
        self._coordinator.async_register(
            DEVICE_TYPE_IN7, self._in7_node, self._handle_contact_event
        )
        await self._coordinator.async_send_command(
            DEVICE_TYPE_RL8,
            self._rl8_node,
            RL_FUNCTION_GET_STATE,
            [],
        )

    async def async_will_remove_from_hass(self) -> None:
        """Unsubscribe from IN7 events on removal."""
        self._coordinator.async_unregister(
            DEVICE_TYPE_IN7, self._in7_node, self._handle_contact_event
        )

    # ------------------------------------------------------------------
    # Cover state
    # ------------------------------------------------------------------

    @property
    def is_closed(self) -> bool | None:
        """Return True if the door is closed, False if open, None if unknown."""
        return self._is_closed

    # ------------------------------------------------------------------
    # Cover actions
    # ------------------------------------------------------------------

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the garage door by pulsing the relay."""
        await self._relay_pulse()

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the garage door by pulsing the relay (same toggle action)."""
        await self._relay_pulse()

    async def _relay_pulse(self) -> None:
        """Pulse this door's relay without disturbing the rest of the card.

        Set Relays takes one absolute bit-field byte, so both halves of the
        pulse are built from the card's current field: energise this channel
        on top of it, then clear just this channel from the field as it
        stands when the pulse ends.  Sending a bare channel bit would switch
        off every other load on the card.
        """
        base = await self._coordinator.async_relay_bits(
            DEVICE_TYPE_RL8, self._rl8_node
        )
        await self._coordinator.async_send_command(
            DEVICE_TYPE_RL8,
            self._rl8_node,
            RL_FUNCTION_SET_STATE,
            [with_channel(base, self._relay_channel, True)],
        )
        await asyncio.sleep(_RELAY_PULSE_SECS)
        # Re-read rather than reuse ``base``: the relay is held for half a
        # second, and anything that restates the card's field in that window
        # -- another controller switching a different load -- would be
        # reverted by releasing from the pre-pulse snapshot.
        current = self._coordinator.relay_bits(DEVICE_TYPE_RL8, self._rl8_node)
        await self._coordinator.async_send_command(
            DEVICE_TYPE_RL8,
            self._rl8_node,
            RL_FUNCTION_SET_STATE,
            [with_channel(current, self._relay_channel, False)],
        )

    # ------------------------------------------------------------------
    # Event handler
    # ------------------------------------------------------------------

    @callback
    def _handle_contact_event(self, msg: dict[str, Any]) -> None:
        """Handle a kContactState event from the IN7 module.

        The event carries a 1-byte bitmask; bit N (0-based) represents the
        state of contact N+1.  1 = closed; 0 = open.
        """
        if msg.get("type") != MSG_TYPE_EVENT:
            return
        if msg.get("function") != IN7_FUNCTION_CONTACT_STATE:
            return

        raw_data: list[int] = msg.get("data", [])
        if not raw_data:
            _LOGGER.warning(
                "Cover: IN7 s=%d n=%d: empty contact-state payload",
                self._in7_subnet,
                self._in7_node,
            )
            return

        contact_mask: int = raw_data[0]
        self._is_closed = bool(contact_mask & (1 << self._contact_idx))
        self._attr_available = True
        self.async_write_ha_state()

        _LOGGER.debug(
            "Cover: contact %d (%s): %s (mask=0x%02x)",
            self._contact_idx,
            self._attr_name,
            "CLOSED" if self._is_closed else "OPEN",
            contact_mask,
        )

    # ------------------------------------------------------------------
    # DeviceInfo — all contacts on the same IN7 share one HA device
    # ------------------------------------------------------------------

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the IN7 module."""
        dev = lookup_by_node(self._in7_subnet, self._in7_node)
        model_name = DEVICE_MODEL_NAMES.get(DEVICE_TYPE_IN7, "IN7")
        return DeviceInfo(
            identifiers={(DOMAIN, f"in7_s{self._in7_subnet}_n{self._in7_node}")},
            name=dev["name"] if dev else f"IN7 s{self._in7_subnet} n{self._in7_node}",
            manufacturer=MANUFACTURER,
            model=model_name,
            suggested_area=dev.get("area") if dev else None,
        )
