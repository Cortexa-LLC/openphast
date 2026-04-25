// =============================================================================
// panja/panja_bridge.cpp
// Top-level daemon implementation: owns all components, runs poll() loop.
// =============================================================================

#include "panja/panja_bridge.h"

#include "panja/ipx_frame.h"
#include "panja/protocol.h"

#include <poll.h>

#include <chrono>
#include <iostream>

namespace panja {

// ---------------------------------------------------------------------------
// Construction
// ---------------------------------------------------------------------------

PanjaBridge::PanjaBridge(const BridgeConfig& config)
    : socket_{config.iface, kInstancePortStart, config.promisc}
    , adapter_{socket_}
    , registry_{}
    , port_{config.host_mac, &adapter_, &registry_}
    , tcp_{}
{
    // Wire IpxPort device-event callback → Broadcast to all HA clients.
    port_.SetEventCallback([this](const Message& msg) {
        OnDeviceEvent(msg);
    });

    // Wire TcpServer message callback → forward commands to IpxPort.
    tcp_.SetMessageCallback([this](const Message& msg) {
        OnTcpMessage(msg);
    });

    // Wire TcpServer new-client callback → replay known devices to late joiners.
    tcp_.SetNewClientCallback([this](int fd) {
        OnNewClient(fd);
    });

    // Start the TCP server.
    tcp_.Listen(config.tcp_addr, config.tcp_port);
}

// ---------------------------------------------------------------------------
// Run — main event loop
// ---------------------------------------------------------------------------

void PanjaBridge::Run() {
    using Clock = std::chrono::steady_clock;

    constexpr int kPollTimeoutMs = 50;  // Tick interval (ms).

    stop_ = 0;

    while (!stop_) {
        const auto now = Clock::now();

        // Tick the IpxPort state machine (drives timers, retries, heartbeats).
        port_.Tick(now);

        // Poll IpxSocket for inbound frames (non-blocking if kPollTimeoutMs=0).
        PollIpxSocket(0);

        // Drive TcpServer (accept, read, disconnect detection).
        tcp_.Poll(kPollTimeoutMs);
    }
}

// ---------------------------------------------------------------------------
// Stop — signal-safe shutdown request
// ---------------------------------------------------------------------------

void PanjaBridge::Stop() noexcept {
    stop_ = 1;
}

// ---------------------------------------------------------------------------
// PollIpxSocket — drain inbound frames and deliver to IpxPort
// ---------------------------------------------------------------------------

void PanjaBridge::PollIpxSocket(int timeout_ms) {
    // Use poll(2) to check if the raw socket is readable.
    pollfd pfd{.fd = socket_.GetFd(), .events = POLLIN, .revents = 0};

    const int rc = ::poll(&pfd, 1, timeout_ms);
    if (rc <= 0) {
        return;  // Timeout or error — nothing to read.
    }

    if ((pfd.revents & POLLIN) == 0) {
        return;
    }

    // Drain all available frames (there may be more than one).
    while (true) {
        auto frame = socket_.RecvFrame();
        if (!frame.has_value()) {
            break;
        }
        // Deliver the PHAST payload (after the Ethernet+IPX headers) to IpxPort.
        port_.OnReceive(frame->payload);
    }
}

// ---------------------------------------------------------------------------
// OnTcpMessage — handle inbound message from an HA client
// ---------------------------------------------------------------------------

void PanjaBridge::OnTcpMessage(const Message& msg) {
    if (msg.type == MessageType::kCommand) {
        // --- reset_device action ---
        if (msg.action == "reset_device") {
            std::cerr << "[panja-bridge] kResetDevice: subnet="
                      << static_cast<int>(msg.subnet)
                      << " node_id=" << msg.node_id << "\n";
            port_.ResetDevice(static_cast<std::uint8_t>(msg.subnet),
                              static_cast<std::uint8_t>(msg.node_id));
            return;
        }

        // --- device-function command (forward to PHAST bus) ---
        std::cerr << "[panja-bridge] kCommand received: "
                  << "device_type=" << static_cast<int>(msg.device_type)
                  << " node_id=" << msg.node_id
                  << " function=" << static_cast<int>(msg.function)
                  << "\n";
        port_.SendCommand(msg);
    }
    // kSubscribe and other types are silently ignored for now.
}

// ---------------------------------------------------------------------------
// OnDeviceEvent — forward MCU device event to all HA clients
// ---------------------------------------------------------------------------

void PanjaBridge::OnDeviceEvent(const Message& msg) {
    tcp_.Broadcast(msg);
}

// ---------------------------------------------------------------------------
// OnNewClient — replay all known devices to a newly-connected HA client
// ---------------------------------------------------------------------------

void PanjaBridge::OnNewClient(int fd) {
    for (const DeviceEntry& entry : registry_.All()) {
        if (!entry.online) {
            continue;  // Only replay online devices.
        }
        Message announce{};
        announce.type        = MessageType::kAnnounce;
        announce.device_type = static_cast<uint8_t>(entry.type);
        announce.node_id     = entry.key.node;
        announce.subnet      = entry.key.subnet;
        announce.link_state  = static_cast<uint8_t>(entry.link_state);
        tcp_.SendTo(fd, announce);
    }
}

} // namespace panja
