# Panja Bridge Daemon — C++20 Architecture

**Version:** 0.1 (Draft)  
**Date:** 2026-04-14  
**Status:** Draft  
**References:** `docs/architecture/driver-analysis.md`, `docs/architecture/architecture.md`

---

## Table of Contents

1. [Purpose and Scope](#1-purpose-and-scope)
2. [Protocol Stack Diagram](#2-protocol-stack-diagram)
3. [Component Architecture](#3-component-architecture)
   - 3.1 [Component Overview Diagram](#31-component-overview-diagram)
   - 3.2 [Class Responsibilities](#32-class-responsibilities)
4. [Packet Flow Diagrams](#4-packet-flow-diagrams)
   - 4.1 [Connection Initialisation](#41-connection-initialisation)
   - 4.2 [Device Discovery](#42-device-discovery)
   - 4.3 [Command (Host → Device)](#43-command-host--device)
   - 4.4 [Event (Device → Host)](#44-event-device--host)
5. [Port Initialisation State Machine](#5-port-initialisation-state-machine)
6. [ACK / Retry Design](#6-ack--retry-design)
7. [Timer Architecture](#7-timer-architecture)
8. [Threading Model](#8-threading-model)
9. [Per-Device Implementation Guide](#9-per-device-implementation-guide)
   - 9.1 [SD10 Dimmer](#91-sd10-dimmer)
   - 9.2 [SW10 On/Off Switch](#92-sw10-onoff-switch)
   - 9.3 [MLC Swimmer Dimmer / Keypad](#93-mlc-swimmer-dimmer--keypad)
   - 9.4 [SB1 / SB2 Keypads](#94-sb1--sb2-keypads)
   - 9.5 [IMS 7-Key Display Keypad](#95-ims-7-key-display-keypad)
   - 9.6 [DMS Display](#96-dms-display)
   - 9.7 [MSP Multi-Scene Processor](#97-msp-multi-scene-processor)
   - 9.8 [TCC / IROUT IR Blaster](#98-tcc--irout-ir-blaster)
   - 9.9 [RL6 / RL8 Relay Banks](#99-rl6--rl8-relay-banks)
   - 9.10 [AMP8 8-Zone Amplifier](#910-amp8-8-zone-amplifier)
   - 9.11 [AS8 / AS16 Audio Switchers](#911-as8--as16-audio-switchers)
   - 9.12 [IN7 / IN10 Contact Inputs](#912-in7--in10-contact-inputs)
   - 9.13 [MINIR Mini-IR Receiver](#913-minir-mini-ir-receiver)
   - 9.14 [RF Receiver Box](#914-rf-receiver-box)
   - 9.15 [DMX Lighting Controller](#915-dmx-lighting-controller)
   - 9.16 [TCC TV Manager (Basic)](#916-tcc-tv-manager-basic)
10. [IR Queue Implementation](#10-ir-queue-implementation)
11. [Button Hold-Detection Mechanism](#11-button-hold-detection-mechanism)
12. [HA TCP Socket Protocol](#12-ha-tcp-socket-protocol)
13. [Architecture Decision Records (ADRs)](#13-architecture-decision-records-adrs)

---

## 1. Purpose and Scope

`panja-bridge` is a standalone Linux daemon written in C++20 that bridges the proprietary Panja PHAST home-automation bus to Home Assistant (HA) via a local TCP socket. It replaces the Windows COM/Premise driver (`CPanjaDriver`) entirely, without any dependency on the Premise SDK.

**Responsibilities:**

- Open one UDP socket per MCU and manage the IPX/PHAST framing protocol.
- Run the port-initialisation handshake and device-discovery flow for every MCU.
- Maintain a live device registry mapping `(subnet, node)` → `DeviceState` structs.
- Translate inbound PHAST events into HA-native state-change JSON messages.
- Translate outbound HA commands into well-formed PHAST packets.
- Serialise all IR transmit operations per TCC/IROUT device.
- Expose a length-prefixed JSON protocol on a UNIX or TCP socket for HA integration.

**Out of scope:**

- Serving a user interface.
- Integrating directly with the HA WebSocket API (that is handled by the HA custom integration component which connects to this daemon).
- Supporting the Premise SDK or Windows COM infrastructure.

---

## 2. Protocol Stack Diagram

```
┌──────────────────────────────────────────────────────────────────┐
│  Home Assistant Integration (Python custom component)            │
│  panja_bridge HA component  ←── TCP / UNIX socket ──────────┐   │
└──────────────────────────────────────────────────────────────│───┘
                                                               │
            Length-prefixed newline-delimited JSON (§12)       │
                                                               │
┌──────────────────────────────────────────────────────────────▼───┐
│  panja-bridge daemon (C++20)                                     │
│                                                                  │
│  ┌─────────────────────┐   ┌──────────────────────────────────┐  │
│  │   HaBridge          │   │  PhastBus                        │  │
│  │  (TCP/socket layer) │   │  (per-MCU state machine + codec) │  │
│  └─────────────────────┘   └──────────────────────────────────┘  │
│                                       │                          │
│                            ┌──────────▼──────────────────┐       │
│                            │  PacketCodec                │       │
│                            │  (encode / decode frames)   │       │
│                            └─────────────────────────────┘       │
└──────────────────────────────────────────────────────────────────┘
                                       │
                           UDP / IPX-over-UDP framing
                                       │
┌──────────────────────────────────────▼───────────────────────────┐
│  Panja MCU(s)                                                    │
│  PACKET_HEADER → PACKET_SEND/RECEIVED_MESSAGE                    │
│   → PHAST_LINK_PACKET → PHAST_SIMPLE_PACKET → FunctionData       │
└──────────────────────────────────────────────────────────────────┘
                                       │
                    LON / Echelon bus at 625 Kbps  or  Ethernet 10 Mbps
                                       │
┌──────────────────────────────────────▼───────────────────────────┐
│  PHAST Devices (dimmers, keypads, relays, IR blasters, …)        │
└──────────────────────────────────────────────────────────────────┘
```

**Wire-format layer ordering** (innermost last):

```
[UDP datagram]
  PACKET_HEADER          (14 bytes)
  PACKET_SEND_MESSAGE    (3 bytes, host→MCU only)
  PHAST_LINK_PACKET      (4 bytes, addressed messages only)
  PHAST_SIMPLE_PACKET    (≥5 bytes)
  FunctionData           (0–N bytes, device-specific)
```

Maximum total frame size: **256 bytes** (`MAX_PACKET_LENGTH`).

---

## 3. Component Architecture

### 3.1 Component Overview Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│  main()                                                         │
│    • parse config (TOML)                                        │
│    • construct Application                                      │
│    • run io_context                                             │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ▼
┌────────────────────────────────────────────────────────────────┐
│  Application                                                   │
│    owns:  DeviceRegistry                                       │
│    owns:  vector<PhastPort>   (one per MCU)                    │
│    owns:  HaBridge                                             │
│    owns:  asio::io_context                                     │
└───────┬──────────────────────────────────────────────┬─────────┘
        │                                              │
        ▼                                              ▼
┌──────────────────────────┐           ┌───────────────────────────┐
│  PhastPort               │           │  HaBridge                 │
│  • UDP socket (asio)     │           │  • TCP acceptor (asio)    │
│  • PortState machine     │           │  • vector<HaClient>       │
│  • IpxSequencer          │           │  • MessageCodec (JSON)    │
│  • PacketCodec           │           └───────────────────────────┘
│  • RetryQueue            │
│  • IrQueue               │
│  • BroadcastTimer        │
│  • HeartbeatTimer        │
│  • PingTimer             │
└──────────────────────────┘
        │
        │  decoded events
        ▼
┌──────────────────────────┐
│  DeviceRegistry          │
│  • map<DeviceKey,        │
│      DeviceState>        │
│  • DeviceTypeHandlers[]  │
└──────────────────────────┘
        │
        │  state-change callbacks
        ▼
┌──────────────────────────┐
│  EventDispatcher         │
│  • broadcasts to         │
│    HaBridge clients      │
└──────────────────────────┘
```

### 3.2 Class Responsibilities

#### `Application`

```cpp
class Application {
public:
    explicit Application(const Config& cfg);
    void run();                       // blocks; calls io_context.run()
    void stop();

private:
    asio::io_context         io_;
    DeviceRegistry           registry_;
    std::vector<PhastPort>   ports_;
    HaBridge                 bridge_;
};
```

Owns all top-level objects. Wires PhastPort → DeviceRegistry → HaBridge callbacks at construction time. No business logic beyond orchestration.

---

#### `PhastPort`

```cpp
class PhastPort {
public:
    PhastPort(asio::io_context& io, const PortConfig& cfg,
              DeviceRegistry& registry);

    void start();     // opens UDP socket, kicks off init handshake
    void stop();

    // Called by higher layers to transmit a command
    void sendCommand(uint8_t subnet, uint8_t node,
                     uint8_t functionCode, std::span<const std::byte> data);
    void sendIrCode(uint8_t subnet, uint8_t node,
                    IrCodeType type, std::span<const std::byte> code);

private:
    // UDP I/O
    asio::ip::udp::socket    socket_;
    asio::ip::udp::endpoint  mcu_endpoint_;

    // Protocol state
    PortState                state_{PortState::None};
    IpxSequencer             seq_;
    PacketCodec              codec_;

    // Reliability
    RetryQueue               retry_;

    // IR serialisation
    IrQueue                  ir_queue_;

    // Timers
    asio::steady_timer       broadcast_timer_;  // 16 384 ms
    asio::steady_timer       heartbeat_timer_;  // 5 120 ms
    asio::steady_timer       ping_timer_;       // 30 000 ms (idle watchdog)

    // Callbacks
    DeviceRegistry&          registry_;

    void onReceive(std::error_code, std::size_t);
    void dispatchPacket(std::span<const std::byte>);
    void onBroadcastTimer();
    void onHeartbeatTimer();
    void onPingTimer();
    void sendLinkPacket();
    void sendHeartbeat();
    void advanceInitState(McuAckType);
};
```

Each MCU gets its own `PhastPort`. All I/O is async; the single `io_context` thread dispatches all callbacks. A `strand` is not required because the application uses a single-threaded `io_context.run()` (see §8).

---

#### `IpxSequencer`

```cpp
class IpxSequencer {
public:
    uint16_t next();          // increments and returns (big-endian caller converts)
    void     recordAck(uint16_t seq);
    bool     isAcked(uint16_t seq) const;

private:
    uint16_t              counter_{1};
    std::set<uint16_t>    pending_;
};
```

Wraps the IPX-layer sequence counter. Sequence numbers are `uint16_t`, big-endian on the wire. Starting value is 1.

---

#### `PacketCodec`

```cpp
class PacketCodec {
public:
    // Encoding
    std::vector<std::byte> encodeMessage(
        uint8_t priority, uint8_t subnet, uint8_t node,
        uint8_t functionCode, uint8_t phastFlags,
        std::span<const std::byte> functionData,
        uint16_t seq, const IpxAddress& origin);

    std::vector<std::byte> encodeEchelonMessage(
        const NeuronId& neuronId, uint8_t functionCode,
        std::span<const std::byte> functionData,
        uint16_t seq, const IpxAddress& origin);

    std::vector<std::byte> encodeLinkPacket(
        uint16_t seq, const IpxAddress& origin);

    // Decoding
    struct DecodedPacket {
        PacketType   type;
        uint8_t      subnet;
        uint8_t      node;
        uint8_t      phastFlags;
        uint8_t      functionCode;
        uint16_t     ipxSeq;
        uint16_t     ackSeq;
        std::vector<std::byte> functionData;
        bool         isManagement;
    };
    std::optional<DecodedPacket> decode(std::span<const std::byte>);

private:
    static constexpr std::size_t MAX_PACKET_LENGTH = 256;
};
```

All structs are encoded/decoded explicitly (no reinterpret_cast onto packed structs in the public interface) to be safe across architectures.

---

#### `DeviceRegistry`

```cpp
struct DeviceKey {
    uint8_t subnet;
    uint8_t node;
    auto operator<=>(const DeviceKey&) const = default;
};

struct DeviceState {
    uint16_t                     deviceType;
    std::string                  description;
    std::map<std::string, nlohmann::json> properties;   // "brightness", "power", …
};

class DeviceRegistry {
public:
    // Called during device discovery
    void registerDevice(DeviceKey key, uint16_t deviceType,
                        const std::string& description);
    bool hasDevice(DeviceKey key) const;
    DeviceState* getDevice(DeviceKey key);        // nullptr if not found

    // Called by device handlers on state change
    using StateChangeCb = std::function<void(DeviceKey, std::string_view prop,
                                             const nlohmann::json& value)>;
    void setProperty(DeviceKey key, std::string_view prop,
                     const nlohmann::json& value);
    void onStateChange(StateChangeCb cb);         // register observer

private:
    std::map<DeviceKey, DeviceState>   devices_;
    std::vector<StateChangeCb>         observers_;
};
```

---

#### `HaBridge`

```cpp
class HaBridge {
public:
    HaBridge(asio::io_context& io, const BridgeConfig& cfg,
             DeviceRegistry& registry, PhastCommandSink& cmd);
    void start();
    void stop();

    // Called when a device state changes
    void publishStateChange(DeviceKey key, std::string_view prop,
                            const nlohmann::json& value);

private:
    asio::ip::tcp::acceptor  acceptor_;
    std::vector<HaClient>    clients_;
    DeviceRegistry&          registry_;
    PhastCommandSink&        cmd_;

    void onAccept(std::error_code, asio::ip::tcp::socket);
    void onClientMessage(HaClient&, const nlohmann::json& msg);
};
```

---

#### `RetryQueue`

```cpp
class RetryQueue {
public:
    struct Entry {
        uint16_t                seq;
        std::vector<std::byte>  frame;
        int                     retriesLeft{3};
        asio::steady_timer      deadline;
    };

    void enqueue(uint16_t seq, std::vector<std::byte> frame,
                 asio::io_context& io,
                 std::function<void(std::span<const std::byte>)> retransmit);
    void ack(uint16_t seq);          // removes entry on receipt of MCU_ACK
    void expire();                   // called by deadline timer; retransmits or drops

private:
    std::map<uint16_t, Entry>  pending_;
};
```

Only packets sent with `SERVICE_REQUEST_RESPONSE` (acknowledged service) need to be in the retry queue. Unacknowledged-repeated messages are not queued.

---

#### `IrQueue`

See §10 for full details.

---

## 4. Packet Flow Diagrams

### 4.1 Connection Initialisation

```
panja-bridge                            MCU
     │                                   │
     │── UDP socket open ──────────────► │
     │                                   │
     │                  PACKETTYPE_MCU_PRESENT (0x05)
     │ ◄──────────────────────────────── │
     │                                   │
     │  PortState: None → WaitForAck1    │
     │                                   │
     │── PACKETTYPE_LINK ──────────────► │  (seq=1, all-zeros body)
     │                                   │
     │                  PACKETTYPE_MCU_ACK (0x06)
     │ ◄──────────────────────────────── │
     │                                   │
     │  PortState: WaitForAck1 → WaitForLinkState
     │                                   │
     │── PHAST FUNCTION_LINK_STATE ────► │  (LINK_STATE_NORMAL_READY_MODE)
     │    (broadcast, seq=2)             │
     │                                   │
     │                  PACKETTYPE_MCU_ACK
     │ ◄──────────────────────────────── │
     │                                   │
     │  PortState: WaitForLinkState → WaitForDeviceVersion
     │                                   │
     │── FUNCTION_CODE_VERSION (bcast) ► │  (query all devices)
     │                                   │
     │           [devices respond with FUNCTION_CODE_VERSION events]
     │                                   │
     │  PortState: WaitForDeviceVersion → Initialized
     │                                   │
     │── BroadcastTimer starts ────────  │  (every 16 384 ms)
     │── HeartbeatTimer starts ─────────  │  (every 5 120 ms)
```

### 4.2 Device Discovery

```
panja-bridge                  DeviceRegistry              MCU / Device
     │                              │                          │
     │                              │     FUNCTION_CODE_VERSION (subnet, node)
     │ ◄────────────────────────────────────────────────────── │
     │                              │                          │
     │  parseVersion(packet)        │                          │
     │  → deviceType, description   │                          │
     │                              │                          │
     │──── registry.registerDevice(key, deviceType) ─────────► │
     │                              │                          │
     │──── FUNCTION_LINK_STATE ───────────────────────────────► │
     │     (LINK_STATE_NORMAL_READY_MODE, SERVICE_REQUEST_RESPONSE)
     │                              │                          │
     │──── FUNCTION_CODE_VERSION ─────────────────────────────► │
     │     (confirm back)           │                          │
     │                              │                          │
     │──── DeviceTypeHandler::configure(port, key) ──────────► │
     │     (GET_STATUS / GET_SETTINGS specific to device type) │
     │                              │                          │
     │              status response │                          │
     │ ◄────────────────────────────────────────────────────── │
     │                              │                          │
     │──── registry.setProperty(key, "power", …) ────────────► │
     │                              │                          │
     │  EventDispatcher notifies HaBridge                      │
```

### 4.3 Command (Host → Device)

```
HA Integration           HaBridge          PhastPort          MCU/Device
     │                      │                  │                  │
     │── JSON command ──────► │                 │                  │
     │   {"cmd":"set",        │                 │                  │
     │    "key":"2/5",        │                 │                  │
     │    "prop":"brightness",│                 │                  │
     │    "value":80}         │                 │                  │
     │                        │                 │                  │
     │              lookup DeviceType          │                  │
     │              select handler             │                  │
     │                        │                 │                  │
     │                        │── sendCommand() ► │               │
     │                        │   (subnet=2,      │               │
     │                        │    node=5,        │               │
     │                        │    FC_SD10_GOTO_LEVEL, level=204) │
     │                        │                  │                │
     │                        │     PacketCodec.encodeMessage()   │
     │                        │                  │── UDP ────────► │
     │                        │                  │                │
     │                        │                  │   MCU_ACK      │
     │                        │                  │ ◄────────────── │
     │                        │                  │                │
     │                        │                  │   FUNCTION_CODE_SD10_LEVEL
     │                        │                  │ ◄────────────── │
     │                        │                  │                │
     │              registry.setProperty("brightness", 80)       │
     │ ◄── JSON state ────────────────────────────────────────── │
     │   {"event":"state",                                       │
     │    "key":"2/5",                                           │
     │    "prop":"brightness","value":80}                        │
```

### 4.4 Event (Device → Host)

```
MCU/Device            PhastPort         DeviceRegistry     HaBridge      HA Integration
    │                     │                   │                │                │
    │── UDP datagram ─────► │                  │                │                │
    │   PACKETTYPE_MESSAGE  │                  │                │                │
    │                       │                 │                │                │
    │             decode()  │                  │                │                │
    │             dispatchToDeviceHandler()    │                │                │
    │                       │                 │                │                │
    │             OnSb1KeypadPacketTypeMessage │                │                │
    │             FC_SB_KEY_PRESS             │                │                │
    │                       │                 │                │                │
    │                       │── setProperty("button_1","pressed") ──────────────│
    │                       │                 │                │                │
    │                       │                 │── onStateChange callback        │
    │                       │                 │                │                │
    │                       │                 │     publishStateChange()        │
    │                       │                 │                │                │
    │                       │                 │                │── JSON event ─► │
    │                       │                 │                │  {"event":      │
    │                       │                 │                │   "state",      │
    │                       │                 │                │   "key":"3/8",  │
    │                       │                 │                │   "prop":       │
    │                       │                 │                │   "button_1",   │
    │                       │                 │                │   "value":      │
    │                       │                 │                │   "pressed"}    │
```

---

## 5. Port Initialisation State Machine

### States

```
enum class PortState {
    None,               // Initial; socket not yet open
    WaitForPresent,     // Socket open; waiting for MCU_PRESENT beacon
    WaitForAck1,        // LINK packet sent; awaiting MCU_ACK #1
    WaitForLinkState,   // FUNCTION_LINK_STATE sent; awaiting MCU_ACK #2
    WaitForDeviceVersion, // VERSION query broadcast; collecting responses
    Initialized,        // Normal operation
    Error,              // Unrecoverable; will retry after backoff
};
```

### Transitions

```
State                  Trigger                         Next State         Action
─────────────────────  ──────────────────────────────  ─────────────────  ────────────────────────────────
None                   start()                         WaitForPresent     Open UDP socket; start receive loop
WaitForPresent         PACKETTYPE_MCU_PRESENT          WaitForAck1        CreateMcuTree(); send PACKETTYPE_LINK
WaitForAck1            PACKETTYPE_MCU_ACK              WaitForLinkState   Send FUNCTION_LINK_STATE (bcast, ack'd)
WaitForAck1            timeout (5 s)                   WaitForPresent     Log; re-send LINK
WaitForLinkState       PACKETTYPE_MCU_ACK              WaitForDeviceVersion Send FUNCTION_CODE_VERSION (bcast)
WaitForLinkState       timeout (5 s)                   WaitForPresent     Log; restart handshake
WaitForDeviceVersion   FUNCTION_CODE_VERSION (device)  WaitForDeviceVersion  registerDevice(); configure()
WaitForDeviceVersion   init_complete_timer (2 s quiet) Initialized        Start BroadcastTimer + HeartbeatTimer
Initialized            PACKETTYPE_MCU_PRESENT          WaitForAck1        MCU rebooted; clear device cache; re-init
Initialized            ping_timeout (30 s no traffic)  WaitForPresent     Log; restart handshake
Error                  backoff_timer (30 s)            WaitForPresent     Reopen socket; restart
Any                    socket error                    Error              Log; schedule backoff
```

### Guards

- `WaitForPresent` → `WaitForAck1`: `PACKETTYPE_MCU_PRESENT.DestinationAddress` must match the configured MCU IPX address.
- `WaitForDeviceVersion` → `Initialized`: The quiet-period timer is reset each time a `FUNCTION_CODE_VERSION` arrives; it fires only when no new device has announced itself for 2 seconds.
- `Initialized` → `WaitForAck1` (reboot): The previous device registry for this port is purged; all subscribed HA clients receive `{"event":"device_unavailable"}` for each device.

---

## 6. ACK / Retry Design

### Which Packets Require ACK

Only packets sent with `SERVICE_REQUEST_RESPONSE` (PHAST link service byte `0x03`) require acknowledgement. The following are always sent with request/response:

- `FUNCTION_LINK_STATE` (during init)
- `FUNCTION_CODE_VERSION` (query-back after device discovery)
- Any command sent to a device with `PHAST_PACKET_FLAG_ACK` feedback expected

Broadcast heartbeat and link packets use `SERVICE_UNACKNOWLEDGED` or `SERVICE_UNACKNOWLEDGED_REPEATED` and are never retried.

### Retry Policy

```
MaxRetries:      3
RetryInterval:   500 ms (exponential backoff: 500 ms, 1 000 ms, 2 000 ms)
AckTimeout:      2 000 ms (total window after last retry)
```

Implementation:

1. On `sendCommand()` with ack required: push frame into `RetryQueue` with `seq` and `retriesLeft=3`. Start 500 ms timer.
2. On `PACKETTYPE_MCU_ACK` with matching `AckSequenceNumber`: call `retry_.ack(seq)` to remove entry.
3. On timer expiry: if `retriesLeft > 0`, retransmit and decrement; else log drop and call error callback.

### OOPS (Out-of-Order Packet Resend)

When an inbound PHAST packet has `PHAST_PACKET_FLAG_OOPS` set, it is a retransmission from the MCU of a packet it believes was lost. The daemon processes it identically to a fresh packet. **No replay suppression** is needed because device-state updates are idempotent (setting brightness to 80 twice is safe).

---

## 7. Timer Architecture

All timers are `asio::steady_timer` objects, running on the single `io_context`. There is no thread-pool; timers fire on the event loop.

| Timer | Owner | Period | Purpose |
|---|---|---|---|
| `broadcast_timer_` | `PhastPort` | 16 384 ms | Send `PACKETTYPE_LINK` to MCU (keep-alive) |
| `heartbeat_timer_` | `PhastPort` | 5 120 ms | Send `FUNCTION_CODE_NETWORK_HEARTBEAT` broadcast |
| `ping_timer_` | `PhastPort` | 30 000 ms | Watchdog: restart handshake if no inbound traffic |
| `init_quiet_timer_` | `PhastPort` | 2 000 ms | Detect end of device-discovery burst |
| `retry_deadline_` | `RetryQueue::Entry` | 500 / 1 000 / 2 000 ms | Per-packet ACK retry |
| `relay_autoreset_` | `DeviceHandler<Relay>` | Configurable | Auto-reset relay after pulse duration |
| `key_hold_timer_` | `ButtonHoldDetector` | 500 ms | Fire hold event after button held |
| `display_coalesce_` | `DeviceHandler<Display>` | 200 ms | Debounce rapid display updates |

### Timer Scheduling Pattern

```cpp
void PhastPort::scheduleBroadcast() {
    broadcast_timer_.expires_after(std::chrono::milliseconds(16384));
    broadcast_timer_.async_wait([this](std::error_code ec) {
        if (!ec) {
            sendLinkPacket();
            scheduleBroadcast();   // re-arm
        }
    });
}
```

Timers are **not** restarted if the port enters `Error` state. All timers are cancelled in `PhastPort::stop()`.

---

## 8. Threading Model

`panja-bridge` uses a **single-threaded asynchronous** model:

```
main thread
  └─ io_context::run()
       ├─ UDP socket recv callbacks    (PhastPort::onReceive)
       ├─ Timer callbacks              (all timers)
       ├─ TCP accept callbacks         (HaBridge)
       └─ TCP client read callbacks    (HaClient)
```

No mutexes, no shared-state races. All state is owned by objects whose methods are called exclusively from the `io_context` thread. This is equivalent to the original driver's single Premise event thread.

**Why single-threaded:**  
The PHAST protocol is inherently sequential per port (one outstanding ACK at a time; IR queue serialised). Adding threads would require locking every `DeviceRegistry` access and `IrQueue` mutation. The latency budget for home automation (tens of milliseconds) is comfortably met by a single event loop.

**If CPU blocking is ever needed** (e.g., Pronto code parsing, large config load), use `asio::post` with a dedicated `thread_pool` executor; never block the main loop.

---

## 9. Per-Device Implementation Guide

Each device type is handled by a `DeviceHandler` specialisation. Handlers are registered at startup in a `DeviceHandlerRegistry` keyed by `uint16_t deviceType`.

```cpp
struct DeviceHandlerVtable {
    // Called once when device first discovered
    void (*configure)(PhastPort&, DeviceKey, DeviceRegistry&);

    // Called for each inbound FunctionCode targeted at this device
    void (*onPacket)(PhastPort&, DeviceKey, DeviceRegistry&,
                     uint8_t functionCode,
                     std::span<const std::byte> functionData);

    // Called when HA sends a property-set command to this device
    void (*onCommand)(PhastPort&, DeviceKey, DeviceRegistry&,
                      std::string_view property,
                      const nlohmann::json& value);
};
```

### 9.1 SD10 Dimmer

**PHAST ID:** 9 (`PHAST_DEVICE_TYPE_SD10`)

**Properties:** `brightness` (0–255), `power` (bool), `led_level` (0–255)

**`configure`:**  
Send `FUNCTION_CODE_SD10_GET_STATUS` (subnet-node addressed, request/response).

**`onPacket` dispatch:**

| FunctionCode | Action |
|---|---|
| `FC_SD10_GET_STATUS` (response) | Update `brightness`, `led_level`, `power` |
| `FC_SD10_LEVEL` | Update `brightness` only |
| `FC_SD10_GOTO_LEVEL` | Ignore mid-ramp; only update on final stable level |
| `FC_SD10_REMOTE_PRESS` | Re-issue `GET_STATUS` to get new state |
| `FC_SD10_PRESET_DIM` | Update `brightness` to preset value |
| `FC_SD10_CONFIGURE_LED` | Update `led_level` |

**`onCommand`:**

| Property | Packet sent |
|---|---|
| `brightness` (0–255) | `FC_SD10_GOTO_LEVEL` with level byte + ramp-rate byte |
| `power` = true | `FC_SD10_GOTO_LEVEL` with last brightness, or 255 if unknown |
| `power` = false | `FC_SD10_GOTO_LEVEL` with level = 0 |
| `led_level` | `FC_SD10_CONFIGURE_LED` |

**Ramp behaviour:** The SD10 sends intermediate `GOTO_LEVEL` packets during a ramp. Only accept the final `LEVEL` packet (no `GOTO_LEVEL` flag set) as the authoritative brightness. During ramp, the `power` property is not toggled.

---

### 9.2 SW10 On/Off Switch

**PHAST ID:** 18 (`PHAST_DEVICE_TYPE_SW10`)

**Properties:** `power` (bool), `led_level` (0–255)

**`configure`:** Send `FC_SW10_GET_STATUS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_SW10_GET_STATUS` | Update `power` and `led_level` |
| `FC_SW10_POWER_STATE` | Update `power` |
| `FC_SW10_REMOTE_PRESS` | Re-issue `GET_STATUS` |
| `FC_SW10_CONFIGURE_LED` | Update `led_level` |

**`onCommand`:**

| Property | Packet |
|---|---|
| `power` | `FC_SW10_GOTO_STATE` (0x00 = off, 0x01 = on) |
| `led_level` | `FC_SW10_CONFIGURE_LED` |

---

### 9.3 MLC Swimmer Dimmer / Keypad

**PHAST ID:** 22 (`PHAST_DEVICE_TYPE_MLC`)

**Properties:** `brightness` (0–255), `button_N_state` (pressed/released), `led_state` (bitmask)

**`configure`:** Send `FC_MLC_GET_STATUS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_MLC_GET_STATUS` | Update brightness and all button/LED state |
| `FC_MLC_BUTTON_PRESS` | Set `button_N_state` = pressed; start hold timer |
| `FC_MLC_BUTTON_RELEASE` | Set `button_N_state` = released; cancel hold timer |
| `FC_MLC_UNATTACHED_BUTTON_PRESS` | Fire event, no state update |
| `FC_MLC_UNATTACHED_BUTTON_RELEASE` | Fire event only |
| `FC_MLC_GOTO_LEVEL` | Update `brightness` |
| `FC_MLC_LED_STATE` | Update `led_state` bitmask |

**`onCommand`:**

| Property | Packet |
|---|---|
| `brightness` | `FC_MLC_GOTO_LEVEL` |
| `led_state` | `FC_MLC_LED_STATE` |

**Button hold:** Uses `ButtonHoldDetector` (§11). Creates a 500 ms timer per button; fires `button_N_state` = held if not released.

---

### 9.4 SB1 / SB2 Keypads

**PHAST IDs:** 16 (`SB1`, 6 buttons), 17 (`SB2`, 10 buttons)

**Properties:** `button_N_state` (0/1 per button), `led_N_state` (0/1 per LED)

**Shared handler:** Both types use the same `onPacket`; button count is looked up from `DeviceState.deviceType`.

**`configure`:** Send `FC_SB_KEY_STATE` query.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_SB_LEDS` | Update all `led_N_state` values from bitmask |
| `FC_SB_KEY_STATE` | Update all `button_N_state` values from bitmask |
| `FC_SB_KEY_PRESS` | Set `button_N_state` = 1; start hold timer |
| `FC_SB_KEY_RELEASE` | Set `button_N_state` = 0; cancel hold timer |

**`onCommand`:**

| Property | Packet |
|---|---|
| `led_N_state` | `FC_SB_LEDS` (rebuild full LED bitmask) |

**Packet length validation:** `FC_SB_KEY_STATE` accepts both `PHAST_DEVICE_SB1_BUTTONS` (6) and `PHAST_DEVICE_SB2_BUTTONS` (10) payload sizes; check `deviceType` first.

---

### 9.5 IMS 7-Key Display Keypad

**PHAST ID:** 3 (`PHAST_DEVICE_TYPE_IMS`)

**Properties:** `display_line_N` (string, up to 4 zones), `button_N_state`

**`configure`:** Send `FC_IMS_GET_STATUS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_IMS_GET_STATUS` | Update all button states and display content |
| `FC_IMS_KEY_PRESS` | Set `button_N_state` = pressed |
| `FC_IMS_KEY_RELEASE` | Set `button_N_state` = released |
| `FC_IMS_UPDATE_DISPLAY` | Update `display_line_N` properties |

**`onCommand`:**

| Property | Packet |
|---|---|
| `display_line_N` | `FC_IMS_UPDATE_DISPLAY` with zone index and text |

**Display write format:** Payload is the zone index byte followed by a NULL-terminated ASCII string.

---

### 9.6 DMS Display

**PHAST ID:** 20 (`PHAST_DEVICE_TYPE_DMS`)

**Properties:** `display_line_N` (string), `button_N_state`

Identical to IMS but uses `FC_DMS_*` function codes. Supports optional **display coalescing**: if `display_coalesce_` timer is active, batch multiple `setProperty("display_line_N", …)` calls and emit a single `FC_DMS_UPDATE_DISPLAY` packet after 200 ms of quiet.

**`configure`:** Send `FC_DMS_GET_STATUS`.

---

### 9.7 MSP Multi-Scene Processor

**PHAST ID:** 26 (`PHAST_DEVICE_TYPE_MSP`)

**Properties:** `scene` (uint8_t current preset), `button_N_state`

**`configure`:** (no standard GET_STATUS; observe incoming events only)

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_MSP_KEY_PRESS` | Set `button_N_state` = pressed; publish `scene` if scene button |
| `FC_MSP_KEY_RELEASE` | Set `button_N_state` = released |

**`onCommand`:**

| Property | Packet |
|---|---|
| `scene` | `FC_MSP_GOTO_PRESET` |

---

### 9.8 TCC / IROUT IR Blaster

**PHAST IDs:** 28 (`TCC`), 8 (`IROUT`)

**Properties:** `ir_busy` (bool), `polarity` (0/1)

**`configure`:** Send `FC_TCC_SET_POLARITY` query; send `FC_TCC_SET_FLASH_SETTINGS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_TCC_STOPPED` | Set `ir_busy` = false; advance `IrQueue` |
| `FC_TCC_LOAD_END` | Acknowledge code load complete; advance queue |
| `FC_TCC_SEND_AMX_RESPONSE` | Confirm AMX send; mark done |
| `FC_TCC_STATUS_UPDATE` | Update `ir_busy` |

**`onCommand`:**

| Property | Packet |
|---|---|
| `ir_send_amx` (bytes) | Enqueue `IrQueue` entry of type AMX |
| `ir_send_pronto` (bytes) | Enqueue `IrQueue` entry of type Pronto |

All IR operations are serialised through `IrQueue` (§10). The handler only starts the next operation after `FC_TCC_STOPPED` or `FC_TCC_LOAD_END` clears the current one.

---

### 9.9 RL6 / RL8 Relay Banks

**PHAST IDs:** 24 (`RL6`, 6 channels), 5 (`RL8`, 8 channels)

**Properties:** `relay_N_state` (bool) per channel

**`configure`:** Send `FC_RL_GET_SETTINGS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_RL_CONTACT_STATE` | Update bitmask → `relay_N_state` for each bit |
| `FC_RL_SET_RELAYS` | Update same |
| `FC_RL_GET_SETTINGS` | Update all relay states |

**`onCommand`:**

| Property | Packet |
|---|---|
| `relay_N_state` | `FC_RL_SET_RELAYS` (rebuild full bitmask) |

**Auto-reset:** If a relay is set with a pulse duration, schedule `relay_autoreset_` timer. On expiry, send `FC_RL_SET_RELAYS` with that bit cleared.

---

### 9.10 AMP8 8-Zone Amplifier

**PHAST ID:** 10 (`PHAST_DEVICE_TYPE_AMP8`)

**Properties:** `zone_N_power` (bool), `zone_N_volume` (0–100), `zone_N_mute` (bool), `zone_N_source` (1–8)

**`configure`:** Send `FC_AMP8_GET_SETTINGS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_AMP8_GET_SETTINGS` | Update all 8 zones |
| `FC_AMP8_ZONE_STATE` | Update `zone_N_power` |
| `FC_AMP8_ZONE_VOLUME` | Update `zone_N_volume` |
| `FC_AMP8_ZONE_MUTE` | Update `zone_N_mute` |
| `FC_AMP8_ZONE_SOURCE` | Update `zone_N_source` |

**`onCommand`:**

| Property | Packet |
|---|---|
| `zone_N_power` | `FC_AMP8_ZONE_STATE` |
| `zone_N_volume` | `FC_AMP8_ZONE_VOLUME` |
| `zone_N_mute` | `FC_AMP8_ZONE_MUTE` |
| `zone_N_source` | `FC_AMP8_ZONE_SOURCE` |

Zone indices are 1-based in the HA interface; 0-based in the PHAST wire format.

---

### 9.11 AS8 / AS16 Audio Switchers

**PHAST IDs:** 23 (`AS8`, 8 zones/inputs), 2 (`AS16`, 16 zones/inputs)

**Properties:** `zone_N_source` (1–8 or 1–16), `input_N_signal` (bool, AS16 only)

**`configure`:** Send `FC_AS_GET_STATUS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_AS_GET_STATUS` | Update all zone routing |
| `FC_AS_ZONE_STATE` | Update `zone_N_source` |
| `FC_AS_SIGNAL_SENSING` | Update `input_N_signal` (AS16 only) |

**`onCommand`:**

| Property | Packet |
|---|---|
| `zone_N_source` | `FC_AS_ZONE_STATE` |

---

### 9.12 IN7 / IN10 Contact Inputs

**PHAST IDs:** 6 (`IN7`, 7 inputs), 31 (`IN10`, 10 inputs)

**Properties:** `contact_N_state` (bool) per input

**`configure`:** Send `FC_IN7_GET_SETTINGS`.

**`onPacket`:**

| FunctionCode | Action |
|---|---|
| `FC_IN7_GET_SETTINGS` | Update all contact states from bitmask |
| `FC_IN7_CONTACT_STATE` | Update changed contact |

**`onCommand`:** (none — inputs are read-only)

---

### 9.13 MINIR Mini-IR Receiver

**PHAST ID:** 29 (`PHAST_DEVICE_TYPE_MINIR`)

**Properties:** `ir_code` (last received IR code bytes)

**`configure`:** (passive; no config required)

**`onPacket`:** Parses raw IR data bytes; publishes to `ir_code` property. HA automation rules act on `ir_code` changes.

---

### 9.14 RF Receiver Box

**PHAST ID:** RF (`PHAST_DEVICE_TYPE_RF`)

**Properties:** `rf_channel` (uint8_t)

**`configure`:** (passive)

**`onPacket`:** Parses RF channel change notification; updates `rf_channel` property.

---

### 9.15 DMX Lighting Controller

**PHAST ID:** 25 (`PHAST_DEVICE_TYPE_DMX`)

**Properties:** `channel_N_level` (0–255) for up to 512 DMX channels

**`configure`:** Send initial GET_STATUS equivalent.

**`onPacket`:** Update per-channel levels.

**`onCommand`:**

| Property | Packet |
|---|---|
| `channel_N_level` | `FC_DMX_SET_LEVEL` with channel + level |
| `scene` | `FC_DMX_GOTO_PRESET` |

---

### 9.16 TCC TV Manager (Basic)

The `PMB-TCC` is treated the same as a standard TCC IR blaster (§9.8). The "Basic TV Manager" label in the Premise model describes the HA entity type exposed; the PHAST wire protocol is identical. Commands arrive as IR codes to be transmitted via the TCC IR output.

---

## 10. IR Queue Implementation

Each `PhastPort` owns one `IrQueue`. The queue serialises all IR transmit operations through a single TCC/IROUT device because the device can process only one command at a time.

```cpp
struct IrEntry {
    DeviceKey       target;
    IrCodeType      type;     // AMX or Pronto
    std::vector<std::byte> code;
};

class IrQueue {
public:
    void enqueue(IrEntry entry);
    void advance();              // called after STOPPED or LOAD_END
    bool empty() const;

private:
    std::deque<IrEntry>  queue_;
    bool                  busy_{false};

    void startNext(PhastPort&);
};
```

**AMX code:** Sent as a single `FC_TCC_SEND_AMX` packet. The queue advances on `FC_TCC_SEND_AMX_RESPONSE`.

**Pronto code:** Sent in chunks:
1. `FC_TCC_LOAD` – first chunk (≤ `MAX_PACKET_LENGTH - headers`)
2. `FC_TCC_LOAD_MORE` – subsequent chunks
3. `FC_TCC_LOAD_END` – last chunk; triggers device playback

The queue advances on `FC_TCC_LOAD_END` acknowledgement (which arrives as `FUNCTION_TCC_STOPPED` once playback finishes).

**Queue on MCU reboot:** If the port re-initialises (MCU_PRESENT received in `Initialized` state), the `IrQueue` is cleared and all enqueued codes are discarded. HA clients receive a `device_unavailable` notification.

---

## 11. Button Hold-Detection Mechanism

Button devices (SB1, SB2, MLC, IMS, DMS) need to distinguish between short press and hold. The original driver used a `CHoldNotifyObject` linked list; the C++20 daemon uses `ButtonHoldDetector`.

```cpp
class ButtonHoldDetector {
public:
    explicit ButtonHoldDetector(asio::io_context& io,
                                std::chrono::milliseconds holdThreshold = 500ms);

    // Call on key press; starts hold timer for (deviceKey, buttonIndex)
    void onPress(DeviceKey key, int button,
                 std::function<void()> onHold);

    // Call on key release; cancels hold timer; fires short-press callback
    void onRelease(DeviceKey key, int button,
                   std::function<void()> onShortPress);

private:
    struct HoldEntry {
        asio::steady_timer   timer;
        bool                 fired{false};
    };
    std::map<std::pair<DeviceKey, int>, HoldEntry>  entries_;
    std::chrono::milliseconds                        threshold_;
};
```

- On `KEY_PRESS`: start a `threshold_` (500 ms) timer. If it fires before `KEY_RELEASE`, invoke `onHold` and mark `fired=true`.
- On `KEY_RELEASE`: cancel the timer. If `fired==false`, invoke `onShortPress`.
- Published HA properties: `button_N_state` ∈ `{pressed, released, held}`.

---

## 12. HA TCP Socket Protocol

### Transport

The daemon listens on a configurable TCP port (default: **4400**) or UNIX domain socket (default: `/run/panja-bridge/panja.sock`). HA connects as a TCP client on startup.

### Framing

Each message is a **length-prefixed JSON line**:

```
[4-byte big-endian uint32 length][UTF-8 JSON object][optional newline]
```

The length field is the byte count of the JSON payload only (not including the 4-byte header). Maximum message size: **65 536 bytes**.

### Message Types (daemon → HA)

#### `hello`
Sent on connection establishment.
```json
{
  "type": "hello",
  "version": "1.0",
  "devices": [
    {
      "key": "2/5",
      "deviceType": 9,
      "deviceTypeName": "SD10",
      "description": "Kitchen Dimmer",
      "properties": {
        "brightness": 204,
        "power": true
      }
    }
  ]
}
```

#### `state`
Sent whenever a device property changes.
```json
{
  "type": "state",
  "key": "2/5",
  "property": "brightness",
  "value": 204,
  "ts": 1713100000.123
}
```

#### `device_available`
Sent when a device is discovered or re-discovered after MCU reboot.
```json
{
  "type": "device_available",
  "key": "2/5",
  "deviceType": 9,
  "deviceTypeName": "SD10",
  "description": "Kitchen Dimmer"
}
```

#### `device_unavailable`
Sent when a device's MCU reboots (port re-initialises).
```json
{
  "type": "device_unavailable",
  "key": "2/5"
}
```

#### `error`
Sent when a command fails (e.g., retry exhausted).
```json
{
  "type": "error",
  "requestId": "req-42",
  "code": "RETRY_EXHAUSTED",
  "message": "Device 2/5 did not ACK command after 3 retries"
}
```

### Message Types (HA → daemon)

#### `set`
Set a device property.
```json
{
  "type": "set",
  "requestId": "req-42",
  "key": "2/5",
  "property": "brightness",
  "value": 204
}
```

#### `get`
Request current state (daemon replies with `state` message).
```json
{
  "type": "get",
  "requestId": "req-43",
  "key": "2/5",
  "property": "brightness"
}
```

#### `ir_send`
Send an IR code via a TCC device.
```json
{
  "type": "ir_send",
  "requestId": "req-44",
  "key": "3/2",
  "codeType": "AMX",
  "code": "base64-encoded-bytes"
}
```

### Key Format

Device keys are `"subnet/node"` strings (e.g., `"2/5"` = subnet 2, node 5). Subnet and node are decimal integers matching the PHAST addressing space.

### Connection Lifecycle

1. HA connects; daemon sends `hello` with full device snapshot.
2. HA sends `set`/`get`/`ir_send` commands; daemon applies and replies via `state` or `error`.
3. Daemon sends `state` events continuously as devices change.
4. On HA disconnect, daemon drops the connection silently; no device state is cleared.
5. On daemon restart, HA reconnects and receives a fresh `hello`.

---

## 13. Architecture Decision Records (ADRs)

### ADR-001: Single-threaded async I/O over thread-per-port

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The original Windows driver ran single-threaded on the Premise event thread. The new daemon needs to handle multiple MCU ports and HA client connections without a threading model that introduces lock complexity.

**Decision:** Use `asio::io_context` with a single `run()` thread. All timers, socket callbacks, and protocol state machines execute on that one thread.

**Consequences:**  
- No mutexes needed for shared state (DeviceRegistry, IrQueue, etc.).  
- Any blocking call would stall all ports simultaneously; use `asio::post` with a worker pool for any CPU-intensive work (e.g., Pronto code parsing).  
- On multi-core systems, one CPU core is used. This is sufficient for the throughput of home automation (< 100 messages/second typical).

---

### ADR-002: Explicit struct encoding instead of reinterpret_cast

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The original driver cast raw network buffers directly to `#pragma pack(1)` structs. This is undefined behaviour in C++17/20 and is architecture-specific.

**Decision:** `PacketCodec` explicitly reads/writes fields byte by byte using `std::span<const std::byte>` and helper functions (`readBE16`, `readBE32`, `writeBE16`, etc.).

**Consequences:**  
- Portable across x86, ARM, and any future target.  
- Slightly more verbose than cast; partially mitigated by helper functions.  
- No performance concern at home-automation packet rates.

---

### ADR-003: JSON for HA bridge protocol

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The HA integration layer needs a well-defined IPC protocol. Options considered: protobuf, msgpack, custom binary, JSON.

**Decision:** Use newline-delimited length-prefixed JSON (§12).

**Consequences:**  
- Human-readable; easy to debug with `nc` or `socat`.  
- Python HA integration can use `json.loads()` directly.  
- Slightly higher CPU overhead than binary formats; negligible at home automation rates.  
- Length prefix avoids the need for message framing heuristics.

---

### ADR-004: DeviceKey as (subnet, node) pair

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** PHAST addresses devices by subnet (1 byte) and node (1 byte). The Premise driver stored references via `IPremiseObject*`; that is unavailable in the new daemon.

**Decision:** `DeviceKey = {uint8_t subnet, uint8_t node}`. Exposed as `"subnet/node"` string in HA protocol.

**Consequences:**  
- Subnet 0 / node 0 is the broadcast address; never used as a DeviceKey.  
- Unique per MCU port; if multiple MCUs share the same subnet/node numbering, DeviceKey must be scoped by port index. `DeviceKey` will be extended to `{uint8_t port, uint8_t subnet, uint8_t node}` if this is needed.

---

### ADR-005: IrQueue per PhastPort, not per TCC device

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** In theory, multiple TCC devices on the same MCU could operate independently. In practice, the Premise driver maintained one queue per CIpxPort.

**Decision:** One `IrQueue` per `PhastPort`. If multiple TCC devices exist on the same MCU, they share the queue and are serialised.

**Consequences:**  
- Simpler implementation; matches legacy behaviour.  
- If a real deployment has multiple TCC devices and parallelism matters, promote `IrQueue` to per-device and track `ir_busy` per `DeviceState`.

---

### ADR-006: No replay-suppression for OOPS packets

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The PHAST spec defines `PHAST_PACKET_FLAG_OOPS` as a retransmission indicator. The legacy driver processed OOPS packets as fresh messages.

**Decision:** Maintain the legacy behaviour: process all OOPS packets without suppression.

**Consequences:**  
- Device state updates are idempotent (setting brightness to 80 twice has no side effect).  
- IR send commands are **not** idempotent; if an `ir_send` OOPS arrives after the IR code was already played, it will be played again. Empirically this has not been a problem in the existing installation.  
- A future hardening pass could add a small rolling window (last 8 sequence numbers per subnet/node) to suppress duplicates.

---

### ADR-007: Display coalescing gated by compile-time feature flag

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The original driver had a `DELAYED_DISPLAY` compile-time flag that enabled 200 ms coalescing for DMS display updates. This prevents floods when HA automation rules update multiple display lines in quick succession.

**Decision:** Implement coalescing as a runtime config option (`display_coalesce_ms`, default 0 = disabled). When non-zero, a `display_coalesce_` timer is started on the first update; subsequent updates within the window are batched into a single packet.

**Consequences:**  
- Avoids needing a separate compile-time flag.  
- 200 ms coalescing is transparent to users (display latency < 200 ms is imperceptible for textual status).

---

### ADR-008: Port number range matches legacy INSTANCE_PORT_START / INSTANCE_PORT_RANGE

**Status:** Accepted  
**Date:** 2026-04-14

**Context:** The original driver allocated UDP ports starting from `INSTANCE_PORT_START` (typically 0x87C7 = 34759) with a range of 16 (`INSTANCE_PORT_RANGE`). One port per MCU.

**Decision:** Config file specifies MCU endpoints explicitly (IP address + port). The daemon opens one UDP socket per MCU with `SO_REUSEADDR`. Port numbers are not auto-allocated from a range; they are specified in `panja-bridge.toml`.

**Consequences:**  
- More explicit than range-scanning; avoids "which port is which MCU" ambiguity.  
- Easier to configure in modern Linux environments (no IPX stack required; PHAST-over-UDP is used directly).

---

## Appendix A: Wire Constants Reference

```cpp
// PACKET_HEADER
constexpr std::size_t PACKET_HEADER_SIZE = 14;
constexpr uint8_t PACKETTYPE_MESSAGE       = 0x01;
constexpr uint8_t PACKETTYPE_MCU_PRESENT   = 0x05;
constexpr uint8_t PACKETTYPE_MCU_ACK       = 0x06;
constexpr uint8_t PACKETTYPE_MCU_LINK_STATE = 0x10;
constexpr uint8_t PACKETTYPE_LINK          = 0x11;

// PHAST flags
constexpr uint8_t PHAST_FLAG_MANAGEMENT    = 0x01;
constexpr uint8_t PHAST_FLAG_TO_MASTER     = 0x02;
constexpr uint8_t PHAST_FLAG_ACK           = 0x04;
constexpr uint8_t PHAST_FLAG_OOPS          = 0x08;
constexpr uint8_t PHAST_FLAG_EXT_ADDR      = 0x10;
constexpr uint8_t PHAST_FLAG_SYSTEM_ID     = 0x20;

// PHAST link services
constexpr uint8_t SERVICE_UNACKNOWLEDGED          = 0x00;
constexpr uint8_t SERVICE_UNACKNOWLEDGED_REPEATED  = 0x02;
constexpr uint8_t SERVICE_REQUEST_RESPONSE         = 0x03;

// Addressing
constexpr uint8_t BROADCAST_SUBNET  = 0x00;
constexpr uint8_t BROADCAST_NODE    = 0x00;
constexpr uint8_t PHAST_DOMAIN      = 0x01;

// Priorities
constexpr uint8_t DEFAULT_PRIORITY     = 0x40;
constexpr uint8_t DEFAULT_LOW_PRIORITY = 0x7F;
constexpr uint8_t DEFAULT_UI_PRIORITY  = 0x20;

// Limits
constexpr std::size_t MAX_PACKET_LENGTH = 256;
constexpr uint16_t IPX_SEQ_START = 1;

// Management function codes
constexpr uint8_t FC_VERSION             = 0x01;
constexpr uint8_t FC_NETWORK_HEARTBEAT   = 0x02;
constexpr uint8_t FC_LINK_STATE          = 0x03;
constexpr uint8_t FC_ID_MODE_BUTTON      = 0x04;
constexpr uint8_t FC_DISPLAY_INFORMATION = 0x05;
constexpr uint8_t FC_GET_DEVICE_DESC     = 0x09;

// Link state values
constexpr uint8_t LINK_STATE_NORMAL_READY_MODE = 0x01;
constexpr uint16_t LINKED_FREQUENCY = 0x0000;   // default

// Device type IDs
constexpr uint16_t PHAST_DEVICE_AS16   =  2;
constexpr uint16_t PHAST_DEVICE_IMS    =  3;
constexpr uint16_t PHAST_DEVICE_RL8    =  5;
constexpr uint16_t PHAST_DEVICE_IN7    =  6;
constexpr uint16_t PHAST_DEVICE_IROUT  =  8;
constexpr uint16_t PHAST_DEVICE_SD10   =  9;
constexpr uint16_t PHAST_DEVICE_AMP8   = 10;
constexpr uint16_t PHAST_DEVICE_SB1    = 16;
constexpr uint16_t PHAST_DEVICE_SB2    = 17;
constexpr uint16_t PHAST_DEVICE_SW10   = 18;
constexpr uint16_t PHAST_DEVICE_DMS    = 20;
constexpr uint16_t PHAST_DEVICE_MLC    = 22;
constexpr uint16_t PHAST_DEVICE_AS8    = 23;
constexpr uint16_t PHAST_DEVICE_RL6    = 24;
constexpr uint16_t PHAST_DEVICE_DMX    = 25;
constexpr uint16_t PHAST_DEVICE_MSP    = 26;
constexpr uint16_t PHAST_DEVICE_TCC    = 28;
constexpr uint16_t PHAST_DEVICE_MINIR  = 29;
constexpr uint16_t PHAST_DEVICE_IN10   = 31;
```

---

## Appendix B: Configuration File Format

`panja-bridge.toml`:

```toml
[bridge]
listen_address = "127.0.0.1"
listen_port    = 4400
# or: unix_socket = "/run/panja-bridge/panja.sock"
log_level      = "info"

[[mcu]]
name           = "main"
address        = "192.168.1.10"
port           = 34759          # INSTANCE_PORT_START = 0x87C7
display_coalesce_ms = 200       # 0 = disabled

[[mcu]]
name           = "pool"
address        = "192.168.1.11"
port           = 34760
```

---

*End of Document*
