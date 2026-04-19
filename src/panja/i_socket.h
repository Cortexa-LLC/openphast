#pragma once

// =============================================================================
// panja/i_socket.h
// Abstract socket interface for sending raw PHAST payload bytes to an MCU.
//
// IpxPort depends on ISocket rather than the concrete IpxSocket so that tests
// can inject a lightweight mock without opening an AF_PACKET socket.
// =============================================================================

#include <cstdint>
#include <span>
#include <vector>

namespace panja {

/// Abstract interface for sending raw bytes over the Panja network.
class ISocket {
public:
    ISocket() = default;
    ISocket(const ISocket&) = delete;
    ISocket& operator=(const ISocket&) = delete;
    ISocket(ISocket&&) = delete;
    ISocket& operator=(ISocket&&) = delete;
    virtual ~ISocket() = default;

    /// Send raw PHAST payload bytes to the MCU broadcast address.
    /// @param payload  Byte span of the complete packet (PacketHeader + body).
    /// @return true if the packet was accepted for transmission.
    virtual bool Send(std::span<const std::uint8_t> payload) = 0;
};

} // namespace panja
