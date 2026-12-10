# Panja PHAST Network Capture Guide

This guide documents the specific network captures needed to decode the PHAST protocol.
Device mapping is **complete** from Landmark screenshots — remaining captures are for
protocol payload decoding only (needed to implement bridge control commands).

---

## What We Already Know

From Landmark Network page screenshots (2026-04-17) and existing pcapng files:

- ✅ Every device named and mapped to subnet:node (in the overlay, not here)
- ✅ Card cage layout: RL8 relay assignments, IN7 inputs, IROUT targets
- ✅ SB1 fireplace-switch buttons identified and mapped to their nodes
- ✅ A/V processor identified by node; security panel reached over RS-232
- ✅ PACKET_HEADER and PHAST_SIMPLE_PACKET structure confirmed
- ✅ Initialization sequence: CLIENT_PRESENT → LINK → VERSION × N → LINK_STATE → HEARTBEAT
- ✅ All P1 control command payloads decoded (MLC, RL8, IMS, AS16) — bridge implemented
- ✅ FC=0x03 PHAST wrapper format confirmed: `[subnet][node] 00 [attr] 00 [flags] [msg_id] [data...]`
- ✅ kLink (PacketType 0x02) is the MCU→LM unsolicited event path for all device state changes

**Remaining gaps:** SB1 button event format; DMS menu encoding; device type 131 identity;
the unaccounted DMS keypad's room; optional captures (IN7, cold-start, AVP volume
calibration).

---

## Capture Setup

**Tool:** Wireshark (Windows, on the Landmark PC)  
**Filter:** `eth.type == 0x8137` (IPX only — filters out all other traffic)  
**Save as:** pcapng format  
**Naming convention:** `<Device>-<Action>.pcapng`

**Where to capture:** On the Landmark PC's network interface that connects to the Panja network.
MCU MAC: `00:60:9f:xx:xx:xx` — `00:60:9f` is the Panja/AMX OUI; read the
last three octets off your own MCU (they identify a specific unit, so no real
value belongs in this repo).

---

## Priority 1 — Must Have (bridge cannot control devices without these)

### 1.1 MLC Dim/Brighten ✅ COMPLETE

**File:** `Landmark/Captures/MLC-DimBrighten.pcapng`

**Decoded:**
- Level events arrive on **kLink path** (PacketType 0x02), FC=0x0b
- Level encoding: **plain byte 0–100** (not triac USHORT — LOWER/UPPER_TRIAC constants irrelevant)
- Event payload: `[level] [ramp_dir] [done_flag]` where done_flag=1 = ramp complete
- GoToLevel command: FC=0x03 wrapper, attr=0x05, flags=0x85, msg_id=0x06, data=`[level, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00]`
- **Bridge updated** — `HandleLinkMessage()` + `BuildPhastCommand()` implemented (HomeControl-kj7)

---

### 1.2 RL8 Relay Toggle ✅ COMPLETE

**File:** `Landmark/Captures/RL8-RelayToggle.pcapng`

**Decoded:**
- SetRelays command: FC=0x03 wrapper, attr=0x05, flags=0x85, msg_id=0x01, data=`[bitmask]`
- Bitmask: bit 0 = relay 1, bit 1 = relay 2, … bit 7 = relay 8; 1=ON, 0=OFF
- Full 8-relay bitmask per command (not individual relay addressing)
- **Bridge updated** — `BuildPhastCommand()` encodes RL8 commands correctly (HomeControl-kj7)

---

### 1.3 IMS Keypad Button Press ✅ COMPLETE

**File:** `Landmark/Captures/IMS-ButtonPresses.pcapng`

**Decoded:**
- Button events arrive on **kLink path** (PacketType 0x02), FC=0x0a
- Payload: `[bitmask] [led_level] [last_btn_index]` — bitmask bit N-1 = button N, 1=pressed
- Press and release are separate events (bitmask set vs. cleared)
- **Bridge updated** — `HandleLinkMessage()` decodes IMS kKeyState events (HomeControl-kj7)

---

### 1.4 AS16 Source Change ✅ COMPLETE

**File:** `Landmark/Captures/AS16-SourceChange.pcapng`

**Decoded:**
- SwitchInput command: FC=0x03 wrapper, attr=0x06, flags=0xc5, msg_id=0x01, data=`[out_channel, in_channel]`
- Channels are 1-indexed; channel 0 = all zones
- **Bridge updated** — `BuildPhastCommand()` encodes AS16 commands correctly (HomeControl-kj7)

---

## Priority 2 — Important (needed for complete entity set)

### 2.1 DMS Keypad Button Press + Menu Navigation ⬜ NEEDED

**Purpose:** Confirm DMS button event format and decode menu/page state (FC=0x12).

**Setup:**
1. Start capture
2. Press a button on a DMS keypad (the LCD kind)
3. Navigate one menu level (e.g. MUSIC → source list)
4. Stop capture

**DMS keypads:** look up the subnet and node of yours in the overlay's
`device_cache.json` (`type_code` `PLK-DMS`); the capture filters below take
them as `<subnet>` and `<node>`.

**What we need:**
- FC=0x0a button press/release payload — firmware spec says Response 10 Key Pressed: Keys[1]
  bitmask (bit 0 = button 1). Confirm this matches IMS format.
- FC=0x12 menu state payload — previously saw `00 34 20 08` from one DMS keypad; need more examples
  to understand encoding (page index? menu depth?)
- FC=0x07 `SEND_DISPLAY` packets (Landmark updating the LCD)

**File:** `Landmark/Captures/DMS-MenuNav.pcapng`

---

### 2.2 SB1 Fireplace Button Press ⬜ NEEDED

**Purpose:** Confirm SB1 (type 16) button event format and payload on the kLink path.

**Setup:**
1. Start capture
2. Press one fireplace wall button
3. Stop capture

**SB1 nodes:** the overlay's `device_cache.json` lists them (`type_code`
`PLK-SB1`).

**What we need:**
- Does the SB1 emit a kLink button event (like IMS) or does it directly trigger a relay command?
- Function code and bitmask structure if it does emit an event

**File:** `Landmark/Captures/SB1-FireplaceButton.pcapng`

---

### 2.3 Proceed AVP Volume Calibration

**Purpose:** Map volume byte [5] in FC=0x1f payload to actual dB level.

**Setup:**
1. Note the current volume shown on the Proceed AVP front panel display
2. Start capture
3. Turn volume knob up 5 steps — note the new dB reading on the display
4. Turn it back down 5 steps
5. Stop capture

**Device:** the A/V processor, at the subnet and node the overlay lists for it

**What we need:**
- FC=0x1f 18-byte payload at known dB levels
- Byte [5] correlated with the front panel dB reading
- Mute on/off transition to identify the mute flag

**Known:** Byte [5] range observed: `0x1c`–`0x65` (28–101). Likely -60 to +1 dB in 0.5 dB steps.

**File:** `Landmark/Captures/ProceedAVP-VolCalibration.pcapng`

---

## Priority 3 — Investigation

### 3.1 Unknown Device Type 131 ⬜ NEEDED

**Purpose:** Identify this device — listed in the device map as type 131
(`kEnerzoneThermosta`), but the physical device is unconfirmed. The overlay's
device cache holds the subnet and node it answers on.

**Measured 2026-12-10** (24-hour capture, 1363129 packets, zero drops): a
type-131 device announced 338 times at a 217.1s median gap, which is the
population cadence exactly (217.1s across all announcing devices). So this is
live, healthy, participating hardware rather than a stale project entry -- the
question is what it is, not whether it is there. Its device type byte sits at
offset 28 of the 41-byte announcement, the same field that identifies every
other device.

**Action:** Physically locate the unidentified device in the home, or look it up
in Landmark. If it is an Enerzone thermostat, evaluate whether a HA climate
entity is worthwhile. Note the enum is spelled `kEnerzoneThermosta` (truncated)
and carries `// Do not support`; neither the spelling nor the product has been
confirmed against a vendor source, so treat the label as a guess that happens
to be in code.

**File:** `Landmark/Captures/Unknown-Type131.pcapng` (only if capture is needed for decode)

---

### 3.2 Unaccounted DMS Keypad ⬜ NEEDED

**Purpose:** Identify a DMS keypad that shows up in the wire data but not in the project
screenshots: its neuron ID is known, its node is not.
The overlay's `neuron_ids.json` holds both for the keypads already identified.

**Action:** In Landmark, search for a device with that NeuronID, or look for any LCD keypad
in the home not accounted for by the keypads the overlay already lists.

---

## Priority 4 — Nice to Have

### 4.1 IN7 Contact Closure Event

**Purpose:** Confirm IN7 (type 6) input event format.

**Device:** an IN7 contact card, at the subnet and node the overlay lists for
it. Its inputs are named in the card's `contacts` list.

**Setup:** Trigger one monitored contact, open and closed, while capturing.

**File:** `Landmark/Captures/IN7-ContactTest.pcapng`

---

### 4.2 Cold-Start / Full Initialization

**Purpose:** Capture a fresh init with the corrected device list (we now know names).

**Setup:**
1. Start capture
2. Restart Landmark (or disconnect/reconnect network cable)
3. Wait for all devices to go green
4. Stop capture

**File:** `Landmark/Captures/ColdStart-FullInit.pcapng`

---

## Capture Checklist

| # | Capture | Purpose | Priority | Status |
|---|---------|---------|----------|--------|
| 1.1 | MLC Dim/Brighten | GOTO_LEVEL payload | P1 | ✅ decoded — bridge updated |
| 1.2 | RL8 Relay Toggle (fireplace) | SET_RELAY payload | P1 | ✅ decoded — bridge updated |
| 1.3 | IMS Button Press (buttons 1,2,3) | Button event format | P1 | ✅ decoded — bridge updated |
| 1.4 | AS16 Source Change | INPUT_MATRIX decode | P1 | ✅ decoded — bridge updated |
| 2.1 | DMS Button + Menu Nav | DMS button + FC=0x12 menu | P2 | ⬜ needed |
| 2.2 | SB1 Fireplace Button Press | SB1 kLink event format | P2 | ⬜ needed |
| 2.3 | Proceed AVP Volume (known dB) | Volume byte calibration | P2 | ⬜ deferred |
| 3.1 | Unknown type 131 | Physical identification | P3 | ⬜ needed (human) |
| 3.2 | Unaccounted DMS keypad | Physical identification | P3 | ⬜ needed (human) |
| 4.1 | IN7 contact open/close | IN7 event format | P4 | ⬜ needed |
| 4.2 | Cold-start full init | Verify device list | P4 | ⬜ needed |

---

## Already Captured / Already Known

| Source | What it gave us |
|--------|----------------|
| `Devices.pcapng` | Full device map — a NeuronID and subnet:node address for every device |
| `IPX Capture.pcapng` | Init sequence confirmed, PACKET_HEADER structure verified |
| `IPX with Proceed.pcapng` | Proceed AVP and Apex Panel activity identified |
| `Proceed AVP Capture.pcapng` | Volume byte [5] range 0x1c–0x65 |
| Landmark Network screenshots (2026-04-17) | Every device name and room assignment |
| Landmark Card Cage screenshots (2026-04-17) | RL8 relay labels, IN7 inputs, IROUT IR targets |
| `MLC-DimBrighten.pcapng` | Level 0-100 decimal confirmed; kLink event path; GoToLevel FC=0x03 payload |
| `RL8-RelayToggle.pcapng` | Full 8-relay bitmask; FC=0x03 wrapper bytes confirmed |
| `IMS-ButtonPresses.pcapng` | kLink button bitmask format; FC=0x0a press/release events |
| `AS16-SourceChange.pcapng` | SwitchInput FC=0x03 payload; zone/source 1-indexed byte encoding |

---

## File Naming and Storage

Save new captures to: `Landmark/Captures/<Device>-<Action>.pcapng`

```
Landmark/Captures/MLC-DimBrighten.pcapng
Landmark/Captures/RL8-RelayToggle.pcapng
Landmark/Captures/IMS-ButtonPress.pcapng
Landmark/Captures/AS16-SourceChange.pcapng
Landmark/Captures/DMS-MenuNav.pcapng
Landmark/Captures/SB1-FireplaceButton.pcapng
Landmark/Captures/ProceedAVP-VolCalibration.pcapng
Landmark/Captures/IN7-ContactTest.pcapng
Landmark/Captures/ColdStart-FullInit.pcapng
```
