"""Tests for PanjaDeviceResetButton — device link reset button entity."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.const import (
    DEVICE_MODEL_NAMES,
    DEVICE_TYPE_IMS,
    DEVICE_TYPE_DMS,
    DOMAIN,
    MANUFACTURER,
    MSG_TYPE_ANNOUNCE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_coordinator() -> MagicMock:
    """Return a mock coordinator suitable for button tests."""
    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    coord.async_send_reset_device   = AsyncMock()
    coord.async_send_command        = AsyncMock()
    return coord


# ---------------------------------------------------------------------------
# PanjaDeviceResetButton — unit tests
# ---------------------------------------------------------------------------

class TestPanjaDeviceResetButton:
    """Unit tests for the reset button entity."""

    def _make_button(self, coord=None, device_type=5, subnet=2, node_id=7):
        from panja_bridge.button import PanjaDeviceResetButton
        entry = MagicMock()
        if coord is None:
            coord = make_coordinator()
        return PanjaDeviceResetButton(coord, entry, device_type, subnet, node_id)

    def test_unique_id_includes_subnet_and_node(self):
        button = self._make_button(subnet=3, node_id=12)
        assert "3" in button.unique_id
        assert "12" in button.unique_id

    def test_name_contains_reset(self):
        button = self._make_button()
        assert "reset" in button.name.lower() or "Reset" in button.name

    def test_no_polling(self):
        button = self._make_button()
        assert button.should_poll is False

    @pytest.mark.asyncio
    async def test_async_press_calls_reset_device(self):
        coord = make_coordinator()
        button = self._make_button(coord=coord, subnet=2, node_id=7)
        await button.async_press()
        coord.async_send_reset_device.assert_called_once_with(2, 7)

    @pytest.mark.asyncio
    async def test_async_press_passes_correct_subnet_and_node(self):
        coord = make_coordinator()
        button = self._make_button(coord=coord, subnet=4, node_id=15)
        await button.async_press()
        call_args = coord.async_send_reset_device.call_args
        assert call_args[0] == (4, 15)

    def test_device_info_uses_model_name(self):
        button = self._make_button(device_type=DEVICE_TYPE_IMS)
        device_info = button.device_info
        assert device_info is not None

    def test_icon_is_link_variant_off(self):
        button = self._make_button()
        assert button.icon == "mdi:link-variant-off"


# ---------------------------------------------------------------------------
# async_setup_entry integration — reset buttons created for all device types
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_setup_entry_creates_reset_button_for_any_device():
    """async_setup_entry should create one PanjaDeviceResetButton per announced device."""
    from panja_bridge.button import async_setup_entry, PanjaDeviceResetButton

    coord = make_coordinator()
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    discovery_cb = None
    def capture_discovery(cb):
        nonlocal discovery_cb
        discovery_cb = cb

    coord.async_register_discovery.side_effect = capture_discovery
    await async_setup_entry(hass, entry, async_add)

    # Announce a generic device (device_type=99, not a keypad)
    discovery_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": 99,
        "subnet": 1,
        "node_id": 5,
        "link_state": 1,
    })

    reset_buttons = [e for e in added if isinstance(e, PanjaDeviceResetButton)]
    assert len(reset_buttons) == 1, "Exactly one reset button per device"


@pytest.mark.asyncio
async def test_setup_entry_creates_reset_button_and_keypad_buttons_for_ims():
    """For an IMS keypad, async_setup_entry creates a reset button plus 7 keypad buttons."""
    from panja_bridge.button import async_setup_entry, PanjaDeviceResetButton, PanjaKeypardButton

    coord = make_coordinator()
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    discovery_cb = None
    def capture_discovery(cb):
        nonlocal discovery_cb
        discovery_cb = cb

    coord.async_register_discovery.side_effect = capture_discovery
    await async_setup_entry(hass, entry, async_add)

    # Announce an IMS keypad device.
    discovery_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_IMS,
        "subnet": 1,
        "node_id": 3,
        "link_state": 1,
    })

    reset_buttons  = [e for e in added if isinstance(e, PanjaDeviceResetButton)]
    keypad_buttons = [e for e in added if isinstance(e, PanjaKeypardButton)]

    assert len(reset_buttons) == 1
    assert len(keypad_buttons) == 7  # IMS has 7 buttons


@pytest.mark.asyncio
async def test_duplicate_announce_does_not_create_extra_reset_buttons():
    """A second announce for the same device must not create a second reset button."""
    from panja_bridge.button import async_setup_entry, PanjaDeviceResetButton

    coord = make_coordinator()
    hass = MagicMock()
    entry = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    discovery_cb = None
    def capture_discovery(cb):
        nonlocal discovery_cb
        discovery_cb = cb

    coord.async_register_discovery.side_effect = capture_discovery
    await async_setup_entry(hass, entry, async_add)

    announce = {
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": 99,
        "subnet": 1,
        "node_id": 5,
        "link_state": 1,
    }
    discovery_cb(announce)
    discovery_cb(announce)  # second announce — same device

    reset_buttons = [e for e in added if isinstance(e, PanjaDeviceResetButton)]
    assert len(reset_buttons) == 1, "Only one reset button should be created per device"
