"""Coordinator for Panja Bridge: manages the asyncio TCP connection."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .const import (
    ACTION_RESET_DEVICE,
    CONF_DISCOVERED_DEVICES,
    CONF_READONLY,
    DEFAULT_PORT,
    DEVICE_MODEL_NAMES,
    LINK_STATE_NORMAL_READY,
    LINK_STATE_UNKNOWN,
    MSG_TYPE_ACK,
    MSG_TYPE_ANNOUNCE,
    MSG_TYPE_COMMAND,
    MSG_TYPE_EVENT,
    MSG_TYPE_SUBSCRIBE,
    RECONNECT_INTERVAL_MAX,
    RECONNECT_INTERVAL_MIN,
    RELAY_DEVICE_TYPES,
    RL_FUNCTION_GET_STATE,
    RL_FUNCTION_SET_STATE,
)
from .relay_state import RelayStateTracker, with_channel
from .device_names import lookup_by_node

_LOGGER = logging.getLogger(__name__)

# Type alias: (device_type, node_id) → list of subscriber callbacks
DeviceKey = tuple[int, int]
EventCallback = Callable[[dict[str, Any]], None]

# Discovery callback receives a synthetic announce-like dict:
#   {"type": "announce", "device_type": int, "subnet": int, "node_id": int}
DiscoveryCallback = Callable[[dict[str, Any]], None]

# How long to wait for a relay card to answer a state query, and how often
# to look while waiting.  A card that has never reported its bit-field
# cannot be written to safely, so the query is worth a short wait.
RELAY_STATE_QUERY_TIMEOUT = 1.0
RELAY_STATE_QUERY_POLL = 0.05


class PanjaBridgeCoordinator:
    """Manages a persistent TCP connection to the panja-bridge daemon.

    Entities register callbacks keyed by (device_type, node_id).  When the
    connection drops, the coordinator reconnects with exponential back-off and
    re-issues the ``subscribe`` message.

    Dynamic device discovery:
      - Announce messages (type="announce") are dispatched to discovery
        listeners registered via :meth:`async_register_discovery`.
      - Discovered devices are persisted in the config entry options under
        ``CONF_DISCOVERED_DEVICES`` so they survive HA restarts.
      - On reconnect the coordinator re-emits synthetic announce events for
        all already-known devices so platforms can re-register their entities.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        host: str,
        port: int = DEFAULT_PORT,
    ) -> None:
        self.hass = hass
        self.host = host
        self.port = port
        self._entry = entry

        self._callbacks: dict[DeviceKey, list[EventCallback]] = {}
        self._discovery_callbacks: list[DiscoveryCallback] = []

        # In-memory set of discovered devices: each entry is a dict with
        # keys device_type, subnet, node_id.
        self._discovered_devices: list[dict[str, Any]] = list(
            entry.options.get(CONF_DISCOVERED_DEVICES, [])
        )

        # Per-device link state: (device_type, subnet, node_id) → link_state int
        self._link_states: dict[tuple[int, int, int], int] = {}

        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task | None = None
        self._reconnect_delay: float = RECONNECT_INTERVAL_MIN
        self._connected = False
        self._stopping = False
        # Relay cards state their whole bit-field in every report, so the
        # last one seen is what a read-modify-write must build on.
        self._relay_state = RelayStateTracker()
        # One lock per relay card, so two channel changes on the same card
        # cannot interleave their read and their write.  Never pruned: one
        # lock per card ever written is bounded by the size of the
        # installation, and dropping a lock a caller might be waiting on
        # would cost more than it saves.
        self._relay_locks: dict[DeviceKey, asyncio.Lock] = {}
        # Cards already asked for their field, so entities sharing a card
        # do not each send the same query.
        self._relay_queried: set[DeviceKey] = set()

    # ------------------------------------------------------------------
    # Public API – lifecycle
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

    # ------------------------------------------------------------------
    # Public API – event subscription (per device)
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Public API – discovery subscription
    # ------------------------------------------------------------------

    @callback
    def async_register_discovery(self, cb: DiscoveryCallback) -> None:
        """Register *cb* to be called when a new device is announced.

        The callback receives a dict:
          {"type": "announce", "device_type": int, "subnet": int, "node_id": int}

        The coordinator immediately replays all already-known devices so the
        caller sees them without waiting for the next connection cycle.
        """
        self._discovery_callbacks.append(cb)
        # Replay already-discovered devices
        for device in self._discovered_devices:
            self.hass.loop.call_soon_threadsafe(cb, dict(device))

    @callback
    def async_unregister_discovery(self, cb: DiscoveryCallback) -> None:
        """Remove a previously registered discovery callback."""
        try:
            self._discovery_callbacks.remove(cb)
        except ValueError:
            pass

    # ------------------------------------------------------------------
    # Public API – commands
    # ------------------------------------------------------------------

    async def async_send_command(
        self,
        device_type: int,
        node_id: int,
        function_code: int,
        data: list[int],
    ) -> bool:
        """Send a command JSON message to the daemon.

        Returns True only if the bytes reached the socket.  No-op returning
        False when readonly mode is enabled in the config entry options, or
        when the link to the daemon is down -- a caller that records what it
        commanded must not record a command the hardware never saw.
        """
        if self._entry.options.get(CONF_READONLY, False):
            _LOGGER.debug(
                "readonly mode: suppressed command device_type=%d node_id=%d fn=0x%02x",
                device_type, node_id, function_code,
            )
            return False
        msg = {
            "type": "command",
            "device_type": device_type,
            "node_id": node_id,
            "function": function_code,
            "data": data,
        }
        return await self._async_send(msg)

    async def async_send_reset_device(self, subnet: int, node_id: int) -> None:
        """Send a reset_device command to the daemon for the given subnet/node.

        This unicasts FUNCTION_LINK_STATE{kNotLinked} to the device, causing
        it to drop its link and re-announce via FUNCTION_VERSION.

        No-op when readonly mode is enabled.
        """
        if self._entry.options.get(CONF_READONLY, False):
            _LOGGER.debug(
                "readonly mode: suppressed reset_device subnet=%d node_id=%d",
                subnet, node_id,
            )
            return
        msg = {
            "type": MSG_TYPE_COMMAND,
            "action": ACTION_RESET_DEVICE,
            "subnet": subnet,
            "node_id": node_id,
        }
        await self._async_send(msg)

    def get_link_state(self, device_type: int, subnet: int, node_id: int) -> int:
        """Return the last-known link state for the given device.

        Returns LINK_STATE_UNKNOWN if no announce has been seen yet.
        """
        return self._link_states.get((device_type, subnet, node_id), LINK_STATE_UNKNOWN)

    def relay_bits(self, device_type: int, node_id: int) -> int:
        """Return a relay card's last-known bit-field, or 0 if never reported.

        Callers changing one channel must start from this and flip a single
        bit: the wire byte is absolute, so anything it omits is switched off.
        """
        return self._relay_state.relay_bits_for(device_type, node_id)

    async def async_relay_bits(self, device_type: int, node_id: int) -> int:
        """Return a relay card's bit-field, querying the card if unknown.

        :meth:`relay_bits` answers 0 for a card that has never reported, and
        0 is not a safe base for a read-modify-write: Set Relays is absolute,
        so building a command on 0 switches off every other load on the card.
        A card with no entity of its own -- a cover's card need not have a
        switch entity -- may never have reported, so ask it and wait briefly
        for the answer.

        Falls back to 0 with a warning if the card stays silent: refusing to
        operate a garage door outright is the worse failure, but it should
        not happen quietly.
        """
        if self._relay_state.known(device_type, node_id):
            return self._relay_state.relay_bits_for(device_type, node_id)

        if self._entry.options.get(CONF_READONLY, False):
            # Readonly mode drops every outgoing message, this query
            # included, so no answer can arrive -- and the Set Relays this
            # exists to make safe is dropped too, so there is nothing to
            # make safe.  Waiting would stall each press for nothing.
            return self._relay_state.relay_bits_for(device_type, node_id)

        await self.async_send_command(
            device_type, node_id, RL_FUNCTION_GET_STATE, []
        )
        for _ in range(int(RELAY_STATE_QUERY_TIMEOUT / RELAY_STATE_QUERY_POLL)):
            await asyncio.sleep(RELAY_STATE_QUERY_POLL)
            if self._relay_state.known(device_type, node_id):
                return self._relay_state.relay_bits_for(device_type, node_id)

        _LOGGER.warning(
            "panja_bridge: relay card device_type=%s node_id=%s has never "
            "reported its relay field; building the command from 0, which "
            "switches off any other load on that card",
            device_type,
            node_id,
        )
        # Deliberately not noted as 0: that would record a field the card
        # never reported, and a later write would build on it as though the
        # card had answered.  The field becomes known either when the card
        # reports or when a write records what it commanded.
        return self._relay_state.relay_bits_for(device_type, node_id)

    async def async_request_relay_state(
        self, device_type: int, node_id: int
    ) -> None:
        """Ask a relay card for its field, at most once per card.

        Several entities can share one card -- three garage doors on one
        RL8 -- and each adds itself to Home Assistant separately, so
        without this start-up sends one identical query per entity.  One
        answer populates the field for all of them.

        Skipped entirely for a card that has already reported.  The set is
        cleared on reconnect, since a query can die with its connection.
        """
        key: DeviceKey = (int(device_type), int(node_id))
        if key in self._relay_queried or self._relay_state.known(
            device_type, node_id
        ):
            return
        self._relay_queried.add(key)
        await self.async_send_command(
            device_type, node_id, RL_FUNCTION_GET_STATE, []
        )

    async def async_write_relay_channel(
        self, device_type: int, node_id: int, channel: int, on: bool
    ) -> int:
        """Set or clear one relay channel and return the field commanded.

        Set Relays carries one absolute bit-field byte, so changing a
        single channel means read-modify-write: take the card's field,
        flip one bit, send the result.  This is the only place that
        sequence lives, so the cover and switch platforms cannot drift
        apart on it.

        The whole sequence is held under a per-card lock.  Two coroutines
        that read the same field before either command is recorded would
        each compute an absolute byte from it, and the second to reach the
        wire would clear the first one's bit -- two garage doors on one
        card, opened by the same scene, is enough to hit that.
        """
        key: DeviceKey = (int(device_type), int(node_id))
        lock = self._relay_locks.setdefault(key, asyncio.Lock())
        async with lock:
            base = await self.async_relay_bits(device_type, node_id)
            field = with_channel(base, channel, on)
            sent = await self.async_send_command(
                device_type, node_id, RL_FUNCTION_SET_STATE, [field]
            )
            if sent:
                # Record what was commanded: the card's echo can arrive
                # after the next write has read the field, and a read of
                # the pre-write value would compute a byte undoing this
                # one.  A report from the card still overrides this.
                #
                # Only when it actually went out.  A command dropped
                # because the link was down would otherwise be recorded as
                # the card's state, and every later write would build on a
                # field the hardware never had.
                self._relay_state.note(device_type, node_id, field)
            return field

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
                self.host,
                self.port,
                exc,
                self._reconnect_delay,
            )
            self._schedule_reconnect()
            return

        self._connected = True
        self._reconnect_delay = RECONNECT_INTERVAL_MIN
        _LOGGER.info("panja_bridge: connected to %s:%d", self.host, self.port)

        # Tell the daemon what devices we care about
        await self._async_send_subscribe()

        # Nothing we think we know about a relay card survives the gap.
        await self._async_resync_relay_cards()

        # Re-emit synthetic announce events for all persisted devices so that
        # platforms which registered their discovery listener before the
        # (re)connect can recreate their entities.
        await self._async_replay_discovered_devices()

        # Start background read loop
        self._read_task = self.hass.loop.create_task(self._async_read_loop())

    async def _async_resync_relay_cards(self) -> None:
        """Forget every tracked relay field and ask the cards again.

        Called on every (re)connect.  While the link was down the bus
        carried on without us: another controller may have changed a card,
        and a write of ours may have been dropped on the way out.  Either
        way the tracked field is a guess, and the next read-modify-write
        would build an absolute byte on it -- switching off, or back on,
        whatever else that card carries.

        Asks about the cards we have reason to care about: those that have
        reported, and those we have written to.  Any card missed here is
        still asked on demand by :meth:`async_relay_bits` before a write.
        """
        cards = set(self._relay_state.cards()) | set(self._relay_locks)
        self._relay_state.forget_all()
        self._relay_queried.clear()
        for device_type, node_id in sorted(cards):
            await self.async_request_relay_state(device_type, node_id)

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

    async def _async_send(self, msg: dict[str, Any]) -> bool:
        """Serialise *msg* to newline-delimited JSON and write it.

        Returns False if nothing went out -- the link was down, or the
        write failed part way.  Both were silent before, which let a
        caller believe a command had reached the hardware.
        """
        if not self._writer:
            _LOGGER.debug("panja_bridge: send skipped – not connected")
            return False
        try:
            line = json.dumps(msg, separators=(",", ":")) + "\n"
            self._writer.write(line.encode())
            await self._writer.drain()
        except OSError as exc:
            _LOGGER.error("panja_bridge: send error – %s", exc)
            await self._handle_disconnect()
            return False
        return True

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

    async def _async_replay_discovered_devices(self) -> None:
        """Re-emit synthetic announce events for all persisted devices.

        Called after (re)connect so platforms that have already registered
        their discovery listener re-receive the announce and re-create
        entities if needed.  Platforms are responsible for de-duplicating
        (i.e., not adding the same entity twice).
        """
        for device in list(self._discovered_devices):
            announce = dict(device)
            announce["type"] = MSG_TYPE_ANNOUNCE
            for cb in list(self._discovery_callbacks):
                self.hass.loop.call_soon_threadsafe(cb, announce)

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
        """Parse one JSON line and dispatch to entity callbacks or discovery."""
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

        if msg_type == MSG_TYPE_ANNOUNCE:
            await self._async_handle_announce(msg)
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

        # Track relay fields for every relay card on the bus, not just those
        # with entities: a cover's card may have no switch entity, and a Set
        # Relays sent by another controller still restates the full field.
        if int(device_type) in RELAY_DEVICE_TYPES:
            if msg.get("function") in (RL_FUNCTION_SET_STATE, RL_FUNCTION_GET_STATE):
                relay_data = msg.get("data") or []
                if relay_data:
                    self._relay_state.note(device_type, node_id, relay_data[0])

        for cb in list(self._callbacks.get(key, [])):
            self.hass.loop.call_soon_threadsafe(cb, msg)

    async def _async_handle_announce(self, msg: dict[str, Any]) -> None:
        """Handle an announce message from the bridge.

        Persists the device if not already known, then notifies all discovery
        listeners.

        Expected message format:
          {"type": "announce", "device_type": int, "subnet": int, "node_id": int}
        """
        device_type = msg.get("device_type")
        subnet = msg.get("subnet")
        node_id = msg.get("node_id")

        if device_type is None or node_id is None:
            _LOGGER.debug("panja_bridge: announce missing fields: %r", msg)
            return

        # Use subnet=1 as the default when not provided
        if subnet is None:
            subnet = 1

        device_type = int(device_type)
        subnet = int(subnet)
        node_id = int(node_id)

        if device_type not in DEVICE_MODEL_NAMES:
            _LOGGER.debug(
                "panja_bridge: announce for unknown device_type %d – ignoring",
                device_type,
            )
            return

        # Check if this device is already known
        already_known = any(
            d["device_type"] == device_type
            and d["subnet"] == subnet
            and d["node_id"] == node_id
            for d in self._discovered_devices
        )

        if not already_known:
            device_record: dict[str, Any] = {
                "device_type": device_type,
                "subnet": subnet,
                "node_id": node_id,
            }
            self._discovered_devices.append(device_record)
            await self._async_persist_devices()

            # Enrich log with human-readable name from device cache
            cache_entry = lookup_by_node(subnet, node_id)
            device_label = (
                cache_entry.get("name")
                if cache_entry
                else f"subnet={subnet} node_id={node_id}"
            )
            area_label = cache_entry.get("area", "—") if cache_entry else "—"
            _LOGGER.info(
                "panja_bridge: discovered new device type=%d (%s) subnet=%d node_id=%d"
                " — %r (area: %s)",
                device_type,
                DEVICE_MODEL_NAMES.get(device_type, "unknown"),
                subnet,
                node_id,
                device_label,
                area_label,
            )

        # Notify all discovery listeners (even for already-known devices so
        # platforms that restarted mid-session can catch up)
        link_state = int(msg.get("link_state", LINK_STATE_UNKNOWN))
        announce = {
            "type": MSG_TYPE_ANNOUNCE,
            "device_type": device_type,
            "subnet": subnet,
            "node_id": node_id,
            "link_state": link_state,
        }

        # Keep a live link_state map so entities can query the current state.
        device_key = (device_type, subnet, node_id)
        self._link_states[device_key] = link_state

        for cb in list(self._discovery_callbacks):
            self.hass.loop.call_soon_threadsafe(cb, announce)

    async def _async_persist_devices(self) -> None:
        """Persist the current discovered device list to config entry options."""
        new_options = dict(self._entry.options)
        new_options[CONF_DISCOVERED_DEVICES] = list(self._discovered_devices)
        self.hass.config_entries.async_update_entry(self._entry, options=new_options)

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
        # Exponential back-off, capped at RECONNECT_INTERVAL_MAX
        self._reconnect_delay = min(
            self._reconnect_delay * 2, RECONNECT_INTERVAL_MAX
        )

    @callback
    def _async_reconnect_cb(self, _now: Any) -> None:
        """Callback from async_call_later that kicks off a reconnect."""
        if not self._stopping:
            self.hass.loop.create_task(self._async_connect())
