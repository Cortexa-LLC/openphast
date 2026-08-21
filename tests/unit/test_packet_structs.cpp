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
    EXPECT_EQ(sizeof(IpxAddress), 6U);
}

TEST(IpxAddressLayout, FieldOffset) {
    EXPECT_EQ(offsetof(IpxAddress, id), 0U);
}

// ---------------------------------------------------------------------------
// Top-level packet header
// ---------------------------------------------------------------------------

TEST(PacketHeaderLayout, SizeIs14) {
    static_assert(sizeof(PacketHeader) == 14);
    EXPECT_EQ(sizeof(PacketHeader), 14U);
}

TEST(PacketHeaderLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketHeader, Length),             0U);
    EXPECT_EQ(offsetof(PacketHeader, OriginAddress),      2U);
    EXPECT_EQ(offsetof(PacketHeader, SequenceNumber),     8U);
    EXPECT_EQ(offsetof(PacketHeader, AckSequenceNumber),  10U);
    EXPECT_EQ(offsetof(PacketHeader, unknown),            12U);
    EXPECT_EQ(offsetof(PacketHeader, PacketType),         13U);
}

TEST(PacketMcuPresentLayout, SizeIs8) {
    static_assert(sizeof(PacketMcuPresent) == 8);
    EXPECT_EQ(sizeof(PacketMcuPresent), 8U);
}

TEST(PacketMcuPresentLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketMcuPresent, McuAddress), 0U);
    EXPECT_EQ(offsetof(PacketMcuPresent, Port),       6U);
}

TEST(PacketMcuAckLayout, SizeIs8) {
    static_assert(sizeof(PacketMcuAck) == 8);
    EXPECT_EQ(sizeof(PacketMcuAck), 8U);
}

TEST(PacketDeviceOfflineLayout, SizeIs4) {
    static_assert(sizeof(PacketDeviceOffline) == 4);
    EXPECT_EQ(sizeof(PacketDeviceOffline), 4U);
}

TEST(PacketDeviceOfflineLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketDeviceOffline, Subnet),  0U);
    EXPECT_EQ(offsetof(PacketDeviceOffline, Node),    1U);
    EXPECT_EQ(offsetof(PacketDeviceOffline, unknown), 2U);
    EXPECT_EQ(offsetof(PacketDeviceOffline, Type),    3U);
}

TEST(PacketLinkStateLayout, SizeIs18) {
    static_assert(sizeof(PacketLinkState) == 18);
    EXPECT_EQ(sizeof(PacketLinkState), 18U);
}

TEST(PacketLinkStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketLinkState, MessageLength), 0U);
    EXPECT_EQ(offsetof(PacketLinkState, unknown1),      1U);
    EXPECT_EQ(offsetof(PacketLinkState, unknown2),      2U);
    EXPECT_EQ(offsetof(PacketLinkState, unknown3),      3U);
    EXPECT_EQ(offsetof(PacketLinkState, ClientAddress), 4U);
    EXPECT_EQ(offsetof(PacketLinkState, McuAddress),    10U);
    EXPECT_EQ(offsetof(PacketLinkState, unknown4),      16U);
    EXPECT_EQ(offsetof(PacketLinkState, unknown5),      17U);
}

TEST(PacketLinkLayout, SizeIs1) {
    static_assert(sizeof(PacketLink) == 1);
    EXPECT_EQ(sizeof(PacketLink), 1U);
}

// ---------------------------------------------------------------------------
// Send/receive framing
// ---------------------------------------------------------------------------

TEST(PacketSendMessageLayout, SizeIs3) {
    static_assert(sizeof(PacketSendMessage) == 3);
    EXPECT_EQ(sizeof(PacketSendMessage), 3U);
}

TEST(PacketSendMessageLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PacketSendMessage, Priority),      0U);
    EXPECT_EQ(offsetof(PacketSendMessage, MessageLength), 1U);
    EXPECT_EQ(offsetof(PacketSendMessage, Domain),        2U);
}

TEST(PhastLinkPacketLayout, SizeIs3) {
    static_assert(sizeof(PhastLinkPacket) == 3);
    EXPECT_EQ(sizeof(PhastLinkPacket), 3U);
}

TEST(PhastSimplePacketLayout, SizeIs5) {
    static_assert(sizeof(PhastSimplePacket) == 5);
    EXPECT_EQ(sizeof(PhastSimplePacket), 5U);
}

TEST(PhastSimplePacketLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(PhastSimplePacket, Flags),        0U);
    EXPECT_EQ(offsetof(PhastSimplePacket, Length),       1U);
    EXPECT_EQ(offsetof(PhastSimplePacket, PacketNumber), 2U);
    EXPECT_EQ(offsetof(PhastSimplePacket, Priority),     3U);
    EXPECT_EQ(offsetof(PhastSimplePacket, FunctionCode), 4U);
}

// ---------------------------------------------------------------------------
// Management messages
// ---------------------------------------------------------------------------

TEST(VersionIdLayout, SizeIs2) {
    static_assert(sizeof(VersionId) == 2);
    EXPECT_EQ(sizeof(VersionId), 2U);
}

TEST(FunctionVersionLayout, SizeIs13) {
    static_assert(sizeof(FunctionVersion) == 13);
    EXPECT_EQ(sizeof(FunctionVersion), 13U);
}

TEST(FunctionVersionLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionVersion, DeviceType), 0U);
    EXPECT_EQ(offsetof(FunctionVersion, Subnet),     1U);
    EXPECT_EQ(offsetof(FunctionVersion, Node),       2U);
    EXPECT_EQ(offsetof(FunctionVersion, Firmware),   3U);
    EXPECT_EQ(offsetof(FunctionVersion, Hardware),   5U);
    EXPECT_EQ(offsetof(FunctionVersion, NeuronID),   7U);
}

TEST(FunctionLinkStateLayout, SizeIs2) {
    static_assert(sizeof(FunctionLinkState) == 2);
    EXPECT_EQ(sizeof(FunctionLinkState), 2U);
}

TEST(FunctionLinkStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionLinkState, LinkState), 0U);
    EXPECT_EQ(offsetof(FunctionLinkState, LinkTimer), 1U);
}

TEST(FunctionNetworkHeartbeatLayout, SizeIs10) {
    static_assert(sizeof(FunctionNetworkHeartbeat) == 10);
    EXPECT_EQ(sizeof(FunctionNetworkHeartbeat), 10U);
}

TEST(FunctionNetworkHeartbeatLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, HeartBeatTiming),    0U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Month),              1U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Day),                2U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Year),               3U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Hour),               5U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Minute),             6U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, Second),             7U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, DayOfWeek),          8U);
    EXPECT_EQ(offsetof(FunctionNetworkHeartbeat, OutsideTemperature), 9U);
}

TEST(FunctionGetHandshakeInformationLayout, SizeIs7) {
    static_assert(sizeof(FunctionGetHandshakeInformation) == 7);
    EXPECT_EQ(sizeof(FunctionGetHandshakeInformation), 7U);
}

TEST(FunctionGetHandshakeInformationLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, Flags),            0U);
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, MaxPackets),       1U);
    EXPECT_EQ(offsetof(FunctionGetHandshakeInformation, TotalBufferBytes), 3U);
}

TEST(FunctionTransmitParametersLayout, SizeIs2) {
    static_assert(sizeof(FunctionTransmitParameters) == 2);
    EXPECT_EQ(sizeof(FunctionTransmitParameters), 2U);
}

TEST(ResetSubnetNodeLayout, SizeIs16) {
    static_assert(sizeof(ResetSubnetNode) == 16);
    EXPECT_EQ(sizeof(ResetSubnetNode), 16U);
}

TEST(ResetSubnetNodeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(ResetSubnetNode, SubnetStart), 0U);
    EXPECT_EQ(offsetof(ResetSubnetNode, NeuronStart), 1U);
    EXPECT_EQ(offsetof(ResetSubnetNode, Subnet),      7U);
    EXPECT_EQ(offsetof(ResetSubnetNode, Node),        8U);
    EXPECT_EQ(offsetof(ResetSubnetNode, SubnetEnd),   9U);
    EXPECT_EQ(offsetof(ResetSubnetNode, NeuronEnd),   10U);
}

// ---------------------------------------------------------------------------
// TCC (IR blaster) payloads
// ---------------------------------------------------------------------------

TEST(FunctionTccIrHeaderLayout, SizeIs9) {
    static_assert(sizeof(FunctionTccIrHeader) == 9);
    EXPECT_EQ(sizeof(FunctionTccIrHeader), 9U);
}

TEST(FunctionTccIrHeaderLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Control),     0U);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Carrier),     1U);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, Duration),    3U);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, RepeatStart), 5U);
    EXPECT_EQ(offsetof(FunctionTccIrHeader, RepeatEnd),   7U);
}

TEST(FunctionTccSendAmxLayout, SizeIs10) {
    static_assert(sizeof(FunctionTccSendAmx) == 10);
    EXPECT_EQ(sizeof(FunctionTccSendAmx), 10U);
}

TEST(FunctionTccSendAmxLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccSendAmx, ValidBytes), 0U);
    EXPECT_EQ(offsetof(FunctionTccSendAmx, Header),     1U);
}

TEST(FunctionTccLoadAmxLayout, SizeIs2) {
    static_assert(sizeof(FunctionTccLoadAmx) == 2);
    EXPECT_EQ(sizeof(FunctionTccLoadAmx), 2U);
}

TEST(FunctionTccSendAmxResponseLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccSendAmxResponse) == 1);
    EXPECT_EQ(sizeof(FunctionTccSendAmxResponse), 1U);
}

TEST(FunctionTccStopLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccStop) == 1);
    EXPECT_EQ(sizeof(FunctionTccStop), 1U);
}

TEST(FunctionTccStoppedLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccStopped) == 1);
    EXPECT_EQ(sizeof(FunctionTccStopped), 1U);
}

TEST(FunctionTccSetPolarityLayout, SizeIs2) {
    static_assert(sizeof(FunctionTccSetPolarity) == 2);
    EXPECT_EQ(sizeof(FunctionTccSetPolarity), 2U);
}

TEST(FunctionTccSetPolarityLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccSetPolarity, Polarity), 0U);
    EXPECT_EQ(offsetof(FunctionTccSetPolarity, Port),     1U);
}

TEST(FunctionTccSetFlashSettingsLayout, SizeIs1) {
    static_assert(sizeof(FunctionTccSetFlashSettings) == 1);
    EXPECT_EQ(sizeof(FunctionTccSetFlashSettings), 1U);
}

TEST(FunctionTccStatusUpdateLayout, SizeIs7) {
    static_assert(sizeof(FunctionTccStatusUpdate) == 7);
    EXPECT_EQ(sizeof(FunctionTccStatusUpdate), 7U);
}

TEST(FunctionTccStatusUpdateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, Port),             0U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FlashStatus),      1U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FifoFullHalfFull), 2U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, FifoStatus),       3U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, StateMessage),     4U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, State),            5U);
    EXPECT_EQ(offsetof(FunctionTccStatusUpdate, Error),            6U);
}

// ---------------------------------------------------------------------------
// RF receiver payloads
// ---------------------------------------------------------------------------

TEST(FunctionRfChannelLayout, SizeIs1) {
    static_assert(sizeof(FunctionRfChannel) == 1);
    EXPECT_EQ(sizeof(FunctionRfChannel), 1U);
}

TEST(FunctionRfChannelExLayout, SizeIs2) {
    static_assert(sizeof(FunctionRfChannelEx) == 2);
    EXPECT_EQ(sizeof(FunctionRfChannelEx), 2U);
}

TEST(FunctionRfChannelExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfChannelEx, ChannelID), 0U);
    EXPECT_EQ(offsetof(FunctionRfChannelEx, unknown),   1U);
}

TEST(FunctionRfSettingsLayout, SizeIs6) {
    static_assert(sizeof(FunctionRfSettings) == 6);
    EXPECT_EQ(sizeof(FunctionRfSettings), 6U);
}

TEST(FunctionRfSettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfSettings, DebugMode),     0U);
    EXPECT_EQ(offsetof(FunctionRfSettings, ScanTimer),     1U);
    EXPECT_EQ(offsetof(FunctionRfSettings, QuietTimer),    2U);
    EXPECT_EQ(offsetof(FunctionRfSettings, ActivityTimer), 3U);
    EXPECT_EQ(offsetof(FunctionRfSettings, GarbageTimer),  4U);
}

TEST(FunctionRfDebugModeLayout, SizeIs1) {
    static_assert(sizeof(FunctionRfDebugMode) == 1);
    EXPECT_EQ(sizeof(FunctionRfDebugMode), 1U);
}

TEST(FunctionRfSetGarbageLayout, SizeIs2) {
    static_assert(sizeof(FunctionRfSetGarbage) == 2);
    EXPECT_EQ(sizeof(FunctionRfSetGarbage), 2U);
}

TEST(FunctionRfLedFeedbackLayout, SizeIs6) {
    static_assert(sizeof(FunctionRfLedFeedback) == 6);
    EXPECT_EQ(sizeof(FunctionRfLedFeedback), 6U);
}

TEST(FunctionRfLedFeedbackLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, LEDOnLevel),  0U);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, LEDOffLevel), 1U);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, OnTime),      2U);
    EXPECT_EQ(offsetof(FunctionRfLedFeedback, OffTime),     4U);
}

// ---------------------------------------------------------------------------
// MLC (Multi-Load Controller) payloads
// ---------------------------------------------------------------------------

TEST(FunctionMlcBasicStatusLayout, SizeIs4) {
    static_assert(sizeof(FunctionMlcBasicStatus) == 4);
    EXPECT_EQ(sizeof(FunctionMlcBasicStatus), 4U);
}

TEST(FunctionMlcBasicStatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, Brightness),     0U);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, ButtonState),    1U);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, ButtonAttached), 2U);
    EXPECT_EQ(offsetof(FunctionMlcBasicStatus, LEDLevel),       3U);
}

TEST(FunctionMlcGetStatusLayout, SizeIs1) {
    static_assert(sizeof(FunctionMlcGetStatus) == 1);
    EXPECT_EQ(sizeof(FunctionMlcGetStatus), 1U);
}

TEST(FunctionMlcGotoLevelLayout, SizeIs7) {
    static_assert(sizeof(FunctionMlcGotoLevel) == 7);
    EXPECT_EQ(sizeof(FunctionMlcGotoLevel), 7U);
}

TEST(FunctionMlcGotoLevelLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, TargetLevel),          0U);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, EnableTargetFeedback), 1U);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, DefaultRampRate),      2U);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, RampTimeSeconds),      3U);
    EXPECT_EQ(offsetof(FunctionMlcGotoLevel, RampTimeMilliseconds), 5U);
}

TEST(FunctionMlcConfigureFlashLayout, SizeIs5) {
    static_assert(sizeof(FunctionMlcConfigureFlash) == 5);
    EXPECT_EQ(sizeof(FunctionMlcConfigureFlash), 5U);
}

TEST(FunctionMlcConfigureFlashLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, DimRate),   0U);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, HoldDelay), 1U);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, MaxOnLoad), 2U);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, MinOnLoad), 3U);
    EXPECT_EQ(offsetof(FunctionMlcConfigureFlash, LoadType),  4U);
}

TEST(FunctionMlcRemotePressLayout, SizeIs1) {
    static_assert(sizeof(FunctionMlcRemotePress) == 1);
    EXPECT_EQ(sizeof(FunctionMlcRemotePress), 1U);
}

TEST(FunctionLedLayout, SizeIs1) {
    static_assert(sizeof(FunctionLed) == 1);
    EXPECT_EQ(sizeof(FunctionLed), 1U);
}

// ---------------------------------------------------------------------------
// SD10 (dimmer) payloads
// ---------------------------------------------------------------------------

TEST(FunctionSd10GotoLevelLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10GotoLevel) == 4);
    EXPECT_EQ(sizeof(FunctionSd10GotoLevel), 4U);
}

TEST(FunctionSd10GotoLevelLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, TargetLevel),          0U);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, EnableTargetFeedback), 1U);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, DefaultRampRate),      2U);
    EXPECT_EQ(offsetof(FunctionSd10GotoLevel, RampMultiplier),       3U);
}

TEST(FunctionSd10StatusLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10Status) == 4);
    EXPECT_EQ(sizeof(FunctionSd10Status), 4U);
}

TEST(FunctionSd10StatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10Status, Brightness),     0U);
    EXPECT_EQ(offsetof(FunctionSd10Status, ButtonState),    1U);
    EXPECT_EQ(offsetof(FunctionSd10Status, ButtonAttached), 2U);
    EXPECT_EQ(offsetof(FunctionSd10Status, LEDLevel),       3U);
}

TEST(FunctionSd10ConfigureFlashLayout, SizeIs5) {
    static_assert(sizeof(FunctionSd10ConfigureFlash) == 5);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureFlash), 5U);
}

TEST(FunctionSd10ConfigureRamLayout, SizeIs5) {
    static_assert(sizeof(FunctionSd10ConfigureRam) == 5);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureRam), 5U);
}

TEST(FunctionSd10RemotePressLayout, SizeIs1) {
    static_assert(sizeof(FunctionSd10RemotePress) == 1);
    EXPECT_EQ(sizeof(FunctionSd10RemotePress), 1U);
}

TEST(FunctionSd10ConfigureAttachLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10ConfigureAttach) == 4);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureAttach), 4U);
}

TEST(FunctionSd10ConfigureAttachLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, ButtonAttached),  0U);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, LEDLevel),        1U);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, Brightness),      2U);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureAttach, ButtonAttached2), 3U);
}

TEST(FunctionSd10SpecialRampLayout, SizeIs4) {
    static_assert(sizeof(FunctionSd10SpecialRamp) == 4);
    EXPECT_EQ(sizeof(FunctionSd10SpecialRamp), 4U);
}

TEST(FunctionSd10ConfigureLedLayout, SizeIs2) {
    static_assert(sizeof(FunctionSd10ConfigureLed) == 2);
    EXPECT_EQ(sizeof(FunctionSd10ConfigureLed), 2U);
}

TEST(FunctionSd10ConfigureLedLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSd10ConfigureLed, LEDOffLevel), 0U);
    EXPECT_EQ(offsetof(FunctionSd10ConfigureLed, LEDOnLevel),  1U);
}

// ---------------------------------------------------------------------------
// SW10 (1-button switch) payloads
// ---------------------------------------------------------------------------

TEST(FunctionSw10StatusLayout, SizeIs3) {
    static_assert(sizeof(FunctionSw10Status) == 3);
    EXPECT_EQ(sizeof(FunctionSw10Status), 3U);
}

TEST(FunctionSw10StatusLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSw10Status, ButtonState),    0U);
    EXPECT_EQ(offsetof(FunctionSw10Status, ButtonAttached), 1U);
    EXPECT_EQ(offsetof(FunctionSw10Status, LEDLevel),       2U);
}

TEST(FunctionSw10GotoStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionSw10GotoState) == 1);
    EXPECT_EQ(sizeof(FunctionSw10GotoState), 1U);
}

TEST(FunctionSw10ConfigureLedLayout, SizeIs2) {
    static_assert(sizeof(FunctionSw10ConfigureLed) == 2);
    EXPECT_EQ(sizeof(FunctionSw10ConfigureLed), 2U);
}

TEST(FunctionSw10ConfigureLedLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionSw10ConfigureLed, LEDOffLevel), 0U);
    EXPECT_EQ(offsetof(FunctionSw10ConfigureLed, LEDOnLevel),  1U);
}

// ---------------------------------------------------------------------------
// DMS (display keypad) payloads
// ---------------------------------------------------------------------------

TEST(FunctionDmsKeyStateLayout, SizeIs2) {
    static_assert(sizeof(FunctionDmsKeyState) == 2);
    EXPECT_EQ(sizeof(FunctionDmsKeyState), 2U);
}

TEST(FunctionDmsKeyStateExLayout, SizeIs4) {
    static_assert(sizeof(FunctionDmsKeyStateEx) == 4);
    EXPECT_EQ(sizeof(FunctionDmsKeyStateEx), 4U);
}

TEST(FunctionDmsKeyStateExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsKeyStateEx, KeyMask),     0U);
    EXPECT_EQ(offsetof(FunctionDmsKeyStateEx, ReleaseMask), 2U);
}

TEST(FunctionDmsTemperatureLayout, SizeIs3) {
    static_assert(sizeof(FunctionDmsTemperature) == 3);
    EXPECT_EQ(sizeof(FunctionDmsTemperature), 3U);
}

TEST(FunctionDmsTemperatureLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsTemperature, Celsius),      0U);
    EXPECT_EQ(offsetof(FunctionDmsTemperature, Compensation), 2U);
}

TEST(FunctionDmsTemperatureExLayout, SizeIs4) {
    static_assert(sizeof(FunctionDmsTemperatureEx) == 4);
    EXPECT_EQ(sizeof(FunctionDmsTemperatureEx), 4U);
}

TEST(FunctionDmsTemperatureExLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsTemperatureEx, BasicTemperature), 0U);
    EXPECT_EQ(offsetof(FunctionDmsTemperatureEx, unknown),          3U);
}

TEST(FunctionDmsFillScreenLayout, SizeIs1) {
    static_assert(sizeof(FunctionDmsFillScreen) == 1);
    EXPECT_EQ(sizeof(FunctionDmsFillScreen), 1U);
}

TEST(FunctionDmsWriteMemoryLayout, SizeIs3) {
    static_assert(sizeof(FunctionDmsWriteMemory) == 3);
    EXPECT_EQ(sizeof(FunctionDmsWriteMemory), 3U);
}

TEST(FunctionDmsWriteMemoryLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsWriteMemory, Address), 0U);
    EXPECT_EQ(offsetof(FunctionDmsWriteMemory, Length),  2U);
}

TEST(FunctionDmsBargraphModeLayout, SizeIs13) {
    static_assert(sizeof(FunctionDmsBargraphMode) == 13);
    EXPECT_EQ(sizeof(FunctionDmsBargraphMode), 13U);
}

TEST(FunctionDmsBargraphModeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, BargraphID),   0U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, BargraphMode), 2U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, FontAddress),  3U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, LowerLimit),   5U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, HighLimit),    7U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, StartValue),   9U);
    EXPECT_EQ(offsetof(FunctionDmsBargraphMode, Increment),    11U);
}

TEST(FunctionDmsBargraphModeStatusLayout, SizeIs1) {
    static_assert(sizeof(FunctionDmsBargraphModeStatus) == 1);
    EXPECT_EQ(sizeof(FunctionDmsBargraphModeStatus), 1U);
}

TEST(FunctionDmsSetupKeypadLayout, SizeIs19) {
    static_assert(sizeof(FunctionDmsSetupKeypad) == 19);
    EXPECT_EQ(sizeof(FunctionDmsSetupKeypad), 19U);
}

TEST(FunctionDmsSetupKeypadLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, BackLightTimeout),   0U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, UseInternalTimeTemp),1U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, MicGain),            2U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, TempFormat),         3U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, MenuTimeout),        4U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, ListModeFont),       6U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, OtherModesFont),     10U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Font3),              14U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Font4),              16U);
    EXPECT_EQ(offsetof(FunctionDmsSetupKeypad, Ignore),             18U);
}

// ---------------------------------------------------------------------------
// IMS (intelligent multi-bus switch) payloads
// ---------------------------------------------------------------------------

TEST(FunctionImsSetupKeypadLayout, SizeIs15) {
    static_assert(sizeof(FunctionImsSetupKeypad) == 15);
    EXPECT_EQ(sizeof(FunctionImsSetupKeypad), 15U);
}

TEST(FunctionImsSetupKeypadLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyUp),           0U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyDown),         1U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, KeyEnter),        2U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, Contrast),        3U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MicGainKey),      4U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, BackLightTimeout),5U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, TempKey),         6U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MicGain),         7U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, TempFormat),      8U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, DefaultFont),     9U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, DefaultIconList), 11U);
    EXPECT_EQ(offsetof(FunctionImsSetupKeypad, MenuTimeout),     13U);
}

// ---------------------------------------------------------------------------
// SB1/SB2 payloads
// ---------------------------------------------------------------------------

TEST(FunctionSbKeyStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionSbKeyState) == 1);
    EXPECT_EQ(sizeof(FunctionSbKeyState), 1U);
}

// ---------------------------------------------------------------------------
// AMP8 payloads
// ---------------------------------------------------------------------------

TEST(FunctionAmp8MuteLayout, SizeIs1) {
    static_assert(sizeof(FunctionAmp8Mute) == 1);
    EXPECT_EQ(sizeof(FunctionAmp8Mute), 1U);
}

TEST(FunctionAmp8VolumeLayout, SizeIs2) {
    static_assert(sizeof(FunctionAmp8Volume) == 2);
    EXPECT_EQ(sizeof(FunctionAmp8Volume), 2U);
}

TEST(FunctionAmp8VolumeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAmp8Volume, Channel), 0U);
    EXPECT_EQ(offsetof(FunctionAmp8Volume, Volume),  1U);
}

TEST(FunctionAmp8SettingsLayout, SizeIs9) {
    static_assert(sizeof(FunctionAmp8Settings) == 9);
    EXPECT_EQ(sizeof(FunctionAmp8Settings), 9U);
}

TEST(FunctionAmp8SettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAmp8Settings, Mute),   0U);
    EXPECT_EQ(offsetof(FunctionAmp8Settings, Volume), 1U);
}

// ---------------------------------------------------------------------------
// AS (audio switcher) payloads
// ---------------------------------------------------------------------------

TEST(FunctionAsGetSettingsLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsGetSettings) == 1);
    EXPECT_EQ(sizeof(FunctionAsGetSettings), 1U);
}

TEST(FunctionAsSwitchInputLayout, SizeIs2) {
    static_assert(sizeof(FunctionAsSwitchInput) == 2);
    EXPECT_EQ(sizeof(FunctionAsSwitchInput), 2U);
}

TEST(FunctionAsSwitchInputLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsSwitchInput, OutputChannel), 0U);
    EXPECT_EQ(offsetof(FunctionAsSwitchInput, InputChannel),  1U);
}

TEST(FunctionAsSettingsLayout, SizeIs12) {
    static_assert(sizeof(FunctionAsSettings) == 12);
    EXPECT_EQ(sizeof(FunctionAsSettings), 12U);
}

TEST(FunctionAsSettingsLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsSettings, OutputChannel),  0U);
    EXPECT_EQ(offsetof(FunctionAsSettings, InputChannel),   1U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Volume),         3U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Balance),        4U);
    EXPECT_EQ(offsetof(FunctionAsSettings, ChannelVolume),  5U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Bass),           7U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Treble),         8U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Loudness),       9U);
    EXPECT_EQ(offsetof(FunctionAsSettings, Mute),           10U);
}

TEST(FunctionAsRampVolumeLayout, SizeIs3) {
    static_assert(sizeof(FunctionAsRampVolume) == 3);
    EXPECT_EQ(sizeof(FunctionAsRampVolume), 3U);
}

TEST(FunctionAsRampVolumeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsRampVolume, OutputChannel), 0U);
    EXPECT_EQ(offsetof(FunctionAsRampVolume, TargetVolume),  1U);
    EXPECT_EQ(offsetof(FunctionAsRampVolume, RampState),     2U);
}

TEST(FunctionAsSetAllVolumesLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsSetAllVolumes) == 1);
    EXPECT_EQ(sizeof(FunctionAsSetAllVolumes), 1U);
}

TEST(FunctionAsSwitchAllChannelsLayout, SizeIs1) {
    static_assert(sizeof(FunctionAsSwitchAllChannels) == 1);
    EXPECT_EQ(sizeof(FunctionAsSwitchAllChannels), 1U);
}

TEST(FunctionAsEqSettingLayout, SizeIs2) {
    static_assert(sizeof(FunctionAsEqSetting) == 2);
    EXPECT_EQ(sizeof(FunctionAsEqSetting), 2U);
}

TEST(FunctionAsEqSettingLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionAsEqSetting, OutputChannel), 0U);
    EXPECT_EQ(offsetof(FunctionAsEqSetting, Value),         1U);
}

TEST(FunctionAs8SignalSensingLayout, SizeIs8) {
    static_assert(sizeof(FunctionAs8SignalSensing) == 8);
    EXPECT_EQ(sizeof(FunctionAs8SignalSensing), 8U);
}

TEST(FunctionAs16SignalSensingLayout, SizeIs16) {
    static_assert(sizeof(FunctionAs16SignalSensing) == 16);
    EXPECT_EQ(sizeof(FunctionAs16SignalSensing), 16U);
}

// ---------------------------------------------------------------------------
// RL6 (relay box) payloads
// ---------------------------------------------------------------------------

TEST(FunctionRlStateLayout, SizeIs1) {
    static_assert(sizeof(FunctionRlState) == 1);
    EXPECT_EQ(sizeof(FunctionRlState), 1U);
}

// ---------------------------------------------------------------------------
// MSP (multi-switch panel) payloads
// ---------------------------------------------------------------------------

TEST(FunctionMspLedLayout, SizeIs1) {
    static_assert(sizeof(FunctionMspLed) == 1);
    EXPECT_EQ(sizeof(FunctionMspLed), 1U);
}

TEST(FunctionMspButtonLedsLayout, SizeIs4) {
    static_assert(sizeof(FunctionMspButtonLeds) == 4);
    EXPECT_EQ(sizeof(FunctionMspButtonLeds), 4U);
}

TEST(FunctionMspSetupLayout, SizeIs8) {
    static_assert(sizeof(FunctionMspSetup) == 8);
    EXPECT_EQ(sizeof(FunctionMspSetup), 8U);
}

TEST(FunctionMspSetupLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMspSetup, ButtonLeds),    0U);
    EXPECT_EQ(offsetof(FunctionMspSetup, LedGroup),      4U);
    EXPECT_EQ(offsetof(FunctionMspSetup, LedBrightness), 7U);
}

TEST(FunctionMspStateLayout, SizeIs12) {
    static_assert(sizeof(FunctionMspState) == 12);
    EXPECT_EQ(sizeof(FunctionMspState), 12U);
}

TEST(FunctionMspStateLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionMspState, Buttons), 0U);
    EXPECT_EQ(offsetof(FunctionMspState, State),   4U);
}

// ---------------------------------------------------------------------------
// IRIN / IROUT payloads
// ---------------------------------------------------------------------------

TEST(FunctionIrinDataLayout, SizeIs2) {
    static_assert(sizeof(FunctionIrinData) == 2);
    EXPECT_EQ(sizeof(FunctionIrinData), 2U);
}

TEST(FunctionIrinDataLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionIrinData, Zone), 0U);
    EXPECT_EQ(offsetof(FunctionIrinData, Data), 1U);
}

TEST(FunctionMinirDataLayout, SizeIs1) {
    static_assert(sizeof(FunctionMinirData) == 1);
    EXPECT_EQ(sizeof(FunctionMinirData), 1U);
}

TEST(FunctionIroutPulseCodeLayout, SizeIs9) {
    static_assert(sizeof(FunctionIroutPulseCode) == 9);
    EXPECT_EQ(sizeof(FunctionIroutPulseCode), 9U);
}

TEST(FunctionIroutPulseCodeLayout, FieldOffsets) {
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Output),         0U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Duration),       1U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Carrier),        2U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Subnet),         3U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Node),           4U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, ZoneID),         5U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Generator),      6U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, ContinuousSend), 7U);
    EXPECT_EQ(offsetof(FunctionIroutPulseCode, Filler),         8U);
}

// ---------------------------------------------------------------------------
// IN5 (contact input) payloads
// ---------------------------------------------------------------------------

TEST(FunctionIn5StateLayout, SizeIs1) {
    static_assert(sizeof(FunctionIn5State) == 1);
    EXPECT_EQ(sizeof(FunctionIn5State), 1U);
}

// ---------------------------------------------------------------------------
// Protocol enum values (spot checks against PanjaDriver.h constants)
// ---------------------------------------------------------------------------

TEST(PhastDeviceTypeEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kIMS),    10U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kMSP),    11U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kMLC),    15U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kAMP8),   16U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kSD10),   17U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kSW10),   18U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kDMS),    20U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kIRIN),   21U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kAS8),    23U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kTCC),    24U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kRL6),    27U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kMINIR),  30U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kRF),     37U);
    EXPECT_EQ(static_cast<std::uint8_t>(PhastDeviceType::kInvalid),255U);
}

TEST(FunctionCodeTCCEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kSendAmx),        0x01U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kLoadAmx),        0x02U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kStop),           0x03U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kSetPolarity),    0x0du);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kSetFlashSettings),0x14U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeTCC::kStatusUpdate),   0x1fu);
}

TEST(FunctionCodeRFEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::kChannelPress),   0x01U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::kChannelRelease), 0x02U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::kGetSettings),    0x0au);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeRF::kLedFeedback),    0x10U);
}

TEST(FunctionCodeManagementEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::kVersion),   0x01U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::kReset),     0x02U);
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState), 0x03U);
}

TEST(LinkStateEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::kNotLinked),       0x00U);
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::kIdentifyMode),    0x02U);
    EXPECT_EQ(static_cast<std::uint8_t>(LinkState::kNormalReadyMode), 0x04U);
}

TEST(RemotePressStateEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(RemotePressState::kPress),   0x04U);
    EXPECT_EQ(static_cast<std::uint8_t>(RemotePressState::kRelease), 0x08U);
}

TEST(GotoStateTypeEnumValues, CorrectValues) {
    EXPECT_EQ(static_cast<std::uint8_t>(GotoStateType::kOff), 0U);
    EXPECT_EQ(static_cast<std::uint8_t>(GotoStateType::kOn),  1U);
}

// ---------------------------------------------------------------------------
// Protocol constants spot checks
// ---------------------------------------------------------------------------

TEST(ProtocolConstants, NetworkPorts) {
    EXPECT_EQ(kPanjaPort,           static_cast<std::uint16_t>(0x1111));
    EXPECT_EQ(kInstancePortStart,  static_cast<std::uint16_t>(0x4070));
    EXPECT_EQ(kInstancePortRange,  static_cast<std::uint16_t>(16));
}

TEST(ProtocolConstants, TimerIds) {
    EXPECT_EQ(kBroadcastTimerId,      0);
    EXPECT_EQ(kHeartbeatTimerId,      1);
    EXPECT_EQ(kRelayAutoResetTimerId, 2);
    EXPECT_EQ(kKeyHoldStateTimerId,   4);
}

TEST(ProtocolConstants, Relays) {
    EXPECT_EQ(kRL6Relays, 6);
    EXPECT_EQ(kRL8Relays, 8);
}

TEST(ProtocolConstants, IrinInputs) {
    EXPECT_EQ(kIRINInputs, 3);
}

TEST(ProtocolConstants, Priorities) {
    EXPECT_EQ(kDefaultPriority,     static_cast<std::uint8_t>(5));
    EXPECT_EQ(kDefaultLowPriority, static_cast<std::uint8_t>(3));
    EXPECT_EQ(kDefaultUIPriority,  static_cast<std::uint8_t>(7));
}

TEST(ProtocolConstants, Domains) {
    EXPECT_EQ(kPhastDomain,   static_cast<std::uint8_t>(0x1e));  // PHAST_DOMAIN wire value
    EXPECT_EQ(kEchelonDomain, static_cast<std::uint8_t>(0));
}

TEST(ProtocolConstants, RfTimerRanges) {
    EXPECT_EQ(kMinRFScanTimer,     30);
    EXPECT_EQ(kMaxRFScanTimer,     60);
    EXPECT_EQ(kMinRFQuietTimer,    15);
    EXPECT_EQ(kMaxRFQuietTimer,    30);
    EXPECT_EQ(kMinRFActivityTimer, 80);
    EXPECT_EQ(kMaxRFActivityTimer, 255);
}

TEST(ProtocolConstants, DisplayFormat) {
    EXPECT_EQ(kDisplayFormatCenterReverse,       static_cast<std::uint8_t>(0xfc));
    EXPECT_EQ(kDisplayFormatRightJustify,        static_cast<std::uint8_t>(0xfd));
    EXPECT_EQ(kDisplayFormatCenterJustify,       static_cast<std::uint8_t>(0xfe));
    EXPECT_EQ(kDisplayFormatLeftJustifyReverse, static_cast<std::uint8_t>(0xff));
}

} // namespace panja::test
