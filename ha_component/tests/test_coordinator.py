"""Tests for the PanjaBridgeCoordinator."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from panja_bridge.coordinator import PanjaBridgeCoordinator
from panja_bridge.const import (
    CONF_READONLY,
    DEVICE_TYPE_RL6,
    DEVICE_TYPE_IMS,
    KEYPAD_FUNCTION_GET_KEY_STATE,
    MSG_TYPE_EVENT,
    MSG_TYPE_SUBSCRIBE,
    RL_FUNCTION_GET_STATE,
    RL_FUNCTION_SET_STATE,
)


class MockStreamReader:
    """Minimal asyncio.StreamReader mock that yields lines on demand."""

    def __init__(self, lines: list[bytes]) -> None:
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        for line in lines:
            self._queue.put_nowait(line)
        self._queue.put_nowait(b"")  # EOF sentinel

    async def readline(self) -> bytes:
        return await self._queue.get()


class MockStreamWriter:
    """Minimal asyncio.StreamWriter mock."""

    def __init__(self) -> None:
        self.written: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written.append(data)

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        pass


def _make_entry() -> MagicMock:
    """Return a mock ConfigEntry with options support."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.options = {}
    return entry


def make_mock_hass(loop: asyncio.AbstractEventLoop) -> MagicMock:
    """Return a lightweight HomeAssistant mock for coordinator tests."""
    mock = MagicMock()
    mock.loop = loop

    # call_soon_threadsafe: invoke the callback immediately in tests
    def call_soon(cb, *args):
        cb(*args)

    mock.loop.call_soon_threadsafe = call_soon

    # Use the real loop.create_task — do NOT replace it (causes recursion)
    mock.loop.create_task = loop.create_task
    return mock


# ---------------------------------------------------------------------------
# Connection tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_coordinator_connects_and_subscribes():
    """Coordinator should open a connection and send subscribe on start."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)

    reader = MockStreamReader([])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    coord.async_register(DEVICE_TYPE_RL6, 1, lambda m: None)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert writer.written, "Expected at least one write (subscribe)"
    first_msg = json.loads(writer.written[0].decode().rstrip("\n"))
    assert first_msg["type"] == MSG_TYPE_SUBSCRIBE
    assert {"device_type": DEVICE_TYPE_RL6, "node_id": 1} in first_msg["devices"]


@pytest.mark.asyncio
async def test_coordinator_no_subscribe_when_no_callbacks():
    """If no entities are registered, subscribe should not be sent."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)

    reader = MockStreamReader([])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert not writer.written, "Should not write subscribe with no callbacks"


@pytest.mark.asyncio
async def test_coordinator_reconnects_on_failure():
    """On connection failure, coordinator should schedule a reconnect."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    reconnect_scheduled = []

    def fake_call_later(ha, delay, cb):
        reconnect_scheduled.append(delay)

    with patch("asyncio.open_connection", side_effect=OSError("refused")):
        with patch(
            "panja_bridge.coordinator.async_call_later",
            fake_call_later,
        ):
            await coord.async_start()

    assert reconnect_scheduled, "Expected a reconnect to be scheduled"
    assert reconnect_scheduled[0] == 2  # RECONNECT_INTERVAL_MIN


# ---------------------------------------------------------------------------
# Event dispatching tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_event_dispatched_to_registered_callback():
    """Events for registered (device_type, node_id) should reach callbacks."""
    event_line = json.dumps({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 1,
        "function": 1,
        "data": [0, 1],
    }) + "\n"

    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([event_line.encode()])
    writer = MockStreamWriter()

    received = []
    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    coord.async_register(DEVICE_TYPE_RL6, 1, received.append)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert len(received) == 1
    assert received[0]["device_type"] == DEVICE_TYPE_RL6
    assert received[0]["data"] == [0, 1]


@pytest.mark.asyncio
async def test_event_not_dispatched_to_wrong_node():
    """Events for a different node_id should NOT reach the callback."""
    event_line = json.dumps({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 99,   # different node
        "function": 1,
        "data": [0, 1],
    }) + "\n"

    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([event_line.encode()])
    writer = MockStreamWriter()

    received = []
    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    coord.async_register(DEVICE_TYPE_RL6, 1, received.append)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert received == []


@pytest.mark.asyncio
async def test_malformed_json_does_not_crash():
    """Garbage lines should be silently ignored."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([b"not-json\n", b"also bad\n"])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()


# ---------------------------------------------------------------------------
# Register / unregister tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unregister_removes_callback():
    """After unregister, callback should no longer receive events."""
    event_line = json.dumps({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": 1,
        "function": 1,
        "data": [0, 1],
    }) + "\n"

    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([event_line.encode()])
    writer = MockStreamWriter()

    received = []

    def cb(msg):
        received.append(msg)

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    coord.async_register(DEVICE_TYPE_RL6, 1, cb)
    coord.async_unregister(DEVICE_TYPE_RL6, 1, cb)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert received == []


# ---------------------------------------------------------------------------
# Send command tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_send_command_writes_json():
    """async_send_command should write a valid JSON command line."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    coord.async_register(DEVICE_TYPE_RL6, 1, lambda m: None)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        writer.written.clear()  # clear subscribe
        await coord.async_send_command(DEVICE_TYPE_RL6, 1, 0x01, [0, 1])
        await coord.async_stop()

    assert len(writer.written) == 1
    msg = json.loads(writer.written[0].decode().rstrip("\n"))
    assert msg["type"] == "command"
    assert msg["device_type"] == DEVICE_TYPE_RL6
    assert msg["node_id"] == 1
    assert msg["function"] == 0x01
    assert msg["data"] == [0, 1]


# ---------------------------------------------------------------------------
# async_send_reset_device
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_send_reset_device_writes_json():
    """async_send_reset_device should write a valid JSON reset_device command."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        writer.written.clear()
        await coord.async_send_reset_device(subnet=2, node_id=7)
        await coord.async_stop()

    assert len(writer.written) == 1
    msg = json.loads(writer.written[0].decode().rstrip("\n"))
    assert msg["type"] == "command"
    assert msg["action"] == "reset_device"
    assert msg["subnet"] == 2
    assert msg["node_id"] == 7


@pytest.mark.asyncio
async def test_send_reset_device_suppressed_in_readonly_mode():
    """async_send_reset_device must be a no-op in readonly mode."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([])
    writer = MockStreamWriter()

    entry = _make_entry()
    entry.options = {"readonly": True}
    coord = PanjaBridgeCoordinator(hass, entry, "localhost", 4196)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        writer.written.clear()
        await coord.async_send_reset_device(subnet=2, node_id=7)
        await coord.async_stop()

    assert writer.written == [], "No message should be written in readonly mode"


# ---------------------------------------------------------------------------
# get_link_state / link-state tracking from kAnnounce
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_link_state_returns_unknown_before_announce():
    """Before any announce, get_link_state should return LINK_STATE_UNKNOWN."""
    from panja_bridge.const import LINK_STATE_UNKNOWN
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)
    assert coord.get_link_state(5, 2, 7) == LINK_STATE_UNKNOWN


@pytest.mark.asyncio
async def test_get_link_state_updated_after_announce():
    """After an announce with link_state=1, get_link_state should return NormalReady."""
    from panja_bridge.const import LINK_STATE_NORMAL_READY
    announce_line = json.dumps({
        "type": "announce",
        "device_type": DEVICE_TYPE_IMS,
        "subnet": 2,
        "node_id": 7,
        "link_state": LINK_STATE_NORMAL_READY,
    }) + "\n"

    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    reader = MockStreamReader([announce_line.encode()])
    writer = MockStreamWriter()

    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert coord.get_link_state(DEVICE_TYPE_IMS, 2, 7) == LINK_STATE_NORMAL_READY


# ---------------------------------------------------------------------------
# Relay bit-field tracking
# ---------------------------------------------------------------------------
#
# Every relay report states the card's whole field, so the coordinator records
# it for each card on the bus whether or not that card has an entity: a cover's
# card need not have a switch entity, and a single-channel change has to be a
# read-modify-write over the real field.


def _relay_event_line(function: int, bits: int, node_id: int = 1) -> bytes:
    """Return one relay-state event as the daemon would send it."""
    return (json.dumps({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_RL6,
        "node_id": node_id,
        "function": function,
        "data": [bits],
    }) + "\n").encode()


async def _feed(lines: list[bytes], entry=None) -> PanjaBridgeCoordinator:
    """Run the coordinator over *lines* and return it for inspection."""
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()),
        entry if entry is not None else _make_entry(),
        "localhost",
        4196,
    )

    with patch(
        "asyncio.open_connection",
        return_value=(MockStreamReader(lines), MockStreamWriter()),
    ):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()
    return coord


def _record_sends(coord: PanjaBridgeCoordinator) -> list[tuple]:
    """Swap the coordinator's command sender for a recorder.

    The recorder yields to the event loop before recording, as the real sender
    does when it drains the socket.  Without that, two "concurrent" writes in a
    test would run to completion one after the other and never overlap -- the
    serialisation tests would pass whether or not anything is serialised.

    It returns True, standing in for a command that reached the socket.  The
    tests for a command that did *not* go out use the real sender instead, so
    that the drop is genuine rather than declared by the double.
    """
    sent: list[tuple] = []

    async def _send(device_type, node_id, function_code, data):
        await asyncio.sleep(0)
        sent.append((device_type, node_id, function_code, data))
        return True

    coord.async_send_command = _send
    return sent


class _DelayedRelayReader:
    """Deliver one line after *delay*, then block until cancelled.

    Lets a test exercise a card answering a state query while the coordinator
    waits for it.  MockStreamReader signals EOF immediately, which tears the
    connection down before a query can go out.
    """

    def __init__(self, line: bytes, delay: float) -> None:
        self._line = line
        self._delay = delay
        self._delivered = False

    async def readline(self) -> bytes:
        if self._delivered:
            await asyncio.sleep(3600)   # cancelled by async_stop
            return b""
        await asyncio.sleep(self._delay)
        self._delivered = True
        return self._line


@pytest.mark.asyncio
async def test_relay_field_is_zero_for_a_card_that_never_reported():
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), _make_entry(), "localhost", 4196
    )
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0


@pytest.mark.asyncio
async def test_relay_state_reply_updates_the_tracked_field():
    """A card's answer to Get Settings is the field a write must build on."""
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38


@pytest.mark.asyncio
async def test_set_relays_seen_on_the_bus_updates_the_tracked_field():
    """A Set Relays from another controller also states the whole field."""
    coord = await _feed([_relay_event_line(RL_FUNCTION_SET_STATE, 0x05)])

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x05


@pytest.mark.asyncio
async def test_the_latest_relay_report_wins():
    coord = await _feed([
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x38),
        _relay_event_line(RL_FUNCTION_SET_STATE, 0x39),
    ])

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x39


@pytest.mark.asyncio
async def test_each_relay_card_is_tracked_separately():
    coord = await _feed([
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x38, node_id=1),
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x01, node_id=2),
    ])

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38
    assert coord.relay_bits(DEVICE_TYPE_RL6, 2) == 0x01


@pytest.mark.asyncio
async def test_a_non_relay_device_does_not_populate_the_relay_field():
    """Only relay cards report relay fields, and function codes overlap.

    A keypad's Get Key State is 0x02, the same code as the relay card's Get
    Settings, so the device type has to be part of the test.
    """
    keypad_line = (json.dumps({
        "type": MSG_TYPE_EVENT,
        "device_type": DEVICE_TYPE_IMS,
        "node_id": 1,
        "function": KEYPAD_FUNCTION_GET_KEY_STATE,
        "data": [0x38],
    }) + "\n").encode()

    coord = await _feed([keypad_line])

    assert coord.relay_bits(DEVICE_TYPE_IMS, 1) == 0


@pytest.mark.asyncio
async def test_async_relay_bits_answers_a_known_card_without_asking():
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    sent = _record_sends(coord)

    bits = await coord.async_relay_bits(DEVICE_TYPE_RL6, 1)

    assert bits == 0x38
    assert sent == [], "a card that has reported needs no query"


@pytest.mark.asyncio
async def test_async_relay_bits_queries_a_card_that_never_reported():
    """0 is not a safe base for a read-modify-write, so ask rather than assume.

    Starting from 0 sends a byte that clears every relay the command does not
    set, which on a shared card means unrelated loads going dark.
    """
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), _make_entry(), "localhost", 4196
    )
    sent = _record_sends(coord)

    with patch("panja_bridge.coordinator.RELAY_STATE_QUERY_TIMEOUT", 0.02), \
         patch("panja_bridge.coordinator.RELAY_STATE_QUERY_POLL", 0.01):
        bits = await coord.async_relay_bits(DEVICE_TYPE_RL6, 4)

    assert sent == [(DEVICE_TYPE_RL6, 4, RL_FUNCTION_GET_STATE, [])]
    # Falls back to 0 only after asking, and logs a warning when it does.
    assert bits == 0


@pytest.mark.asyncio
async def test_async_relay_bits_does_not_wait_in_readonly_mode():
    """Readonly mode drops the query and the write it would protect.

    ``async_send_command`` suppresses every outgoing message when readonly
    is set, so the card cannot answer a query that was never transmitted.
    Waiting out the timeout would stall each press for nothing, on every
    press, while the Set Relays it guards is itself suppressed.
    """
    entry = _make_entry()
    entry.options = {CONF_READONLY: True}
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), entry, "localhost", 4196
    )
    sent = _record_sends(coord)

    bits = await coord.async_relay_bits(DEVICE_TYPE_RL6, 4)

    assert bits == 0
    assert sent == [], "no query in readonly mode, so nothing to wait for"


@pytest.mark.asyncio
async def test_async_relay_bits_still_answers_a_known_card_in_readonly_mode():
    """Readonly skips the query, not the tracked field."""
    entry = _make_entry()
    entry.options = {CONF_READONLY: True}
    coord = await _feed(
        [_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)], entry=entry
    )

    assert await coord.async_relay_bits(DEVICE_TYPE_RL6, 1) == 0x38


@pytest.mark.asyncio
async def test_async_relay_bits_uses_a_reply_that_arrives_while_waiting():
    """The point of the query: the real field is known by the time it returns."""
    reader = _DelayedRelayReader(
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x38), delay=0.02
    )
    writer = MockStreamWriter()
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), _make_entry(), "localhost", 4196
    )

    with patch("asyncio.open_connection", return_value=(reader, writer)):
        await coord.async_start()
        with patch("panja_bridge.coordinator.RELAY_STATE_QUERY_POLL", 0.01):
            bits = await coord.async_relay_bits(DEVICE_TYPE_RL6, 1)
        await coord.async_stop()

    assert bits == 0x38, "a pulse must build on the field the card reported"
    queries = [
        m for m in (json.loads(w.decode().rstrip("\n")) for w in writer.written)
        if m.get("function") == RL_FUNCTION_GET_STATE
    ]
    assert len(queries) == 1
    assert queries[0]["node_id"] == 1


# ---------------------------------------------------------------------------
# Writing one relay channel
# ---------------------------------------------------------------------------
#
# `async_write_relay_channel` is the only read-modify-write in the component:
# both the cover and the switch platform go through it, so they cannot drift
# apart on the wire format or on the locking.


def _fields_sent(sent: list[tuple]) -> list[int]:
    """Return the bit-field byte of each Set Relays in *sent*."""
    return [
        data[0] for (_dt, _nid, function, data) in sent
        if function == RL_FUNCTION_SET_STATE
    ]


@pytest.mark.asyncio
async def test_a_relay_write_addresses_only_its_own_channel():
    """Channel 3 is bit 2.

    The payload this replaced was `[channel, state]`, which the card read as
    bit-field 0x03 -- pulsing relays 1 and 2 and never relay 3.
    """
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x00)])
    sent = _record_sends(coord)

    field = await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 3, True)

    assert field == 0x04
    assert _fields_sent(sent) == [0x04]


@pytest.mark.asyncio
async def test_a_relay_write_preserves_the_cards_other_channels():
    """The byte is absolute, so the write has to carry the rest of the card."""
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    sent = _record_sends(coord)

    await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True)
    await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, False)

    assert _fields_sent(sent) == [0x39, 0x38]


@pytest.mark.asyncio
async def test_a_relay_write_records_the_field_it_commanded():
    """The card's echo can arrive after the next write has read the field.

    A reader that saw the pre-write value would compute an absolute byte from
    it and undo this command.
    """
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    _record_sends(coord)

    await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True)

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x39


@pytest.mark.asyncio
async def test_a_suppressed_relay_write_is_not_recorded():
    """Readonly mode drops the command, so there is no commanded field."""
    entry = _make_entry()
    entry.options = {CONF_READONLY: True}
    coord = await _feed(
        [_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)], entry=entry
    )

    field = await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True)

    assert field == 0x39, "the byte it would have sent"
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38, "the card never saw it"


@pytest.mark.asyncio
async def test_concurrent_writes_to_one_card_do_not_clobber_each_other():
    """Two doors on one card, opened together, must both end up energised.

    Unserialised, both coroutines read the same field before either command is
    recorded, each computes an absolute byte from it, and the second to reach
    the wire clears the first one's bit -- one door silently not opening.
    """
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x00)])
    sent = _record_sends(coord)

    await asyncio.gather(
        coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True),
        coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 2, True),
    )

    fields = _fields_sent(sent)
    assert len(fields) == 2
    # Either order is fine; what matters is that the second builds on the first.
    assert fields in ([0x01, 0x03], [0x02, 0x03]), fields
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x03


@pytest.mark.asyncio
async def test_writes_to_different_cards_are_not_serialised_together():
    """The lock is per card, so one card's write does not block another's."""
    coord = await _feed([
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x00, node_id=1),
        _relay_event_line(RL_FUNCTION_GET_STATE, 0x00, node_id=2),
    ])
    _record_sends(coord)

    await asyncio.gather(
        coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True),
        coord.async_write_relay_channel(DEVICE_TYPE_RL6, 2, 1, True),
    )

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x01
    assert coord.relay_bits(DEVICE_TYPE_RL6, 2) == 0x01


# ---------------------------------------------------------------------------
# Asking a card for its field
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_card_is_queried_once_however_many_entities_share_it():
    """Three doors on one RL8 each add themselves; one answer serves all."""
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), _make_entry(), "localhost", 4196
    )
    sent = _record_sends(coord)

    for _ in range(3):
        await coord.async_request_relay_state(DEVICE_TYPE_RL6, 1)

    assert sent == [(DEVICE_TYPE_RL6, 1, RL_FUNCTION_GET_STATE, [])]


@pytest.mark.asyncio
async def test_each_card_is_queried_in_its_own_right():
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), _make_entry(), "localhost", 4196
    )
    sent = _record_sends(coord)

    await coord.async_request_relay_state(DEVICE_TYPE_RL6, 1)
    await coord.async_request_relay_state(DEVICE_TYPE_RL6, 2)

    assert [nid for (_dt, nid, _fn, _d) in sent] == [1, 2]


@pytest.mark.asyncio
async def test_a_card_that_has_already_reported_is_not_queried():
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    sent = _record_sends(coord)

    await coord.async_request_relay_state(DEVICE_TYPE_RL6, 1)

    assert sent == []


# ---------------------------------------------------------------------------
# A write the hardware never saw
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_relay_write_that_never_went_out_is_not_recorded():
    """A dropped command must not be remembered as the card's state.

    `_async_send` is silent when the link is down, so the write returns
    normally having sent nothing.  Recording it would leave the tracker
    describing a field the hardware never had, and every later write would
    build its absolute byte on that.
    """
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    # _feed stops the coordinator, which closes the writer: nothing can go out.
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38

    field = await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 1, 1, True)

    assert field == 0x39, "the byte it would have sent"
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38, "still the last report"


@pytest.mark.asyncio
async def test_a_send_reports_whether_it_went_out():
    """The signal the write path depends on, pinned directly."""
    loop = asyncio.get_event_loop()
    hass = make_mock_hass(loop)
    coord = PanjaBridgeCoordinator(hass, _make_entry(), "localhost", 4196)

    assert await coord.async_send_command(
        DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x01]
    ) is False, "not connected"

    with patch(
        "asyncio.open_connection",
        return_value=(MockStreamReader([]), MockStreamWriter()),
    ):
        await coord.async_start()
        sent = await coord.async_send_command(
            DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x01]
        )
        await coord.async_stop()

    assert sent is True


@pytest.mark.asyncio
async def test_a_readonly_send_reports_that_it_did_not_go_out():
    entry = _make_entry()
    entry.options = {CONF_READONLY: True}
    coord = PanjaBridgeCoordinator(
        make_mock_hass(asyncio.get_event_loop()), entry, "localhost", 4196
    )

    with patch(
        "asyncio.open_connection",
        return_value=(MockStreamReader([]), MockStreamWriter()),
    ):
        await coord.async_start()
        sent = await coord.async_send_command(
            DEVICE_TYPE_RL6, 1, RL_FUNCTION_SET_STATE, [0x01]
        )
        await coord.async_stop()

    assert sent is False


# ---------------------------------------------------------------------------
# Reconnecting invalidates what we thought we knew
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reconnecting_forgets_the_tracked_fields_and_asks_again():
    """The bus carried on while the link was down.

    A field remembered across the gap may describe neither what the card
    holds nor what we commanded, so it is dropped and re-asked rather than
    used as the base of the next absolute byte.
    """
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x38)])
    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0x38

    writer = MockStreamWriter()
    with patch(
        "asyncio.open_connection", return_value=(MockStreamReader([]), writer)
    ):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    assert coord.relay_bits(DEVICE_TYPE_RL6, 1) == 0, "no longer claimed as known"
    queries = [
        m for m in (json.loads(w.decode().rstrip("\n")) for w in writer.written)
        if m.get("function") == RL_FUNCTION_GET_STATE
    ]
    assert [q["node_id"] for q in queries] == [1], "the card is asked again"


@pytest.mark.asyncio
async def test_a_card_only_written_to_is_also_re_asked():
    """A cover's card may never have reported, only been written to."""
    coord = await _feed([_relay_event_line(RL_FUNCTION_GET_STATE, 0x00, node_id=1)])
    sent = _record_sends(coord)
    # Node 2 is only ever written to, never reported.
    await coord.async_write_relay_channel(DEVICE_TYPE_RL6, 2, 1, True)
    sent.clear()

    with patch(
        "asyncio.open_connection",
        return_value=(MockStreamReader([]), MockStreamWriter()),
    ):
        await coord.async_start()
        await asyncio.sleep(0.05)
        await coord.async_stop()

    asked = [nid for (_dt, nid, fn, _d) in sent if fn == RL_FUNCTION_GET_STATE]
    assert asked == [1, 2], "the reported card and the written-to card both"
