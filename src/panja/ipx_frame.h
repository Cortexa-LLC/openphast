#pragma once

// =============================================================================
// panja/ipx_frame.h
// Parsed inbound IPX/Ethernet frame received from a Panja MCU.
//
// IpxFrame is returned by IpxSocket::RecvFrame() and carries the source MAC
// address, socket numbers, and raw PHAST payload extracted from the raw
// Ethernet frame.
// =============================================================================

#include <array>
#include <cstdint>
#include <vector>

namespace panja {

/// A parsed inbound IPX frame received from the network.
///
/// Fields are in host byte order.  The payload is the raw PHAST data following
/// the standard 30-byte IPX header (i.e. begins with a PacketHeader struct).
struct IpxFrame {
    /// Source MAC / IPX node address (6 bytes).
    std::array<uint8_t, 6> src_mac{};

    /// Source socket number (host byte order).
    uint16_t src_socket{0};

    /// Destination socket number (host byte order).
    uint16_t dest_socket{0};

    /// PHAST payload bytes after the IPX header.
    std::vector<uint8_t> payload;
};

}  // namespace panja
