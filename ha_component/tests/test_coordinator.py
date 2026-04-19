"""Tests for the PanjaBridgeCoordinator."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from panja_bridge.coordinator import PanjaBridgeCoordinator
from panja_bridge.const import (
    DEVICE_TYPE_RL6,
    DEVICE_TYPE_IMS,
    MSG_TYPE_EVENT,
    MSG_TYPE_SUBSCRIBE,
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
