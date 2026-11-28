"""Project-overlay and environment resolution, shared by the HA component and tools/.

This is the single implementation of the question "which project overlay is
active?".  See ``docs/architecture/project-overlay-config.md``.

LEAF MODULE — do not add imports of ``homeassistant``, of the rest of
``panja_bridge``, or of anything under ``tools/``.

``ha_component/panja_bridge/`` is copied *standalone* into Home Assistant's
``custom_components/``, so it must never import from ``tools/``; the dependency
direction is tools -> component.  Because ``panja_bridge/__init__.py`` does
import Home Assistant, ``tools/_project.py`` loads this file by path with
``importlib`` rather than importing the package.  Keeping this module free of
imports beyond the standard library is what makes that work.

Resolution order (identical for every consumer):

    1. $PANJA_PROJECT_DIR     explicit selection; absolute, or relative to the repo root
    2. ./.env                 PANJA_PROJECT_DIR=projects/<name>
    3. projects/<single-dir>  auto-discovered when exactly one overlay is cloned
    4. None                   caller falls back to bundled example data, or fails loudly

When the component is deployed standalone into Home Assistant there is no repo
root above it, so steps 1-2 still work via the real environment while step 3
simply finds nothing — the component then falls back to its bundled example
data, which is the documented behaviour.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

__all__ = [
    "ENV_FILE_NAME",
    "PROJECTS_DIR_NAME",
    "PROJECT_DIR_VAR",
    "ProjectOverlayError",
    "repo_root",
    "parse_env",
    "load_env",
    "env_value",
    "project_dir",
    "require_project_dir",
    "overlay_candidates",
]

ENV_FILE_NAME = ".env"
PROJECTS_DIR_NAME = "projects"
PROJECT_DIR_VAR = "PANJA_PROJECT_DIR"


class ProjectOverlayError(RuntimeError):
    """Raised when site data is required but no single overlay could be resolved."""


# ---------------------------------------------------------------------------
# Repo root
# ---------------------------------------------------------------------------

def repo_root() -> Path:
    """Return the repo root: <root>/ha_component/panja_bridge/project_paths.py."""
    return Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# .env parsing
# ---------------------------------------------------------------------------

def _is_identifier(key: str) -> bool:
    return bool(key) and (key[0].isalpha() or key[0] == "_") and all(
        c.isalnum() or c == "_" for c in key
    )


def parse_env(text: str) -> dict[str, str]:
    """Parse ``KEY=value`` lines into a dict.

    Deliberately not a shell.  Accepts the subset that is portable across
    Docker Compose, Python, bash and PowerShell:

    - blank lines and ``#`` comments are ignored
    - a leading ``export`` is tolerated, so an overlay's bash ``deploy.env``
      can be read without executing it
    - single or double quotes around a value are stripped
    - an unquoted value is truncated at the first `` #`` (space-hash)
    - **lines whose value needs a shell are skipped entirely** — ``$(...)``,
      backticks and ``$VAR`` cannot be evaluated here, and silently storing
      them as literals would be worse than dropping them
    """
    out: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") or line.startswith("export\t"):
            line = line[len("export"):].lstrip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        if not _is_identifier(key):
            continue

        # Anything requiring shell evaluation is dropped rather than guessed at.
        if "$" in value or "`" in value:
            continue

        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            # Strip an unquoted trailing comment (" # ...").
            for marker in (" #", "\t#"):
                idx = value.find(marker)
                if idx != -1:
                    value = value[:idx]
            value = value.strip()

        out[key] = value
    return out


def env_path(root: Optional[Path] = None) -> Path:
    """Return the path of the repo-root .env file (whether or not it exists)."""
    return (root or repo_root()) / ENV_FILE_NAME


def load_env(root: Optional[Path] = None) -> dict[str, str]:
    """Load the repo-root .env file, or an empty dict if it is absent/unreadable."""
    path = env_path(root)
    try:
        return parse_env(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {}


def env_value(
    name: str,
    default: Optional[str] = None,
    root: Optional[Path] = None,
) -> Optional[str]:
    """Return *name* from the process environment, else ``.env``, else *default*.

    A real environment variable always wins, so CI and one-off overrides keep
    working.  An empty value counts as unset in both sources.
    """
    from_process = os.environ.get(name)
    if from_process:
        return from_process
    from_file = load_env(root).get(name)
    if from_file:
        return from_file
    return default


# ---------------------------------------------------------------------------
# Overlay resolution
# ---------------------------------------------------------------------------

def overlay_candidates(root: Optional[Path] = None) -> list[Path]:
    """Return the overlay directories cloned under ``projects/``, sorted by name.

    Dot-directories and underscore-prefixed names (``.git``, ``__pycache__``)
    are not overlays.
    """
    projects_root = (root or repo_root()) / PROJECTS_DIR_NAME
    if not projects_root.is_dir():
        return []
    return sorted(
        (
            p
            for p in projects_root.iterdir()
            if p.is_dir() and not p.name.startswith((".", "_"))
        ),
        key=lambda p: p.name,
    )


# Drive-letter ("C:/site") and UNC ("//host/share") prefixes, tested after
# backslashes have been normalised to forward slashes.
_WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:/|//)")


def _is_absolute(value: str) -> bool:
    """True for POSIX, Windows drive-letter and UNC absolute paths alike.

    ``Path.is_absolute()`` is platform-dependent: on POSIX it reports False for
    ``C:/site``, so a ``.env`` written on Windows and read on Linux would be
    joined under the repo root and silently resolve somewhere plausible but
    wrong. Treating it as absolute instead lets it fail loudly as a missing
    overlay, which is the honest outcome.
    """
    return Path(value).is_absolute() or bool(_WINDOWS_ABSOLUTE.match(value))


def project_dir(root: Optional[Path] = None) -> Optional[Path]:
    """Return the active project overlay directory, or None if unresolved.

    An explicitly configured path is returned even when it does not exist:
    explicit beats implicit, and the caller decides whether a missing overlay is
    fatal (see :func:`require_project_dir`) or merely means example data.
    """
    root = root or repo_root()

    configured = env_value(PROJECT_DIR_VAR, root=root)
    if configured:
        # Normalise so a PowerShell-flavoured relative path works everywhere.
        normalised = configured.replace("\\", "/")
        path = Path(normalised)
        return path if _is_absolute(normalised) else root / path

    candidates = overlay_candidates(root)
    if len(candidates) == 1:
        return candidates[0]
    return None


def require_project_dir(root: Optional[Path] = None) -> Path:
    """Return the active overlay directory, or raise :class:`ProjectOverlayError`.

    For consumers that cannot do anything useful with example data.  Failing
    loudly here is the point: the previous per-consumer fallbacks silently read
    a nonexistent ``projects/example`` or skipped site data altogether.
    """
    root = root or repo_root()
    resolved = project_dir(root=root)

    if resolved is None:
        candidates = overlay_candidates(root)
        if not candidates:
            raise ProjectOverlayError(
                f"No project overlay found under {root / PROJECTS_DIR_NAME}.\n"
                f"Clone one (git clone <private-overlay-repo> "
                f"{PROJECTS_DIR_NAME}/<name>), or set {PROJECT_DIR_VAR}."
            )
        names = ", ".join(p.name for p in candidates)
        raise ProjectOverlayError(
            f"Ambiguous project overlay: {len(candidates)} found under "
            f"{root / PROJECTS_DIR_NAME} ({names}).\n"
            f"Select one with 'python tools/use_project.py <name>', or set "
            f"{PROJECT_DIR_VAR}."
        )

    if not resolved.is_dir():
        raise ProjectOverlayError(
            f"{PROJECT_DIR_VAR} points at {resolved}, which is not a directory."
        )
    return resolved
