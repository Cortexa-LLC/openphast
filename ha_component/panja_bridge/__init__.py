"""The Panja Bridge integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_DISCOVERED_DEVICES, DEFAULT_PORT, DOMAIN
from .coordinator import PanjaBridgeCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.COVER, Platform.SWITCH, Platform.EVENT, Platform.MEDIA_PLAYER, Platform.LIGHT, Platform.TEXT, Platform.BUTTON, Platform.BINARY_SENSOR, Platform.ALARM_CONTROL_PANEL, Platform.REMOTE, Platform.NUMBER]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Panja Bridge from a config entry.

    Creates a :class:`PanjaBridgeCoordinator`, stores it under
    ``hass.data[DOMAIN][entry.entry_id]``, forwards setup to each platform,
    then starts the coordinator's TCP connection.

    The coordinator is initialised with the list of previously discovered
    devices from ``entry.options``.  After each platform has registered its
    discovery listener (via :meth:`async_setup_entry` on the platform module),
    the coordinator replays synthetic announce events for every already-known
    device so entities are created immediately on restart without waiting for
    the bridge to re-announce them.
    """
    host: str = entry.data[CONF_HOST]
    port: int = entry.data.get(CONF_PORT, DEFAULT_PORT)

    coordinator = PanjaBridgeCoordinator(hass, entry, host, port)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Forward setup to all platforms so they can register discovery listeners.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Start the TCP connection.  The coordinator will:
    #   1. Connect to the bridge.
    #   2. Send the subscribe message.
    #   3. Replay synthetic announce events for all persisted devices so
    #      platform discovery listeners receive them immediately.
    await coordinator.async_start()

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator: PanjaBridgeCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_stop()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok
