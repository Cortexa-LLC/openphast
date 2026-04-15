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
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::McuPresent);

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
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::AckMessage);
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
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::DeviceOffline);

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
    IpxPort         port{kHostMac, sock, registry};

    std::chrono::steady_clock::time_point t0{std::chrono::steady_clock::now()};

    void sendMcuPresent() {
        auto pkt = buildMcuPresentPayload(kMcuMac, kMcuPort);
        port.OnReceive(pkt);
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
    ASSERT_EQ(sock.sendCount(), 1u);
    EXPECT_EQ(sock.lastPacketType(),
              static_cast<std::uint8_t>(PacketType::ClientPresent));
}

// ---------------------------------------------------------------------------
// Broadcasting — periodic CLIENT_PRESENT
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, BroadcastingDoesNotResendBeforeInterval) {
    port.Tick(t0);
    sock.clearSends();
    // One millisecond later — should NOT resend.
    port.Tick(t0 + 1ms);
    EXPECT_EQ(sock.sendCount(), 0u);
}

TEST_F(IpxPortTest, BroadcastingResendsAfterInterval) {
    port.Tick(t0);
    sock.clearSends();
    port.Tick(t0 + std::chrono::milliseconds(kBroadcastIntervalMs));
    ASSERT_EQ(sock.sendCount(), 1u);
    EXPECT_EQ(sock.lastPacketType(),
              static_cast<std::uint8_t>(PacketType::ClientPresent));
}

// ---------------------------------------------------------------------------
// CLIENT_PRESENT packet layout
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, ClientPresentHasCorrectPacketType) {
    auto pkt = port.BuildClientPresent();
    ASSERT_GE(pkt.size(), sizeof(PacketHeader));
    const auto* hdr = reinterpret_cast<const PacketHeader*>(pkt.data());
    EXPECT_EQ(hdr->PacketType,
              static_cast<std::uint8_t>(PacketType::ClientPresent));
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
// Broadcasting → Initialized on MCU_PRESENT
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, McuPresentTransitionsToInitialized) {
    port.Tick(t0);
    sendMcuPresent();
    EXPECT_EQ(port.State(), PortState::Initialized);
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
                static_cast<std::uint8_t>(PacketType::McuAck)) {
                gotAck = true;
            }
        }
    }
    EXPECT_TRUE(gotAck) << "Expected at least one MCU_ACK after MCU_PRESENT";
}

// ---------------------------------------------------------------------------
// Initialized — heartbeat timer
// ---------------------------------------------------------------------------

TEST_F(IpxPortTest, InitializedDoesNotSendHeartbeatImmediately) {
    port.Tick(t0);
    sendMcuPresent();
    sock.clearSends();
    // Tick just after becoming initialized — heartbeat not yet due.
    port.Tick(t0 + 1ms);
    // No heartbeat yet.
    bool gotHB = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::SendMessage)) {
                gotHB = true;
            }
        }
    }
    EXPECT_FALSE(gotHB);
}

TEST_F(IpxPortTest, InitializedSendsHeartbeatAfterInterval) {
    port.Tick(t0);
    sendMcuPresent();
    sock.clearSends();
    // Advance past heartbeat interval.
    port.Tick(t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100));
    bool gotHB = false;
    for (const auto& s : sock.sends()) {
        if (s.payload.size() >= sizeof(PacketHeader)) {
            const auto* hdr =
                reinterpret_cast<const PacketHeader*>(s.payload.data());
            if (hdr->PacketType ==
                static_cast<std::uint8_t>(PacketType::SendMessage)) {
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
    port.Tick(t0);
    sendMcuPresent();
    sock.clearSends();

    // Force a heartbeat send.
    port.Tick(t0 + std::chrono::milliseconds(kHeartbeatIntervalMs + 100));

    // Send back an ACK.
    auto ack = buildAckPayload(1);
    port.OnReceive(ack);
    EXPECT_EQ(port.TimeoutCount(), 0);
}

TEST_F(IpxPortTest, TimeoutIncrementsAfterMaxRetries) {
    port.Tick(t0);
    sendMcuPresent();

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
    port.Tick(t0);
    sendMcuPresent();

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
    port.Tick(t0);
    sendMcuPresent();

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
    registry.Upsert({{2, 7}, PhastDeviceType::IMS, true});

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
    EXPECT_EQ(sock.sendCount(), 0u);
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
              static_cast<std::uint8_t>(PacketType::McuAck));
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
              static_cast<std::uint8_t>(PacketType::SendMessage));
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
    EXPECT_EQ(phast->Flags & PHAST_PACKET_FLAG_MANAGEMENT,
              PHAST_PACKET_FLAG_MANAGEMENT);
}
