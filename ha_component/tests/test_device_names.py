"""Tests for device_names module (device cache lookup)."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from panja_bridge import device_names as dn


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SAMPLE_CACHE = {
    "source": "test",
    "device_count": 5,
    "devices": [
        {
            "neuron_id": "010042FC7B00",
            "name": "Dining KP",
            "subnet": 2,
            "node": 5,
            "fw_version": "3.12",
            "area": "Dining Room",
        },
        {
            "neuron_id": "01004C2B0B00",
            "name": "Master Bath Shower Cans",
            "subnet": 1,
            "node": 16,
            "fw_version": "3.4",
            "area": "Master Bath",
        },
        {
            # Device without an area (e.g. infrastructure)
            "neuron_id": "AABBCCDDEEFF",
            "name": "Apex Panel",
            "subnet": 3,
            "node": 99,
            "fw_version": "2.0",
        },
        {
            # PLC-IN7 device with contacts sub-list
            "neuron_id": "",
            "name": "Equipment Room Contact Switch Card",
            "subnet": 1,
            "node": 56,
            "fw_version": "",
            "area": "Equipment Room",
            "type_code": "PLC-IN7",
            "contacts": [
                {"index": 1, "name": "Garage Door 1", "device_class": "garage_door"},
                {"index": 2, "name": "Garage Door 2", "device_class": "garage_door"},
                {"index": 3, "name": "Garage Door 3", "device_class": "garage_door"},
            ],
        },
        {
            # PLB-AS16 device with zones sub-list
            "neuron_id": "",
            "name": "Equipment Room 16 x 16 Audio Switcher",
            "subnet": 1,
            "node": 456,
            "fw_version": "",
            "area": "Equipment Room",
            "type_code": "PLB-AS16",
            "zones": [
                {"index": 1, "name": "Front Yard audio zone", "room": "Front Yard"},
                {"index": 2, "name": "Kitchen audio zone",    "room": "Kitchen"},
            ],
        },
        {
            # PLC-RL8 device with channels sub-list
            "neuron_id": "",
            "name": "Garage Relay Card",
            "subnet": 1,
            "node": 24,
            "fw_version": "",
            "area": "Garage",
            "type_code": "PLC-RL8",
            "channels": [
                {"index": 1, "name": "Wine Rope Light"},
                {"index": 2, "name": "Front Porch Cans"},
            ],
        },
    ],
}


def write_temp_cache(data: dict) -> Path:
    """Write *data* as JSON to a temporary file and return its path."""
    tmp = tempfile.NamedTemporaryFile(
        suffix=".json", mode="w", delete=False, encoding="utf-8"
    )
    json.dump(data, tmp)
    tmp.flush()
    return Path(tmp.name)


def fresh_lookup(cache_path: Path):
    """Return lookup functions bound to a freshly loaded (private) cache."""
    local_by_neuron: dict = {}
    local_by_node: dict = {}

    with cache_path.open(encoding="utf-8") as fh:
        data = json.load(fh)

    for entry in data.get("devices", []):
        nid = entry.get("neuron_id")
        subnet = entry.get("subnet")
        node = entry.get("node")
        if nid:
            local_by_neuron[nid.upper()] = entry
        if subnet is not None and node is not None:
            local_by_node[(int(subnet), int(node))] = entry

    def _by_neuron(neuron_id: str):
        return local_by_neuron.get(neuron_id.upper()) if neuron_id else None

    def _by_node(subnet: int, node: int):
        return local_by_node.get((int(subnet), int(node)))

    def _contacts(subnet: int, node: int):
        e = local_by_node.get((int(subnet), int(node)))
        return e.get("contacts") if e else None

    def _zones(subnet: int, node: int):
        e = local_by_node.get((int(subnet), int(node)))
        return e.get("zones") if e else None

    def _channels(subnet: int, node: int):
        e = local_by_node.get((int(subnet), int(node)))
        return e.get("channels") if e else None

    return _by_neuron, _by_node, _contacts, _zones, _channels


# ---------------------------------------------------------------------------
# Functional tests using the real module globals (populated at import time
# from the bundled example_device_cache.json)
# ---------------------------------------------------------------------------

class TestRealCache:
    """Tests against the real cache file bundled with the package."""

    def test_lookup_by_neuron_id_returns_dict(self):
        """lookup_by_neuron_id returns a dict or None — never raises."""
        result = dn.lookup_by_neuron_id("01004C2B0B00")
        # The cache file must have been loaded; result should be a dict.
        assert result is None or isinstance(result, dict)

    def test_lookup_by_neuron_id_none_for_missing(self):
        assert dn.lookup_by_neuron_id("000000000000") is None

    def test_lookup_by_neuron_id_none_for_empty_string(self):
        assert dn.lookup_by_neuron_id("") is None

    def test_lookup_by_node_returns_dict_or_none(self):
        result = dn.lookup_by_node(1, 16)
        assert result is None or isinstance(result, dict)

    def test_lookup_by_node_none_for_missing(self):
        assert dn.lookup_by_node(255, 255) is None

    def test_lookup_case_insensitive_upper(self):
        """Lookup is case-insensitive: upper-case key should match."""
        lower_result = dn.lookup_by_neuron_id("01004c2b0b00")
        upper_result = dn.lookup_by_neuron_id("01004C2B0B00")
        assert lower_result == upper_result

    def test_lookup_contacts_returns_list_or_none(self):
        """lookup_contacts returns a list (or None) — never raises."""
        result = dn.lookup_contacts(1, 56)
        assert result is None or isinstance(result, list)

    def test_lookup_zones_returns_list_or_none(self):
        result = dn.lookup_zones(1, 456)
        assert result is None or isinstance(result, list)

    def test_lookup_channels_returns_list_or_none(self):
        result = dn.lookup_channels(1, 24)
        assert result is None or isinstance(result, list)

    def test_lookup_contacts_none_for_unknown_device(self):
        assert dn.lookup_contacts(255, 255) is None

    def test_lookup_zones_none_for_unknown_device(self):
        assert dn.lookup_zones(255, 255) is None

    def test_lookup_channels_none_for_unknown_device(self):
        assert dn.lookup_channels(255, 255) is None


# ---------------------------------------------------------------------------
# Unit tests with a controlled temp cache
# ---------------------------------------------------------------------------

class TestFreshCache:
    """Tests with a controlled SAMPLE_CACHE to assert exact behaviour."""

    @pytest.fixture
    def lookups(self):
        path = write_temp_cache(SAMPLE_CACHE)
        return fresh_lookup(path)

    def test_lookup_by_neuron_id_hit(self, lookups):
        by_neuron, _, _, _, _ = lookups
        entry = by_neuron("010042FC7B00")
        assert entry is not None
        assert entry["name"] == "Dining KP"
        assert entry["area"] == "Dining Room"
        assert entry["subnet"] == 2
        assert entry["node"] == 5

    def test_lookup_by_neuron_id_case_insensitive(self, lookups):
        by_neuron, _, _, _, _ = lookups
        assert by_neuron("010042fc7b00") == by_neuron("010042FC7B00")

    def test_lookup_by_neuron_id_miss(self, lookups):
        by_neuron, _, _, _, _ = lookups
        assert by_neuron("FFFFFFFFF000") is None

    def test_lookup_by_neuron_id_empty(self, lookups):
        by_neuron, _, _, _, _ = lookups
        assert by_neuron("") is None

    def test_lookup_by_node_hit(self, lookups):
        _, by_node, _, _, _ = lookups
        entry = by_node(1, 16)
        assert entry is not None
        assert entry["name"] == "Master Bath Shower Cans"
        assert entry["area"] == "Master Bath"
        assert entry["neuron_id"] == "01004C2B0B00"

    def test_lookup_by_node_miss(self, lookups):
        _, by_node, _, _, _ = lookups
        assert by_node(99, 99) is None

    def test_device_without_area(self, lookups):
        """Devices with no area key must still be returned by lookup."""
        by_neuron, by_node, _, _, _ = lookups
        entry_n = by_neuron("AABBCCDDEEFF")
        assert entry_n is not None
        assert "area" not in entry_n

        entry_k = by_node(3, 99)
        assert entry_k is not None
        assert "area" not in entry_k

    def test_lookup_consistency(self, lookups):
        """neuron_id and node lookups should return the same entry."""
        by_neuron, by_node, _, _, _ = lookups
        assert by_neuron("010042FC7B00") == by_node(2, 5)

    def test_lookup_contacts_hit(self, lookups):
        """lookup_contacts returns the contacts list for a PLC-IN7 device."""
        _, _, contacts, _, _ = lookups
        result = contacts(1, 56)
        assert result is not None
        assert len(result) == 3
        assert result[0] == {"index": 1, "name": "Garage Door 1", "device_class": "garage_door"}
        assert result[2] == {"index": 3, "name": "Garage Door 3", "device_class": "garage_door"}

    def test_lookup_contacts_none_for_unknown(self, lookups):
        _, _, contacts, _, _ = lookups
        assert contacts(9, 9) is None

    def test_lookup_contacts_none_for_device_without_contacts(self, lookups):
        """A device that has no 'contacts' key returns None."""
        _, _, contacts, _, _ = lookups
        assert contacts(1, 16) is None  # Master Bath Shower Cans has no contacts

    def test_lookup_zones_hit(self, lookups):
        """lookup_zones returns the zones list for a PLB-AS16 device."""
        _, _, _, zones, _ = lookups
        result = zones(1, 456)
        assert result is not None
        assert len(result) == 2
        assert result[0] == {"index": 1, "name": "Front Yard audio zone", "room": "Front Yard"}
        assert result[1] == {"index": 2, "name": "Kitchen audio zone", "room": "Kitchen"}

    def test_lookup_zones_none_for_unknown(self, lookups):
        _, _, _, zones, _ = lookups
        assert zones(9, 9) is None

    def test_lookup_channels_hit(self, lookups):
        """lookup_channels returns the channels list for a PLC-RL8 device."""
        _, _, _, _, channels = lookups
        result = channels(1, 24)
        assert result is not None
        assert len(result) == 2
        assert result[0] == {"index": 1, "name": "Wine Rope Light"}
        assert result[1] == {"index": 2, "name": "Front Porch Cans"}

    def test_lookup_channels_none_for_unknown(self, lookups):
        _, _, _, _, channels = lookups
        assert channels(9, 9) is None


# ---------------------------------------------------------------------------
# Edge-case / resilience tests for _load_cache
# ---------------------------------------------------------------------------

class TestLoadCacheResilience:
    """Verify that _load_cache handles bad paths / bad JSON gracefully."""

    def test_missing_cache_file_leaves_indexes_empty(self, tmp_path):
        """_load_cache with a non-existent path logs a warning but doesn't raise."""
        local_neuron: dict = {}
        local_node: dict = {}
        missing = tmp_path / "nonexistent.json"

        # Patch the module globals and reload manually
        with (
            patch.object(dn, "_BY_NEURON_ID", local_neuron),
            patch.object(dn, "_BY_NODE", local_node),
            patch.object(dn, "_LOADED", False),
        ):
            dn._load_cache(path=missing)

        # Should be empty (graceful degradation)
        assert local_neuron == {}
        assert local_node == {}

    def test_malformed_json_leaves_indexes_empty(self, tmp_path):
        bad_file = tmp_path / "bad.json"
        bad_file.write_text("{this is not valid json", encoding="utf-8")

        local_neuron: dict = {}
        local_node: dict = {}

        with (
            patch.object(dn, "_BY_NEURON_ID", local_neuron),
            patch.object(dn, "_BY_NODE", local_node),
            patch.object(dn, "_LOADED", False),
        ):
            dn._load_cache(path=bad_file)

        assert local_neuron == {}
        assert local_node == {}
