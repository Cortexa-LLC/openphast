// =============================================================================
// tests/unit/test_announce.cpp
// Unit tests for the announce message pipeline:
//
//   • Version packet detection in HandleSendMessage
//   • kAnnounce message emission (device_type, subnet, node_id fields)
//   • DeviceRegistry::RegisterDevice / LookupNode / LookupNodeBySubnet
//   • Protocol::Serialize/Deserialize for kAnnounce
//   • node_id resolution for regular (non-Version) SendMessage events
// =============================================================================

#include "panja/device_registry.h"
#include "panja/i_socket.h"
#include "panja/ipx_port.h"
#include "panja/constants.h"
#include "panja/packet.h"
#include "panja/protocol.h"

#include <array>
#include <cstring>
#include <optional>
#include <vector>

#include <gtest/gtest.h>

using namespace panja;

// ---------------------------------------------------------------------------
// MockSocket — records every Send() call without opening a real socket.
// ---------------------------------------------------------------------------

class MockSocket : public ISocket {
public:
    bool Send(std::span<const std::uint8_t> payload) override {
        sends_.push_back(
            std::vector<std::uint8_t>(payload.begin(), payload.end()));
        return true;
    }
    std::size_t sendCount() const noexcept { return sends_.size(); }

private:
    std::vector<std::vector<std::uint8_t>> sends_;
};

// ---------------------------------------------------------------------------
// Packet builders
// ---------------------------------------------------------------------------

/// Number of extra routing bytes the real Panja MCU inserts between
/// PhastSimplePacket and the FunctionVersion payload in a kLink VERSION response.
/// Confirmed empirically by hex-decoding Landmark/Captures/Devices.pcapng.
static constexpr std::size_t kBodyLinkExtra = 5U;

/// Build a management Version packet carrying a FunctionVersion payload.
/// Uses the MCU→host wire format:
///   PacketReceivedMessage + PhastSimplePacket + kBodyLinkExtra + FunctionVersion.
/// The device network address (subnet, node_id) is carried in PacketReceivedMessage;
/// FunctionVersion.Subnet/Node are set to the same values for convenience but are
/// NOT used by HandleReceivedMessage for address resolution.
static std::vector<std::uint8_t>
BuildVersionPacket(std::uint8_t device_type, std::uint8_t subnet,
                   std::uint8_t node_id) {
    const std::size_t totalSize = sizeof(PacketHeader) +
                                  sizeof(PacketReceivedMessage) +
                                  sizeof(PhastSimplePacket) +
                                  kBodyLinkExtra +
                                  sizeof(FunctionVersion);

    std::vector<std::uint8_t> pkt(totalSize, 0x00);

    // PacketHeader
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);
    const std::uint16_t len = static_cast<std::uint16_t>(totalSize);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));

    // PacketReceivedMessage — carries the device's network address.
    auto* recv = reinterpret_cast<PacketReceivedMessage*>(
        pkt.data() + sizeof(PacketHeader));
    recv->Domain        = kPhastDomain;
    recv->Subnet        = subnet;
    recv->Node          = node_id;
    recv->MessageLength = static_cast<std::uint8_t>(
        sizeof(PhastSimplePacket) + kBodyLinkExtra + sizeof(FunctionVersion));

    // PhastSimplePacket — management flag + Version function code
    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketReceivedMessage));
    phast->Flags        = kPhastPacketFlagManagement;
    phast->FunctionCode =
        static_cast<std::uint8_t>(FunctionCodeManagement::kVersion);

    // kBodyLinkExtra bytes are left as 0x00 (mimicking the real MCU's routing bytes).

    // FunctionVersion payload — at offset sizeof(PRM)+sizeof(PSP)+kBodyLinkExtra.
    auto* fv = reinterpret_cast<FunctionVersion*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketReceivedMessage) +
        sizeof(PhastSimplePacket) + kBodyLinkExtra);
    fv->DeviceType = device_type;
    fv->Subnet     = subnet;
    fv->Node       = node_id;

    return pkt;
}

/// Build a normal (non-management) application packet from MCU→host.
/// Uses the MCU→host wire format: PacketReceivedMessage + PhastSimplePacket + data.
/// @param node  Source device node (used for registry lookup in HandleReceivedMessage).
static std::vector<std::uint8_t>
BuildAppSendMessagePacket(std::uint8_t subnet, std::uint8_t node,
                          std::uint8_t function,
                          std::vector<std::uint8_t> data = {}) {
    const std::size_t totalSize = sizeof(PacketHeader) +
                                  sizeof(PacketReceivedMessage) +
                                  sizeof(PhastSimplePacket) +
                                  data.size();

    std::vector<std::uint8_t> pkt(totalSize, 0x00);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);
    const std::uint16_t len = static_cast<std::uint16_t>(totalSize);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));

    auto* recv = reinterpret_cast<PacketReceivedMessage*>(
        pkt.data() + sizeof(PacketHeader));
    recv->Domain        = kPhastDomain;
    recv->Subnet        = subnet;
    recv->Node          = node;
    recv->MessageLength = static_cast<std::uint8_t>(
        sizeof(PhastSimplePacket) + data.size());

    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketReceivedMessage));
    phast->Flags        = 0;  // NOT management
    phast->FunctionCode = function;

    if (!data.empty()) {
        std::copy(data.begin(), data.end(),
                  pkt.begin() + static_cast<std::ptrdiff_t>(
                      sizeof(PacketHeader) + sizeof(PacketReceivedMessage) +
                      sizeof(PhastSimplePacket)));
    }

    return pkt;
}

// ===========================================================================
// DeviceRegistry — RegisterDevice / LookupNode / LookupNodeBySubnet
// ===========================================================================

TEST(DeviceRegistryAnnounce, RegisterDeviceStoresEntry) {
    DeviceRegistry reg;
    reg.RegisterDevice(/*device_type=*/5, /*subnet=*/2, /*node_id=*/7);
    EXPECT_EQ(reg.Size(), 1U);
}

TEST(DeviceRegistryAnnounce, LookupNodeReturnsRegisteredNode) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    auto result = reg.LookupNode(5, 2);
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(*result, 7U);
}

TEST(DeviceRegistryAnnounce, LookupNodeMissReturnsNullopt) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    EXPECT_FALSE(reg.LookupNode(5, 3).has_value());   // wrong subnet
    EXPECT_FALSE(reg.LookupNode(6, 2).has_value());   // wrong device_type
}

TEST(DeviceRegistryAnnounce, LookupNodeBySubnetReturnsNode) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    auto result = reg.LookupNodeBySubnet(2);
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(*result, 7U);
}

TEST(DeviceRegistryAnnounce, LookupNodeBySubnetMissReturnsNullopt) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    EXPECT_FALSE(reg.LookupNodeBySubnet(3).has_value());
}

TEST(DeviceRegistryAnnounce, MultipleDevicesDifferentSubnet) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    reg.RegisterDevice(3, 4, 9);

    EXPECT_EQ(reg.Size(), 2U);
    ASSERT_TRUE(reg.LookupNode(5, 2).has_value());
    EXPECT_EQ(*reg.LookupNode(5, 2), 7U);
    ASSERT_TRUE(reg.LookupNode(3, 4).has_value());
    EXPECT_EQ(*reg.LookupNode(3, 4), 9U);
}

TEST(DeviceRegistryAnnounce, RegisterDeviceUpdatesExisting) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    reg.RegisterDevice(5, 2, 8);  // overwrite

    auto result = reg.LookupNode(5, 2);
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(*result, 8U);
}

TEST(DeviceRegistryAnnounce, ClearRemovesAnnounceIndex) {
    DeviceRegistry reg;
    reg.RegisterDevice(5, 2, 7);
    reg.Clear();
    EXPECT_EQ(reg.Size(), 0U);
    EXPECT_FALSE(reg.LookupNode(5, 2).has_value());
    EXPECT_FALSE(reg.LookupNodeBySubnet(2).has_value());
}

// ===========================================================================
// Protocol — Serialize kAnnounce
// ===========================================================================

TEST(ProtocolAnnounce, SerializeAnnounce) {
    Message msg;
    msg.type        = MessageType::kAnnounce;
    msg.device_type = 5;
    msg.subnet      = 2;
    msg.node_id     = 7;

    const std::string json = Serialize(msg);
    EXPECT_NE(json.find("\"type\":\"announce\""),  std::string::npos);
    EXPECT_NE(json.find("\"device_type\":5"),       std::string::npos);
    EXPECT_NE(json.find("\"subnet\":2"),            std::string::npos);
    EXPECT_NE(json.find("\"node_id\":7"),           std::string::npos);
}

TEST(ProtocolAnnounce, SerializeAnnounceWireFormat) {
    Message msg;
    msg.type        = MessageType::kAnnounce;
    msg.device_type = 5;
    msg.subnet      = 2;
    msg.node_id     = 3;
    msg.link_state  = 0;  // DeviceLinkState::kUnknown

    EXPECT_EQ(Serialize(msg),
              R"({"type":"announce","device_type":5,"subnet":2,"node_id":3,"link_state":0})");
}

TEST(ProtocolAnnounce, DeserializeAnnounce) {
    const auto result =
        Deserialize(R"({"type":"announce","device_type":5,"subnet":2,"node_id":7})");
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->type,        MessageType::kAnnounce);
    EXPECT_EQ(result->device_type, 5U);
    EXPECT_EQ(result->subnet,      2U);
    EXPECT_EQ(result->node_id,     7U);
}

TEST(ProtocolAnnounce, DeserializeAnnounceRejectsIfMissingSubnet) {
    // Missing "subnet" field — should fail validation.
    const auto result =
        Deserialize(R"({"type":"announce","device_type":5,"node_id":7})");
    EXPECT_FALSE(result.has_value());
}

TEST(ProtocolAnnounce, DeserializeAnnounceRejectsIfMissingNodeId) {
    const auto result =
        Deserialize(R"({"type":"announce","device_type":5,"subnet":2})");
    EXPECT_FALSE(result.has_value());
}

TEST(ProtocolAnnounce, DeserializeAnnounceRejectsIfMissingDeviceType) {
    const auto result =
        Deserialize(R"({"type":"announce","subnet":2,"node_id":7})");
    EXPECT_FALSE(result.has_value());
}

// ===========================================================================
// IpxPort — Version packet detection → kAnnounce emission
// ===========================================================================

class AnnouncePortFixture : public ::testing::Test {
protected:
    MockSocket                     sock;
    DeviceRegistry                 reg;
    std::array<std::uint8_t, 6>    mac{0x11, 0x22, 0x33, 0x44, 0x55, 0x66};
    IpxPort                        port{mac, &sock, &reg};

    // Captured messages from the event callback
    std::vector<Message>           received;

    void SetUp() override {
        port.SetEventCallback([&](const Message& m) { received.push_back(m); });
    }
};

TEST_F(AnnouncePortFixture, VersionPacketEmitsAnnounceMessage) {
    auto pkt = BuildVersionPacket(/*device_type=*/5, /*subnet=*/2, /*node_id=*/7);
    port.OnReceive(pkt);

    ASSERT_EQ(received.size(), 1U);
    EXPECT_EQ(received[0].type,        MessageType::kAnnounce);
    EXPECT_EQ(received[0].device_type, 5U);
    EXPECT_EQ(received[0].subnet,      2U);
    EXPECT_EQ(received[0].node_id,     7U);
}

TEST_F(AnnouncePortFixture, VersionPacketDoesNotEmitEventMessage) {
    auto pkt = BuildVersionPacket(5, 2, 7);
    port.OnReceive(pkt);

    ASSERT_EQ(received.size(), 1U);
    EXPECT_NE(received[0].type, MessageType::kEvent);
}

TEST_F(AnnouncePortFixture, VersionPacketPopulatesRegistry) {
    auto pkt = BuildVersionPacket(5, 2, 7);
    port.OnReceive(pkt);

    EXPECT_EQ(reg.Size(), 1U);
    ASSERT_TRUE(reg.LookupNode(5, 2).has_value());
    EXPECT_EQ(*reg.LookupNode(5, 2), 7U);
}

TEST_F(AnnouncePortFixture, MultipleVersionPacketsEmitMultipleAnnounces) {
    port.OnReceive(BuildVersionPacket(5, 2, 7));
    port.OnReceive(BuildVersionPacket(3, 4, 9));

    ASSERT_EQ(received.size(), 2U);
    EXPECT_EQ(received[0].type, MessageType::kAnnounce);
    EXPECT_EQ(received[1].type, MessageType::kAnnounce);
}

TEST_F(AnnouncePortFixture, TooShortVersionPacketDropped) {
    // Build a packet that is too short to contain FunctionVersion.
    auto pkt = BuildVersionPacket(5, 2, 7);
    // Truncate to just before FunctionVersion payload (after kBodyLinkExtra).
    const std::size_t headerBytes = sizeof(PacketHeader) +
                                    sizeof(PacketReceivedMessage) +
                                    sizeof(PhastSimplePacket) +
                                    kBodyLinkExtra;
    pkt.resize(headerBytes);
    // Fix the PacketHeader length field.
    auto* hdr    = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto l = static_cast<std::uint16_t>(pkt.size());
    hdr->Length  = static_cast<ushort_t>((l >> 8) | (l << 8));

    port.OnReceive(pkt);
    EXPECT_EQ(received.size(), 0U);
}

// ===========================================================================
// IpxPort — node_id resolution for regular (non-Version) SendMessage events
// ===========================================================================

TEST_F(AnnouncePortFixture, RegularEventNodeIdZeroWithoutRegistration) {
    // No Version packet seen — node_id must default to 0.
    auto pkt = BuildAppSendMessagePacket(/*subnet=*/2, /*node=*/0,
                                         /*function=*/0x01, {0x01});
    port.OnReceive(pkt);

    ASSERT_EQ(received.size(), 1U);
    EXPECT_EQ(received[0].type,    MessageType::kEvent);
    EXPECT_EQ(received[0].node_id, 0U);
}

TEST_F(AnnouncePortFixture, RegularEventNodeIdFromRegistryAfterVersion) {
    // First, receive a Version packet to register device on subnet 2, node 7.
    port.OnReceive(BuildVersionPacket(5, 2, 7));
    ASSERT_EQ(received.size(), 1U);  // announce
    EXPECT_EQ(received[0].type, MessageType::kAnnounce);

    // Now receive a regular event on the same subnet.
    port.OnReceive(BuildAppSendMessagePacket(/*subnet=*/2, /*node=*/7,
                                             /*function=*/0x01, {0x01}));

    ASSERT_EQ(received.size(), 2U);
    EXPECT_EQ(received[1].type,    MessageType::kEvent);
    EXPECT_EQ(received[1].node_id, 7U);  // resolved from registry
}

TEST_F(AnnouncePortFixture, RegularEventOnDifferentSubnetGetsOwnNode) {
    port.OnReceive(BuildVersionPacket(5, 2, 7));   // subnet 2 → node 7
    port.OnReceive(BuildVersionPacket(3, 4, 9));   // subnet 4 → node 9

    // Regular event on subnet 4.
    port.OnReceive(BuildAppSendMessagePacket(4, 9, 0x01, {0x01}));

    ASSERT_EQ(received.size(), 3U);
    EXPECT_EQ(received[2].node_id, 9U);
}

// ===========================================================================
// link_state field in kAnnounce messages
// ===========================================================================

TEST_F(AnnouncePortFixture, AnnounceCarriesNormalReadyLinkState) {
    // After a VERSION, the emitted kAnnounce should carry link_state=1 (NormalReady).
    port.OnReceive(BuildVersionPacket(5, 2, 7));
    ASSERT_GE(received.size(), 1U);
    const auto& ann = received.back();
    EXPECT_EQ(ann.type,       MessageType::kAnnounce);
    EXPECT_EQ(ann.link_state, static_cast<uint8_t>(DeviceLinkState::kNormalReady));
}

TEST_F(AnnouncePortFixture, RegistryLinkStateIsNormalReadyAfterVersion) {
    port.OnReceive(BuildVersionPacket(5, 2, 7));
    auto entry = reg.Find({2, 7});
    ASSERT_TRUE(entry.has_value());
    EXPECT_EQ(entry->link_state, DeviceLinkState::kNormalReady);
    // normal_ready_sent_at should be non-epoch after VERSION.
    EXPECT_NE(entry->normal_ready_sent_at,
              std::chrono::steady_clock::time_point{});
}

TEST_F(AnnouncePortFixture, RegistryLastEventAtSetAfterAppEvent) {
    // First announce to register the device.
    port.OnReceive(BuildVersionPacket(5, 2, 7));

    // Record the time before the app event.
    const auto before = std::chrono::steady_clock::now();

    // Send a regular application event.
    port.OnReceive(BuildAppSendMessagePacket(2, 7, 0x01, {0x42}));

    auto entry = reg.Find({2, 7});
    ASSERT_TRUE(entry.has_value());
    EXPECT_GE(entry->last_event_at, before);
}

// ===========================================================================
// Protocol serialization — link_state field in kAnnounce
// ===========================================================================

TEST(ProtocolAnnounce, SerializeAnnounceIncludesLinkState) {
    Message msg;
    msg.type        = MessageType::kAnnounce;
    msg.device_type = 5;
    msg.subnet      = 2;
    msg.node_id     = 3;
    msg.link_state  = 1;  // NormalReady

    EXPECT_EQ(Serialize(msg),
              R"({"type":"announce","device_type":5,"subnet":2,"node_id":3,"link_state":1})");
}

TEST(ProtocolAnnounce, DeserializeAnnounceReadsLinkState) {
    const auto result =
        Deserialize(R"({"type":"announce","device_type":5,"subnet":2,"node_id":7,"link_state":1})");
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->type,        MessageType::kAnnounce);
    EXPECT_EQ(result->device_type, 5U);
    EXPECT_EQ(result->subnet,      2U);
    EXPECT_EQ(result->node_id,     7U);
    EXPECT_EQ(result->link_state,  1U);
}

// ===========================================================================
// Protocol — kCommand with action="reset_device"
// ===========================================================================

TEST(ProtocolCommand, DeserializeResetDeviceAction) {
    const auto result =
        Deserialize(R"({"type":"command","action":"reset_device","subnet":2,"node_id":3})");
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->type,    MessageType::kCommand);
    EXPECT_EQ(result->action,  "reset_device");
    EXPECT_EQ(result->subnet,  2U);
    EXPECT_EQ(result->node_id, 3U);
}
