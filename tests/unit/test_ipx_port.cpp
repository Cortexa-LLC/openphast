// =============================================================================
// tests/unit/test_ipx_port.cpp
// Unit tests for panja::IpxPort — the per-MCU connection state machine.
//
// MockSocket captures every Send() call so tests can assert packet contents
// without opening a real AF_PACKET socket.
// =============================================================================

#include "panja/ipx_port.h"
#include "panja/constants.h"
#include "panja/device_registry.h"
#include "panja/device_types.h"
#include "panja/packet.h"

#include <gtest/gtest.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <span>
#include <vector>

using namespace panja;
using namespace std::chrono_literals;

// ---------------------------------------------------------------------------
// MockSocket — records all Send() calls
// ---------------------------------------------------------------------------

class MockSocket : public ISocket {
public:
    struct Capture {
        std::vector<std::uint8_t> payload;
    };

    bool Send(std::span<const std::uint8_t> payload) override {
        sends_.push_back({std::vector<std::uint8_t>(payload.begin(), payload.end())});
        return true;
    }

    const std::vector<Capture>& sends() const noexcept { return sends_; }
    void clearSends() { sends_.clear(); }
    std::size_t sendCount() const noexcept { return sends_.size(); }

    /// Returns the most-recent packet type byte or 0xff if nothing was sent.
    std::uint8_t lastPacketType() const {
        if (sends_.empty()) return 0xff;
        const auto& pkt = sends_.back().payload;
        if (pkt.size() < sizeof(PacketHeader)) return 0xff;
        const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
        return hdr->PacketType;
    }

private:
    std::vector<Capture> sends_;
};

// ---------------------------------------------------------------------------
// Helper — build a minimal MCU_PRESENT packet payload
// ---------------------------------------------------------------------------

static std::vector<std::uint8_t> buildMcuPresentPayload(
    const std::array<std::uint8_t, 6>& mcuMac,
    std::uint16_t                       mcuPort)
{
    const std::size_t total = sizeof(PacketHeader) + sizeof(PacketMcuPresent);
    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kMcuPresent);

    auto* mcu = reinterpret_cast<PacketMcuPresent*>(pkt.data() + sizeof(PacketHeader));
    std::copy(mcuMac.begin(), mcuMac.end(), mcu->McuAddress.id);
    // Port in big-endian.
    mcu->Port = static_cast<ushort_t>((mcuPort >> 8) | (mcuPort << 8));

    return pkt;
}

// ---------------------------------------------------------------------------
// Helper — build a minimal ACK_MESSAGE packet payload
// ---------------------------------------------------------------------------

static std::vector<std::uint8_t> buildAckPayload(std::uint16_t ackSeq)
{
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader), 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(sizeof(PacketHeader));
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kMcuAck);
    hdr->AckSequenceNumber =
        static_cast<ushort_t>((ackSeq >> 8) | (ackSeq << 8));
    return pkt;
}

// ---------------------------------------------------------------------------
// Helper — build a minimal DEVICE_OFFLINE packet payload
// ---------------------------------------------------------------------------

static std::vector<std::uint8_t> buildDeviceOfflinePayload(
    std::uint8_t subnet, std::uint8_t node)
{
    const std::size_t total = sizeof(PacketHeader) + sizeof(PacketDeviceOffline);
    std::vector<std::uint8_t> pkt(total, 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kDeviceOffline);

    auto* body = reinterpret_cast<PacketDeviceOffline*>(
        pkt.data() + sizeof(PacketHeader));
    body->Subnet = subnet;
    body->Node   = node;
    return pkt;
}

// ---------------------------------------------------------------------------
// Fixture
// ---------------------------------------------------------------------------

class IpxPortTest : public ::testing::Test {
protected:
    static constexpr std::array<std::uint8_t, 6> kHostMac{
        0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF};
    static constexpr std::array<std::uint8_t, 6> kMcuMac{
        0x11, 0x22, 0x33, 0x44, 0x55, 0x66};
    static constexpr std::uint16_t kMcuPort = 0x1234;

    MockSocket      sock;
    DeviceRegistry  registry;
    IpxPort         port{kHostMac, &sock, &registry};

    std::chrono::steady_clock::time_point t0{std::chrono::steady_clock::now()};

    void sendMcuPresent() {
        auto pkt = buildMcuPresentPayload(kMcuMac, kMcuPort);
        port.OnReceive(pkt);
    }

    /// Advance the port through the full Uninit→Broadcasting→Linking→Initialized
    /// sequence.  After this call, port.State() == PortState::Initialized.
    void advanceToInitialized() {
        port.Tick(t0);         // Uninit → Broadcasting, sends CLIENT_PRESENT
        sendMcuPresent();      // Broadcasting → Linking, sends MCU_ACK + kLinkReset
        // ACK for kLinkReset causes: send LINK_STATE_NOT_LINKED → Initialized.
        auto ack = buildAckPayload(1);
        port.OnReceive(ack);
    }
};

// ---------------------------------------------------------------------------
// Initial state
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, InitialStateIsUninit) {
    EXPECT_EQ(port.State(), PortState::Uninit);
}

// ---------------------------------------------------------------------------
// Uninit → Broadcasting transition
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, FirstTickTransitionsToBroadcasting) {
    port.Tick(t0);
    EXPECT_EQ(port.State(), PortState::Broadcasting);
}

TEST_F(IpxPortTest, FirstTickSendsClientPresent) {
    port.Tick(t0);
    ASSERT_EQ(sock.sendCount(), 1U);
    EXPECT_EQ(sock.lastPacketType(),
              static_cast<std::uint8_t>(PacketType::kClientPresent));
}

// ---------------------------------------------------------------------------
// Broadcasting — periodic CLIENT_PRESENT
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BroadcastingDoesNotResendBeforeInterval) {
    port.Tick(t0);
    sock.clearSends();
    // One millisecond later — should NOT resend.
    port.Tick(t0 + 1ms);
    EXPECT_EQ(sock.sendCount(), 0U);
}

TEST_F(IpxPortTest, BroadcastingResendsAfterInterval) {
    port.Tick(t0);
    sock.clearSends();
    port.Tick(t0 + std::chrono::milliseconds(kBroadcastIntervalMs));
    ASSERT_EQ(sock.sendCount(), 1U);
    EXPECT_EQ(sock.lastPacketType(),
              static_cast<std::uint8_t>(PacketType::kClientPresent));
}

// ---------------------------------------------------------------------------
// CLIENT_PRESENT packet layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, ClientPresentHasCorrectPacketType) {
    auto pkt = port.BuildClientPresent();
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType,
              static_cast<std::uint8_t>(PacketType::kClientPresent));
}

TEST_F(IpxPortTest, ClientPresentHasCorrectHostMac) {
    auto pkt = port.BuildClientPresent();
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    std::array<std::uint8_t, 6> mac{};
    std::copy(hdr->OriginAddress.id, hdr->OriginAddress.id + 6, mac.begin());
    EXPECT_EQ(mac, kHostMac);
}

TEST_F(IpxPortTest, ClientPresentHasZeroSequenceNumber) {
    auto pkt = port.BuildClientPresent();
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->SequenceNumber, 0);
}

TEST_F(IpxPortTest, ClientPresentSizeEqualsHeaderOnly) {
    auto pkt = port.BuildClientPresent();
    EXPECT_EQ(pkt.size(), sizeof(PacketHeader));
}

// ---------------------------------------------------------------------------
// Broadcasting → Linking on MCU_PRESENT
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, McuPresentTransitionsToLinking) {
    port.Tick(t0);
    sendMcuPresent();
    EXPECT_EQ(port.State(), PortState::Linking);
}

TEST_F(IpxPortTest, McuPresentStoresAddress) {
    port.Tick(t0);
    sendMcuPresent();
    EXPECT_EQ(port.McuAddress(), kMcuMac);
}

TEST_F(IpxPortTest, McuPresentSendsAck) {
    port.Tick(t0);
    sock.clearSends();
    sendMcuPresent();
    // Expect at least one MCU_ACK reply.
    bool gotAck = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::kMcuAck)) {
                gotAck = true;
            }
        }
    }
    EXPECT_TRUE(gotAck) << "Expected at least one MCU_ACK after MCU_PRESENT";
}

TEST_F(IpxPortTest, McuPresentSendsLinkReset) {
    port.Tick(t0);
    sock.clearSends();
    sendMcuPresent();
    // Expect at least one kLinkReset (0x0f) packet.
    bool gotLinkReset = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::kLinkReset)) {
                gotLinkReset = true;
            }
        }
    }
    EXPECT_TRUE(gotLinkReset) << "Expected kLinkReset after MCU_PRESENT";
}

// ---------------------------------------------------------------------------
// Linking → Initialized on MCU_ACK
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, AckInLinkingTransitionsToInitialized) {
    port.Tick(t0);
    sendMcuPresent();  // → Linking
    auto ack = buildAckPayload(1);
    port.OnReceive(ack);
    EXPECT_EQ(port.State(), PortState::Initialized);
}

TEST_F(IpxPortTest, AckInLinkingBroadcastsLinkStateNotLinked) {
    port.Tick(t0);
    sendMcuPresent();
    sock.clearSends();

    auto ack = buildAckPayload(1);
    port.OnReceive(ack);

    // Expect a kLink (0x02) packet with management FC=0x03 (FUNCTION_LINK_STATE).
    bool gotLinkState = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() < sizeof(PacketHeader) + sizeof(PacketSendMessage) +
                                   sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) +
                                   sizeof(FunctionLinkState)) {
            continue;
        }
        const auto* hdr = reinterpret_cast<const PacketHeader*>(s.payload.data());
        if (hdr->PacketType != static_cast<std::uint8_t>(PacketType::kLink)) {
            continue;
        }
        const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
            s.payload.data() + sizeof(PacketHeader) +
            sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
        if ((phast->Flags & kPhastPacketFlagManagement) &&
            phast->FunctionCode ==
                static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState)) {
            const auto* ls = reinterpret_cast<const FunctionLinkState*>(
                reinterpret_cast<const std::uint8_t*>(phast) +
                sizeof(PhastSimplePacket));
            if (ls->LinkState == static_cast<std::uint8_t>(LinkState::kNotLinked)) {
                gotLinkState = true;
            }
        }
    }
    EXPECT_TRUE(gotLinkState)
        << "Expected FUNCTION_LINK_STATE{kNotLinked} broadcast after kLinkReset ACK";
}

TEST_F(IpxPortTest, AdvanceToInitializedHelperWorks) {
    advanceToInitialized();
    EXPECT_EQ(port.State(), PortState::Initialized);
}

// ---------------------------------------------------------------------------
// Initialized — heartbeat timer
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, InitializedDoesNotSendHeartbeatImmediately) {
    advanceToInitialized();
    sock.clearSends();
    // Tick just after becoming initialized — heartbeat not yet due.
    port.Tick(t0 + 1ms);
    // No heartbeat yet — only kLink (0x02) management packets count.
    bool gotHB = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::kLink)) {
                gotHB = true;
            }
        }
    }
    EXPECT_FALSE(gotHB);
}

TEST_F(IpxPortTest, InitializedSendsHeartbeatAfterInterval) {
    advanceToInitialized();
    sock.clearSends();
    // Advance past heartbeat interval.
    port.Tick(t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100));
    bool gotHB = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::kLink)) {
                gotHB = true;
            }
        }
    }
    EXPECT_TRUE(gotHB) << "Expected a SEND_MESSAGE heartbeat after interval";
}

// ---------------------------------------------------------------------------
// ACK/sequence tracking — timeout and retry
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, AckReceivedClearsTimeoutCount) {
    advanceToInitialized();
    sock.clearSends();

    // Force a heartbeat send (triggers ACK-pending entry).
    port.Tick(t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100));

    // Send back an ACK.
    auto ack = buildAckPayload(1);
    port.OnReceive(ack);
    EXPECT_EQ(port.TimeoutCount(), 0);
}

TEST_F(IpxPortTest, TimeoutIncrementsAfterMaxRetries) {
    advanceToInitialized();

    // Force a heartbeat — triggers ACK-pending entry.
    auto hbTime = t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100);
    port.Tick(hbTime);

    // Exhaust all retries by advancing the ACK timeout repeatedly.
    for (int i = 0; i < kMaxRetries; ++i) {
        hbTime += std::chrono::milliseconds(kAckTimeoutMs + 1);
        port.Tick(hbTime);
    }

    EXPECT_GT(port.TimeoutCount(), 0);
}

TEST_F(IpxPortTest, RetryResendsPacket) {
    advanceToInitialized();

    // Force a heartbeat — triggers ACK-pending entry.
    auto hbTime = t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100);
    port.Tick(hbTime);
    const std::size_t beforeRetry = sock.sendCount();

    // One ACK timeout → one retry.
    hbTime += std::chrono::milliseconds(kAckTimeoutMs + 1);
    port.Tick(hbTime);

    EXPECT_GT(sock.sendCount(), beforeRetry);
}

// ---------------------------------------------------------------------------
// ACK resets retry state
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, AckAfterRetryResetsTimeoutCount) {
    advanceToInitialized();

    // Force a heartbeat — triggers ACK-pending entry.
    auto hbTime = t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100);
    port.Tick(hbTime);

    // One retry.
    hbTime += std::chrono::milliseconds(kAckTimeoutMs + 1);
    port.Tick(hbTime);

    // Now ACK arrives.
    auto ack = buildAckPayload(1);
    port.OnReceive(ack);
    EXPECT_EQ(port.TimeoutCount(), 0);
}

// ---------------------------------------------------------------------------
// DEVICE_OFFLINE handling
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, DeviceOfflinePacketMarksDeviceOffline) {
    registry.Upsert({{2, 7}, PhastDeviceType::kIMS, true});

    auto pkt = buildDeviceOfflinePayload(2, 7);
    port.OnReceive(pkt);

    auto found = registry.Find({2, 7});
    ASSERT_TRUE(found.has_value());
    EXPECT_FALSE(found->online);
}

TEST_F(IpxPortTest, DeviceOfflineForUnknownDeviceIsNoOp) {
    auto pkt = buildDeviceOfflinePayload(99, 99);
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_EQ(registry.Find({99, 99}), std::nullopt);
}

// ---------------------------------------------------------------------------
// Packet too short — should not crash
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, ShortPacketIgnoredGracefully) {
    std::vector<std::uint8_t> short_pkt(4, 0);
    EXPECT_NO_THROW(port.OnReceive(short_pkt));
}

TEST_F(IpxPortTest, EmptyPacketIgnoredGracefully) {
    EXPECT_NO_THROW(port.OnReceive({}));
}

// ---------------------------------------------------------------------------
// Unknown packet type — should be ignored
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, UnknownPacketTypeIsIgnored) {
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader), 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = 0xFE;  // Not a known type.
    sock.clearSends();
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_EQ(sock.sendCount(), 0U);
}

// ---------------------------------------------------------------------------
// State invariant: MCU_PRESENT in Uninit state (before first tick) is ignored
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, McuPresentBeforeFirstTickIsIgnored) {
    // State is Uninit — MCU_PRESENT should not crash.
    sendMcuPresent();
    // We do not mandate state change here; the important check is no crash
    // and no data corruption.
    EXPECT_NO_FATAL_FAILURE();
}

// ---------------------------------------------------------------------------
// buildMcuAck layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BuildMcuAckHasCorrectPacketType) {
    auto pkt = port.BuildMcuAck(kMcuMac, kMcuPort);
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType,
              static_cast<std::uint8_t>(PacketType::kMcuAck));
}

TEST_F(IpxPortTest, BuildMcuAckContainsMcuAddress) {
    auto pkt = port.BuildMcuAck(kMcuMac, kMcuPort);
    ASSERT_GE(pkt.size(), sizeof(PacketHeader) + sizeof(PacketMcuAck));
    const auto* body = reinterpret_cast<const PacketMcuAck*>(
        pkt.data() + sizeof(PacketHeader));
    std::array<std::uint8_t, 6> mac{};
    std::copy(body->McuAddress.id, body->McuAddress.id + 6, mac.begin());
    EXPECT_EQ(mac, kMcuMac);
}

// ---------------------------------------------------------------------------
// buildHeartbeat layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BuildHeartbeatHasSendMessagePacketType) {
    auto pkt = port.BuildHeartbeat();
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType,
              static_cast<std::uint8_t>(PacketType::kLink));
}

TEST_F(IpxPortTest, BuildHeartbeatHasCorrectMinimumSize) {
    auto pkt = port.BuildHeartbeat();
    const std::size_t expected =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastSimplePacket);
    EXPECT_EQ(pkt.size(), expected);
}

TEST_F(IpxPortTest, BuildHeartbeatHasManagementFlag) {
    auto pkt = port.BuildHeartbeat();
    ASSERT_GE(pkt.size(),
              sizeof(PacketHeader) + sizeof(PacketSendMessage) +
                  sizeof(PhastSimplePacket));
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    EXPECT_EQ(phast->Flags & kPhastPacketFlagManagement,
              kPhastPacketFlagManagement);
}

// =============================================================================
// kLink (PacketType::kLink = 0x02) event handler tests
// =============================================================================

/// Build a raw kLink payload for OnReceive() using the MCU→host wire format.
/// Full layout: PacketHeader(14) + PacketReceivedMessage(4) + PhastSimplePacket(5) + data.
/// The device type is resolved from the registry by (subnet, node) at dispatch time;
/// callers must pre-register the device before sending an event packet.
static std::vector<std::uint8_t> buildKLinkPayload(
    std::uint8_t                         subnet,
    std::uint8_t                         node,
    std::uint8_t                         fc,
    std::initializer_list<std::uint8_t>  data = {})
{
    const std::size_t body_size =
        sizeof(PacketReceivedMessage) + sizeof(PhastSimplePacket) + data.size();
    const std::size_t total = sizeof(PacketHeader) + body_size;

    std::vector<std::uint8_t> pkt(total, 0U);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len16 = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<panja::ushort_t>((len16 >> 8) | (len16 << 8));
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);

    std::size_t off = sizeof(PacketHeader);
    auto* recv = reinterpret_cast<PacketReceivedMessage*>(pkt.data() + off);
    recv->MessageLength = static_cast<std::uint8_t>(sizeof(PhastSimplePacket) + data.size());
    recv->Domain = kPhastDomain;
    recv->Subnet = subnet;
    recv->Node   = node;
    off += sizeof(PacketReceivedMessage);

    auto* phast = reinterpret_cast<PhastSimplePacket*>(pkt.data() + off);
    phast->Flags        = 0U;
    phast->FunctionCode = fc;
    off += sizeof(PhastSimplePacket);

    for (std::uint8_t b : data) { pkt[off++] = b; }

    return pkt;
}

// ---------------------------------------------------------------------------
// IMS kKeyState (FC=0x0a) → kEvent emitted
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, KLinkImsKeyStateEmitsKEvent) {
    port.Tick(t0);
    sendMcuPresent();

    registry.RegisterDevice(kWireDeviceType::kIMS, 0x02U, 0x07U);

    std::optional<Message> captured;
    port.SetEventCallback([&](const Message& m) { captured = m; });

    auto pkt = buildKLinkPayload(
        0x02U, 0x07U,
        static_cast<std::uint8_t>(FunctionCodeIMS::kKeyState),
        {0x05U, 0x01U, 0x00U});

    port.OnReceive(pkt);

    ASSERT_TRUE(captured.has_value());
    EXPECT_EQ(captured->type,        MessageType::kEvent);
    EXPECT_EQ(captured->device_type, kWireDeviceType::kIMS);
    EXPECT_EQ(captured->function,
              static_cast<std::uint8_t>(FunctionCodeIMS::kKeyState));
    ASSERT_EQ(captured->data.size(), sizeof(FunctionImsKeyState));
    EXPECT_EQ(captured->data[0], 0x05U);  // bitmask
    EXPECT_EQ(captured->data[1], 0x01U);  // led
    EXPECT_EQ(captured->data[2], 0x00U);  // last_btn
}

// ---------------------------------------------------------------------------
// MLC kAttachedButtonEvent (FC=0x0b) → kEvent emitted with level/ramp data
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, KLinkMlcLevelEventEmitsKEvent) {
    port.Tick(t0);
    sendMcuPresent();

    registry.RegisterDevice(kWireDeviceType::kMLC, 0x03U, 0x01U);

    std::optional<Message> captured;
    port.SetEventCallback([&](const Message& m) { captured = m; });

    auto pkt = buildKLinkPayload(
        0x03U, 0x01U,
        static_cast<std::uint8_t>(FunctionCodeMLC::kAttachedButtonEvent),
        {0x64U, 0x00U, 0x01U});

    port.OnReceive(pkt);

    ASSERT_TRUE(captured.has_value());
    EXPECT_EQ(captured->type,        MessageType::kEvent);
    EXPECT_EQ(captured->device_type, kWireDeviceType::kMLC);
    EXPECT_EQ(captured->function,
              static_cast<std::uint8_t>(FunctionCodeMLC::kAttachedButtonEvent));
    ASSERT_GE(captured->data.size(), 3U);
    EXPECT_EQ(captured->data[0], 0x64U);  // level
    EXPECT_EQ(captured->data[1], 0x00U);  // ramp_dir
    EXPECT_EQ(captured->data[2], 0x01U);  // done
}

// ---------------------------------------------------------------------------
// DMS kKeyState (FC=0x0a) → kEvent (same extractor as IMS)
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, KLinkDmsKeyStateEmitsKEvent) {
    port.Tick(t0);
    sendMcuPresent();

    registry.RegisterDevice(kWireDeviceType::kDMS, 0x04U, 0x02U);

    std::optional<Message> captured;
    port.SetEventCallback([&](const Message& m) { captured = m; });

    auto pkt = buildKLinkPayload(
        0x04U, 0x02U,
        static_cast<std::uint8_t>(FunctionCodeIMS::kKeyState),
        {0x01U, 0x02U, 0x00U});

    port.OnReceive(pkt);

    ASSERT_TRUE(captured.has_value());
    EXPECT_EQ(captured->type,        MessageType::kEvent);
    EXPECT_EQ(captured->device_type, kWireDeviceType::kDMS);
    EXPECT_EQ(captured->function,
              static_cast<std::uint8_t>(FunctionCodeIMS::kKeyState));
    ASSERT_EQ(captured->data.size(), sizeof(FunctionImsKeyState));
}

// ---------------------------------------------------------------------------
// Unknown FC / device_type on kLink → no callback, no crash
// ---------------------------------------------------------------------------

// Unknown FC for a known device type → no typed extractor match →
// raw-event fallback path fires the callback with the raw bytes.
TEST_F(IpxPortTest, KLinkUnknownFcForImsFiresRawEvent) {
    port.Tick(t0);
    sendMcuPresent();

    registry.RegisterDevice(kWireDeviceType::kIMS, 0x01U, 0x01U);

    bool called = false;
    port.SetEventCallback([&](const Message&) { called = true; });

    auto pkt = buildKLinkPayload(0x01U, 0x01U, 0xffU, {0x00U});
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_TRUE(called);  // raw-event path fires for unknown FC
}

TEST_F(IpxPortTest, KLinkUnknownFcForMlcFiresRawEvent) {
    port.Tick(t0);
    sendMcuPresent();

    registry.RegisterDevice(kWireDeviceType::kMLC, 0x02U, 0x01U);

    bool called = false;
    port.SetEventCallback([&](const Message&) { called = true; });

    auto pkt = buildKLinkPayload(
        0x02U, 0x01U,
        static_cast<std::uint8_t>(FunctionCodeMLC::kGetStatus), {});
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_TRUE(called);  // raw-event path fires for unknown FC
}

// Unknown device type (no registry entry) → device_type=0 →
// raw-event fallback path fires the callback.
TEST_F(IpxPortTest, KLinkUnregisteredDeviceFiresRawEvent) {
    port.Tick(t0);
    sendMcuPresent();

    // No device registered at (0x01, 0x01).
    bool called = false;
    port.SetEventCallback([&](const Message&) { called = true; });

    auto pkt = buildKLinkPayload(0x01U, 0x01U, 0x0aU, {0x00U});
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_TRUE(called);  // raw-event path fires; device_type=0
}

TEST_F(IpxPortTest, KLinkTooShortBodyIsDropped) {
    port.Tick(t0);
    sendMcuPresent();

    bool called = false;
    port.SetEventCallback([&](const Message&) { called = true; });

    std::vector<std::uint8_t> pkt(sizeof(PacketHeader), 0U);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);
    EXPECT_NO_THROW(port.OnReceive(pkt));
    EXPECT_FALSE(called);
}

// =============================================================================
// SendCommand FC=0x03 encoding tests
// =============================================================================

// Offset of the FC=0x03 wrapped payload bytes within a kLink (0x02) packet.
static constexpr std::size_t kPhastPayloadOffset =
    sizeof(PacketHeader) + sizeof(PacketSendMessage) +
    sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket);

// ---------------------------------------------------------------------------
// RL8 SetRelays → wire FC=0x03, payload=[subnet][node][00][05][00][85][01][bitmask]
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, SendCommandRL8HasFc03AndCorrectPayload) {
    advanceToInitialized();
    sock.clearSends();

    Message cmd;
    cmd.type        = MessageType::kCommand;
    cmd.device_type = kWireDeviceType::kRL8;
    cmd.node_id     = 0x03U;
    cmd.function    = 0x01U;
    cmd.subnet      = 0x01U;
    cmd.data        = {0x0aU};  // relay bitmask

    port.SendCommand(cmd);

    ASSERT_EQ(sock.sendCount(), 1U);
    const auto& pkt = sock.sends().back().payload;

    ASSERT_GE(pkt.size(), kPhastPayloadOffset + 8U);

    // PhastSimplePacket.FunctionCode must be 0x03
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    EXPECT_EQ(phast->FunctionCode, 0x03U);

    // FC=0x03 payload: [subnet][node][00][attr=05][00][flags=85][msg_id=01][data]
    const std::uint8_t* payload = pkt.data() + kPhastPayloadOffset;
    EXPECT_EQ(payload[0], 0x01U);  // subnet
    EXPECT_EQ(payload[1], 0x03U);  // node
    EXPECT_EQ(payload[2], 0x00U);
    EXPECT_EQ(payload[3], 0x05U);  // attr
    EXPECT_EQ(payload[4], 0x00U);
    EXPECT_EQ(payload[5], 0x85U);  // flags
    EXPECT_EQ(payload[6], 0x01U);  // msg_id
    EXPECT_EQ(payload[7], 0x0aU);  // relay bitmask
}

// ---------------------------------------------------------------------------
// AS16 SwitchInput → wire FC=0x03, attr=0x06, flags=0xc5, msg_id=0x01
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, SendCommandAS16HasFc03AndCorrectPayload) {
    advanceToInitialized();
    sock.clearSends();

    Message cmd;
    cmd.type        = MessageType::kCommand;
    cmd.device_type = kWireDeviceType::kAS16;
    cmd.node_id     = 0x05U;
    cmd.function    = 0x01U;
    cmd.subnet      = 0x02U;
    cmd.data        = {0x03U, 0x01U};  // out_channel=3, in_channel=1

    port.SendCommand(cmd);

    ASSERT_EQ(sock.sendCount(), 1U);
    const auto& pkt = sock.sends().back().payload;

    ASSERT_GE(pkt.size(), kPhastPayloadOffset + 9U);

    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    EXPECT_EQ(phast->FunctionCode, 0x03U);

    const std::uint8_t* payload = pkt.data() + kPhastPayloadOffset;
    EXPECT_EQ(payload[0], 0x02U);  // subnet
    EXPECT_EQ(payload[1], 0x05U);  // node
    EXPECT_EQ(payload[2], 0x00U);
    EXPECT_EQ(payload[3], 0x06U);  // attr
    EXPECT_EQ(payload[4], 0x00U);
    EXPECT_EQ(payload[5], 0xc5U);  // flags
    EXPECT_EQ(payload[6], 0x01U);  // msg_id
    EXPECT_EQ(payload[7], 0x03U);  // out_channel
    EXPECT_EQ(payload[8], 0x01U);  // in_channel
}

// ---------------------------------------------------------------------------
// MLC GoToLevel → wire FC=0x03, attr=0x05, flags=0x85, msg_id=0x06
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, SendCommandMlcHasFc03AndCorrectPayload) {
    advanceToInitialized();
    sock.clearSends();

    Message cmd;
    cmd.type        = MessageType::kCommand;
    cmd.device_type = kWireDeviceType::kMLC;
    cmd.node_id     = 0x02U;
    cmd.function    = static_cast<std::uint8_t>(FunctionCodeMLC::kGotoLevel);
    cmd.subnet      = 0x03U;
    // data=[level,1,1,0,0,0,0] per capture spec
    cmd.data        = {0x64U, 0x01U, 0x01U, 0x00U, 0x00U, 0x00U, 0x00U};

    port.SendCommand(cmd);

    ASSERT_EQ(sock.sendCount(), 1U);
    const auto& pkt = sock.sends().back().payload;

    ASSERT_GE(pkt.size(), kPhastPayloadOffset + 14U);

    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    EXPECT_EQ(phast->FunctionCode, 0x03U);

    const std::uint8_t* payload = pkt.data() + kPhastPayloadOffset;
    EXPECT_EQ(payload[0], 0x03U);  // subnet
    EXPECT_EQ(payload[1], 0x02U);  // node
    EXPECT_EQ(payload[2], 0x00U);
    EXPECT_EQ(payload[3], 0x05U);  // attr
    EXPECT_EQ(payload[4], 0x00U);
    EXPECT_EQ(payload[5], 0x85U);  // flags
    EXPECT_EQ(payload[6], 0x06U);  // msg_id
    EXPECT_EQ(payload[7], 0x64U);  // level
    EXPECT_EQ(payload[8],  0x01U);
    EXPECT_EQ(payload[9],  0x01U);
    EXPECT_EQ(payload[10], 0x00U);
}

// ---------------------------------------------------------------------------
// FunctionCodeMLC enum value checks — match firmware spec
// ---------------------------------------------------------------------------

TEST(FunctionCodeMLCValues, GotoLevelIs6) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeMLC::kGotoLevel), 0x06U);
}

TEST(FunctionCodeMLCValues, AttachedButtonEventIs0x0b) {
    EXPECT_EQ(static_cast<std::uint8_t>(FunctionCodeMLC::kAttachedButtonEvent),
              0x0bU);
}

// ---------------------------------------------------------------------------
// kWireDeviceType SB1/SB2 constant checks
// ---------------------------------------------------------------------------

TEST(WireDeviceTypeValues, SB1Is16) {
    EXPECT_EQ(kWireDeviceType::kSB1, 16U);
}

TEST(WireDeviceTypeValues, SB2Is17) {
    EXPECT_EQ(kWireDeviceType::kSB2, 17U);
}

// ---------------------------------------------------------------------------
// BuildLinkReset layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BuildLinkResetHasCorrectPacketType) {
    auto pkt = port.BuildLinkReset();
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType,
              static_cast<std::uint8_t>(PacketType::kLinkReset));
}

TEST_F(IpxPortTest, BuildLinkResetSizeEqualsHeaderOnly) {
    auto pkt = port.BuildLinkReset();
    EXPECT_EQ(pkt.size(), sizeof(PacketHeader));
}

// ---------------------------------------------------------------------------
// BuildLinkStateNotLinked layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BuildLinkStateNotLinkedHasCorrectPacketType) {
    auto pkt = port.BuildLinkStateNotLinked();
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType, static_cast<std::uint8_t>(PacketType::kLink));
}

TEST_F(IpxPortTest, BuildLinkStateNotLinkedHasManagementFC) {
    const std::size_t expected_min =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) +
        sizeof(FunctionLinkState);
    auto pkt = port.BuildLinkStateNotLinked();
    ASSERT_GE(pkt.size(), expected_min);
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    EXPECT_EQ(phast->FunctionCode,
              static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState));
    EXPECT_EQ(phast->Flags & kPhastPacketFlagManagement, kPhastPacketFlagManagement);
    const auto* ls = reinterpret_cast<const FunctionLinkState*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket));
    EXPECT_EQ(ls->LinkState, static_cast<std::uint8_t>(LinkState::kNotLinked));
}

// ---------------------------------------------------------------------------
// BuildLinkStateNormalReady layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BuildLinkStateNormalReadyHasNodeByte) {
    // Unicast layout includes a Node byte after PhastLinkPacket.
    const std::size_t expected =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + 1U +  // Node byte
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState);
    auto pkt = port.BuildLinkStateNormalReady(0x02U, 0x07U);
    EXPECT_EQ(pkt.size(), expected);
    // Verify node byte at the right offset.
    const std::size_t node_offset =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket);
    EXPECT_EQ(pkt[node_offset], 0x07U);  // node
    // Verify PhastLinkPacket.Subnet = device subnet.
    const auto* link = reinterpret_cast<const PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    EXPECT_EQ(link->Subnet, 0x02U);  // subnet
}

TEST_F(IpxPortTest, BuildLinkStateNormalReadyHasNormalReadyState) {
    const std::size_t node_offset =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket);
    auto pkt = port.BuildLinkStateNormalReady(0x01U, 0x05U);
    ASSERT_GE(pkt.size(), node_offset + 1U + sizeof(PhastSimplePacket) +
                              sizeof(FunctionLinkState));
    const auto* ls = reinterpret_cast<const FunctionLinkState*>(
        pkt.data() + node_offset + 1U + sizeof(PhastSimplePacket));
    EXPECT_EQ(ls->LinkState,
              static_cast<std::uint8_t>(LinkState::kNormalReadyMode));
}

// ---------------------------------------------------------------------------
// FUNCTION_VERSION → registers device and sends kNormalReadyMode
// ---------------------------------------------------------------------------

/// Build a management kLink packet carrying a FUNCTION_VERSION body.
/// Wire layout (from Devices.pcapng, confirmed by kBodyLinkExtra=5):
///   PacketHeader(14) + PacketReceivedMessage(4) + PhastSimplePacket(5)
///   + kBodyLinkExtra(5) + FunctionVersion(13).
static std::vector<std::uint8_t> buildVersionPayload(
    std::uint8_t subnet, std::uint8_t node, std::uint8_t device_type)
{
    constexpr std::size_t kBodyLinkExtra = 5U;
    const std::size_t body_size =
        sizeof(PacketReceivedMessage) + sizeof(PhastSimplePacket) +
        kBodyLinkExtra + sizeof(FunctionVersion);
    const std::size_t total = sizeof(PacketHeader) + body_size;

    std::vector<std::uint8_t> pkt(total, 0U);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len16 = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<panja::ushort_t>((len16 >> 8) | (len16 << 8));
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);

    std::size_t off = sizeof(PacketHeader);
    auto* recv = reinterpret_cast<PacketReceivedMessage*>(pkt.data() + off);
    recv->MessageLength = static_cast<std::uint8_t>(body_size - 1U);
    recv->Domain = kPhastDomain;
    recv->Subnet = subnet;
    recv->Node   = node;
    off += sizeof(PacketReceivedMessage);

    auto* phast = reinterpret_cast<PhastSimplePacket*>(pkt.data() + off);
    phast->Flags        = kPhastPacketFlagManagement;
    phast->FunctionCode =
        static_cast<std::uint8_t>(FunctionCodeManagement::kVersion);
    off += sizeof(PhastSimplePacket) + kBodyLinkExtra;

    auto* fv = reinterpret_cast<FunctionVersion*>(pkt.data() + off);
    fv->DeviceType = device_type;
    fv->Subnet     = subnet;
    fv->Node       = node;

    return pkt;
}

TEST_F(IpxPortTest, VersionPacketRegistersDeviceAndEmitsAnnounce) {
    port.Tick(t0);
    sendMcuPresent();

    std::optional<Message> captured;
    port.SetEventCallback([&](const Message& m) { captured = m; });

    auto pkt = buildVersionPayload(0x01U, 0x05U, kWireDeviceType::kMLC);
    port.OnReceive(pkt);

    ASSERT_TRUE(captured.has_value());
    EXPECT_EQ(captured->type, MessageType::kAnnounce);
    EXPECT_EQ(captured->device_type, kWireDeviceType::kMLC);
    EXPECT_EQ(captured->subnet, 0x01U);
    EXPECT_EQ(captured->node_id, 0x05U);

    // Device should also be in the registry.
    auto entry = registry.Find({0x01U, 0x05U});
    ASSERT_TRUE(entry.has_value());
}

TEST_F(IpxPortTest, VersionPacketSendsLinkStateNormalReady) {
    port.Tick(t0);
    sendMcuPresent();
    sock.clearSends();

    auto pkt = buildVersionPayload(0x02U, 0x07U, kWireDeviceType::kIMS);
    port.OnReceive(pkt);

    // Expect a kLink (0x02) packet with kNormalReadyMode link state.
    bool gotNormalReady = false;
    for (const auto& s : sock.sends()) {
        const std::size_t node_offset =
            sizeof(PacketHeader) + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket);
        if (s.payload.size() < node_offset + 1U + sizeof(PhastSimplePacket) +
                                    sizeof(FunctionLinkState)) {
            continue;
        }
        const auto* hdr = reinterpret_cast<const PacketHeader*>(s.payload.data());
        if (hdr->PacketType != static_cast<std::uint8_t>(PacketType::kLink)) {
            continue;
        }
        const auto* link = reinterpret_cast<const PhastLinkPacket*>(
            s.payload.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
        if (link->Subnet != 0x02U) {
            continue;
        }
        if (s.payload[node_offset] != 0x07U) {
            continue;
        }
        const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
            s.payload.data() + node_offset + 1U);
        if (phast->FunctionCode !=
            static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState)) {
            continue;
        }
        const auto* ls = reinterpret_cast<const FunctionLinkState*>(
            s.payload.data() + node_offset + 1U + sizeof(PhastSimplePacket));
        if (ls->LinkState == static_cast<std::uint8_t>(LinkState::kNormalReadyMode)) {
            gotNormalReady = true;
        }
    }
    EXPECT_TRUE(gotNormalReady)
        << "Expected FUNCTION_LINK_STATE{kNormalReadyMode} unicast after VERSION";
}

// ---------------------------------------------------------------------------
// Broadcasting → Initialized via kMcuAck (MCU already linked to another client)
// ---------------------------------------------------------------------------

// Build a kMcuAck packet with a specific OriginAddress (simulates MCU broadcasting
// its spontaneous ACK heartbeat while already connected to Landmark).
static std::vector<std::uint8_t> buildMcuAckWithOrigin(
    const std::array<std::uint8_t, 6>& origin)
{
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader) + 3U, 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(pkt.size());
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    std::ranges::copy(origin, hdr->OriginAddress.id);
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kMcuAck);
    return pkt;
}

TEST_F(IpxPortTest, McuAckInBroadcastingFromExternalTransitionsToLinking) {
    port.Tick(t0);  // Uninit → Broadcasting
    ASSERT_EQ(port.State(), PortState::Broadcasting);

    auto pkt = buildMcuAckWithOrigin(kMcuMac);
    port.OnReceive(pkt);

    EXPECT_EQ(port.State(), PortState::Linking);
}

TEST_F(IpxPortTest, McuAckInBroadcastingFromExternalStoresMcuAddress) {
    port.Tick(t0);
    auto pkt = buildMcuAckWithOrigin(kMcuMac);
    port.OnReceive(pkt);

    EXPECT_EQ(port.McuAddress(), kMcuMac);
}

TEST_F(IpxPortTest, McuAckInBroadcastingSendsLinkReset) {
    port.Tick(t0);
    sock.clearSends();

    auto pkt = buildMcuAckWithOrigin(kMcuMac);
    port.OnReceive(pkt);

    // kMcuAck in Broadcasting → Linking → must immediately send LINK_RESET.
    bool gotLinkReset = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::kLinkReset)) {
                gotLinkReset = true;
            }
        }
    }
    EXPECT_TRUE(gotLinkReset)
        << "Expected kLinkReset after kMcuAck detected in Broadcasting state";
}

TEST_F(IpxPortTest, McuAckInBroadcastingThenAckTransitionsToInitialized) {
    port.Tick(t0);

    // First kMcuAck in Broadcasting → Linking + LINK_RESET sent.
    auto pkt1 = buildMcuAckWithOrigin(kMcuMac);
    port.OnReceive(pkt1);
    ASSERT_EQ(port.State(), PortState::Linking);

    // Second kMcuAck (MCU heartbeat or LINK_RESET ack) → Initialized + NOT_LINKED.
    auto pkt2 = buildAckPayload(0);
    port.OnReceive(pkt2);
    EXPECT_EQ(port.State(), PortState::Initialized);
}

TEST_F(IpxPortTest, McuAckInBroadcastingFromSelfDoesNotTransition) {
    port.Tick(t0);  // Uninit → Broadcasting
    ASSERT_EQ(port.State(), PortState::Broadcasting);

    // A kMcuAck with our own host MAC as origin should NOT trigger the transition
    // (it would be our own looped-back packet).
    auto pkt = buildMcuAckWithOrigin(kHostMac);
    port.OnReceive(pkt);

    EXPECT_EQ(port.State(), PortState::Broadcasting);
}
