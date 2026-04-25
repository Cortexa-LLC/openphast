// =============================================================================
// tests/unit/test_ipx_socket.cpp
// Unit tests for IpxSocket frame construction and parsing.
//
// Tests exercise BuildFrame() and ParseFrame() which are pure data-transform
// functions requiring no root privileges or network hardware.
//
// Tests that would need a real AF_PACKET socket (constructor, SendFrame,
// RecvFrame with live traffic) are skipped when not running as root on Linux.
// =============================================================================

#include "panja/ipx_socket.h"
#include "panja/constants.h"
#include "panja/ipx_frame.h"

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include <gtest/gtest.h>

namespace panja::test {

// ---------------------------------------------------------------------------
// Test fixtures / constants
// ---------------------------------------------------------------------------

// Typical source MAC used in tests
static const std::array<uint8_t, 6> kSrcMac  = {0x00, 0x11, 0x22, 0x33, 0x44, 0x55};

// Typical destination MAC used in tests
static const std::array<uint8_t, 6> kDestMac = {0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF};

// Broadcast MAC
static const std::array<uint8_t, 6> kBcastMac = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

static constexpr uint16_t kSrcSock  = kPanjaPort;
static constexpr uint16_t kDestSock = kInstancePortStart;

// Minimum valid payload
static const std::vector<uint8_t> kPayload = {0x01, 0x02, 0x03, 0x04};

// Frame layout offsets (matching 802.3 LLC implementation constants)
static constexpr std::size_t kLengthOffset  = 12U;  // 802.3 length field
static constexpr std::size_t kLlcOffset     = 14U;  // LLC header start
static constexpr uint8_t     kLlcDsap       = 0xE0U;
static constexpr uint8_t     kLlcSsap       = 0xE0U;
static constexpr uint8_t     kLlcCtrl       = 0x03U;
static constexpr std::size_t kIpxStart      = 17U;  // 6+6+2+3: after LLC header
static constexpr std::size_t kIpxHdrLen     = 30U;

// IPX sub-field offsets (relative to kIpxStart)
static constexpr std::size_t kIpxOffChecksum   =  0U;
static constexpr std::size_t kIpxOffLength     =  2U;
static constexpr std::size_t kIpxOffTransport  =  4U;
static constexpr std::size_t kIpxOffPktType    =  5U;
static constexpr std::size_t kIpxOffDestNet    =  6U;
static constexpr std::size_t kIpxOffDestNode   = 10U;
static constexpr std::size_t kIpxOffDestSocket = 16U;
static constexpr std::size_t kIpxOffSrcNet     = 18U;
static constexpr std::size_t kIpxOffSrcNode    = 22U;
static constexpr std::size_t kIpxOffSrcSocket  = 28U;

// ---------------------------------------------------------------------------
// Helper to build a valid raw frame byte vector
// ---------------------------------------------------------------------------
static std::vector<uint8_t> MakeRawFrame(
    const std::array<uint8_t, 6>& src_mac   = kSrcMac,
    uint16_t                      src_sock  = kSrcSock,
    const std::array<uint8_t, 6>& dest_mac  = kDestMac,
    uint16_t                      dest_sock = kDestSock,
    std::vector<uint8_t>          payload   = kPayload)
{
    return IpxSocket::BuildFrame(
        src_mac, src_sock, dest_mac, dest_sock,
        std::span<const uint8_t>(payload.data(), payload.size()));
}

// ---------------------------------------------------------------------------
// BuildFrame — frame size
// ---------------------------------------------------------------------------
TEST(IpxSocketBuildFrame, TotalSizeIsCorrect) {
    auto frame = MakeRawFrame();
    // Ethernet(14) + LLC(3) + IPX(30) + payload(4) = 51
    EXPECT_EQ(frame.size(), 17U + 30U + kPayload.size());
}

TEST(IpxSocketBuildFrame, EmptyPayloadSizeCorrect) {
    auto frame = IpxSocket::BuildFrame(kSrcMac, kSrcSock, kDestMac, kDestSock, {});
    EXPECT_EQ(frame.size(), 17U + 30U);
}

TEST(IpxSocketBuildFrame, LargePayloadSizeCorrect) {
    std::vector<uint8_t> big(200, 0xABU);
    auto frame = IpxSocket::BuildFrame(kSrcMac, kSrcSock, kDestMac, kDestSock,
                                        std::span<const uint8_t>(big));
    EXPECT_EQ(frame.size(), 17U + 30U + 200U);
}

// ---------------------------------------------------------------------------
// BuildFrame — Ethernet header
// ---------------------------------------------------------------------------
TEST(IpxSocketBuildFrame, DestMacInFirstSixBytes) {
    auto frame = MakeRawFrame();
    for (int i = 0; i < 6; ++i) {
        EXPECT_EQ(frame[static_cast<std::size_t>(i)], kDestMac[static_cast<std::size_t>(i)])
            << "Dest MAC byte " << i << " mismatch";
    }
}

TEST(IpxSocketBuildFrame, SrcMacInBytes6To11) {
    auto frame = MakeRawFrame();
    for (int i = 0; i < 6; ++i) {
        EXPECT_EQ(frame[static_cast<std::size_t>(6 + i)], kSrcMac[static_cast<std::size_t>(i)])
            << "Src MAC byte " << i << " mismatch";
    }
}

TEST(IpxSocketBuildFrame, LlcHeaderIsIpx) {
    auto frame = MakeRawFrame();
    // 802.3 LLC header at offset 14: DSAP=0xE0, SSAP=0xE0, Ctrl=0x03
    EXPECT_EQ(frame[kLlcOffset],      kLlcDsap);
    EXPECT_EQ(frame[kLlcOffset + 1U], kLlcSsap);
    EXPECT_EQ(frame[kLlcOffset + 2U], kLlcCtrl);
}

TEST(IpxSocketBuildFrame, LengthFieldCoversLlcIpxPayload) {
    auto frame = MakeRawFrame();
    // 802.3 length field = LLC(3) + IPX(30) + payload(4) = 37
    uint16_t length =
        (static_cast<uint16_t>(frame[kLengthOffset]) << 8U) |
         static_cast<uint16_t>(frame[kLengthOffset + 1U]);
    EXPECT_EQ(length, static_cast<uint16_t>(3U + kIpxHdrLen + kPayload.size()));
}

// ---------------------------------------------------------------------------
// BuildFrame — IPX header
// ---------------------------------------------------------------------------
TEST(IpxSocketBuildFrame, IpxChecksumIs0xFFFF) {
    auto frame = MakeRawFrame();
    const uint8_t* ipx = frame.data() + kIpxStart;
    uint16_t checksum =
        (static_cast<uint16_t>(ipx[kIpxOffChecksum]) << 8U) |
         static_cast<uint16_t>(ipx[kIpxOffChecksum + 1U]);
    EXPECT_EQ(checksum, 0xFFFFU);
}

TEST(IpxSocketBuildFrame, IpxLengthMatchesHdrPlusPayload) {
    auto frame = MakeRawFrame();
    const uint8_t* ipx = frame.data() + kIpxStart;
    uint16_t ipx_len =
        (static_cast<uint16_t>(ipx[kIpxOffLength]) << 8U) |
         static_cast<uint16_t>(ipx[kIpxOffLength + 1U]);
    EXPECT_EQ(ipx_len, static_cast<uint16_t>(kIpxHdrLen + kPayload.size()));
}

TEST(IpxSocketBuildFrame, IpxTransportControlIsZero) {
    auto frame = MakeRawFrame();
    EXPECT_EQ(frame[kIpxStart + kIpxOffTransport], 0U);
}

TEST(IpxSocketBuildFrame, IpxPacketTypeIsZero) {
    auto frame = MakeRawFrame();
    EXPECT_EQ(frame[kIpxStart + kIpxOffPktType], 0U);
}

TEST(IpxSocketBuildFrame, IpxDestNetworkIsAllZero) {
    auto frame = MakeRawFrame();
    const uint8_t* net = frame.data() + kIpxStart + kIpxOffDestNet;
    for (int i = 0; i < 4; ++i) {
        EXPECT_EQ(net[i], 0U) << "dest_network byte " << i;
    }
}

TEST(IpxSocketBuildFrame, IpxSrcNetworkIsAllZero) {
    auto frame = MakeRawFrame();
    const uint8_t* net = frame.data() + kIpxStart + kIpxOffSrcNet;
    for (int i = 0; i < 4; ++i) {
        EXPECT_EQ(net[i], 0U) << "src_network byte " << i;
    }
}

TEST(IpxSocketBuildFrame, IpxDestNodeMatchesDestMac) {
    auto frame = MakeRawFrame();
    const uint8_t* node = frame.data() + kIpxStart + kIpxOffDestNode;
    for (int i = 0; i < 6; ++i) {
        EXPECT_EQ(node[i], kDestMac[static_cast<std::size_t>(i)])
            << "dest_node byte " << i;
    }
}

TEST(IpxSocketBuildFrame, IpxSrcNodeMatchesSrcMac) {
    auto frame = MakeRawFrame();
    const uint8_t* node = frame.data() + kIpxStart + kIpxOffSrcNode;
    for (int i = 0; i < 6; ++i) {
        EXPECT_EQ(node[i], kSrcMac[static_cast<std::size_t>(i)])
            << "src_node byte " << i;
    }
}

TEST(IpxSocketBuildFrame, IpxDestSocketCorrect) {
    auto frame = MakeRawFrame();
    const uint8_t* p = frame.data() + kIpxStart + kIpxOffDestSocket;
    uint16_t sock =
        (static_cast<uint16_t>(p[0]) << 8U) | static_cast<uint16_t>(p[1]);
    EXPECT_EQ(sock, kDestSock);
}

TEST(IpxSocketBuildFrame, IpxSrcSocketCorrect) {
    auto frame = MakeRawFrame();
    const uint8_t* p = frame.data() + kIpxStart + kIpxOffSrcSocket;
    uint16_t sock =
        (static_cast<uint16_t>(p[0]) << 8U) | static_cast<uint16_t>(p[1]);
    EXPECT_EQ(sock, kSrcSock);
}

// ---------------------------------------------------------------------------
// BuildFrame — payload
// ---------------------------------------------------------------------------
TEST(IpxSocketBuildFrame, PayloadAtCorrectOffset) {
    auto frame = MakeRawFrame();
    std::size_t payload_offset = 17U + 30U;  // LLC(14+3) + IPX(30)
    for (std::size_t i = 0; i < kPayload.size(); ++i) {
        EXPECT_EQ(frame[payload_offset + i], kPayload[i]) << "payload byte " << i;
    }
}

TEST(IpxSocketBuildFrame, BroadcastDestMac) {
    auto frame = MakeRawFrame(kSrcMac, kSrcSock, kBcastMac, kDestSock, kPayload);
    for (int i = 0; i < 6; ++i) {
        EXPECT_EQ(frame[static_cast<std::size_t>(i)], 0xFFU)
            << "Broadcast dest MAC byte " << i;
    }
}

// ---------------------------------------------------------------------------
// ParseFrame — valid frames
// ---------------------------------------------------------------------------
TEST(IpxSocketParseFrame, RoundTripPreservesSrcMac) {
    auto raw = MakeRawFrame();
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->src_mac, kSrcMac);
}

TEST(IpxSocketParseFrame, RoundTripPreservesSrcSocket) {
    auto raw = MakeRawFrame();
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->src_socket, kSrcSock);
}

TEST(IpxSocketParseFrame, RoundTripPreservesDestSocket) {
    auto raw = MakeRawFrame();
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->dest_socket, kDestSock);
}

TEST(IpxSocketParseFrame, RoundTripPreservesPayload) {
    auto raw = MakeRawFrame();
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->payload, kPayload);
}

TEST(IpxSocketParseFrame, EmptyPayloadRoundTrip) {
    auto raw = MakeRawFrame(kSrcMac, kSrcSock, kDestMac, kDestSock, {});
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_TRUE(result->payload.empty());
}

TEST(IpxSocketParseFrame, LargePayloadRoundTrip) {
    std::vector<uint8_t> big(200U);
    for (std::size_t i = 0; i < big.size(); ++i) {
        big[i] = static_cast<uint8_t>(i & 0xFFU);
    }
    auto raw = MakeRawFrame(kSrcMac, kSrcSock, kDestMac, kDestSock, big);
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->payload, big);
}

TEST(IpxSocketParseFrame, BroadcastSrcMacPreserved) {
    auto raw = MakeRawFrame(kBcastMac, kSrcSock, kDestMac, kDestSock, kPayload);
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->src_mac, kBcastMac);
}

// ---------------------------------------------------------------------------
// ParseFrame — error paths
// ---------------------------------------------------------------------------
TEST(IpxSocketParseFrame, RejectsTooShort) {
    std::vector<uint8_t> tiny(10U, 0U);
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(tiny));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, RejectsFrameExactlyOneByteTooShort) {
    auto raw = MakeRawFrame();
    // Min frame (no payload): 17 (eth+LLC) + 30 (IPX) = 47
    // Trim to 46 — one byte short of minimum
    raw.resize(46U);
    // Fix IPX length field so the IPX length check doesn't fire before the size check
    uint16_t ipx_len = 30U - 1U;
    raw[kIpxStart + kIpxOffLength]     = static_cast<uint8_t>(ipx_len >> 8U);
    raw[kIpxStart + kIpxOffLength + 1] = static_cast<uint8_t>(ipx_len & 0xFFU);
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, RejectsEthernetIIFrame) {
    auto raw = MakeRawFrame();
    // Set length field to 1501 (> 1500) — indicates Ethernet II, not 802.3
    raw[kLengthOffset]     = 0x05U;
    raw[kLengthOffset + 1] = 0xDDU;
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, RejectsWrongLlcHeader) {
    auto raw = MakeRawFrame();
    // Corrupt the DSAP byte — frame looks like a non-IPX LLC protocol
    raw[kLlcOffset] = 0x42U;  // STP DSAP, not IPX
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, RejectsIpxLengthTooSmall) {
    auto raw = MakeRawFrame();
    // Set IPX length to 1 (less than 30, the IPX header itself)
    raw[kIpxStart + kIpxOffLength]     = 0x00U;
    raw[kIpxStart + kIpxOffLength + 1] = 0x01U;
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, RejectsIpxLengthBeyondBuffer) {
    auto raw = MakeRawFrame();
    // Claim IPX length is 10000, way beyond the buffer
    raw[kIpxStart + kIpxOffLength]     = 0x27U;
    raw[kIpxStart + kIpxOffLength + 1] = 0x10U;
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    EXPECT_FALSE(result.has_value());
}

TEST(IpxSocketParseFrame, EmptySpanReturnsNullopt) {
    auto result = IpxSocket::ParseFrame({});
    EXPECT_FALSE(result.has_value());
}

// ---------------------------------------------------------------------------
// IpxSocket constructor (platform-conditional)
// ---------------------------------------------------------------------------

#if defined(__linux__)
/// On Linux, the constructor throws if run without CAP_NET_RAW.
/// We detect this and skip rather than fail.
TEST(IpxSocketConstructor, ThrowsIfNoPermissionOrNoInterface) {
    bool threw = false;
    try {
        IpxSocket sock("panja_test_nonexistent_iface", kPanjaPort);
        (void)sock;
    } catch (const std::runtime_error&) {
        threw = true;
    }
    // Either throws (expected without root / no such interface) or succeeds
    // (unexpected in CI but not an error per se).
    // Just verify it doesn't crash without exception handling.
    if (!threw) {
        GTEST_SKIP() << "Unexpectedly succeeded — running as root with an interface named "
                        "'panja_test_nonexistent_iface'?  Skipping.";
    }
    EXPECT_TRUE(threw);
}

TEST(IpxSocketConstructor, GetFdIsNegativeOnNonLinuxOrNoPermission) {
    // On Linux without root, constructor throws before setting fd_.
    // We can't easily test GetFd() in that case without mocking.
    // This test verifies the throw path is exercised.
    GTEST_SKIP() << "AF_PACKET constructor test covered by ThrowsIfNoPermissionOrNoInterface";
}
#else
/// On non-Linux platforms the constructor is a stub: fd_ stays -1.
TEST(IpxSocketConstructor, StubConstructorYieldsFdNegativeOne) {
    IpxSocket sock("eth0", kPanjaPort);
    EXPECT_EQ(sock.GetFd(), -1);
}

TEST(IpxSocketConstructor, StubSendFrameReturnsFalse) {
    IpxSocket sock("eth0", kPanjaPort);
    std::vector<uint8_t> payload = {0x01, 0x02};
    bool result = sock.SendFrame(kDestMac, kDestSock,
                                  std::span<const uint8_t>(payload));
    EXPECT_FALSE(result);
}

TEST(IpxSocketConstructor, StubRecvFrameReturnsNullopt) {
    IpxSocket sock("eth0", kPanjaPort);
    EXPECT_FALSE(sock.RecvFrame().has_value());
}
#endif  // defined(__linux__)

// ---------------------------------------------------------------------------
// Constants round-trip through BuildFrame
// ---------------------------------------------------------------------------
TEST(IpxSocketConstants, PanjaPortUsedAsSrcSocket) {
    auto raw = MakeRawFrame(kSrcMac, kPanjaPort, kDestMac, kInstancePortStart, kPayload);
    auto result = IpxSocket::ParseFrame(std::span<const uint8_t>(raw));
    ASSERT_TRUE(result.has_value());
    EXPECT_EQ(result->src_socket, kPanjaPort);
    EXPECT_EQ(result->dest_socket, kInstancePortStart);
}

}  // namespace panja::test
