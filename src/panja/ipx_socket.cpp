// =============================================================================
// panja/ipx_socket.cpp
// AF_PACKET raw Ethernet I/O implementation for the panja-bridge daemon.
//
// Frame format: IEEE 802.3 + LLC (not Ethernet II / EtherType 0x8137).
// The Panja MCU uses 802.3 LLC framing with DSAP=0xE0, SSAP=0xE0, Ctrl=0x03.
//
// Wire layout:
//   [dst_mac(6)][src_mac(6)][length(2)][DSAP=0xE0][SSAP=0xE0][Ctrl=0x03]
//   [IPX header(30)][payload...]
// =============================================================================

#include "panja/ipx_socket.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <optional>
#include <span>
#include <stdexcept>
#include <vector>

// ---------------------------------------------------------------------------
// Platform-specific includes
// ---------------------------------------------------------------------------
#if defined(__linux__)
#  include <cerrno>
#  include <cstdio>
#  include <fcntl.h>
#  include <net/ethernet.h>   // ETH_ALEN, ETH_P_802_3
#  include <net/if.h>         // ifreq, IFNAMSIZ
#  include <sys/ioctl.h>
#  include <sys/socket.h>
#  include <arpa/inet.h>      // htons / ntohs / htonl / ntohl
#  include <linux/if_packet.h>
#  include <unistd.h>
#endif

namespace panja {

// ---------------------------------------------------------------------------
// Wire-format constants — 802.3 LLC
// ---------------------------------------------------------------------------

/// Maximum value of the 802.3 length field (values > 1500 are EtherTypes).
static constexpr uint16_t kMax8023Len   = 1500U;

/// LLC header bytes: DSAP=IPX, SSAP=IPX, Control=UI (unnumbered information).
static constexpr uint8_t  kLlcDsap      = 0xE0U;
static constexpr uint8_t  kLlcSsap      = 0xE0U;
static constexpr uint8_t  kLlcCtrl      = 0x03U;
static constexpr std::size_t kLlcLen    = 3U;

/// Minimum raw frame: 6 dst + 6 src + 2 length + 3 LLC + 30 IPX = 47 bytes.
static constexpr std::size_t kMinFrameSize = 6U + 6U + 2U + kLlcLen + 30U;

/// Offset of the 802.3 length field in a raw frame.
static constexpr std::size_t kLengthOffset = 12U;

/// Offset of the LLC header (DSAP, SSAP, Ctrl) in a raw frame.
static constexpr std::size_t kLlcOffset    = 14U;

/// Byte offset of the IPX header relative to the start of the Ethernet frame.
static constexpr std::size_t kIpxOffset    = 17U;  // 6 + 6 + 2 + 3

/// Standard IPX header length (RFC 1132 §4).
static constexpr std::size_t kIpxHdrLen = 30U;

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

/// Maximum payload for a single 802.3 LLC + IPX frame.
/// 802.3 length field max (1500) − LLC header (3) − IPX header (30) = 1467 bytes.
static constexpr std::size_t kMaxPayload = kMax8023Len - kLlcLen - kIpxHdrLen;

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
//
// Builds a complete 802.3 LLC frame:
//   [dst(6)][src(6)][length(2)][DSAP][SSAP][Ctrl][IPX(30)][payload]
// ---------------------------------------------------------------------------
std::vector<uint8_t> IpxSocket::BuildFrame(
    const std::array<uint8_t, 6>& src_mac,
    uint16_t                      src_socket,
    const std::array<uint8_t, 6>& dest_mac,
    uint16_t                      dest_socket,
    std::span<const uint8_t>      payload)
{
    if (payload.size() > kMaxPayload) {
        throw std::runtime_error("IpxSocket::BuildFrame: payload exceeds 802.3 LLC frame limit");
    }

    // 802.3 length field covers everything after the length field itself:
    //   LLC(3) + IPX(30) + payload
    std::size_t llc_ipx_len = kLlcLen + kIpxHdrLen + payload.size();
    std::size_t frame_len   = 6U + 6U + 2U + llc_ipx_len;

    std::vector<uint8_t> frame(frame_len, 0U);
    uint8_t* p = frame.data();

    // -----------------------------------------------------------------------
    // 802.3 Ethernet header
    // -----------------------------------------------------------------------
    // Destination MAC
    std::ranges::copy(dest_mac, p);
    p += 6U;
    // Source MAC
    std::ranges::copy(src_mac, p);
    p += 6U;
    // 802.3 length field (LLC + IPX + payload)
    WriteU16BE(p, static_cast<uint16_t>(llc_ipx_len));
    p += 2U;

    // -----------------------------------------------------------------------
    // LLC header (3 bytes): DSAP=0xE0, SSAP=0xE0, Ctrl=0x03
    // -----------------------------------------------------------------------
    *p++ = kLlcDsap;
    *p++ = kLlcSsap;
    *p++ = kLlcCtrl;

    // -----------------------------------------------------------------------
    // IPX header (30 bytes)
    // -----------------------------------------------------------------------
    uint8_t* ipx = p;

    // checksum: 0xFFFF (disabled)
    WriteU16BE(ipx + kIpxOffChecksum, 0xFFFFU);
    // length: IPX header + payload (big-endian)
    WriteU16BE(ipx + kIpxOffLength, static_cast<uint16_t>(kIpxHdrLen + payload.size()));
    // transport_control: 0
    ipx[kIpxOffTransport] = 0U;
    // packet_type: 0 (unknown/raw)
    ipx[kIpxOffPktType] = 0U;
    // dest_network: 0 (local)
    std::memset(ipx + kIpxOffDestNet, 0, 4U);
    // dest_node (MAC)
    std::ranges::copy(dest_mac, ipx + kIpxOffDestNode);
    // dest_socket
    WriteU16BE(ipx + kIpxOffDestSocket, dest_socket);
    // src_network: 0 (local)
    std::memset(ipx + kIpxOffSrcNet, 0, 4U);
    // src_node (MAC)
    std::ranges::copy(src_mac, ipx + kIpxOffSrcNode);
    // src_socket
    WriteU16BE(ipx + kIpxOffSrcSocket, src_socket);

    // -----------------------------------------------------------------------
    // Payload
    // -----------------------------------------------------------------------
    std::ranges::copy(payload, frame.begin() + kIpxOffset + kIpxHdrLen);

    return frame;
}

// ---------------------------------------------------------------------------
// IpxSocket::ParseFrame  (static, public, no OS calls)
//
// Parses a raw 802.3 LLC frame received from AF_PACKET.
// Returns nullopt for any non-IPX or malformed frame.
// ---------------------------------------------------------------------------
std::optional<IpxFrame> IpxSocket::ParseFrame(std::span<const uint8_t> raw)
{
    if (raw.size() < kMinFrameSize) {
        return std::nullopt;
    }

    // Validate 802.3: length field must be ≤ 1500 (Ethernet II has EtherType > 1500).
    uint16_t length_field = ReadU16BE(raw.data() + kLengthOffset);
    if (length_field > kMax8023Len) {
        return std::nullopt;
    }

    // Validate LLC header: DSAP=0xE0 (IPX), SSAP=0xE0 (IPX), Ctrl=0x03 (UI).
    if (raw[kLlcOffset]      != kLlcDsap ||
        raw[kLlcOffset + 1U] != kLlcSsap ||
        raw[kLlcOffset + 2U] != kLlcCtrl) {
        return std::nullopt;
    }

    const uint8_t* ipx = raw.data() + kIpxOffset;

    // Read IPX length and sanity-check it
    uint16_t ipx_len = ReadU16BE(ipx + kIpxOffLength);
    if (ipx_len < kIpxHdrLen) {
        return std::nullopt;
    }
    // Ensure the frame buffer is long enough for the IPX payload
    if (raw.size() < kIpxOffset + ipx_len) {
        return std::nullopt;
    }

    IpxFrame frame;

    // src_node from IPX header
    std::ranges::copy(std::span{ipx + kIpxOffSrcNode, 6U}, frame.src_mac.begin());

    // sockets
    frame.src_socket  = ReadU16BE(ipx + kIpxOffSrcSocket);
    frame.dest_socket = ReadU16BE(ipx + kIpxOffDestSocket);

    // payload (bytes after the 30-byte IPX header)
    const uint8_t* payload_start = ipx + kIpxHdrLen;
    std::size_t payload_len = static_cast<std::size_t>(ipx_len) - kIpxHdrLen;
    frame.payload.assign(payload_start, payload_start + payload_len);

    return frame;
}

// ===========================================================================
// Linux-specific constructor / destructor / I/O
// ===========================================================================

#if defined(__linux__)

/// AF_PACKET ETH_P_ALL — receive every frame; we filter 802.3 LLC in ParseFrame.
///
/// Linux's eth_type_trans() classifies 802.3 LLC frames (length field ≤ 1500)
/// with protocol ETH_P_802_2 (0x0004), NOT ETH_P_802_3 (0x0001).  Binding to
/// ETH_P_ALL ensures we receive all frames including 802.3 LLC, then ParseFrame
/// discards anything that is not a valid IPX 802.3 LLC frame.
static constexpr uint16_t kEthPAll = 0x0003U;

// Open AF_PACKET raw socket, binding to ETH_P_ALL so the kernel delivers 802.3
// LLC frames (which eth_type_trans() classifies as ETH_P_802_2, not
// ETH_P_802_3).  ParseFrame filters non-IPX frames after receipt.
//
// fd_ is initialised in the member list rather than assigned in the body, so it
// is set exactly once instead of taking its in-class -1 and then being
// overwritten.  The order matches the declaration order in the header: fd_ sits
// outside the __linux__ block, src_socket_ inside it.
IpxSocket::IpxSocket(std::string_view interface_name, uint16_t src_socket,
                     bool promisc)
    : fd_(::socket(AF_PACKET, SOCK_RAW, htons(kEthPAll)))
    , src_socket_(src_socket)
{
    // snprintf buffer for error messages that include the errno description.
    char errbuf[256];

    if (fd_ < 0) {
        std::snprintf(errbuf, sizeof(errbuf),
                      "IpxSocket: socket() failed: %s", std::strerror(errno));
        throw std::runtime_error(errbuf);
    }

    // ---- Get interface index via SIOCGIFINDEX ---------
    struct ifreq ifr{};
    if (interface_name.size() >= IFNAMSIZ) {
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error("IpxSocket: interface name too long");
    }
    std::ranges::copy(interface_name, ifr.ifr_name);
    ifr.ifr_name[interface_name.size()] = '\0';

    if (::ioctl(fd_, SIOCGIFINDEX, &ifr) < 0) {
        std::snprintf(errbuf, sizeof(errbuf),
                      "IpxSocket: SIOCGIFINDEX failed for %.*s: %s",
                      static_cast<int>(interface_name.size()), interface_name.data(),
                      std::strerror(errno));
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(errbuf);
    }
    if_index_ = ifr.ifr_ifindex;

    // ---- Get interface hardware (MAC) address --------
    if (::ioctl(fd_, SIOCGIFHWADDR, &ifr) < 0) {
        std::snprintf(errbuf, sizeof(errbuf),
                      "IpxSocket: SIOCGIFHWADDR failed for %.*s: %s",
                      static_cast<int>(interface_name.size()), interface_name.data(),
                      std::strerror(errno));
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(errbuf);
    }
    std::memcpy(src_mac_.data(), ifr.ifr_hwaddr.sa_data, 6U);

    // ---- Bind to the interface -------------------------
    // Zero-initialise, then assign only what bind() needs.  A designated
    // initializer omitting sll_hatype/sll_pkttype/sll_halen/sll_addr trips
    // -Wmissing-field-initializers (fatal here under -Werror) on GCC, and this
    // is the idiom the rest of the daemon uses for sockaddr setup.
    struct sockaddr_ll sa{};
    sa.sll_family   = AF_PACKET;
    sa.sll_protocol = htons(kEthPAll);
    sa.sll_ifindex  = if_index_;

    {
        const void* sa_ptr = &sa;
        if (::bind(fd_, static_cast<const struct sockaddr*>(sa_ptr), sizeof(sa)) < 0) {
            std::snprintf(errbuf, sizeof(errbuf),
                          "IpxSocket: bind() failed: %s", std::strerror(errno));
            ::close(fd_);
            fd_ = -1;
            throw std::runtime_error(errbuf);
        }
    }

    // ---- Promiscuous mode (optional, off by default) ---------
    // When enabled, the NIC delivers all frames on the segment regardless of
    // destination MAC.  Useful for passive protocol inspection (e.g. observing
    // Landmark's enumeration traffic) but not required for normal operation:
    // the MCU sends FUNCTION_VERSION unicast to panja-bridge's own MAC once
    // the LINK_RESET handshake is complete.  Enable with --promisc at runtime.
    if (promisc) {
        struct packet_mreq mr{};
        mr.mr_ifindex = if_index_;
        mr.mr_type    = PACKET_MR_PROMISC;
        if (::setsockopt(fd_, SOL_PACKET, PACKET_ADD_MEMBERSHIP,
                         &mr, sizeof(mr)) < 0) {
            std::fprintf(stderr,
                         "IpxSocket: promiscuous mode requested but unavailable: %s\n",
                         std::strerror(errno));
        } else {
            std::fprintf(stderr, "IpxSocket: promiscuous mode enabled\n");
        }
    }

    // ---- Set non-blocking --------------------------------
    int flags = ::fcntl(fd_, F_GETFL, 0);
    if (flags < 0) {
        std::snprintf(errbuf, sizeof(errbuf),
                      "IpxSocket: F_GETFL failed: %s", std::strerror(errno));
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(errbuf);
    }
    if (::fcntl(fd_, F_SETFL, flags | O_NONBLOCK) < 0) {
        std::snprintf(errbuf, sizeof(errbuf),
                      "IpxSocket: F_SETFL failed: %s", std::strerror(errno));
        ::close(fd_);
        fd_ = -1;
        throw std::runtime_error(errbuf);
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

    // sendto() with sockaddr_ll specifying the destination interface + MAC.
    // Zero-initialise then assign (see the bind() site above for why).
    sockaddr_ll sa{};
    sa.sll_family   = AF_PACKET;
    sa.sll_protocol = htons(kEthPAll);
    sa.sll_ifindex  = if_index_;
    sa.sll_halen    = 6U;
    std::ranges::copy(dest_mac, sa.sll_addr);

    const void* sa_ptr = &sa;
    const ssize_t sent = ::sendto(
        fd_,
        frame.data(),
        frame.size(),
        0,
        static_cast<const struct sockaddr*>(sa_ptr),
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

IpxSocket::IpxSocket(std::string_view /*interface_name*/, uint16_t /*src_socket*/,
                     bool /*promisc*/)
{
    // AF_PACKET is Linux-only; nothing to open on macOS/other platforms.
    // fd_ stays -1.
}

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
