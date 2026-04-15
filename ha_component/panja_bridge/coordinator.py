"""Coordinator for Panja Bridge: manages the asyncio TCP connection."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .const import (
    DEFAULT_PORT,
    MSG_TYPE_EVENT,
    MSG_TYPE_SUBSCRIBE,
    MSG_TYPE_ACK,
    RECONNECT_INTERVAL_MIN,
    RECONNECT_INTERVAL_MAX,
)

_LOGGER = logging.getLogger(__name__)

# Type alias: (device_type, node_id) → list of subscriber callbacks
DeviceKey = tuple[int, int]
EventCallback = Callable[[dict[str, Any]], None]


class PanjaBridgeCoordinator:
    """Manages a persistent TCP connection to the panja-bridge daemon.

    Entities register callbacks keyed by (device_type, node_id).  When the
    connection drops, the coordinator reconnects with exponential back-off and
    re-issues the ``subscribe`` message.
    """

    def __init__(self, hass: HomeAssistant, host: str, port: int = DEFAULT_PORT) -> None:
        self.hass = hass
        self.host = host
        self.port = port

        self._callbacks: dict[DeviceKey, list[EventCallback]] = {}
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task | None = None
        self._reconnect_delay: float = RECONNECT_INTERVAL_MIN
        self._connected = False
        self._stopping = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def async_start(self) -> None:
        """Open the TCP connection and start the read loop."""
        self._stopping = False
        await self._async_connect()

    async def async_stop(self) -> None:
        """Close the TCP connection and cancel background tasks."""
        self._stopping = True
        if self._read_task and not self._read_task.done():
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
        await self._async_close()

    @callback
    def async_register(self, device_type: int, node_id: int, cb: EventCallback) -> None:
        """Register *cb* to be called when an event for (device_type, node_id) arrives."""
        key: DeviceKey = (device_type, node_id)
        self._callbacks.setdefault(key, []).append(cb)

    @callback
    def async_unregister(self, device_type: int, node_id: int, cb: EventCallback) -> None:
        """Remove a previously registered callback."""
        key: DeviceKey = (device_type, node_id)
        listeners = self._callbacks.get(key, [])
        try:
            listeners.remove(cb)
        except ValueError:
            pass

    async def async_send_command(self, device_type: int, node_id: int,
                                  function_code: int, data: list[int]) -> None:
        """Send a command JSON message to the daemon."""
        msg = {
            "type": "command",
            "device_type": device_type,
            "node_id": node_id,
            "function": function_code,
            "data": data,
        }
        await self._async_send(msg)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _async_connect(self) -> None:
        """Attempt to open the TCP connection; schedule reconnect on failure."""
        try:
            self._reader, self._writer = await asyncio.open_connection(
                self.host, self.port
            )
        except OSError as exc:
            _LOGGER.warning(
                "panja_bridge: cannot connect to %s:%d – %s; retry in %.0fs",
                self.host, self.port, exc, self._reconnect_delay,
            )
            self._schedule_reconnect()
            return

        self._connected = True
        self._reconnect_delay = RECONNECT_INTERVAL_MIN
        _LOGGER.info("panja_bridge: connected to %s:%d", self.host, self.port)

        # Tell the daemon what devices we care about
        await self._async_send_subscribe()

        # Start background read loop
        self._read_task = self.hass.loop.create_task(self._async_read_loop())

    async def _async_close(self) -> None:
        """Close the TCP writer if it is open."""
        self._connected = False
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except OSError:
                pass
            finally:
                self._writer = None
                self._reader = None

    async def _async_send(self, msg: dict[str, Any]) -> None:
        """Serialise *msg* to newline-delimited JSON and write it."""
        if not self._writer:
            _LOGGER.debug("panja_bridge: send skipped – not connected")
            return
        try:
            line = json.dumps(msg, separators=(",", ":")) + "\n"
            self._writer.write(line.encode())
            await self._writer.drain()
        except OSError as exc:
            _LOGGER.error("panja_bridge: send error – %s", exc)
            await self._handle_disconnect()

    async def _async_send_subscribe(self) -> None:
        """Send a subscribe message listing all registered (device_type, node_id) pairs."""
        devices = [
            {"device_type": dt, "node_id": nid}
            for (dt, nid) in self._callbacks
        ]
        if not devices:
            return
        msg = {"type": MSG_TYPE_SUBSCRIBE, "devices": devices}
        await self._async_send(msg)

    async def _async_read_loop(self) -> None:
        """Read newline-delimited JSON from the daemon and dispatch events."""
        assert self._reader is not None
        try:
            while True:
                line = await self._reader.readline()
                if not line:
                    _LOGGER.warning("panja_bridge: connection closed by daemon")
                    break
                await self._async_dispatch(line.decode().strip())
        except (asyncio.IncompleteReadError, OSError) as exc:
            if not self._stopping:
                _LOGGER.warning("panja_bridge: read error – %s", exc)
        except asyncio.CancelledError:
            return

        if not self._stopping:
            await self._handle_disconnect()

    async def _async_dispatch(self, raw: str) -> None:
        """Parse one JSON line and invoke the matching entity callbacks."""
        if not raw:
            return
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            _LOGGER.debug("panja_bridge: malformed message: %r", raw)
            return

        msg_type = msg.get("type")
        if msg_type == MSG_TYPE_ACK:
            return
        if msg_type != MSG_TYPE_EVENT:
            _LOGGER.debug("panja_bridge: unknown message type %r", msg_type)
            return

        device_type = msg.get("device_type")
        node_id = msg.get("node_id")
        if device_type is None or node_id is None:
            _LOGGER.debug("panja_bridge: event missing device_type/node_id: %r", msg)
            return

        key: DeviceKey = (int(device_type), int(node_id))
        for cb in list(self._callbacks.get(key, [])):
            self.hass.loop.call_soon_threadsafe(cb, msg)

    async def _handle_disconnect(self) -> None:
        """Triggered on unexpected disconnect; initiates reconnect loop."""
        await self._async_close()
        if not self._stopping:
            self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        """Schedule a reconnect attempt after the current back-off delay."""
        delay = self._reconnect_delay
        _LOGGER.info("panja_bridge: reconnecting in %.0fs", delay)
        async_call_later(self.hass, delay, self._async_reconnect_cb)
        self._reconnect_delay = min(self._reconnect_delay * 2, RECONNECT_INTERVAL_MAX)

    @callback
    def _async_reconnect_cb(self, _now: Any) -> None:
        """Callback fired by async_call_later to trigger reconnect."""
        self.hass.loop.create_task(self._async_connect())
