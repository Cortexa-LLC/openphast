# PHAST Device Command Wire Format

**Status:** Confirmed and implemented 2026-04-24  
**Sources:** `docs/panja/mlc 1.md` (1999 capture), `premise/panja/PanjaDriver.cpp::SendFunctionPacket`, `reference/panja/PacketFormat`

---

## Correct Wire Layout (client → MCU device command)

```
PacketHeader        (14 bytes)
PacketSendMessage   (3 bytes)
PhastLinkPacket     (3 bytes)
Node byte           (1 byte)   ← required for all device unicasts
PhastSimplePacket   (5 bytes)
Device payload      (N bytes)  ← function struct bytes verbatim
```

Total minimum: 26 bytes + payload.

### Field values

| Layer | Field | Value | Notes |
|-------|-------|-------|-------|
| PacketHeader | PacketType | `0x02` (kLink) | |
| PacketHeader | OriginAddress | host MAC | |
| PacketSendMessage | Priority | `0x05` | kDefaultPriority |
| PacketSendMessage | MessageLength | `(PSM−1) + 3 + 1 + 5 + N` | Counts from MessageLength byte through end |
| PacketSendMessage | Domain | `0x1e` | kPhastDomain |
| PhastLinkPacket | Type | `0x01` (kSubnetNode) | Unicast — Node byte follows |
| PhastLinkPacket | Service | `0x03` (kRequestResponse) | |
| PhastLinkPacket | Subnet | `msg.subnet` | **Actual device subnet — NOT device_type** |
| Node byte | — | `msg.node_id` | Immediately after PhastLinkPacket |
| PhastSimplePacket | Flags | `0x00` | **Application message — NOT management (0x01)** |
| PhastSimplePacket | Length | `5 + N` | |
| PhastSimplePacket | FunctionCode | `msg.function` | **Direct device FC — NOT 0x03 wrapper** |
| Payload | — | device function bytes | e.g. `FunctionMlcGotoLevel` struct |

---

## MLC Function Codes (confirmed from `mlc 1.md` capture + `PLL-MLC_firm.md`)

| FC | Name | Direction | Payload |
|----|------|-----------|---------|
| `0x01` | kGetStatus | client→device | `[IncludeConfiguration=1]` (1 byte) |
| `0x06` | kGotoLevel | client→device | `[Level, EnableFeedback=1, DefaultRamp=1, RampSec(2LE), RampMs(2LE)]` (7 bytes) |
| `0x0a` | kRampCompleted | device→client event | — |
| `0x0b` | kBasicStatus / kAttachedButtonEvent | device→client event | `data[0]` = brightness 0–100 |

`EnableFeedback=1` in GotoLevel causes the MCU to emit a `kBasicStatus` (0x0b) event when
the target level is reached, updating HA state without polling.

---

## Bugs Fixed (2026-04-24)

The original `SendCommand` in `src/panja/ipx_port.cpp` had 6 bugs that prevented
any device command from reaching the target hardware:

| Bug | Was | Fixed to |
|-----|-----|----------|
| PhastLinkPacket.Type | `0` (broadcast) | `kSubnetNode (0x01)` |
| PhastLinkPacket.Subnet | `msg.device_type` (35 for MLC!) | `msg.subnet` |
| Node byte | **missing entirely** | `pkt[node_offset] = msg.node_id` |
| PhastLinkPacket.Service | `kUnacknowledged (0x01)` | `kRequestResponse (0x03)` |
| PhastSimplePacket.Flags | `kManagement (0x01)` | `0x00` |
| PhastSimplePacket.FunctionCode | `0x03` (wrong FC=0x03 wrapper) | `msg.function` directly |

`BuildPhastCommand()` (the FC=0x03 wrapper builder) was removed entirely — that format
does not exist in the Panja PHAST protocol.

---

## Python HA Component

`ha_component/panja_bridge/light.py` and `switch.py` also had matching bugs fixed:

| Bug | Was | Fixed to |
|-----|-----|----------|
| `_handle_event` dict key | `"function_code"` | `"function"` |
| GotoLevel payload | `[level]` (1 byte) | 7-byte `FunctionMlcGotoLevel` struct |
| GetStatus payload | `[]` (empty) | `[0x01]` (IncludeConfiguration=1) |

---

## Per-Device Link State Reset

See `docs/architecture/device-link-state.md` for the card status and reset mechanism.
