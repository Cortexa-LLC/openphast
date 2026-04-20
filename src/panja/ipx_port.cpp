// =============================================================================
// panja/ipx_port.cpp
// Per-MCU connection state machine implementation.
// =============================================================================

#include "panja/ipx_port.h"

#include "panja/constants.h"
#include "panja/device_types.h"

#include <algorithm>
#include <cstddef>
#include <cstring>
#include <ranges>
#include <stdexcept>

namespace panja {

// ---------------------------------------------------------------------------
// Construction
// ---------------------------------------------------------------------------

IpxPort::IpxPort(std::array<std::uint8_t, 6> host_mac,
                 ISocket*                    socket,
                 DeviceRegistry*             registry)
    : host_mac_{host_mac}, socket_{socket}, registry_{registry} {}

// ---------------------------------------------------------------------------
// tick() — drives timers from the event loop
// ---------------------------------------------------------------------------

void IpxPort::Tick(std::chrono::steady_clock::time_point now) {
    using Ms = std::chrono::milliseconds;

    switch (state_) {
    case PortState::Uninit:
        // Start broadcasting immediately on first tick.
        state_ = PortState::Broadcasting;
        SendClientPresent();
        last_broadcast_at_ = now;
        break;

    case PortState::Broadcasting: {
        auto elapsed = std::chrono::duration_cast<Ms>(now - last_broadcast_at_).count();
        if (elapsed >= kBroadcastIntervalMs) {
            SendClientPresent();
            last_broadcast_at_ = now;
        }
        break;
    }

    case PortState::Initialized: {
        // --- ACK timeout handling ---
        if (ack_pending_.has_value()) {
            auto elapsed =
                std::chrono::duration_cast<Ms>(now - ack_pending_->sent_at).count();
            if (elapsed >= kAckTimeoutMs) {
                if (ack_pending_->retries_left > 0) {
                    --ack_pending_->retries_left;
                    socket_->Send(ack_pending_->payload);
                    ack_pending_->sent_at = now;
                } else {
                    // All retries exhausted.
                    ++timeout_count_;
                    ack_pending_.reset();
                }
            }
        }

        // --- Heartbeat ---
        auto hb_elapsed =
            std::chrono::duration_cast<Ms>(now - last_heartbeat_at_).count();
        if (hb_elapsed >= kHeartbeatIntervalMs) {
            SendHeartbeat();
            last_heartbeat_at_ = now;
        }
        break;
    }
    }
}

// ---------------------------------------------------------------------------
// onReceive() — dispatch inbound packets
// ---------------------------------------------------------------------------

void IpxPort::OnReceive(std::span<const std::uint8_t> payload) {
    if (payload.size() < sizeof(PacketHeader)) {
        return;  // Too short to parse.
    }

    // Inspect just the PacketType byte from the header.
    const auto* hdr = reinterpret_cast<const PacketHeader*>(payload.data());
    const auto  ptype = static_cast<PacketType>(hdr->PacketType);

    const std::size_t body_offset = sizeof(PacketHeader);
    const auto body = payload.subspan(body_offset);

    switch (ptype) {
    case PacketType::kMcuPresent:
        HandleMcuPresent(body);
        break;
    case PacketType::kDeviceOffline:
        HandleDeviceOffline(body);
        break;
    case PacketType::kMcuAck:
        HandleAckMessage(body);
        break;
    case PacketType::kLink:
        // Disambiguate body format by the Domain byte at body[2]:
        //   kPhastDomain (0x1e) → complex PacketSendMessage body (Priority +
        //                         MessageLength + Domain + PhastLinkPacket + ...)
        //   otherwise           → simple PhastLinkPacket body
        //                         (Type + Service + Subnet + device/FC data)
        //
        // Note: PacketSendMessage places Domain at body[2]; PACKET_RECEIVED_MESSAGE
        // (real MCU→host format) places Domain at body[1].  HandleLinkMessage handles
        // the latter format; a future refactor should unify these paths.
        if (body.size() >= 3 && body[2] == kPhastDomain) {
            HandleSendMessage(body);
        } else {
            HandleLinkMessage(body);
        }
        break;
    default:
        break;  // Ignore other packet types.
    }
}

// ---------------------------------------------------------------------------
// handleMcuPresent
// ---------------------------------------------------------------------------

void IpxPort::HandleMcuPresent(std::span<const std::uint8_t> body) {
    if (body.size() < sizeof(PacketMcuPresent)) {
        return;
    }

    const auto* mcu = reinterpret_cast<const PacketMcuPresent*>(body.data());

    // Store MCU address and port.
    std::ranges::copy(mcu->McuAddress.id, mcu_address_.begin());
    // Port in packet is network byte order (big-endian).
    mcu_port_ = static_cast<std::uint16_t>(
        (static_cast<std::uint16_t>(mcu->Port >> 8) & 0x00ff) |
        (static_cast<std::uint16_t>(mcu->Port << 8) & 0xff00));

    // Transition to Initialized state.
    state_ = PortState::Initialized;

    // Send MCU_ACK reply.
    SendMcuAck();

    // Start the heartbeat clock from now (no immediate send).
    last_heartbeat_at_ = std::chrono::steady_clock::now();
}

// ---------------------------------------------------------------------------
// handleDeviceOffline
// ---------------------------------------------------------------------------

void IpxPort::HandleDeviceOffline(std::span<const std::uint8_t> body) {
    if (body.size() < sizeof(PacketDeviceOffline)) {
        return;
    }

    const auto* offline =
        reinterpret_cast<const PacketDeviceOffline*>(body.data());
    registry_->MarkOffline({offline->Subnet, offline->Node});
}

// ---------------------------------------------------------------------------
// handleAckMessage
// ---------------------------------------------------------------------------

void IpxPort::HandleAckMessage(std::span<const std::uint8_t> body) {
    // The ACK carries the sequence number that is being acknowledged in the
    // AckSequenceNumber field of the HEADER (not body).  The sequence number
    // lives in the header already parsed by the caller.  However, we need
    // to re-examine the header here.
    //
    // Simpler approach: clear ack_pending_ on any inbound ACK_MESSAGE.
    // The protocol only allows one outstanding ACK at a time in the original
    // driver, so any ACK clears the pending slot.
    (void)body;
    ack_pending_.reset();
    timeout_count_ = 0;
}

// ---------------------------------------------------------------------------
// Packet builders
// ---------------------------------------------------------------------------

std::vector<std::uint8_t> IpxPort::BuildClientPresent() const {
    // CLIENT_PRESENT: PacketHeader only (no body), PacketType = 0x00.
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader), 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());

    const auto total = static_cast<std::uint16_t>(sizeof(PacketHeader));
    hdr->Length = static_cast<ushort_t>((total >> 8) | (total << 8));  // htons

    std::ranges::copy(host_mac_, hdr->OriginAddress.id);

    hdr->SequenceNumber    = 0;  // CLIENT_PRESENT never uses sequence numbers.
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kClientPresent);

    return pkt;
}

std::vector<std::uint8_t> IpxPort::BuildMcuAck(
    const std::array<std::uint8_t, 6>& mcu_addr,
    std::uint16_t                      mcu_port) const
{
    const std::size_t total = sizeof(PacketHeader) + sizeof(PacketMcuAck);
    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));  // htons

    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kMcuAck);

    auto* ack = reinterpret_cast<PacketMcuAck*>(pkt.data() + sizeof(PacketHeader));
    std::ranges::copy(mcu_addr, ack->McuAddress.id);
    // Store port in network byte order.
    ack->Port = static_cast<ushort_t>((mcu_port >> 8) | (mcu_port << 8));

    return pkt;
}

std::vector<std::uint8_t> IpxPort::BuildHeartbeat() const {
    // NETWORK_HEARTBEAT: PacketHeader + PacketSendMessage + PhastSimplePacket.
    // Minimal management broadcast.
    const std::size_t total =
        sizeof(PacketHeader) +
        sizeof(PacketSendMessage) +
        sizeof(PhastSimplePacket);
    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));  // htons

    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    const std::uint16_t seq = next_seq_;  // Read only — does NOT advance.
    hdr->SequenceNumber    = static_cast<ushort_t>((seq >> 8) | (seq << 8));
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kLink);

    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    send->Priority      = kDefaultPriority;
    send->MessageLength = static_cast<std::uint8_t>(sizeof(PhastSimplePacket));
    send->Domain        = kPhastDomain;

    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    phast->Flags        = kPhastPacketFlagManagement;
    phast->Length       = static_cast<std::uint8_t>(sizeof(PhastSimplePacket));
    phast->PacketNumber = 0;
    phast->Priority     = kDefaultPriority;
    phast->FunctionCode = 0x02;  // FUNCTION_CODE_NETWORK_HEARTBEAT

    return pkt;
}

// ---------------------------------------------------------------------------
// Private send helpers
// ---------------------------------------------------------------------------

void IpxPort::SendClientPresent() {
    auto pkt = BuildClientPresent();
    socket_->Send(pkt);
}

void IpxPort::SendMcuAck() {
    auto pkt = BuildMcuAck(mcu_address_, mcu_port_);
    socket_->Send(pkt);
}

void IpxPort::SendHeartbeat() {
    auto pkt = BuildHeartbeat();
    SendWithAck(std::move(pkt));
}

void IpxPort::SendWithAck(std::vector<std::uint8_t> payload) {
    if (ack_pending_.has_value()) {
        // Already have an outstanding send — overwrite (shouldn't happen in
        // normal flow but safer to handle).
        ack_pending_.reset();
    }

    AckPending pending;
    pending.sequence_number = NextSequence();
    pending.payload        = payload;
    pending.retries_left    = kMaxRetries - 1;  // Already sending once.
    pending.sent_at         = std::chrono::steady_clock::now();

    socket_->Send(payload);
    ack_pending_ = std::move(pending);
}

std::uint16_t IpxPort::NextSequence() {
    std::uint16_t seq = next_seq_++;
    if (next_seq_ == 0) {
        next_seq_ = 1;  // Skip zero; sequence numbers are always non-zero.
    }
    return seq;
}

// Forward declarations of static payload extractors used by HandleLinkMessage.
// Full definitions follow the HandleSendMessage group below.
static bool ExtractImsPayload(std::uint8_t fn,
                               std::span<const std::uint8_t> payload,
                               std::vector<std::uint8_t>& out);
static bool ExtractMlcLinkPayload(std::uint8_t fn,
                                   std::span<const std::uint8_t> payload,
                                   std::vector<std::uint8_t>& out);

// ---------------------------------------------------------------------------
// HandleLinkMessage — inbound kLink (PacketType 0x02) MCU→LM device events
// ---------------------------------------------------------------------------

void IpxPort::HandleLinkMessage(std::span<const std::uint8_t> body) {
    if (!event_callback_) {
        return;  // No listener registered; discard.
    }

    // kLink body layout:
    //   PhastLinkPacket (3) + device_type (1) + subnet (1) + node (1) +
    //   FC (1) + optional data bytes.
    //
    // device_type: wire device type byte (kWireDeviceType values).
    // subnet/node: address of the originating device.
    // FC: function code identifying the event type.
    constexpr std::size_t kMinSize =
        sizeof(PhastLinkPacket) +   // 3 bytes: Type, Service, Subnet
        1U +                        // device_type
        1U +                        // subnet
        1U +                        // node
        1U;                         // FC (minimum — data may follow)
    if (body.size() < kMinSize) {
        return;
    }

    // Skip PhastLinkPacket (3 bytes).
    const std::size_t dev_offset = sizeof(PhastLinkPacket);
    const std::uint8_t device_type = body[dev_offset];
    const std::uint8_t subnet      = body[dev_offset + 1U];
    const std::uint8_t node_byte   = body[dev_offset + 2U];
    const std::uint8_t fn          = body[dev_offset + 3U];

    // Resolve to the logical node_id from the registry if possible.
    const auto maybe_node = registry_->LookupNodeBySubnet(subnet);
    const std::uint32_t node_id = maybe_node.has_value()
                                   ? static_cast<std::uint32_t>(*maybe_node)
                                   : static_cast<std::uint32_t>(node_byte);

    // Data payload follows the FC byte.
    const auto payload = body.subspan(dev_offset + 4U);

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = device_type;
    msg.node_id     = node_id;
    msg.function    = fn;

    // --- IMS / DMS button and menu events ---
    if (device_type == kWireDeviceType::kIMS ||
        device_type == kWireDeviceType::kDMS) {
        bool extracted = ExtractImsPayload(fn, payload, msg.data);
        if (!extracted) {
            // Unknown FC for IMS/DMS on the kLink path — discard silently.
            return;
        }
        event_callback_(msg);
        return;
    }

    // --- MLC level / button events ---
    if (device_type == kWireDeviceType::kMLC) {
        bool extracted = ExtractMlcLinkPayload(fn, payload, msg.data);
        if (!extracted) {
            // Unknown FC for MLC on the kLink path — discard silently.
            return;
        }
        event_callback_(msg);
        return;
    }

    // Unknown device type on kLink path — discard silently.
}

// ---------------------------------------------------------------------------
// handleSendMessage — inbound device event from MCU
// ---------------------------------------------------------------------------

void IpxPort::HandleSendMessage(std::span<const std::uint8_t> body) {
    if (!event_callback_) {
        return;  // No listener registered; discard.
    }

    // body layout: PacketSendMessage (3) + PhastLinkPacket (3) +
    //              PhastSimplePacket (5) + optional data bytes.
    constexpr std::size_t kMinSize =
        sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) +
        sizeof(PhastSimplePacket);
    if (body.size() < kMinSize) {
        return;
    }

    const auto* link = reinterpret_cast<const PhastLinkPacket*>(
        body.data() + sizeof(PacketSendMessage));
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        body.data() + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));

    // -----------------------------------------------------------------------
    // Management packet — check for Version function code first.
    // -----------------------------------------------------------------------
    if (phast->Flags & kPhastPacketFlagManagement) {
        if (phast->FunctionCode ==
                static_cast<std::uint8_t>(FunctionCodeManagement::kVersion)) {
            // Payload follows the PhastSimplePacket header.
            const std::size_t version_offset =
                sizeof(PacketSendMessage) +
                sizeof(PhastLinkPacket) +
                sizeof(PhastSimplePacket);
            if (body.size() < version_offset + sizeof(FunctionVersion)) {
                return;  // Packet too short to contain FunctionVersion.
            }
            const auto* fv = reinterpret_cast<const FunctionVersion*>(
                body.data() + version_offset);

            // Register the device so subsequent events can resolve node_id.
            registry_->RegisterDevice(fv->DeviceType, fv->Subnet, fv->Node);

            // Emit the announce message to Home Assistant.
            Message ann;
            ann.type        = MessageType::kAnnounce;
            ann.device_type = fv->DeviceType;
            ann.subnet      = fv->Subnet;
            ann.node_id     = fv->Node;
            event_callback_(ann);
        }
        // Other management packets are silently ignored.
        return;
    }

    // -----------------------------------------------------------------------
    // Application (non-management) packet — build event and dispatch.
    // -----------------------------------------------------------------------
    const std::uint8_t wire_dev_type = link->Subnet;  // routing key

    // Resolve node_id from the Version-populated registry when available.
    // For non-Version SendMessage events we know only the routing subnet,
    // so use the subnet-only lookup as the best approximation.
    const auto maybe_node = registry_->LookupNodeBySubnet(link->Subnet);
    const std::uint32_t node_id = maybe_node.has_value()
                                   ? static_cast<std::uint32_t>(*maybe_node)
                                   : 0U;

    // Any bytes after the fixed headers are payload data.
    const auto phast_data = body.subspan(sizeof(PacketSendMessage) +
                                        sizeof(PhastLinkPacket));
    DispatchDeviceEvent(wire_dev_type, node_id, phast_data);
}

// ---------------------------------------------------------------------------
// DispatchDeviceEvent — validate per-device packet and fire the callback.
//
// phastData spans: PhastSimplePacket (5 bytes) + optional payload.
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Device-type payload extractors.
//
// Each function attempts to extract a typed payload for a recognised function
// code.  Returns true and fills `out` on success.  Returns false for an
// unrecognised function code or an undersized payload (caller falls through
// to the raw-event path).
// ---------------------------------------------------------------------------

/// Extract RL8/RL6 relay-state payload for FunctionCodeRL::kGetState.
static bool ExtractRlPayload(std::uint8_t                      fn,
                              std::span<const std::uint8_t>     payload,
                              std::vector<std::uint8_t>&        out) {
    if (fn != static_cast<std::uint8_t>(FunctionCodeRL::kGetState)) {
        return false;
    }
    if (payload.size() < sizeof(FunctionRlState)) {
        return false;
    }
    out.assign(payload.begin(), payload.begin() + sizeof(FunctionRlState));
    return true;
}

/// Extract IMS/DMS key-state payload for FunctionCodeIMS::kKeyState.
static bool ExtractImsPayload(std::uint8_t                      fn,
                               std::span<const std::uint8_t>    payload,
                               std::vector<std::uint8_t>&       out) {
    if (fn != static_cast<std::uint8_t>(FunctionCodeIMS::kKeyState)) {
        return false;
    }
    if (payload.size() < sizeof(FunctionImsKeyState)) {
        return false;
    }
    out.assign(payload.begin(), payload.begin() + sizeof(FunctionImsKeyState));
    return true;
}

/// Extract AS16/AS8 audio-switcher settings payload for FunctionCodeAS::kSettings.
static bool ExtractAsPayload(std::uint8_t                      fn,
                              std::span<const std::uint8_t>    payload,
                              std::vector<std::uint8_t>&       out) {
    if (fn != static_cast<std::uint8_t>(FunctionCodeAS::kSettings)) {
        return false;
    }
    if (payload.size() < sizeof(FunctionAsSettings)) {
        return false;
    }
    out.assign(payload.begin(), payload.begin() + sizeof(FunctionAsSettings));
    return true;
}

/// Extract MLC level/button event payload from a kLink body.
/// Returns true and fills `out` on success for known MLC FC values.
/// FC=0x0b (kAttachedButtonEvent): data=[level, ramp_dir, done].
static bool ExtractMlcLinkPayload(std::uint8_t                    fn,
                                   std::span<const std::uint8_t>   payload,
                                   std::vector<std::uint8_t>&      out) {
    constexpr std::uint8_t kFcAttachedButton =
        static_cast<std::uint8_t>(FunctionCodeMLC::kAttachedButtonEvent);

    if (fn != kFcAttachedButton) {
        return false;
    }
    // Capture-confirmed layout: [level, ramp_dir, done], minimum 3 bytes.
    constexpr std::size_t kMinPayload = 3U;
    if (payload.size() < kMinPayload) {
        return false;
    }
    out.assign(payload.begin(), payload.begin() + kMinPayload);
    return true;
}

/// Attempt to extract a typed payload for the given device_type.
/// Returns true if a recognised (device_type, fn) pair matched and the
/// payload was large enough.  Returns false to indicate fall-through to
/// the raw-event path (unknown type OR undersized payload for a known type).
static bool TryExtractTypedPayload(std::uint8_t                   device_type,
                                   std::uint8_t                   fn,
                                   std::span<const std::uint8_t>  payload,
                                   std::vector<std::uint8_t>&     out) {
    if (device_type == kWireDeviceType::kRL8 ||
        device_type == kWireDeviceType::kRL6) {
        return ExtractRlPayload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kIMS ||
        device_type == kWireDeviceType::kDMS) {
        return ExtractImsPayload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kAS16 ||
        device_type == kWireDeviceType::kAS8) {
        return ExtractAsPayload(fn, payload, out);
    }
    return false;  // Unknown device type — use raw-event path.
}

void IpxPort::DispatchDeviceEvent(std::uint8_t                      device_type,
                                  std::uint32_t                     node_id,
                                  std::span<const std::uint8_t>     phast_data) {
    if (phast_data.size() < sizeof(PhastSimplePacket)) {
        return;
    }

    const auto* phast =
        reinterpret_cast<const PhastSimplePacket*>(phast_data.data());
    const std::uint8_t fn = phast->FunctionCode;
    const auto payload = phast_data.subspan(sizeof(PhastSimplePacket));

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = device_type;
    msg.node_id     = node_id;
    msg.function    = fn;

    if (TryExtractTypedPayload(device_type, fn, payload, msg.data)) {
        event_callback_(msg);
        return;
    }

    // Unknown device type or known device type with unrecognised function —
    // pass through the raw event so higher layers can observe all packets.
    msg.data.assign(payload.begin(), payload.end());
    event_callback_(msg);
}

// ---------------------------------------------------------------------------
// BuildPhastCommand — construct the FC=0x03 PHAST payload wrapper
//
// Capture-confirmed wire format for LM→MCU control commands:
//   [subnet][node][0x00][attr][0x00][flags][msg_id][device_data...]
//
// Device-type dispatch table:
//   RL8  SetRelays:    FC=attr=0x05, flags=0x85, msg_id=0x01, data=[bitmask]
//   AS16 SwitchInput:  FC=attr=0x06, flags=0xc5, msg_id=0x01, data=[out,in]
//   MLC  GoToLevel:    FC=attr=0x05, flags=0x85, msg_id=0x06,
//                      data=[level,0x01,0x01,0x00,0x00,0x00,0x00]
// ---------------------------------------------------------------------------

std::vector<std::uint8_t> IpxPort::BuildPhastCommand(
    std::uint8_t                   device_type,
    std::uint8_t                   function,
    std::uint8_t                   subnet,
    std::uint32_t                  node_id,
    std::span<const std::uint8_t>  data)
{
    const auto node8 = static_cast<std::uint8_t>(node_id & 0xFFU);

    std::uint8_t attr    = 0;
    std::uint8_t flags   = 0;
    std::uint8_t msg_id  = 0;

    if (device_type == kWireDeviceType::kRL8) {
        // RL8 SetRelays
        attr   = 0x05;
        flags  = 0x85;
        msg_id = 0x01;
    } else if (device_type == kWireDeviceType::kAS16 ||
               device_type == kWireDeviceType::kAS8) {
        // AS16 / AS8 SwitchInput
        attr   = 0x06;
        flags  = 0xc5;
        msg_id = 0x01;
    } else if (device_type == kWireDeviceType::kMLC) {
        // MLC GoToLevel
        attr   = 0x05;
        flags  = 0x85;
        msg_id = 0x06;
    } else {
        // Unrecognised device type — pass data through without wrapper.
        return {};
    }

    (void)function;  // attr encodes the command; function is informational here.

    // Header: [subnet][node][0x00][attr][0x00][flags][msg_id]
    std::vector<std::uint8_t> out;
    out.reserve(7U + data.size());
    out.push_back(subnet);
    out.push_back(node8);
    out.push_back(0x00U);
    out.push_back(attr);
    out.push_back(0x00U);
    out.push_back(flags);
    out.push_back(msg_id);
    out.insert(out.end(), data.begin(), data.end());
    return out;
}

// ---------------------------------------------------------------------------
// SendCommand — forward a kCommand message from HA to the MCU
// ---------------------------------------------------------------------------

void IpxPort::SendCommand(const Message& msg) {
    if (msg.type != MessageType::kCommand) {
        return;  // Only kCommand messages are forwarded to the MCU.
    }
    if (state_ != PortState::Initialized) {
        return;  // Cannot send to MCU until the port is initialised.
    }

    // For RL8/AS16/MLC commands, the on-wire function code is always 0x03
    // (FC=0x03 attribute-write command) and the payload is wrapped in a
    // capture-confirmed header.  For all other device types, msg.data is
    // forwarded verbatim with msg.function as the FC.
    const bool use_fc03 = (msg.device_type == kWireDeviceType::kRL8  ||
                           msg.device_type == kWireDeviceType::kAS16 ||
                           msg.device_type == kWireDeviceType::kAS8  ||
                           msg.device_type == kWireDeviceType::kMLC);

    std::vector<std::uint8_t> payload_bytes;
    std::uint8_t wire_fc = msg.function;

    if (use_fc03) {
        payload_bytes = BuildPhastCommand(
            msg.device_type, msg.function,
            msg.subnet, msg.node_id,
            std::span<const std::uint8_t>(msg.data));
        wire_fc = 0x03U;
        if (payload_bytes.empty()) {
            return;  // BuildPhastCommand returned empty — unrecognised type.
        }
    } else {
        payload_bytes.assign(msg.data.begin(), msg.data.end());
    }

    // Packet layout:
    //   PacketHeader (12) + PacketSendMessage (3) + PhastLinkPacket (3) +
    //   PhastSimplePacket (5) + payload
    const std::size_t data_len = payload_bytes.size();
    const std::size_t total =
        sizeof(PacketHeader) +
        sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) +
        sizeof(PhastSimplePacket) +
        data_len;

    std::vector<std::uint8_t> pkt(total, 0);

    // ---- PacketHeader ----
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len16 = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len16 >> 8) | (len16 << 8)); // htons
    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kLink);

    // ---- PacketSendMessage ----
    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    send->Priority      = kDefaultPriority;
    send->MessageLength = static_cast<std::uint8_t>(
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) + data_len);
    send->Domain = kPhastDomain;

    // ---- PhastLinkPacket — subnet = device_type routing key ----
    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Type    = 0;                // Subnet/Node addressing.
    link->Service = static_cast<std::uint8_t>(
        PhastLinkMessageService::kUnacknowledged);
    link->Subnet  = msg.device_type;

    // ---- PhastSimplePacket ----
    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    phast->Flags        = kPhastPacketFlagManagement;
    phast->Length       = static_cast<std::uint8_t>(
        sizeof(PhastSimplePacket) + data_len);
    phast->PacketNumber = 0;
    phast->Priority     = kDefaultPriority;
    phast->FunctionCode = wire_fc;

    // ---- Payload ----
    if (data_len > 0) {
        std::ranges::copy(payload_bytes,
                          pkt.begin() +
                              static_cast<std::ptrdiff_t>(
                                  sizeof(PacketHeader) +
                                  sizeof(PacketSendMessage) +
                                  sizeof(PhastLinkPacket) +
                                  sizeof(PhastSimplePacket)));
    }

    socket_->Send(pkt);
}
} // namespace panja
