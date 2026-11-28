"""Tests for the shared project-overlay resolver.

These import the canonical resolver through ``tools/_project.py``, which loads
``ha_component/panja_bridge/project_paths.py`` by file path.  That keeps the
suite runnable without Home Assistant installed — see
``docs/architecture/project-overlay-config.md`` section 2.1.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import _project as pp


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_root(tmp_path: Path) -> Path:
    """A repo-root-shaped directory with an empty projects/ dir."""
    (tmp_path / "projects").mkdir()
    return tmp_path


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    """Never let the real environment leak into a resolution test."""
    for key in ("PANJA_PROJECT_DIR", "PANJA_DEPLOY_HOST", "PANJA_DEPLOY_USER"):
        monkeypatch.delenv(key, raising=False)


def _overlay(root: Path, name: str) -> Path:
    d = root / "projects" / name
    d.mkdir(parents=True)
    (d / "device_cache.json").write_text("{}", encoding="utf-8")
    return d


# ---------------------------------------------------------------------------
# parse_env  (pure string -> dict)
# ---------------------------------------------------------------------------

def test_parse_env_basic():
    assert pp.parse_env("FOO=bar\nBAZ=qux\n") == {"FOO": "bar", "BAZ": "qux"}


def test_parse_env_skips_blanks_and_comments():
    text = "\n# a comment\n\nFOO=bar\n   # indented comment\n"
    assert pp.parse_env(text) == {"FOO": "bar"}


def test_parse_env_strips_export_prefix():
    assert pp.parse_env("export FOO=bar\n") == {"FOO": "bar"}


def test_parse_env_strips_unquoted_inline_comment():
    # Overlay deploy.env files use exactly this shape.
    text = "PANJA_DEPLOY_HOST=192.168.1.10   # the deploy VM\n"
    assert pp.parse_env(text) == {"PANJA_DEPLOY_HOST": "192.168.1.10"}


def test_parse_env_keeps_hash_inside_quotes():
    assert pp.parse_env('FOO="a # b"\n') == {"FOO": "a # b"}


@pytest.mark.parametrize("line,expected", [
    ('FOO="bar"', "bar"),
    ("FOO='bar'", "bar"),
    ('FOO="bar baz"', "bar baz"),
])
def test_parse_env_strips_surrounding_quotes(line, expected):
    assert pp.parse_env(line + "\n") == {"FOO": expected}


def test_parse_env_skips_shell_substitution():
    """A bash deploy.env self-locating line must not become a literal value."""
    text = (
        'export PANJA_PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        "export PANJA_DEPLOY_USER=youruser\n"
    )
    assert pp.parse_env(text) == {"PANJA_DEPLOY_USER": "youruser"}


def test_parse_env_skips_backtick_substitution():
    assert pp.parse_env("FOO=`hostname`\nBAR=ok\n") == {"BAR": "ok"}


def test_parse_env_skips_variable_expansion():
    assert pp.parse_env("FOO=$HOME/x\nBAR=ok\n") == {"BAR": "ok"}


def test_parse_env_skips_lines_without_assignment():
    assert pp.parse_env("set -a\nFOO=bar\n") == {"FOO": "bar"}


def test_parse_env_ignores_empty_key():
    assert pp.parse_env("=orphan\nFOO=bar\n") == {"FOO": "bar"}


def test_parse_env_allows_equals_in_value():
    assert pp.parse_env("FOO=a=b=c\n") == {"FOO": "a=b=c"}


def test_parse_env_allows_empty_value():
    assert pp.parse_env("FOO=\n") == {"FOO": ""}


# ---------------------------------------------------------------------------
# env_value  (process env  >  .env  >  default)
# ---------------------------------------------------------------------------

def test_env_value_process_env_wins(fake_root, monkeypatch):
    (fake_root / ".env").write_text("PANJA_DEPLOY_HOST=from-file\n", encoding="utf-8")
    monkeypatch.setenv("PANJA_DEPLOY_HOST", "from-process")
    assert pp.env_value("PANJA_DEPLOY_HOST", root=fake_root) == "from-process"


def test_env_value_falls_back_to_env_file(fake_root):
    (fake_root / ".env").write_text("PANJA_DEPLOY_HOST=from-file\n", encoding="utf-8")
    assert pp.env_value("PANJA_DEPLOY_HOST", root=fake_root) == "from-file"


def test_env_value_default_when_absent(fake_root):
    assert pp.env_value("PANJA_DEPLOY_HOST", default="fb", root=fake_root) == "fb"


def test_env_value_default_when_no_env_file(fake_root):
    assert not (fake_root / ".env").exists()
    assert pp.env_value("PANJA_DEPLOY_USER", default="nobody", root=fake_root) == "nobody"


def test_env_value_empty_process_var_is_not_a_value(fake_root, monkeypatch):
    """An empty export must not mask the .env value."""
    (fake_root / ".env").write_text("PANJA_DEPLOY_HOST=from-file\n", encoding="utf-8")
    monkeypatch.setenv("PANJA_DEPLOY_HOST", "")
    assert pp.env_value("PANJA_DEPLOY_HOST", root=fake_root) == "from-file"


# ---------------------------------------------------------------------------
# project_dir  (env  >  .env  >  auto-discovery  >  None)
# ---------------------------------------------------------------------------

def test_project_dir_env_var_absolute(fake_root, tmp_path, monkeypatch):
    outside = tmp_path / "elsewhere" / "myhome"
    outside.mkdir(parents=True)
    monkeypatch.setenv("PANJA_PROJECT_DIR", str(outside))
    assert pp.project_dir(root=fake_root) == outside


def test_project_dir_env_var_relative_joins_repo_root(fake_root, monkeypatch):
    overlay = _overlay(fake_root, "myhome")
    monkeypatch.setenv("PANJA_PROJECT_DIR", "projects/myhome")
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_env_var_relative_with_backslashes(fake_root, monkeypatch):
    """PowerShell users will type a Windows-flavoured relative path."""
    overlay = _overlay(fake_root, "myhome")
    monkeypatch.setenv("PANJA_PROJECT_DIR", "projects\\myhome")
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_windows_absolute_is_not_joined_to_repo_root(fake_root, monkeypatch):
    """A .env written on Windows, read on POSIX, must not resolve under the repo.

    Path.is_absolute() is platform-dependent, so "C:/sites/myhome" looks
    relative on Linux. Joining it under the repo root would silently point at
    repo_root/C:/sites/myhome; the honest outcome is to keep it absolute so a
    caller using require_project_dir() fails loudly on a missing overlay.
    """
    monkeypatch.setenv("PANJA_PROJECT_DIR", r"C:\sites\myhome")
    resolved = pp.project_dir(root=fake_root)
    assert resolved == Path("C:/sites/myhome")
    assert fake_root not in resolved.parents


def test_project_dir_unc_absolute_is_not_joined_to_repo_root(fake_root, monkeypatch):
    monkeypatch.setenv("PANJA_PROJECT_DIR", r"\\nas\sites\myhome")
    resolved = pp.project_dir(root=fake_root)
    assert resolved == Path("//nas/sites/myhome")
    assert fake_root not in resolved.parents


def test_project_dir_from_env_file(fake_root):
    overlay = _overlay(fake_root, "myhome")
    (fake_root / ".env").write_text("PANJA_PROJECT_DIR=projects/myhome\n", encoding="utf-8")
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_autodiscovers_single_overlay(fake_root):
    overlay = _overlay(fake_root, "myhome")
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_none_when_projects_empty(fake_root):
    assert pp.project_dir(root=fake_root) is None


def test_project_dir_none_when_projects_missing(tmp_path):
    assert pp.project_dir(root=tmp_path) is None


def test_project_dir_none_when_ambiguous(fake_root):
    _overlay(fake_root, "myhome")
    _overlay(fake_root, "othersite")
    assert pp.project_dir(root=fake_root) is None


def test_project_dir_ignores_pycache_and_dotdirs(fake_root):
    overlay = _overlay(fake_root, "myhome")
    (fake_root / "projects" / "__pycache__").mkdir()
    (fake_root / "projects" / ".git").mkdir()
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_ignores_stray_files(fake_root):
    overlay = _overlay(fake_root, "myhome")
    (fake_root / "projects" / "README.md").write_text("x", encoding="utf-8")
    assert pp.project_dir(root=fake_root) == overlay


def test_project_dir_env_var_beats_env_file(fake_root, monkeypatch):
    chosen = _overlay(fake_root, "chosen")
    _overlay(fake_root, "other")
    (fake_root / ".env").write_text("PANJA_PROJECT_DIR=projects/other\n", encoding="utf-8")
    monkeypatch.setenv("PANJA_PROJECT_DIR", "projects/chosen")
    assert pp.project_dir(root=fake_root) == chosen


def test_project_dir_env_file_beats_autodiscovery(fake_root):
    _overlay(fake_root, "a")
    b = _overlay(fake_root, "b")
    (fake_root / ".env").write_text("PANJA_PROJECT_DIR=projects/b\n", encoding="utf-8")
    assert pp.project_dir(root=fake_root) == b


def test_project_dir_explicit_missing_path_is_returned(fake_root, monkeypatch):
    """Explicit beats implicit: the caller decides what a missing dir means."""
    monkeypatch.setenv("PANJA_PROJECT_DIR", "projects/typo")
    assert pp.project_dir(root=fake_root) == fake_root / "projects" / "typo"


# ---------------------------------------------------------------------------
# require_project_dir  (loud failure instead of silent wrong data)
# ---------------------------------------------------------------------------

def test_require_project_dir_returns_resolved(fake_root):
    overlay = _overlay(fake_root, "myhome")
    assert pp.require_project_dir(root=fake_root) == overlay


def test_require_project_dir_raises_when_none(fake_root):
    with pytest.raises(pp.ProjectOverlayError) as exc:
        pp.require_project_dir(root=fake_root)
    assert "PANJA_PROJECT_DIR" in str(exc.value)


def test_require_project_dir_names_candidates_when_ambiguous(fake_root):
    _overlay(fake_root, "myhome")
    _overlay(fake_root, "othersite")
    with pytest.raises(pp.ProjectOverlayError) as exc:
        pp.require_project_dir(root=fake_root)
    msg = str(exc.value)
    assert "myhome" in msg and "othersite" in msg


def test_require_project_dir_raises_when_explicit_path_missing(fake_root, monkeypatch):
    monkeypatch.setenv("PANJA_PROJECT_DIR", "projects/typo")
    with pytest.raises(pp.ProjectOverlayError) as exc:
        pp.require_project_dir(root=fake_root)
    assert "typo" in str(exc.value)


# ---------------------------------------------------------------------------
# repo_root
# ---------------------------------------------------------------------------

def test_repo_root_locates_actual_repo():
    """The real module must resolve to a tree containing ha_component/ and tools/."""
    root = pp.repo_root()
    assert (root / "ha_component" / "panja_bridge").is_dir()
    assert (root / "tools").is_dir()
