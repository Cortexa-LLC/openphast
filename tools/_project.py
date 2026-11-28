"""Access to the canonical project-overlay resolver from tools/.

The resolver lives in ``ha_component/panja_bridge/project_paths.py`` because
that directory is deployed standalone into Home Assistant and therefore may not
import from ``tools/`` — the dependency direction is tools -> component.

``panja_bridge/__init__.py`` imports ``homeassistant``, which is not installed
for tool or test runs, so a plain ``from panja_bridge import project_paths``
would fail.  Loading the leaf module by file path sidesteps the package
``__init__`` entirely and keeps one implementation with no duplication.

See ``docs/architecture/project-overlay-config.md`` section 2.1.

Usage::

    from _project import require_project_dir, env_value
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_MODULE_PATH = (
    Path(__file__).resolve().parent.parent
    / "ha_component"
    / "panja_bridge"
    / "project_paths.py"
)

_MODULE_NAME = "panja_project_paths"


def _load():
    cached = sys.modules.get(_MODULE_NAME)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, _MODULE_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise ImportError(f"cannot load project_paths from {_MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


project_paths = _load()

ENV_FILE_NAME = project_paths.ENV_FILE_NAME
PROJECTS_DIR_NAME = project_paths.PROJECTS_DIR_NAME
PROJECT_DIR_VAR = project_paths.PROJECT_DIR_VAR
ProjectOverlayError = project_paths.ProjectOverlayError
repo_root = project_paths.repo_root
parse_env = project_paths.parse_env
env_path = project_paths.env_path
load_env = project_paths.load_env
env_value = project_paths.env_value
project_dir = project_paths.project_dir
require_project_dir = project_paths.require_project_dir
overlay_candidates = project_paths.overlay_candidates

__all__ = [
    "ENV_FILE_NAME",
    "PROJECTS_DIR_NAME",
    "PROJECT_DIR_VAR",
    "ProjectOverlayError",
    "repo_root",
    "parse_env",
    "env_path",
    "load_env",
    "env_value",
    "project_dir",
    "require_project_dir",
    "overlay_candidates",
]
