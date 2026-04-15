"""Tests for the config flow."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from panja_bridge.config_flow import PanjaBridgeConfigFlow, _async_test_connection
from panja_bridge.const import DOMAIN, DEFAULT_HOST, DEFAULT_PORT


# ---------------------------------------------------------------------------
# Helper to test connection probe
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_connection_probe_success():
    """Connection probe should return None on success."""
    mock_writer = MagicMock()
    mock_writer.close = MagicMock()
    mock_writer.wait_closed = AsyncMock()
    mock_reader = MagicMock()

    with patch(
        "asyncio.open_connection",
        return_value=(mock_reader, mock_writer),
    ):
        result = await _async_test_connection("localhost", 4196)

    assert result is None


@pytest.mark.asyncio
async def test_connection_probe_failure_os_error():
    """Connection probe should return 'cannot_connect' on OSError."""
    with patch("asyncio.open_connection", side_effect=OSError("refused")):
        result = await _async_test_connection("localhost", 4196)

    assert result == "cannot_connect"


@pytest.mark.asyncio
async def test_connection_probe_failure_timeout():
    """Connection probe should return 'cannot_connect' on timeout."""
    async def slow_connect(*args, **kwargs):
        await asyncio.sleep(999)

    with patch("asyncio.open_connection", new=slow_connect):
        result = await _async_test_connection("localhost", 4196)

    assert result == "cannot_connect"


# ---------------------------------------------------------------------------
# Full flow tests (minimal mocking - no pytest-homeassistant-custom-component)
# ---------------------------------------------------------------------------

def make_flow() -> PanjaBridgeConfigFlow:
    """Create a config flow instance with minimal mocked HA plumbing."""
    flow = PanjaBridgeConfigFlow()
    flow.hass = None

    # Patch the async_set_unique_id to avoid needing a full HA instance
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = lambda: None

    flow.async_create_entry = lambda title, data: {
        "type": "create_entry", "title": title, "data": data
    }
    flow.async_show_form = lambda step_id, data_schema, errors=None: {
        "type": "form", "step_id": step_id, "errors": errors or {}
    }
    return flow


@pytest.mark.asyncio
async def test_config_flow_shows_form_on_first_call():
    flow = make_flow()
    result = await flow.async_step_user(None)
    assert result["type"] == "form"
    assert result["step_id"] == "user"


@pytest.mark.asyncio
async def test_config_flow_creates_entry_on_valid_input():
    flow = make_flow()

    mock_writer = MagicMock()
    mock_writer.close = MagicMock()
    mock_writer.wait_closed = AsyncMock()
    mock_reader = MagicMock()

    with patch(
        "asyncio.open_connection",
        return_value=(mock_reader, mock_writer),
    ):
        result = await flow.async_step_user(
            {"host": "192.168.1.10", "port": 4196}
        )

    assert result["type"] == "create_entry"
    assert result["data"]["host"] == "192.168.1.10"
    assert result["data"]["port"] == 4196


@pytest.mark.asyncio
async def test_config_flow_shows_error_on_connection_failure():
    flow = make_flow()

    with patch("asyncio.open_connection", side_effect=OSError("refused")):
        result = await flow.async_step_user(
            {"host": "badhost", "port": 9999}
        )

    assert result["type"] == "form"
    assert result["errors"].get("base") == "cannot_connect"
