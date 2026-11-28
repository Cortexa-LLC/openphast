"""Tests for tools/use_project.py — the .env generator.

Covers the SIM_CONFIG derivation in particular: an overlay ships its simulator
topology under sim/, which docker-compose.yml mounts at /panja_project, so the
in-container path has to be derived rather than copied from the overlay's own
deploy.env (which named /sim/<file>.json, a path that was never mounted).
"""
from __future__ import annotations

from pathlib import Path

import pytest

import _project as pp
import use_project as up


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A fake repo root *below* tmp_path, so tests can also place a directory
    genuinely outside the repo tree."""
    repo = tmp_path / "repo"
    (repo / "projects").mkdir(parents=True)
    return repo


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    for key in ("PANJA_PROJECT_DIR", "PANJA_DEPLOY_HOST", "PANJA_DEPLOY_USER"):
        monkeypatch.delenv(key, raising=False)


def make_overlay(
    root: Path,
    name: str = "testsite",
    *,
    env_text: str | None = None,
    env_name: str = "deploy.env",
    sim_files: tuple[str, ...] = (),
    contract: tuple[str, ...] = ("device_cache.json",),
) -> Path:
    overlay = root / "projects" / name
    overlay.mkdir(parents=True)
    for filename in contract:
        (overlay / filename).write_text("{}", encoding="utf-8")
    if env_text is not None:
        (overlay / env_name).write_text(env_text, encoding="utf-8")
    if sim_files:
        (overlay / "sim").mkdir()
        for filename in sim_files:
            (overlay / "sim" / filename).write_text("{}", encoding="utf-8")
    return overlay


def env_of(overlay: Path, root: Path) -> dict[str, str]:
    lines, _ = up.build_env(overlay, root)
    return pp.parse_env("\n".join(lines))


def notes_of(overlay: Path, root: Path) -> str:
    _, notes = up.build_env(overlay, root)
    return " | ".join(notes)


# A deploy.env in the shape overlays ship it: exports, an inline comment,
# and a self-locating shell line.
OVERLAY_DEPLOY_ENV = """\
# Source this when working on the site.
export PANJA_PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PANJA_DEPLOY_HOST=192.168.1.10   # the VM
export PANJA_DEPLOY_USER=youruser
export PANJA_IFACE=eth0
export PANJA_MAC=02:00:00:00:00:01      # VM NIC MAC
export SIM_CONFIG=/sim/testsite.json
"""


# ---------------------------------------------------------------------------
# SIM_CONFIG derivation (the bug this fixes)
# ---------------------------------------------------------------------------

def test_sim_config_derived_from_overlay_topology(root):
    overlay = make_overlay(root, sim_files=("testsite.json",))
    assert env_of(overlay, root)["SIM_CONFIG"] == "/panja_project/sim/testsite.json"


def test_sim_config_overrides_stale_value_from_deploy_env(root):
    """The overlay named /sim/testsite.json, which compose never mounted."""
    overlay = make_overlay(
        root, env_text=OVERLAY_DEPLOY_ENV, sim_files=("testsite.json",)
    )
    values = env_of(overlay, root)
    assert values["SIM_CONFIG"] == "/panja_project/sim/testsite.json"
    assert "/sim/testsite.json" not in values.values()


def test_stale_sim_config_is_not_copied_when_overlay_has_no_topology(root):
    """No topology shipped: fall through to the compose default, not a dead path."""
    overlay = make_overlay(root, env_text=OVERLAY_DEPLOY_ENV)
    assert "SIM_CONFIG" not in env_of(overlay, root)
    assert "sim" in notes_of(overlay, root).lower()


def test_no_sim_config_without_sim_dir(root):
    overlay = make_overlay(root)
    assert "SIM_CONFIG" not in env_of(overlay, root)


def test_no_sim_config_when_sim_dir_has_no_json(root):
    overlay = make_overlay(root)
    (overlay / "sim").mkdir()
    (overlay / "sim" / "notes.txt").write_text("x", encoding="utf-8")
    assert "SIM_CONFIG" not in env_of(overlay, root)


def test_ambiguous_topologies_are_not_guessed(root):
    overlay = make_overlay(root, sim_files=("a.json", "b.json"))
    assert "SIM_CONFIG" not in env_of(overlay, root)
    notes = notes_of(overlay, root)
    assert "a.json" in notes and "b.json" in notes


# ---------------------------------------------------------------------------
# Overlay path and host values
# ---------------------------------------------------------------------------

def test_project_dir_is_repo_relative_with_forward_slashes(root):
    overlay = make_overlay(root)
    assert env_of(overlay, root)["PANJA_PROJECT_DIR"] == "projects/testsite"


def test_absolute_path_for_overlay_outside_repo(root, tmp_path):
    outside = tmp_path / "outside-the-repo" / "myhome"
    outside.mkdir(parents=True)
    value = env_of(outside, root)["PANJA_PROJECT_DIR"]
    assert Path(value).is_absolute()


def test_host_values_carried_and_comments_stripped(root):
    overlay = make_overlay(root, env_text=OVERLAY_DEPLOY_ENV)
    values = env_of(overlay, root)
    assert values["PANJA_DEPLOY_HOST"] == "192.168.1.10"
    assert values["PANJA_DEPLOY_USER"] == "youruser"
    assert values["PANJA_MAC"] == "02:00:00:00:00:01"


def test_shell_substitution_line_never_becomes_a_literal(root):
    overlay = make_overlay(root, env_text=OVERLAY_DEPLOY_ENV)
    value = env_of(overlay, root)["PANJA_PROJECT_DIR"]
    assert "$" not in value and "BASH_SOURCE" not in value


def test_plain_env_file_preferred_over_deploy_env(root):
    overlay = make_overlay(root, env_text=OVERLAY_DEPLOY_ENV)
    (overlay / "env").write_text("PANJA_DEPLOY_HOST=10.0.0.1\n", encoding="utf-8")
    assert env_of(overlay, root)["PANJA_DEPLOY_HOST"] == "10.0.0.1"


def test_unrecognised_keys_are_reported(root):
    overlay = make_overlay(root, env_text="SOMETHING_ELSE=1\n")
    assert "SOMETHING_ELSE" in notes_of(overlay, root)


def test_generated_file_carries_marker(root):
    overlay = make_overlay(root)
    lines, _ = up.build_env(overlay, root)
    assert lines[0] == up.GENERATED_MARKER


def test_generated_file_is_parseable_by_the_resolver(root):
    """Round-trip: what we write must be what project_paths reads back."""
    overlay = make_overlay(root, env_text=OVERLAY_DEPLOY_ENV,
                           sim_files=("testsite.json",))
    lines, _ = up.build_env(overlay, root)
    (root / ".env").write_text("\n".join(lines), encoding="utf-8")
    assert pp.project_dir(root=root) == overlay
    assert pp.env_value("PANJA_DEPLOY_HOST", root=root) == "192.168.1.10"


# ---------------------------------------------------------------------------
# Contract validation
# ---------------------------------------------------------------------------

def test_contract_check_reports_missing_required(root):
    overlay = make_overlay(root, contract=())
    missing_required, _ = up.check_contract(overlay)
    assert "device_cache.json" in missing_required


def test_contract_check_passes_with_required_file(root):
    overlay = make_overlay(root)
    missing_required, missing_optional = up.check_contract(overlay)
    assert missing_required == []
    assert "apex_zones.json" in missing_optional
