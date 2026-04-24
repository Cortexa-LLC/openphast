# Device Link State and Reset Mechanism

**Status:** Design complete 2026-04-24 — implementation pending (HomeControl-d9n)  
**Background:** Observed from Landmark Equipment tab green/yellow card status indicators

---

## What Green/Yellow Means

Each slot card in a Panja card cage reports a PHAST link state:

| Colour | PHAST state | Meaning |
|--------|-------------|---------|
| Green | `kNormalReadyMode (0x04)` | Card received `FUNCTION_LINK_STATE{kNormalReadyMode}` and is actively sending events |
| Yellow | Degraded / not linked | Card missed enumeration, timed out, or lost its NormalReady unicast |

A card in yellow state **stops sending events** until re-initialized.

---

## Slot Numbers vs PHAST Addresses

The "slot number" visible in the Landmark Equipment tab is a UI-only concept. The actual
PHAST address is always `(subnet, node)` — set by dip switches on the physical card.

- `Frame ID` (dip switch on the cage backplane) sets the cage base address
- `Slot position` within the frame contributes to the node ID offset
- The daemon addresses everything by `(subnet, node)` from the device registry — no slot concept needed

**When Landmark "swaps" a slot**, it changes the UI name mapping and forces a re-initialization
of the underlying `(subnet, node)` address. The wire-level operation is the reset sequence below.

---

## Reset Sequence

To reset a single card (yellow → green):

```
panja-bridge  →  card:  FUNCTION_LINK_STATE{kNotLinked}  [unicast, kSubnetNode + Node byte]
card          →  panja-bridge:  FUNCTION_VERSION announce
panja-bridge  →  card:  FUNCTION_LINK_STATE{kNormalReadyMode}  [unicast]
```

This is **identical** to the per-device step during startup enumeration. The existing
`HandleReceivedMessage()` VERSION handler already calls `SendLinkStateNormalReady(subnet, node)`
automatically — so the only new code needed is triggering the initial unicast kNotLinked.

### Wire format for unicast kNotLinked (reset trigger)

Same as all other device unicasts — see `docs/architecture/phast-device-commands.md`:

```
PacketHeader + PacketSendMessage + PhastLinkPacket(Type=kSubnetNode, Service=kRequestResponse, Subnet=subnet)
+ Node byte + PhastSimplePacket(Flags=0x01 management, FC=kLinkState=0x03)
+ FunctionLinkState(LinkState=kNotLinked=0x00, LinkTimer=0x14)
```

Note: `kNotLinked` management messages use `Flags=kManagement(0x01)` unlike application commands.

---

## Planned Implementation (HomeControl-d9n)

### C++ daemon (`src/panja/`)

```cpp
// DeviceEntry additions:
enum class DeviceLinkState : uint8_t { Unknown, NormalReady, Degraded };
DeviceLinkState link_state{DeviceLinkState::Unknown};
std::chrono::steady_clock::time_point last_event_at{};
std::chrono::steady_clock::time_point normal_ready_sent_at{};
```

- `HandleReceivedMessage()`: update `last_event_at` on any inbound application event
- `HandleReceivedMessage()` VERSION path: set `link_state = NormalReady` when `SendLinkStateNormalReady()` is sent
- `IpxPort::ResetDevice(subnet, node)`: send unicast `kNotLinked`; existing VERSION handler completes reset
- `IpxPort::Tick()`: auto-recovery — if `last_event_at > kDeviceTimeoutMs` (default 300 s) and `link_state == NormalReady`, call `ResetDevice()`

### HA Python (`ha_component/panja_bridge/`)

- `binary_sensor` per device — `device_class: connectivity` — online = NormalReady, offline = Degraded
- `button` entity or `panja_bridge.reset_device(subnet, node)` service call for manual reset
- Both grouped under the same HA device as the functional entity (light, switch, etc.)

---

## example Card Cage Layout

From Landmark Equipment tab screenshots (CF-1 = Exterior cage, Frame ID=0):

| Slot | Card type | PHAST type | Devices |
|------|-----------|-----------|---------|
| 2 | PHAST MCU | — | Main controller |
| 6 | IR Output Card | IROUT (8) | Kenwood 6 Disk CD changer |
| 7 | Contact Switch Card | IN7 (6) | Garage Door 1/2/3, Living Room Gas, Family Room Gas, Master Bed Gas, Garage Niles ×2 |
| 8 | Relay Card | RL8 (5) | Garage Door 1/2/3 (relays), Living Room/Family Room/Master Bed Gas valves, Garage Niles ×2 |
| 9 | Garage Relay Card | RL8/RL6 | Garage Niles |

CF-2 (Media cage, Frame ID=1):

| Slot | Card type | PHAST type | Devices |
|------|-----------|-----------|---------|
| 1 | IR Output Card | IROUT (8) | Optoma HD27 projector |

Family Room PHAST Television node (separate logical device):
- IR outputs: Family Room Television, Family Room DVD Player, Family Room Receiver
