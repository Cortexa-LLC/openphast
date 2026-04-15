// =============================================================================
// panja/ipx_socket.cpp
// AF_PACKET raw Ethernet I/O implementation for the panja-bridge daemon.
// =============================================================================

#include "panja/ipx_socket.h"

#include <array>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

// ---------------------------------------------------------------------------
// Platform-specific includes
// ---------------------------------------------------------------------------
#if defined(__linux__)
#  include <fcntl.h>
#  include <net/ethernet.h>   // ETH_ALEN, ETH_P_IPX, ETHERTYPE_IPX
#  include <net/if.h>         // ifreq, IFNAMSIZ
#  include <sys/ioctl.h>
#  include <sys/socket.h>
#  include <arpa/inet.h>      // htons / ntohs / htonl / ntohl
#  include <linux/if_packet.h>
#  include <unistd.h>
#endif

namespace panja {

// ---------------------------------------------------------------------------
// Wire-format constants
// ---------------------------------------------------------------------------

/// Ethernet type for IPX (Novell).
static constexpr uint16_t kEthPIpx = 0x8137U;

/// Minimum number of bytes in a valid received raw Ethernet frame (no IPX body):
///   6 dst + 6 src + 2 EtherType + 30 IPX = 44 bytes.
static constexpr std::size_t kMinFrameSize = 6U + 6U + 2U + 30U;

/// Offset of EtherType field in a raw Ethernet frame.
static constexpr std::size_t kEtherTypeOffset = 12U;

/// Standard IPX header length (RFC 1132 §4).
static constexpr std::size_t kIpxHdrLen = 30U;

/// Byte offset of the IPX header relative to the start of the Ethernet frame.
static constexpr std::size_t kIpxOffset = 14U;  // 6 + 6 + 2

// IPX header field offsets (relative to start of IPX header):
//   0  checksum       2 bytes   always 0xFFFF
//   2  length         2 bytes   total IPX length (header + payload)
//   4  transport_ctl  1 byte    always 0
//   5  packet_type    1 byte    always 0
//   6  dest_network   4 bytes   always 0 (same network)
//  10  dest_node      6 bytes   destination MAC
//  16  dest_socket    2 bytes   destination IPX socket
//  18  src_network    4 bytes   always 0 (same network)
//  22  src_node       6 bytes   source MAC
//  28  src_socket     2 bytes   source IPX socket

static constexpr std::size_t kIpxOffChecksum    =  0U;
static constexpr std::size_t kIpxOffLength      =  2U;
static constexpr std::size_t kIpxOffTransport   =  4U;
static constexpr std::size_t kIpxOffPktType     =  5U;
static constexpr std::size_t kIpxOffDestNet     =  6U;
static constexpr std::size_t kIpxOffDestNode    = 10U;
static constexpr std::size_t kIpxOffDestSocket  = 16U;
static constexpr std::size_t kIpxOffSrcNet      = 18U;
static constexpr std::size_t kIpxOffSrcNode     = 22U;
static constexpr std::size_t kIpxOffSrcSocket   = 28U;

// ---------------------------------------------------------------------------
// Helper: write big-endian 16-bit value into a buffer
// ---------------------------------------------------------------------------
static void WriteU16BE(uint8_t* buf, uint16_t val) {
    buf[0] = static_cast<uint8_t>((val >> 8U) & 0xFFU);
    buf[1] = static_cast<uint8_t>( val        & 0xFFU);
}

// ---------------------------------------------------------------------------
// Helper: read big-endian 16-bit value from a buffer
// ---------------------------------------------------------------------------
static uint16_t ReadU16BE(const uint8_t* buf) {
    return static_cast<uint16_t>(
        (static_cast<uint16_t>(buf[0]) << 8U) |
         static_cast<uint16_t>(buf[1])
    );
}

// ---------------------------------------------------------------------------
// IpxSocket::BuildFrame  (static, public, no OS calls)
// ---------------------------------------------------------------------------
std::vector<uint8_t> IpxSocket::BuildFrame(
    const std::array<uint8_t, 6>& src_mac,
    uint16_t                      src_socket,
    const std::array<uint8_t, 6>& dest_mac,
    uint16_t                      dest_socket,
    std::span<const uint8_t>      payload)
{
    // Total frame = Ethernet header(14) + IPX header(30) + payload
    const std::size_t ipx_len   = kIpxHdrLen + payload.size();
    const std::size_t frame_len = kIpxOffset + ipx_len;

    std::vector<uint8_t> frame(frame_len, 0U);
    uint8_t* p = frame.data();

    // -----------------------------------------------------------------------
    // Ethernet header
    // -----------------------------------------------------------------------
    // Destination MAC
    std::copy(dest_mac.begin(), dest_mac.end(), p);
    p += 6U;
    // Source MAC
    std::copy(src_mac.begin(), src_mac.end(), p);
    p += 6U;
    // EtherType: IPX = 0x8137
    WriteU16BE(p, kEthPIpx);
    p += 2U;

    // -----------------------------------------------------------------------
    // IPX header (30 bytes)
    // -----------------------------------------------------------------------
    uint8_t* ipx = p;

    // checksum: 0xFFFF (disabled)
    WriteU16BE(ipx + kIpxOffChecksum, 0xFFFFU);
    // length: IPX header + payload (big-endian)
    WriteU16BE(ipx + kIpxOffLength, static_cast<uint16_t>(ipx_len));
    // transport_control: 0
    ipx[kIpxOffTransport] = 0U;
    // packet_type: 0 (unknown/raw)
    ipx[kIpxOffPktType] = 0U;
    // dest_network: 0 (local)
    std::memset(ipx + kIpxOffDestNet, 0, 4U);
    // dest_node (MAC)
    std::copy(dest_mac.begin(), dest_mac.end(), ipx + kIpxOffDestNode);
    // dest_socket
    WriteU16BE(ipx + kIpxOffDestSocket, dest_socket);
    // src_network: 0 (local)
    std::memset(ipx + kIpxOffSrcNet, 0, 4U);
    // src_node (MAC)
    std::copy(src_mac.begin(), src_mac.end(), ipx + kIpxOffSrcNode);
    // src_socket
    WriteU16BE(ipx + kIpxOffSrcSocket, src_socket);

    // -----------------------------------------------------------------------
    // Payload
    // -----------------------------------------------------------------------
    std::copy(payload.begin(), payload.end(), frame.begin() + kIpxOffset + kIpxHdrLen);

    return frame;
}

// ---------------------------------------------------------------------------
// IpxSocket::ParseFrame  (static, public, no OS calls)
// ---------------------------------------------------------------------------
std::optional<IpxFrame> IpxSocket::ParseFrame(std::span<const uint8_t> raw)
{
    if (raw.size() < kMinFrameSize) {
        return std::nullopt;
    }

    // Validate EtherType
    const uint16_t eth_type = ReadU16BE(raw.data() + kEtherTypeOffset);
    if (eth_type != kEthPIpx) {
        return std::nullopt;
    }

    const uint8_t* ipx = raw.data() + kIpxOffset;

    // Read IPX length and sanity-check it
    const uint16_t ipx_len = ReadU16BE(ipx + kIpxOffLength);
    if (ipx_len < kIpxHdrLen) {
        return std::nullopt;
    }
    // Ensure the frame buffer is long enough for the IPX payload
    if (raw.size() < kIpxOffset + ipx_len) {
        return std::nullopt;
    }

    IpxFrame frame;

    // src_node from IPX header
    std::copy(ipx + kIpxOffSrcNode, ipx + kIpxOffSrcNode + 6U, frame.src_mac.begin());

    // sockets
    frame.src_socket  = ReadU16BE(ipx + kIpxOffSrcSocket);
    frame.dest_socket = ReadU16BE(ipx + kIpxOffDestSocket);

    // payload (bytes after the 30-byte IPX header)
    const uint8_t* payload_start = ipx + kIpxHdrLen;
    const std::size_t payload_len = static_cast<std::size_t>(ipx_len) - kIpxHdrLen;
    frame.payload.assign(payload_start, payload_start + payload_len);

    return frame;
}

// ===========================================================================
// Linux-specific constructor / destructor / I/O
// ===========================================================================

#if defined(__linux__)

IpxSocket::IpxSocket(std::string_view interface_name, uint16_t src_socket)
    : src_socket_(src_socket)
{
    // Open AF_PACKET raw socket for ETH_P_IPX
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-vararg)
    fd_ = ::socket(AF_PACKET, SOCK_RAW, htons(kEthPIpx));
    if (fd_ < 0) {
        throw std::runtime_error(
            std::string("IpxSocket: socket() failed: ") + std::strerror(errno));
    }

    // ---- Get interface index via SIOCGIFINDEX ---------
    struct ifreq ifr{};
    // interface_name is guaranteed not to exceed IFNAMSIZ in practice, but we
    // protect against truncation explicitly.
    if (interface_name.size() >= IFNAMSIZ) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error("IpxSocket: interface name too long");
    }
    std::copy(interface_name.begin(), interface_name.end(), ifr.ifr_name);
    ifr.ifr_name[interface_name.size()] = '\0';

    if (::ioctl(fd_, SIOCGIFINDEX, &ifr) < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("IpxSocket: SIOCGIFINDEX failed for ") +
            std::string(interface_name) + ": " + std::strerror(errno));
    }
    if_index_ = ifr.ifr_ifindex;

    // ---- Get interface hardware (MAC) address --------
    if (::ioctl(fd_, SIOCGIFHWADDR, &ifr) < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("IpxSocket: SIOCGIFHWADDR failed for ") +
            std::string(interface_name) + ": " + std::strerror(errno));
    }
    // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)
    std::copy(reinterpret_cast<uint8_t*>(ifr.ifr_hwaddr.sa_data),
              reinterpret_cast<uint8_t*>(ifr.ifr_hwaddr.sa_data) + 6,
              src_mac_.begin());

    // ---- Bind to the interface -------------------------
    struct sockaddr_ll sa{};
    sa.sll_family   = AF_PACKET;
    sa.sll_protocol = htons(kEthPIpx);
    sa.sll_ifindex  = if_index_;

    if (::bind(fd_, reinterpret_cast<struct sockaddr*>(&sa), sizeof(sa)) < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("IpxSocket: bind() failed: ") + std::strerror(errno));
    }

    // ---- Set non-blocking --------------------------------
    int flags = ::fcntl(fd_, F_GETFL, 0);
    if (flags < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("IpxSocket: F_GETFL failed: ") + std::strerror(errno));
    }
    if (::fcntl(fd_, F_SETFL, flags | O_NONBLOCK) < 0) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(
            std::string("IpxSocket: F_SETFL failed: ") + std::strerror(errno));
    }
}

IpxSocket::~IpxSocket() {
    if (fd_ >= 0) {
        ::close(fd_);
        fd_ = -1;
    }
}

bool IpxSocket::SendFrame(const std::array<uint8_t, 6>& dest_mac,
                          uint16_t                      dest_socket,
                          std::span<const uint8_t>      payload)
{
    if (fd_ < 0) {
        return false;
    }

    auto frame = BuildFrame(src_mac_, src_socket_, dest_mac, dest_socket, payload);

    // sendto() with sockaddr_ll specifying the destination interface + MAC
    struct sockaddr_ll sa{};
    sa.sll_family   = AF_PACKET;
    sa.sll_protocol = htons(kEthPIpx);
    sa.sll_ifindex  = if_index_;
    sa.sll_halen    = 6U;
    std::copy(dest_mac.begin(), dest_mac.end(), sa.sll_addr);

    const ssize_t sent = ::sendto(
        fd_,
        frame.data(),
        frame.size(),
        0,
        // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)
        reinterpret_cast<const struct sockaddr*>(&sa),
        sizeof(sa));

    return sent == static_cast<ssize_t>(frame.size());
}

std::optional<IpxFrame> IpxSocket::RecvFrame() {
    if (fd_ < 0) {
        return std::nullopt;
    }

    // Maximum raw Ethernet frame: 1514 bytes (or 1518 with VLAN tag)
    static constexpr std::size_t kRecvBufSize = 1518U;
    std::array<uint8_t, kRecvBufSize> buf{};

    const ssize_t n = ::recv(fd_, buf.data(), buf.size(), MSG_DONTWAIT);
    if (n <= 0) {
        return std::nullopt;
    }

    return ParseFrame(std::span<const uint8_t>(buf.data(), static_cast<std::size_t>(n)));
}

#else  // !defined(__linux__)

// =============================================================================
// Non-Linux stubs — compile only, no functionality
// =============================================================================

IpxSocket::IpxSocket(std::string_view /*interface_name*/, uint16_t /*src_socket*/)
{
    // AF_PACKET is Linux-only; nothing to open on macOS/other platforms.
    // fd_ stays -1.
}

IpxSocket::~IpxSocket() = default;

bool IpxSocket::SendFrame(const std::array<uint8_t, 6>& /*dest_mac*/,
                          uint16_t                      /*dest_socket*/,
                          std::span<const uint8_t>      /*payload*/)
{
    return false;  // stub
}

std::optional<IpxFrame> IpxSocket::RecvFrame() {
    return std::nullopt;  // stub
}

#endif  // defined(__linux__)

}  // namespace panja
