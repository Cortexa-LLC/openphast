#pragma once

// ============================================================================
// panja/device_types.h
// Protocol enumerations for the PHAST/Panja network protocol.
//
// Ported from premise/panja/PanjaDriver.h (original by Panja/Crestron).
// All enum values must match the wire protocol exactly.
// ============================================================================

#include <cstdint>

namespace panja {

// ---------------------------------------------------------------------------
// Device type codes — identifies the PHAST device class on the network.
// ---------------------------------------------------------------------------
enum class PhastDeviceType : std::uint8_t {
    kIMS        = 10,
    kMSP        = 11,
    // 12 = kSB1
    kSB1        = 12,
    // 13 = kSB2
    kSB2        = 13,
    // 14 = SD1 (not used)
    kMLC        = 15,
    kAMP8       = 16,
    kSD10       = 17,
    kSW10       = 18,
    kDMS        = 20,
    kIRIN       = 21,
    // 22 = Multi-Room Tuner (not supported)
    kAS8        = 23,
    kTCC        = 24,
    // 25 = PLH-VS8 (not supported)
    kRL6        = 27,
    kMINIR      = 30,
    kIROUT      = 31,
    kIN5        = 32,
    kMLCSmall  = 33,
    // 34 = kAS16
    kAS16       = 34,
    kMLCMedium = 35,
    kRF         = 37,
    kEnerzoneThermosta = 131, // Do not support
    kApex6100Panel      = 122, ///< Ademco/Honeywell Apex Destiny 6100 security panel (s=1 n=98).
    kInvalid             = 255,
};

// ---------------------------------------------------------------------------
// Packet type codes — top-level framing between host and MCU.
// Values from premise/panja/PanjaDriver.h (PACKETTYPE_* constants).
// ---------------------------------------------------------------------------
enum class PacketType : std::uint8_t {
    kClientPresent  = 0x01,  ///< Client-present broadcast (PACKETTYPE_CLIENT_PRESENT).
    kLink           = 0x02,  ///< Device event / management message (PACKETTYPE_MESSAGE).
    kMcuPresent     = 0x03,  ///< MCU-present reply (PACKETTYPE_MCU_PRESENT).
    kMcuAck         = 0x05,  ///< Client ACK of MCU_PRESENT (PACKETTYPE_MCU_ACK).
    kDeviceOffline  = 0x08,  ///< Device went offline (PACKETTYPE_MCU_DEVICE_OFFLINE).
    kLinkReset      = 0x0f,  ///< Link-reset packet (PACKETTYPE_LINK).
    kMcuLinkState   = 0x10,  ///< MCU link-state update (PACKETTYPE_MCU_LINK_STATE).
};

// ---------------------------------------------------------------------------
// TCC (IR blaster) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeTCC : std::uint8_t {
    kSendAmx          = 0x01,
    kLoadAmx          = 0x02,
    kStop             = 0x03,
    kStopped          = 0x04,
    kEmitResident     = 0x05,
    kKillResident     = 0x06,
    kChangeResident   = 0x07,
    kGetResident      = 0x08,
    kClearFlash       = 0x09,
    kGetFreeFlash     = 0x0a,
    kSetCarrier       = 0x0b,
    kSetDivisor       = 0x0c,
    kSetPolarity      = 0x0d,
    kSetFlashSettings = 0x14,
    kSetContactMode   = 0x1e,
    kStatusUpdate     = 0x1f,
};

/// TCC load type codes for FUNCTION_TCC_LOAD_AMX.
enum class TccLoadType : std::uint8_t {
    kFlash   = 0x01,
    kRam     = 0x02,
};

/// TCC error codes
enum class TccErrorCode : std::uint8_t {
    kSuccess           = 0x00,
    kInvalidPort       = 0x01,
    kPortBusy          = 0x02,
    kInvalidCode       = 0x03,
    kBadChecksum       = 0x04,
    kFlashFull         = 0x05,
    kPortNotConfigured = 0x06,
    kResidentNotFound  = 0x07,
    kResidentExists    = 0x08,
};

/// TCC IR status types for status update messages
enum class TccIrStatusType : std::uint8_t {
    kInvalid         = 0,
    kIrStart         = 1,
    kIrEnd           = 2,
    kStartResident   = 3,
    kEndResident     = 4,
};

/// TCC FIFO status types
enum class TccFifoStatus : std::uint8_t {
    kNotEmpty = 0,
    kEmpty    = 1,
};

/// TCC IR generator/port state
enum class TccStateType : std::uint8_t {
    kPortFree        = 0,
    kBuildingIrCode  = 1,
    kSendingIrCode   = 2,
};

// ---------------------------------------------------------------------------
// RF receiver function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeRF : std::uint8_t {
    kChannelPress   = 0x01,
    kChannelRelease = 0x02,
    kPress          = 0x03,
    kRelease        = 0x04,
    kGetSettings    = 0x0a,
    kDebugMode      = 0x0b,
    kSetScan        = 0x0c,
    kSetQuiet       = 0x0d,
    kSetActivity    = 0x0e,
    kSetGarbage     = 0x0f,
    kLedFeedback    = 0x10,
};

// ---------------------------------------------------------------------------
// MLC (Multi-Load Controller) function codes
//
// Values match PLL-MLC firmware spec (source: premise/panja/PanjaDriver.h).
// ---------------------------------------------------------------------------
enum class FunctionCodeMLC : std::uint8_t {
    kGetStatus               = 0x01,
    kConfigureFlash          = 0x02,
    kConfigureRam            = 0x03,
    kLed                     = 0x04,
    kRemotePress             = 0x05,
    kGotoLevel               = 0x06, ///< Outbound: set dimmer level.
    kRampCompleted           = 0x0a,
    kAttachedButtonEvent     = 0x0b, ///< Inbound: level/button event (kLink path).
    kBasicStatus             = 0x0b, ///< Alias: MCU uses 0x0b to report level state.
    kUnattachedButtonPress   = 0x0c,
    kUnattachedButtonRelease = 0x0d,
};

/// MLC/SD10 load type for configure messages
enum class ConfigureLoadType : std::uint8_t {
    kSwitch      = 0x00,
    kIncandescent = 0x01,
    kFluorescent = 0x02,
    kLowVoltage  = 0x03,
};

/// SD10/MLC goto-level target feedback enable
enum class GotoLevelTargetFeedback : std::uint8_t {
    kDisable = 0,
    kEnable  = 1,
};

/// Remote press simulation states
enum class RemotePressState : std::uint8_t {
    kPress   = 0x04,
    kRelease = 0x08,
};

// ---------------------------------------------------------------------------
// SD10 (dimmer) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSD10 : std::uint8_t {
    kGotoLevel       = 0x01,
    kGetStatus       = 0x02,
    kStatus          = 0x03,
    kConfigureFlash  = 0x04,
    kConfigureRam    = 0x05,
    kRemotePress     = 0x06,
    kLed             = 0x07,
    kConfigureLed    = 0x08,
    kConfigureAttach = 0x09,
    kSpecialRamp     = 0x0a,
};

/// Button press state enumeration
enum class ButtonPressState : std::uint8_t {
    kRelease = 0,
    kPress   = 1,
};

/// Button attached state
enum class ButtonAttachedState : std::uint8_t {
    kNotAttached = 0,
    kAttached    = 1,
};

// ---------------------------------------------------------------------------
// SW10 (1-button switch) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSW10 : std::uint8_t {
    kGetStatus       = 0x02,
    kStatus          = 0x03,
    kConfigureFlash  = 0x04,
    kConfigureRam    = 0x05,
    kRemotePress     = 0x06,
    kLed             = 0x07,
    kConfigureLed    = 0x08,
    kConfigureAttach = 0x09,
    kGotoState       = 0x0a,
};

/// SW10 goto-state target
enum class GotoStateType : std::uint8_t {
    kOff = 0,
    kOn  = 1,
};

// ---------------------------------------------------------------------------
// DMS (display keypad) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeDMS : std::uint8_t {
    kLedBrightness      = 0x01,
    kGetKeyState        = 0x02,
    kBackLight          = 0x03,
    kGetTemperature     = 0x04,
    kTemperature        = 0x05,
    kDisplayInformation = 0x06,
    kTimeTempMode       = 0x08,
    kFillScreen         = 0x09,
    kKeyState           = 0x0a, ///< Inbound: key press/release event from keypad.
    kWriteMemory        = 0x10, ///< Write to keypad display memory.
    kBargraphMode       = 0x19,
    kSetupKeypad        = 0x28,
    kKeypadSettings     = 0x29,
};

/// Temperature display format for DMS/IMS keypads
enum class KeypadTempFormat : std::uint8_t {
    kFahrenheit = 0,
    kCelsius    = 1,
};

// ---------------------------------------------------------------------------
// IMS (intelligent multi-bus switch) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIMS : std::uint8_t {
    kLedBrightness      = 0x01,
    kGetKeyState        = 0x02,
    kBackLight          = 0x03,
    kGetTemperature     = 0x04,
    kTemperature        = 0x05,
    kDisplayInformation = 0x06,
    kTimeTempMode       = 0x08,
    kFillScreen         = 0x09,
    kKeyState           = 0x0a, ///< Inbound: key press/release event from keypad.
    kSetupKeypad        = 0x28,
};

// ---------------------------------------------------------------------------
// SB1/SB2 function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSB : std::uint8_t {
    kLeds     = 0x01,
    kKeyState = 0x02,
};

// ---------------------------------------------------------------------------
// AMP8 (8-channel amplifier) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeAMP8 : std::uint8_t {
    kMute              = 0x01,
    kSetVolume         = 0x02,
    kGetSettings       = 0x03,
    kSaveVolumeSettings = 0x04,
};

// ---------------------------------------------------------------------------
// AS (audio switcher) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeAS : std::uint8_t {
    kGetSettings        = 0x01,
    kSettings           = 0x02,
    kSwitchChannel      = 0x03,
    kSetVolume          = 0x04,
    kSetChannelFunction = 0x05,
    kRampVolume         = 0x06,
    kSetAllVolumes      = 0x07,
    kSwitchAllChannels  = 0x08,
    kSetBalance         = 0x09,  ///< Set zone balance 0..100 (50 = centre).
    kSetBass            = 0x0a,  ///< Set zone bass 0..100 (50 = flat).
    kSetTreble          = 0x0b,  ///< Set zone treble 0..100 (50 = flat).
    kSetLoudness        = 0x0c,  ///< Enable/disable loudness compensation (0/1).
    kSetMute            = 0x0d,  ///< Set zone mute 0..100 (0 = unmuted).
};

/// AS channel function type
enum class AsChannelFunction : std::uint8_t {
    kStereo = 0x00,
    kMono   = 0x01,
};

/// AS ramp volume control
enum class AsRampVolume : std::uint8_t {
    kGo   = 0x00,
    kStop = 0x01,
};

// ---------------------------------------------------------------------------
// RL6 (relay box) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeRL : std::uint8_t {
    kSetState = 0x01,
    kGetState = 0x02,
};

// ---------------------------------------------------------------------------
// IN7 (7-contact binary input module) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIN7 : std::uint8_t {
    kGetSettings  = 0x01,  ///< Request current contact configuration.
    kContactState = 0x02,  ///< Unsolicited event: contact bitmask changed.
};

// ---------------------------------------------------------------------------
// MSP (multi-switch panel) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeMSP : std::uint8_t {
    kSetButtonLeds = 0x01,
    kGetState      = 0x02,
};

// ---------------------------------------------------------------------------
// IRIN function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIRIN : std::uint8_t {
    kDataStart = 0x01,
    kDataStop  = 0x02,
};

// ---------------------------------------------------------------------------
// IROUT function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIROUT : std::uint8_t {
    kPulseCode   = 0x01,
    kStopCode    = 0x02,
    kStatus      = 0x03,
};

// ---------------------------------------------------------------------------
// IN5 (contact input box) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIN5 : std::uint8_t {
    kGetState = 0x01,
    kState    = 0x02,
};

// ---------------------------------------------------------------------------
// Apex Destiny 6100 security panel function codes (device type=122, s=1 n=98)
// ---------------------------------------------------------------------------
// The Apex 6100 connects via RS-232 (PLC-SER card).  The MCU wraps raw serial
// bytes as PHAST application packets (Flags=0x00, not management):
//
//   kSerialData  (0x04) — MCU→Host: ASCII zone event from Apex serial port.
//   kSerialWrite (0x01) — Host→MCU→Apex: ASCII command to Apex serial port.
//
// Zone events use a 22-byte Contact ID-like ASCII payload (source: live
// capture in Landmark/Captures/APEX Capture.pcapng, decoded 2026-04-22):
//   payload = [0x00][ACCT(4)][MT(2)][ZONE_HEX(3)][EXTRA(9)][CSUM(2)][\r\n]
//
//   MT = "2B" → zone faulted (motion detected / door open / alarm active)
//   MT = "2C" → zone restored (motion cleared / door closed / alarm clear)
//   MT = "18"/"19"/"16" → arm/disarm/other system events; ignore for zones.
//   ZONE_HEX = 3-digit hex zone number (e.g. "005"=zone 5, "015"=zone 21).
// ---------------------------------------------------------------------------
enum class FunctionCodeApex6100 : std::uint8_t {
    kSerialWrite = 0x01, ///< Host→MCU: send ASCII command to Apex serial port.
    kSerialData  = 0x04, ///< MCU→Host: ASCII zone event received from Apex.
};

// ---------------------------------------------------------------------------
// Management message function codes (used across all devices)
// ---------------------------------------------------------------------------
enum class FunctionCodeManagement : std::uint8_t {
    kVersion                   = 0x01,
    kReset                     = 0x02,
    kLinkState                 = 0x03,
    kSetAddress                = 0x04,
    kGetHandshakeInformation   = 0x06,
    kGetDeviceDescription      = 0x07,
    kReportErrorStatus         = 0x0a,
    kTransmitParameters        = 0x0b,
};

// ---------------------------------------------------------------------------
// Link state values
// ---------------------------------------------------------------------------
enum class LinkState : std::uint8_t {
    kNotLinked       = 0x00,
    kIdentifyMode    = 0x02,
    kNormalReadyMode = 0x04,
};

// ---------------------------------------------------------------------------
// PHAST link message type (routing mode in PhastLinkPacket.Type field)
// ---------------------------------------------------------------------------
enum class PhastLinkMessageType : std::uint8_t {
    kSubnetNode      = 0x01,  ///< Subnet + Node both present (unicast).
    kSubnetBroadcast = 0x03,  ///< Subnet only (no Node byte); broadcast.
};

// ---------------------------------------------------------------------------
// PHAST link message service types
// ---------------------------------------------------------------------------
enum class PhastLinkMessageService : std::uint8_t {
    kAcknowledged              = 0x00,
    kUnacknowledged            = 0x01,
    kUnacknowledgedRepeat      = 0x02,
    kRequestResponse           = 0x03,
};

// ---------------------------------------------------------------------------
// Pronto IR code format identifiers
// ---------------------------------------------------------------------------
enum class ProntoSource : std::uint16_t {
    kRawOscillated    = 0x0000,
    kRawUnmodulated   = 0x0100,
    kRC5              = 0x5000,
    kRC5e             = 0x5001,
    kRC6              = 0x6000,
    kRC6A             = 0x6001,
    kVariableLength   = 0x7000,
    kUDB              = 0x8000,
    kNEC              = 0x9000,
    kNEC1A            = 0x900a,
    kNEC1B            = 0x900b,
    kNEC1C            = 0x900c,
    kNEC1D            = 0x900d,
    kNEC1E            = 0x900e,
};

// ---------------------------------------------------------------------------
// Wire-format device-type byte values (as they appear in link->Subnet).
// These differ from PhastDeviceType, which is used only for device registry.
// ---------------------------------------------------------------------------
namespace kWireDeviceType {
    inline constexpr std::uint8_t kAS16        =   2; ///< Audio switcher 16-zone.
    inline constexpr std::uint8_t kIMS         =   3; ///< Intelligent multi-bus switch keypad.
    inline constexpr std::uint8_t kRL8         =   5; ///< 8-relay box.
    inline constexpr std::uint8_t kIN7         =   6; ///< IN7 7-contact binary input module.
    inline constexpr std::uint8_t kSB1         =  16; ///< SB1 keypad.
    inline constexpr std::uint8_t kSB2         =  17; ///< SB2 keypad.
    inline constexpr std::uint8_t kDMS         =  20; ///< Display keypad.
    inline constexpr std::uint8_t kAS8         =  23; ///< Audio switcher 8-zone.
    inline constexpr std::uint8_t kRL6         =  27; ///< 6-relay box.
    inline constexpr std::uint8_t kMLC         =  35; ///< Multi-load controller (dimmer).
    inline constexpr std::uint8_t kApex6100Panel = 122; ///< Apex Destiny 6100 security panel.
} // namespace kWireDeviceType

} // namespace panja
