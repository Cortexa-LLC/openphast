"""Test fixtures and conftest for panja_bridge tests."""
import sys
import os

# Make the ha_component directory importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Pin the overlay to a path that cannot exist, BEFORE panja_bridge is imported
# (device_names resolves its cache path at import time).  Otherwise a private
# overlay cloned under projects/ would be auto-discovered and the suite would
# run against real site data instead of the bundled example installation.
# NOTE: a gitignored device_cache.json left next to the component by
# tools/merge_device_cache.py still takes precedence over the example cache.
os.environ["PANJA_PROJECT_DIR"] = os.path.join(
    os.path.dirname(__file__), "_no_overlay_for_tests"
)

from unittest.mock import patch
import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]
