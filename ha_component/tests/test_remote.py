"""Tests for PanjaRemote — IROUT/TCC IR output card remote entities."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from panja_bridge.const import (
    DEVICE_TYPE_IROUT,
    DEVICE_TYPE_TCC,
    DOMAIN,
    FUNCTION_CODE_IROUT_PULSE_CODE,
    FUNCTION_CODE_TCC_EMIT_RESIDENT,
    MSG_TYPE_ANNOUNCE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_coordinator() -> MagicMock:
    """Return a mock coordinator suitable for remote tests."""
    coord = MagicMock()
    coord.async_register_discovery = MagicMock()
    coord.async_send_command = AsyncMock()
    return coord


def make_entry(entry_id: str = "test_entry") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.options = {}
    entry.data = {}
    return entry


# ---------------------------------------------------------------------------
# PanjaRemote — unit tests
# ---------------------------------------------------------------------------


class TestPanjaRemoteAttributes:
    """Tests for PanjaRemote entity attributes."""

    def _make_remote(
        self,
        coord=None,
        device_type=DEVICE_TYPE_TCC,
        subnet=1,
        node_id=66,
    ):
        from panja_bridge.remote import PanjaRemote

        entry = make_entry()
        if coord is None:
            coord = make_coordinator()
        return PanjaRemote(coord, entry, device_type, subnet, node_id)

    def test_unique_id_includes_entry_device_subnet_node(self):
        remote = self._make_remote(subnet=2, node_id=10)
        uid = remote.unique_id
        assert "test_entry" in uid
        assert "2" in uid
        assert "10" in uid

    def test_no_polling(self):
        remote = self._make_remote()
        assert remote.should_poll is False

    def test_is_on_defaults_true(self):
        remote = self._make_remote()
        assert remote.is_on is True

    def test_device_info_not_none(self):
        remote = self._make_remote()
        assert remote.device_info is not None

    def test_unique_id_distinguishes_irout_from_tcc(self):
        irout = self._make_remote(device_type=DEVICE_TYPE_IROUT, node_id=5)
        tcc = self._make_remote(device_type=DEVICE_TYPE_TCC, node_id=5)
        assert irout.unique_id != tcc.unique_id


# ---------------------------------------------------------------------------
# PanjaRemote — turn_on / turn_off
# ---------------------------------------------------------------------------


class TestPanjaRemotePower:
    """turn_on / turn_off are no-ops but must not raise."""

    def _make_remote(self, device_type=DEVICE_TYPE_TCC):
        from panja_bridge.remote import PanjaRemote

        entry = make_entry()
        coord = make_coordinator()
        return PanjaRemote(coord, entry, device_type, 1, 66)

    @pytest.mark.asyncio
    async def test_turn_on_does_not_send_command(self):
        remote = self._make_remote()
        coord = remote._coordinator
        await remote.async_turn_on()
        coord.async_send_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_turn_off_does_not_send_command(self):
        remote = self._make_remote()
        coord = remote._coordinator
        await remote.async_turn_off()
        coord.async_send_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_turn_on_sets_is_on_true(self):
        remote = self._make_remote()
        remote._attr_is_on = False
        await remote.async_turn_on()
        assert remote.is_on is True

    @pytest.mark.asyncio
    async def test_turn_off_sets_is_on_false(self):
        remote = self._make_remote()
        await remote.async_turn_off()
        assert remote.is_on is False


# ---------------------------------------------------------------------------
# PanjaRemote — TCC send_command (EMIT_RESIDENT)
# ---------------------------------------------------------------------------


class TestPanjaRemoteTCCSendCommand:
    """Tests for send_command on a TCC device (EMIT_RESIDENT protocol)."""

    def _make_tcc(self, coord=None, node_id=66):
        from panja_bridge.remote import PanjaRemote

        entry = make_entry()
        if coord is None:
            coord = make_coordinator()
        remote = PanjaRemote(coord, entry, DEVICE_TYPE_TCC, 1, node_id)
        return remote

    @pytest.mark.asyncio
    async def test_send_command_fires_emit_resident(self):
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord, node_id=66)
        await remote.async_send_command(["0"])
        coord.async_send_command.assert_called_once_with(
            DEVICE_TYPE_TCC,
            66,
            FUNCTION_CODE_TCC_EMIT_RESIDENT,
            [0, 0],
        )

    @pytest.mark.asyncio
    async def test_send_command_slot_5(self):
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord, node_id=66)
        await remote.async_send_command(["5"])
        coord.async_send_command.assert_called_once_with(
            DEVICE_TYPE_TCC,
            66,
            FUNCTION_CODE_TCC_EMIT_RESIDENT,
            [5, 0],
        )

    @pytest.mark.asyncio
    async def test_send_command_multiple_codes(self):
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord, node_id=66)
        await remote.async_send_command(["1", "3"])
        assert coord.async_send_command.call_count == 2
        calls = coord.async_send_command.call_args_list
        assert calls[0][0] == (DEVICE_TYPE_TCC, 66, FUNCTION_CODE_TCC_EMIT_RESIDENT, [1, 0])
        assert calls[1][0] == (DEVICE_TYPE_TCC, 66, FUNCTION_CODE_TCC_EMIT_RESIDENT, [3, 0])

    @pytest.mark.asyncio
    async def test_send_command_invalid_string_skipped(self):
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord)
        await remote.async_send_command(["power_on"])  # non-integer
        coord.async_send_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_command_negative_slot_skipped(self):
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord)
        await remote.async_send_command(["-1"])
        coord.async_send_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_command_mixed_valid_invalid(self):
        """Valid commands in a list must fire; invalid ones must be skipped."""
        coord = make_coordinator()
        remote = self._make_tcc(coord=coord, node_id=66)
        await remote.async_send_command(["bad", "2", "-3", "7"])
        assert coord.async_send_command.call_count == 2
        calls = coord.async_send_command.call_args_list
        assert calls[0][0] == (DEVICE_TYPE_TCC, 66, FUNCTION_CODE_TCC_EMIT_RESIDENT, [2, 0])
        assert calls[1][0] == (DEVICE_TYPE_TCC, 66, FUNCTION_CODE_TCC_EMIT_RESIDENT, [7, 0])


# ---------------------------------------------------------------------------
# PanjaRemote — IROUT send_command (PULSE_CODE)
# ---------------------------------------------------------------------------


class TestPanjaRemoteIROUTSendCommand:
    """Tests for send_command on an IROUT device (PULSE_CODE protocol)."""

    def _make_irout(self, coord=None, node_id=20):
        from panja_bridge.remote import PanjaRemote

        entry = make_entry()
        if coord is None:
            coord = make_coordinator()
        remote = PanjaRemote(coord, entry, DEVICE_TYPE_IROUT, 1, node_id)
        return remote

    @pytest.mark.asyncio
    async def test_send_command_fires_pulse_code(self):
        coord = make_coordinator()
        remote = self._make_irout(coord=coord, node_id=20)
        await remote.async_send_command(["1"])
        # output_byte = (1 & 0x0F) << 1 = 2
        coord.async_send_command.assert_called_once_with(
            DEVICE_TYPE_IROUT,
            20,
            FUNCTION_CODE_IROUT_PULSE_CODE,
            [2],
        )

    @pytest.mark.asyncio
    async def test_send_command_channel_0(self):
        coord = make_coordinator()
        remote = self._make_irout(coord=coord)
        await remote.async_send_command(["0"])
        # output_byte = (0 & 0x0F) << 1 = 0
        coord.async_send_command.assert_called_once_with(
            DEVICE_TYPE_IROUT,
            remote._node_id,
            FUNCTION_CODE_IROUT_PULSE_CODE,
            [0],
        )

    @pytest.mark.asyncio
    async def test_send_command_channel_4(self):
        coord = make_coordinator()
        remote = self._make_irout(coord=coord)
        await remote.async_send_command(["4"])
        # output_byte = (4 & 0x0F) << 1 = 8
        coord.async_send_command.assert_called_once_with(
            DEVICE_TYPE_IROUT,
            remote._node_id,
            FUNCTION_CODE_IROUT_PULSE_CODE,
            [8],
        )

    @pytest.mark.asyncio
    async def test_send_command_invalid_skipped(self):
        coord = make_coordinator()
        remote = self._make_irout(coord=coord)
        await remote.async_send_command(["ch_a"])
        coord.async_send_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_command_negative_skipped(self):
        coord = make_coordinator()
        remote = self._make_irout(coord=coord)
        await remote.async_send_command(["-2"])
        coord.async_send_command.assert_not_called()


# ---------------------------------------------------------------------------
# async_setup_entry integration tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_setup_entry_registers_discovery_callback():
    """async_setup_entry must register a discovery callback."""
    from panja_bridge.remote import async_setup_entry

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}
    async_add = MagicMock()

    await async_setup_entry(hass, entry, async_add)
    coord.async_register_discovery.assert_called_once()


@pytest.mark.asyncio
async def test_setup_entry_creates_entity_for_tcc():
    """Announcing a TCC device (type=24) creates one PanjaRemote entity."""
    from panja_bridge.remote import async_setup_entry, PanjaRemote

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    captured_cb = None

    def capture(cb):
        nonlocal captured_cb
        captured_cb = cb

    coord.async_register_discovery.side_effect = lambda cb: (capture(cb) or None)
    await async_setup_entry(hass, entry, async_add)

    captured_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_TCC,
        "subnet": 1,
        "node_id": 66,
        "link_state": 1,
    })

    assert len(added) == 1
    assert isinstance(added[0], PanjaRemote)
    assert added[0]._device_type == DEVICE_TYPE_TCC
    assert added[0]._node_id == 66


@pytest.mark.asyncio
async def test_setup_entry_creates_entity_for_irout():
    """Announcing an IROUT device (type=8) creates one PanjaRemote entity."""
    from panja_bridge.remote import async_setup_entry, PanjaRemote

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    captured_cb = None

    def capture(cb):
        nonlocal captured_cb
        captured_cb = cb

    coord.async_register_discovery.side_effect = lambda cb: (capture(cb) or None)
    await async_setup_entry(hass, entry, async_add)

    captured_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_IROUT,
        "subnet": 1,
        "node_id": 20,
        "link_state": 1,
    })

    assert len(added) == 1
    assert isinstance(added[0], PanjaRemote)
    assert added[0]._device_type == DEVICE_TYPE_IROUT
    assert added[0]._node_id == 20


@pytest.mark.asyncio
async def test_setup_entry_ignores_non_ir_devices():
    """Announcing a non-IR device (e.g., RL8 type=5) must not create a remote entity."""
    from panja_bridge.remote import async_setup_entry, PanjaRemote

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    captured_cb = None

    def capture(cb):
        nonlocal captured_cb
        captured_cb = cb

    coord.async_register_discovery.side_effect = lambda cb: (capture(cb) or None)
    await async_setup_entry(hass, entry, async_add)

    captured_cb({
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": 5,  # RL8 relay box — not an IR device
        "subnet": 1,
        "node_id": 10,
        "link_state": 1,
    })

    remotes = [e for e in added if isinstance(e, PanjaRemote)]
    assert len(remotes) == 0


@pytest.mark.asyncio
async def test_setup_entry_no_duplicates_on_re_announce():
    """A second announce for the same device must not create a second entity."""
    from panja_bridge.remote import async_setup_entry, PanjaRemote

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    captured_cb = None

    def capture(cb):
        nonlocal captured_cb
        captured_cb = cb

    coord.async_register_discovery.side_effect = lambda cb: (capture(cb) or None)
    await async_setup_entry(hass, entry, async_add)

    announce = {
        "type": MSG_TYPE_ANNOUNCE,
        "device_type": DEVICE_TYPE_TCC,
        "subnet": 1,
        "node_id": 66,
        "link_state": 1,
    }
    captured_cb(announce)
    captured_cb(announce)  # re-announce — same device

    assert len(added) == 1, "Must not create duplicate remote entity on re-announce"


@pytest.mark.asyncio
async def test_setup_entry_distinct_devices_get_separate_entities():
    """Two different IROUT cards must each get their own entity."""
    from panja_bridge.remote import async_setup_entry, PanjaRemote

    coord = make_coordinator()
    hass = MagicMock()
    entry = make_entry()
    hass.data = {DOMAIN: {entry.entry_id: coord}}

    added: list = []
    async_add = MagicMock(side_effect=lambda entities: added.extend(entities))

    captured_cb = None

    def capture(cb):
        nonlocal captured_cb
        captured_cb = cb

    coord.async_register_discovery.side_effect = lambda cb: (capture(cb) or None)
    await async_setup_entry(hass, entry, async_add)

    captured_cb({"type": MSG_TYPE_ANNOUNCE, "device_type": DEVICE_TYPE_IROUT,
                 "subnet": 1, "node_id": 10, "link_state": 1})
    captured_cb({"type": MSG_TYPE_ANNOUNCE, "device_type": DEVICE_TYPE_IROUT,
                 "subnet": 1, "node_id": 11, "link_state": 1})

    remotes = [e for e in added if isinstance(e, PanjaRemote)]
    assert len(remotes) == 2
    node_ids = {r._node_id for r in remotes}
    assert node_ids == {10, 11}
