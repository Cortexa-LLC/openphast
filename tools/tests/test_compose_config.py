"""Validate docker-compose.yml interpolation — the layer unit tests cannot reach.

The bug this guards against was not a Python bug: compose defaulted the overlay
mount to ./projects, the *parent* of every overlay, so Home Assistant silently
served example data even with a real site cloned.  Only rendering the compose
file catches that class of regression.

These shell out to `docker compose config`, which interpolates and validates
without building or starting anything.  They skip where Docker is unavailable
(the authoring host is Windows without Docker) and run in CI on Linux.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from _project import repo_root

REPO = repo_root()
HA_OVERLAY_TARGET = "/config/panja_project"
SIM_OVERLAY_TARGET = "/panja_project"


def _docker_compose_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        done = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


pytestmark = pytest.mark.skipif(
    not _docker_compose_available(),
    reason="docker compose not available on this host",
)


@pytest.fixture(scope="module")
def empty_env_file(tmp_path_factory) -> Path:
    """An empty --env-file, so a developer's real .env cannot skew the result."""
    path = tmp_path_factory.mktemp("compose") / "empty.env"
    path.write_text("", encoding="utf-8")
    return path


def compose_config(empty_env_file: Path, **overrides: str) -> dict:
    """Render docker-compose.yml to JSON with a controlled environment."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PANJA_PROJECT_DIR", "SIM_CONFIG", "PANJA_IFACE", "PANJA_MAC")
    }
    env.update(overrides)

    done = subprocess.run(
        [
            "docker", "compose",
            "--env-file", str(empty_env_file),
            "--profile", "sim",
            "config", "--format", "json",
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if done.returncode != 0:
        pytest.fail(f"docker compose config failed:\n{done.stderr}")
    return json.loads(done.stdout)


def mount_source(config: dict, service: str, target: str) -> str:
    """Return the host-side source of the bind mount at *target*."""
    for volume in config["services"][service].get("volumes", []):
        if volume.get("target") == target:
            return str(volume.get("source", ""))
    pytest.fail(f"{service} has no mount at {target}")


def normalise(path: str) -> str:
    return path.replace("\\", "/").rstrip("/")


# ---------------------------------------------------------------------------
# Default (nothing selected)
# ---------------------------------------------------------------------------

def test_default_overlay_mount_is_the_empty_placeholder(empty_env_file):
    config = compose_config(empty_env_file)
    source = normalise(mount_source(config, "homeassistant", HA_OVERLAY_TARGET))
    assert source.endswith("examples/overlay"), source


def test_default_overlay_mount_is_not_the_projects_parent(empty_env_file):
    """The regression: mounting projects/ puts device_cache.json one level down."""
    config = compose_config(empty_env_file)
    source = normalise(mount_source(config, "homeassistant", HA_OVERLAY_TARGET))
    assert not source.endswith("/projects"), (
        f"overlay mount points at the parent of all overlays: {source}"
    )


def test_sim_service_also_mounts_the_overlay(empty_env_file):
    """Needed so an overlay topology is reachable at all (see SIM_CONFIG)."""
    config = compose_config(empty_env_file)
    source = normalise(mount_source(config, "panja-sim", SIM_OVERLAY_TARGET))
    assert source.endswith("examples/overlay"), source


def test_sim_defaults_to_the_bundled_topology(empty_env_file):
    config = compose_config(empty_env_file)
    command = config["services"]["panja-sim"]["command"]
    assert "/sim/example.json" in command


# ---------------------------------------------------------------------------
# With an overlay selected
# ---------------------------------------------------------------------------

def test_selected_overlay_is_mounted_in_both_services(empty_env_file, tmp_path):
    overlay = tmp_path / "myhome"
    (overlay / "sim").mkdir(parents=True)
    config = compose_config(empty_env_file, PANJA_PROJECT_DIR=str(overlay))

    ha_source = normalise(mount_source(config, "homeassistant", HA_OVERLAY_TARGET))
    sim_source = normalise(mount_source(config, "panja-sim", SIM_OVERLAY_TARGET))
    assert ha_source.endswith("myhome"), ha_source
    assert sim_source.endswith("myhome"), sim_source


def test_overlay_mounts_at_the_path_the_component_reads(empty_env_file, tmp_path):
    """The container's PANJA_PROJECT_DIR must equal the overlay mount target."""
    overlay = tmp_path / "myhome"
    overlay.mkdir()
    config = compose_config(empty_env_file, PANJA_PROJECT_DIR=str(overlay))
    environment = config["services"]["homeassistant"]["environment"]
    assert environment["PANJA_PROJECT_DIR"] == HA_OVERLAY_TARGET


def test_derived_sim_config_resolves_under_the_overlay_mount(empty_env_file, tmp_path):
    """A derived SIM_CONFIG must land inside the overlay mount, not the repo's /sim."""
    overlay = tmp_path / "myhome"
    (overlay / "sim").mkdir(parents=True)
    derived = f"{SIM_OVERLAY_TARGET}/sim/myhome.json"
    config = compose_config(
        empty_env_file,
        PANJA_PROJECT_DIR=str(overlay),
        SIM_CONFIG=derived,
    )
    command = config["services"]["panja-sim"]["command"]
    assert derived in command
    assert command.index(derived) == command.index("--config") + 1
