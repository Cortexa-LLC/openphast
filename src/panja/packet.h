#pragma once

// ============================================================================
// panja/packet.h
// Wire-layout packet structs for the PHAST/Panja network protocol.
//
// Ported from premise/panja/PanjaDriver.h (original by Panja/Crestron).
//
// IMPORTANT: Every struct in this file must be packed to 1-byte alignment to
// match the exact on-wire layout.  All sizes are verified by static_assert
// below each definition.  Do NOT add padding or reorder fields.
// ============================================================================

#include <cstdint>
#include <cstddef>

// 1-byte packing comes from __attribute__((packed)) on every struct below
// (PANJA_PACKED).  There is no MSVC #pragma pack fallback: this project is
// Linux-only and builds with GCC or Clang (see CLAUDE.md), and an empty
// PANJA_PACKED on another compiler would mis-pack every wire struct
// silently, so an unsupported compiler is rejected outright below.

namespace panja {

// ---------------------------------------------------------------------------
// Primitive type aliases mirroring the BYTE/USHORT/ULONG of the original
// driver this file was ported from.  Provenance only — nothing here depends
// on Windows.
// ---------------------------------------------------------------------------
using byte_t   = std::uint8_t;
using ushort_t = std::uint16_t;
using ulong_t  = std::uint32_t;

// ---------------------------------------------------------------------------
// Packing attribute for individual structs.
// ---------------------------------------------------------------------------
#if defined(__GNUC__) || defined(__clang__)
#  define PANJA_PACKED __attribute__((packed))
#else
#  error "panja/packet.h requires GCC or Clang: the wire structs rely on __attribute__((packed)); this project is Linux-only (see CLAUDE.md)."
#endif

// ===========================================================================
// Network addressing
// ===========================================================================

/// IPX-style 6-byte hardware address used to identify MCU/device.
struct PANJA_PACKED IpxAddress {
    byte_t id[6];
};
static_assert(sizeof(IpxAddress) == 6, "IpxAddress must be 6 bytes");
static_assert(offsetof(IpxAddress, id) == 0);

// ===========================================================================
// Top-level packet headers (host ↔ MCU framing)
// ===========================================================================

/// Header prepended to every packet sent to or received from an MCU.
/// Followed by type-specific payload data.
struct PANJA_PACKED PacketHeader {
    ushort_t  Length;           ///< Total packet length including this header.
    IpxAddress OriginAddress;   ///< Source IPX address.
    ushort_t  SequenceNumber;   ///< Non-zero for acknowledgeable packets.
    ushort_t  AckSequenceNumber;///< Not used.
    byte_t    unknown;          ///< Always zero.
    byte_t    PacketType;       ///< One of PacketType.
};
static_assert(sizeof(PacketHeader) == 14, "PacketHeader must be 14 bytes");
static_assert(offsetof(PacketHeader, Length)             == 0);
static_assert(offsetof(PacketHeader, OriginAddress)      == 2);
static_assert(offsetof(PacketHeader, SequenceNumber)     == 8);
static_assert(offsetof(PacketHeader, AckSequenceNumber)  == 10);
static_assert(offsetof(PacketHeader, unknown)            == 12);
static_assert(offsetof(PacketHeader, PacketType)         == 13);

/// MCU-present broadcast packet body (PACKETTYPE_MCU_PRESENT).
struct PANJA_PACKED PacketMcuPresent {
    IpxAddress McuAddress;  ///< Address of the broadcasting MCU.
    ushort_t   Port;        ///< Port to use when communicating with this MCU.
};
static_assert(sizeof(PacketMcuPresent) == 8, "PacketMcuPresent must be 8 bytes");
static_assert(offsetof(PacketMcuPresent, McuAddress) == 0);
static_assert(offsetof(PacketMcuPresent, Port)       == 6);

/// Acknowledgement of MCU-present (PACKETTYPE_MCU_ACK).
struct PANJA_PACKED PacketMcuAck {
    IpxAddress McuAddress;  ///< Address of the MCU being acknowledged.
    ushort_t   Port;        ///< Port used for communication.
};
static_assert(sizeof(PacketMcuAck) == 8, "PacketMcuAck must be 8 bytes");
static_assert(offsetof(PacketMcuAck, McuAddress) == 0);
static_assert(offsetof(PacketMcuAck, Port)       == 6);

/// Notification that a device has gone offline (PACKETTYPE_DEVICE_OFFLINE).
struct PANJA_PACKED PacketDeviceOffline {
    byte_t Subnet;  ///< Subnet of the offline device.
    byte_t Node;    ///< Node of the offline device.
    byte_t unknown; ///< Reserved / observed to be zero.
    byte_t Type;    ///< PHAST device type (PhastDeviceType).
};
static_assert(sizeof(PacketDeviceOffline) == 4, "PacketDeviceOffline must be 4 bytes");
static_assert(offsetof(PacketDeviceOffline, Subnet)  == 0);
static_assert(offsetof(PacketDeviceOffline, Node)    == 1);
static_assert(offsetof(PacketDeviceOffline, unknown) == 2);
static_assert(offsetof(PacketDeviceOffline, Type)    == 3);

// ---------------------------------------------------------------------------
// Link-state framing packets
// ---------------------------------------------------------------------------

/// Body of a PACKETTYPE_LINK_STATE packet.
/// Used during initialization to broadcast the not-linked state.
struct PANJA_PACKED PacketLinkState {
    byte_t     MessageLength;   ///< Length of data that follows.
    byte_t     unknown1;
    byte_t     unknown2;
    byte_t     unknown3;
    IpxAddress ClientAddress;   ///< Host client address.
    IpxAddress McuAddress;      ///< MCU address.
    byte_t     unknown4;
    byte_t     unknown5;
};
static_assert(sizeof(PacketLinkState) == 18, "PacketLinkState must be 18 bytes");
static_assert(offsetof(PacketLinkState, MessageLength) == 0);
static_assert(offsetof(PacketLinkState, unknown1)      == 1);
static_assert(offsetof(PacketLinkState, unknown2)      == 2);
static_assert(offsetof(PacketLinkState, unknown3)      == 3);
static_assert(offsetof(PacketLinkState, ClientAddress) == 4);
static_assert(offsetof(PacketLinkState, McuAddress)    == 10);
static_assert(offsetof(PacketLinkState, unknown4)      == 16);
static_assert(offsetof(PacketLinkState, unknown5)      == 17);

/// Body of a PACKETTYPE_LINK packet (reset-MCU request).
struct PANJA_PACKED PacketLink {
    byte_t Data1;  ///< Unknown; observed as 0x00 or 0xc3.
};
static_assert(sizeof(PacketLink) == 1, "PacketLink must be 1 byte");

// ---------------------------------------------------------------------------
// Send/receive message framing
// ---------------------------------------------------------------------------

/// Header between a PacketHeader and a PhastLinkPacket when sending.
struct PANJA_PACKED PacketSendMessage {
    byte_t Priority;       ///< Normally matches PhastSimplePacket.Priority.
    byte_t MessageLength;  ///< Inclusive length of data that follows.
    byte_t Domain;         ///< PHAST_DOMAIN or ECHELON_DOMAIN.
};
static_assert(sizeof(PacketSendMessage) == 3, "PacketSendMessage must be 3 bytes");
static_assert(offsetof(PacketSendMessage, Priority)      == 0);
static_assert(offsetof(PacketSendMessage, MessageLength) == 1);
static_assert(offsetof(PacketSendMessage, Domain)        == 2);

/// Header of an inbound PACKETTYPE_LINK packet from MCU→host.
/// Immediately follows PacketHeader; the PhastSimplePacket comes next.
struct PANJA_PACKED PacketReceivedMessage {
    byte_t MessageLength;  ///< Inclusive length of data that follows.
    byte_t Domain;         ///< Always kPhastDomain (0x1e).
    byte_t Subnet;         ///< Source device subnet.
    byte_t Node;           ///< Source device node.
};
static_assert(sizeof(PacketReceivedMessage) == 4, "PacketReceivedMessage must be 4 bytes");
static_assert(offsetof(PacketReceivedMessage, MessageLength) == 0);
static_assert(offsetof(PacketReceivedMessage, Domain)        == 1);
static_assert(offsetof(PacketReceivedMessage, Subnet)        == 2);
static_assert(offsetof(PacketReceivedMessage, Node)          == 3);

/// Addressing portion of an outgoing packet (follows PacketSendMessage).
/// Only Subnet/Node addressing is used; Neuron addressing is commented out.
struct PANJA_PACKED PhastLinkPacket {
    byte_t Type;    ///< PhastLinkMessageType.
    byte_t Service; ///< PhastLinkMessageService.
    byte_t Subnet;  ///< Target subnet or BROADCAST_SUBNET.
    // Optional: Node, NeuronID follow based on Type bits.
};
static_assert(sizeof(PhastLinkPacket) == 3, "PhastLinkPacket must be 3 bytes");
static_assert(offsetof(PhastLinkPacket, Type)    == 0);
static_assert(offsetof(PhastLinkPacket, Service) == 1);
static_assert(offsetof(PhastLinkPacket, Subnet)  == 2);

/// Application/management message header (follows PhastLinkPacket).
struct PANJA_PACKED PhastSimplePacket {
    byte_t Flags;        ///< PhastPacketFlags bitmask.
    byte_t Length;       ///< Inclusive length of this packet + data.
    byte_t PacketNumber; ///< Sequential packet number (sometimes used).
    byte_t Priority;     ///< Message priority.
    byte_t FunctionCode; ///< Management or Application function code.
};
static_assert(sizeof(PhastSimplePacket) == 5, "PhastSimplePacket must be 5 bytes");
static_assert(offsetof(PhastSimplePacket, Flags)        == 0);
static_assert(offsetof(PhastSimplePacket, Length)       == 1);
static_assert(offsetof(PhastSimplePacket, PacketNumber) == 2);
static_assert(offsetof(PhastSimplePacket, Priority)     == 3);
static_assert(offsetof(PhastSimplePacket, FunctionCode) == 4);

// ===========================================================================
// Management message payloads
// ===========================================================================

/// Firmware/hardware version reported per device.
struct PANJA_PACKED VersionId {
    byte_t major;
    byte_t minor;
};
static_assert(sizeof(VersionId) == 2, "VersionId must be 2 bytes");
static_assert(offsetof(VersionId, major) == 0);
static_assert(offsetof(VersionId, minor) == 1);

/// FUNCTION_CODE_VERSION response — device self-identification.
struct PANJA_PACKED FunctionVersion {
    byte_t     DeviceType;   ///< PhastDeviceType.
    byte_t     Subnet;       ///< Device subnet.
    byte_t     Node;         ///< Device node.
    VersionId  Firmware;     ///< Firmware version.
    VersionId  Hardware;     ///< Hardware version.
    IpxAddress NeuronID;     ///< Echelon neuron ID of the device.
};
static_assert(sizeof(FunctionVersion) == 13, "FunctionVersion must be 13 bytes");
static_assert(offsetof(FunctionVersion, DeviceType) == 0);
static_assert(offsetof(FunctionVersion, Subnet)     == 1);
static_assert(offsetof(FunctionVersion, Node)       == 2);
static_assert(offsetof(FunctionVersion, Firmware)   == 3);
static_assert(offsetof(FunctionVersion, Hardware)   == 5);
static_assert(offsetof(FunctionVersion, NeuronID)   == 7);

/// FUNCTION_CODE_LINK_STATE — set the link state of a device.
struct PANJA_PACKED FunctionLinkState {
    byte_t LinkState;  ///< LinkState enum value.
    byte_t LinkTimer;  ///< Broadcast frequency in 1/10th of seconds.
};
static_assert(sizeof(FunctionLinkState) == 2, "FunctionLinkState must be 2 bytes");
static_assert(offsetof(FunctionLinkState, LinkState) == 0);
static_assert(offsetof(FunctionLinkState, LinkTimer) == 1);

/// FUNCTION_CODE_NETWORK_HEARTBEAT — broadcast date/time/temperature.
/// Followed by a variable-length NUL-terminated date string.
struct PANJA_PACKED FunctionNetworkHeartbeat {
    byte_t    HeartBeatTiming;   ///< Tenths of seconds to next heartbeat.
    byte_t    Month;             ///< 1..12
    byte_t    Day;               ///< 1..31
    ushort_t  Year;              ///< Full year (e.g. 2026)
    byte_t    Hour;              ///< 1..23
    byte_t    Minute;            ///< 1..59
    byte_t    Second;            ///< 1..59
    byte_t    DayOfWeek;         ///< 0=Sun..6=Sat
    byte_t    OutsideTemperature;///< 0 = not available
};
static_assert(sizeof(FunctionNetworkHeartbeat) == 10, "FunctionNetworkHeartbeat must be 10 bytes");
static_assert(offsetof(FunctionNetworkHeartbeat, HeartBeatTiming)    == 0);
static_assert(offsetof(FunctionNetworkHeartbeat, Month)              == 1);
static_assert(offsetof(FunctionNetworkHeartbeat, Day)                == 2);
static_assert(offsetof(FunctionNetworkHeartbeat, Year)               == 3);
static_assert(offsetof(FunctionNetworkHeartbeat, Hour)               == 5);
static_assert(offsetof(FunctionNetworkHeartbeat, Minute)             == 6);
static_assert(offsetof(FunctionNetworkHeartbeat, Second)             == 7);
static_assert(offsetof(FunctionNetworkHeartbeat, DayOfWeek)          == 8);
static_assert(offsetof(FunctionNetworkHeartbeat, OutsideTemperature) == 9);

/// FUNCTION_CODE_GET_HANDSHAKE_INFORMATION response.
struct PANJA_PACKED FunctionGetHandshakeInformation {
    byte_t   Flags;            ///< HandshakeFlags bitmask.
    ushort_t MaxPackets;       ///< Maximum number of packet buffers.
    ulong_t  TotalBufferBytes; ///< Total bytes in packet buffer.
};
static_assert(sizeof(FunctionGetHandshakeInformation) == 7, "FunctionGetHandshakeInformation must be 7 bytes");
static_assert(offsetof(FunctionGetHandshakeInformation, Flags)            == 0);
static_assert(offsetof(FunctionGetHandshakeInformation, MaxPackets)       == 1);
static_assert(offsetof(FunctionGetHandshakeInformation, TotalBufferBytes) == 3);

/// FUNCTION_CODE_REPORT_ERROR_STATUS response.
/// Followed by error message text (not NUL-terminated).
struct PANJA_PACKED FunctionReportErrorStatus {
    byte_t Severity; ///< 0 = OK, 255 = critical.
};
static_assert(sizeof(FunctionReportErrorStatus) == 1, "FunctionReportErrorStatus must be 1 byte");

/// FUNCTION_CODE_TRANSMIT_PARAMETERS — set send retry parameters.
struct PANJA_PACKED FunctionTransmitParameters {
    byte_t Retry;   ///< Number of retries 0..15.
    byte_t TXTimer; ///< Transmit timer 0..15.
};
static_assert(sizeof(FunctionTransmitParameters) == 2, "FunctionTransmitParameters must be 2 bytes");
static_assert(offsetof(FunctionTransmitParameters, Retry)   == 0);
static_assert(offsetof(FunctionTransmitParameters, TXTimer) == 1);

/// Used when resetting the Subnet/Node of a device by Neuron ID.
struct PANJA_PACKED ResetSubnetNode {
    byte_t     SubnetStart;  ///< Always 0.
    IpxAddress NeuronStart;  ///< Always 0 (6 bytes).
    byte_t     Subnet;       ///< New subnet to assign.
    byte_t     Node;         ///< New node with high bit set.
    byte_t     SubnetEnd;    ///< Always 1 (or more if subnet >= 2).
    IpxAddress NeuronEnd;    ///< Always 0xff (6 bytes).
};
static_assert(sizeof(ResetSubnetNode) == 16, "ResetSubnetNode must be 16 bytes");
static_assert(offsetof(ResetSubnetNode, SubnetStart) == 0);
static_assert(offsetof(ResetSubnetNode, NeuronStart) == 1);
static_assert(offsetof(ResetSubnetNode, Subnet)      == 7);
static_assert(offsetof(ResetSubnetNode, Node)        == 8);
static_assert(offsetof(ResetSubnetNode, SubnetEnd)   == 9);
static_assert(offsetof(ResetSubnetNode, NeuronEnd)   == 10);

// ===========================================================================
// TCC (IR blaster) message payloads
// ===========================================================================

/// IR code header inside FUNCTION_TCC_SEND_AMX / FUNCTION_TCC_LOAD_AMX.
struct PANJA_PACKED FunctionTccIrHeader {
    byte_t   Control;      ///< Control flags.
    ushort_t Carrier;      ///< Carrier frequency.
    ushort_t Duration;     ///< Duration of the IR burst (0 = no repeat stop).
    ushort_t RepeatStart;  ///< 16-bit index to first USHORT of repeat data.
    ushort_t RepeatEnd;    ///< 16-bit index to last USHORT of repeat data.
};
static_assert(sizeof(FunctionTccIrHeader) == 9, "FunctionTccIrHeader must be 9 bytes");
static_assert(offsetof(FunctionTccIrHeader, Control)     == 0);
static_assert(offsetof(FunctionTccIrHeader, Carrier)     == 1);
static_assert(offsetof(FunctionTccIrHeader, Duration)    == 3);
static_assert(offsetof(FunctionTccIrHeader, RepeatStart) == 5);
static_assert(offsetof(FunctionTccIrHeader, RepeatEnd)   == 7);

/// FUNCTION_CODE_TCC_SEND_AMX — send IR code immediately.
/// Followed by variable-length IR data bytes.
struct PANJA_PACKED FunctionTccSendAmx {
    byte_t           ValidBytes; ///< Number of valid data bytes that follow.
    FunctionTccIrHeader Header;
};
static_assert(sizeof(FunctionTccSendAmx) == 10, "FunctionTccSendAmx must be 10 bytes");
static_assert(offsetof(FunctionTccSendAmx, ValidBytes) == 0);
static_assert(offsetof(FunctionTccSendAmx, Header)     == 1);

/// FUNCTION_CODE_TCC_LOAD_AMX — load IR code into flash/RAM.
/// Followed by IR header + data.
struct PANJA_PACKED FunctionTccLoadAmx {
    byte_t ValidBytes; ///< Number of valid bytes following this field.
    byte_t LoadType;   ///< TccLoadType: flash or RAM.
};
static_assert(sizeof(FunctionTccLoadAmx) == 2, "FunctionTccLoadAmx must be 2 bytes");
static_assert(offsetof(FunctionTccLoadAmx, ValidBytes) == 0);
static_assert(offsetof(FunctionTccLoadAmx, LoadType)   == 1);

/// FUNCTION_CODE_TCC_SEND_AMX response.
struct PANJA_PACKED FunctionTccSendAmxResponse {
    byte_t ErrorCode; ///< TccErrorCode.
};
static_assert(sizeof(FunctionTccSendAmxResponse) == 1, "FunctionTccSendAmxResponse must be 1 byte");

/// FUNCTION_CODE_TCC_STOP — stop IR output on specified port.
struct PANJA_PACKED FunctionTccStop {
    byte_t Port; ///< Port to stop.
};
static_assert(sizeof(FunctionTccStop) == 1, "FunctionTccStop must be 1 byte");

/// FUNCTION_CODE_TCC_STOPPED — notification that IR output has stopped.
struct PANJA_PACKED FunctionTccStopped {
    byte_t Port; ///< Port that stopped.
};
static_assert(sizeof(FunctionTccStopped) == 1, "FunctionTccStopped must be 1 byte");

/// FUNCTION_CODE_TCC_SET_POLARITY — set IR output polarity.
struct PANJA_PACKED FunctionTccSetPolarity {
    byte_t Polarity;
    byte_t Port;
};
static_assert(sizeof(FunctionTccSetPolarity) == 2, "FunctionTccSetPolarity must be 2 bytes");
static_assert(offsetof(FunctionTccSetPolarity, Polarity) == 0);
static_assert(offsetof(FunctionTccSetPolarity, Port)     == 1);

/// FUNCTION_CODE_TCC_SET_FLASH_SETTINGS — configure TCC flash behaviour.
struct PANJA_PACKED FunctionTccSetFlashSettings {
    byte_t EnableLEDs; ///< 0 = LEDs off, 1 = LEDs on.
};
static_assert(sizeof(FunctionTccSetFlashSettings) == 1, "FunctionTccSetFlashSettings must be 1 byte");

/// FUNCTION_CODE_TCC_STATUS_UPDATE — current port status from TCC.
struct PANJA_PACKED FunctionTccStatusUpdate {
    byte_t Port;             ///< Port number.
    byte_t FlashStatus;      ///< Flash status.
    byte_t FifoFullHalfFull; ///< FIFO level indicator.
    byte_t FifoStatus;       ///< TccFifoStatus.
    byte_t StateMessage;     ///< TccIrStatusType.
    byte_t State;            ///< TccStateType.
    byte_t Error;            ///< TccErrorCode.
};
static_assert(sizeof(FunctionTccStatusUpdate) == 7, "FunctionTccStatusUpdate must be 7 bytes");
static_assert(offsetof(FunctionTccStatusUpdate, Port)             == 0);
static_assert(offsetof(FunctionTccStatusUpdate, FlashStatus)      == 1);
static_assert(offsetof(FunctionTccStatusUpdate, FifoFullHalfFull) == 2);
static_assert(offsetof(FunctionTccStatusUpdate, FifoStatus)       == 3);
static_assert(offsetof(FunctionTccStatusUpdate, StateMessage)     == 4);
static_assert(offsetof(FunctionTccStatusUpdate, State)            == 5);
static_assert(offsetof(FunctionTccStatusUpdate, Error)            == 6);

// ===========================================================================
// RF receiver message payloads
// ===========================================================================

/// FUNCTION_CODE_RF_CHANNEL_PRESS / CHANNEL_RELEASE — channel ID only.
struct PANJA_PACKED FunctionRfChannel {
    byte_t ChannelID;
};
static_assert(sizeof(FunctionRfChannel) == 1, "FunctionRfChannel must be 1 byte");

/// Extended variant with an extra unknown byte (channel press with extra data).
struct PANJA_PACKED FunctionRfChannelEx {
    byte_t ChannelID;
    byte_t unknown;
};
static_assert(sizeof(FunctionRfChannelEx) == 2, "FunctionRfChannelEx must be 2 bytes");
static_assert(offsetof(FunctionRfChannelEx, ChannelID) == 0);
static_assert(offsetof(FunctionRfChannelEx, unknown)   == 1);

/// FUNCTION_CODE_RF_GET_SETTINGS response.
struct PANJA_PACKED FunctionRfSettings {
    byte_t   DebugMode;      ///< 0 = off, 1 = on.
    byte_t   ScanTimer;      ///< Scan frequency (MIN_RF_SCAN_TIMER .. MAX).
    byte_t   QuietTimer;     ///< Quiet time.
    byte_t   ActivityTimer;  ///< Activity timer.
    ushort_t GarbageTimer;   ///< Garbage filter timer.
};
static_assert(sizeof(FunctionRfSettings) == 6, "FunctionRfSettings must be 6 bytes");
static_assert(offsetof(FunctionRfSettings, DebugMode)     == 0);
static_assert(offsetof(FunctionRfSettings, ScanTimer)     == 1);
static_assert(offsetof(FunctionRfSettings, QuietTimer)    == 2);
static_assert(offsetof(FunctionRfSettings, ActivityTimer) == 3);
static_assert(offsetof(FunctionRfSettings, GarbageTimer)  == 4);

/// FUNCTION_CODE_RF_DEBUG_MODE — enable/disable debug mode.
struct PANJA_PACKED FunctionRfDebugMode {
    byte_t DebugMode; ///< 0 = off, 1 = on (do not use in production).
};
static_assert(sizeof(FunctionRfDebugMode) == 1, "FunctionRfDebugMode must be 1 byte");

/// FUNCTION_CODE_RF_SET_SCAN / SET_QUIET / SET_ACTIVITY — single byte timer.
struct PANJA_PACKED FunctionRfSetByte {
    byte_t Value;
};
static_assert(sizeof(FunctionRfSetByte) == 1, "FunctionRfSetByte must be 1 byte");

/// FUNCTION_CODE_RF_SET_GARBAGE — 16-bit garbage timer.
struct PANJA_PACKED FunctionRfSetGarbage {
    ushort_t GarbageTimer;
};
static_assert(sizeof(FunctionRfSetGarbage) == 2, "FunctionRfSetGarbage must be 2 bytes");

/// FUNCTION_CODE_RF_LED_FEEDBACK — LED feedback settings.
struct PANJA_PACKED FunctionRfLedFeedback {
    byte_t   LEDOnLevel;    ///< Brightness when LED is on (0..255).
    byte_t   LEDOffLevel;   ///< Brightness when LED is off (0..255).
    ushort_t OnTime;        ///< Time LED stays on in ms.
    ushort_t OffTime;       ///< Time LED stays off in ms.
};
static_assert(sizeof(FunctionRfLedFeedback) == 6, "FunctionRfLedFeedback must be 6 bytes");
static_assert(offsetof(FunctionRfLedFeedback, LEDOnLevel)  == 0);
static_assert(offsetof(FunctionRfLedFeedback, LEDOffLevel) == 1);
static_assert(offsetof(FunctionRfLedFeedback, OnTime)      == 2);
static_assert(offsetof(FunctionRfLedFeedback, OffTime)     == 4);

// ===========================================================================
// MLC (Multi-Load Controller) message payloads
// ===========================================================================

/// FUNCTION_CODE_MLC_BASIC_STATUS / SD10 status — basic switch state.
struct PANJA_PACKED FunctionMlcBasicStatus {
    byte_t Brightness;     ///< Current brightness 0..100.
    byte_t ButtonState;    ///< ButtonPressState.
    byte_t ButtonAttached; ///< ButtonAttachedState.
    byte_t LEDLevel;       ///< LED brightness 0..255.
};
static_assert(sizeof(FunctionMlcBasicStatus) == 4, "FunctionMlcBasicStatus must be 4 bytes");
static_assert(offsetof(FunctionMlcBasicStatus, Brightness)     == 0);
static_assert(offsetof(FunctionMlcBasicStatus, ButtonState)    == 1);
static_assert(offsetof(FunctionMlcBasicStatus, ButtonAttached) == 2);
static_assert(offsetof(FunctionMlcBasicStatus, LEDLevel)       == 3);

/// FUNCTION_CODE_MLC_GET_STATUS request — no data payload.
struct PANJA_PACKED FunctionMlcGetStatus {
    byte_t IncludeConfiguration; ///< 1 = include configuration in response.
};
static_assert(sizeof(FunctionMlcGetStatus) == 1, "FunctionMlcGetStatus must be 1 byte");

/// FUNCTION_CODE_MLC_GOTO_LEVEL — ramp to a target brightness.
struct PANJA_PACKED FunctionMlcGotoLevel {
    byte_t   TargetLevel;           ///< 0..100 brightness; >100 = stop ramp.
    byte_t   EnableTargetFeedback;  ///< GotoLevelTargetFeedback.
    byte_t   DefaultRampRate;       ///< 1 = use default ramp rate.
    ushort_t RampTimeSeconds;       ///< Override ramp time in seconds.
    ushort_t RampTimeMilliseconds;  ///< Override ramp sub-second portion.
};
static_assert(sizeof(FunctionMlcGotoLevel) == 7, "FunctionMlcGotoLevel must be 7 bytes");
static_assert(offsetof(FunctionMlcGotoLevel, TargetLevel)          == 0);
static_assert(offsetof(FunctionMlcGotoLevel, EnableTargetFeedback) == 1);
static_assert(offsetof(FunctionMlcGotoLevel, DefaultRampRate)      == 2);
static_assert(offsetof(FunctionMlcGotoLevel, RampTimeSeconds)      == 3);
static_assert(offsetof(FunctionMlcGotoLevel, RampTimeMilliseconds) == 5);

/// FUNCTION_CODE_MLC_CONFIGURE_FLASH — save flash configuration.
struct PANJA_PACKED FunctionMlcConfigureFlash {
    byte_t DimRate;    ///< Ramp rate in tenths of seconds per step.
    byte_t HoldDelay;  ///< Hold time in tenths of seconds.
    byte_t MaxOnLoad;  ///< Maximum triac value.
    byte_t MinOnLoad;  ///< Minimum triac value.
    byte_t LoadType;   ///< ConfigureLoadType.
};
static_assert(sizeof(FunctionMlcConfigureFlash) == 5, "FunctionMlcConfigureFlash must be 5 bytes");
static_assert(offsetof(FunctionMlcConfigureFlash, DimRate)   == 0);
static_assert(offsetof(FunctionMlcConfigureFlash, HoldDelay) == 1);
static_assert(offsetof(FunctionMlcConfigureFlash, MaxOnLoad) == 2);
static_assert(offsetof(FunctionMlcConfigureFlash, MinOnLoad) == 3);
static_assert(offsetof(FunctionMlcConfigureFlash, LoadType)  == 4);

/// FUNCTION_CODE_MLC_CONFIGURE_RAM — same fields as flash config.
struct PANJA_PACKED FunctionMlcConfigureRam {
    byte_t DimRate;
    byte_t HoldDelay;
    byte_t MaxOnLoad;
    byte_t MinOnLoad;
    byte_t LoadType;
};
static_assert(sizeof(FunctionMlcConfigureRam) == 5, "FunctionMlcConfigureRam must be 5 bytes");

/// FUNCTION_CODE_MLC_REMOTE_PRESS — simulate a button event.
struct PANJA_PACKED FunctionMlcRemotePress {
    byte_t PressState; ///< RemotePressState.
};
static_assert(sizeof(FunctionMlcRemotePress) == 1, "FunctionMlcRemotePress must be 1 byte");

/// FUNCTION_CODE_*_LED — set LED brightness.
/// Used by SD10, SW10, DMS, SB1/SB2 (and others).
struct PANJA_PACKED FunctionLed {
    byte_t LEDLevel; ///< 0..255 brightness (0 = off, 255 = full on).
};
static_assert(sizeof(FunctionLed) == 1, "FunctionLed must be 1 byte");

// ===========================================================================
// SD10 (dimmer) message payloads
// ===========================================================================

/// FUNCTION_CODE_SD10_GOTO_LEVEL — ramp SD10 to a brightness level.
struct PANJA_PACKED FunctionSd10GotoLevel {
    byte_t   TargetLevel;           ///< 0..100.
    byte_t   EnableTargetFeedback;  ///< GotoLevelTargetFeedback.
    byte_t   DefaultRampRate;       ///< 1 = use default.
    byte_t   RampMultiplier;        ///< Scaling factor.
};
static_assert(sizeof(FunctionSd10GotoLevel) == 4, "FunctionSd10GotoLevel must be 4 bytes");
static_assert(offsetof(FunctionSd10GotoLevel, TargetLevel)          == 0);
static_assert(offsetof(FunctionSd10GotoLevel, EnableTargetFeedback) == 1);
static_assert(offsetof(FunctionSd10GotoLevel, DefaultRampRate)      == 2);
static_assert(offsetof(FunctionSd10GotoLevel, RampMultiplier)       == 3);

/// FUNCTION_CODE_SD10_STATUS response — full dimmer state.
struct PANJA_PACKED FunctionSd10Status {
    byte_t Brightness;      ///< Current brightness 0..100.
    byte_t ButtonState;     ///< ButtonPressState.
    byte_t ButtonAttached;  ///< ButtonAttachedState.
    byte_t LEDLevel;        ///< LED brightness 0..255.
};
static_assert(sizeof(FunctionSd10Status) == 4, "FunctionSd10Status must be 4 bytes");
static_assert(offsetof(FunctionSd10Status, Brightness)     == 0);
static_assert(offsetof(FunctionSd10Status, ButtonState)    == 1);
static_assert(offsetof(FunctionSd10Status, ButtonAttached) == 2);
static_assert(offsetof(FunctionSd10Status, LEDLevel)       == 3);

/// FUNCTION_CODE_SD10_CONFIGURE_FLASH / SW10_CONFIGURE_FLASH.
struct PANJA_PACKED FunctionSd10ConfigureFlash {
    byte_t DimRate;
    byte_t HoldDelay;
    byte_t MaxOnLoad;
    byte_t MinOnLoad;
    byte_t LoadType;
};
static_assert(sizeof(FunctionSd10ConfigureFlash) == 5, "FunctionSd10ConfigureFlash must be 5 bytes");

/// FUNCTION_CODE_SD10_CONFIGURE_RAM.
struct PANJA_PACKED FunctionSd10ConfigureRam {
    byte_t DimRate;
    byte_t HoldDelay;
    byte_t MaxOnLoad;
    byte_t MinOnLoad;
    byte_t LoadType;
};
static_assert(sizeof(FunctionSd10ConfigureRam) == 5, "FunctionSd10ConfigureRam must be 5 bytes");

/// FUNCTION_CODE_SD10_REMOTE_PRESS — simulate button event on dimmer.
struct PANJA_PACKED FunctionSd10RemotePress {
    byte_t ButtonState; ///< ButtonPressState.
};
static_assert(sizeof(FunctionSd10RemotePress) == 1, "FunctionSd10RemotePress must be 1 byte");

/// FUNCTION_CODE_SD10_CONFIGURE_ATTACH / SW10_CONFIGURE_ATTACH.
struct PANJA_PACKED FunctionSd10ConfigureAttach {
    byte_t ButtonAttached; ///< ButtonAttachedState.
    byte_t LEDLevel;       ///< LED brightness when attached.
    byte_t Brightness;     ///< Current switch brightness.
    byte_t ButtonAttached2;///< Secondary attached flag.
};
static_assert(sizeof(FunctionSd10ConfigureAttach) == 4, "FunctionSd10ConfigureAttach must be 4 bytes");
static_assert(offsetof(FunctionSd10ConfigureAttach, ButtonAttached)  == 0);
static_assert(offsetof(FunctionSd10ConfigureAttach, LEDLevel)        == 1);
static_assert(offsetof(FunctionSd10ConfigureAttach, Brightness)      == 2);
static_assert(offsetof(FunctionSd10ConfigureAttach, ButtonAttached2) == 3);

/// FUNCTION_CODE_SD10_SPECIAL_RAMP — custom ramp profile.
struct PANJA_PACKED FunctionSd10SpecialRamp {
    byte_t TargetLevel;          ///< Target brightness 0..100.
    byte_t RampTime;             ///< Ramp time in tenths of seconds.
    byte_t EnableTargetFeedback; ///< GotoLevelTargetFeedback.
    byte_t RampMultiplier;       ///< Scaling factor.
};
static_assert(sizeof(FunctionSd10SpecialRamp) == 4, "FunctionSd10SpecialRamp must be 4 bytes");
static_assert(offsetof(FunctionSd10SpecialRamp, TargetLevel)          == 0);
static_assert(offsetof(FunctionSd10SpecialRamp, RampTime)             == 1);
static_assert(offsetof(FunctionSd10SpecialRamp, EnableTargetFeedback) == 2);
static_assert(offsetof(FunctionSd10SpecialRamp, RampMultiplier)       == 3);

/// FUNCTION_CODE_SD10_CONFIGURE_LED — configure LED appearance.
struct PANJA_PACKED FunctionSd10ConfigureLed {
    byte_t LEDOffLevel;   ///< LED brightness when switch is off.
    byte_t LEDOnLevel;    ///< LED brightness when switch is on.
};
static_assert(sizeof(FunctionSd10ConfigureLed) == 2, "FunctionSd10ConfigureLed must be 2 bytes");
static_assert(offsetof(FunctionSd10ConfigureLed, LEDOffLevel) == 0);
static_assert(offsetof(FunctionSd10ConfigureLed, LEDOnLevel)  == 1);

// ===========================================================================
// SW10 (1-button switch) message payloads
// ===========================================================================

/// FUNCTION_CODE_SW10_STATUS response.
struct PANJA_PACKED FunctionSw10Status {
    byte_t ButtonState;    ///< ButtonPressState.
    byte_t ButtonAttached; ///< ButtonAttachedState.
    byte_t LEDLevel;       ///< LED brightness 0..255.
};
static_assert(sizeof(FunctionSw10Status) == 3, "FunctionSw10Status must be 3 bytes");
static_assert(offsetof(FunctionSw10Status, ButtonState)    == 0);
static_assert(offsetof(FunctionSw10Status, ButtonAttached) == 1);
static_assert(offsetof(FunctionSw10Status, LEDLevel)       == 2);

/// FUNCTION_CODE_SW10_GOTO_STATE — turn switch on or off.
struct PANJA_PACKED FunctionSw10GotoState {
    byte_t TargetState; ///< GotoStateType: Off=0, On=1.
};
static_assert(sizeof(FunctionSw10GotoState) == 1, "FunctionSw10GotoState must be 1 byte");

/// FUNCTION_CODE_SW10_CONFIGURE_LED — configure switch LED levels.
struct PANJA_PACKED FunctionSw10ConfigureLed {
    byte_t LEDOffLevel; ///< LED brightness when switch is off.
    byte_t LEDOnLevel;  ///< LED brightness when switch is on.
};
static_assert(sizeof(FunctionSw10ConfigureLed) == 2, "FunctionSw10ConfigureLed must be 2 bytes");
static_assert(offsetof(FunctionSw10ConfigureLed, LEDOffLevel) == 0);
static_assert(offsetof(FunctionSw10ConfigureLed, LEDOnLevel)  == 1);

// ===========================================================================
// DMS (display keypad) message payloads
// ===========================================================================

/// FUNCTION_CODE_DMS_KEY_STATE response — key mask for early DMS firmware.
struct PANJA_PACKED FunctionDmsKeyState {
    ushort_t KeyMask; ///< Bitmask of currently pressed keys (big-endian).
};
static_assert(sizeof(FunctionDmsKeyState) == 2, "FunctionDmsKeyState must be 2 bytes");

/// FUNCTION_CODE_DMS_KEY_STATE response — extended version (v3.16+ firmware).
struct PANJA_PACKED FunctionDmsKeyStateEx {
    ushort_t KeyMask;     ///< Bitmask of currently pressed keys.
    ushort_t ReleaseMask; ///< Bitmask of recently released key + always-set bit.
};
static_assert(sizeof(FunctionDmsKeyStateEx) == 4, "FunctionDmsKeyStateEx must be 4 bytes");
static_assert(offsetof(FunctionDmsKeyStateEx, KeyMask)     == 0);
static_assert(offsetof(FunctionDmsKeyStateEx, ReleaseMask) == 2);

/// FUNCTION_CODE_DMS_TEMPERATURE — temperature reading.
struct PANJA_PACKED FunctionDmsTemperature {
    ushort_t Celsius;      ///< Raw temperature in Celsius * 10.
    byte_t   Compensation; ///< Calibration offset.
};
static_assert(sizeof(FunctionDmsTemperature) == 3, "FunctionDmsTemperature must be 3 bytes");
static_assert(offsetof(FunctionDmsTemperature, Celsius)      == 0);
static_assert(offsetof(FunctionDmsTemperature, Compensation) == 2);

/// Extended temperature with extra unknown byte.
struct PANJA_PACKED FunctionDmsTemperatureEx {
    FunctionDmsTemperature BasicTemperature;
    byte_t                 unknown;
};
static_assert(sizeof(FunctionDmsTemperatureEx) == 4, "FunctionDmsTemperatureEx must be 4 bytes");
static_assert(offsetof(FunctionDmsTemperatureEx, BasicTemperature) == 0);
static_assert(offsetof(FunctionDmsTemperatureEx, unknown)          == 3);

/// FUNCTION_CODE_DMS_FILL_SCREEN — fill the display with a pattern.
struct PANJA_PACKED FunctionDmsFillScreen {
    byte_t Pattern; ///< 0=clear, 15=thick stripes, 255=black.
};
static_assert(sizeof(FunctionDmsFillScreen) == 1, "FunctionDmsFillScreen must be 1 byte");

/// FUNCTION_CODE_DMS_WRITE_MEMORY — write raw display memory.
struct PANJA_PACKED FunctionDmsWriteMemory {
    ushort_t Address; ///< Starting memory address.
    byte_t   Length;  ///< Number of bytes to write.
};
static_assert(sizeof(FunctionDmsWriteMemory) == 3, "FunctionDmsWriteMemory must be 3 bytes");
static_assert(offsetof(FunctionDmsWriteMemory, Address) == 0);
static_assert(offsetof(FunctionDmsWriteMemory, Length)  == 2);

/// FUNCTION_CODE_DMS_BARGRAPH_MODE — define a bargraph widget.
/// Followed by NUL-terminated bargraph title string.
struct PANJA_PACKED FunctionDmsBargraphMode {
    ushort_t BargraphID;   ///< Unique bargraph identifier (returned in status).
    byte_t   BargraphMode; ///< Graph type (DMS_BARGRAPH_MODE only).
    ushort_t FontAddress;  ///< Font address (normally 0).
    ushort_t LowerLimit;   ///< Lower graph limit.
    ushort_t HighLimit;    ///< Upper graph limit.
    ushort_t StartValue;   ///< Initial value.
    ushort_t Increment;    ///< Up/down step size.
};
static_assert(sizeof(FunctionDmsBargraphMode) == 13, "FunctionDmsBargraphMode must be 13 bytes");
static_assert(offsetof(FunctionDmsBargraphMode, BargraphID)   == 0);
static_assert(offsetof(FunctionDmsBargraphMode, BargraphMode) == 2);
static_assert(offsetof(FunctionDmsBargraphMode, FontAddress)  == 3);
static_assert(offsetof(FunctionDmsBargraphMode, LowerLimit)   == 5);
static_assert(offsetof(FunctionDmsBargraphMode, HighLimit)    == 7);
static_assert(offsetof(FunctionDmsBargraphMode, StartValue)   == 9);
static_assert(offsetof(FunctionDmsBargraphMode, Increment)    == 11);

/// FUNCTION_CODE_DMS_BARGRAPH_MODE status header.
struct PANJA_PACKED FunctionDmsBargraphModeStatus {
    byte_t StatusType; ///< DMS_BARGRAPH_STATUS_* value.
};
static_assert(sizeof(FunctionDmsBargraphModeStatus) == 1, "FunctionDmsBargraphModeStatus must be 1 byte");

/// FUNCTION_CODE_DMS_SETUP_KEYPAD — keypad display configuration.
struct PANJA_PACKED FunctionDmsSetupKeypad {
    byte_t   BackLightTimeout;            ///< Seconds until backlight timeout.
    byte_t   UseInternalTimeTemp;         ///< TRUE = use built-in time/temp display.
    byte_t   MicGain;                     ///< Microphone gain.
    byte_t   TempFormat;                  ///< KeypadTempFormat.
    ushort_t MenuTimeout;                 ///< Seconds before menu timeout (0 = no timeout).
    byte_t   ListModeFont;                ///< Font char for list mode.
    byte_t   ListModeFontCenterJustify;   ///< 0 = left justify.
    byte_t   ListModeFontWordwrap;        ///< 0 = no wrap.
    byte_t   ListModeFontAutofont;        ///< 0 = no autofont.
    byte_t   OtherModesFont;             ///< Font char for other modes.
    byte_t   OtherModesFontCenterJustify;///< 0 = left justify.
    byte_t   OtherModesFontWordwrap;     ///< 0 = no wrap.
    byte_t   OtherModesFontAutofont;     ///< 0 = no autofont.
    ushort_t Font3;                       ///< Zero when not used.
    ushort_t Font4;                       ///< Zero when not used.
    byte_t   Ignore;                      ///< Set to zero.
};
static_assert(sizeof(FunctionDmsSetupKeypad) == 19, "FunctionDmsSetupKeypad must be 19 bytes");
static_assert(offsetof(FunctionDmsSetupKeypad, BackLightTimeout)          == 0);
static_assert(offsetof(FunctionDmsSetupKeypad, UseInternalTimeTemp)       == 1);
static_assert(offsetof(FunctionDmsSetupKeypad, MicGain)                   == 2);
static_assert(offsetof(FunctionDmsSetupKeypad, TempFormat)                == 3);
static_assert(offsetof(FunctionDmsSetupKeypad, MenuTimeout)               == 4);
static_assert(offsetof(FunctionDmsSetupKeypad, ListModeFont)              == 6);
static_assert(offsetof(FunctionDmsSetupKeypad, OtherModesFont)            == 10);
static_assert(offsetof(FunctionDmsSetupKeypad, Font3)                     == 14);
static_assert(offsetof(FunctionDmsSetupKeypad, Font4)                     == 16);
static_assert(offsetof(FunctionDmsSetupKeypad, Ignore)                    == 18);

// ===========================================================================
// IMS (intelligent multi-bus switch/keypad) message payloads
// ===========================================================================

/// FUNCTION_CODE_IMS_KEY_STATE — inbound key press/release event.
/// The IMS sends this packet when a key is pressed or released.
struct PANJA_PACKED FunctionImsKeyState {
    byte_t KeyMask;     ///< Bitmask of currently pressed keys.
    byte_t LedLevel;    ///< Current LED brightness level.
    byte_t ReleaseMask; ///< Bitmask of keys recently released.
};
static_assert(sizeof(FunctionImsKeyState) == 3, "FunctionImsKeyState must be 3 bytes");
static_assert(offsetof(FunctionImsKeyState, KeyMask)     == 0);
static_assert(offsetof(FunctionImsKeyState, LedLevel)    == 1);
static_assert(offsetof(FunctionImsKeyState, ReleaseMask) == 2);

/// FUNCTION_CODE_IMS_SETUP_KEYPAD — IMS display configuration.
struct PANJA_PACKED FunctionImsSetupKeypad {
    byte_t   KeyUp;           ///< Key assignment for up.
    byte_t   KeyDown;         ///< Key assignment for down.
    byte_t   KeyEnter;        ///< Key assignment for enter.
    byte_t   Contrast;        ///< Display contrast 0..255.
    byte_t   MicGainKey;      ///< Key assignment for mic gain.
    byte_t   BackLightTimeout;///< Seconds until backlight timeout.
    byte_t   TempKey;         ///< Key assignment for temperature.
    byte_t   MicGain;         ///< Microphone gain.
    byte_t   TempFormat;      ///< KeypadTempFormat.
    ushort_t DefaultFont;     ///< Default font character address.
    ushort_t DefaultIconList; ///< Default icon list address.
    ushort_t MenuTimeout;     ///< Seconds before menu timeout (0 = no timeout).
};
static_assert(sizeof(FunctionImsSetupKeypad) == 15, "FunctionImsSetupKeypad must be 15 bytes");
static_assert(offsetof(FunctionImsSetupKeypad, KeyUp)           == 0);
static_assert(offsetof(FunctionImsSetupKeypad, KeyDown)         == 1);
static_assert(offsetof(FunctionImsSetupKeypad, KeyEnter)        == 2);
static_assert(offsetof(FunctionImsSetupKeypad, Contrast)        == 3);
static_assert(offsetof(FunctionImsSetupKeypad, MicGainKey)      == 4);
static_assert(offsetof(FunctionImsSetupKeypad, BackLightTimeout)== 5);
static_assert(offsetof(FunctionImsSetupKeypad, TempKey)         == 6);
static_assert(offsetof(FunctionImsSetupKeypad, MicGain)         == 7);
static_assert(offsetof(FunctionImsSetupKeypad, TempFormat)      == 8);
static_assert(offsetof(FunctionImsSetupKeypad, DefaultFont)     == 9);
static_assert(offsetof(FunctionImsSetupKeypad, DefaultIconList) == 11);
static_assert(offsetof(FunctionImsSetupKeypad, MenuTimeout)     == 13);

// ===========================================================================
// SB1/SB2 message payloads
// ===========================================================================

/// FUNCTION_CODE_SB_KEY_STATE — button key state for SB1/SB2.
/// Followed by variable-length LED level array.
struct PANJA_PACKED FunctionSbKeyState {
    byte_t KeyMask; ///< Bitmask of keys currently pressed.
};
static_assert(sizeof(FunctionSbKeyState) == 1, "FunctionSbKeyState must be 1 byte");

// ===========================================================================
// AMP8 (8-channel amplifier) message payloads
// ===========================================================================

/// FUNCTION_CODE_AMP8_MUTE — set the mute bitmask for all channels.
struct PANJA_PACKED FunctionAmp8Mute {
    byte_t Mute; ///< Bitmask: bit N=1 mutes mono channel N+1.
};
static_assert(sizeof(FunctionAmp8Mute) == 1, "FunctionAmp8Mute must be 1 byte");

/// FUNCTION_CODE_AMP8_SET_VOLUME — set volume for specified channels.
struct PANJA_PACKED FunctionAmp8Volume {
    byte_t Channel; ///< AMP_CHANNEL_ALL, stereo pair (1-4), or mono (5-12).
    byte_t Volume;  ///< Volume 1..255 (0 on power up = uses saved).
};
static_assert(sizeof(FunctionAmp8Volume) == 2, "FunctionAmp8Volume must be 2 bytes");
static_assert(offsetof(FunctionAmp8Volume, Channel) == 0);
static_assert(offsetof(FunctionAmp8Volume, Volume)  == 1);

/// FUNCTION_CODE_AMP8_GET_SETTINGS response — full amplifier state.
/// AMP8_STEREO_CHANNELS = 4, so Volume has 4*2 = 8 entries.
struct PANJA_PACKED FunctionAmp8Settings {
    byte_t Mute;       ///< Current mute bitmask.
    byte_t Volume[8];  ///< Volume for each of 8 channels (4 stereo pairs * 2).
};
static_assert(sizeof(FunctionAmp8Settings) == 9, "FunctionAmp8Settings must be 9 bytes");
static_assert(offsetof(FunctionAmp8Settings, Mute)   == 0);
static_assert(offsetof(FunctionAmp8Settings, Volume) == 1);

// ===========================================================================
// AS (audio switcher) message payloads
// ===========================================================================

/// FUNCTION_CODE_AS_GET_SETTINGS — request settings for a specific output.
struct PANJA_PACKED FunctionAsGetSettings {
    byte_t OutputChannel; ///< Output zone to query (AS_CHANNEL_ALL for all).
};
static_assert(sizeof(FunctionAsGetSettings) == 1, "FunctionAsGetSettings must be 1 byte");

/// Per-zone settings structure for FUNCTION_CODE_AS_SWITCH_INPUT,
/// FUNCTION_CODE_AS_SET_VOLUME, etc.
struct PANJA_PACKED FunctionAsSwitchInput {
    byte_t OutputChannel;  ///< Output zone.
    byte_t InputChannel;   ///< Input to connect (AS_CHANNEL_OFF or valid input).
};
static_assert(sizeof(FunctionAsSwitchInput) == 2, "FunctionAsSwitchInput must be 2 bytes");
static_assert(offsetof(FunctionAsSwitchInput, OutputChannel) == 0);
static_assert(offsetof(FunctionAsSwitchInput, InputChannel)  == 1);

/// FUNCTION_CODE_AS_SETTINGS response — complete zone settings.
struct PANJA_PACKED FunctionAsSettings {
    byte_t OutputChannel;   ///< Output zone.
    byte_t InputChannel[2]; ///< Left/right input channels.
    byte_t Volume;          ///< Zone volume 0..100.
    byte_t Balance;         ///< Zone balance.
    byte_t ChannelVolume[2];///< Individual channel volumes.
    byte_t Bass;            ///< Bass 0..100.
    byte_t Treble;          ///< Treble 0..100.
    byte_t Loudness;        ///< Loudness on/off.
    byte_t Mute[2];         ///< Left/right mute values 0..100.
};
static_assert(sizeof(FunctionAsSettings) == 12, "FunctionAsSettings must be 12 bytes");
static_assert(offsetof(FunctionAsSettings, OutputChannel)  == 0);
static_assert(offsetof(FunctionAsSettings, InputChannel)   == 1);
static_assert(offsetof(FunctionAsSettings, Volume)         == 3);
static_assert(offsetof(FunctionAsSettings, Balance)        == 4);
static_assert(offsetof(FunctionAsSettings, ChannelVolume)  == 5);
static_assert(offsetof(FunctionAsSettings, Bass)           == 7);
static_assert(offsetof(FunctionAsSettings, Treble)         == 8);
static_assert(offsetof(FunctionAsSettings, Loudness)       == 9);
static_assert(offsetof(FunctionAsSettings, Mute)           == 10);

/// FUNCTION_CODE_AS_RAMP_VOLUME — start/stop volume ramping.
struct PANJA_PACKED FunctionAsRampVolume {
    byte_t OutputChannel; ///< Zone to ramp (AS_CHANNEL_ALL or specific).
    byte_t TargetVolume;  ///< Target volume 0..100.
    byte_t RampState;     ///< AsRampVolume: Go=0, Stop=1.
};
static_assert(sizeof(FunctionAsRampVolume) == 3, "FunctionAsRampVolume must be 3 bytes");
static_assert(offsetof(FunctionAsRampVolume, OutputChannel) == 0);
static_assert(offsetof(FunctionAsRampVolume, TargetVolume)  == 1);
static_assert(offsetof(FunctionAsRampVolume, RampState)     == 2);

/// FUNCTION_CODE_AS_SET_ALL_VOLUMES element (one per zone in array).
struct PANJA_PACKED FunctionAsSetAllVolumes {
    byte_t Volume; ///< Volume for this zone 0..100.
};
static_assert(sizeof(FunctionAsSetAllVolumes) == 1, "FunctionAsSetAllVolumes must be 1 byte");

/// FUNCTION_CODE_AS_SWITCH_ALL_CHANNELS element (one per zone in array).
struct PANJA_PACKED FunctionAsSwitchAllChannels {
    byte_t InputChannel; ///< Input for this zone (AS_CHANNEL_OFF or valid input).
};
static_assert(sizeof(FunctionAsSwitchAllChannels) == 1, "FunctionAsSwitchAllChannels must be 1 byte");

/// EQ channel setting — used by kSetBalance, kSetBass, kSetTreble, kSetLoudness, kSetMute.
/// Value range: 0..100 for balance/bass/treble (50 = neutral); 0/1 for loudness; 0..100 for mute.
struct PANJA_PACKED FunctionAsEqSetting {
    byte_t OutputChannel; ///< Stereo zone (1-based).
    byte_t Value;         ///< New EQ value.
};
static_assert(sizeof(FunctionAsEqSetting) == 2, "FunctionAsEqSetting must be 2 bytes");
static_assert(offsetof(FunctionAsEqSetting, OutputChannel) == 0);
static_assert(offsetof(FunctionAsEqSetting, Value)         == 1);

/// AS8 signal sensing response — one byte for each mono input (8 total).
struct PANJA_PACKED FunctionAs8SignalSensing {
    byte_t Sensing[8]; ///< Signal level for each of 8 mono inputs.
};
static_assert(sizeof(FunctionAs8SignalSensing) == 8, "FunctionAs8SignalSensing must be 8 bytes");

/// AS16 signal sensing response — one byte for each mono input (16 total).
struct PANJA_PACKED FunctionAs16SignalSensing {
    byte_t Sensing[16]; ///< Signal level for each of 16 mono inputs.
};
static_assert(sizeof(FunctionAs16SignalSensing) == 16, "FunctionAs16SignalSensing must be 16 bytes");

// ===========================================================================
// RL6 (relay box) message payloads
// ===========================================================================

/// FUNCTION_CODE_RL_SET_STATE / GET_STATE — relay state bitmask.
struct PANJA_PACKED FunctionRlState {
    byte_t RelayState; ///< Bitmask: bit N=1 means relay N+1 is on.
};
static_assert(sizeof(FunctionRlState) == 1, "FunctionRlState must be 1 byte");

// ===========================================================================
// IN7 (7-contact binary input module) message payloads
// ===========================================================================

/// FUNCTION_CODE_IN7_CONTACT_STATE — contact bitmask (FC=0x02).
/// Bit 0 (LSB) = contact 1; bit 6 = contact 7.  A '1' means the contact is
/// closed (active); '0' means open.
struct PANJA_PACKED FunctionIN7ContactState {
    byte_t States; ///< Bitmask: bit N=1 means contact N+1 is closed.
};
static_assert(sizeof(FunctionIN7ContactState) == 1, "FunctionIN7ContactState must be 1 byte");

// ===========================================================================
// MSP (multi-switch panel) message payloads
// ===========================================================================

/// Single LED state (used inside MSP structures).
struct PANJA_PACKED FunctionMspLed {
    byte_t Led; ///< Bitmask of LED states (LSB = first LED).
};
static_assert(sizeof(FunctionMspLed) == 1, "FunctionMspLed must be 1 byte");

/// FUNCTION_CODE_MSP_SET_BUTTON_LEDS — LED bitmask array.
/// MSP_BUTTONS=32, so Leds has 32/8=4 entries.
struct PANJA_PACKED FunctionMspButtonLeds {
    FunctionMspLed Leds[4]; ///< 4 bytes: one per 8-button group.
};
static_assert(sizeof(FunctionMspButtonLeds) == 4, "FunctionMspButtonLeds must be 4 bytes");

/// Setup struct embedded in FunctionMspState.
/// MSP_LEDGROUPS=3, so LedGroup has 3 entries.
struct PANJA_PACKED FunctionMspSetup {
    FunctionMspButtonLeds ButtonLeds;    ///< Button LED states.
    FunctionMspLed        LedGroup[3];  ///< MSP_LEDGROUPS=3 LED groups.
    byte_t                LedBrightness;///< Brightness for all LEDs 0..255.
};
static_assert(sizeof(FunctionMspSetup) == 8, "FunctionMspSetup must be 8 bytes");
static_assert(offsetof(FunctionMspSetup, ButtonLeds)    == 0);
static_assert(offsetof(FunctionMspSetup, LedGroup)      == 4);
static_assert(offsetof(FunctionMspSetup, LedBrightness) == 7);

/// FUNCTION_CODE_MSP_GET_STATE response — full MSP state.
/// ButtonState bitmask: bit N=1 means button N+1 is pressed.
/// MSP_BUTTONS=32, so Buttons has 32/8=4 entries.
struct PANJA_PACKED FunctionMspState {
    FunctionMspLed  Buttons[4]; ///< Button state bitmask (4 bytes).
    FunctionMspSetup State;     ///< Current setup state.
};
static_assert(sizeof(FunctionMspState) == 12, "FunctionMspState must be 12 bytes");
static_assert(offsetof(FunctionMspState, Buttons) == 0);
static_assert(offsetof(FunctionMspState, State)   == 4);

// ===========================================================================
// IRIN message payloads
// ===========================================================================

/// FUNCTION_CODE_IRIN_DATASTART / DATASTOP — IR receive data.
struct PANJA_PACKED FunctionIrinData {
    byte_t Zone; ///< IRIN zone 1..IRIN_INPUTS.
    byte_t Data; ///< IR byte received.
};
static_assert(sizeof(FunctionIrinData) == 2, "FunctionIrinData must be 2 bytes");
static_assert(offsetof(FunctionIrinData, Zone) == 0);
static_assert(offsetof(FunctionIrinData, Data) == 1);

/// FUNCTION_CODE_MINIR_DATASTART / DATASTOP — mini IR receive data.
struct PANJA_PACKED FunctionMinirData {
    byte_t Data; ///< IR byte received.
};
static_assert(sizeof(FunctionMinirData) == 1, "FunctionMinirData must be 1 byte");

// ===========================================================================
// IROUT message payloads
// ===========================================================================

/// FUNCTION_CODE_IROUT_PULSE_CODE — send IR code on IROUT port.
struct PANJA_PACKED FunctionIroutPulseCode {
    byte_t   Output;         ///< 000PPPPG: bits 1-4=port, bit 0=generator.
    byte_t   Duration;       ///< Repeat duration in 100ths of seconds.
    byte_t   Carrier;        ///< Carrier frequency (0=none, 255=inverted).
    byte_t   Subnet;         ///< Subnet of device (for lookup).
    byte_t   Node;           ///< Node of device (for lookup).
    byte_t   ZoneID;         ///< Child zone on IROUT device.
    byte_t   Generator;      ///< 1-based generator reference.
    byte_t   ContinuousSend; ///< If set, sends continuously until stopped.
    byte_t   Filler;         ///< Reserved, must be zero.
};
static_assert(sizeof(FunctionIroutPulseCode) == 9, "FunctionIroutPulseCode must be 9 bytes");
static_assert(offsetof(FunctionIroutPulseCode, Output)         == 0);
static_assert(offsetof(FunctionIroutPulseCode, Duration)       == 1);
static_assert(offsetof(FunctionIroutPulseCode, Carrier)        == 2);
static_assert(offsetof(FunctionIroutPulseCode, Subnet)         == 3);
static_assert(offsetof(FunctionIroutPulseCode, Node)           == 4);
static_assert(offsetof(FunctionIroutPulseCode, ZoneID)         == 5);
static_assert(offsetof(FunctionIroutPulseCode, Generator)      == 6);
static_assert(offsetof(FunctionIroutPulseCode, ContinuousSend) == 7);
static_assert(offsetof(FunctionIroutPulseCode, Filler)         == 8);

// ===========================================================================
// IN5 (5-input contact box) message payloads
// ===========================================================================

/// FUNCTION_CODE_IN5_STATE — contact input states.
struct PANJA_PACKED FunctionIn5State {
    byte_t InputState; ///< Bitmask: bit N=1 means contact N+1 is closed.
};
static_assert(sizeof(FunctionIn5State) == 1, "FunctionIn5State must be 1 byte");

// ===========================================================================
// Apex Destiny 6100 security-panel message payloads
// ===========================================================================
// The Apex 6100 uses RS-232 serial passthrough (no fixed binary struct).
// Inbound zone events (FC=kSerialData, 0x04) carry raw ASCII bytes:
//   [0x00][ACCT(4)][MT(2)][ZONE_HEX(3)][EXTRA(9)][CSUM(2)][\r\n] = 23 bytes
// No packed struct is defined; callers receive the raw byte vector from
// ExtractApex6100Payload and decode it by character position.
// ===========================================================================

} // namespace panja

#undef PANJA_PACKED
