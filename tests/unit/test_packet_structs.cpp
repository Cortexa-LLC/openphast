// =============================================================================
// tests/unit/test_packet_structs.cpp
// Comprehensive unit tests for panja packet struct layouts.
//
// These tests verify:
//   1. sizeof() matches the original PanjaDriver.h layout exactly
//   2. offsetof() for every field matches expected wire position
//   3. Protocol enum values match the original constants
//   4. Protocol constants have correct values
//
// static_assert() checks in packet.h catch size errors at compile time.
// The runtime tests here provide clearer diagnostics and verify field ordering.
// =============================================================================

#include <gtest/gtest.h>
#include <cstddef>
#include <cstdint>

#include "panja/packet.h"
#include "panja/device_types.h"
#include "panja/constants.h"

namespace panja::test {

// ---------------------------------------------------------------------------
// Addressing structs
// ---------------------------------------------------------------------------

TEST(IpxAddressLayout, SizeIs6) {
    static_assert(sizeof(IpxAddress) == 6);
    EXPECT_EQ(sizeof(IpxAddress), 6u);
}

TEST(IpxAddressLayout, FieldOffset) {
    EXPECT_EQ(offsetof(IpxAddress, id), 0u);
}

// ---------------------------------------------------------------------------
// Top-level packet header
// ---------------------------------------------------------------------------

TEST(PacketHeaderLayout, SizeIs14) {
    static_assert(sizeof(PacketHeader) == 14);
    EXPECT_EQ(sizeof(PacketHeader), 14u);
}

TEST(PacketHeaderLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketHeader, Length),             0u);
    EXPECT_EQ(offsetof(PacketHeader, OriginAddress),      2u);
    EXPECT_EQ(offsetof(PacketHeader, SequenceNumber),     8u);
    EXPECT_EQ(offsetof(PacketHeader, AckSequenceNumber),  10u);
    EXPECT_EQ(offsetof(PacketHeader, unknown),            12u);
    EXPECT_EQ(offsetof(PacketHeader, PacketType),         13u);
}

TEST(PacketMcuPresentLayout, SizeIs8) {
    static_assert(sizeof(PacketMcuPresent) == 8);
    EXPECT_EQ(sizeof(PacketMcuPresent), 8u);
}

TEST(PacketMcuPresentLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketMcuPresent, McuAddress), 0u);
    EXPECT_EQ(offsetof(PacketMcuPresent, Port),       6u);
}

TEST(PacketMcuAckLayout, SizeIs8) {
    static_assert(sizeof(PacketMcuAck) == 8);
    EXPECT_EQ(sizeof(PacketMcuAck), 8u);
}

TEST(PacketDeviceOfflineLayout, SizeIs4) {
    static_assert(sizeof(PacketDeviceOffline) == 4);
    EXPECT_EQ(sizeof(PacketDeviceOffline), 4u);
}

TEST(PacketDeviceOfflineLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketDeviceOffline, Subnet),  0u);
    EXPECT_EQ(offsetof(PacketDeviceOffline, Node),    1u);
    EXPECT_EQ(offsetof(PacketDeviceOffline, unknown), 2u);
    EXPECT_EQ(offsetof(PacketDeviceOffline, Type),    3u);
}

TEST(PacketLinkStateLayout, SizeIs18) {
    static_assert(sizeof(PacketLinkState) == 18);
    EXPECT_EQ(sizeof(PacketLinkState), 18u);
}

TEST(PacketLinkStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketLinkState, MessageLength), 0u);
    EXPECT_EQ(offsetof(PacketLinkState, unknown1),      1u);
    EXPECT_EQ(offsetof(PacketLinkState, unknown2),      2u);
    EXPECT_EQ(offsetof(PacketLinkState, unknown3),      3u);
    EXPECT_EQ(offsetof(PacketLinkState, ClientAddress), 4u);
    EXPECT_EQ(offsetof(PacketLinkState, McuAddress),    10u);
    EXPECT_EQ(offsetof(PacketLinkState, unknown4),      16u);
    EXPECT_EQ(offsetof(PacketLinkState, unknown5),      17u);
}

TEST(PacketLinkLayout, SizeIs1) {
    static_assert(sizeof(PacketLink) == 1);
    EXPECT_EQ(sizeof(PacketLink), 1u);
}

// ---------------------------------------------------------------------------
// Send/receive framing
// ---------------------------------------------------------------------------

TEST(PacketSendMessageLayout, SizeIs3) {
    static_assert(sizeof(PacketSendMessage) == 3);
    EXPECT_EQ(sizeof(PacketSendMessage), 3u);
}

TEST(PacketSendMessageLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketSendMessage, Priority),      0u);
    EXPECT_EQ(offsetof(PacketSendMessage, MessageLength), 1u);
    EXPECT_EQ(offsetof(PacketSendMessage, Domain),        2u);
}

TEST(PhastLinkPacketLayout, SizeIs3) {
    static_assert(sizeof(PhastLinkPacket) == 3);
    EXPECT_EQ(sizeof(PhastLinkPacket), 3u);
}

TEST(PhastSimplePacketLayout, SizeIs5) {
    static_assert(sizeof(PhastSimplePacket) == 5);
    EXPECT_EQ(sizeof(PhastSimplePacket), 5u);
}

TEST(PhastSimplePacketLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PhastSimplePacket, Flags),        0u);
    EXPECT_EQ(offsetof(PhastSimplePacket, Length),       1u);
    EXPECT_EQ(offsetof(PhastSimplePacket, PacketNumber), 2u);
    EXPECT_EQ(offsetof(PhastSimplePacket, Priority),     3u);
    EXPECT_EQ(offsetof(PhastSimplePacket, FunctionCode), 4u);
}

// ---------------------------------------------------------------------------
// Management messages
// ---------------------------------------------------------------------------

TEST(VersionIdLayout, SizeIs2) {
    static_assert(sizeof(VersionId) == 2);
    EXPECT_EQ(sizeof(VersionId), 2u);
}

TEST(FunctionVersionLayout, SizeIs13) {
    static_assert(sizeof(FunctionVersion) == 13);
    EXPECT_EQ(sizeof(FunctionVersion), 13u);
}

TEST(FunctionVersionLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionVersion, DeviceType), 0u);
    EXPECT_EQ(offsetof(FunctionVersion, Subnet),     1u);
    EXPECT_EQ(offsetof(FunctionVersion, Node),       2u);
    EXPECT_EQ(offsetof(FunctionVersion, Firmware),   3u);
    EXPECT_EQ(offsetof(FunctionVersion, Hardware),   5u);
    EXPECT_EQ(offsetof(FunctionVersion, NeuronID),   7u);
}

TEST(FunctionLinkStateLayout, SizeIs2) {
    static_assert(sizeof(FunctionLinkState) == 2);
    EXPECT_EQ(sizeof(FunctionLinkState), 2u);
}

TEST(FunctionLinkStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionLinkState, LinkState), 0u);
    EXPECT_EQ(offsetof(FunctionLinkState, LinkTimer), 1u);
}

TEST(FunctionNetworkHeartbeatLayout, SizeIs10) {
    static_assert(sizeof(FunctionNetworkHeartbeat) == 10);
    EXPECT_EQ(sizeof(FunctionNetworkHeartbeat), 10u);
}

TEST(FunctionNetworkHeartbeatLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, HeartBeatTiming),    0u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Month),              1u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Day),                2u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Year),               3u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Hour),               5u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Minute),             6u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Second),             7u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, DayOfWeek),          8u);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, OutsideTemperature), 9u);
}

TEST(FunctionGetHandshakeInformationLayout, SizeIs7) {
    static_assert(sizeof(FunctionGetHandshakeInformation) == 7);
    EXPECT_EQ(sizeof(FunctionGetHandshakeInformation), 7u);
}

TEST(FunctionGetHandshakeInformationLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, Flags),            0u);
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, MaxPackets),       1u);
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, TotalBufferBytes), 3u);
}

TEST(FunctionTransmitParametersLayout, SizeIs2) {
    static_assert(sizeof(FunctionTransmitParameters) == 2);
    EXPECT_EQ(sizeof(FunctionTransmitParameters), 2u);
}

TEST(ResetSubnetNodeLayout, SizeIs16) {
    static_assert(sizeof(ResetSubnetNode) == 16);
    EXPECT_EQ(sizeof(ResetSubnetNode), 16u);
}

TEST(ResetSubnetNodeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(ResetSubnetNode, SubnetStart), 0u);
    EXPECT_EQ(offsetof(ResetSubnetNode, NeuronStart), 1u);
    EXPECT_EQ(offsetof(ResetSubnetNode, Subnet),      7u);
    EXPECT_EQ(offsetof(ResetSubnetNode, Node),        8u);
    EXPECT_EQ(offsetof(ResetSubnetNode, SubnetEnd),   9u);
    EXPECT_EQ(offsetof(ResetSubnetNode, NeuronEnd),   10u);
}

// ---------------------------------------------------------------------------
// TCC (IR blaster) payloads
// ---------------------------------------------------------------------------

TEST(FunctionTccIrHeaderLayout, SizeIs9) {
    static_assert(sizeof(FunctionTccIrHeader) == 9);
    EXPECT_EQ(sizeof(FunctionTccIrHeader), 9u);
}

TEST(FunctionTccIrHeaderLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Control),     0u);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Carrier),     1u);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Duration),    3u);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, RepeatStart), 5u);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, RepeatEnd),   7u);
}

TEST(FunctionTccSendAmxLayout, SizeIs10) {
    static_assert(sizeof(FunctionTccSendAmx) == 10);
    EXPECT_EQ(sizeof(FunctionTccSendAmx), 10u);
}

TEST(FunctionTccSendAmxLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccSendAmx, ValidBytes), 0u);
    EXPECT_EQ(offsetof(FunctionTccSendAmx, Header),     1u);
}

TEST(FunctionTccLoadAmxLayout, SizeIs2) {
    static_assert(sizeof(FunctionTccLoadAmx) == 2);
    EXPECT_EQ(sizeof(FunctionTccLoadAmx), 2u);
}

TEST(FunctionTccSendAmxResponseLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccSendAmxResponse) == 1);
    EXPECT_EQ(sizeof(FunctionTccSendAmxResponse), 1u);
}

TEST(FunctionTccStopLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccStop) == 1);
    EXPECT_EQ(sizeof(FunctionTccStop), 1u);
}

TEST(FunctionTccStoppedLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccStopped) == 1);
    EXPECT_EQ(sizeof(FunctionTccStopped), 1u);
}

TEST(FunctionTccSetPolarityLayout, SizeIs2) {
    static_assert(sizeof(FunctionTccSetPolarity) == 2);
    EXPECT_EQ(sizeof(FunctionTccSetPolarity), 2u);
}

TEST(FunctionTccSetPolarityLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccSetPolarity, Polarity), 0u);
    EXPECT_EQ(offsetof(FunctionTccSetPolarity, Port),     1u);
}

TEST(FunctionTccSetFlashSettingsLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccSetFlashSettings) == 1);
    EXPECT_EQ(sizeof(FunctionTccSetFlashSettings), 1u);
}

TEST(FunctionTccStatusUpdateLayout, SizeIs7) {
    static_assert(sizeof(FunctionTccStatusUpdate) == 7);
    EXPECT_EQ(sizeof(FunctionTccStatusUpdate), 7u);
}

TEST(FunctionTccStatusUpdateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, Port),             0u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FlashStatus),      1u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FifoFullHalfFull), 2u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FifoStatus),       3u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, StateMessage),     4u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, State),            5u);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, Error),            6u);
}

// ---------------------------------------------------------------------------
// RF receiver payloads
// ---------------------------------------------------------------------------

TEST(FunctionRfChannelLayout, SizeIs1) {
    static_assert(sizeof(FunctionRfChannel) == 1);
    EXPECT_EQ(sizeof(FunctionRfChannel), 1u);
}

TEST(FunctionRfChannelExLayout, SizeIs2) {
    static_assert(sizeof(FunctionRfChannelEx) == 2);
    EXPECT_EQ(sizeof(FunctionRfChannelEx), 2u);
}

TEST(FunctionRfChannelExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfChannelEx, ChannelID), 0u);
    EXPECT_EQ(offsetof(FunctionRfChannelEx, unknown),   1u);
}

TEST(FunctionRfSettingsLayout, SizeIs6) {
    static_assert(sizeof(FunctionRfSettings) == 6);
    EXPECT_EQ(sizeof(FunctionRfSettings), 6u);
}

TEST(FunctionRfSettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfSettings, DebugMode),     0u);
    EXPECT_EQ(offsetof(FunctionRfSettings, ScanTimer),     1u);
    EXPECT_EQ(offsetof(FunctionRfSettings, QuietTimer),    2u);
    EXPECT_EQ(offsetof(FunctionRfSettings, ActivityTimer), 3u);
    EXPECT_EQ(offsetof(FunctionRfSettings, GarbageTimer),  4u);
}

TEST(FunctionRfDebugModeLayout, SizeIs1) {
    static_assert(sizeof(FunctionRfDebugMode) == 1);
    EXPECT_EQ(sizeof(FunctionRfDebugMode), 1u);
}

TEST(FunctionRfSetGarbageLayout, SizeIs2) {
    static_assert(sizeof(FunctionRfSetGarbage) == 2);
    EXPECT_EQ(sizeof(FunctionRfSetGarbage), 2u);
}

TEST(FunctionRfLedFeedbackLayout, SizeIs6) {
    static_assert(sizeof(FunctionRfLedFeedback) == 6);
    EXPECT_EQ(sizeof(FunctionRfLedFeedback), 6u);
}

TEST(FunctionRfLedFeedbackLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, LEDOnLevel),  0u);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, LEDOffLevel), 1u);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, OnTime),      2u);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, OffTime),     4u);
}

// ---------------------------------------------------------------------------
// MLC (Multi-Load Controller) payloads
// ---------------------------------------------------------------------------

TEST(FunctionMlcBasicStatusLayout, SizeIs4) {
    static_assert(sizeof(FunctionMlcBasicStatus) == 4);
    EXPECT_EQ(sizeof(FunctionMlcBasicStatus), 4u);
}

TEST(FunctionMlcBasicStatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, Brightness),     0u);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, ButtonState),    1u);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, ButtonAttached), 2u);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, LEDLevel),       3u);
}

TEST(FunctionMlcGetStatusLayout, SizeIs1) {
    static_assert(sizeof(FunctionMlcGetStatus) == 1);
    EXPECT_EQ(sizeof(FunctionMlcGetStatus), 1u);
}

TEST(FunctionMlcGotoLevelLayout, SizeIs7) {
    static_assert(sizeof(FunctionMlcGotoLevel) == 7);
    EXPECT_EQ(sizeof(FunctionMlcGotoLevel), 7u);
}

TEST(FunctionMlcGotoLevelLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, TargetLevel),          0u);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, EnableTargetFeedback), 1u);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, DefaultRampRate),      2u);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, RampTimeSeconds),      3u);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, RampTimeMilliseconds), 5u);
}

TEST(FunctionMlcConfigureFlashLayout, SizeIs5) {
    static_assert(sizeof(FunctionMlcConfigureFlash) == 5);
    EXPECT_EQ(sizeof(FunctionMlcConfigureFlash), 5u);
}

TEST(FunctionMlcConfigureFlashLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, DimRate),   0u);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, HoldDelay), 1u);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, MaxOnLoad), 2u);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, MinOnLoad), 3u);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, LoadType),  4u);
}

TEST(FunctionMlcRemotePressLayout, SizeIs1) {
    static_assert(sizeof(FunctionMlcRemotePress) == 1);
    EXPECT_EQ(sizeof(FunctionMlcRemotePress), 1u);
}

TEST(FunctionLedLayout, SizeIs1) {
    static_assert(sizeof(FunctionLed) == 1);
    EXPECT_EQ(sizeof(FunctionLed), 1u);
}

// ---------------------------------------------------------------------------
// SD10 (dimmer) payloads
// ---------------------------------------------------------------------------

TEST(FunctionSd10GotoLevelLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10GotoLevel) == 4);
    EXPECT_EQ(sizeof(FunctionSd10GotoLevel), 4u);
}

TEST(FunctionSd10GotoLevelLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, TargetLevel),          0u);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, EnableTargetFeedback), 1u);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, DefaultRampRate),      2u);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, RampMultiplier),       3u);
}

TEST(FunctionSd10StatusLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10Status) == 4);
    EXPECT_EQ(sizeof(FunctionSd10Status), 4u);
}

TEST(FunctionSd10StatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10Status, Brightness),     0u);
    EXPECT_EQ(offsetof(FunctionSd10Status, ButtonState),    1u);
    EXPECT_EQ(offsetof(FunctionSd10Status, ButtonAttached), 2u);
    EXPECT_EQ(offsetof(FunctionSd10Status, LEDLevel),       3u);
}

TEST(FunctionSd10ConfigureFlashLayout, SizeIs5) {
    static_assert(sizeof(FunctionSd10ConfigureFlash) == 5);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureFlash), 5u);
}

TEST(FunctionSd10ConfigureRamLayout, SizeIs5) {
    static_assert(sizeof(FunctionSd10ConfigureRam) == 5);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureRam), 5u);
}

TEST(FunctionSd10RemotePressLayout, SizeIs1) {
    static_assert(sizeof(FunctionSd10RemotePress) == 1);
    EXPECT_EQ(sizeof(FunctionSd10RemotePress), 1u);
}

TEST(FunctionSd10ConfigureAttachLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10ConfigureAttach) == 4);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureAttach), 4u);
}

TEST(FunctionSd10ConfigureAttachLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, ButtonAttached),  0u);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, LEDLevel),        1u);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, Brightness),      2u);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, ButtonAttached2), 3u);
}

TEST(FunctionSd10SpecialRampLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10SpecialRamp) == 4);
    EXPECT_EQ(sizeof(FunctionSd10SpecialRamp), 4u);
}

TEST(FunctionSd10ConfigureLedLayout, SizeIs2) {
    static_assert(sizeof(FunctionSd10ConfigureLed) == 2);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureLed), 2u);
}

TEST(FunctionSd10ConfigureLedLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10ConfigureLed, LEDOffLevel), 0u);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureLed, LEDOnLevel),  1u);
}

// ---------------------------------------------------------------------------
// SW10 (1-button switch) payloads
// ---------------------------------------------------------------------------

TEST(FunctionSw10StatusLayout, SizeIs3) {
    static_assert(sizeof(FunctionSw10Status) == 3);
    EXPECT_EQ(sizeof(FunctionSw10Status), 3u);
}

TEST(FunctionSw10StatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSw10Status, ButtonState),    0u);
    EXPECT_EQ(offsetof(FunctionSw10Status, ButtonAttached), 1u);
    EXPECT_EQ(offsetof(FunctionSw10Status, LEDLevel),       2u);
}

TEST(FunctionSw10GotoStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionSw10GotoState) == 1);
    EXPECT_EQ(sizeof(FunctionSw10GotoState), 1u);
}

TEST(FunctionSw10ConfigureLedLayout, SizeIs2) {
    static_assert(sizeof(FunctionSw10ConfigureLed) == 2);
    EXPECT_EQ(sizeof(FunctionSw10ConfigureLed), 2u);
}

TEST(FunctionSw10ConfigureLedLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSw10ConfigureLed, LEDOffLevel), 0u);
    EXPECT_EQ(offsetof(FunctionSw10ConfigureLed, LEDOnLevel),  1u);
}

// ---------------------------------------------------------------------------
// DMS (display keypad) payloads
// ---------------------------------------------------------------------------

TEST(FunctionDmsKeyStateLayout, SizeIs2) {
    static_assert(sizeof(FunctionDmsKeyState) == 2);
    EXPECT_EQ(sizeof(FunctionDmsKeyState), 2u);
}

TEST(FunctionDmsKeyStateExLayout, SizeIs4) {
    static_assert(sizeof(FunctionDmsKeyStateEx) == 4);
    EXPECT_EQ(sizeof(FunctionDmsKeyStateEx), 4u);
}

TEST(FunctionDmsKeyStateExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsKeyStateEx, KeyMask),     0u);
    EXPECT_EQ(offsetof(FunctionDmsKeyStateEx, ReleaseMask), 2u);
}

TEST(FunctionDmsTemperatureLayout, SizeIs3) {
    static_assert(sizeof(FunctionDmsTemperature) == 3);
    EXPECT_EQ(sizeof(FunctionDmsTemperature), 3u);
}

TEST(FunctionDmsTemperatureLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsTemperature, Celsius),      0u);
    EXPECT_EQ(offsetof(FunctionDmsTemperature, Compensation), 2u);
}

TEST(FunctionDmsTemperatureExLayout, SizeIs4) {
    static_assert(sizeof(FunctionDmsTemperatureEx) == 4);
    EXPECT_EQ(sizeof(FunctionDmsTemperatureEx), 4u);
}

TEST(FunctionDmsTemperatureExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsTemperatureEx, BasicTemperature), 0u);
    EXPECT_EQ(offsetof(FunctionDmsTemperatureEx, unknown),          3u);
}

TEST(FunctionDmsFillScreenLayout, SizeIs1) {
    static_assert(sizeof(FunctionDmsFillScreen) == 1);
    EXPECT_EQ(sizeof(FunctionDmsFillScreen), 1u);
}

TEST(FunctionDmsWriteMemoryLayout, SizeIs3) {
    static_assert(sizeof(FunctionDmsWriteMemory) == 3);
    EXPECT_EQ(sizeof(FunctionDmsWriteMemory), 3u);
}

TEST(FunctionDmsWriteMemoryLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsWriteMemory, Address), 0u);
    EXPECT_EQ(offsetof(FunctionDmsWriteMemory, Length),  2u);
}

TEST(FunctionDmsBargraphModeLayout, SizeIs13) {
    static_assert(sizeof(FunctionDmsBargraphMode) == 13);
    EXPECT_EQ(sizeof(FunctionDmsBargraphMode), 13u);
}

TEST(FunctionDmsBargraphModeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, BargraphID),   0u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, BargraphMode), 2u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, FontAddress),  3u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, LowerLimit),   5u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, HighLimit),    7u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, StartValue),   9u);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, Increment),    11u);
}

TEST(FunctionDmsBargraphModeStatusLayout, SizeIs1) {
    static_assert(sizeof(FunctionDmsBargraphModeStatus) == 1);
    EXPECT_EQ(sizeof(FunctionDmsBargraphModeStatus), 1u);
}

TEST(FunctionDmsSetupKeypadLayout, SizeIs19) {
    static_assert(sizeof(FunctionDmsSetupKeypad) == 19);
    EXPECT_EQ(sizeof(FunctionDmsSetupKeypad), 19u);
}

TEST(FunctionDmsSetupKeypadLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, BackLightTimeout),   0u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, UseInternalTimeTemp),1u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, MicGain),            2u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, TempFormat),         3u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, MenuTimeout),        4u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, ListModeFont),       6u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, OtherModesFont),     10u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Font3),              14u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Font4),              16u);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Ignore),             18u);
}

// ---------------------------------------------------------------------------
// IMS (intelligent multi-bus switch) payloads
// ---------------------------------------------------------------------------

TEST(FunctionImsSetupKeypadLayout, SizeIs15) {
    static_assert(sizeof(FunctionImsSetupKeypad) == 15);
    EXPECT_EQ(sizeof(FunctionImsSetupKeypad), 15u);
}

TEST(FunctionImsSetupKeypadLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyUp),           0u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyDown),         1u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyEnter),        2u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, Contrast),        3u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MicGainKey),      4u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, BackLightTimeout),5u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, TempKey),         6u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MicGain),         7u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, TempFormat),      8u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, DefaultFont),     9u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, DefaultIconList), 11u);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MenuTimeout),     13u);
}

// ---------------------------------------------------------------------------
// SB1/SB2 payloads
// ---------------------------------------------------------------------------

TEST(FunctionSbKeyStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionSbKeyState) == 1);
    EXPECT_EQ(sizeof(FunctionSbKeyState), 1u);
}

// ---------------------------------------------------------------------------
// AMP8 payloads
// ---------------------------------------------------------------------------

TEST(FunctionAmp8MuteLayout, SizeIs1) {
    static_assert(sizeof(FunctionAmp8Mute) == 1);
    EXPECT_EQ(sizeof(FunctionAmp8Mute), 1u);
}

TEST(FunctionAmp8VolumeLayout, SizeIs2) {
    static_assert(sizeof(FunctionAmp8Volume) == 2);
    EXPECT_EQ(sizeof(FunctionAmp8Volume), 2u);
}

TEST(FunctionAmp8VolumeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAmp8Volume, Channel), 0u);
    EXPECT_EQ(offsetof(FunctionAmp8Volume, Volume),  1u);
}

TEST(FunctionAmp8SettingsLayout, SizeIs9) {
    static_assert(sizeof(FunctionAmp8Settings) == 9);
    EXPECT_EQ(sizeof(FunctionAmp8Settings), 9u);
}

TEST(FunctionAmp8SettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAmp8Settings, Mute),   0u);
    EXPECT_EQ(offsetof(FunctionAmp8Settings, Volume), 1u);
}

// ---------------------------------------------------------------------------
// AS (audio switcher) payloads
// ---------------------------------------------------------------------------

TEST(FunctionAsGetSettingsLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsGetSettings) == 1);
    EXPECT_EQ(sizeof(FunctionAsGetSettings), 1u);
}

TEST(FunctionAsSwitchInputLayout, SizeIs2) {
    static_assert(sizeof(FunctionAsSwitchInput) == 2);
    EXPECT_EQ(sizeof(FunctionAsSwitchInput), 2u);
}

TEST(FunctionAsSwitchInputLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsSwitchInput, OutputChannel), 0u);
    EXPECT_EQ(offsetof(FunctionAsSwitchInput, InputChannel),  1u);
}

TEST(FunctionAsSettingsLayout, SizeIs12) {
    static_assert(sizeof(FunctionAsSettings) == 12);
    EXPECT_EQ(sizeof(FunctionAsSettings), 12u);
}

TEST(FunctionAsSettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsSettings, OutputChannel),  0u);
    EXPECT_EQ(offsetof(FunctionAsSettings, InputChannel),   1u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Volume),         3u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Balance),        4u);
    EXPECT_EQ(offsetof(FunctionAsSettings, ChannelVolume),  5u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Bass),           7u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Treble),         8u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Loudness),       9u);
    EXPECT_EQ(offsetof(FunctionAsSettings, Mute),           10u);
}

TEST(FunctionAsRampVolumeLayout, SizeIs3) {
    static_assert(sizeof(FunctionAsRampVolume) == 3);
    EXPECT_EQ(sizeof(FunctionAsRampVolume), 3u);
}

TEST(FunctionAsRampVolumeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsRampVolume, OutputChannel), 0u);
    EXPECT_EQ(offsetof(FunctionAsRampVolume, TargetVolume),  1u);
    EXPECT_EQ(offsetof(FunctionAsRampVolume, RampState),     2u);
}

TEST(FunctionAsSetAllVolumesLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsSetAllVolumes) == 1);
    EXPECT_EQ(sizeof(FunctionAsSetAllVolumes), 1u);
}

TEST(FunctionAsSwitchAllChannelsLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsSwitchAllChannels) == 1);
    EXPECT_EQ(sizeof(FunctionAsSwitchAllChannels), 1u);
}

TEST(FunctionAs8SignalSensingLayout, SizeIs8) {
    static_assert(sizeof(FunctionAs8SignalSensing) == 8);
    EXPECT_EQ(sizeof(FunctionAs8SignalSensing), 8u);
}

TEST(FunctionAs16SignalSensingLayout, SizeIs16) {
    static_assert(sizeof(FunctionAs16SignalSensing) == 16);
    EXPECT_EQ(sizeof(FunctionAs16SignalSensing), 16u);
}

// ---------------------------------------------------------------------------
// RL6 (relay box) payloads
// ---------------------------------------------------------------------------

TEST(FunctionRlStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionRlState) == 1);
    EXPECT_EQ(sizeof(FunctionRlState), 1u);
}

// ---------------------------------------------------------------------------
// MSP (multi-switch panel) payloads
// ---------------------------------------------------------------------------

TEST(FunctionMspLedLayout, SizeIs1) {
    static_assert(sizeof(FunctionMspLed) == 1);
    EXPECT_EQ(sizeof(FunctionMspLed), 1u);
}

TEST(FunctionMspButtonLedsLayout, SizeIs4) {
    static_assert(sizeof(FunctionMspButtonLeds) == 4);
    EXPECT_EQ(sizeof(FunctionMspButtonLeds), 4u);
}

TEST(FunctionMspSetupLayout, SizeIs8) {
    static_assert(sizeof(FunctionMspSetup) == 8);
    EXPECT_EQ(sizeof(FunctionMspSetup), 8u);
}

TEST(FunctionMspSetupLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMspSetup, ButtonLeds),    0u);
    EXPECT_EQ(offsetof(FunctionMspSetup, LedGroup),      4u);
    EXPECT_EQ(offsetof(FunctionMspSetup, LedBrightness), 7u);
}

TEST(FunctionMspStateLayout, SizeIs12) {
    static_assert(sizeof(FunctionMspState) == 12);
    EXPECT_EQ(sizeof(FunctionMspState), 12u);
}

TEST(FunctionMspStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMspState, Buttons), 0u);
    EXPECT_EQ(offsetof(FunctionMspState, State),   4u);
}

// ---------------------------------------------------------------------------
// IRIN / IROUT payloads
// ---------------------------------------------------------------------------

TEST(FunctionIrinDataLayout, SizeIs2) {
    static_assert(sizeof(FunctionIrinData) == 2);
    EXPECT_EQ(sizeof(FunctionIrinData), 2u);
}

TEST(FunctionIrinDataLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionIrinData, Zone), 0u);
    EXPECT_EQ(offsetof(FunctionIrinData, Data), 1u);
}

TEST(FunctionMinirDataLayout, SizeIs1) {
    static_assert(sizeof(FunctionMinirData) == 1);
    EXPECT_EQ(sizeof(FunctionMinirData), 1u);
}

TEST(FunctionIroutPulseCodeLayout, SizeIs9) {
    static_assert(sizeof(FunctionIroutPulseCode) == 9);
    EXPECT_EQ(sizeof(FunctionIroutPulseCode), 9u);
}

TEST(FunctionIroutPulseCodeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Output),         0u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Duration),       1u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Carrier),        2u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Subnet),         3u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Node),           4u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, ZoneID),         5u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Generator),      6u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, ContinuousSend), 7u);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Filler),         8u);
}

// ---------------------------------------------------------------------------
// IN5 (contact input) payloads
// ---------------------------------------------------------------------------

TEST(FunctionIn5StateLayout, SizeIs1) {
    static_assert(sizeof(FunctionIn5State) == 1);
    EXPECT_EQ(sizeof(FunctionIn5State), 1u);
}

// ---------------------------------------------------------------------------
// Protocol enum values (spot checks against PanjaDriver.h constants)
// ---------------------------------------------------------------------------

TEST(PhastDeviceTypeEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::IMS),    10u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::MSP),    11u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::MLC),    15u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::AMP8),   16u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::SD10),   17u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::SW10),   18u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::DMS),    20u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::IRIN),   21u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::AS8),    23u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::TCC),    24u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::RL6),    27u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::MINIR),  30u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::RF),     37u);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::INVALID),255u);
}

TEST(FunctionCodeTCCEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::SendAmx),        0x01u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::LoadAmx),        0x02u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::Stop),           0x03u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::SetPolarity),    0x0du);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::SetFlashSettings),0x14u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::StatusUpdate),   0x1fu);
}

TEST(FunctionCodeRFEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::ChannelPress),   0x01u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::ChannelRelease), 0x02u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::GetSettings),    0x0au);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::LedFeedback),    0x10u);
}

TEST(FunctionCodeManagementEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::Version),   0x01u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::Reset),     0x02u);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::LinkState), 0x03u);
}

TEST(LinkStateEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::NotLinked),       0x00u);
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::IdentifyMode),    0x02u);
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::NormalReadyMode), 0x04u);
}

TEST(RemotePressStateEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(RemotePressState::Press),   0x04u);
    EXPECT_EQ(static_cast<std::uint8_t>(RemotePressState::Release), 0x08u);
}

TEST(GotoStateTypeEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(GotoStateType::Off), 0u);
    EXPECT_EQ(static_cast<std::uint8_t>(GotoStateType::On),  1u);
}

// ---------------------------------------------------------------------------
// Protocol constants spot checks
// ---------------------------------------------------------------------------

TEST(ProtocolConstants, NetworkPorts) {
    EXPECT_EQ(PANJA_PORT,           static_cast<std::uint16_t>(0x1111));
    EXPECT_EQ(INSTANCE_PORT_START,  static_cast<std::uint16_t>(0x4070));
    EXPECT_EQ(INSTANCE_PORT_RANGE,  static_cast<std::uint16_t>(16));
}

TEST(ProtocolConstants, TimerIds) {
    EXPECT_EQ(BROADCAST_TIMER_ID,      0);
    EXPECT_EQ(HEARTBEAT_TIMER_ID,      1);
    EXPECT_EQ(RELAYAUTORESET_TIMER_ID, 2);
    EXPECT_EQ(KEYHOLDSTATE_TIMER_ID,   4);
}

TEST(ProtocolConstants, Relays) {
    EXPECT_EQ(RL6_RELAYS, 6);
    EXPECT_EQ(RL8_RELAYS, 8);
}

TEST(ProtocolConstants, IrinInputs) {
    EXPECT_EQ(IRIN_INPUTS, 3);
}

TEST(ProtocolConstants, Priorities) {
    EXPECT_EQ(DEFAULT_PRIORITY,     static_cast<std::uint8_t>(5));
    EXPECT_EQ(DEFAULT_LOW_PRIORITY, static_cast<std::uint8_t>(3));
    EXPECT_EQ(DEFAULT_UI_PRIORITY,  static_cast<std::uint8_t>(7));
}

TEST(ProtocolConstants, Domains) {
    EXPECT_EQ(PHAST_DOMAIN,   static_cast<std::uint8_t>(1));
    EXPECT_EQ(ECHELON_DOMAIN, static_cast<std::uint8_t>(0));
}

TEST(ProtocolConstants, RfTimerRanges) {
    EXPECT_EQ(MIN_RF_SCAN_TIMER,     30);
    EXPECT_EQ(MAX_RF_SCAN_TIMER,     60);
    EXPECT_EQ(MIN_RF_QUIET_TIMER,    15);
    EXPECT_EQ(MAX_RF_QUIET_TIMER,    30);
    EXPECT_EQ(MIN_RF_ACTIVITY_TIMER, 80);
    EXPECT_EQ(MAX_RF_ACTIVITY_TIMER, 255);
}

TEST(ProtocolConstants, DisplayFormat) {
    EXPECT_EQ(DISPLAY_FORMAT_CENTER_REVERSE,       static_cast<std::uint8_t>(0xfc));
    EXPECT_EQ(DISPLAY_FORMAT_RIGHT_JUSTIFY,        static_cast<std::uint8_t>(0xfd));
    EXPECT_EQ(DISPLAY_FORMAT_CENTER_JUSTIFY,       static_cast<std::uint8_t>(0xfe));
    EXPECT_EQ(DISPLAY_FORMAT_LEFT_JUSTIFY_REVERSE, static_cast<std::uint8_t>(0xff));
}

} // namespace panja::test
