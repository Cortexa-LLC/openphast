#pragma once

// ============================================================================
// panja/constants.h
// Protocol constants for the PHAST/Panja network protocol.
//
// Ported from premise/panja/PanjaDriver.h (original by Panja/Crestron).
// All values must match the wire protocol exactly.
// ============================================================================

#include <cstdint>

namespace panja {

// ---------------------------------------------------------------------------
// Network / Port constants
// ---------------------------------------------------------------------------

/// Destination IPX port for all MCU communication.
inline constexpr std::uint16_t PANJA_PORT            = 0x1111;

/// First local IPX port for per-MCU communication.
inline constexpr std::uint16_t INSTANCE_PORT_START   = 0x4070;

/// Maximum number of MCUs that can be communicated with simultaneously.
inline constexpr std::uint16_t INSTANCE_PORT_RANGE   = 16;

// ---------------------------------------------------------------------------
// Timer IDs
// ---------------------------------------------------------------------------
inline constexpr int BROADCAST_TIMER_ID         = 0;
inline constexpr int HEARTBEAT_TIMER_ID         = 1;
inline constexpr int RELAYAUTORESET_TIMER_ID    = 2;
inline constexpr int DELAYEDDISPLAYUPDATE_TIMER_ID = 3;
inline constexpr int KEYHOLDSTATE_TIMER_ID      = 4;

// ---------------------------------------------------------------------------
// Broadcast / addressing constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t BROADCAST_NODE   = 0;
inline constexpr std::uint8_t BROADCAST_SUBNET = 0;

// ---------------------------------------------------------------------------
// Packet priority defaults
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t DEFAULT_PRIORITY     = 5;
inline constexpr std::uint8_t DEFAULT_LOW_PRIORITY = 3;
inline constexpr std::uint8_t DEFAULT_UI_PRIORITY  = 7;

// ---------------------------------------------------------------------------
// Domain identifiers
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t PHAST_DOMAIN    = 1;
inline constexpr std::uint8_t ECHELON_DOMAIN  = 0;

// ---------------------------------------------------------------------------
// PHAST packet flag bits
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t PHAST_PACKET_FLAG_MANAGEMENT = 0x01;
inline constexpr std::uint8_t PHAST_PACKET_FLAG_RESPONSE   = 0x20;

// ---------------------------------------------------------------------------
// RF timer range constants (in seconds/units)
// ---------------------------------------------------------------------------
inline constexpr int MIN_RF_SCAN_TIMER      = 30;
inline constexpr int MAX_RF_SCAN_TIMER      = 60;
inline constexpr int MIN_RF_QUIET_TIMER     = 15;
inline constexpr int MAX_RF_QUIET_TIMER     = 30;
inline constexpr int MIN_RF_ACTIVITY_TIMER  = 80;
inline constexpr int MAX_RF_ACTIVITY_TIMER  = 255;
inline constexpr int MIN_RF_GARBAGE_TIMER   = 0;
inline constexpr int MAX_RF_GARBAGE_TIMER   = 1000;

// ---------------------------------------------------------------------------
// AMP8 / AS channel constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t AMP_CHANNEL_ALL = 0;
inline constexpr std::uint8_t AS_CHANNEL_ALL  = 0;
inline constexpr std::uint8_t AS_CHANNEL_OFF  = 0;

// ---------------------------------------------------------------------------
// Relay device relay counts
// ---------------------------------------------------------------------------
inline constexpr int RL6_RELAYS = 6;
inline constexpr int RL8_RELAYS = 8;

// ---------------------------------------------------------------------------
// IRIN input zone count
// ---------------------------------------------------------------------------
inline constexpr int IRIN_INPUTS = 3;

// ---------------------------------------------------------------------------
// DMS device capability constants
// ---------------------------------------------------------------------------
inline constexpr int PHAST_DEVICE_DMS_BACKGROUNDCOLORS = 1;
inline constexpr int PHAST_DEVICE_DMS_FONTCOLORS       = 1;
inline constexpr int PHAST_DEVICE_DMS_MENULINECOUNT    = 6;

// ---------------------------------------------------------------------------
// DMS bargraph constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t DMS_BARGRAPH_MODE        = 0;
inline constexpr std::uint8_t DMS_BARGRAPH_STATUS_DATA = 1;
inline constexpr std::uint8_t DMS_BARGRAPH_STATUS_ACK  = 3;
inline constexpr std::uint8_t DMS_DEFAULT_BARGRAPHID   = 1;

// ---------------------------------------------------------------------------
// Display format sentinel bytes (IMS/DMS)
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t DISPLAY_FORMAT_CENTER_REVERSE      = 0xfc;
inline constexpr std::uint8_t DISPLAY_FORMAT_RIGHT_JUSTIFY       = 0xfd;
inline constexpr std::uint8_t DISPLAY_FORMAT_CENTER_JUSTIFY      = 0xfe;
inline constexpr std::uint8_t DISPLAY_FORMAT_LEFT_JUSTIFY_REVERSE = 0xff;

// ---------------------------------------------------------------------------
// SYS keypad capability flags
// ---------------------------------------------------------------------------
inline constexpr std::uint32_t SYS_KEYPAD_LINE_DEVICE_FONT_PERLINE            = 0x00000001;
inline constexpr std::uint32_t SYS_KEYPAD_LINE_DEVICE_FONT_PERKEY             = 0x00000002;
inline constexpr std::uint32_t SYS_KEYPAD_LINE_DEVICE_FONT_GLOBAL             = 0x00000004;
inline constexpr std::uint32_t SYS_KEYPAD_LINE_DEVICE_SUPPORTS_TEXTJUSTIFY    = 0x00000008;

/// Special key assignment values (signed)
inline constexpr int SYS_KEYPAD_KEY_ASSIGNMENT_UNBOUND = 0;
inline constexpr int SYS_KEYPAD_KEY_ASSIGNMENT_UP      = -1;
inline constexpr int SYS_KEYPAD_KEY_ASSIGNMENT_DOWN    = -2;
inline constexpr int SYS_KEYPAD_KEY_ASSIGNMENT_RESET   = -3;
inline constexpr int SYS_KEYPAD_KEY_ASSIGNMENT_SELECT  = -4;

// ---------------------------------------------------------------------------
// DMS font resolution (same as SYS_KEYPAD_LINE_DEVICE_FONT_PERLINE)
// ---------------------------------------------------------------------------
inline constexpr std::uint32_t PHAST_DEVICE_DMS_FONTRESOLUTION = SYS_KEYPAD_LINE_DEVICE_FONT_PERLINE;

} // namespace panja
