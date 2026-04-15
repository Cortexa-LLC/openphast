// =============================================================================
// tests/simulator/panja_simulator.cpp
// Test-only Panja MCU simulator implementation.
//
// Linux only — AF_PACKET sockets are not available on other platforms.
// On non-Linux builds this file provides the stub implementations of
// IsAvailable() → false and Start() → throw.
// =============================================================================

#include "simulator/panja_simulator.h"

#include <cstring>
#include <stdexcept>
#include <string>

#if defined(__linux__)

#include <array>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <optional>
#include <span>
#include <thread>
#include <vector>

#include <arpa/inet.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <netinet/in.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>

#include "panja/constants.h"
#include "panja/device_types.h"
#include "panja/ipx_socket.h"
#include "panja/packet.h"

namespace panja::test {

// ---------------------------------------------------------------------------
// Wire-format constants (must match ipx_socket.cpp)
// ---------------------------------------------------------------------------

static constexpr uint16_t kEthPIpx = 0x8137U;

// Broadcast Ethernet MAC.
static const std::array<uint8_t, 6> kBroadcastMac{
    0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

static void WriteU16BE(uint8_t* p, uint16_t v) noexcept {
    p[0] = static_cast<uint8_t>(v >> 8U);
    p[1] = static_cast<uint8_t>(v & 0xFFU);
}

// =============================================================================
// PanjaSimulator — public API (Linux)
// =============================================================================

PanjaSimulator::PanjaSimulator(std::string iface, std::vector<SimulatedDevice> devices)
    : iface_(std::move(iface)), devices_(std::move(devices)) {}

PanjaSimulator::~PanjaSimulator() {
    Stop();
}

// ---------------------------------------------------------------------------
// IsAvailable
// ---------------------------------------------------------------------------
bool PanjaSimulator::IsAvailable() noexcept {
    int fd = ::socket(AF_PACKET, SOCK_RAW, htons(ETH_P_ALL));
    if (fd < 0) return false;
    ::close(fd);
    return true;
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
void PanjaSimulator::Start() {
    fd_ = ::socket(AF_PACKET, SOCK_RAW, htons(kEthPIpx));
    if (fd_ < 0) {
        throw std::runtime_error(
            std::string("PanjaSimulator: socket(): ") + std::strerror(errno));
    }

    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("PanjaSimulator: if_nametoindex('") + iface_ + "'): " +
            std::strerror(errno));
    }

    sockaddr_ll sll{};
    sll.sll_family   = AF_PACKET;
    sll.sll_protocol = htons(kEthPIpx);
    sll.sll_ifindex  = static_cast<int>(ifindex);
    if (::bind(fd_, reinterpret_cast<sockaddr*>(&sll), sizeof(sll)) < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("PanjaSimulator: bind(): ") + std::strerror(errno));
    }

    // Short receive timeout so RunLoop can check running_ periodically.
    timeval tv{};
    tv.tv_sec  = 0;
    tv.tv_usec = 50'000;  // 50 ms
    ::setsockopt(fd_, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    running_.store(true, std::memory_order_release);

    thread_ = std::thread([this] {
        SendMcuPresent();
        AnnounceDevices();
        RunLoop();
    });
}

// ---------------------------------------------------------------------------
// Stop
// ---------------------------------------------------------------------------
void PanjaSimulator::Stop() noexcept {
    running_.store(false, std::memory_order_release);
    if (thread_.joinable()) {
        thread_.join();
    }
    if (fd_ >= 0) {
        ::close(fd_);
        fd_ = -1;
    }
}

// =============================================================================
// Private helpers (Linux)
// =============================================================================

// ---------------------------------------------------------------------------
// RunLoop
// ---------------------------------------------------------------------------
void PanjaSimulator::RunLoop() {
    std::array<uint8_t, 2048> buf{};

    while (running_.load(std::memory_order_acquire)) {
        ssize_t n = ::recv(fd_, buf.data(), buf.size(), 0);
        if (n <= 0) continue;  // EAGAIN / timeout → loop

        auto raw = std::span<const uint8_t>(buf.data(), static_cast<std::size_t>(n));
        auto frame_opt = IpxSocket::ParseFrame(raw);
        if (!frame_opt) continue;

        const IpxFrame& frame = *frame_opt;

        // Ignore our own outgoing frames.
        if (frame.src_mac == src_mac_) continue;

        if (frame.payload.size() < sizeof(PacketHeader)) continue;

        PacketHeader hdr{};
        std::memcpy(&hdr, frame.payload.data(), sizeof(hdr));

        if (static_cast<PacketType>(hdr.PacketType) == PacketType::ClientPresent) {
            client_present_count_.fetch_add(1, std::memory_order_relaxed);
            SendMcuPresent();
            AnnounceDevices();
        }
    }
}

// ---------------------------------------------------------------------------
// BuildPhastPayload
// ---------------------------------------------------------------------------
// static
std::vector<uint8_t> PanjaSimulator::BuildPhastPayload(
    PacketType               pkt_type,
    std::span<const uint8_t> body)
{
    std::vector<uint8_t> payload(sizeof(PacketHeader) + body.size(), 0U);

    PacketHeader hdr{};
    WriteU16BE(reinterpret_cast<uint8_t*>(&hdr.Length),
               static_cast<uint16_t>(sizeof(PacketHeader) + body.size()));
    hdr.PacketType = static_cast<uint8_t>(pkt_type);

    std::memcpy(payload.data(), &hdr, sizeof(hdr));
    if (!body.empty()) {
        std::memcpy(payload.data() + sizeof(hdr), body.data(), body.size());
    }
    return payload;
}

// ---------------------------------------------------------------------------
// SendRawFrame — helper
// ---------------------------------------------------------------------------
static void SendRawFrame(
    int                            fd,
    unsigned int                   ifindex,
    const std::array<uint8_t, 6>& src_mac,
    uint16_t                       src_socket,
    const std::array<uint8_t, 6>& dest_mac,
    uint16_t                       dest_socket,
    std::span<const uint8_t>       payload)
{
    auto frame = IpxSocket::BuildFrame(src_mac, src_socket,
                                       dest_mac, dest_socket,
                                       payload);

    sockaddr_ll dest{};
    dest.sll_family  = AF_PACKET;
    dest.sll_ifindex = static_cast<int>(ifindex);
    dest.sll_halen   = 6;
    std::copy(dest_mac.begin(), dest_mac.end(), dest.sll_addr);

    ::sendto(fd, frame.data(), frame.size(), 0,
             reinterpret_cast<const sockaddr*>(&dest), sizeof(dest));
}

// ---------------------------------------------------------------------------
// SendMcuPresent
// ---------------------------------------------------------------------------
void PanjaSimulator::SendMcuPresent() {
    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) return;

    PacketMcuPresent body{};
    std::memcpy(&body.McuAddress, src_mac_.data(), sizeof(body.McuAddress));
    WriteU16BE(reinterpret_cast<uint8_t*>(&body.Port), kSimSocket);

    std::span<const uint8_t> body_span(
        reinterpret_cast<const uint8_t*>(&body), sizeof(body));

    auto payload = BuildPhastPayload(PacketType::McuPresent, body_span);

    SendRawFrame(fd_, ifindex, src_mac_, kSimSocket,
                 kBroadcastMac, PANJA_PORT,
                 std::span<const uint8_t>(payload));

    mcu_present_sent_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// AnnounceDevices
// ---------------------------------------------------------------------------
void PanjaSimulator::AnnounceDevices() {
    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) return;

    for (const auto& dev : devices_) {
        PacketSendMessage send_msg{};
        send_msg.Priority      = 0;
        send_msg.Domain        = PHAST_DOMAIN;

        PhastSimplePacket simple_pkt{};
        simple_pkt.Priority    = 0;
        simple_pkt.Subnet      = dev.subnet;
        simple_pkt.Node        = dev.node;
        simple_pkt.Channel     = 0;
        simple_pkt.FunctionCode =
            static_cast<uint8_t>(FunctionCodeManagement::Version);

        FunctionVersion ver{};
        ver.DeviceType  = static_cast<uint8_t>(dev.type);
        ver.Subnet      = dev.subnet;
        ver.Node        = dev.node;
        ver.Firmware    = {1, 0};
        ver.Hardware    = {1, 0};
        std::memset(&ver.NeuronID, 0, sizeof(ver.NeuronID));

        send_msg.MessageLength =
            static_cast<uint8_t>(sizeof(PhastSimplePacket) + sizeof(FunctionVersion));

        std::vector<uint8_t> body(sizeof(PacketSendMessage) +
                                   sizeof(PhastSimplePacket) +
                                   sizeof(FunctionVersion), 0U);
        std::size_t off = 0;
        std::memcpy(body.data() + off, &send_msg, sizeof(send_msg));
        off += sizeof(send_msg);
        std::memcpy(body.data() + off, &simple_pkt, sizeof(simple_pkt));
        off += sizeof(simple_pkt);
        std::memcpy(body.data() + off, &ver, sizeof(ver));

        auto payload = BuildPhastPayload(PacketType::SendMessage,
                                         std::span<const uint8_t>(body));

        SendRawFrame(fd_, ifindex, src_mac_, kSimSocket,
                     kBroadcastMac, PANJA_PORT,
                     std::span<const uint8_t>(payload));
    }
}

}  // namespace panja::test

#else  // !defined(__linux__)

// ---------------------------------------------------------------------------
// Stub implementations for non-Linux platforms
// ---------------------------------------------------------------------------

namespace panja::test {

PanjaSimulator::PanjaSimulator(std::string iface, std::vector<SimulatedDevice> devices)
    : iface_(std::move(iface)), devices_(std::move(devices)) {}

PanjaSimulator::~PanjaSimulator() { Stop(); }

bool PanjaSimulator::IsAvailable() noexcept { return false; }

void PanjaSimulator::Start() {
    throw std::runtime_error(
        "PanjaSimulator: AF_PACKET is Linux-only; cannot start on this platform");
}

void PanjaSimulator::Stop() noexcept {
    running_.store(false, std::memory_order_release);
    if (thread_.joinable()) thread_.join();
    if (fd_ >= 0) { fd_ = -1; }
}

}  // namespace panja::test

#endif  // defined(__linux__)
