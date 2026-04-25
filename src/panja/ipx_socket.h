#pragma once

// =============================================================================
// panja/ipx_socket.h
// AF_PACKET raw Ethernet I/O layer for the panja-bridge daemon.
//
// IpxSocket opens an AF_PACKET SOCK_RAW socket bound to ETH_P_802_3 (0x0001)
// on a named Ethernet interface.  It constructs and parses raw 802.3 LLC frames
// (DSAP=0xE0, SSAP=0xE0, Ctrl=0x03) carrying IPX headers and PHAST payloads,
// allowing panja-bridge to communicate with Panja MCUs whose wire format is
// 802.3 LLC rather than Ethernet II (EtherType 0x8137).
//
// Linux only — the AF_PACKET/SIOCGIFHWADDR/SIOCGIFINDEX APIs are not available
// on macOS.  On non-Linux platforms the public interface is declared but every
// method is a no-op stub so that unit tests that exercise only frame layout can
// still compile and run.
// =============================================================================

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

#include "panja/ipx_frame.h"

namespace panja {

/// Raw Ethernet / IPX socket for sending and receiving PHAST frames.
///
/// Usage:
/// @code
///   IpxSocket sock("eth0", panja::kPanjaPort);
///   sock.SendFrame(dest_mac, panja::kPanjaPort, payload);
///
///   // integrate into poll() loop:
///   struct pollfd pfd{ sock.GetFd(), POLLIN, 0 };
///   if (poll(&pfd, 1, -1) > 0) {
///       if (auto frame = sock.RecvFrame()) { /* handle */ }
///   }
/// @endcode
class IpxSocket {
public:
    // -----------------------------------------------------------------------
    // Construction / destruction
    // -----------------------------------------------------------------------

    /// Open an AF_PACKET SOCK_RAW socket on @p interface_name, bound to
    /// ETH_P_802_3 (0x0001).  The socket is set to non-blocking mode.
    ///
    /// @param interface_name  Linux network interface name (e.g. "eth0").
    /// @param src_socket      IPX socket number to use as the source port
    ///                        (host byte order).
    ///
    /// @throws std::runtime_error if the socket cannot be opened, or if the
    ///         interface cannot be found.
    /// @param promisc         If true, enable promiscuous mode (PACKET_MR_PROMISC)
    ///                        so all frames on the segment are delivered, not just
    ///                        those addressed to our MAC or broadcast.  Useful for
    ///                        passive protocol inspection; off by default.
    explicit IpxSocket(std::string_view interface_name, uint16_t src_socket,
                       bool promisc = false);

    /// Closes the underlying file descriptor (Linux: also closes the AF_PACKET fd).
#if defined(__linux__)
    ~IpxSocket();
#else
    ~IpxSocket() = default;
#endif

    // Non-copyable, movable
    IpxSocket(const IpxSocket&)            = delete;
    IpxSocket& operator=(const IpxSocket&) = delete;
    IpxSocket(IpxSocket&&)                 = default;
    IpxSocket& operator=(IpxSocket&&)      = default;

    // -----------------------------------------------------------------------
    // I/O
    // -----------------------------------------------------------------------

    /// Send an IPX frame to @p dest_mac : @p dest_socket carrying @p payload.
    ///
    /// Constructs a full Ethernet frame:
    ///   [dst MAC 6B][src MAC 6B][EtherType 0x8137 2B]
    ///   [IPX header 30B]
    ///   [payload bytes]
    ///
    /// @param dest_mac    Destination Ethernet / IPX node address.
    /// @param dest_socket Destination IPX socket number (host byte order).
    /// @param payload     Raw PHAST payload (PacketHeader + data).
    ///
    /// @return true on success, false if sendto() fails.
    bool SendFrame(const std::array<uint8_t, 6>& dest_mac,
                   uint16_t                      dest_socket,
                   std::span<const uint8_t>      payload);

    /// Receive one IPX frame (non-blocking).
    ///
    /// Uses MSG_DONTWAIT; returns std::nullopt immediately if no data is
    /// available.  Silently discards frames with unexpected EtherType or
    /// frames that are too short to contain a valid IPX header.
    ///
    /// @return Parsed IpxFrame on success, std::nullopt if no frame was
    ///         available or the received frame was invalid.
    std::optional<IpxFrame> RecvFrame();

    /// Return the file descriptor so callers can integrate with poll()/select().
    ///
    /// @return Valid fd >= 0 after successful construction, -1 on non-Linux
    ///         platforms where the socket is not opened.
    [[nodiscard]] int GetFd() const noexcept { return fd_; }

    // -----------------------------------------------------------------------
    // Helpers (public for unit-testing the frame layout without a real socket)
    // -----------------------------------------------------------------------

    /// Build the raw bytes of an outbound Ethernet+IPX frame.
    ///
    /// Does NOT require an open socket — pure data transformation.
    ///
    /// @param src_mac     Source Ethernet / IPX node address.
    /// @param src_socket  Source IPX socket number (host byte order).
    /// @param dest_mac    Destination Ethernet / IPX node address.
    /// @param dest_socket Destination IPX socket number (host byte order).
    /// @param payload     PHAST payload bytes.
    ///
    /// @return Byte vector: Ethernet header + IPX header + payload.
    static std::vector<uint8_t> BuildFrame(
        const std::array<uint8_t, 6>& src_mac,
        uint16_t                      src_socket,
        const std::array<uint8_t, 6>& dest_mac,
        uint16_t                      dest_socket,
        std::span<const uint8_t>      payload);

    /// Parse a raw Ethernet+IPX frame received from recvfrom().
    ///
    /// Does NOT require an open socket — pure data transformation.
    ///
    /// @param raw  Raw bytes as received from the kernel (starting at the
    ///             Ethernet header).
    ///
    /// @return Parsed IpxFrame, or std::nullopt if the frame is invalid
    ///         (too short, wrong EtherType, etc.).
    static std::optional<IpxFrame> ParseFrame(std::span<const uint8_t> raw);

private:
    int fd_{-1};

#if defined(__linux__)
    int                    if_index_{0};
    std::array<uint8_t, 6> src_mac_{};
    uint16_t               src_socket_;
#endif
};

}  // namespace panja
