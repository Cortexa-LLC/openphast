#pragma once

// =============================================================================
// panja/ipx_port.h
// Per-MCU connection state machine for the panja-bridge daemon.
//
// One IpxPort instance exists per discovered MCU.  It drives the three-phase
// connection lifecycle:
//
//   Uninit → Broadcasting → Initialized
//
//  • Uninit:       Initial state.  Waits for the first Tick() to start.
//  • Broadcasting: Sends CLIENT_PRESENT broadcast every kBroadcastInterval.
//                  Transitions to Initialized when an MCU_PRESENT is received.
//  • Initialized:  MCU acknowledged.  Sends heartbeat every kHeartbeatInterval.
//                  Tracks ACK/sequence numbers with 3-retry timeout detection.
//
// Callers must invoke Tick(now) regularly (e.g., from an event loop) to drive
// timers and retransmissions.
//
// IpxPort depends on the ISocket abstraction so that unit tests can inject a
// mock without opening a real AF_PACKET socket.
// =============================================================================

#include "panja/device_registry.h"
#include "panja/device_types.h"
#include "panja/i_socket.h"
#include "panja/packet.h"
#include "panja/protocol.h"

#include <array>
#include <chrono>
#include <cstdint>
#include <functional>
#include <optional>
#include <span>
#include <vector>

namespace panja {

// ---------------------------------------------------------------------------
// IpxPort configuration / timing constants
// ---------------------------------------------------------------------------

/// How often (in milliseconds) CLIENT_PRESENT broadcasts are sent while
/// waiting for an MCU to respond.
inline constexpr int kBroadcastIntervalMs   = 5'000;

/// How often (in milliseconds) the network heartbeat is sent while
/// in the Initialized state.
inline constexpr int kHeartbeatIntervalMs   = 30'000;

/// How long (in milliseconds) to wait for an ACK before retrying.
inline constexpr int kAckTimeoutMs          = 3'000;

/// Maximum number of send attempts before declaring timeout.
inline constexpr int kMaxRetries            = 3;

// ---------------------------------------------------------------------------
// PortState — the three states of the connection lifecycle
// ---------------------------------------------------------------------------

enum class PortState : std::uint8_t {
    Uninit       = 0,  ///< Not yet initialised.
    Broadcasting = 1,  ///< Sending CLIENT_PRESENT, waiting for MCU_PRESENT.
    Initialized  = 2,  ///< MCU acknowledged; heartbeat active.
};

// ---------------------------------------------------------------------------
// AckPending — an outstanding send waiting for acknowledgement
// ---------------------------------------------------------------------------

struct AckPending {
    std::uint16_t              sequenceNumber{};
    std::vector<std::uint8_t>  payload{};
    int                        retriesLeft{kMaxRetries};
    std::chrono::steady_clock::time_point sentAt{};
};

// ---------------------------------------------------------------------------
// IpxPort
// ---------------------------------------------------------------------------

/// Manages the connection lifecycle for one PHAST MCU.
///
/// Thread-safety: NOT thread-safe.  All calls must be made from the same
/// thread (the panja-bridge event loop).
class IpxPort {
public:
    // -----------------------------------------------------------------------
    // Construction
    // -----------------------------------------------------------------------

    /// Construct an IpxPort for the given host MAC address and socket.
    ///
    /// @param hostMac      6-byte host MAC (used as OriginAddress in packets).
    /// @param socket       Socket used to transmit packets.  Must outlive this object.
    /// @param registry     Device registry to populate on MCU discovery.
    explicit IpxPort(std::array<std::uint8_t, 6> hostMac,
                     ISocket&                    socket,
                     DeviceRegistry&             registry);

    // -----------------------------------------------------------------------
    // Event-loop interface
    // -----------------------------------------------------------------------

    /// Drive timers and retransmissions.  Must be called periodically.
    ///
    /// Internally advances broadcasting and heartbeat timers and handles
    /// ACK-pending retransmissions.
    void Tick(std::chrono::steady_clock::time_point now);

    /// Deliver a raw inbound PHAST packet received from the network.
    ///
    /// Parses the packet type and dispatches to the appropriate handler.
    /// @param payload  Complete raw packet bytes (PacketHeader + body).
    void OnReceive(std::span<const std::uint8_t> payload);

    // -----------------------------------------------------------------------
    // Observers
    // -----------------------------------------------------------------------

    PortState State() const noexcept { return state_; }

    /// The MCU's 6-byte address (valid only when state == Initialized).
    const std::array<std::uint8_t, 6>& McuAddress() const noexcept {
        return mcuAddress_;
    }

    /// The port number advertised by the MCU (valid only when Initialized).
    std::uint16_t McuPort() const noexcept { return mcuPort_; }

    /// Number of consecutive ACK timeouts detected since last successful ACK.
    int TimeoutCount() const noexcept { return timeoutCount_; }

    // -----------------------------------------------------------------------
    // Event callback
    // -----------------------------------------------------------------------

    /// Callback type invoked when the MCU sends a device event (SendMessage).
    ///
    /// The callback receives a fully-populated Message with:
    ///   type        = kEvent
    ///   device_type = Subnet from PhastLinkPacket (routing key)
    ///   node_id     = 0 (not parsed in current implementation)
    ///   function    = FunctionCode from the PhastSimplePacket
    ///   data        = any trailing bytes after the PhastSimplePacket header
    using EventCallback = std::function<void(const Message&)>;

    /// Register (or clear) the device-event callback.
    /// The callback is invoked on each inbound SendMessage packet from the MCU.
    void SetEventCallback(EventCallback cb) { eventCallback_ = std::move(cb); }

    /// Send a kCommand message to the MCU as a PHAST SendMessage packet.
    /// The Message must have type == kCommand.  Silently ignores other types.
    /// Only valid once the port has reached the Initialized state.
    void SendCommand(const Message& msg);

    // -----------------------------------------------------------------------
    // Packet builders (public for test access)
    // -----------------------------------------------------------------------

    /// Build a raw CLIENT_PRESENT broadcast packet.
    /// Returns the full byte vector (PacketHeader, no body).
    std::vector<std::uint8_t> BuildClientPresent() const;

    /// Build a raw MCU_ACK reply packet directed at the given MCU address/port.
    std::vector<std::uint8_t> BuildMcuAck(
        const std::array<std::uint8_t, 6>& mcuAddr,
        std::uint16_t                      mcuPort) const;

    /// Build a raw NETWORK_HEARTBEAT packet.
    /// Constructs a minimal PhastSimplePacket heartbeat (management message).
    std::vector<std::uint8_t> BuildHeartbeat() const;

private:
    // -----------------------------------------------------------------------
    // Internal helpers
    // -----------------------------------------------------------------------

    void SendClientPresent();
    void SendMcuAck();
    void SendHeartbeat();

    /// Send payload immediately and queue it for ACK tracking.
    void SendWithAck(std::vector<std::uint8_t> payload);

    void HandleMcuPresent(std::span<const std::uint8_t> body);
    void HandleDeviceOffline(std::span<const std::uint8_t> body);
    void HandleAckMessage(std::span<const std::uint8_t> body);
    void HandleSendMessage(std::span<const std::uint8_t> body);

    /// Dispatch on device type and function code; populate and fire the callback.
    void DispatchDeviceEvent(std::uint8_t device_type,
                             std::span<const std::uint8_t> phast_data);

    std::uint16_t NextSequence();

    // -----------------------------------------------------------------------
    // State
    // -----------------------------------------------------------------------

    std::array<std::uint8_t, 6>            hostMac_{};
    ISocket&                               socket_;
    DeviceRegistry&                        registry_;
    PortState                              state_{PortState::Uninit};

    // MCU address and port (set on MCU_PRESENT)
    std::array<std::uint8_t, 6>            mcuAddress_{};
    std::uint16_t                          mcuPort_{0};

    // Sequence number counter
    std::uint16_t                          nextSeq_{1};

    // Timer tracking
    std::chrono::steady_clock::time_point  lastBroadcastAt_{};
    std::chrono::steady_clock::time_point  lastHeartbeatAt_{};

    // ACK-pending table (one entry per outstanding packet)
    std::optional<AckPending>              ackPending_;

    // Accumulated timeout counter
    int                                    timeoutCount_{0};

    EventCallback                          eventCallback_;
};

} // namespace panja
