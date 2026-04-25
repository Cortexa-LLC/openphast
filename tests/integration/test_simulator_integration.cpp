// =============================================================================
// tests/integration/test_simulator_integration.cpp
// Integration tests for PanjaSimulator — verifies that the simulator speaks
// PHAST over a loopback AF_PACKET socket and that a second socket can observe
// the MCU_PRESENT broadcast and the device Version announcements.
//
// ALL tests in this file require CAP_NET_RAW (root) to open AF_PACKET sockets.
// If the process lacks the privilege every test calls GTEST_SKIP() cleanly.
//
// On non-Linux platforms the entire test suite is skipped via GTEST_SKIP()
// because AF_PACKET is a Linux-only API.
// =============================================================================

#include <gtest/gtest.h>

#include <array>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>
#include <thread>
#include <vector>

#include "panja/constants.h"
#include "panja/device_types.h"
#include "panja/ipx_socket.h"
#include "panja/packet.h"
#include "simulator/panja_simulator.h"

#if defined(__linux__)

#include <arpa/inet.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <sys/socket.h>
#include <unistd.h>

#endif  // defined(__linux__)

namespace panja::test {

// ===========================================================================
// Fixture
// ===========================================================================

class SimulatorIntegrationTest : public ::testing::Test {
protected:
    void SetUp() override {
#if !defined(__linux__)
        GTEST_SKIP() << "PanjaSimulator requires Linux AF_PACKET (not available on this platform)";
#else
        if (!PanjaSimulator::IsAvailable()) {
            GTEST_SKIP() << "AF_PACKET requires CAP_NET_RAW (run tests as root)";
        }
#endif
    }

    void TearDown() override {
        sim_.Stop();
#if defined(__linux__)
        if (observer_fd_ >= 0) {
            ::close(observer_fd_);
            observer_fd_ = -1;
        }
#endif
    }

    static constexpr const char* kIface = "lo";

    PanjaSimulator sim_{kIface,
        {
            SimulatedDevice{PhastDeviceType::kMSP, 1, 1},
            SimulatedDevice{PhastDeviceType::kMLC, 1, 2},
        }};

    int observer_fd_{-1};

    // -----------------------------------------------------------------------
    // Helpers (defined only on Linux so the compiler doesn't see unused code)
    // -----------------------------------------------------------------------

#if defined(__linux__)
    /// AF_PACKET ETH_P_ALL — receive every frame; ParseFrame filters non-IPX.
    /// Must use ETH_P_ALL (0x0003) rather than ETH_P_802_3 (0x0001) because
    /// Linux's eth_type_trans() classifies 802.3 LLC frames as ETH_P_802_2
    /// (0x0004); a socket bound to ETH_P_802_3 never receives them.
    static constexpr uint16_t kEthPAll = 0x0003U;

    /// Open a raw AF_PACKET socket on the loopback interface for observation.
    bool OpenObserver() {
        observer_fd_ = ::socket(AF_PACKET, SOCK_RAW, htons(kEthPAll));
        if (observer_fd_ < 0) return false;

        unsigned int ifindex = ::if_nametoindex(kIface);
        if (ifindex == 0) {
            ::close(observer_fd_);
            observer_fd_ = -1;
            return false;
        }

        sockaddr_ll sll{};
        sll.sll_family   = AF_PACKET;
        sll.sll_protocol = htons(kEthPAll);
        sll.sll_ifindex  = static_cast<int>(ifindex);
        const void* sll_ptr = &sll;
        if (::bind(observer_fd_, static_cast<const sockaddr*>(sll_ptr), sizeof(sll)) < 0) {
            ::close(observer_fd_);
            observer_fd_ = -1;
            return false;
        }

        timeval tv{};
        tv.tv_sec  = 0;
        tv.tv_usec = 200'000;  // 200 ms receive timeout
        ::setsockopt(observer_fd_, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        return true;
    }

    /// Drain received frames into a vector, stopping after @p timeout or when
    /// @p want_count frames of @p want_type have been observed.
    std::vector<IpxFrame> DrainFrames(
        PacketType                want_type,
        int                       want_count,
        std::chrono::milliseconds timeout = std::chrono::milliseconds{2000})
    {
        std::vector<IpxFrame> collected;
        int                   found = 0;

        auto deadline = std::chrono::steady_clock::now() + timeout;
        std::array<uint8_t, 2048> buf{};

        while (std::chrono::steady_clock::now() < deadline) {
            ssize_t n = ::recv(observer_fd_, buf.data(), buf.size(), 0);
            if (n <= 0) continue;

            auto raw = std::span<const uint8_t>(buf.data(),
                                                static_cast<std::size_t>(n));
            auto frame_opt = IpxSocket::ParseFrame(raw);
            if (!frame_opt) continue;

            collected.push_back(*frame_opt);

            if (frame_opt->payload.size() >= sizeof(PacketHeader)) {
                PacketHeader hdr{};
                std::memcpy(&hdr, frame_opt->payload.data(), sizeof(hdr));
                if (static_cast<PacketType>(hdr.PacketType) == want_type) {
                    ++found;
                    if (found >= want_count) break;
                }
            }
        }
        return collected;
    }
#endif  // defined(__linux__)
};

// ===========================================================================
// Test: simulator broadcasts MCU_PRESENT on startup
// ===========================================================================

TEST_F(SimulatorIntegrationTest, BroadcastsMcuPresentOnStart) {
#if !defined(__linux__)
    GTEST_SKIP() << "Linux only";
#else
    ASSERT_TRUE(OpenObserver()) << "Could not open observer socket on lo";

    sim_.Start();

    auto frames = DrainFrames(PacketType::kMcuPresent, 1);

    bool found_mcu_present = false;
    for (const auto& f : frames) {
        if (f.payload.size() < sizeof(PacketHeader)) continue;
        PacketHeader hdr{};
        std::memcpy(&hdr, f.payload.data(), sizeof(hdr));
        if (static_cast<PacketType>(hdr.PacketType) == PacketType::kMcuPresent) {
            found_mcu_present = true;
            break;
        }
    }

    EXPECT_TRUE(found_mcu_present)
        << "Did not observe a MCU_PRESENT broadcast within 2 s";
    EXPECT_GE(sim_.McuPresentSentCount(), 1);
#endif
}

// ===========================================================================
// Test: simulator responds to CLIENT_PRESENT with MCU_PRESENT
// ===========================================================================

TEST_F(SimulatorIntegrationTest, RespondsToClientPresent) {
#if !defined(__linux__)
    GTEST_SKIP() << "Linux only";
#else
    ASSERT_TRUE(OpenObserver()) << "Could not open observer socket on lo";

    sim_.Start();

    // Give the simulator a moment to complete its start-up broadcast.
    std::this_thread::sleep_for(std::chrono::milliseconds{100});

    // Open a sender socket to inject CLIENT_PRESENT from the "daemon" side.
    int sender_fd = ::socket(AF_PACKET, SOCK_RAW, htons(kEthPAll));
    if (sender_fd < 0) {
        GTEST_SKIP() << "Could not open sender socket";
    }

    unsigned int ifindex = ::if_nametoindex(kIface);
    ASSERT_NE(ifindex, 0U);

    // Locally-administered MAC for the simulated daemon.
    static const std::array<uint8_t, 6> kFakeDaemonMac{
        0x02, 0xda, 0xae, 0xd0, 0x00, 0x01};
    static const std::array<uint8_t, 6> kBroadcastMac{
        0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

    // Payload = PacketHeader with PacketType = ClientPresent (no body).
    PacketHeader hdr{};
    hdr.PacketType = static_cast<uint8_t>(PacketType::kClientPresent);
    std::vector<uint8_t> payload(sizeof(PacketHeader), 0U);
    std::memcpy(payload.data(), &hdr, sizeof(hdr));

    auto frame = IpxSocket::BuildFrame(
        kFakeDaemonMac, kPanjaPort,
        kBroadcastMac,  kPanjaPort,
        std::span<const uint8_t>(payload));

    sockaddr_ll dest{};
    dest.sll_family  = AF_PACKET;
    dest.sll_ifindex = static_cast<int>(ifindex);
    dest.sll_halen   = 6;
    std::fill(dest.sll_addr, dest.sll_addr + 6, 0xff);

    const void* dest_ptr = &dest;
    ::sendto(sender_fd, frame.data(), frame.size(), 0,
             static_cast<const sockaddr*>(dest_ptr), sizeof(dest));
    ::close(sender_fd);

    // Wait for the MCU_PRESENT response.
    auto frames = DrainFrames(PacketType::kMcuPresent, 1,
                               std::chrono::milliseconds{2000});

    bool found_response = false;
    for (const auto& f : frames) {
        if (f.src_mac != sim_.Mac()) continue;
        if (f.payload.size() < sizeof(PacketHeader)) continue;
        PacketHeader rsp_hdr{};
        std::memcpy(&rsp_hdr, f.payload.data(), sizeof(rsp_hdr));
        if (static_cast<PacketType>(rsp_hdr.PacketType) == PacketType::kMcuPresent) {
            found_response = true;
            break;
        }
    }

    EXPECT_TRUE(found_response)
        << "Simulator did not respond to CLIENT_PRESENT with MCU_PRESENT";
    EXPECT_GE(sim_.ClientPresentCount(), 1);
#endif
}

// ===========================================================================
// Test: simulator announces configured devices via SendMessage/Version
// ===========================================================================

TEST_F(SimulatorIntegrationTest, AnnouncesDevicesOnStart) {
#if !defined(__linux__)
    GTEST_SKIP() << "Linux only";
#else
    ASSERT_TRUE(OpenObserver()) << "Could not open observer socket on lo";

    sim_.Start();

    auto frames = DrainFrames(PacketType::kLink, 2,
                               std::chrono::milliseconds{2000});

    int version_count = 0;
    for (const auto& f : frames) {
        if (f.src_mac != sim_.Mac()) continue;
        if (f.payload.size() < sizeof(PacketHeader)) continue;

        PacketHeader hdr{};
        std::memcpy(&hdr, f.payload.data(), sizeof(hdr));
        if (static_cast<PacketType>(hdr.PacketType) != PacketType::kLink) continue;

        const std::size_t simple_offset =
            sizeof(PacketHeader) + sizeof(PacketReceivedMessage);
        if (f.payload.size() < simple_offset + sizeof(PhastSimplePacket)) continue;

        PhastSimplePacket simple{};
        std::memcpy(&simple, f.payload.data() + simple_offset, sizeof(simple));

        if (simple.FunctionCode ==
                static_cast<uint8_t>(FunctionCodeManagement::kVersion)) {
            ++version_count;
        }
    }

    // Two devices configured → expect at least 2 Version announcements.
    EXPECT_GE(version_count, 2)
        << "Expected >= 2 Version announcements, got " << version_count;
#endif
}

// ===========================================================================
// Test: McuPresent body contains the simulator's MAC
// ===========================================================================

TEST_F(SimulatorIntegrationTest, McuPresentBodyContainsSimulatorMac) {
#if !defined(__linux__)
    GTEST_SKIP() << "Linux only";
#else
    ASSERT_TRUE(OpenObserver()) << "Could not open observer socket on lo";

    sim_.Start();

    auto frames = DrainFrames(PacketType::kMcuPresent, 1);

    bool found_correct_body = false;
    for (const auto& f : frames) {
        if (f.src_mac != sim_.Mac()) continue;
        if (f.payload.size() < sizeof(PacketHeader) + sizeof(PacketMcuPresent)) continue;

        PacketHeader hdr{};
        std::memcpy(&hdr, f.payload.data(), sizeof(hdr));
        if (static_cast<PacketType>(hdr.PacketType) != PacketType::kMcuPresent) continue;

        PacketMcuPresent body{};
        std::memcpy(&body, f.payload.data() + sizeof(hdr), sizeof(body));

        std::array<uint8_t, 6> addr_from_body{};
        std::memcpy(addr_from_body.data(), &body.McuAddress, 6);

        if (addr_from_body == sim_.Mac()) {
            found_correct_body = true;
            break;
        }
    }

    EXPECT_TRUE(found_correct_body)
        << "MCU_PRESENT body did not contain the simulator's MAC address";
#endif
}

}  // namespace panja::test
