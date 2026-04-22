#pragma once

// =============================================================================
// panja/ipx_port.h
// Per-MCU connection state machine for the panja-bridge daemon.
//
// One IpxPort instance exists per discovered MCU.  It drives the four-phase
// connection lifecycle:
//
//   Uninit → Broadcasting → Linking → Initialized
//
//  • Uninit:       Initial state.  Waits for the first Tick() to start.
//  • Broadcasting: Sends CLIENT_PRESENT broadcast every kBroadcastInterval.
//                  Transitions to Linking when an MCU_PRESENT is received.
//  • Linking:      Sends kLinkReset (0x0f) and waits for MCU_ACK.
//                  On ACK, broadcasts FUNCTION_LINK_STATE{kNotLinked} to
//                  trigger all devices to send FUNCTION_VERSION announces.
//                  Transitions to Initialized after the broadcast is sent.
//  • Initialized:  Fully linked.  Sends heartbeat every kHeartbeatInterval.
//                  Tracks ACK/sequence numbers with 3-retry timeout detection.
//                  Each inbound FUNCTION_VERSION triggers a per-device
//                  FUNCTION_LINK_STATE{kNormalReadyMode} reply.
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

/// How often (in milliseconds) to re-send FUNCTION_LINK_STATE{kNotLinked}
/// during the initial enumeration burst (= kUnlinkedFrequency in tenths-of-s).
inline constexpr int kLinkingBurstIntervalMs = 2'000;

/// How many additional NOT_LINKED broadcasts to send after the first one.
/// 14 additional × 2 s = 28 s of re-broadcasts (30 s total).
inline constexpr int kLinkingBurstCount     = 15;

// ---------------------------------------------------------------------------
// PortState — the four states of the connection lifecycle
// ---------------------------------------------------------------------------

enum class PortState : std::uint8_t {
    Uninit       = 0,  ///< Not yet initialised.
    Broadcasting = 1,  ///< Sending CLIENT_PRESENT, waiting for MCU_PRESENT.
    Linking      = 2,  ///< Sent kLinkReset; awaiting MCU_ACK to broadcast NOT_LINKED.
    Initialized  = 3,  ///< Fully linked; heartbeat active.
};

// ---------------------------------------------------------------------------
// AckPending — an outstanding send waiting for acknowledgement
// ---------------------------------------------------------------------------

struct AckPending {
    std::uint16_t              sequence_number{};
    std::vector<std::uint8_t>  payload;
    int                        retries_left{kMaxRetries};
    std::chrono::steady_clock::time_point sent_at;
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
    /// @param host_mac      6-byte host MAC (used as OriginAddress in packets).
    /// @param socket       Socket used to transmit packets.  Must outlive this object.
    /// @param registry     Device registry to populate on MCU discovery.
    explicit IpxPort(std::array<std::uint8_t, 6> host_mac,
                     ISocket*                    socket,
                     DeviceRegistry*             registry);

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
        return mcu_address_;
    }

    /// The port number advertised by the MCU (valid only when Initialized).
    std::uint16_t McuPort() const noexcept { return mcu_port_; }

    /// Number of consecutive ACK timeouts detected since last successful ACK.
    int TimeoutCount() const noexcept { return timeout_count_; }

    // -----------------------------------------------------------------------
    // Event callback
    // -----------------------------------------------------------------------

    /// Callback type invoked when the MCU sends a device event or announce.
    ///
    /// For kEvent messages the callback receives:
    ///   type        = kEvent
    ///   device_type = wire device type (from registry, or 0 if unknown)
    ///   node_id     = source node (from PacketReceivedMessage.Node)
    ///   function    = FunctionCode from PhastSimplePacket
    ///   data        = typed or raw bytes after PhastSimplePacket
    ///
    /// For kAnnounce messages (Version packet) the callback receives:
    ///   type        = kAnnounce
    ///   device_type = wire device type from FunctionVersion.DeviceType
    ///   subnet      = FunctionVersion.Subnet
    ///   node_id     = FunctionVersion.Node
    using EventCallback = std::function<void(const Message&)>;

    /// Register (or clear) the device-event callback.
    /// The callback is invoked on each inbound SendMessage packet from the MCU.
    void SetEventCallback(EventCallback cb) { event_callback_ = std::move(cb); }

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
        const std::array<std::uint8_t, 6>& mcu_addr,
        std::uint16_t                      mcu_port) const;

    /// Build a raw NETWORK_HEARTBEAT packet.
    /// Constructs a minimal PhastSimplePacket heartbeat (management message).
    std::vector<std::uint8_t> BuildHeartbeat() const;

    /// Build a kLinkReset (0x0f) packet — triggers MCU_ACK, then we send NOT_LINKED.
    std::vector<std::uint8_t> BuildLinkReset() const;

    /// Build a FUNCTION_LINK_STATE{kNotLinked} broadcast packet.
    /// Sent after the kLinkReset ACK is received.  Causes all devices on the
    /// MCU to respond with FUNCTION_VERSION announces.
    std::vector<std::uint8_t> BuildLinkStateNotLinked() const;

    /// Build a FUNCTION_LINK_STATE{kNormalReadyMode} unicast for one device.
    /// Sent after each FUNCTION_VERSION is received from a specific device.
    std::vector<std::uint8_t> BuildLinkStateNormalReady(std::uint8_t subnet,
                                                         std::uint8_t node) const;

private:
    // -----------------------------------------------------------------------
    // Internal helpers
    // -----------------------------------------------------------------------

    void SendClientPresent();
    void SendMcuAck();
    void SendHeartbeat();
    void SendLinkReset();
    void SendLinkStateNotLinked();
    void SendLinkStateNormalReady(std::uint8_t subnet, std::uint8_t node);

    /// Send payload immediately and queue it for ACK tracking.
    void SendWithAck(std::vector<std::uint8_t> payload);

    void HandleMcuPresent(std::span<const std::uint8_t> body);
    void HandleDeviceOffline(std::span<const std::uint8_t> body);
    void HandleAckMessage(std::span<const std::uint8_t> body);

    /// Handle an inbound kLink (PacketType 0x0f) packet from the MCU.
    /// Body layout: PacketReceivedMessage(4) + PhastSimplePacket(5) + optional data.
    /// Management packets (kVersion) register the device and emit kAnnounce.
    /// Application packets dispatch to DispatchDeviceEvent via registry lookup.
    void HandleReceivedMessage(std::span<const std::uint8_t> body);

    /// Dispatch on device type and function code; populate and fire the callback.
    void DispatchDeviceEvent(std::uint8_t device_type,
                             std::uint32_t node_id,
                             std::span<const std::uint8_t> phast_data);

    /// Build the FC=0x03 PHAST command payload for RL8/AS16/MLC commands.
    /// Returns the wrapped bytes: [subnet][node][0x00][attr][0x00][flags][msg_id][data...].
    /// Returns empty vector if device_type/function combination is not recognised.
    static std::vector<std::uint8_t> BuildPhastCommand(std::uint8_t  device_type,
                                                       std::uint8_t  function,
                                                       std::uint8_t  subnet,
                                                       std::uint32_t node_id,
                                                       std::span<const std::uint8_t> data);

    std::uint16_t NextSequence();

    // -----------------------------------------------------------------------
    // State
    // -----------------------------------------------------------------------

    std::array<std::uint8_t, 6>            host_mac_{};
    ISocket*                                socket_;
    DeviceRegistry*                         registry_;
    PortState                              state_{PortState::Uninit};

    // MCU address and port (set on MCU_PRESENT)
    std::array<std::uint8_t, 6>            mcu_address_{};
    std::uint16_t                          mcu_port_{0};

    // Sequence number counter
    std::uint16_t                          next_seq_{1};

    // Timer tracking
    std::chrono::steady_clock::time_point  last_broadcast_at_;
    std::chrono::steady_clock::time_point  last_heartbeat_at_;
    std::chrono::steady_clock::time_point  last_not_linked_at_;

    // Linking burst: periodic NOT_LINKED re-broadcasts after initial enumeration.
    int                                    linking_burst_remaining_{0};

    // ACK-pending table (one entry per outstanding packet)
    std::optional<AckPending>              ack_pending_;

    // Accumulated timeout counter
    int                                    timeout_count_{0};

    EventCallback                          event_callback_;
};

} // namespace panja
