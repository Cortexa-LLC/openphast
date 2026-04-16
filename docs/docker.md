# Docker Compose Integration Stack

This document describes how to run the **panja-bridge** daemon and **Home
Assistant** together using Docker Compose for end-to-end integration testing.

---

## Prerequisites

| Requirement | Version |
|---|---|
| Docker Engine | 24+ |
| Docker Compose plugin | v2.20+ (`docker compose` or `docker-compose`) |
| Linux host (or Linux VM) | Required for `network_mode: host` |

> **macOS / Windows:** `network_mode: host` is not supported on Docker Desktop.
> Use a Linux VM (e.g. Lima, Colima, or a VirtualBox guest) or a remote Linux
> Docker host.

---

## Quick Start

```bash
# 1. Clone / enter the project
cd ~/Projects/HomeControl

# 2. (Optional) Set the Ethernet interface and MAC for the bridge
export PANJA_IFACE=eth0          # default: eth0
export PANJA_MAC=AA:BB:CC:DD:EE:FF   # default: 00:00:00:00:00:00

# 3. Build and start the stack
docker-compose up --build

# 4. Open Home Assistant
open http://localhost:8123
```

The first `up --build` compiles the C++ daemon from source (builder stage).
Subsequent runs use the cached image unless source files change.

---

## Services

### `panja-bridge`

| Setting | Value |
|---|---|
| Dockerfile | `./Dockerfile` (multi-stage) |
| Network mode | `host` |
| Capabilities | `CAP_NET_RAW` |
| TCP server | `0.0.0.0:4196` |
| Log driver | `json-file` (max 10 MB, 3 files) |

The daemon requires `CAP_NET_RAW` to open `AF_PACKET` raw Ethernet sockets.
`network_mode: host` is required so the socket can see real (or simulated)
Ethernet traffic on the host network interfaces.

Override the Ethernet interface and MAC via environment variables:

```bash
PANJA_IFACE=enp3s0 PANJA_MAC=DE:AD:BE:EF:CA:FE docker-compose up
```

### `homeassistant`

| Setting | Value |
|---|---|
| Image | `ghcr.io/home-assistant/home-assistant:stable` |
| Network mode | `host` |
| UI port | `8123` |
| Custom component | `./ha_component/panja_bridge` → `/config/custom_components/panja_bridge` |
| Configuration | `./config/configuration.yaml` → `/config/configuration.yaml` |
| Persistent data | Docker volume `ha-config` |

The `panja_bridge` custom component is bind-mounted **read-only** from the
repository source tree, so source edits are reflected immediately on the next
HA restart (no rebuild needed).

---

## First-Run Setup

1. Navigate to <http://localhost:8123>.
2. Complete the Home Assistant onboarding wizard.
3. Go to **Settings → Devices & Services → + Add Integration**.
4. Search for **"Panja Bridge"** and click it.
5. Enter the bridge address (`localhost`) and port (`4196`).
6. Finish setup — media players and switches should appear.

---

## Useful Commands

```bash
# Start in the background
docker-compose up -d --build

# Follow logs for both services
docker-compose logs -f

# Follow only the bridge logs
docker-compose logs -f panja-bridge

# Restart Home Assistant (picks up component source changes)
docker-compose restart homeassistant

# Stop and remove containers (volume is preserved)
docker-compose down

# Stop and remove containers AND the HA config volume (full reset)
docker-compose down -v

# Rebuild the daemon image after C++ source changes
docker-compose build panja-bridge
docker-compose up -d --no-deps panja-bridge
```

---

## Dockerfile Overview

The `Dockerfile` uses a **two-stage build**:

| Stage | Base image | Purpose |
|---|---|---|
| `builder` | `ubuntu:22.04` | cmake + clang, compiles the daemon |
| `runtime` | `ubuntu:22.04` | Minimal image, only the binary |

Tests are disabled in the Docker build (`-DBUILD_TESTING=OFF`) to avoid the
GoogleTest network fetch and keep image build times short.  Run unit tests
natively:

```bash
cmake -B build -DBUILD_TESTING=ON
cmake --build build -j$(nproc)
cd build && ctest --output-on-failure
```

---

## Troubleshooting

### `network_mode: host` not working on macOS

Docker Desktop on macOS uses a Linux VM; `host` networking maps to the VM's
network, not the Mac's. Use [Colima](https://github.com/abiosoft/colima) or a
dedicated Linux VM and run `docker-compose` there.

### HA shows "Integration not found"

The custom component is loaded at HA startup.  If you added the component after
HA was already running:

```bash
docker-compose restart homeassistant
```

### panja-bridge exits immediately

Check the logs:

```bash
docker-compose logs panja-bridge
```

If the error is `SIOCGIFINDEX: No such device`, the `PANJA_IFACE` interface
does not exist on the host.  List available interfaces:

```bash
ip link show
```

Then set `PANJA_IFACE` accordingly.

### Permission denied on AF_PACKET socket

Confirm `CAP_NET_RAW` is present:

```bash
docker inspect panja-bridge --format '{{.HostConfig.CapAdd}}'
# Expected: [NET_RAW]
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Host network (network_mode: host)                      │
│                                                         │
│  ┌──────────────────┐       TCP :4196      ┌──────────┐ │
│  │  panja-bridge    │ ◄───────────────────► │   HA     │ │
│  │  (CAP_NET_RAW)   │                      │  :8123   │ │
│  └────────┬─────────┘                      └──────────┘ │
│           │ AF_PACKET                                   │
│           │ raw Ethernet                                │
│      eth0 / enp3s0 / ...                               │
└─────────────────────────────────────────────────────────┘
```

The daemon receives raw Ethernet frames via `AF_PACKET`, translates them to
Panja device events, and exposes them over TCP to Home Assistant.
