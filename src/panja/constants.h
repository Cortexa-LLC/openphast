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
inline constexpr std::uint16_t kPanjaPort            = 0x1111;

/// First local IPX port for per-MCU communication.
inline constexpr std::uint16_t kInstancePortStart   = 0x4070;

/// Maximum number of MCUs that can be communicated with simultaneously.
inline constexpr std::uint16_t kInstancePortRange   = 16;

// ---------------------------------------------------------------------------
// Timer IDs
// ---------------------------------------------------------------------------
inline constexpr int kBroadcastTimerId         = 0;
inline constexpr int kHeartbeatTimerId         = 1;
inline constexpr int kRelayAutoResetTimerId    = 2;
inline constexpr int kDelayedDisplayUpdateTimerId = 3;
inline constexpr int kKeyHoldStateTimerId      = 4;

// ---------------------------------------------------------------------------
// Broadcast / addressing constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kBroadcastNode   = 0;
inline constexpr std::uint8_t kBroadcastSubnet = 0;

// ---------------------------------------------------------------------------
// Packet priority defaults
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kDefaultPriority     = 5;
inline constexpr std::uint8_t kDefaultLowPriority = 3;
inline constexpr std::uint8_t kDefaultUIPriority  = 7;

// ---------------------------------------------------------------------------
// Domain identifiers
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kPhastDomain    = 0x1e;  ///< PHAST_DOMAIN wire value
inline constexpr std::uint8_t kEchelonDomain  = 0;     ///< Used only when re-addressing a device

// ---------------------------------------------------------------------------
// PHAST packet flag bits
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kPhastPacketFlagManagement = 0x01;
inline constexpr std::uint8_t kPhastPacketFlagResponse   = 0x20;

// ---------------------------------------------------------------------------
// FUNCTION_LINK_STATE timer values (tenths of a second)
// Used in FunctionLinkState.LinkTimer.  Values from PanjaDriver.h.
// ---------------------------------------------------------------------------
/// Broadcast period while in kNotLinked — triggers device VERSION announcements.
inline constexpr std::uint8_t kUnlinkedFrequency  = 0x14U;  // 2.0 s
/// Broadcast period once in kNormalReadyMode (per-device unicast).
inline constexpr std::uint8_t kLinkedFrequency    = 0x01U;  // 0.1 s

// ---------------------------------------------------------------------------
// RF timer range constants (in seconds/units)
// ---------------------------------------------------------------------------
inline constexpr int kMinRFScanTimer      = 30;
inline constexpr int kMaxRFScanTimer      = 60;
inline constexpr int kMinRFQuietTimer     = 15;
inline constexpr int kMaxRFQuietTimer     = 30;
inline constexpr int kMinRFActivityTimer  = 80;
inline constexpr int kMaxRFActivityTimer  = 255;
inline constexpr int kMinRFGarbageTimer   = 0;
inline constexpr int kMaxRFGarbageTimer   = 1000;

// ---------------------------------------------------------------------------
// AMP8 / AS channel constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kAmpChannelAll = 0;
inline constexpr std::uint8_t kAsChannelAll  = 0;
inline constexpr std::uint8_t kAsChannelOff  = 0;

// ---------------------------------------------------------------------------
// Relay device relay counts
// ---------------------------------------------------------------------------
inline constexpr int kRL6Relays = 6;
inline constexpr int kRL8Relays = 8;

// ---------------------------------------------------------------------------
// IRIN input zone count
// ---------------------------------------------------------------------------
inline constexpr int kIRINInputs = 3;

// ---------------------------------------------------------------------------
// DMS device capability constants
// ---------------------------------------------------------------------------
inline constexpr int kPhastDeviceDMSBackgroundColors = 1;
inline constexpr int kPhastDeviceDMSFontColors       = 1;
inline constexpr int kPhastDeviceDMSMenuLineCount    = 6;

// ---------------------------------------------------------------------------
// DMS bargraph constants
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kDMSBargraphMode        = 0;
inline constexpr std::uint8_t kDMSBargraphStatusData = 1;
inline constexpr std::uint8_t kDMSBargraphStatusAck  = 3;
inline constexpr std::uint8_t kDMSDefaultBargraphId   = 1;

// ---------------------------------------------------------------------------
// Display format sentinel bytes (IMS/DMS)
// ---------------------------------------------------------------------------
inline constexpr std::uint8_t kDisplayFormatCenterReverse      = 0xfc;
inline constexpr std::uint8_t kDisplayFormatRightJustify       = 0xfd;
inline constexpr std::uint8_t kDisplayFormatCenterJustify      = 0xfe;
inline constexpr std::uint8_t kDisplayFormatLeftJustifyReverse = 0xff;

// ---------------------------------------------------------------------------
// SYS keypad capability flags
// ---------------------------------------------------------------------------
inline constexpr std::uint32_t kSysKeypadLineDeviceFontPerLine            = 0x00000001;
inline constexpr std::uint32_t kSysKeypadLineDeviceFontPerKey             = 0x00000002;
inline constexpr std::uint32_t kSysKeypadLineDeviceFontGlobal             = 0x00000004;
inline constexpr std::uint32_t kSysKeypadLineDeviceSupportsTextJustify    = 0x00000008;

/// Special key assignment values (signed)
inline constexpr int kSysKeypadKeyAssignmentUnbound = 0;
inline constexpr int kSysKeypadKeyAssignmentUp      = -1;
inline constexpr int kSysKeypadKeyAssignmentDown    = -2;
inline constexpr int kSysKeypadKeyAssignmentReset   = -3;
inline constexpr int kSysKeypadKeyAssignmentSelect  = -4;

// ---------------------------------------------------------------------------
// DMS font resolution (same as kSysKeypadLineDeviceFontPerLine)
// ---------------------------------------------------------------------------
inline constexpr std::uint32_t kPhastDeviceDMSFontResolution = kSysKeypadLineDeviceFontPerLine;

} // namespace panja
