# Premise XDO File Analysis

**Source files analyzed:**
- `premise/panja/*.xdo` — Real home configuration (Woodinville property, 2003–2004)
- `premise/panja.gshaw/*.xdo` — GShaw reference implementation (later version, ~2005)
- `premise/panja/drop/panja.xml` — Premise SDK schema driver manifest
- `premise/panja/drop/PanjaDriver.{cpp,h}` — Drop version of driver (property-name macros)

---

## 1. Premise SDK Object Model

### 1.1 XML Schema Format

The `.xdo` format is a Premise Systems "Sys Schema" XML export (v2.0 Build 7957–9021). The root element is `<Object>` forming a tree that mirrors the Premise runtime object graph. There are two kinds of files:

- **Schema definitions** — declare classes, properties, methods, inheritance  
- **Instance exports** — capture live runtime state of a configured home

The key namespace paths:
- `sys://Schema/Panja/…` — PHAST device class definitions
- `sys://Schema/Modules/…` — User-defined modules (MenuDevice, InfraredInput, etc.)
- `sys://Schema/System/…` — Core Premise primitives (Object, Device, Script, etc.)
- `sys://Devices/Panja` — Runtime device tree root
- `sys://Home/…` — Runtime home room/zone hierarchy

### 1.2 Panja Class Hierarchy (from `panja.xml`)

```
Panja [subsystem, discovery]
└── MCU
    ├── UnknownDevice
    ├── UnknownCardDevice
    ├── AS   (Audio Switcher 16×16, AS16)
    ├── IMS  (Interactive Media System keypad display)
    ├── RL6  (6-channel relay box)
    ├── RL8  (8-channel relay box)
    ├── IRIN (IR input card)
    ├── IROUT(IR output card)
    ├── SER  (serial port card)
    ├── RF   (RF receiver)
    ├── SD10 (in-wall dimmer)
    ├── MLC  (swimmer/pool dimmer)
    ├── SW10 (in-wall switch)
    ├── SB1  (1-button keypad)
    ├── SB2  (2-button keypad)
    ├── MSP  (MSP keypad — gshaw version only)
    ├── MINIR(Mini IR — gshaw version only)
    ├── DMS  (display)
    ├── IN7  (contact input)
    ├── Amp8 (8-channel amplifier)
    ├── AMX  (AMX controller)
    ├── TCC  (Basic TV Manager / IR transmitter)
    └── Enerzone_Thermo (HVAC thermostat, gshaw version)
```

### 1.3 Device Class Properties (from `panja.xml`)

**DeviceBase** (all PHAST devices inherit this):
- `Subnet` (Number) — network subnet address
- `Node` (Number) — node address on subnet
- `NeuronID` (Text) — unique 6-byte Neuron chip ID (e.g. "010000000001")
- `HardwareVersion` (Text)
- `FirmwareVersion` (Text)
- `DeviceType` (Number) — PHAST device type code
- `DeviceName` (Text)
- `DevicePresent` (Boolean) — whether device is online
- `DeviceInitStart` (Number)

**CardBase** (card-slot devices):
- Inherits DeviceBase, adds `Frame` (Text), `Slot` (Text)

**IMS** (Interactive Media System keypad):
- Inherits: DeviceBase, BindingTarget, LineMenuDevice, Availability, AVDevice, Audio, AudioVideoOutput, TemperatureSensor
- `BackLightTimeout` (Number)
- `EnableLEDs` (Boolean)  
- `IrInPort` (Number) — IR input port routing
- `LEDLevel` (Percent)
- Children: `Led` objects

**SD10** (in-wall dimmer):
- Inherits: DeviceBase, BindingTarget, Light, BindingSource, Availability
- `Brightness` (Percent)
- `PowerState` (Boolean)
- `Trigger` (Boolean)
- `PresetDim` (Percent)
- `RampRate` (Number)
- `DimRate` (Number)
- `LEDLevel` (Percent)
- `LEDOffLevel` (Percent)
- `LEDOnLevel` (Percent)
- `ButtonAttached` (Boolean)

**SW10** (in-wall switch):
- Inherits: DeviceBase, BindingTarget, Switch, BindingSource, Availability
- `PowerState` (Boolean)
- `ButtonAttached` (Boolean)
- `Trigger` (Boolean)

**SB1** (1-button keypad):
- `Trigger` (Boolean)
- `LEDLevel` (Percent)
- `ButtonAttached` (Boolean)
- `LEDOffLevel` (Percent)
- `LEDOnLevel` (Percent)
- `ButtonState` (MultiValue)

**SB2** (2-button keypad):
- Same as SB1 but with Button1/Button2 children

**MLC** (swimmer/pool dimmer):
- Inherits: Light
- `Brightness` (Percent)
- `PowerState` (Boolean)
- `Trigger` (Boolean)

**RL6 / RL8** (relay boxes):
- Children: `RelayContact` objects, each with `PowerState` (Boolean), `Trigger` (Boolean)

**AS (Audio Switcher / AS16)**:
- Children: `AudioSwitcherInputBase`, `AudioSwitcherZoneBase`
- `AudioSwitcherInputBase`: InputID (Number), Source reference
- `MonoAudioSwitcherZone`: extends AudioSwitcherZoneBase, `ZoneID` (Number), `MuteVolume` (Percent)
- `StereoAudioSwitcherZone`: extends AudioSwitcherZoneBase + Sound, `RampVolume` (Boolean)

**IROUT** (IR output card):
- Children: `IrOutZone` objects, each with `ZoneID` (Number)

**IRIN** (IR input card):
- Children: `IrInZone` objects, each with `ZoneID` (Number)

**TCC** (Basic TV Manager):
- `Send` (Boolean), `ContinuousSend` (Boolean)
- `LEDFeedback` via TccLEDFeedback handler

**Button** (remote/virtual button):
- `Trigger` (Boolean), `ButtonState` (MultiValue)
- `AltButton` supertype: `Status` (Boolean), `ButtonState`
- `RemoteButton` supertype: `Trigger`, `ButtonState`

---

## 2. PanjaDriver.cpp Property-Change Dispatch Table

### 2.1 PropertyNameList

The 2-level dispatch table in `PanjaDriver.cpp`:

```
PropertyNameList[PropertyName] → DEVICE_PROPERTY_HANDLER[]
    DEVICE_PROPERTY_HANDLER[SchemaPath] → handler function
```

Each entry maps a **Premise property name** to an array of `(device_schema_path, handler_fn)` pairs. When any Premise object property changes, the driver:
1. Looks up the property name in `PropertyNameList`
2. Iterates matching handler entries, comparing the changed object's class path
3. Calls the handler function if the device type matches

### 2.2 Full Dispatch Table (drop version, resolved macros)

| Property Name | Device Classes | Purpose |
|---|---|---|
| `Brightness` | MLC, SD10 | Dimmer level → PHAST Set Dimmer Level |
| `PowerState` | MLC, SD10, SW10 | On/off → PHAST Set Switch / Dimmer Power |
| `Trigger` | MLC, SD10, SB1, Button | Momentary trigger → PHAST Trigger |
| `LEDLevel` | MLC, SD10, SB1, SB2 | LED brightness → PHAST Set LEDs |
| `MenuData` | IMS | Menu display data → PHAST display update |
| `State` | IMS | IMS state change handler |
| `PresetDim` | SD10 | Preset dim level → PHAST Set Preset |
| `Mute` | AS (AudioSwitcherZoneBase) | Mute zone audio |
| `Volume` | AS (MonoAudioSwitcherZone, StereoAudioSwitcherZone) | Volume → PHAST Set Volume |
| `Send` | TCC | IR send command |
| `ContinuousSend` | TCC | IR continuous-send command |
| `RampVolume` | AS (StereoAudioSwitcherZone) | Volume ramp on/off |
| `CurrentSource` | AS (AudioSwitcherZoneBase) | Audio source selection |
| `Balance` | AS (StereoAudioSwitcherZone) | Audio balance |
| `Bass` | AS (StereoAudioSwitcherZone) | Bass EQ |
| `Treble` | AS (StereoAudioSwitcherZone) | Treble EQ |
| `Loudness` | AS (StereoAudioSwitcherZone) | Loudness on/off |
| `ButtonAttached` | SD10, SW10, SB1, SB2 | Attach/detach local button from device |
| `LEDOffLevel` | SD10, SB1, SB2 | LED level when off |
| `LEDOnLevel` | SD10, SB1, SB2 | LED level when on |
| `RampRate` | SD10 | Dimmer ramp rate |
| `DimRate` | SD10 | Dimmer dim rate |
| `EnableLEDs` | IMS | Enable/disable IMS LEDs |
| `IrInPort` | IMS | Set IMS IR input port |
| `LEDFeedback` | TCC | LED feedback from IR device |
| `Init` | — | Driver initialization trigger |

### 2.3 Property Names in the gshaw Version

The gshaw version (`premise/panja.gshaw/PanjaDriver.cpp`) adds additional properties:

- `BackLightTimeout` — IMS backlight timeout
- `ActivityTimer` — RF receiver activity timer

---

## 3. Real Device Configurations (Woodinville Home)

### 3.1 NeuronID → Device Type Map (from `OnChangeAssociate.xdo`)

The VBScript in `OnChangeAssociate.xdo` initializes device associations by looking up devices by their Neuron ID:

| NeuronID | Device Type | Function |
|---|---|---|
| `010000000001` | AS (Audio Switcher 16×16) | 16-zone audio distribution |
| `010000000002` | IROUT (IR Output card) | IR blaster: receiver, VCR, DVD, TV, satellite, cable, CD, cassette |
| `010000000003` | IROUT (IR Output card) | Second IR blaster bank |
| `010000000004` | IRIN (IR Input card) | IR input: two ground-floor zones |
| `010000000005` | IRIN (IR Input card) | IR input: upstairs zones |
| `010000000006` | IRIN (IR Input card) | IR input: additional zones |
| `010000000007` | IRIN (IR Input card) | IR input: two upper-floor zones |
| `010000000008` | IRIN (IR Input card) | IR input: two further ground-floor zones |
| `010000000009` | IRIN (IR Input card) | IR input: upstairs areas |
| `01000000000A` | IRIN (IR Input card) | IR input: additional |
| `01000000000B` | IRIN (IR Input card) | IR input: additional |
| `01000000000C` | IRIN (IR Input card) | IR input: additional |
| `01000000000D` | Device with ButtonStateLimiter | button state limiting |
| `01000000000E` | Device with AutoButtonBinding | additional zone |
| `01000000000F` | Device with AutoButtonBinding | additional zone |

### 3.2 AS16 Audio Switcher Zone Map (NeuronID `010000000001`)

The 16-zone audio matrix was mapped as follows:

| Zone ID | Zone Name | Home Location |
|---|---|---|
| 1 | MasterBed | Master Bedroom media zone |
| 2 | MasterBath | Master Bath media zone |
| 3 | Kitchen | Kitchen media zone |
| 4 | Dining | Dining media zone |
| 5 | Living | Living room media zone |
| 6 | Library | Library media zone |
| 7 | EastBed | East Bedroom media zone |
| 8 | WestBed | West Bedroom media zone |
| 9 | ScrapbookWest | Scrapbook room west |
| 10 | ScrapbookEast | Scrapbook room east |
| 11 | Deck | Deck media zone |
| 12 | FishBath | Fish bath |
| 13 | Foyer | Foyer media zone |
| 14 | GarageHall | Garage hallway |
| 15 | Basement | Back basement |
| 16 | unused | — |

### 3.3 AS16 Audio Source Inputs

| Input ID | Source Name | Custom Device |
|---|---|---|
| 1 | CD | `Sony_CA9ES_CD` |
| 2 | Radio | `Rotel_RT940_Tuner` |
| 3 | DVD | `Sony_DVPS7000_DVD` |
| 4 | Layla24_1 | — (Layla24 multi-channel audio card) |
| 5 | Layla24_2 | — |
| 6 | Layla24_3 | — |
| 7 | Layla24_4 | — |

### 3.4 IROUT Zone Map (NeuronID `010000000002`)

| Zone ID | Zone Name | Linked Custom Device |
|---|---|---|
| 1 | Lexicon | — (AV receiver) |
| 2 | VCR | `Sony_SLV975HF_VCR` |
| 3 | DVD | `Sony_DVPS7000_DVD` |
| 4 | TV | — |
| 5 | SAT | — (satellite receiver) |
| 6 | Cable | — |
| 7 | CD | — |
| 8 | Cassette | — |

### 3.5 Kitchen Menu Tree (`KitchenMenuTree.xdo`)

The kitchen IMS keypad served as a display/navigation device with a rich menu hierarchy:

```
KitchenLocalRoot (MenuItemBuiltinRoot)
├── VolumeUp (ButtonItemJump)
├── Menu (MenuItem)
│   ├── Music (MenuItem)
│   │   ├── Radio (MenuItem)
│   │   │   ├── KPLU → SetRadioListStation
│   │   │   ├── KUOW → SetRadioListStation
│   │   │   ├── KING → SetRadioListStation
│   │   │   ├── KBCS → SetRadioListStation
│   │   │   └── Exit (MenuItemUp)
│   │   ├── DVD (MenuItem)
│   │   │   ├── Play → PlayStateDVDAudioSource
│   │   │   ├── Pause → PauseStateDVDAudioSource
│   │   │   ├── Stop → StopStateDVDAudioSource
│   │   │   ├── PrevTrack / NextTrack
│   │   │   └── Exit (MenuItemUp)
│   │   ├── CD (MenuItem)
│   │   │   ├── Play / Pause / Stop
│   │   │   ├── PrevTrack / NextTrack
│   │   │   └── Exit (MenuItemUp)
│   │   └── XM (satellite radio) (MenuItem)
│   ├── Lights (MenuItem)
│   │   ├── AllOn / AllOff
│   │   └── individual room controls
│   ├── Temperatures (MenuItem)
│   │   ├── CellarTemperature / CellarHumidity
│   │   ├── GarageThermostat / KitchenThermostat
│   │   ├── LivingThermostat / UpperHallThermostat
│   │   ├── MasterBathThermostat / WineShedThermostat
│   │   ├── WellhouseThermostat
│   │   ├── YardTemperature / YardHumidity
│   │   ├── YardRainSensor
│   │   └── Exit (MenuItemUp)
│   ├── EntertainState (MenuItem)
│   └── XM controls
```

**Key behaviors (from 120 VBScript handlers):**
- `VolumeUp`: calls `RelativeMediaZoneVolumeAdjust(this, 0.01)`
- Radio stations: call `SetRadioListStation Media.Content.RadioProvider.KPLU, this`
- DVD/CD controls: call `PlayStateDVDAudioSource`, `PauseStateDVDAudioSource`, etc.
- CD menu: dynamically initialized via `InitializeCDMenuItems(MenuItem)` on first access

### 3.6 Office IMS Keypad (`Office IMS Keypad.xdo`)

The office had an IMS keypad with a simpler menu:

```
Office Root Menu (MenuItemBuiltinRoot)
├── Date (MenuItemDateTime)
├── Time and Temp (MenuItemDateTime)
│   └── Temperature (BoundObjectClientLink → Temperature sensor)
├── Office (MenuItem)
│   └── Music (MenuItem)
```

Two `MenuTreeClientLink` entries suggest two display surfaces connected to this menu tree.

### 3.7 Kenwood CD Changer (`Kenwood.xdo`)

Single custom device entry:
- `KenwoodCDChanger` — device class "Kenwood 6-Disc CD Changer"
- Registered under `sys://Devices/CustomDevices`

### 3.8 IR Control Layout (`InfraredInput.xdo`)

Template `Phast_PLR_IR1` defines an IR receiver layout with IrButtonGroups:
- **AudioVideo group**: Power, Mute, Menu, VolumeDown, VolumeUp, ChannelDown, ChannelUp, NavigationUp/Down/Left/Right, Select, Exit, Guide, Info, Play, Pause, Stop, FF, Rew, SkipFwd, SkipBack
- **Phast group**: Power, Mute, Menu, VolumeDown, VolumeUp (local Panja device control)

---

## 4. VBScript Automation Logic

### 4.1 Device Initialization (`OnChangeAssociate.xdo`)

This mega-script runs on system startup (`sysEvent.newVal = true`) to wire everything together. Key patterns:

```vbscript
' NeuronID lookup → initialize device's named zones/inputs
for each DeviceObject in Devices.Panja.GetObjectsByPropertyValue("NeuronID", "<id>")
    for each Zone in DeviceObject.GetObjectsByType(Schema.Panja.IrOutZone.Path)
        select case Zone.ZoneID
            case "1": Zone.Name = "Lexicon"
            case "2": Zone.Name = "VCR"
                      set Devices.CustomDevices.Sony_SLV975HF_VCR.Transmitter = Zone
        end select
    next
next
```

```vbscript
' Associate home rooms to IRIN zones for IR pass-through
for each Zone in DeviceObject.GetObjectsByType(Schema.Panja.IrInZone.Path)
    select case Zone.ZoneID
        case "1": Zone.Name = "Dining"
                  set Home.House.MainFloor.Dining.DiningInfraredControl.AutoButtonBinding = Zone
        case "2": Zone.Name = "Kitchen"
                  set Home.House.MainFloor.Kitchen.KitchenInfraredControl.AutoButtonBinding = Zone
    end select
next
```

```vbscript
' Final pass: bind all remaining BindingSource devices to home objects by NeuronID
for each DeviceObject in Devices.Panja.GetObjectsByPropertyName("NeuronID")
    if (DeviceObject.NeuronID <> "") then
        for each HomeObject in Home.GetObjectsByPropertyValue("DeviceNeuronID", DeviceObject.NeuronID)
            if (HomeObject.BoundObject is nothing) then
                set HomeObject.BoundObject = DeviceObject
            end if
        next
    end if
next
```

### 4.2 General Automation Subroutines (`GeneralScriptSupport.xdo`)

Reusable VBScript subroutines for room-level actions (12 scripts total):

- **`TurnRoomOff(MenuItem)`**: calls `TurnRoomLightsOff` + `TurnOffMediaZoneSource`
- **`InitializeCDMenuItems(MenuItem)`**: dynamically builds CD control submenu (Play, Pause, Stop, PrevTrack, NextTrack) on first access
- **`CreateChildMenuCommand(Parent, Name, DisplayName, Property, Script)`**: factory for building menu items programmatically
- **Device NeuronID setup**: same AS16 and IROUT initialization as OnChangeAssociate (both files contain this)

### 4.3 InfraredInput Module (`InfraredInput.xdo`)

When `AutoButtonBinding` changes on an InfraredReceiver:
```vbscript
if (not (sysEvent.newVal is nothing)) then
    ' Match buttons at root level
    for each Button in this.GetObjectsByType(Schema.Modules.InfraredInput.Classes.IrButton.Path, false)
        Button.FindBinding sysEvent.newVal
    next
    ' Match buttons within groups
    for each ButtonGroup in this.GetObjectsByType(Schema.Modules.InfraredInput.Classes.IrButtonGroup.Path, false)
        ButtonGroup.FindBinding sysEvent.newVal
    next
end if
```

### 4.4 ExternalOnChange Module (`ExternalOnChange.xdo`)

Implements property mirroring/binding: when `BoundProperty` changes, creates a mirror property on the local object that stays in sync with the bound object's property. Used to surface external device state (e.g., temperature from a thermostat) into menu display items.

### 4.5 MenuDevice Module

The `MenuDevice.xdo` defines the menu system classes:

| Class | Inherits | Key Properties |
|---|---|---|
| `KeyMapping` | — | Active, Current, Font, Key, MenuMapping |
| `BaseMenuDevice` | — | Init, Key, KeyState, LocalActivity, MenuData, PropertyValueUpdate |
| `LineMenuDevice` | Product | BackgroundColors, FontColors, FontResolution, MenuLineCount |
| `GdiMenuDevice` | — | (graphical display variant) |
| `MenuItemBase` | — | base for all menu items |
| `MenuItem` | MenuItemBase | standard menu item with button action |
| `MenuItemUp` | MenuItem | navigates back up in menu tree |
| `ButtonItemJump` | MenuItem | jump action (e.g. volume control) |
| `MenuItemDateTime` | MenuItem | shows current date/time |
| `MenuItemBuiltinRoot` | MenuItem | root-level menu item |
| `MenuTree` | — | container for menu hierarchy |
| `MenuTreeClients` | — | list of display devices showing this menu |
| `MenuTreeClientLink` | — | link from menu tree to a display device |

---

## 5. Cross-Reference: Property Names ↔ HA Mapping

For the new Go daemon implementing state-to-HA mapping, the Premise property names are the canonical names used in the driver's dispatch table. When the daemon receives a property-change event, it uses these names:

| Premise Property | Panja Device | HA Entity Type | HA Attribute |
|---|---|---|---|
| `Brightness` | SD10, MLC | `light` | `brightness` (0–255) |
| `PowerState` | SD10, MLC, SW10 | `light`/`switch` | `state` (on/off) |
| `Trigger` | SD10, MLC, SB1, Button | `event` | button trigger |
| `ButtonState` | SB1, SB2, Button | `event` | button press/release |
| `LEDLevel` | SD10, SB1, SB2, MLC | `light` | LED brightness |
| `LEDOnLevel` | SD10, SB1, SB2 | config | LED level when on |
| `LEDOffLevel` | SD10, SB1, SB2 | config | LED level when off |
| `ButtonAttached` | SD10, SW10, SB1, SB2 | config | local button control |
| `PresetDim` | SD10 | `light` | preset dim level |
| `RampRate` | SD10 | config | dim ramp rate |
| `CurrentSource` | AS (zone) | `media_player` | source input |
| `Volume` | AS (zone) | `media_player` | `volume_level` |
| `Mute` | AS (zone) | `media_player` | `is_volume_muted` |
| `Balance` | AS (zone stereo) | `media_player` | balance |
| `Bass` | AS (zone stereo) | `media_player` | bass |
| `Treble` | AS (zone stereo) | `media_player` | treble |
| `Loudness` | AS (zone stereo) | `media_player` | loudness mode |
| `RampVolume` | AS (zone stereo) | config | volume ramp |
| `Send` | TCC | `remote` | send IR command |
| `ContinuousSend` | TCC | `remote` | repeat IR command |
| `MenuData` | IMS | — | display menu update |
| `State` | IMS | `sensor` | IMS device state |
| `EnableLEDs` | IMS | config | LED enable |
| `IrInPort` | IMS | config | IR input port |
| `BackLightTimeout` | IMS | config | backlight timeout |
| `PowerState` (RelayContact) | RL6, RL8 | `switch` | relay state |
| `Trigger` (RelayContact) | RL6, RL8 | `switch` | relay trigger |
| `DevicePresent` | all | availability | online/offline |
| `Temperature` | IMS, TCC | `sensor` | temperature |

---

## 6. Key Architectural Observations

1. **NeuronID is the canonical device identity**: All PHAST devices are uniquely identified by their 6-byte Neuron chip ID. The driver looks up devices by NeuronID to associate them with the Premise object model.

2. **Property dispatch is by (property-name, class-path) pair**: The daemon must know both the property name AND the device's schema class path to route correctly. Class path format: `sys://Schema/Panja/<DeviceType>`.

3. **The IMS keypad is a composite device**: It implements BindingTarget (for IR input), LineMenuDevice (for display), AVDevice + AudioVideoOutput (for AV zone selection), and TemperatureSensor — all in one device type.

4. **AS16 uses integer ZoneID and InputID**: The 16-zone audio matrix identifies zones and inputs by numeric ID (as strings, not integers). The driver must iterate child objects by type and compare ZoneID/InputID.

5. **The menu system is entirely VBScript-driven**: Menu items are Premise objects with VBScript `OnChangeButtonState` handlers. The IMS keypad sends `Key` property changes; the menu engine responds with `MenuData` property updates.

6. **IR control is bidirectional**: IRIN cards receive IR from room remotes (bound to `InfraredControl` objects). IROUT cards transmit IR to AV equipment (bound to custom device `Transmitter` properties).

7. **Two versions of the driver exist**: The `drop/` version is an older drop from the Panja SDK. The `panja.gshaw/` version is a later development version with additional device types (MSP, MINIR) and additional properties (`BackLightTimeout`, `ActivityTimer`).

8. **Device auto-binding**: The final section of `OnChangeAssociate.xdo` performs a generic pass: any home room object with a `DeviceNeuronID` property is automatically bound to the matching Panja device. This allows room objects to inherit device properties without explicit per-device scripting.

---

## 7. Files Analyzed

| File | Purpose |
|---|---|
| `premise/panja/drop/panja.xml` | Panja driver schema manifest — class hierarchy, property types |
| `premise/panja/drop/PanjaDriver.h` | C++ header — all XML_PANJA_*/XML_SYS_* macro definitions |
| `premise/panja/drop/PanjaDriver.cpp` | C++ driver — PropertyNameList dispatch table, handler arrays |
| `premise/panja/OnChangeAssociate.xdo` | VBScript — device initialization and NeuronID→name mapping |
| `premise/panja/GeneralScriptSupport.xdo` | VBScript — reusable automation subroutines |
| `premise/panja/KitchenMenuTree.xdo` | Runtime config — kitchen IMS keypad menu hierarchy (120 scripts) |
| `premise/panja/Office IMS Keypad.xdo` | Runtime config — office IMS keypad menu tree |
| `premise/panja/InfraredInput.xdo` | Module schema — IR receiver/button class definitions |
| `premise/panja/MenuDevice.xdo` | Module schema — menu system class definitions |
| `premise/panja/ExternalOnChange.xdo` | Module schema — property binding/mirroring |
| `premise/panja/Kenwood.xdo` | Runtime config — Kenwood 6-disc CD changer device entry |
| `premise/panja/ExampleMenu Tree.xdo` | Example reference menu tree |
| `premise/panja.gshaw/panja.xml` | GShaw panja.xml — newer schema with MSP, MINIR, additional properties |
| `premise/panja.gshaw/PanjaDriver.cpp` | GShaw driver — additional dispatch entries |
| `premise/panja.gshaw/InfraredInput.xdo` | GShaw IR module |
| `premise/panja.gshaw/MenuDevice.xdo` | GShaw menu module (expanded, 84 scripts) |
