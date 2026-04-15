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
    IMS        = 10,
    MSP        = 11,
    // 12 = SB1
    SB1        = 12,
    // 13 = SB2
    SB2        = 13,
    // 14 = SD1 (not used)
    MLC        = 15,
    AMP8       = 16,
    SD10       = 17,
    SW10       = 18,
    DMS        = 20,
    IRIN       = 21,
    // 22 = Multi-Room Tuner (not supported)
    AS8        = 23,
    TCC        = 24,
    // 25 = PLH-VS8 (not supported)
    RL6        = 27,
    MINIR      = 30,
    IROUT      = 31,
    IN5        = 32,
    MLC_SMALL  = 33,
    // 34 = AS16
    AS16       = 34,
    MLC_MEDIUM = 35,
    RF         = 37,
    ENERZONE_THERMOSTAT = 131, // Do not support
    APEX6100_PANEL      = 122, // Do not support
    INVALID             = 255,
};

// ---------------------------------------------------------------------------
// Packet type codes — top-level framing between host and MCU.
// ---------------------------------------------------------------------------
enum class PacketType : std::uint8_t {
    ClientPresent      = 0x00,
    LinkState          = 0x01,
    Link               = 0x02,
    SendMessage        = 0x06,
    AckMessage         = 0x07,
    McuPresent         = 0x0b,
    McuAck             = 0x0c,
    DeviceOffline      = 0x14,
};

// ---------------------------------------------------------------------------
// TCC (IR blaster) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeTCC : std::uint8_t {
    SendAmx          = 0x01,
    LoadAmx          = 0x02,
    Stop             = 0x03,
    Stopped          = 0x04,
    EmitResident     = 0x05,
    KillResident     = 0x06,
    ChangeResident   = 0x07,
    GetResident      = 0x08,
    ClearFlash       = 0x09,
    GetFreeFlash     = 0x0a,
    SetCarrier       = 0x0b,
    SetDivisor       = 0x0c,
    SetPolarity      = 0x0d,
    SetFlashSettings = 0x14,
    SetContactMode   = 0x1e,
    StatusUpdate     = 0x1f,
};

/// TCC load type codes for FUNCTION_TCC_LOAD_AMX.
enum class TccLoadType : std::uint8_t {
    Flash   = 0x01,
    Ram     = 0x02,
};

/// TCC error codes
enum class TccErrorCode : std::uint8_t {
    Success           = 0x00,
    InvalidPort       = 0x01,
    PortBusy          = 0x02,
    InvalidCode       = 0x03,
    BadChecksum       = 0x04,
    FlashFull         = 0x05,
    PortNotConfigured = 0x06,
    ResidentNotFound  = 0x07,
    ResidentExists    = 0x08,
};

/// TCC IR status types for status update messages
enum class TccIrStatusType : std::uint8_t {
    Invalid         = 0,
    IrStart         = 1,
    IrEnd           = 2,
    StartResident   = 3,
    EndResident     = 4,
};

/// TCC FIFO status types
enum class TccFifoStatus : std::uint8_t {
    NotEmpty = 0,
    Empty    = 1,
};

/// TCC IR generator/port state
enum class TccStateType : std::uint8_t {
    PortFree        = 0,
    BuildingIrCode  = 1,
    SendingIrCode   = 2,
};

// ---------------------------------------------------------------------------
// RF receiver function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeRF : std::uint8_t {
    ChannelPress   = 0x01,
    ChannelRelease = 0x02,
    Press          = 0x03,
    Release        = 0x04,
    GetSettings    = 0x0a,
    DebugMode      = 0x0b,
    SetScan        = 0x0c,
    SetQuiet       = 0x0d,
    SetActivity    = 0x0e,
    SetGarbage     = 0x0f,
    LedFeedback    = 0x10,
};

// ---------------------------------------------------------------------------
// MLC (Multi-Load Controller) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeMLC : std::uint8_t {
    GotoLevel        = 0x01,
    GetStatus        = 0x02,
    BasicStatus      = 0x03,
    ConfigureFlash   = 0x04,
    ConfigureRam     = 0x05,
    RemotePress      = 0x06,
    Led              = 0x07,
};

/// MLC/SD10 load type for configure messages
enum class ConfigureLoadType : std::uint8_t {
    Switch      = 0x00,
    Incandescent = 0x01,
    Fluorescent = 0x02,
    LowVoltage  = 0x03,
};

/// SD10/MLC goto-level target feedback enable
enum class GotoLevelTargetFeedback : std::uint8_t {
    Disable = 0,
    Enable  = 1,
};

/// Remote press simulation states
enum class RemotePressState : std::uint8_t {
    Press   = 0x04,
    Release = 0x08,
};

// ---------------------------------------------------------------------------
// SD10 (dimmer) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSD10 : std::uint8_t {
    GotoLevel       = 0x01,
    GetStatus       = 0x02,
    Status          = 0x03,
    ConfigureFlash  = 0x04,
    ConfigureRam    = 0x05,
    RemotePress     = 0x06,
    Led             = 0x07,
    ConfigureLed    = 0x08,
    ConfigureAttach = 0x09,
    SpecialRamp     = 0x0a,
};

/// Button press state enumeration
enum class ButtonPressState : std::uint8_t {
    Release = 0,
    Press   = 1,
};

/// Button attached state
enum class ButtonAttachedState : std::uint8_t {
    NotAttached = 0,
    Attached    = 1,
};

// ---------------------------------------------------------------------------
// SW10 (1-button switch) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSW10 : std::uint8_t {
    GetStatus       = 0x02,
    Status          = 0x03,
    ConfigureFlash  = 0x04,
    ConfigureRam    = 0x05,
    RemotePress     = 0x06,
    Led             = 0x07,
    ConfigureLed    = 0x08,
    ConfigureAttach = 0x09,
    GotoState       = 0x0a,
};

/// SW10 goto-state target
enum class GotoStateType : std::uint8_t {
    Off = 0,
    On  = 1,
};

// ---------------------------------------------------------------------------
// DMS (display keypad) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeDMS : std::uint8_t {
    LedBrightness      = 0x01,
    GetKeyState        = 0x02,
    BackLight          = 0x03,
    GetTemperature     = 0x04,
    Temperature        = 0x05,
    DisplayInformation = 0x06,
    TimeTempMode       = 0x08,
    FillScreen         = 0x09,
    KeyState           = 0x0a, ///< Inbound: key press/release event from keypad.
    WriteMemory        = 0x10, ///< Write to keypad display memory.
    BargraphMode       = 0x19,
    SetupKeypad        = 0x28,
    KeypadSettings     = 0x29,
};

/// Temperature display format for DMS/IMS keypads
enum class KeypadTempFormat : std::uint8_t {
    Fahrenheit = 0,
    Celsius    = 1,
};

// ---------------------------------------------------------------------------
// IMS (intelligent multi-bus switch) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIMS : std::uint8_t {
    LedBrightness      = 0x01,
    GetKeyState        = 0x02,
    BackLight          = 0x03,
    GetTemperature     = 0x04,
    Temperature        = 0x05,
    DisplayInformation = 0x06,
    TimeTempMode       = 0x08,
    FillScreen         = 0x09,
    KeyState           = 0x0a, ///< Inbound: key press/release event from keypad.
    SetupKeypad        = 0x28,
};

// ---------------------------------------------------------------------------
// SB1/SB2 function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeSB : std::uint8_t {
    Leds     = 0x01,
    KeyState = 0x02,
};

// ---------------------------------------------------------------------------
// AMP8 (8-channel amplifier) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeAMP8 : std::uint8_t {
    Mute              = 0x01,
    SetVolume         = 0x02,
    GetSettings       = 0x03,
    SaveVolumeSettings = 0x04,
};

// ---------------------------------------------------------------------------
// AS (audio switcher) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeAS : std::uint8_t {
    GetSettings        = 0x01,
    Settings           = 0x02,
    SwitchChannel      = 0x03,
    SetVolume          = 0x04,
    SetChannelFunction = 0x05,
    RampVolume         = 0x06,
    SetAllVolumes      = 0x07,
    SwitchAllChannels  = 0x08,
};

/// AS channel function type
enum class AsChannelFunction : std::uint8_t {
    Stereo = 0x00,
    Mono   = 0x01,
};

/// AS ramp volume control
enum class AsRampVolume : std::uint8_t {
    Go   = 0x00,
    Stop = 0x01,
};

// ---------------------------------------------------------------------------
// RL6 (relay box) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeRL : std::uint8_t {
    SetState = 0x01,
    GetState = 0x02,
};

// ---------------------------------------------------------------------------
// MSP (multi-switch panel) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeMSP : std::uint8_t {
    SetButtonLeds = 0x01,
    GetState      = 0x02,
};

// ---------------------------------------------------------------------------
// IRIN function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIRIN : std::uint8_t {
    DataStart = 0x01,
    DataStop  = 0x02,
};

// ---------------------------------------------------------------------------
// IROUT function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIROUT : std::uint8_t {
    PulseCode   = 0x01,
    StopCode    = 0x02,
    Status      = 0x03,
};

// ---------------------------------------------------------------------------
// IN5 (contact input box) function codes
// ---------------------------------------------------------------------------
enum class FunctionCodeIN5 : std::uint8_t {
    GetState = 0x01,
    State    = 0x02,
};

// ---------------------------------------------------------------------------
// Management message function codes (used across all devices)
// ---------------------------------------------------------------------------
enum class FunctionCodeManagement : std::uint8_t {
    Version                   = 0x01,
    Reset                     = 0x02,
    LinkState                 = 0x03,
    SetAddress                = 0x04,
    GetHandshakeInformation   = 0x06,
    GetDeviceDescription      = 0x07,
    ReportErrorStatus         = 0x0a,
    TransmitParameters        = 0x0b,
};

// ---------------------------------------------------------------------------
// Link state values
// ---------------------------------------------------------------------------
enum class LinkState : std::uint8_t {
    NotLinked       = 0x00,
    IdentifyMode    = 0x02,
    NormalReadyMode = 0x04,
};

// ---------------------------------------------------------------------------
// PHAST link message service types
// ---------------------------------------------------------------------------
enum class PhastLinkMessageService : std::uint8_t {
    Acknowledged              = 0x00,
    Unacknowledged            = 0x01,
    UnacknowledgedRepeat      = 0x02,
    RequestResponse           = 0x03,
};

// ---------------------------------------------------------------------------
// Pronto IR code format identifiers
// ---------------------------------------------------------------------------
enum class ProntoSource : std::uint16_t {
    RawOscillated    = 0x0000,
    RawUnmodulated   = 0x0100,
    RC5              = 0x5000,
    RC5e             = 0x5001,
    RC6              = 0x6000,
    RC6A             = 0x6001,
    VariableLength   = 0x7000,
    UDB              = 0x8000,
    NEC              = 0x9000,
    NEC1A            = 0x900a,
    NEC1B            = 0x900b,
    NEC1C            = 0x900c,
    NEC1D            = 0x900d,
    NEC1E            = 0x900e,
};

// ---------------------------------------------------------------------------
// Wire-format device-type byte values (as they appear in link->Subnet).
// These differ from PhastDeviceType, which is used only for device registry.
// ---------------------------------------------------------------------------
namespace kWireDeviceType {
    inline constexpr std::uint8_t AS16 =  2; ///< Audio switcher 16-zone.
    inline constexpr std::uint8_t IMS  =  3; ///< Intelligent multi-bus switch keypad.
    inline constexpr std::uint8_t RL8  =  5; ///< 8-relay box.
    inline constexpr std::uint8_t DMS  = 20; ///< Display keypad.
    inline constexpr std::uint8_t AS8  = 23; ///< Audio switcher 8-zone.
    inline constexpr std::uint8_t RL6  = 27; ///< 6-relay box.
} // namespace kWireDeviceType

} // namespace panja
