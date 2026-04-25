#pragma once

// =============================================================================
// panja/panja_bridge.h
// Top-level daemon class that owns all panja-bridge components and runs the
// poll() event loop.
//
// Ownership:
//   PanjaBridge owns IpxSocket, DeviceRegistry, IpxPort, and TcpServer.
//
// Event routing:
//   IpxPort device events → TcpServer::Broadcast()
//   TcpServer kCommand messages → IpxPort::Send()  (logged for now)
//
// Lifecycle:
//   1. Construct PanjaBridge(config)
//   2. Call Run() — blocks until Stop() is called (e.g., from signal handler)
//   3. Call Stop() from any signal-safe context to request a clean shutdown.
//
// Thread-safety: NOT thread-safe.  Run() must be called from the main thread.
//   Stop() is signal-safe (sets a sig_atomic_t flag).
// =============================================================================

#include "panja/constants.h"
#include "panja/device_registry.h"
#include "panja/i_socket.h"
#include "panja/ipx_port.h"
#include "panja/ipx_socket.h"
#include "panja/tcp_server.h"

#include <csignal>
#include <cstdint>
#include <memory>
#include <string>

namespace panja {

// ---------------------------------------------------------------------------
// IpxSocketAdapter — adapts IpxSocket to the ISocket interface.
//
// Wraps IpxSocket::SendFrame() for broadcast transmissions, which is what
// IpxPort uses when sending CLIENT_PRESENT, MCU_ACK, and heartbeats.
// ---------------------------------------------------------------------------

class IpxSocketAdapter final : public ISocket {
public:
    explicit IpxSocketAdapter(IpxSocket& socket)
        : socket_{&socket}
    {}

    bool Send(std::span<const std::uint8_t> payload) override {
        // Broadcast to all MCUs on the subnet (Ethernet broadcast MAC).
        static constexpr std::array<std::uint8_t, 6> kBroadcastMac{
            0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
        return socket_->SendFrame(kBroadcastMac, kPanjaPort, payload);
    }

private:
    IpxSocket* socket_;
};

// ---------------------------------------------------------------------------
// BridgeConfig — aggregates all runtime configuration for PanjaBridge.
// ---------------------------------------------------------------------------

struct BridgeConfig {
    /// Ethernet interface name (e.g. "eth0").
    std::string iface;

    /// Local MAC address for the interface (6 bytes).
    std::array<std::uint8_t, 6> host_mac{};

    /// Address for the TCP server to listen on (e.g. "127.0.0.1").
    std::string tcp_addr{"127.0.0.1"};

    /// Port for the TCP server to listen on.
    std::uint16_t tcp_port{4196};

    /// Enable promiscuous mode on the raw socket.  Off by default.
    /// Useful for passive protocol inspection (e.g. capturing Landmark traffic).
    bool promisc{false};
};

// ---------------------------------------------------------------------------
// PanjaBridge
// ---------------------------------------------------------------------------

class PanjaBridge {
public:
    // -----------------------------------------------------------------------
    // Construction
    // -----------------------------------------------------------------------

    /// Construct PanjaBridge.
    ///
    /// Creates IpxSocket on config.iface, binds TcpServer on config.tcp_addr
    /// :config.tcp_port, wires up event callbacks.
    ///
    /// Throws std::runtime_error if the socket or server cannot be opened.
    explicit PanjaBridge(const BridgeConfig& config);

    /// Destructor — closes all resources.
    ~PanjaBridge() = default;

    // Non-copyable, non-movable (owns OS resources).
    PanjaBridge(const PanjaBridge&)            = delete;
    PanjaBridge& operator=(const PanjaBridge&) = delete;
    PanjaBridge(PanjaBridge&&)                 = delete;
    PanjaBridge& operator=(PanjaBridge&&)      = delete;

    // -----------------------------------------------------------------------
    // Lifecycle
    // -----------------------------------------------------------------------

    /// Block and run the event loop until Stop() is called.
    void Run();

    /// Request a graceful shutdown.  Safe to call from a signal handler.
    void Stop() noexcept;

    // -----------------------------------------------------------------------
    // Observers (for testing / introspection)
    // -----------------------------------------------------------------------

    TcpServer& GetTcpServer() noexcept { return tcp_; }
    IpxPort&   GetIpxPort()   noexcept { return port_; }

private:
    // -----------------------------------------------------------------------
    // Internal helpers
    // -----------------------------------------------------------------------

    /// Poll the IpxSocket fd and, if readable, deliver the frame to IpxPort.
    void PollIpxSocket(int timeout_ms);

    /// Route an inbound TcpServer message to the appropriate handler.
    void OnTcpMessage(const Message& msg);

    /// Forward a device event from IpxPort to all TcpServer clients.
    void OnDeviceEvent(const Message& msg);

    /// Replay all known devices from the registry as kAnnounce messages to
    /// a newly-connected TCP client.  Called by the TcpServer new-client
    /// callback immediately after AcceptPending() accepts the connection.
    void OnNewClient(int fd);

    // -----------------------------------------------------------------------
    // State
    // -----------------------------------------------------------------------

    IpxSocket          socket_;
    IpxSocketAdapter   adapter_;
    DeviceRegistry     registry_;
    IpxPort            port_;
    TcpServer          tcp_;

    volatile std::sig_atomic_t stop_{0};
};

} // namespace panja
