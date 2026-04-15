"""Test fixtures and conftest for panja_bridge tests."""
import sys
import os

# Make the ha_component directory importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch
import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]
