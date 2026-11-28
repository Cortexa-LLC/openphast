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

# HA component
cd ha_component && python3 -m pytest

# Full offline simulation (daemon + MCU simulator, no hardware)
docker-compose --profile sim up --build
```

TDD is the norm here: write the failing test first (RED-GREEN-REFACTOR).
Coverage targets: 80%+ overall, 95%+ for packet encode/decode.

`.github/workflows/claude-pr-review.yml` posts an advisory Claude review on
every same-repo, non-draft PR, plus a `Claude verdict` check that fails only on
a request-changes verdict. It needs the repo secret `CLAUDE_CODE_OAUTH_TOKEN`
(minted locally with `claude setup-token`); without it the review job skips
cleanly rather than failing. The workflow header carries the full provisioning
and security notes. Merging stays a human act — never enable GitHub auto-merge
on this repo.

## Hard rules

- **C++20, Linux-only runtime.** No Windows/ATL/COM dependencies.
- **`AF_PACKET` raw sockets only** — never `AF_IPX` (removed in kernel 5.15+).
  IPX headers are constructed by hand.
- **Packet structs use `#pragma pack(1)`** and must match the wire format
  exactly; protocol values are big-endian.
- **No MQTT.** The HA integration is a direct custom component over TCP.
- **Never suppress linter/static-analysis findings inline** (`// NOLINT`,
  `// NOSONAR`, per-line pragmas). Fix the code; project-level suppressions
  live only in `sonar-project.properties` with a written rationale.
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
| `SIM_CONFIG` | docker-compose (sim profile) | simulator topology JSON |

Overlays conventionally ship a `deploy.env` that exports all of these —
`source projects/<name>/deploy.env` before deploying.

## HA dev container

`docker-compose.yml` runs Home Assistant with the component and the overlay
bind-mounted read-only, so Python changes only need a container restart:

```bash
source projects/<name>/deploy.env        # optional: select overlay
docker compose up -d homeassistant       # (re)create with current mounts
docker restart homeassistant             # pick up component code changes
```

## Documentation map

| Path | Contents |
|---|---|
| `docs/architecture/driver-analysis.md` | in-depth PHAST protocol analysis |
| `docs/architecture/architecture.md` | system-level architecture |
| `docs/architecture/landmark-file-format.md` | Landmark `.ppj`/`.ppd` binary format |
| `docs/panja/` | per-device-type protocol notes |
