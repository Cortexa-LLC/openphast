# HomeControl Architecture

**Version:** 0.1 (Initial)
**Date:** 2026-04-13
**Status:** Draft

---

## 1. Overview

HomeControl replaces a legacy **Panja/AMX Landmark** home automation control system with a
modern, open-source stack centered on Home Assistant (HA). The existing system runs Panja's
Landmark software and communicates with Panja MCUs over IPX/SPX using a proprietary binary
protocol called PHAST. The goal is to preserve all device functionality while migrating
control to HA, exposing everything to iOS via HA's built-in HomeKit Bridge.

### 1.1 Problem Statement

| Constraint | Detail |
|---|---|
| Protocol | Panja PHAST binary over IPX/SPX — proprietary, undocumented except by reverse engineering |
| Current host | Panja/AMX Landmark control software communicating with Panja MCUs over IPX/SPX |
| Kernel constraint | `AF_IPX` removed from Linux mainline at kernel 5.15 (Ubuntu 22.04+, RPi OS current) |
| HA integration | Python-only custom component framework; no native C++ support |
| Target | Home Assistant + iOS Home app via HomeKit Bridge |

### 1.2 Solution Summary

A Linux C++ daemon (`panja-bridge`) captures raw Ethernet frames using `AF_PACKET` sockets,
decodes the IPX/PHAST protocol, maintains device state, and exposes it to a Home Assistant
custom Python component via a local TCP socket. HA maps all Panja devices to native entities
and exposes them to iOS via its built-in HomeKit Bridge.

---

## 2. System Architecture

```mermaid
graph TD
    subgraph LAN["Physical Network (LAN)"]
        MCU["Panja MCU<br/>──────────<br/>IMS/DMS keypads<br/>RL8/RL6 relays<br/>AS16/AS8 switchers<br/>AMP8 amplifier<br/>TCC/IROUT IR<br/>SD10 distributor<br/>IN7 inputs<br/>MLC / SB1 / SB2 / RF"]
        subgraph Daemon["panja-bridge (C++20)"]
            PKT["AF_PACKET I/O<br/>IPX framer"]
            PHAST["PHAST decoder<br/>Device state"]
            TCP["TCP server<br/>:4196"]
        end
    end

    subgraph HA["Home Assistant"]
        COMP["panja_bridge component<br/>Python asyncio<br/>TCP client · Entity registry<br/>Config flow"]
        ENTITIES["HA Entity Model<br/>lights · switches<br/>media_players · events<br/>binary_sensors · remotes"]
        HKB["HomeKit Bridge<br/>(built-in)"]
    end

    IOS["iOS Home App<br/>Siri / Apple Watch<br/>HomePod"]

    MCU <-->|"IPX/Ethernet<br/>AF_PACKET"| PKT
    PKT --> PHAST
    PHAST --> TCP
    TCP <-->|"TCP JSON<br/>:4196"| COMP
    COMP --> ENTITIES
    ENTITIES --> HKB
    HKB -->|HomeKit| IOS
```

---

## 3. Component Architecture

### 3.1 Panja Bridge Daemon (`src/`)

A standalone Linux C++20 daemon. Has no dependency on Premise, COM, ATL, or any Windows API.

#### Responsibilities

- Bind an `AF_PACKET` raw socket to the primary Ethernet interface
- Send `CLIENT_PRESENT` broadcasts to discover Panja MCUs
- Receive and decode IPX/PHAST packets from MCUs
- Maintain per-MCU and per-device state
- Send `HEARTBEAT` packets (time/date) to initialized MCUs
- Track device initialization lifecycle (`LINK → LINK_STATE → NORMAL`)
- Accept TCP connections from HA component(s)
- Push state change events to all connected HA clients
- Accept control commands from HA clients and forward to MCU

#### Internal Structure

```
src/
├── main.cpp                  # Entry point, signal handling, config
├── transport/
│   ├── PacketSocket.cpp/h    # AF_PACKET socket, send/recv raw Ethernet frames
│   └── IpxFrame.cpp/h        # IPX header encode/decode (30-byte header)
├── protocol/
│   ├── PhastPacket.cpp/h     # PHAST packet encode/decode (structs from PanjaDriver.h)
│   ├── McuSession.cpp/h      # Per-MCU session: discovery, heartbeat, ACK tracking
│   └── DeviceRegistry.cpp/h  # Device enumeration and state tracking
├── devices/
│   ├── Device.h              # Abstract base: type ID, subnet, node, state
│   ├── Keypad.cpp/h          # IMS (type 3), DMS (type 20): button events, display
│   ├── Relay.cpp/h           # RL8 (type 5), RL6 (type 27): on/off, auto-reset
│   ├── AudioSwitcher.cpp/h   # AS16 (type 2), AS8 (type 23): source selection
│   ├── Amplifier.cpp/h       # AMP8 (type 10): zone power/volume
│   ├── Distributor.cpp/h     # SD10 (type 9): source distribution
│   ├── IrTransmitter.cpp/h   # TCC (type 24), IROUT (type 8), MINIR (type 30)
│   ├── Input.cpp/h           # IN7 (type 6): digital inputs
│   ├── Switch.cpp/h          # SW10 (type 18): multi-channel switch
│   ├── Mlc.cpp/h             # MLC (type 35): multi-level controller
│   ├── SceneButton.cpp/h     # SB1 (type 16), SB2 (type 17)
│   └── RfKeypad.cpp/h        # RF keypad (type 37): channel press/release
├── bridge/
│   ├── TcpServer.cpp/h       # TCP listener, client connection management
│   ├── BridgeProtocol.cpp/h  # JSON wire protocol for HA component
│   └── EventDispatcher.cpp/h # Fan-out state changes to all connected clients
└── util/
    ├── Logger.cpp/h          # Structured logging (syslog + stdout)
    └── Config.cpp/h          # CLI flags + config file
```

#### Key Protocol Constants (from `PanjaDriver.h`)

```cpp
#define PANJA_PORT          0x1111   // MCU destination IPX socket
#define INSTANCE_PORT_START 0x4070   // Client local port base (one per MCU)
#define INSTANCE_PORT_RANGE 16       // Max MCU connections
#define MAX_PACKET_LENGTH   256      // Bytes, inclusive
#define BROADCAST_FREQUENCY 0x4000   // ~16s CLIENT_PRESENT interval (ms)
#define HEARTBEAT_FREQUENCY 0x1400   // ~5s heartbeat interval (ms)
```

### 3.2 HA Custom Component (`ha_component/`)

A Python `asyncio` Home Assistant custom component. Connects to the daemon TCP socket,
registers all discovered devices as HA entities, and translates between HA service calls
and daemon commands.

#### Responsibilities

- Provide `config_flow` for user setup (host, port)
- Maintain a persistent `asyncio` TCP connection to the daemon
- Handle reconnection with exponential backoff
- Register discovered devices as HA entities via `EntityRegistry`
- Translate incoming daemon events → HA state updates
- Translate HA service calls → daemon commands
- Expose configuration through HA's standard UI

#### Internal Structure

```
ha_component/panja_bridge/
├── __init__.py              # Component setup, config entry
├── manifest.json            # HA component manifest
├── config_flow.py           # UI configuration flow
├── coordinator.py           # DataUpdateCoordinator, TCP client, reconnect
├── const.py                 # Domain, port, entity type constants
├── entity_base.py           # Shared base entity class
├── switch.py                # RL8, RL6, SW10 → switch entities
├── media_player.py          # AS16, AS8, AMP8, SD10 → media_player entities
├── event.py                 # IMS, DMS, RF keypads → event entities
├── remote.py                # TCC, IROUT, MINIR → remote entities
├── binary_sensor.py         # IN7 → binary_sensor entities
├── light.py                 # MLC → light entities (brightness)
├── button.py                # SB1, SB2 → button entities
└── strings.json             # UI strings
```

---

## 4. Transport Layer

### 4.1 Why AF_PACKET Instead of AF_IPX

`AF_IPX` was removed from the Linux kernel at version 5.15 (Ubuntu 22.04, Raspberry Pi OS
Bullseye and later). Targeting `AF_IPX` would lock the project to Ubuntu 20.04 with kernel
5.4, creating a maintenance burden and blocking RPi deployment.

`AF_PACKET` provides equivalent capability by operating one layer lower: raw Ethernet frames.
The daemon constructs and parses the 30-byte IPX header manually.

### 4.2 IPX Frame Layout

```mermaid
packet-beta
  0-47: "Dest MAC (6)"
  48-95: "Src MAC (6)"
  96-111: "EtherType 0x8137 (2)"
  112-127: "Checksum 0xFFFF (2)"
  128-143: "IPX Length (2)"
  144-151: "Xport Ctrl (1)"
  152-159: "Pkt Type (1)"
  160-191: "Dest Network (4)"
  192-239: "Dest Node / MAC (6)"
  240-255: "Dest Socket 0x1111 (2)"
  256-287: "Src Network (4)"
  288-335: "Src Node / MAC (6)"
  336-351: "Src Socket 0x407x (2)"
  352-383: "PHAST Payload (up to 226 bytes)"
```

| Field | Value | Notes |
|---|---|---|
| Dest MAC | `FF:FF:FF:FF:FF:FF` or MCU MAC | Broadcast for CLIENT_PRESENT |
| EtherType | `0x8137` | IPX |
| IPX Checksum | `0xFFFF` | Unused in IPX |
| Dest Socket | `0x1111` | `PANJA_PORT` |
| Src Socket | `0x4070`–`0x407F` | One per MCU (`INSTANCE_PORT_START` + index) |

### 4.3 PHAST Packet Structure

All packets share a common header (byte-aligned, `#pragma pack(1)`):

```
PACKET_HEADER:
  Length            2 bytes   Inclusive total length, big-endian
  OriginAddress     6 bytes   IPX address (MAC) of sender
  SequenceNumber    2 bytes   Non-zero; zero reserved for CLIENT_PRESENT
  AckSequenceNumber 2 bytes   Not used
  unknown           1 byte    Always 0
  PacketType        1 byte    See PACKET_TYPES enum
```

**Packet Types:**

| Value | Name | Direction | Description |
|---|---|---|---|
| 0x01 | CLIENT_PRESENT | Client → Broadcast | Periodic discovery beacon |
| 0x02 | MESSAGE | Both | Wraps all PHAST device/management messages |
| 0x03 | MCU_PRESENT | MCU → Client | MCU announces itself |
| 0x05 | MCU_ACK | MCU → Client | Acknowledges message receipt |
| 0x08 | MCU_DEVICE_OFFLINE | MCU → Client | Device went offline |
| 0x0F | LINK | Client → MCU | Reset MCU; devices re-broadcast version IDs |
| 0x10 | MCU_LINK_STATE | MCU → Client | MCU confirms link to client |

**MESSAGE packets** contain a `PACKET_SEND_MESSAGE` / `PACKET_RECEIVED_MESSAGE` wrapper
followed by a `PHAST_LINK_PACKET` routing header and a `PHAST_SIMPLE_PACKET` payload.

### 4.4 MCU Session Lifecycle

```mermaid
sequenceDiagram
    participant D as panja-bridge Daemon
    participant M as Panja MCU
    participant Dev as Device (e.g. IMS keypad)

    loop every ~16s
        D->>M: CLIENT_PRESENT (broadcast)
    end
    M->>D: MCU_PRESENT (announces itself, unicast to D's MAC)
    D->>M: LINK (reset; request version IDs)
    Dev->>D: MESSAGE / VERSION (DeviceType, FirmwareVersion, NeuronID)
    Note over D: Enumerate all devices on MCU
    D->>Dev: LINK_STATE = NORMAL_READY (per device)
    M->>D: MCU_LINK_STATE (confirms link)

    loop every ~5s
        D->>M: HEARTBEAT (time/date/temp)
    end

    Dev->>D: MESSAGE / device event (button press, relay change…)
    D->>Dev: MESSAGE / command (set relay, set display, send IR…)
    M->>D: MCU_ACK
```

**Multiple clients:** The MCU maintains a client table keyed by `(MAC, src_socket)`. Multiple software clients (e.g. Landmark + panja-bridge) can be registered simultaneously; each receives its own independent unicast `kLink` announcement stream. The MCU client table limit is not documented but is expected to be ≥8 based on AMX's multi-controller deployment model. Client registrations are TTL-based — entries expire when `CLIENT_PRESENT` stops arriving. See `docs/architecture/driver-analysis.md` → *MCU Client Registration Model* for full analysis and migration implications.

---

## 5. Bridge Protocol (Daemon ↔ HA Component)

### 5.1 Transport

- **Protocol:** TCP, newline-delimited JSON
- **Default port:** 4196
- **Direction:** Daemon is server; HA component is client
- **Multiplexing:** Multiple HA clients supported (fan-out for events)
- **Reconnection:** HA component reconnects with exponential backoff (1s → 30s max)

### 5.2 Message Format

All messages are single-line JSON objects terminated by `\n`.

**Event (daemon → HA):**
```json
{"type": "event", "device_id": "00:60:9f:00:01:ca:01:2f", "device_type": 3,
 "event": "button_press", "data": {"button": 3, "action": "press"}}

{"type": "state", "device_id": "00:60:9f:00:01:ca:01:2f", "device_type": 5,
 "state": {"relay": 1, "on": true}}

{"type": "discovered", "mcu_address": "00:60:9f:00:01:ca",
 "devices": [{"device_id": "...", "type": 3, "subnet": 1, "node": 15,
              "description": "PHAST PLK-IMS", "firmware": "3.12"}]}
```

**Command (HA → daemon):**
```json
{"type": "command", "device_id": "00:60:9f:00:01:ca:01:05",
 "command": "set_relay", "data": {"relay": 1, "on": true}}

{"type": "command", "device_id": "00:60:9f:00:01:ca:01:18",
 "command": "set_display", "data": {"lines": ["Menu", "Music", "Lights"]}}

{"type": "command", "device_id": "00:60:9f:00:01:ca:01:18",
 "command": "send_ir", "data": {"format": "amx", "data": "..."}}
```

### 5.3 Device ID Convention

`{mcu_mac}:{subnet:02x}:{node:02x}` — globally unique, stable across restarts.

Example: `00:60:9f:00:01:ca:01:2f` = MCU `00:60:9f:00:01:ca`, subnet 1, node 47.

---

## 6. Device Model

### 6.1 PHAST Device Types → HA Entities

| Device | Type ID | HA Platform | HA Features |
|---|---|---|---|
| AS16 audio switcher | 2 | `media_player` | Source select (16 inputs), power |
| IMS keypad (7-key) | 3 | `event` | Per-button: press / release / hold |
| RL8 relay module | 5 | `switch` | Per-relay on/off; auto-reset timer |
| IN7 input module | 6 | `binary_sensor` | Per-input on/off |
| IROUT IR output | 8 | `remote` | Send IR code (AMX format) |
| SD10 source distributor | 9 | `media_player` | Source routing, 10 outputs |
| AMP8 amplifier | 10 | `media_player` | Per-zone: power, volume, source |
| AMX card | 15 | — | Pass-through only |
| SB1 scene button | 16 | `button` | Scene trigger |
| SB2 scene button | 17 | `button` | Scene trigger |
| SW10 switch | 18 | `switch` | Per-channel on/off |
| DMS keypad | 20 | `event` + `text` | Buttons + menu display text |
| IRIN IR input | 21 | `event` | IR receive events |
| AS8 audio switcher | 23 | `media_player` | Source select (8 inputs) |
| TCC IR transmitter | 24 | `remote` | Send/flash AMX IR codes |
| RL6 relay module | 27 | `switch` | Per-relay on/off |
| MINIR IR | 30 | `remote` | IR output |
| MLC multi-level ctrl | 35 | `light` | Brightness (level control) |
| MSP | 36 | TBD | — |
| RF keypad | 37 | `event` | Per-channel press/release |

### 6.2 Keypad Button Model

Keypads (IMS, DMS, RF) support three actions per button:

| Action | PHAST Function | HA Event |
|---|---|---|
| Press | `BUTTON_STATE_CHANGE` (down) | `panja_button` / `action: press` |
| Release | `BUTTON_STATE_CHANGE` (up) | `panja_button` / `action: release` |
| Hold | `KEYHOLDSTATE` timer fires | `panja_button` / `action: hold` |

HA automations can trigger on any combination via the `event` entity trigger.

### 6.3 Relay Auto-Reset

RL8/RL6 relays support an auto-reset timeout (defined per relay in the Premise driver).
The bridge daemon preserves this behavior: when a relay is set with a non-zero timeout,
an internal timer resets it automatically.

---

## 7. Deployment Topologies

### 7.1 Co-located (Recommended)

Daemon and HA run on the same Linux machine. Minimal latency, simplest network setup.

```mermaid
graph LR
    MCU["Panja MCU"]
    subgraph Host["Linux Host (VM or RPi)"]
        D["panja-bridge<br/>AF_PACKET on eth0<br/>TCP :4196"]
        HA["Home Assistant<br/>panja_bridge component<br/>127.0.0.1:4196"]
    end
    MCU <-->|IPX/Ethernet| D
    D <-->|TCP localhost| HA
```

HA config:
```yaml
panja_bridge:
  host: 127.0.0.1
  port: 4196
```

### 7.2 Separate Bridge Device

Daemon runs on a dedicated RPi (or VM) on the same LAN as the Panja MCUs.
HA runs on a separate machine.

```mermaid
graph LR
    MCU["Panja MCU"]
    subgraph RPi["RPi — panja-bridge"]
        D["panja-bridge<br/>AF_PACKET on eth0<br/>TCP :4196"]
    end
    subgraph HAS["HA Server"]
        HA["Home Assistant<br/>panja_bridge component<br/>192.168.1.50:4196"]
    end
    MCU <-->|IPX/Ethernet| D
    D <-->|"TCP LAN<br/>192.168.1.50:4196"| HA
```

HA config:
```yaml
panja_bridge:
  host: 192.168.1.50
  port: 4196
```

### 7.3 Docker Development

For development and testing without physical Panja hardware. Uses `--network=host` so the
container can use `AF_PACKET` on the real host NIC.

```yaml
# docker-compose.yml
services:
  panja-bridge:
    build: .
    network_mode: host        # Required for AF_PACKET
    cap_add:
      - NET_RAW               # Required for AF_PACKET
      - NET_ADMIN
    environment:
      - PANJA_INTERFACE=eth0  # NIC on Panja segment
      - PANJA_PORT=4196
    volumes:
      - ./logs:/var/log/panja-bridge
```

**Note:** `--network=host` on Docker Desktop (macOS/Windows) does not pass through to the
real NIC — `AF_PACKET` testing requires a Linux host or Linux VM running Docker Engine.

---

## 8. Key Design Decisions

### ADR-001: AF_PACKET Instead of AF_IPX

**Decision:** Use `AF_PACKET` raw sockets to send and receive IPX frames.

**Rationale:** `AF_IPX` was removed from the Linux kernel at 5.15, ruling out Ubuntu 22.04+
and current Raspberry Pi OS. `AF_PACKET` achieves identical capability and runs on any
modern Linux kernel.

**Consequence:** The daemon must construct and parse the 30-byte IPX header manually. This
is straightforward — the IPX header is a fixed-layout struct with no compression or
variable fields.

---

### ADR-002: Direct HA Custom Component (No MQTT)

**Decision:** The HA component connects directly to the daemon TCP socket. No MQTT broker.

**Rationale:** MQTT adds an unnecessary hop and dependency. The daemon and HA are on the
same machine or LAN. A direct TCP connection is simpler, lower-latency, and eliminates
broker configuration, authentication, and availability concerns.

**Consequence:** The wire protocol between daemon and HA is purpose-built (newline-delimited
JSON). This is more work than dropping messages onto an MQTT topic, but results in a cleaner
integration with full bidirectional control.

---

### ADR-003: C++ Daemon, Python HA Component

**Decision:** Protocol engine in C++20; HA integration in Python.

**Rationale:**
- The existing `PanjaDriver.cpp/h` (~16k lines) contains all protocol knowledge in C++.
  Porting to C++ preserves that knowledge with minimal translation loss.
- `AF_PACKET` raw socket handling is well-suited to C++.
- HA's custom component framework is Python-only; a thin Python client is unavoidable.
- Python `asyncio` is fully adequate for the TCP bridge layer (IO-bound, low bandwidth).
- Avoids the complexity of Python FFI (ctypes/pybind11) into a C++ shared library.

**Consequence:** Two language contexts to maintain. The interface is the TCP wire protocol —
each side is independently testable.

---

### ADR-004: Single NIC, Primary LAN

**Decision:** The Panja MCUs are reachable on the primary network. No dedicated segment.

**Rationale:** The current Windows 7 VM host reaches the MCUs on the primary LAN. A single
NIC is sufficient for both Panja and normal network traffic via `AF_PACKET` filtering.

**Consequence:** The daemon's `AF_PACKET` socket must filter for IPX EtherType (`0x8137`)
to avoid processing all Ethernet traffic. Standard `setsockopt(PACKET_ADD_MEMBERSHIP)` with
`BPF` filter handles this efficiently.

---

### ADR-005: Configurable TCP Endpoint

**Decision:** The daemon's TCP endpoint (host/port) is configurable.

**Rationale:** Supports both co-located and separate-device deployments without code
changes. The HA component's `config_flow` prompts for host and port.

**Consequence:** The HA component must handle TCP reconnection gracefully (network
interruptions, daemon restarts). Exponential backoff with a 30-second cap is the standard
pattern for HA coordinators.

---

## 9. Source Reference

The Premise SYS driver source is preserved read-only in `premise/`. This is a Motorola Premise
platform driver authored by George Shaw as a reference implementation of the PHAST protocol.
It is **not** the system being replaced — it is protocol documentation in code form.

| File | Purpose |
|---|---|
| `premise/panja/PanjaDriver.h` | All packet structs, enums, constants — authoritative protocol reference |
| `premise/panja/PanjaDriver.cpp` | ~12k line protocol engine — state machine, device handlers |
| `premise/panja.gshaw/` | George Shaw's version of the Premise driver — additional context |
| `premise/panja/*.xdo` | Premise SDK object schema files — property names, device models, real configs |

All C++ structs in `src/` must exactly match `PanjaDriver.h` (same byte layout, same
`#pragma pack(1)` alignment). Do not invent new packet layouts.

---

## 10. Out of Scope (Phase 1)

The following are deferred to later phases:

- **Lutron HomeWorks QSX / RadioRA 3** — switch and lighting replacement hardware
- **Motorized shades** — Lutron Sivoia integration
- **AV matrix switching** — SD10 / VS8 full routing matrix
- **Panja DTMF / SER devices** — serial and DTMF modules (unsupported in original driver)
- **Enerzone thermostat** — marked unsupported in original driver
- **APEX6100 panel** — marked unsupported in original driver
- **Web / dashboard UI** — HA Lovelace dashboard configuration
- **CI/CD pipeline** — automated build and test infrastructure

---

## 11. Next Steps

1. Scaffold `src/` CMake project with Google Test
2. Implement `transport/PacketSocket` and `transport/IpxFrame` with unit tests
3. Implement `protocol/PhastPacket` decoder using structs from `PanjaDriver.h`
4. Implement MCU session lifecycle (discovery → version → link_state → heartbeat)
5. Implement per-device handlers starting with IMS keypad and RL8 relay
6. Implement `bridge/TcpServer` and JSON wire protocol
7. Scaffold `ha_component/` with config_flow and coordinator
8. End-to-end test against live MCU
