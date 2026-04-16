# Deployment Architecture & Docker Networking

**Version:** 1.0
**Date:** 2026-04-15
**Status:** Current

---

## 1. Deployment Scenarios

There are two distinct scenarios, each with different constraints driven by `AF_PACKET` raw socket requirements.

---

### Scenario A — Development & Smoke Testing (Mac + Docker Desktop)

```
Mac (Docker Desktop)
└── Linux VM (managed by Docker Desktop)
    ├── panja-sim  (network_mode: host → loopback lo)
    │   └── AF_PACKET on lo — emits RL8/IMS/AS16 PHAST events
    ├── panja-bridge  (network_mode: host → loopback lo)
    │   └── AF_PACKET on lo — receives sim events, serves TCP :4196
    └── homeassistant  (network_mode: host)
        └── TCP → localhost:4196 (panja-bridge)
        └── HTTP :8123 → Mac browser (via Docker port mapping)
```

**Why this works on Mac:**
- `network_mode: host` inside Docker Desktop shares the Linux VM's network namespace
- All three containers are inside the same VM, so `lo` (loopback) connects them
- panja-sim and panja-bridge communicate over AF_PACKET on `lo` — no physical NIC needed
- HA connects to panja-bridge on `127.0.0.1:4196` (same host namespace)
- Mac browser reaches HA at `http://localhost:8123`

**Limitation:** The Docker VM's NIC is NAT'd — it cannot see real Panja MCU broadcasts on the physical LAN. This scenario is simulation-only.

**Use for:** Smoke testing, CI, development iteration.

---

### Scenario B — Production (Linux Host on Physical LAN)

```
Physical LAN (Ethernet broadcast domain)
├── Panja MCU  (broadcasts IPX/PHAST frames on Ethernet)
└── Linux host  (Raspberry Pi 4, Ubuntu VM, or any Linux box)
    ├── panja-bridge container
    │   network_mode: host
    │   cap_add: [NET_RAW, NET_ADMIN]
    │   └── AF_PACKET socket on eth0 → sees real MCU broadcasts
    │   └── TCP :4196 on localhost
    └── homeassistant container
        network_mode: host
        └── TCP → localhost:4196 (panja-bridge)
        └── HTTP :8123 → accessible from Mac browser on LAN
```

**Why this requires Linux:**
- `network_mode: host` on a Linux Docker host shares the **real** machine's network stack
- AF_PACKET socket on `eth0` can capture actual IPX Ethernet frames from the Panja MCU
- `CAP_NET_RAW` grants the container permission to open raw sockets

**Why this does NOT work on Docker Desktop (Mac):**
- `network_mode: host` on Mac shares the VM's virtual NIC, not the Mac's physical NIC
- The VM NIC is NAT'd through a hypervisor bridge — Panja IPX broadcasts never reach it
- AF_PACKET sockets open without error but receive no MCU traffic

**Linux host options:**

| Option | Notes |
|---|---|
| Raspberry Pi 4 (Raspberry Pi OS) | Ideal — low power, 24/7, wired Ethernet |
| Ubuntu/Debian box on the LAN | Any modern kernel (5.4+) works |
| Linux VM (UTM/Parallels on Mac) with **bridged** NIC | VM NIC must be bridged (not NAT'd) to the physical LAN |
| Cloud VM | Not viable — no physical access to the Panja LAN segment |

---

## 2. Network Constraint: IPX Broadcast Domain

The Panja MCU communicates via **IPX over Ethernet (EtherType 0x8137)**. IPX is not routed across Layer-3 boundaries.

**Critical requirement:** The Linux host running `panja-bridge` must be on the **same Ethernet broadcast domain** (same VLAN/subnet, not separated by a router) as the Panja MCU.

This means:
- Wired Ethernet preferred (most reliable for raw frame capture)
- If using a switch, standard unmanaged switch is fine
- Routed VLANs will not work — IPX broadcasts don't cross routers

---

## 3. Quick Start

### Development (Mac)

```bash
# Build and start the full stack (sim + daemon + HA)
docker-compose up

# HA UI
open http://localhost:8123

# First run: complete HA onboarding, then add panja_bridge integration
# Settings → Integrations → Add Integration → Panja Bridge
# Host: localhost  Port: 4196
```

### Production (Linux host on LAN)

```bash
# On the Linux host, clone the repo and run:
docker-compose up -d

# HA UI (from Mac browser on same LAN)
open http://<linux-host-ip>:8123
```

### panja-sim standalone (Linux, for testing without Docker)

```bash
# Requires CAP_NET_RAW (run as root or with sudo)
sudo build/bin/panja-sim --iface lo --devices RL8:1:1,IMS:1:2,AS16:1:3
```

---

## 4. Port Reference

| Port | Protocol | Purpose |
|---|---|---|
| 4196 | TCP | panja-bridge IPC (daemon → HA component) |
| 8123 | HTTP | Home Assistant UI and REST API |
| 0x8137 | EtherType | IPX over Ethernet (Panja PHAST frames) |
| 0x1111 | IPX socket | Panja MCU destination port (PANJA_PORT) |

---

## 5. Key Architectural Decisions

| Decision | Rationale |
|---|---|
| `network_mode: host` for daemon | AF_PACKET requires access to the host's real network namespace |
| `CAP_NET_RAW` only (not `--privileged`) | Least-privilege — only raw socket capability needed |
| TCP on localhost for daemon↔HA IPC | Simple, no MQTT broker dependency, works across Docker network namespaces when both use host mode |
| `lo` for simulation testing | Loopback works for AF_PACKET on Linux; no physical NIC needed for sim↔daemon |
| Multi-stage Dockerfile | Builder stage has full toolchain; runtime stage has only the binary (~50MB vs ~800MB) |

---

## 6. macOS Development Notes

Docker Desktop for Mac runs containers inside a lightweight Linux VM. This is transparent for most workloads but has implications for `network_mode: host`:

- Host mode inside Docker Desktop = Linux VM's network namespace (not the Mac's)
- The VM has a single virtual NIC (`eth0`) connected to a NAT bridge
- Physical LAN traffic is not visible to containers in host mode on Mac
- **Workaround for development:** Use `panja-sim` in the same VM — simulation traffic stays on `lo` inside the VM and is fully visible to all containers

For accessing real Panja hardware from a Mac-based development setup, the recommended path is to deploy the production stack (Scenario B) on a Raspberry Pi or Linux VM with a bridged NIC, and develop/iterate against it over the network.
