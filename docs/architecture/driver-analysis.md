# PanjaDriver Architecture Analysis

**Source files:** `premise/panja/PanjaDriver.h` (3 840 lines), `premise/panja/PanjaDriver.cpp` (12 009 lines)  
**Context:** Windows COM/Premise SDK driver for the Panja PHAST home-automation bus. Communicates with one or more Panja MCUs over IPX (UDP) and maintains a Premise object tree that mirrors every device found on the bus.

---

## Table of Contents

1. [High-Level Architecture](#1-high-level-architecture)
2. [Wire-Format Packet Structures](#2-wire-format-packet-structures)
   - 2.1 [IPX Envelope – PACKET_HEADER](#21-ipx-envelope--packet_header)
   - 2.2 [Outer Packet Types (PACKET_TYPES)](#22-outer-packet-types-packet_types)
   - 2.3 [Application Data Packets](#23-application-data-packets)
   - 2.4 [PHAST Inner Envelope](#24-phast-inner-envelope)
   - 2.5 [PHAST_SIMPLE_PACKET and Function Data](#25-phast_simple_packet-and-function-data)
3. [Sequence Numbering and ACK Tracking](#3-sequence-numbering-and-ack-tracking)
4. [Port Initialization State Machine](#4-port-initialization-state-machine)
5. [Timer Management](#5-timer-management)
6. [Per-Device Type Registry](#6-per-device-type-registry)
7. [Inbound Packet Dispatch](#7-inbound-packet-dispatch)
8. [Management Function-Code Handlers](#8-management-function-code-handlers)
9. [Per-Device Packet Type Handlers](#9-per-device-packet-type-handlers)
10. [Outbound Packet Construction](#10-outbound-packet-construction)
11. [Property Change Dispatch (Premise → Hardware)](#11-property-change-dispatch-premise--hardware)
12. [IR / TCC Queue](#12-ir--tcc-queue)
13. [Device Ping / Init Queue Management](#13-device-ping--init-queue-management)
14. [Hold-Notify Mechanism (Button Hold Detection)](#14-hold-notify-mechanism-button-hold-detection)
15. [Key Design Decisions and Constraints](#15-key-design-decisions-and-constraints)

---

## 1. High-Level Architecture

```
  Premise SDK broker
        │
        │  OnBrokerAttach / OnBrokerDetach
        ▼
  CPanjaDriver  (one singleton, Premise COM object)
        │
        ├── m_BroadcastTimer  ──► every 16 384 ms → SendLinkPackets()
        ├── m_HeartbeatTimer  ──► every  5 120 ms → SendHeartbeat()
        ├── m_RelayAutoResetTimer  (single-shot) → RelayAutoReset()
        ├── m_KeyHoldStateTimer   (single-shot) → KeyHoldStateTimerFire()
        └── (DELAYED_DISPLAY) m_DelayedDisplayUpdateTimer
        │
        │  one CIpxPort per discovered MCU
        ├── CIpxPort[0]  (IPX port on INSTANCE_PORT_START+0)
        │     ├── m_SequenceNumber  (outgoing, starts at 1)
        │     ├── m_State  (PORT_INIT_STATE enum)
        │     └── m_IrQueue  (linked list of pending IR frames)
        └── CIpxPort[1..15]  (up to INSTANCE_PORT_RANGE ports)

  Network ──► OnNewData() ──► OnPacketType* dispatch
```

The driver is **not** multithreaded. All timer callbacks and all `OnNewData` calls arrive on the Premise SDK event thread. A `CRITICAL_SECTION m_AsyncLock` (`LockAsync` / `UnlockAsync`) guards shared state between the two entry points.

---

## 2. Wire-Format Packet Structures

All structures are `#pragma pack(1)` (byte-aligned) because they are cast directly to/from raw network buffers.

### 2.1 IPX Envelope – PACKET_HEADER

```
Offset  Size  Field               Notes
------  ----  -----               -----
0       2     Length              Big-endian total packet length (including this header)
2       6     OriginAddress       IPXADDRESS (6-byte IPX node address of sender)
8       2     SequenceNumber      Big-endian outgoing sequence counter
10      2     AckSequenceNumber   Big-endian, echoes the seqnum being acknowledged
12      1     unknown             Reserved / undocumented
13      1     PacketType          One of PACKET_TYPES
```

`IPXADDRESS` is simply `BYTE id[6]`.

### 2.2 Outer Packet Types (PACKET_TYPES)

| Constant | Value | Direction | Purpose |
|---|---|---|---|
| `PACKETTYPE_CLIENT_PRESENT` | 0x01 | Host→MCU | Broadcast "I'm here"; no body; always seq 0 |
| `PACKETTYPE_MESSAGE` | 0x02 | Both | Application message wrapping device/mgmt data |
| `PACKETTYPE_MCU_PRESENT` | 0x03 | MCU→Host | MCU announces itself; body = `PACKET_MCU_PRESENT` |
| `PACKETTYPE_MCU_ACK` | 0x05 | MCU→Host | MCU acknowledges a host packet; body = `PACKET_MCU_ACK` |
| `PACKETTYPE_MCU_DEVICE_OFFLINE` | 0x08 | MCU→Host | MCU reports a device has gone offline |
| `PACKETTYPE_LINK` | 0x0f | Host→MCU | Periodic "I'm here" link-reset packet; body all-zero |
| `PACKETTYPE_MCU_LINK_STATE` | 0x10 | MCU→Host | MCU confirms it is now linked/initialized |

Values are authoritative from `premise/panja/PanjaDriver.h` `enum PACKET_TYPES` and verified against wire captures in `docs/panja/PacketFormat.md`.

### 2.3 Application Data Packets

**Receiving (PACKET_RECEIVED_MESSAGE)**  
Follows the PACKET_HEADER when `PacketType == PACKETTYPE_MESSAGE` (inbound from MCU):

```
Offset  Size  Field          Notes
0       1     MessageLength  Exclusive length of subsequent message data
1       1     Domain         Always PHAST_DOMAIN
2       1     Subnet         Source subnet (0 = broadcast)
3       1     Node           Source node  (0 = broadcast)
4       1     unknown        Reserved
  then: PHAST_LINK_PACKET or PHAST_SIMPLE_PACKET data
```

**Sending (PACKET_SEND_MESSAGE)**  
Sent before PHAST payload when `PacketType == PACKETTYPE_MESSAGE`:

```
Offset  Size  Field          Notes
0       1     Priority       One of DEFAULT_PRIORITY / DEFAULT_LOW_PRIORITY / DEFAULT_UI_PRIORITY
1       1     MessageLength  Exclusive length of the following PHAST frame
2       1     Domain         PHAST_DOMAIN
  then: PHAST_LINK_PACKET
```

**PACKET_MCU_PRESENT** – follows the header only; carries a 6-byte destination IPX address identifying which MCU sent the beacon.

**PACKET_MCU_ACK** – follows the header; driver reads `Port->State()` to decide what to do next.

**PACKET_LINK_STATE** – MCU confirmation that it has executed the link-state change ordered by the host.

**PACKET_LINK** – Host-to-MCU: the periodic "I'm here" link packet; body is all-zeros (`PACKET_LINK = {0}`).

### 2.4 PHAST Inner Envelope

The PHAST inner layer has two variants:

**PHAST_LINK_PACKET** – used when Subnet/Node addressing is needed:

```
Offset  Size  Field          Notes
0       1     Type           PHAST_LINK_MESSAGE_TYPES (e.g. SUBNET_NODE=0x01, UNBOUND=0x00)
1       1     Service        PHAST_LINK_MESSAGE_SERVICES
                               0x00 = Unacknowledged
                               0x02 = Unacknowledged Repeated
                               0x03 = Request/Response (acknowledged)
2       1     Subnet
3       1     Node
  then: PHAST_SIMPLE_PACKET
```

Broadcast addressing uses `BROADCAST_SUBNET=0`, `BROADCAST_NODE=0`.

### 2.5 PHAST_SIMPLE_PACKET and Function Data

Every application-level message ends with a PHAST_SIMPLE_PACKET, which is the fixed header for any device function call:

```
Offset  Size  Field          Notes
0       1     Flags          PHAST_PACKET_FLAG_* bitmask (see below)
1       1     Length         Length of the entire PHAST_SIMPLE_PACKET + following data, exclusive
2       1     PacketNumber   Sequence number at PHAST layer (independent from IPX layer)
3       1     Priority       Repeated from PACKET_SEND_MESSAGE
[4]     1     FunctionCode   Device-specific function (or management function)
[5+]    var   FunctionData   Zero or more bytes, depending on FunctionCode
```

**PHAST_PACKET_FLAG bitmask:**

| Bit | Constant | Meaning |
|---|---|---|
| 0x01 | `PHAST_PACKET_FLAG_MANAGEMENT` | Management message (not device-specific) |
| 0x02 | `PHAST_PACKET_FLAG_TO_MASTER` | Message addressed to master controller |
| 0x04 | `PHAST_PACKET_FLAG_ACK` | This is a reply to a previous request |
| 0x08 | `PHAST_PACKET_FLAG_OOPS` | Out-Of-Order-Packet resend |
| 0x10 | `PHAST_PACKET_FLAG_EXTENDED_ADDRESSING` | Extended address field present |
| 0x20 | `PHAST_PACKET_FLAG_SYSTEM_ID` | System ID field present |

**Convenience macro:**
```c
#define MAKE_PHAST_LENGTH(DataLen)  (sizeof(PHAST_SIMPLE_PACKET) - 1 + (DataLen))
```

---

## 3. Sequence Numbering and ACK Tracking

### IPX-layer Sequence Numbers

- Maintained per `CIpxPort` as `m_SequenceNumber` (USHORT, initialized to 1 in constructor).
- Sent in `PACKET_HEADER.SequenceNumber` (big-endian) on every outgoing packet.
- `m_SequenceNumber` is **incremented after each send** (see `CIpxPort::Send`).
- Inbound: `PACKET_HEADER.AckSequenceNumber` echoes the sequence number of the packet being acknowledged; the driver does not maintain an explicit outbound ACK-pending table – reliability is delegated to the MCU's retry mechanism and to application-layer state machines.

```cpp
// CIpxPort::Send (excerpt)
PacketHeader->SequenceNumber = htons(m_SequenceNumber);
PacketHeader->AckSequenceNumber = 0;   // 0 for non-ACK direction
...
m_SequenceNumber++;
```

Special case: `PACKETTYPE_CLIENT_PRESENT` and `PACKETTYPE_LINK` packets always use sequence number 0 (the presence broadcast never needs acknowledgement from the host's perspective).

### PHAST-layer Packet Numbers

`PHAST_SIMPLE_PACKET.PacketNumber` is an independent per-PHAST-message sequence counter. When sending via `CIpxPort::SendFunctionPacket`, the `PacketNumber` argument is supplied by the caller (often 0 for most management messages; used for IR multi-segment transmissions).

### OOPS (Out-of-Order Packet Resend)

If `PHAST_PACKET_FLAG_OOPS` is set on an incoming PHAST packet, the packet is a retransmission of a previously sent but apparently lost message. The driver does not maintain a replay-suppression cache; it simply processes each incoming OOPS packet as a fresh message.

---

## 4. Port Initialization State Machine

Each `CIpxPort` instance tracks its initialization progress through `PORT_INIT_STATE`:

```
PORT_INIT_STATE_NONE
    │
    │  Trigger: MCU_PRESENT received
    │  Action : Create MCU tree object; start broadcast timer if not running
    │
    │  Trigger: BROADCAST timer fires → Send PACKETTYPE_LINK every 16 384 ms
    │            until MCU_ACK arrives
    │
    ├─── MCU_ACK received ──────────────────────────────────────────────────┐
    │                                                                        │
    │   Action (PORT_INIT_STATE_NONE):                                       │
    │     Send FUNCTION_LINK_STATE{LINK_STATE_NOT_LINKED, UNLINKED_FREQUENCY} │
    │     (broadcast to all devices on MCU: Subnet=0, Node=0)               │
    │     → Port.State := PORT_INIT_STATE_LINKED                            │
    │                                                                        ▼
PORT_INIT_STATE_LINKED
    │
    │  Trigger: MCU_ACK received
    │  Action : Send FUNCTION_NETWORK_HEARTBEAT with current time/date
    │           → Port.State := PORT_INIT_STATE_HEARTBEAT
    │
    ▼
PORT_INIT_STATE_HEARTBEAT
    │
    │  Port is fully initialized. Heartbeat timer keeps sending
    │  time/date updates at HEARTBEAT_FREQUENCY (5 120 ms).
    │
    │  Inbound FUNCTION_CODE_VERSION messages now trigger
    │  device-discovery and tree-building.
```

**Key detail:** After `LINK_STATE_NOT_LINKED` is broadcast, every device on the MCU network sends a `FUNCTION_CODE_VERSION` message. The driver uses these to discover devices, create Premise tree nodes, and then individually send `FUNCTION_LINK_STATE{LINK_STATE_NORMAL_READY_MODE, LINKED_FREQUENCY}` to each device. The device is operational once this exchange completes.

### Link State Constants

| Constant | Value | Meaning |
|---|---|---|
| `LINK_STATE_NOT_LINKED` | 0x00 | Reset state – devices enumerate themselves |
| `LINK_STATE_NORMAL_READY_MODE` | 0x04 | Device is operational |
| `UNLINKED_FREQUENCY` | 0x14 | Broadcast ping frequency |
| `IDENTIFY_FREQUENCY` | 0x04 | Per-device identify frequency |
| `LINKED_FREQUENCY` | 0x01 | Normal operating frequency |

---

## 5. Timer Management

### Driver-Level Timers (CPanjaDriver members)

All timers are `CComPtr<IPremiseTimer>` objects. They fire on the same event thread as network data.

| Timer ID | Constant | Member | Type | Period | Purpose |
|---|---|---|---|---|---|
| 0 | `BROADCAST_TIMER_ID` | `m_BroadcastTimer` | Repeating | 16 384 ms (0x4000) | Sends `PACKETTYPE_LINK` to any MCU in `PORT_INIT_STATE_NONE`; stops when none remain |
| 1 | `HEARTBEAT_TIMER_ID` | `m_HeartbeatTimer` | Repeating | 5 120 ms (0x1400) | Broadcasts `FUNCTION_CODE_NETWORK_HEARTBEAT` (current time/date) to all initialized MCUs |
| 2 | `RELAYAUTORESET_TIMER_ID` | `m_RelayAutoResetTimer` | Single-shot | Computed (earliest AutoReset deadline) | Resets relay devices that have a non-zero `AutoReset` property; reschedules itself until no more resets are pending |
| 3 | `DELAYEDDISPLAYUPDATE_TIMER_ID` | `m_DelayedDisplayUpdateTimer` | Single-shot (conditional compile `DELAYED_DISPLAY`) | 200 ms + remainder | Coalesces rapid DMS/IMS display string changes into a single update |
| 4 | `KEYHOLDSTATE_TIMER_ID` | `m_KeyHoldStateTimer` | Single-shot | Computed (earliest hold deadline) | Services the `CHoldNotifyObject` list; fires button-hold events for SB1/SB2/MLC keypads |

### Single-Shot Timer Scheduling

```cpp
void SetDeltaTimer(LARGE_INTEGER CurrentTime, LARGE_INTEGER NextTime, IPremiseTimer* Timer) {
    Timer->StopTimer();
    // Convert performance-counter delta to milliseconds
    DiffTime = (NextTime - CurrentTime) * 1000 / Frequency;
    Timer->SetUpdateInterval(max((UINT)DiffTime, 1));  // floor at 1 ms
    Timer->StartSingleShotTimer();
}
```

Used by both `SetAutoResetTimer` (relay) and the hold-notify timer. The driver also calls `m_NextResetTime` / `m_NextHoldTime` to track the absolute target time so a new earliest deadline can be compared.

### Timer Fire Dispatch

The Premise SDK calls `OnPremiseTimer(TimerID)`. The driver `switch`es on the ID:

- `BROADCAST_TIMER_ID` → `SendLinkPackets()`, then stops timer if no more `PORT_INIT_STATE_NONE` ports.
- `HEARTBEAT_TIMER_ID` → iterates all MCUs, sends heartbeat to each that is fully initialized; stops timer if none.
- `RELAYAUTORESET_TIMER_ID` → `RelayAutoReset()`.
- `DELAYEDDISPLAYUPDATE_TIMER_ID` → flush pending DMS/IMS display buffer.
- `KEYHOLDSTATE_TIMER_ID` → `KeyHoldStateTimerFire()`, walks `m_HoldNotifyList`.

---

## 6. Per-Device Type Registry

Devices are registered in a static `DEVICE_TYPE_DEF` table (anonymous initializer list, defined in `PanjaDriver.cpp` around line 6 820):

```cpp
struct DEVICE_TYPE_DEF {
    USHORT DeviceType;            // matches PHAST_DEVICE_TYPES
    const WCHAR* DeviceName;      // Premise XML class name
    void (*Creation)(...);        // called when device is first seen
    void (*Configuration)(...);   // called to (re)configure device
};
```

### Known Device Types

| PHAST ID | Constant | Description | Handler Function |
|---|---|---|---|
| 2 | `PHAST_DEVICE_TYPE_AS16` | 16-channel audio switcher | `CreateAs` / `ConfigAs` |
| 3 | `PHAST_DEVICE_TYPE_IMS` | IMS menu display keypad | `CreateIms` / `ConfigIms` |
| 5 | `PHAST_DEVICE_TYPE_RL8` | 8-channel relay (RL8) | `CreateRl` / `ConfigRl` |
| 6 | `PHAST_DEVICE_TYPE_IN7` | 7-input contact/switch input | `CreateIn7` / `ConfigIn7` |
| 7 | `PHAST_DEVICE_TYPE_SER` | Serial device (not supported) | — |
| 8 | `PHAST_DEVICE_TYPE_IROUT` | IR output device (TCC variant) | `CreateTcc` / `ConfigTcc` |
| 9 | `PHAST_DEVICE_TYPE_SD10` | SD10 dimmer switch | `CreateSd10` / `ConfigSd10` |
| 10 | `PHAST_DEVICE_TYPE_AMP8` | 8-zone amplifier | `CreateAmp8` / `ConfigAmp8` |
| 15 | `PHAST_DEVICE_TYPE_AMX` | AMX IR control device | — |
| 16 | `PHAST_DEVICE_TYPE_SB1` | SB1 single-button keypad | `CreateSb1` / `ConfigSb1` |
| 17 | `PHAST_DEVICE_TYPE_SB2` | SB2 multi-button keypad | `CreateSb2` / `ConfigSb2` |
| 18 | `PHAST_DEVICE_TYPE_SW10` | SW10 on/off switch | `CreateSw10` / `ConfigSw10` |
| 20 | `PHAST_DEVICE_TYPE_DMS` | DMS display/menu display | `CreateDms` / `ConfigDms` |
| 21 | `PHAST_DEVICE_TYPE_IRIN` | IR input device | `CreateIrIn` / — |
| 22 | `PHAST_DEVICE_TYPE_MLC` | MLC multi-level keypad | `CreateMlc` / `ConfigMlc` |
| 23 | `PHAST_DEVICE_TYPE_AS8` | 8-channel audio switcher | `CreateAs` / `ConfigAs` |
| 24 | `PHAST_DEVICE_TYPE_RL6` | 6-channel relay | `CreateRl` / `ConfigRl` |
| 25 | `PHAST_DEVICE_TYPE_DMX` | DMX lighting controller | `CreateDmx` / `ConfigDmx` |
| 26 | `PHAST_DEVICE_TYPE_MSP` | MSP multi-scene processor | `CreateMsp` / `ConfigMsp` |
| 28 | `PHAST_DEVICE_TYPE_TCC` | TCC IR transmitter/controller | `CreateTcc` / `ConfigTcc` |
| 29 | `PHAST_DEVICE_TYPE_MINIR` | Mini IR device | `CreateMinir` / `ConfigMinir` |
| 31 | `PHAST_DEVICE_TYPE_IN10` | 10-input contact | `CreateIn10` / `ConfigIn10` |

The `Creation` callback allocates any sub-objects (e.g., button child objects under a keypad) and sets initial Premise property values. The `Configuration` callback queries the hardware for its current state (`GET_STATUS`, `GET_SETTINGS` etc.) and may also configure settable hardware properties.

---

## 7. Inbound Packet Dispatch

### `CPanjaDriver::OnNewData` (entry point from network)

1. Cast raw bytes to `PACKET_HEADER*`.
2. Validate minimum size (`sizeof(PACKET_HEADER)`).
3. Validate `PacketHeader->Length` equals the received byte count `cb`.
4. Match `OriginAddress` against known `CIpxPort` destination addresses via `FindDestinationAddress`.
5. Switch on `PacketHeader->PacketType`:

```
PacketType
├── PACKETTYPE_MCU_PRESENT  → CreateMcuTree() + start broadcast timer
├── PACKETTYPE_MCU_ACK      → OnPacketTypeMcuAck() [state machine advance]
├── PACKETTYPE_MCU_LINK_STATE → OnPacketTypeMcuLinkState()
└── PACKETTYPE_MESSAGE      → OnPacketTypeMessage()
```

### `CPanjaDriver::OnPacketTypeMessage`

1. Extract `PACKET_RECEIVED_MESSAGE` from behind the header.
2. Validate length (must fit at least `sizeof(PACKET_RECEIVED_MESSAGE)` + `sizeof(PHAST_SIMPLE_PACKET)`).
3. Resolve `DeviceNode` by calling `CIpxPort::DeviceNode(Subnet, Node)`.
4. Read `PHAST_SIMPLE_PACKET.Flags`:
   - If `PHAST_PACKET_FLAG_MANAGEMENT` set → `OnManagementPacketTypeMessage`.
   - Otherwise, look up `DeviceNode`'s `DeviceType` property and dispatch to per-device handler:

| Device Type | Handler Method |
|---|---|
| `PHAST_DEVICE_TYPE_IMS` | `OnImsPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_RL6`, `PHAST_DEVICE_TYPE_RL8` | `OnRlPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_MSP` | `OnMspPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_SB1`, `PHAST_DEVICE_TYPE_SB2` | `OnSb1KeypadPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_MLC` | `OnMlcPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_TCC`, `PHAST_DEVICE_TYPE_IROUT` | `OnTccPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_MINIR` | `OnMinirPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_RF` | `OnRfPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_SD10` | `OnSd10PacketTypeMessage` |
| `PHAST_DEVICE_TYPE_AMP8` | `OnAmp8PacketTypeMessage` |
| `PHAST_DEVICE_TYPE_SW10` | `OnSw10PacketTypeMessage` |
| `PHAST_DEVICE_TYPE_AS8`, `PHAST_DEVICE_TYPE_AS16` | `OnAsPacketTypeMessage` |
| `PHAST_DEVICE_TYPE_IN7`, `PHAST_DEVICE_TYPE_IN10` | `OnIn7PacketTypeMessage` |
| `PHAST_DEVICE_TYPE_DMX` | `OnDmxPacketTypeMessage` |

---

## 8. Management Function-Code Handlers

`OnManagementPacketTypeMessage` switches on `PHAST_SIMPLE_PACKET.FunctionCode`:

### Management Function Codes (FUNCTION_CODE_TYPES)

| Code | Constant | Handler |
|---|---|---|
| 0x01 | `FUNCTION_CODE_VERSION` | `OnFunctionCodeVersion` |
| 0x02 | `FUNCTION_CODE_NETWORK_HEARTBEAT` | ignored (host-to-device only) |
| 0x03 | `FUNCTION_CODE_LINK_STATE` | checked for leftover / resent messages |
| 0x04 | `FUNCTION_CODE_ID_MODE_BUTTON_PRESS` | button press in identify mode |
| 0x05 | `FUNCTION_CODE_DISPLAY_INFORMATION` | not handled |
| 0x09 | `FUNCTION_CODE_GET_DEVICE_DESCRIPTION` | `OnFunctionCodeDeviceDescription` |

### `OnFunctionCodeVersion` – Device Discovery

Called when a device sends its version announcement after reset:

1. Validate packet length ≥ `sizeof(FUNCTION_VERSION)`.
2. Parse `FUNCTION_VERSION`:
   - `PhysicalType` (0x0101 = Echelon/625 Kbps, 0x0201 = Ethernet/10 Mbps)
   - `ManufactureID` (0x0001 = Panja)
   - `DeviceType` (big-endian USHORT, one of `PHAST_DEVICE_TYPES`)
   - `HardwareVersion`, `SoftwareVersion` (`VERSION_ID` = major.minor byte pair)
3. Look up `DeviceType` in the `DEVICE_TYPE_DEF` table.
4. Call `CreateDeviceNode(Port, McuTree, DeviceNode, DeviceTypeDef, Subnet, Node, FunctionVersion)`.
5. If the device is new (not in Premise tree), create the Premise node and call `DeviceTypeDef->Creation`.
6. Send `FUNCTION_LINK_STATE{LINK_STATE_NORMAL_READY_MODE, LINKED_FREQUENCY}` to the device (subnet-node addressed, `SERVICE_REQUEST_RESPONSE`).
7. Send `FUNCTION_CODE_VERSION` query back (to confirm device version).
8. Call `DeviceTypeDef->Configuration` to query hardware state.

### `FUNCTION_VERSION` Structure

```
Offset  Size  Field             Notes
0       2     PhysicalType      Big-endian; 0x0101 = Echelon, 0x0201 = Ethernet
2       2     ManufactureID     Big-endian; 0x0001 = Panja
4       2     DeviceType        Big-endian; one of PHAST_DEVICE_TYPES
6       1     HardwareVersion.major
7       1     HardwareVersion.minor
8       1     SoftwareVersion.major
9       1     SoftwareVersion.minor
10      var   Description[]     NULL-terminated ASCII string (optional, from GET_DEVICE_DESCRIPTION)
```

---

## 9. Per-Device Packet Type Handlers

All handlers share the same signature and follow the same pattern:
```cpp
void CPanjaDriver::On<Device>PacketTypeMessage(
    IN CIpxPort* Port,
    IN IPremiseObject* McuTree,
    IN IPremiseObject* DeviceNode,   // may be NULL if device not yet in tree
    IN BYTE Subnet, IN BYTE Node,
    IN const PHAST_SIMPLE_PACKET* PhastSimplePacket
)
```
They `switch` on `PhastSimplePacket->FunctionCode` and call `ValidPacketLength` before reading any `FunctionData`.

### SD10 Dimmer (PHAST_DEVICE_TYPE_SD10)

| Function Code | Value | Description |
|---|---|---|
| `FUNCTION_CODE_SD10_GET_STATUS` | — | Query/response; updates `Brightness`, `LEDLevel`, `PowerState` |
| `FUNCTION_CODE_SD10_LEVEL` | — | Brightness level feedback; updates `Brightness` property |
| `FUNCTION_CODE_SD10_GOTO_LEVEL` | — | Sent and received; used for ramping; driver ignores mid-ramp feedback |
| `FUNCTION_CODE_SD10_REMOTE_PRESS` | — | Remote button press; triggers a GET_STATUS |
| `FUNCTION_CODE_SD10_PRESET_DIM` | — | Preset dim level notification |
| `FUNCTION_CODE_SD10_CONFIGURE_LED` | — | Response carrying LED configuration |

**Ramp behaviour:** The driver sets a `PHAST_PACKET_FLAG_ACK` feedback flag on the device node. Mid-ramp `GOTO_LEVEL` messages are ignored; only the final stable level updates the Premise `Brightness` property.

### SW10 On/Off Switch (PHAST_DEVICE_TYPE_SW10)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_SW10_GET_STATUS` | Returns `PowerState` and LED levels |
| `FUNCTION_CODE_SW10_POWER_STATE` | On/off state changed notification |
| `FUNCTION_CODE_SW10_GOTO_STATE` | Host→Device to set on/off |
| `FUNCTION_CODE_SW10_CONFIGURE_LED` | Set LED brightness levels |
| `FUNCTION_CODE_SW10_REMOTE_PRESS` | Button pressed at wall |

### MLC Keypad (PHAST_DEVICE_TYPE_MLC)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_MLC_GET_STATUS` | Full status (buttons, brightness) |
| `FUNCTION_CODE_MLC_BUTTON_PRESS` | Attached button press → updates `Trigger` |
| `FUNCTION_CODE_MLC_BUTTON_RELEASE` | Attached button release |
| `FUNCTION_CODE_MLC_UNATTACHED_BUTTON_PRESS` | Unattached button press |
| `FUNCTION_CODE_MLC_UNATTACHED_BUTTON_RELEASE` | Unattached button release |
| `FUNCTION_CODE_MLC_GOTO_LEVEL` | Set brightness level |
| `FUNCTION_CODE_MLC_LED_STATE` | Update LED states |

Button press/release events update the `Trigger` property and create/destroy `CHoldNotifyObject` entries.

### SB1/SB2 Keypads

Both share `OnSb1KeypadPacketTypeMessage`. The dispatch distinguishes by checking the Premise object's inherited type.

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_SB_LEDS` | Set/get all LED states |
| `FUNCTION_CODE_SB_KEY_STATE` | Key press or release state for all buttons |
| `FUNCTION_CODE_SB_KEY_PRESS` | Single key press event |
| `FUNCTION_CODE_SB_KEY_RELEASE` | Single key release event |

SB1 has `PHAST_DEVICE_SB1_BUTTONS` (6) buttons; SB2 has `PHAST_DEVICE_SB2_BUTTONS` (10). Packet length validation checks both sizes. Button hold detection is integrated via the `CHoldNotifyObject` mechanism.

### TCC / IROUT (PHAST_DEVICE_TYPE_TCC, PHAST_DEVICE_TYPE_IROUT)

The TCC is a blaster device for AMX-format or Pronto IR codes.

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_TCC_SEND_AMX` | Send an AMX-format IR code |
| `FUNCTION_CODE_TCC_STOP` | Stop current IR operation; returns `FUNCTION_TCC_STOPPED`; if `IrOutputState == INVALID`, advances IR queue |
| `FUNCTION_CODE_TCC_LOAD` | Begin loading IR code into device RAM |
| `FUNCTION_CODE_TCC_LOAD_MORE` | Continue loading (multi-packet Pronto codes) |
| `FUNCTION_CODE_TCC_LOAD_END` | Finish loading; triggers `OnTccIrOutStop` to advance queue |
| `FUNCTION_CODE_TCC_SET_POLARITY` | Set IR output polarity |
| `FUNCTION_CODE_TCC_SET_FLASH_SETTINGS` | Configure flash frequency |
| `FUNCTION_CODE_TCC_STATUS_UPDATE` | Ongoing status (channel busy, etc.) |
| `FUNCTION_CODE_TCC_SEND_AMX_RESPONSE` | Confirmation after sending |

IR operations are serialized through `m_IrQueue` (see §12).

### RL6/RL8 Relay Banks

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_RL_SET_RELAYS` | Relay contact state changed; updates `FUNCTION_CONTACT_STATE` |
| `FUNCTION_CODE_RL_GET_SETTINGS` | Query relay states |
| `FUNCTION_CODE_RL_CONTACT_STATE` | Notification of state change |

Relay output uses bitmasks. Auto-reset is driven by the `m_RelayAutoResetTimer`.

### AMP8 (PHAST_DEVICE_TYPE_AMP8)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_AMP8_GET_SETTINGS` | Query all zone volumes/mutes |
| `FUNCTION_CODE_AMP8_ZONE_STATE` | Zone on/off changed |
| `FUNCTION_CODE_AMP8_ZONE_VOLUME` | Volume changed |
| `FUNCTION_CODE_AMP8_ZONE_MUTE` | Mute state changed |
| `FUNCTION_CODE_AMP8_ZONE_SOURCE` | Source input changed |

### AS8/AS16 Audio Switchers (PHAST_DEVICE_TYPE_AS8/AS16)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_AS_GET_STATUS` | Query current source/zone routing |
| `FUNCTION_CODE_AS_ZONE_STATE` | Zone routing updated |
| `FUNCTION_CODE_AS_SIGNAL_SENSING` | Signal presence on input (AS16 only) |

### IN7/IN10 Contact Inputs

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_IN7_GET_SETTINGS` | Query current contact states |
| `FUNCTION_CODE_IN7_CONTACT_STATE` | Contact state change notification |

### IMS Display (PHAST_DEVICE_TYPE_IMS)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_IMS_UPDATE_DISPLAY` | Write text to display zones |
| `FUNCTION_CODE_IMS_KEY_PRESS` | Key press notification |
| `FUNCTION_CODE_IMS_KEY_RELEASE` | Key release notification |
| `FUNCTION_CODE_IMS_GET_STATUS` | Query key/display state |

### DMS Display (PHAST_DEVICE_TYPE_DMS)

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_DMS_UPDATE_DISPLAY` | Write text to display lines |
| `FUNCTION_CODE_DMS_KEY_PRESS` | Button press |
| `FUNCTION_CODE_DMS_GET_STATUS` | Query state |

Display writes are optionally coalesced by `DELAYED_DISPLAY` compile flag (200 ms timer ID 3).

### MSP Scene Processor

| Function Code | Description |
|---|---|
| `FUNCTION_CODE_MSP_KEY_PRESS` | Scene button press |
| `FUNCTION_CODE_MSP_KEY_RELEASE` | Scene button release |
| `FUNCTION_CODE_MSP_GOTO_PRESET` | Set scene preset |

### MINIR / RF Devices

MINIR and RF channels have simple handler methods (`OnMinirPacketTypeMessage`, `OnRfPacketTypeMessage`) that process raw IR data / RF channel changes respectively.

---

## 10. Outbound Packet Construction

### `CIpxPort::Send` – Low-Level Send

Allocates `sizeof(PACKET_HEADER) + MessageLength` bytes, fills:
- `Length` = `htons(sizeof(PACKET_HEADER) + MessageLength)`
- `OriginAddress` = `m_HostAddress`
- `SequenceNumber` = `htons(m_SequenceNumber++)` (or 0 for PACKETTYPE_MCU_PRESENT/LINK)
- `AckSequenceNumber` = 0
- `PacketType` = caller-supplied
- Appends the `MessageLength` bytes of `Message`.

Returns `TRUE` if the underlying `IPremiseNetworkPort::Write` succeeded.

### `CIpxPort::SendFunctionPacket` – PHAST Application Message

Assembles the full IPX+PHAST frame:

```
PACKET_HEADER
PACKET_SEND_MESSAGE  { Priority, MessageLength, PHAST_DOMAIN }
PHAST_LINK_PACKET    { Type, Service, Subnet, Node }    (if not broadcast)
PHAST_SIMPLE_PACKET  { Flags, Length, PacketNumber, Priority, FunctionCode }
<FunctionData>        (DataLen bytes)
```

Max packet size enforced: `MAX_PACKET_LENGTH = 256` bytes.

### `CIpxPort::SendEchelonPacket` – Echelon (Neuron) Addressed Message

Used for devices addressed by Neuron ID (6-byte `IPXADDRESS`) rather than Subnet/Node. Frame is:

```
PACKET_HEADER
PACKET_SEND_MESSAGE
PHAST_LINK_PACKET   { Type=ECHELON, Service, Neuron[6] }
PHAST_SIMPLE_PACKET + FunctionData
```

Total computed as `sizeof(PACKET_SEND_MESSAGE) + sizeof(PHAST_LINK_PACKET) + sizeof(IPXADDRESS) + DataLen`.

### Priority Constants

| Constant | Value | Usage |
|---|---|---|
| `DEFAULT_PRIORITY` | 0x05 | Most outgoing messages |
| `DEFAULT_LOW_PRIORITY` | 0x85 | Background queries |
| `DEFAULT_UI_PRIORITY` | 0xC5 | User interface responses |

---

## 11. Property Change Dispatch (Premise → Hardware)

When the user (or another Premise object) changes a property on a device node, `CPanjaDriver::OnPropertyChanged` fires.

### Filtering

- Ignores changes with `SVCC_DRIVER` set in `controlCode` (to prevent self-loops).
- Ignores changes where the device's `DevicePresent` flag is false (except for the `Reset` property).
- Uses `LockAsync()` around all network sends.

### Property Dispatch Table

A two-level lookup table maps `(PropertyName, DeviceType)` → handler function:

```cpp
struct DEVICE_PROPERTY_HANDLER {
    const WCHAR* ObjectType;     // Premise class filter, or NULL for all
    void (*Handler)(CPanjaDriver*, CIpxPort*, IPremiseObject*, IPremiseObject*, VARIANT*);
};
struct DEVICE_PROPERTY_NAME {
    const WCHAR* PropertyName;
    const DEVICE_PROPERTY_HANDLER* PropertyHandlerList;
    int PropertyHandlerCount;
};
```

**Level 1 – `PropertyNameList[]`** (matches property name):

| Property | Handler List |
|---|---|
| `XML_SYS_BRIGHTNESS` | `PropertyHandlersBrightness` |
| `XML_SYS_POWER_STATE` | `PropertyHandlersPowerState` |
| `XML_SYS_TRIGGER` | `PropertyHandlersTrigger` |
| `XML_SYS_MENUDATA` | `PropertyHandlersMenuData` |
| `XML_SYS_STATE` | `PropertyHandlersState` |
| `XML_PANJA_LED_LEVEL` | `PropertyHandlersLedLevel` |
| `XML_PANJA_PRESET_DIM` | `PropertyHandlersPresetDim` |
| (and others for relay, IR, TCC, etc.) | — |

**Level 2 – `PropertyHandlers<Name>[]`** (matches device class, calls handler):

Example for `XML_SYS_BRIGHTNESS`:
```cpp
const DEVICE_PROPERTY_HANDLER PropertyHandlersBrightness[] = {
    { XML_PANJA_SD10_DEVICE, OnSd10BrightnessChanged },
    { XML_PANJA_MLC_DEVICE,  OnMlcBrightnessChanged  },
    // ...
};
```

Example for `XML_SYS_TRIGGER`:
```cpp
const DEVICE_PROPERTY_HANDLER PropertyHandlersTrigger[] = {
    { XML_PANJA_MLC_DEVICE,    OnMlcTriggerChanged    },
    { XML_PANJA_SD10_DEVICE,   OnSd10TriggerChanged   },
    { XML_PANJA_SB1_DEVICE,    OnSb1TriggerChanged    },
    { XML_PANJA_BUTTON_DEVICE, OnSb2TriggerChanged    },
};
```

Each handler function is responsible for translating the Premise property value into the appropriate PHAST function packet and calling `Port->SendFunctionPacket`.

---

## 12. IR / TCC Queue

Panja TCC/IROUT devices can only process one IR command at a time. The driver maintains a per-port singly-linked list `m_IrQueue` of `IRQUEUE` items.

### IRQUEUE Structure

```
IRQUEUE* Next           linked-list pointer
USHORT   DeviceType     PHAST_DEVICE_TYPE_TCC or PHAST_DEVICE_TYPE_IROUT
BYTE     TxRepeat       transmit repeat count
BYTE     Subnet, Node   target device address
  (Pronto data follows as inline bytes after the struct)
```

### IR Queue State Machine

```
Idle (m_IrQueue == NULL)
    │
    │  New IR command arrives (OnPropertyChanged / OnTccLEDFeedback)
    ▼
Send first FUNCTION_CODE_TCC_LOAD_BEGIN (or SEND_AMX for short codes)
    │
    │  FUNCTION_CODE_TCC_STATUS_UPDATE (busy) →
    │  FUNCTION_CODE_TCC_STOP response (IrOutputState == INVALID) →
    ▼
Advance queue: pop head, send next item from list
    │
    │  No more items → Idle
```

- `AppendIrQueue(IRQUEUE*)` adds to the tail of `m_IrQueue`.
- `SendNextIrQueueItem(Port, McuTree)` sends the head item.
- Multi-segment Pronto codes (>MAX_TCC_SEND_PACKET bytes) are split with `LOAD_BEGIN` / `LOAD_MORE` / `LOAD_END` packets.
- A Pronto-format code with >2 segments uses `TxRepeat` to calculate a time-equivalent repeat delay via `TCC_UNIT_FROM_PRONTO`.

### Pronto Format Support

```
enum PRONTO_SOURCES {
    PRONTO_SOURCE_RAW_OSCILLATED   = 0x0000,
    PRONTO_SOURCE_RAW_UNMODULATED  = 0x0100,
    PRONTO_SOURCE_RC5              = 0x5000,
    PRONTO_SOURCE_RC6              = 0x6000,
    PRONTO_SOURCE_RC6A             = 0x6001,
    PRONTO_SOURCE_VARIABLE_LENGTH  = 0x7000,
    PRONTO_SOURCE_NEC              = 0x9000,
    PRONTO_SOURCE_NEC1A/B/C        = 0x900A/B/C,
    ...
};
```

The conversion macro `TCC_FREQUENCY_FROM_PRONTO(freq) = htons(freq)` maps Pronto frequency words to the TCC register format.

---

## 13. Device Ping / Init Queue Management

Two cooperative queues manage device initialization:

### `EnumDevQueue` (initialization queue)

Called periodically (from the broadcast timer path). Enumerates devices with `DevicePresent == FALSE`:

1. Removes devices that have exceeded `MaxInitWaitCycles` retries (resets their `InitCycle` to 0 so they start over).
2. For devices that are ready for the next step, sends `FUNCTION_CODE_LINK_STATE` (NORMAL_READY_MODE) or `FUNCTION_CODE_VERSION` request.
3. Tracks `DevinitQueueDepth` (count of not-yet-initialized devices) on the MCU object.
4. The `EnumPingQueue` function runs only when `DevinitQueueDepth == 0`.

### `EnumPingQueue` (ping queue)

When all devices are initialized, periodically pings each to verify continued presence:

1. Controlled by `XML_PANJA_PINGDEVICES` boolean property on MCU tree.
2. `XML_PANJA_PINGRETRIES` – number of missed pings before device is declared absent.
3. `XML_PANJA_PINGCYCLE` – per-device counter tracking current ping cycle.
4. `XML_PANJA_MAXINITWAITCYCLES` – threshold for evicting from ping queue.
5. On failure (no response to `FUNCTION_CODE_VERSION`): calls `SetDevicePresentState(FALSE)`.

---

## 14. Hold-Notify Mechanism (Button Hold Detection)

The driver implements software hold-detection because the Panja hardware only reports press and release, not hold duration.

### CHoldNotifyObject

```cpp
class CHoldNotifyObject {
    LARGE_INTEGER m_EndTime;    // absolute performance-counter time when hold fires
    WCHAR m_Mcu[13];            // hex MCU address (6 bytes * 2 chars + NUL)
    WCHAR m_Neuron[13];         // hex Neuron address for device
    int   m_GroupId;
    int   m_ButtonId;
    void (*m_Trigger)(IPremiseObject*, long GroupId, long ButtonId);
    CHoldNotifyObject* m_Next;
};
```

### Lifecycle

1. **Button Press** → Create `CHoldNotifyObject` with `m_EndTime = now + HoldDelay` and append to `m_HoldNotifyList`. Schedule `m_KeyHoldStateTimer` for the nearest deadline.
2. **Timer fires** (`KEYHOLDSTATE_TIMER_ID`) → Walk `m_HoldNotifyList`:
   - If `CheckTrigger` fires (current time ≥ `m_EndTime`): call `m_Trigger`, delete the object.
   - Otherwise: keep and record its time for next scheduling.
   - After the walk: reschedule timer for the next earliest deadline via `SetDeltaTimer`.
3. **Button Release** → Remove the corresponding `CHoldNotifyObject` from `m_HoldNotifyList` (if still present). Cancel or reschedule the timer.

### HoldDelay Units

- **SB1/SB2**: `HoldDelay` is in **tenths of seconds** (from `FUNCTION_MLC_BASIC_STATUS.HoldDelay`).
- **MLC**: `HoldDelay` is in **hundredths of seconds** (from `FUNCTION_MLC_BUTTON_SETTINGS.HoldDelay`).

The driver converts these to performance-counter units before computing `m_EndTime`.

### Hold Callback Functions

| Device | Callback |
|---|---|
| SB1 | `Sb1HoldTriggerCallback` |
| SB2/MLC (multiple buttons) | `MultipleButtonHoldTriggerCallback` |

These callbacks set the Premise `Hold` property to `TRUE` on the appropriate button child object.

---

## 15. Key Design Decisions and Constraints

### Threading and Synchronization

- The driver is strictly single-threaded (Premise event thread) but guards timer+network reentrancy with `m_AsyncLock` (`CRITICAL_SECTION`).
- `LockAsync()` is called at the top of `OnPropertyChanged` and `OnPremiseTimer` before any shared-state access.

### Packet Length Validation

`ValidPacketLength(PhastSimplePacket, expectedDataLen)` is called before every access to `FunctionData`:
```cpp
inline BOOL ValidPacketLength(const PHAST_SIMPLE_PACKET* p, BYTE expectedDataLen) {
    return p->Length < MAKE_PHAST_LENGTH(expectedDataLen);
}
```
If the length check fails the handler silently returns without updating state (defensive against corrupt MCU output).

### MAX_PACKET_LENGTH = 256

All Panja MCUs impose a hard 256-byte maximum on the entire IPX frame. The driver refuses to send any packet that would exceed this. IR codes longer than `MAX_TCC_SEND_PACKET` bytes are sent in multiple segments via the `LOAD_BEGIN` / `LOAD_MORE` / `LOAD_END` protocol.

### Network Protocol Quirks

- Big-endian (`ntohs`/`htons`) used for `PACKET_HEADER.Length`, `.SequenceNumber`, `.AckSequenceNumber` and `FUNCTION_VERSION.PhysicalType`, `DeviceType`.
- PHAST layer is **little-endian** for most multi-byte device function data.
- The `PACKET_HEADER.unknown` byte (offset 12) is undocumented and always sent as 0.
- `PACKET_MCU_PRESENT` carries a second 6-byte address field beyond the standard header that identifies the MCU's own IPX address (used as the `DestinationAddress` for the newly-created `CIpxPort`).

### Instance Port Allocation

Each MCU gets its own **client-side** IPX port in the range:
```
INSTANCE_PORT_START = 0x4070  (base)
INSTANCE_PORT_RANGE = 16       (max MCUs managed by one Landmark instance)
```
`FindFreePort()` scans existing `CIpxPort` objects to find the next unused port in this range. The well-known Panja port is `PANJA_PORT = 0x1111`.

> **Important:** These ports are **client-allocated** (one per MCU being managed), not a limit on the number of clients. A client connecting to a single MCU uses exactly one port (e.g. `0x4070`). Landmark happened to use `0x4C90` (also in range). panja-bridge uses `0x4070`.

### MCU Client Registration Model

`CLIENT_PRESENT` is a broadcast (`FF:FF:FF:FF:FF:FF`, no body, `seq=0`). Any Ethernet client sends it periodically to register with every MCU on the segment. The MCU responds with `MCU_PRESENT` unicast to the sender's MAC and begins sending `kLink` VERSION announcements unicast to that client.

**Multiple simultaneous clients are supported.** Evidence:
- `INSTANCE_PORT_RANGE = 16` implies the protocol was designed for at least 16 concurrent controller instances.
- AMX installations typically had multiple touch panels + NetLinx + Landmark all active simultaneously.
- `kLink` announcements are unicast per-client; two clients each receive their own independent copy.

**Registration lifecycle:**
- Client registers via `CLIENT_PRESENT` broadcast; MCU adds `(MAC, src_socket)` to its client table.
- Kept alive by periodic `CLIENT_PRESENT` (every 16 384 ms per spec; Landmark does ~1/s in practice).
- Entries expire when `CLIENT_PRESENT` stops arriving (TTL-based eviction assumed from protocol design).

**Coexistence (panja-bridge alongside Landmark):**
- Both can run simultaneously; each gets its own unicast `kLink` stream without interfering.
- Realistic MCU client table limit is ≥8 (single-client firmware would be unusable in any real installation). A limit of 1 is an extreme outlier.
- LRU-eviction risk: if the table is exactly full and the MCU uses strict LRU, Landmark's aggressive 1/s broadcasts would always win over panja-bridge's 16s interval. Unlikely in practice.
- **Verification:** run panja-bridge on VM while Landmark is up; if `MCU_PRESENT` arrives at the VM's MAC within a few seconds, the table has room and coexistence is confirmed.

**Migration strategy:**
- If coexistence is confirmed: run panja-bridge in shadow/read-only mode alongside Landmark; validate device enumeration and event delivery before cutting over.
- If not: shut down Landmark, start panja-bridge, confirm 80+ device announcements via `nc 127.0.0.1 4196`, then permanently migrate to HA.

### Device Present Guard

Most outbound property-change handlers check `DevicePresent` (except `Reset`). This prevents writes to devices that have been lost but whose Premise nodes still exist.

### Conditional Compilation

| Flag | Effect |
|---|---|
| `PING_DEVICES` | Enables the ping/keep-alive queue (`EnumPingQueue`) |
| `DELAYED_DISPLAY` | Enables 200 ms display coalescing timer for DMS/IMS |

Both are `#define`'d at the top of `PanjaDriver.h` for the production build.
