# CLAUDE.md — openphast

Bridge from Panja/AMX PHAST home-automation hardware to Home Assistant:
a Linux C++20 daemon (`src/`) speaks the PHAST binary protocol over raw
IPX/Ethernet and serves device state over TCP (default port 4196); a Home
Assistant custom component (`ha_component/`) turns that into native HA
entities. See `README.md` for the full overview and `docs/architecture/`
for design decisions.

## Site-specific configuration (project overlays)

**No installation-specific data ever goes in this repo** — no device names,
room lists, security-zone maps, network addresses, or credentials. All of it
lives in a *project overlay*: a separate (typically private) repo cloned under
the gitignored `projects/` directory and selected via `PANJA_PROJECT_DIR`
(auto-discovered when exactly one project is cloned). The bundled fictional
example installation (`ha_component/panja_bridge/example_device_cache.json`,
`APEX6100_ZONE_MAP`, the tools' default tables) is the fallback and what the
test suite runs against. Overlay file formats are documented in `README.md`.

When adding a feature that needs site data, extend the overlay contract
(a new JSON file or key, loaded with a graceful fallback to example data) —
never hardcode real values.

### Local instructions extension

Site- and machine-specific instructions (deployment targets, container
names, hardware notes) belong in the overlay repo's `CLAUDE.md`. To load them,
create a gitignored `CLAUDE.local.md` in the repo root containing an import:

```markdown
@projects/<name>/CLAUDE.md
```

## Build and test

```bash
# C++ daemon (macOS build works for validation; runtime is Linux-only)
cmake -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build            # must succeed with zero errors and zero warnings
cd build && ctest --output-on-failure

# clang-tidy, reconciled against sonar-project.properties (what CI gates on).
# Needs clang-tidy + run-clang-tidy; Linux-only, like the daemon itself.
cmake -B build-tidy -DCMAKE_BUILD_TYPE=Debug -DBUILD_TESTING=OFF \
      -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_CXX_COMPILER=clang++
run-clang-tidy -p build-tidy -quiet "^$PWD/src/" > build/clang-tidy-report.txt
python3 tools/check_clang_tidy_suppressions.py build/clang-tidy-report.txt

# One-time: create .venv and install both test requirement sets
python3 tools/setup_dev.py          # --check reports status without installing

# HA component
cd ha_component && python3 -m pytest

# tools/ — overlay resolution, .env generation, compose rendering.
# Runs without Home Assistant installed (tools/requirements-dev.txt).
# The docker-compose tests skip where Docker is absent; CI runs them.
python3 -m pytest tools/tests

# Full offline simulation (daemon + MCU simulator, no hardware)
docker-compose --profile sim up --build
```

TDD is the norm here: write the failing test first (RED-GREEN-REFACTOR).
Coverage targets: 80%+ overall, 95%+ for packet encode/decode.

Two workflows run on every PR:

- `.github/workflows/ci.yml` — four jobs: the tools suite plus compose config
  validation, the HA component suite, the C++ build with ctest, and clang-tidy
  with a suppression audit. Home Assistant does not support Windows, so the
  component suite is Linux-only — on a Windows host run
  `tools/setup_dev.py --tools-only` and let CI cover the rest.
- `.github/workflows/claude-pr-review.yml` — a Claude review on every
  same-repo, non-draft PR, plus a `Claude verdict` check that blocks the
  merge on any Critical or Major finding (see **The review gate** below).
  It needs the repo secret `CLAUDE_CODE_OAUTH_TOKEN` (minted locally with
  `claude setup-token`); without it the review job skips cleanly rather
  than failing. The workflow header carries the full provisioning and
  security notes.

Merging stays a human act — never enable GitHub auto-merge on this repo.

### The review gate

`Claude verdict` fails when **either** of two independent checks says it
should, and the two are deliberately not wired to each other:

1. **The verdict.** The prompt maps findings to a verdict: any Critical or
   Major finding → `request-changes`, only Minor findings → `comment`, no
   findings at all → `approve`. A `request-changes` verdict fails the check.
2. **The backstop.** A later step re-reads the *posted review body* and
   fails on a populated Critical or Major section, or on a
   `Severity: CRITICAL`/`HIGH` item under the `Security Findings` heading —
   which carries its severity inline per finding, and whose name contains
   neither "Critical" nor "Major".

If the two disagree, the findings win: a body carrying a Major blocks the
merge whatever verdict the model chose.

- **Severity decides, not location.** A Major blocks even when it names
  code the PR did not touch. Fix it or disprove it — re-running the review
  is not a remedy.
- **Minor findings never block.** Don't inflate one to force a fix, and
  never soften a genuine Major to clear the gate.
- **Treat the backstop as the weaker half.** Both holes found in it so far
  (a security-only severity, and a bolded `**Severity**:` label) were
  caught by review rather than by its own tests, and every security-only
  path is still covered by synthetic review bodies alone. Read the step's
  comments before touching its regexes — they record which paths real
  reviews exercise, and why the scanner keys on a section containing a
  *list item* rather than on the heading: every body carries all severity
  headings, an approving one included.

## Hard rules

- **C++20, Linux-only runtime.** No Windows/ATL/COM dependencies.
- **`AF_PACKET` raw sockets only** — never `AF_IPX` (removed in kernel 5.15+).
  IPX headers are constructed by hand.
- **Packet structs use `#pragma pack(1)`** and must match the wire format
  exactly; protocol values are big-endian.
- **No MQTT.** The HA integration is a direct custom component over TCP.
- **Never suppress linter/static-analysis findings inline** (`// NOLINT`,
  `// NOSONAR`, per-line pragmas). Fix the code; project-level suppressions
  live only in `sonar-project.properties` with a written rationale. CI enforces
  both halves of that bargain: the `clang-tidy` job fails on a finding no entry
  covers **and** on an entry that matches no finding, since a rule key naming a
  check clang-tidy never emits reads as deliberate while protecting nothing.
- All C++ code goes in `src/`, HA Python code in `ha_component/`.

## Key protocol constants

```
PANJA_PORT:           0x1111   (MCU destination IPX socket)
INSTANCE_PORT_START:  0x4070   (client local ports, one per MCU)
MAX_PACKET_LENGTH:    256      (bytes, inclusive)
BROADCAST_FREQUENCY:  0x4000ms (~16 s CLIENT_PRESENT broadcasts)
HEARTBEAT_FREQUENCY:  0x1400ms (~5 s time/date to initialized MCUs)
IPX_BROADCAST:        FF:FF:FF:FF:FF:FF
```

Confirmed device type IDs (from live hardware): MLC=35, IMS=3, DMS=20,
RL8=5, RL6=27, AS16=2, IN7=6, IROUT=8, TCC=24, SB1/SB2=16/17,
Apex Destiny 6100=122. See `ha_component/panja_bridge/const.py` and
`src/panja/device_types.h`.

## Environment variables

| Variable | Used by | Purpose |
|---|---|---|
| `PANJA_PROJECT_DIR` | HA component, tools, docker-compose | selects the project overlay |
| `PANJA_DEPLOY_HOST` / `PANJA_DEPLOY_USER` | `tools/deploy.py` | daemon deploy target |
| `PANJA_IFACE` / `PANJA_MAC` | docker-compose | capture interface / host MAC |
| `SIM_CONFIG` | docker-compose (sim profile) | simulator topology JSON (in-container path) |

**Usually none of these need setting.** With exactly one overlay cloned under
`projects/`, it is auto-discovered by every consumer on every platform. The one
resolver is `ha_component/panja_bridge/project_paths.py` (a leaf module with no
HA imports); `tools/` reaches it through `tools/_project.py`, because the
component directory is deployed standalone and must never import from `tools/`.

For anything that cannot be discovered, values live in a gitignored repo-root
`.env` — plain `KEY=value`, no shell syntax, auto-loaded by Docker Compose and
read by the Python consumers. Generate it with
`python3 tools/use_project.py <name>`; the committed template is `env.example`.
Never add a per-consumer fallback for a missing overlay: tools that need site
data call `require_project_dir()` and fail loudly. See
`docs/architecture/project-overlay-config.md`.

Overlays may still ship a bash `deploy.env`; `use_project.py` reads it as data
rather than sourcing it, so it works from PowerShell too.

## HA dev container

`docker-compose.yml` runs Home Assistant with the component and the overlay
bind-mounted read-only, so Python changes only need a container restart:

```bash
python3 tools/use_project.py <name>      # optional: select overlay (writes .env)
docker compose up -d homeassistant       # (re)create with current mounts
docker restart homeassistant             # pick up component code changes
```

Compose auto-loads `.env`, so no shell sourcing is needed. Without it the
overlay mount defaults to the empty `examples/overlay/` placeholder and the
component serves bundled example data.

## Documentation map

| Path | Contents |
|---|---|
| `docs/architecture/driver-analysis.md` | in-depth PHAST protocol analysis |
| `docs/architecture/architecture.md` | system-level architecture |
| `docs/architecture/landmark-file-format.md` | Landmark `.ppj`/`.ppd` binary format |
| `docs/architecture/project-overlay-config.md` | overlay selection and `.env` contract |
| `docs/panja/` | per-device-type protocol notes |
