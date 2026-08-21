"""Constants for the Panja Bridge integration."""

DOMAIN = "panja_bridge"
MANUFACTURER = "AMX/Panja"

DEFAULT_HOST = "panja-bridge"  # Docker Compose service name; use localhost for bare-metal
DEFAULT_PORT = 4196
RECONNECT_INTERVAL_MIN = 2   # seconds
RECONNECT_INTERVAL_MAX = 60  # seconds

# Protocol message types (wire "type" field values)
MSG_TYPE_EVENT = "event"
MSG_TYPE_COMMAND = "command"
MSG_TYPE_SUBSCRIBE = "subscribe"
MSG_TYPE_ACK = "ack"
MSG_TYPE_ANNOUNCE = "announce"

# Device type wire values — these are the kWireDeviceType byte values that the
# panja-bridge daemon reports in announce/event JSON ("device_type" field).
# They match kWireDeviceType constants in src/panja/device_types.h.
# Confirmed against real example hardware VERSION packets (2026-04-23).
DEVICE_TYPE_IMS  = 3    # IMS keypad (kWireDeviceType::kIMS)
DEVICE_TYPE_RL8  = 5    # RL8 relay box (kWireDeviceType::kRL8)
DEVICE_TYPE_IN7  = 6    # IN7 7-contact binary input module (kWireDeviceType::kIN7)
DEVICE_TYPE_AS16 = 2    # 16-zone audio switcher (kWireDeviceType::kAS16)
DEVICE_TYPE_DMS  = 20   # DMS keypad with display (kWireDeviceType::kDMS)
DEVICE_TYPE_AS8  = 23   # 8-zone audio switcher (kWireDeviceType::kAS8)
DEVICE_TYPE_RL6  = 27   # 6-relay module (kWireDeviceType::kRL6)
DEVICE_TYPE_MLC  = 35   # MLC dimmer/switch (kWireDeviceType::kMLC)
DEVICE_TYPE_APEX6100 = 122  # Apex Destiny 6100 security panel (kWireDeviceType::kApex6100Panel)
DEVICE_TYPE_IROUT = 8   # IROUT 8-channel IR output card (PHAST_DEVICE_TYPE_IROUT)
DEVICE_TYPE_TCC   = 24  # TCC IR transmitter module (PHAST_DEVICE_TYPE_TCC)

# Human-readable model names keyed by device_type wire value
DEVICE_MODEL_NAMES: dict[int, str] = {
    DEVICE_TYPE_IMS:      "IMS",
    DEVICE_TYPE_RL8:      "RL8",
    DEVICE_TYPE_IN7:      "IN7",
    DEVICE_TYPE_AS16:     "AS16",
    DEVICE_TYPE_DMS:      "DMS",
    DEVICE_TYPE_AS8:      "AS8",
    DEVICE_TYPE_RL6:      "RL6",
    DEVICE_TYPE_MLC:      "MLC",
    DEVICE_TYPE_APEX6100: "Apex Destiny 6100",
    DEVICE_TYPE_IROUT:    "IROUT",
    DEVICE_TYPE_TCC:      "TCC",
}

# Relay device types → switch entities
RELAY_DEVICE_TYPES = frozenset({DEVICE_TYPE_RL6, DEVICE_TYPE_RL8})

# Keypad device types → event entities
KEYPAD_DEVICE_TYPES = frozenset({DEVICE_TYPE_IMS, DEVICE_TYPE_DMS})

# Audio switcher/amplifier device types → media_player entities
AUDIO_SWITCHER_DEVICE_TYPES = frozenset({DEVICE_TYPE_AS8, DEVICE_TYPE_AS16})

# MLC dimmer device types → light entities
MLC_DEVICE_TYPES = frozenset({DEVICE_TYPE_MLC})

# Apex Destiny 6100 security panel → binary_sensor entities
APEX6100_DEVICE_TYPES = frozenset({DEVICE_TYPE_APEX6100})

# ---------------------------------------------------------------------------
# IN7 7-contact binary input module constants
# ---------------------------------------------------------------------------
IN7_DEVICE_TYPES = frozenset({DEVICE_TYPE_IN7})
IN7_FUNCTION_CONTACT_STATE = 0x02  # kContactState — unsolicited bitmask event.

# IN7_CONTACT_MAP and IN7_NUM_CONTACTS were removed — contact names are now
# loaded at runtime from the device cache (example_device_cache.json) via
# device_names.lookup_contacts(subnet, node).  See binary_sensor.py.

# Apex 6100 function codes (FunctionCodeApex6100 in device_types.h)
APEX6100_FUNCTION_SERIAL_DATA  = 0x04  # kSerialData  — MCU→Host RS-232 ASCII passthrough
APEX6100_FUNCTION_SERIAL_WRITE = 0x01  # kSerialWrite — Host→MCU RS-232 keypad command

# Apex 6100 system-status MT codes (Contact ID arm/disarm events).
# Zone events use MT "2B" (fault) and "2C" (restore) — handled by binary_sensor.
# Values observed from APEX Capture.pcapng; frozensets allow future expansion.
APEX6100_MT_DISARMED    = frozenset({"16"})  # Open/Disarm  (pcap frame 2454)
APEX6100_MT_ARMED_AWAY  = frozenset({"18"})  # Arm to Away  (pcap frame 2337)
APEX6100_MT_ARMED_HOME  = frozenset({"19"})  # Arm to Home  (pcap frame 2342)
APEX6100_MT_ARMED_NIGHT = frozenset({"1D"})  # Arm to Night (AMX PhastLink manual)

# Apex 6100 keypad command ASCII characters (sent via APEX6100_FUNCTION_SERIAL_WRITE)
APEX6100_KEY_ARM  = ord("A")  # Arm to Away
APEX6100_KEY_HOME = ord("H")  # Arm to Home/Stay
APEX6100_KEY_NIGHT = ord("N") # Arm to Night (if supported)

# Apex 6100 zone map: zone number (1-based) → (display_name, HA device_class)
# device_class values from homeassistant.components.binary_sensor:
#   "motion", "door", "window", "heat", "sound" (glass break)
# This bundled map describes a fictional example installation.  Real sites
# provide their own map via apex_zones.json in the project overlay
# (see device_names.lookup_apex_zones and the PANJA_PROJECT_DIR docs).
APEX6100_ZONE_MAP: dict[int, tuple[str, str]] = {
    # Heat/smoke
    1:  ("HeatDetectors",       "heat"),
    # Glass break (device_class "sound" approximates glass break)
    2:  ("GlassBreak1",         "sound"),
    # Motion
    3:  ("MainHallMotion",      "motion"),
    4:  ("GarageMotion",        "motion"),
    # Doors
    5:  ("FrontDoor",           "door"),
    6:  ("KitchenPatioDoor",    "door"),
    # Windows
    7:  ("KitchenWindows",      "window"),
    8:  ("LivingRoomWindows",   "window"),
}

# RL6/RL8 function codes (FunctionCodeRL in device_types.h)
RL_FUNCTION_SET_STATE = 0x01
RL_FUNCTION_GET_STATE = 0x02

# Relay on/off data values
RELAY_STATE_OFF = 0
RELAY_STATE_ON = 1

# IMS/DMS keypad function codes
KEYPAD_FUNCTION_GET_KEY_STATE = 0x02

# Keypad key state event data[0] values
KEY_STATE_RELEASE = 0
KEY_STATE_PRESS = 1
KEY_STATE_HOLD = 2

# IMS/DMS display function codes
FUNCTION_CODE_DMS_DISPLAY_INFORMATION = 0x06  # Send text to LCD display
FUNCTION_CODE_DMS_FILL_SCREEN = 0x09          # Clear screen (payload [0x00])

# TCC IR transmitter function codes (PHAST_DEVICE_TYPE_TCC = 24)
# See docs/panja/PMB-TCC_firm.md and premise/panja/PanjaDriver.h
FUNCTION_CODE_TCC_EMIT_RESIDENT = 0x05  # EMIT_RESIDENT: fire stored IR code slot
#   Payload: [target_ir_code, 0] — 0 = emit as stored (single-shot)

# IROUT 8-channel IR output card function codes (PHAST_DEVICE_TYPE_IROUT = 8)
# See docs/panja/PLC-IROUT_firm.md and premise/panja/PanjaDriver.h
FUNCTION_CODE_IROUT_PULSE_CODE = 0x01  # PULSE_CODE: transmit IR code on output
#   Payload: [output_byte] — bits 1-4 = port index, bit 0 = generator (0)

# IMS/DMS display payload constants
PHAST_DEVICE_DMS_MENULINECOUNT = 6
PHAST_DEVICE_IMS_MENULINECOUNT = 4
MAX_PACKET_LENGTH = 256

# DMS font bytes
DMS_FONT_SMALL = 0xDD
DMS_FONT_LARGE = 0xDE

# Justify bytes (shared IMS/DMS)
JUSTIFY_LEFT = 0xFA
JUSTIFY_RIGHT = 0xFD
JUSTIFY_CENTER = 0xFE

# IMS reverse/selected justify bytes
IMS_JUSTIFY_LEFT_REV = 0xFF
IMS_JUSTIFY_RIGHT_REV = 0xFB
IMS_JUSTIFY_CENTER_REV = 0xFC

# IMS keypad button IDs (1-based) and physical engraving labels.
# Layout (left-to-right, top-to-bottom, 3 columns):
#   [ Music   ] [ Menu Enter ] [ Up ↑   ]
#   [ Intercom] [    Off     ] [ Down ↓ ]
#   [              Bar                  ]
IMS_BUTTON_IDS: list[tuple[int, str, str]] = [
    (1, "Music",       "mdi:music"),
    (2, "Menu Enter",  "mdi:keyboard-return"),
    (3, "Up",          "mdi:chevron-up"),
    (4, "Intercom",    "mdi:intercom"),
    (5, "Off",         "mdi:power"),
    (6, "Down",        "mdi:chevron-down"),
    (7, "Bar",         "mdi:gesture-tap"),
]

# DMS keypad button IDs (1-based).  The DMS has no physical engravings —
# buttons select the corresponding LCD menu line.  Labels match the default
# Kitchen KP display configuration from Landmark; other DMS keypads share
# the same button IDs, labels vary by programmed menu content.
# Layout (6 line-select buttons + Bar):
#   [ Line 1 ] [ Line 2 ] [ Line 3 ]
#   [ Line 4 ] [ Line 5 ] [ Line 6 ]
#   [              Bar              ]
DMS_BUTTON_IDS: list[tuple[int, str, str]] = [
    (1, "Line 1",  "mdi:numeric-1-box-outline"),
    (2, "Line 2",  "mdi:numeric-2-box-outline"),
    (3, "Line 3",  "mdi:numeric-3-box-outline"),
    (4, "Line 4",  "mdi:numeric-4-box-outline"),
    (5, "Line 5",  "mdi:numeric-5-box-outline"),
    (6, "Line 6",  "mdi:numeric-6-box-outline"),
    (7, "Bar",     "mdi:gesture-tap"),
]

# Keep LANDMARK_BUTTON_IDS as an alias for backward-compat
LANDMARK_BUTTON_IDS = IMS_BUTTON_IDS

# AS8/AS16/AMP8 function codes (FunctionCodeAS in device_types.h)
AS_FUNCTION_GET_SETTINGS = 0x01
AS_FUNCTION_SETTINGS = 0x02       # Status response from device
AS_FUNCTION_SWITCH_CHANNEL = 0x03
AS_FUNCTION_SET_VOLUME = 0x04
AS_FUNCTION_SET_CHANNEL_FUNCTION = 0x05
AS_FUNCTION_RAMP_VOLUME = 0x06
AS_FUNCTION_SET_ALL_VOLUMES = 0x07
AS_FUNCTION_SWITCH_ALL_CHANNELS = 0x08
AS_FUNCTION_SET_BALANCE  = 0x09  # Set zone balance: 0..100, 50 = centre
AS_FUNCTION_SET_BASS     = 0x0a  # Set zone bass: 0..100, 50 = flat
AS_FUNCTION_SET_TREBLE   = 0x0b  # Set zone treble: 0..100, 50 = flat
AS_FUNCTION_SET_LOUDNESS = 0x0c  # Enable/disable loudness compensation: 0/1
AS_FUNCTION_SET_MUTE     = 0x0d  # Set zone mute level: 0 = unmuted, >0 = muted

# AS_FUNCTION_SETTINGS data offsets (FunctionAsSettings struct, 12 bytes):
#   [0] OutputChannel   — zone number (1-based)
#   [1] InputChannel[0] — left input (= source index)
#   [2] InputChannel[1] — right input (same as left for stereo zones)
#   [3] Volume          — 0..100
#   [4] Balance         — 0..100, 50 = centre
#   [5] ChannelVolume[0]— left channel volume
#   [6] ChannelVolume[1]— right channel volume
#   [7] Bass            — 0..100, 50 = flat
#   [8] Treble          — 0..100, 50 = flat
#   [9] Loudness        — 0 = off, 1 = on
#  [10] Mute[0]         — left mute (0 = unmuted, >0 = muted)
#  [11] Mute[1]         — right mute
AS_SETTINGS_IDX_ZONE    = 0
AS_SETTINGS_IDX_SOURCE  = 1
AS_SETTINGS_IDX_VOLUME  = 3
AS_SETTINGS_IDX_BALANCE = 4
AS_SETTINGS_IDX_BASS    = 7
AS_SETTINGS_IDX_TREBLE  = 8
AS_SETTINGS_IDX_LOUDNESS= 9
AS_SETTINGS_IDX_MUTE    = 10
AS_SETTINGS_MIN_LEN     = 12   # Minimum bytes in a valid SETTINGS payload

# MLC dimmer function codes (FunctionCodeMLC in device_types.h)
MLC_FUNCTION_GET_STATUS   = 0x01  # kGetStatus  — Request current status
MLC_FUNCTION_GOTO_LEVEL   = 0x06  # kGotoLevel  — Ramp to target brightness
MLC_FUNCTION_BASIC_STATUS = 0x0b  # kBasicStatus — Status response / level event from MCU

# Config entry keys
CONF_HOST = "host"
CONF_PORT = "port"
CONF_READONLY = "readonly"

# Config entry options key for persisted discovered devices
CONF_DISCOVERED_DEVICES = "discovered_devices"

# Platform names
PLATFORM_SWITCH = "switch"
PLATFORM_EVENT = "event"
PLATFORM_MEDIA_PLAYER = "media_player"
PLATFORM_LIGHT = "light"
PLATFORM_BINARY_SENSOR = "binary_sensor"
PLATFORM_BUTTON = "button"

# ---------------------------------------------------------------------------
# Link-state constants (mirror DeviceLinkState in device_registry.h)
# ---------------------------------------------------------------------------
LINK_STATE_UNKNOWN      = 0  # Not yet seen a VERSION announce
LINK_STATE_NORMAL_READY = 1  # Daemon sent FUNCTION_LINK_STATE{kNormalReadyMode}
LINK_STATE_DEGRADED     = 2  # No traffic for >300 s; reset in progress

# TCP command action for resetting a device link
ACTION_RESET_DEVICE = "reset_device"
