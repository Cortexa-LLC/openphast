"""Config flow for the Panja Bridge integration."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import DOMAIN, DEFAULT_HOST, DEFAULT_PORT

_LOGGER = logging.getLogger(__name__)

def _user_schema(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> vol.Schema:
    """Return the user step schema, pre-filled with the given values."""
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Required(CONF_PORT, default=port): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
        }
    )


async def _async_test_connection(host: str, port: int) -> str | None:
    """Try to open a TCP connection; return an error key or *None* on success."""
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=5
        )
        try:
            writer.close()
            await writer.wait_closed()
        except OSError:
            pass
        return None
    except asyncio.TimeoutError:
        return "cannot_connect"
    except OSError:
        return "cannot_connect"


class PanjaBridgeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the initial setup of a Panja Bridge connection."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Show the host/port form; validate; create entry."""
        errors: dict[str, str] = {}

        host = DEFAULT_HOST
        port = DEFAULT_PORT

        if user_input is not None:
            host = user_input[CONF_HOST]
            port = user_input[CONF_PORT]

            # Prevent duplicate entries for the same host+port
            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()

            error_key = await _async_test_connection(host, port)
            if error_key:
                errors["base"] = error_key
            else:
                return self.async_create_entry(
                    title=f"Panja Bridge ({host}:{port})",
                    data={CONF_HOST: host, CONF_PORT: port},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(host, port),
            errors=errors,
        )
