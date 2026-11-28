# Project Overlay Selection and Environment Configuration

**Version:** 1.0
**Date:** 2026-11-27
**Status:** Accepted

---

## 1. Context

Site data lives in a *project overlay* — a private repo cloned under the gitignored
`projects/` directory (see `README.md`). Every consumer needs to answer one question:
**which overlay is active?** Before this decision, six consumers answered it six
different ways:

| Consumer | Resolution order | Failure mode when `PANJA_PROJECT_DIR` is unset |
|---|---|---|
| `panja_bridge/device_names.py` | env → auto-discover single dir → deployed cache → example | none (correct) |
| `tools/merge_device_cache.py` | env → `projects/example` | reads from a path that does not exist |
| `tools/parse_landmark.py` | env → skip | silently drops site room/button lexicons |
| `tools/generate_automations.py` | env → skip | silently drops site light scopes |
| `tools/deploy.py` | env → `192.168.1.100` / `user` | deploys to a hardcoded stranger |
| `docker-compose.yml` | env → `./projects` | mounts the **parent** of all overlays |

The compose default was the most damaging. With the variable unset, `./projects` was
mounted at `/config/panja_project` and `PANJA_PROJECT_DIR` was then set *inside* the
container to that mount point. Env-var resolution won, found no `device_cache.json`
directly there (the real one sits one level down in `myhome/`), and Home Assistant
silently served the fictional example installation. No error, no warning — just the
wrong house.

Three further problems were specific to cross-platform work. The overlay convention
ships `deploy.env`, which is a **bash script**, not data:

```bash
export PANJA_PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
```

- `BASH_SOURCE` makes it unusable from PowerShell, and unreadable by Docker Compose
  or Python without spawning a shell.
- The absolute path it computes is shell-flavoured: Git Bash yields
  `/c/Projects/openphast/projects/myhome`, PowerShell expects
  `C:\Projects\openphast\projects\myhome`, macOS yields `/Users/...`. Docker
  Compose on Windows mishandles the MSYS form.
- `SIM_CONFIG=/sim/myhome.json` is a path *inside* the simulator container,
  sharing a namespace with host paths. It is meaningless on the host — and it
  was also simply wrong: `/sim` is where compose mounts the **repo's** bundled
  `sim/` directory, which never contained a site topology. The overlay ships
  its topology in its own `sim/` directory, so a site simulation run died on a
  missing config file. An overlay cannot know the mount layout this repo
  chooses, so it must not be the thing that states it.

---

## 2. Decision

### 2.1 One shared resolver, so the variable is usually unnecessary

Auto-discovery of a single directory under `projects/` already works and requires no
shell setup on any platform. Promote it to the single implementation used by every
consumer.

The canonical resolver is `ha_component/panja_bridge/project_paths.py`. Its placement
is forced by a deployment constraint: `ha_component/panja_bridge/` is copied
**standalone** into Home Assistant's `custom_components/`, so it may not import from
`tools/`. The dependency direction is therefore `tools/` → component, never the
reverse.

`panja_bridge/__init__.py` imports `homeassistant`, so `from panja_bridge import
project_paths` fails outside a Home Assistant environment. `project_paths.py` is
consequently a **leaf module with zero Home Assistant imports**, and `tools/_project.py`
loads it by file path via `importlib`. One implementation, no duplication, no drift,
and the tools remain runnable (and testable) without Home Assistant installed.

Resolution order, identical everywhere:

```
1. $PANJA_PROJECT_DIR      — explicit selection (absolute, or relative to repo root)
2. ./.env                  — PANJA_PROJECT_DIR=projects/<name>
3. projects/<single-dir>   — auto-discovered when exactly one overlay is cloned
4. none                    — callers fall back to bundled example data, or fail loudly
```

**Ambiguity is an error, not a silent fallback.** Zero or two-or-more directories under
`projects/` leaves the overlay unresolved; tools that require site data raise with a
message naming the candidates, instead of reading a nonexistent `projects/example` or
quietly skipping the overlay.

### 2.2 One `KEY=value` file for what cannot be discovered

Deploy host, user, capture interface and MAC are genuine configuration — not derivable
from the filesystem. They live in a repo-root `.env` containing no shell syntax:

```ini
PANJA_PROJECT_DIR=projects/myhome
PANJA_DEPLOY_HOST=192.168.1.10
PANJA_DEPLOY_USER=youruser
PANJA_IFACE=eth0
PANJA_MAC=02:00:00:00:00:01
```

Every consumer reads that format natively or near-natively:

| Consumer | How |
|---|---|
| Docker Compose | auto-loads repo-root `.env` — no flag, no change |
| Python | ~20-line parser in `project_paths.py`, no third-party dependency |
| bash / zsh | `set -a; . .env; set +a` |
| PowerShell | two-line regex loop (see `README.md`) |

A real process environment variable always wins over `.env`, so CI and one-off
overrides keep working.

### 2.3 Paths are relative to the repo root

`PANJA_PROJECT_DIR=projects/myhome` resolves correctly in Git Bash, PowerShell,
macOS, Linux and inside containers. Consumers join it against the repo root; absolute
values are still honoured for overlays cloned outside the tree. Storing an absolute
path is the same defect class as the `config/custom_components/panja_bridge` symlink
that pointed at a retired macOS checkout (fixed in `c9fd568`).

### 2.4 Container paths are derived, never copied from an overlay

`SIM_CONFIG` names a path inside the `panja-sim` container, so its value depends on a
mount layout that this repo owns and an overlay cannot know. `docker-compose.yml` now
mounts the active overlay at `/panja_project` in the sim service, and
`use_project.py` derives the value from the topology the overlay actually ships:

```
projects/<name>/sim/<file>.json   →   SIM_CONFIG=/panja_project/sim/<file>.json
```

A `SIM_CONFIG` found in an overlay's own env file is reported and ignored. With no
topology shipped, the variable is left unset and compose falls back to the repo's
bundled `/sim/example.json`. Two or more topologies is not guessed at: the variable is
left unset and the candidates are printed.

Compose's variable interpolation cannot test whether a file exists, so the derivation
belongs in the generator rather than in the compose file — but the value still never
reaches a human as something to maintain by hand.

### 2.5 A bootstrap command, not a symlink

Compose only auto-loads `.env` from the repo root, but the values belong to the overlay.
`tools/use_project.py <name>` generates the repo-root `.env` from the overlay and
validates that the contract files it promises are present.

Symlinking `.env` into the overlay was rejected: creating a symlink on Windows requires
`SeCreateSymbolicLinkPrivilege`, so it needs Developer Mode or elevation. This repo has
already been bitten by exactly that.

For backward compatibility `use_project.py` reads an overlay's existing bash
`deploy.env` — stripping `export`, inline comments and lines containing shell
substitution — so overlays need no change to benefit. Overlays may also ship a plain
`env` file, which takes precedence.

---

## 3. Consequences

**Good**

- Single-overlay work needs **no environment setup on any platform**: clone the overlay,
  and every consumer finds it.
- The silent wrong-data path in `docker-compose.yml` is gone.
- `tools/` becomes testable without Home Assistant installed, which also makes the
  resolver testable on Windows.
- The overlay contract stays dependency-free — no `python-dotenv`.

**Costs**

- `project_paths.py` sits inside the HA component but is consumed by `tools/` through an
  `importlib` shim. This is unusual and needs the comment it carries; it is the price of
  the component being deployable standalone.
- Two files can now select an overlay (`.env` and a real environment variable). The
  precedence is fixed and documented, and `use_project.py` prints what resolved.

**Neutral**

- `.env` is gitignored; `.env.example` is committed as the contract. No site data enters
  the public repo, per `CLAUDE.md`.

---

## 4. Alternatives rejected

| Alternative | Why not |
|---|---|
| `direnv` | Idiomatic on Unix, but Windows support is too weak to serve as the cross-platform story. |
| Exports in shell profiles | Invisible, drifts per machine, and never seen by Docker Compose or CI. |
| `python-dotenv` | A dependency for a 20-line parser; also pulls the overlay contract into pip territory. |
| Symlink `.env` to the overlay | Needs elevation on Windows (section 2.5). |
| Absolute paths in the env file | Shell-flavoured and host-specific (section 2.3). |
| Per-consumer defaults (status quo) | The six divergent fallbacks in section 1 are the defect being fixed. |
| Require `PANJA_PROJECT_DIR` everywhere | Breaks the documented zero-config offline simulation path. |

---

## 5. References

- `README.md` — overlay file contract and shell snippets
- `CLAUDE.md` — environment variable table, site-data rules
- `docs/architecture/deployment.md` — deployment scenarios and Docker networking
- `ha_component/panja_bridge/project_paths.py` — canonical resolver
- `tools/use_project.py` — `.env` generator
