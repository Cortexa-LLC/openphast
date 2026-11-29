// =============================================================================
// panja/ipx_port.cpp
// Per-MCU connection state machine implementation.
// =============================================================================

#include "panja/ipx_port.h"

#include "panja/constants.h"
#include "panja/device_types.h"
#include "panja/device_registry.h"

#include <algorithm>
#include <cstddef>
#include <cstring>
#include <iostream>
#include <iomanip>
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
    case PortState::kUninit:
        // Start broadcasting immediately on first tick.
        state_ = PortState::kBroadcasting;
        SendClientPresent();
        last_broadcast_at_ = now;
        break;

    case PortState::kBroadcasting: {
        auto elapsed = std::chrono::duration_cast<Ms>(now - last_broadcast_at_).count();
        if (elapsed >= kBroadcastIntervalMs) {
            SendClientPresent();
            last_broadcast_at_ = now;
        }
        break;
    }

    case PortState::kLinking: {
        // --- ACK timeout handling for kLinkReset ---
        if (ack_pending_.has_value()) {
            auto elapsed =
                std::chrono::duration_cast<Ms>(now - ack_pending_->sent_at).count();
            if (elapsed >= kAckTimeoutMs) {
                if (ack_pending_->retries_left > 0) {
                    --ack_pending_->retries_left;
                    socket_->Send(ack_pending_->payload);
                    ack_pending_->sent_at = now;
                } else {
                    // All retries exhausted — MCU not responding to kLinkReset.
                    ++timeout_count_;
                    ack_pending_.reset();
                }
            }
        }
        break;
    }

    case PortState::kInitialized: {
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

        // --- Linking burst: re-send NOT_LINKED every 2 s until burst exhausted ---
        if (linking_burst_remaining_ > 0) {
            auto nl_elapsed =
                std::chrono::duration_cast<Ms>(now - last_not_linked_at_).count();
            if (nl_elapsed >= kLinkingBurstIntervalMs) {
                SendLinkStateNotLinked();
                last_not_linked_at_ = now;
                --linking_burst_remaining_;
                std::cerr << "[ipx_port] NOT_LINKED burst, remaining=" << linking_burst_remaining_ << "\n";
            }
        }

        // --- Heartbeat ---
        auto hb_elapsed =
            std::chrono::duration_cast<Ms>(now - last_heartbeat_at_).count();
        if (hb_elapsed >= kHeartbeatIntervalMs) {
            SendHeartbeat();
            last_heartbeat_at_ = now;
        }

        // --- Stale-device auto-recovery ---
        // Any NormalReady device whose last_event_at is more than 300 s ago
        // is considered unresponsive and gets a reset (unicast kNotLinked).
        using Seconds = std::chrono::seconds;
        constexpr auto kStaleThreshold = Seconds{300};
        const auto epoch = std::chrono::steady_clock::time_point{};  // zero
        for (const auto& entry : registry_->All()) {
            if (entry.link_state != DeviceLinkState::kNormalReady) {
                continue;
            }
            if (entry.last_event_at == epoch) {
                continue;  // Never received any event — newly announced, skip.
            }
            auto idle = std::chrono::duration_cast<Seconds>(now - entry.last_event_at);
            if (idle >= kStaleThreshold) {
                std::cerr << "[ipx_port] Stale device s="
                          << static_cast<int>(entry.key.subnet)
                          << " n=" << static_cast<int>(entry.key.node)
                          << " idle=" << idle.count() << "s — resetting\n";
                ResetDevice(entry.key.subnet, entry.key.node);
            }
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

    // Detect MCU while in Broadcasting state.  Two trigger cases:
    //
    //  kMcuPresent — MCU replies to our CLIENT_PRESENT.  Sometimes arrives with
    //                a short body (< 8 bytes) when Landmark is not running and the
    //                MCU has not yet assigned a full link record.  Use OriginAddress
    //                for the MAC rather than relying on the body length.
    //
    //  kMcuAck     — MCU sends periodic heartbeat broadcasts even when linked to
    //                another client (e.g. Landmark).  This is the only way to detect
    //                the MCU when it suppresses MCU_PRESENT for already-linked clients.
    //
    // In both cases: extract MAC from OriginAddress, enter Linking, send LINK_RESET.
    if (state_ == PortState::kBroadcasting &&
        (ptype == PacketType::kMcuPresent || ptype == PacketType::kMcuAck)) {
        const bool from_self =
            hdr->OriginAddress.id[0] == host_mac_[0] &&
            hdr->OriginAddress.id[1] == host_mac_[1] &&
            hdr->OriginAddress.id[2] == host_mac_[2] &&
            hdr->OriginAddress.id[3] == host_mac_[3] &&
            hdr->OriginAddress.id[4] == host_mac_[4] &&
            hdr->OriginAddress.id[5] == host_mac_[5];
        if (!from_self) {
            std::ranges::copy(hdr->OriginAddress.id, mcu_address_.begin());
            mcu_port_ = kPanjaPort;
            std::cerr << "[ipx_port] MCU detected via "
                      << (ptype == PacketType::kMcuPresent ? "kMcuPresent" : "kMcuAck")
                      << " in Broadcasting → Linking; sending LINK_RESET\n";
            state_ = PortState::kLinking;
            if (ptype == PacketType::kMcuPresent) {
                SendMcuAck();  // Acknowledge the MCU_PRESENT as normal handshake requires.
            }
            SendLinkReset();
            return;
        }
    }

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
        // PacketReceivedMessage (MCU→host): Domain byte is at body[1].
        // Other kLink body formats (e.g. diagnostic) are silently ignored.
        if (body.size() >= 2 && body[1] == kPhastDomain) {
            HandleReceivedMessage(body);
        }
        // PacketSendMessage (MCU→device, captured via promiscuous mode):
        // Domain byte is at body[2]; body[1] is MessageLength (not Domain).
        // Only handle when event_callback_ is set (promiscuous capture path).
        else if (body.size() >= 3 && body[2] == kPhastDomain && body[1] != kPhastDomain) {
            HandleSentMessage(body);
        }
        break;
    default:
        std::cerr << "[ipx_port] RX unhandled PacketType=0x"
                  << std::hex << std::setw(2) << std::setfill('0')
                  << static_cast<int>(hdr->PacketType) << std::dec << "\n";
        break;
    }
}

// ---------------------------------------------------------------------------
// handleMcuPresent
// ---------------------------------------------------------------------------

void IpxPort::HandleMcuPresent(std::span<const std::uint8_t> body) {
    if (body.size() < sizeof(PacketMcuPresent)) {
        // Short MCU_PRESENT (< 8 bytes) is a periodic MCU broadcast; silently ignore
        // in non-Broadcasting states — the bypass in OnReceive already handles it.
        return;
    }

    const auto* mcu = reinterpret_cast<const PacketMcuPresent*>(body.data());

    // Store MCU address and port.
    std::ranges::copy(mcu->McuAddress.id, mcu_address_.begin());
    // Port in packet is network byte order (big-endian).
    mcu_port_ = static_cast<std::uint16_t>(
        (static_cast<std::uint16_t>(mcu->Port >> 8) & 0x00ff) |
        (static_cast<std::uint16_t>(mcu->Port << 8) & 0xff00));

    std::cerr << "[ipx_port] MCU_PRESENT from "
              << std::hex
              << static_cast<int>(mcu_address_[0]) << ":"
              << static_cast<int>(mcu_address_[1]) << ":"
              << static_cast<int>(mcu_address_[2]) << ":"
              << static_cast<int>(mcu_address_[3]) << ":"
              << static_cast<int>(mcu_address_[4]) << ":"
              << static_cast<int>(mcu_address_[5])
              << std::dec << " port=" << mcu_port_
              << " → Linking\n";

    // Transition to Linking state — must send kLinkReset and await ACK
    // before broadcasting FUNCTION_LINK_STATE{kNotLinked} to enumerate devices.
    state_ = PortState::kLinking;

    // Send MCU_ACK reply (not ACK-tracked; MCU doesn't ACK the ACK).
    SendMcuAck();

    // Send kLinkReset with ACK tracking — HandleAckMessage will complete linking.
    SendLinkReset();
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
    // Clear outstanding ACK-pending slot.  Any ACK clears the slot because
    // the protocol allows only one outstanding acknowledged packet at a time.
    (void)body;
    ack_pending_.reset();
    timeout_count_ = 0;

    std::cerr << "[ipx_port] ACK received, state=" << static_cast<int>(state_) << "\n";

    if (state_ == PortState::kLinking) {
        // kLinkReset was ACK'd — broadcast FUNCTION_LINK_STATE{kNotLinked}
        // to all devices.  This triggers every device on the MCU to send a
        // FUNCTION_VERSION announcement so we can populate the registry.
        SendLinkStateNotLinked();
        last_not_linked_at_    = std::chrono::steady_clock::now();
        linking_burst_remaining_ = kLinkingBurstCount - 1;  // Already sent one.
        std::cerr << "[ipx_port] NOT_LINKED sent → Initialized, burst=" << linking_burst_remaining_ << "\n";
        state_ = PortState::kInitialized;
        last_heartbeat_at_ = std::chrono::steady_clock::now();
    }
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

std::vector<std::uint8_t> IpxPort::BuildLinkReset() const {
    // kLinkReset: PacketHeader only (no body), PacketType = 0x0f.
    // Embeds the current sequence number so the MCU's ACK can be matched.
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader), 0);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto total = static_cast<std::uint16_t>(sizeof(PacketHeader));
    hdr->Length = static_cast<ushort_t>((total >> 8) | (total << 8));
    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    const std::uint16_t seq = next_seq_;  // Read only — SendWithAck advances it.
    hdr->SequenceNumber    = static_cast<ushort_t>((seq >> 8) | (seq << 8));
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kLinkReset);
    return pkt;
}

// ---------------------------------------------------------------------------
// BuildLinkStatePacket — common builder for FUNCTION_LINK_STATE messages.
//
// On-wire layout (based on PanjaDriver::SendFunctionPacket):
//   PacketHeader(14) + PacketSendMessage(3) + PhastLinkPacket(3)
//   [+ Node(1) if subnet_node] + PhastSimplePacket(5) + FunctionLinkState(2)
//
// PHAST_LINK_MESSAGE_TYPE_SUBNET_BROADCAST (0x03): no Node byte, Subnet=0.
// PHAST_LINK_MESSAGE_TYPE_SUBNET_NODE      (0x01): Node byte present.
// ---------------------------------------------------------------------------

std::vector<std::uint8_t> IpxPort::BuildLinkStateNotLinked() const {
    // Broadcast to all devices (no Node byte).
    // Service = UNACKNOWLEDGED (fire-and-forget broadcast).
    const bool has_node = false;
    const std::size_t total =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + (has_node ? 1U : 0U) +
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState);

    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;  // Unacknowledged — no sequence number needed.
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kLink);

    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    const std::size_t msg_body =
        sizeof(PhastLinkPacket) + (has_node ? 1U : 0U) +
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState);
    send->Priority      = kDefaultPriority;
    // MCU counts MessageLength starting from the MessageLength byte itself
    // (not from Priority), so: MessageLength = (sizeof(PSM) − 1) + body.
    send->MessageLength = static_cast<std::uint8_t>(
        (sizeof(PacketSendMessage) - 1U) + msg_body);
    send->Domain        = kPhastDomain;

    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Type    = static_cast<std::uint8_t>(PhastLinkMessageType::kSubnetBroadcast);
    link->Service = static_cast<std::uint8_t>(PhastLinkMessageService::kUnacknowledged);
    link->Subnet  = kBroadcastSubnet;

    // PhastSimplePacket immediately follows PhastLinkPacket (no Node byte).
    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket));
    phast->Flags        = kPhastPacketFlagManagement;
    // Broadcast has no Node byte, so MCU counts from PhastLinkPacket.Subnet
    // (sizeof(PhastLinkPacket) − 2 = just the Subnet byte) through end.
    phast->Length       = static_cast<std::uint8_t>(
        (sizeof(PhastLinkPacket) - 2U) +
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState));
    phast->PacketNumber = 0;
    phast->Priority     = kDefaultPriority;
    phast->FunctionCode = static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState);

    auto* ls = reinterpret_cast<FunctionLinkState*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket));
    ls->LinkState = static_cast<std::uint8_t>(LinkState::kNotLinked);
    ls->LinkTimer = kUnlinkedFrequency;

    return pkt;
}

std::vector<std::uint8_t> IpxPort::BuildLinkStateNormalReady(
    std::uint8_t subnet, std::uint8_t node) const
{
    // Unicast to a specific device (includes Node byte after PhastLinkPacket).
    // Service = UNACKNOWLEDGED (simplification; PanjaDriver uses REQUEST_RESPONSE
    // but we don't need the ACK for correct enumeration behaviour).
    const bool has_node = true;
    const std::size_t total =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + (has_node ? 1U : 0U) +
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState);

    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));
    std::ranges::copy(host_mac_, hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;  // Unacknowledged — no sequence number needed.
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::kLink);

    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    const std::size_t msg_body =
        sizeof(PhastLinkPacket) + (has_node ? 1U : 0U) +
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState);
    send->Priority      = kDefaultPriority;
    // MCU counts MessageLength starting from the MessageLength byte itself
    // (not from Priority), so: MessageLength = (sizeof(PSM) − 1) + body.
    send->MessageLength = static_cast<std::uint8_t>(
        (sizeof(PacketSendMessage) - 1U) + msg_body);
    send->Domain        = kPhastDomain;

    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Type    = static_cast<std::uint8_t>(PhastLinkMessageType::kSubnetNode);
    link->Service = static_cast<std::uint8_t>(PhastLinkMessageService::kUnacknowledged);
    link->Subnet  = subnet;

    // Insert Node byte immediately after PhastLinkPacket.
    const std::size_t node_offset =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket);
    pkt[node_offset] = node;

    // PhastSimplePacket follows the Node byte.
    auto* phast = reinterpret_cast<PhastSimplePacket*>(pkt.data() + node_offset + 1U);
    phast->Flags        = kPhastPacketFlagManagement;
    phast->Length       = static_cast<std::uint8_t>(
        sizeof(PhastSimplePacket) + sizeof(FunctionLinkState));
    phast->PacketNumber = 0;
    phast->Priority     = kDefaultPriority;
    phast->FunctionCode = static_cast<std::uint8_t>(FunctionCodeManagement::kLinkState);

    auto* ls = reinterpret_cast<FunctionLinkState*>(
        pkt.data() + node_offset + 1U + sizeof(PhastSimplePacket));
    ls->LinkState = static_cast<std::uint8_t>(LinkState::kNormalReadyMode);
    ls->LinkTimer = kLinkedFrequency;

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

void IpxPort::SendLinkReset() {
    auto pkt = BuildLinkReset();
    SendWithAck(std::move(pkt));
}

void IpxPort::SendLinkStateNotLinked() {
    auto pkt = BuildLinkStateNotLinked();
    socket_->Send(pkt);
}

void IpxPort::SendLinkStateNormalReady(std::uint8_t subnet, std::uint8_t node) {
    auto pkt = BuildLinkStateNormalReady(subnet, node);
    socket_->Send(pkt);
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

/// Extract IN7 contact-state payload for FunctionCodeIN7::kContactState.
static bool ExtractIn7Payload(std::uint8_t                      fn,
                               std::span<const std::uint8_t>    payload,
                               std::vector<std::uint8_t>&       out) {
    if (fn != static_cast<std::uint8_t>(FunctionCodeIN7::kContactState)) {
        return false;
    }
    if (payload.size() < sizeof(FunctionIN7ContactState)) {
        return false;
    }
    out.assign(payload.begin(), payload.begin() + sizeof(FunctionIN7ContactState));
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

/// Extract MLC level/button event payload for known MLC function codes.
/// FC=0x06 (kBasicStatus): FunctionMlcBasicStatus (4 bytes).
/// FC=0x0b (kAttachedButtonEvent): [level, ramp_dir, done] (3 bytes).
static bool ExtractMlcPayload(std::uint8_t                    fn,
                               std::span<const std::uint8_t>   payload,
                               std::vector<std::uint8_t>&      out) {
    if (fn == static_cast<std::uint8_t>(FunctionCodeMLC::kBasicStatus)) {
        if (payload.size() < sizeof(FunctionMlcBasicStatus)) {
            return false;
        }
        out.assign(payload.begin(), payload.begin() + sizeof(FunctionMlcBasicStatus));
        return true;
    }
    if (fn == static_cast<std::uint8_t>(FunctionCodeMLC::kAttachedButtonEvent)) {
        constexpr std::size_t kMinPayload = 3U;
        if (payload.size() < kMinPayload) {
            return false;
        }
        out.assign(payload.begin(), payload.begin() + kMinPayload);
        return true;
    }
    return false;
}

/// Extract Apex Destiny 6100 serial-data payload for FunctionCodeApex6100::kSerialData.
/// The MCU wraps raw RS-232 bytes from the panel in a PHAST application packet.
/// Payload format: [0x00][20-char Contact ID ASCII][CR][LF] = 23 bytes minimum.
static bool ExtractApex6100Payload(std::uint8_t                      fn,
                                    std::span<const std::uint8_t>    payload,
                                    std::vector<std::uint8_t>&       out) {
    if (fn != static_cast<std::uint8_t>(FunctionCodeApex6100::kSerialData)) {
        return false;
    }
    constexpr std::size_t kMinPayload = 23U;  // 0x00 + 20 ASCII chars + CR + LF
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
    if (device_type == kWireDeviceType::kIN7) {
        return ExtractIn7Payload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kIMS ||
        device_type == kWireDeviceType::kDMS) {
        return ExtractImsPayload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kAS16 ||
        device_type == kWireDeviceType::kAS8) {
        return ExtractAsPayload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kMLC) {
        return ExtractMlcPayload(fn, payload, out);
    }
    if (device_type == kWireDeviceType::kApex6100Panel) {
        return ExtractApex6100Payload(fn, payload, out);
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
// ParseDisplayLines — decode IMS/DMS kDisplayInformation payload into text lines.
//
// DMS payload per line: [font_byte][justify_byte][text_chars...][0x0a]
// IMS payload per line: [justify_byte][text_chars...][0x0a]
// Payload ends with [0x00] (EOT).
// ---------------------------------------------------------------------------

static std::vector<std::string> ParseDisplayLines(
    const std::uint8_t* payload, std::size_t length, bool is_dms)
{
    std::vector<std::string> lines;
    std::string current;

    // Each line starts with one (IMS) or two (DMS) header bytes to skip,
    // followed by printable text bytes, terminated by 0x0a (newline).
    // The payload ends with 0x00 (EOT).
    int header_bytes_remaining = is_dms ? 2 : 1;

    for (std::size_t i = 0; i < length; ++i) {
        const std::uint8_t b = payload[i];
        if (b == 0x00U) {
            // EOT — flush any remaining text.
            if (!current.empty()) {
                lines.push_back(current);
            }
            break;
        }
        if (header_bytes_remaining > 0) {
            // Skip per-line header byte (font for DMS, justify for both).
            --header_bytes_remaining;
        } else if (b == 0x0aU) {
            // End of line.
            lines.push_back(current);
            current.clear();
            header_bytes_remaining = is_dms ? 2 : 1;
        } else {
            current += static_cast<char>(b);
        }
    }

    return lines;
}

// ---------------------------------------------------------------------------
// HandleSentMessage — outbound kLink packet captured in promiscuous mode.
//
// Body layout (PacketSendMessage format):
//   PacketSendMessage (3): [Priority][MessageLength][Domain=0x1e]
//   PhastLinkPacket (3):   [Type][Service][Subnet]
//   Node (1):              [Node]
//   PhastSimplePacket (5): [Flags][Length][PacketNumber][Priority][FunctionCode]
//   payload bytes...
//
// We detect kDisplayInformation (FC=0x06) and kFillScreen (FC=0x09) for
// IMS and DMS device types identified via the device registry.
// ---------------------------------------------------------------------------

void IpxPort::HandleSentMessage(std::span<const std::uint8_t> body) {
    // Body starts with PacketSendMessage (3 bytes).
    constexpr std::size_t kSendMsgSize = sizeof(PacketSendMessage);
    constexpr std::size_t kLinkPktSize = sizeof(PhastLinkPacket);
    constexpr std::size_t kNodeSize    = 1U;
    constexpr std::size_t kPhastSize   = sizeof(PhastSimplePacket);
    constexpr std::size_t kMinBodySize =
        kSendMsgSize + kLinkPktSize + kNodeSize + kPhastSize;

    if (body.size() < kMinBodySize) {
        return;
    }

    std::size_t off = kSendMsgSize;
    const auto* link = reinterpret_cast<const PhastLinkPacket*>(body.data() + off);
    off += kLinkPktSize;

    // Extract target subnet and node.
    const std::uint8_t subnet = link->Subnet;
    const std::uint8_t node   = body[off];
    off += kNodeSize;

    // Look up the device in the registry to get its type.
    if (!registry_) {
        return;
    }
    const auto entry = registry_->Find(DeviceKey{subnet, node});
    if (!entry.has_value()) {
        return;  // Unknown device — nothing to dispatch.
    }

    const auto device_type = static_cast<std::uint8_t>(entry->type);
    if (device_type != kWireDeviceType::kIMS &&
        device_type != kWireDeviceType::kDMS) {
        return;  // Only handle display packets for IMS/DMS.
    }

    if (body.size() < off + kPhastSize) {
        return;
    }
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(body.data() + off);
    const std::uint8_t fn = phast->FunctionCode;
    off += kPhastSize;

    const bool is_display_info =
        fn == static_cast<std::uint8_t>(FunctionCodeDMS::kDisplayInformation);
    const bool is_fill_screen =
        fn == static_cast<std::uint8_t>(FunctionCodeDMS::kFillScreen);

    if (!is_display_info && !is_fill_screen) {
        return;  // Not a display update packet.
    }

    if (!event_callback_) {
        return;
    }

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = device_type;
    msg.node_id     = static_cast<std::uint32_t>(node);
    msg.function    = fn;

    if (is_fill_screen) {
        // kFillScreen clears the display — emit event with empty lines array.
        msg.lines = {};
    } else {
        // kDisplayInformation — parse text lines from payload.
        const auto* payload_ptr = body.data() + off;
        const std::size_t payload_len = body.size() - off;
        const bool is_dms = (device_type == kWireDeviceType::kDMS);
        msg.lines = ParseDisplayLines(payload_ptr, payload_len, is_dms);
    }

    event_callback_(msg);
}

// ---------------------------------------------------------------------------
// HandleReceivedMessage — inbound kLink packet from MCU
// ---------------------------------------------------------------------------

void IpxPort::HandleReceivedMessage(std::span<const std::uint8_t> body) {
    // Body layout (confirmed from Landmark/Captures/Devices.pcapng hex decode):
    //   PacketReceivedMessage (4) + PhastSimplePacket (5) + kBodyLinkExtra (5) + data.
    //
    // The 5-byte kBodyLinkExtra region sits between PhastSimplePacket and the function
    // payload (e.g. FunctionVersion).  Its exact semantic is unknown but it is present
    // in every kLink VERSION frame captured from the real Panja MCU.  Without skipping
    // it, fv->DeviceType reads as 0x01 for every device and fv->Subnet/Node are wrong.
    //
    // Device network address (subnet, node) comes from PacketReceivedMessage, NOT from
    // FunctionVersion.Subnet/Node (which are device-type-specific constants, not addrs).
    constexpr std::size_t kBodyLinkExtra = 5U;
    constexpr std::size_t kMinSize =
        sizeof(PacketReceivedMessage) + sizeof(PhastSimplePacket);
    if (body.size() < kMinSize) {
        return;
    }

    const auto* recv = reinterpret_cast<const PacketReceivedMessage*>(body.data());
    const std::uint8_t subnet = recv->Subnet;
    const std::uint8_t node   = recv->Node;

    // PhastSimplePacket immediately follows PacketReceivedMessage.
    const auto phast_data = body.subspan(sizeof(PacketReceivedMessage));
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(phast_data.data());

    if (phast->Flags & kPhastPacketFlagManagement) {
        if (phast->FunctionCode ==
                static_cast<std::uint8_t>(FunctionCodeManagement::kVersion)) {
            const std::size_t fv_offset =
                sizeof(PacketReceivedMessage) + sizeof(PhastSimplePacket) + kBodyLinkExtra;
            if (body.size() < fv_offset + sizeof(FunctionVersion)) {
                return;  // Packet too short to contain FunctionVersion.
            }
            const auto* fv = reinterpret_cast<const FunctionVersion*>(
                body.data() + fv_offset);

            // Register the device so subsequent events can resolve device_type.
            // Use subnet/node from PacketReceivedMessage — fv->Subnet and fv->Node
            // are device-type constants, not network addresses.
            registry_->RegisterDevice(fv->DeviceType, subnet, node);
            std::cerr << "[ipx_port] VERSION: type=" << static_cast<int>(fv->DeviceType)
                      << " s=" << static_cast<int>(subnet)
                      << " n=" << static_cast<int>(node) << "\n";

            // Tell the device to enter normal ready mode.  Per PanjaDriver,
            // this is sent unicast (SUBNET_NODE) after each VERSION announce.
            SendLinkStateNormalReady(subnet, node);

            // Update link state to NormalReady and record timestamp.
            const auto now = std::chrono::steady_clock::now();
            registry_->SetLinkState(DeviceKey{subnet, node},
                                    DeviceLinkState::kNormalReady, now);

            // Emit the announce message to Home Assistant.
            if (event_callback_) {
                Message ann;
                ann.type        = MessageType::kAnnounce;
                ann.device_type = fv->DeviceType;
                ann.subnet      = subnet;
                ann.node_id     = node;
                ann.link_state  = static_cast<uint8_t>(DeviceLinkState::kNormalReady);
                event_callback_(ann);
            }
        }
        // Other management packets are silently ignored.
        return;
    }

    if (!event_callback_) {
        return;
    }

    // Update last_event_at — any inbound application packet counts as activity.
    registry_->UpdateLastEventAt(DeviceKey{subnet, node},
                                 std::chrono::steady_clock::now());

    // Resolve device type from the registry using (subnet, node).
    const auto entry = registry_->Find(DeviceKey{subnet, node});
    const std::uint8_t device_type = entry.has_value()
        ? static_cast<std::uint8_t>(entry->type)
        : 0U;

    DispatchDeviceEvent(device_type,
                        static_cast<std::uint32_t>(node),
                        phast_data);
}

// ---------------------------------------------------------------------------
// SendCommand — forward a kCommand message from HA to the MCU
//
// Correct PHAST unicast wire format (per PanjaDriver::SendFunctionPacket):
//   PacketHeader(14) + PacketSendMessage(3) + PhastLinkPacket(3) + Node(1) +
//   PhastSimplePacket(5) + data
//
// Key fields (confirmed from docs/panja/mlc 1.md capture and Premise driver):
//   PhastLinkPacket.Type    = kSubnetNode   (0x01) — unicast with Node byte
//   PhastLinkPacket.Service = kRequestResponse (0x03)
//   PhastLinkPacket.Subnet  = msg.subnet    — actual device subnet
//   Node byte               = msg.node_id
//   PhastSimplePacket.Flags = 0             — application message (NOT management)
//   PhastSimplePacket.FunctionCode = msg.function  — direct device FC
//   Payload                 = msg.data      — device function struct bytes verbatim
// ---------------------------------------------------------------------------

void IpxPort::SendCommand(const Message& msg) {
    if (msg.type != MessageType::kCommand) {
        return;  // Only kCommand messages are forwarded to the MCU.
    }
    if (state_ != PortState::kInitialized) {
        return;  // Cannot send to MCU until the port is initialised.
    }

    const std::size_t data_len = msg.data.size();

    // Packet layout: PacketHeader + PacketSendMessage + PhastLinkPacket +
    //                Node(1) + PhastSimplePacket + data
    const std::size_t total =
        sizeof(PacketHeader) +
        sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) +
        1U +  // Node byte (required when Type=kSubnetNode)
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
    send->Priority = kDefaultPriority;
    // MessageLength counts from MessageLength byte through end of packet.
    send->MessageLength = static_cast<std::uint8_t>(
        (sizeof(PacketSendMessage) - 1U) +
        sizeof(PhastLinkPacket) + 1U +
        sizeof(PhastSimplePacket) + data_len);
    send->Domain = kPhastDomain;

    // ---- PhastLinkPacket ----
    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Type    = static_cast<std::uint8_t>(PhastLinkMessageType::kSubnetNode);
    link->Service = static_cast<std::uint8_t>(PhastLinkMessageService::kRequestResponse);
    link->Subnet  = msg.subnet;

    // ---- Node byte (follows PhastLinkPacket when Type=kSubnetNode) ----
    const std::size_t node_offset =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket);
    pkt[node_offset] = static_cast<std::uint8_t>(msg.node_id & 0xFFU);

    // ---- PhastSimplePacket ----
    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + node_offset + 1U);
    phast->Flags        = 0;  // Application message — NOT management
    phast->Length       = static_cast<std::uint8_t>(sizeof(PhastSimplePacket) + data_len);
    phast->PacketNumber = 0;
    phast->Priority     = kDefaultPriority;
    phast->FunctionCode = msg.function;  // Direct device function code

    // ---- Payload ----
    if (data_len > 0) {
        std::ranges::copy(msg.data,
                          pkt.begin() + static_cast<std::ptrdiff_t>(
                              node_offset + 1U + sizeof(PhastSimplePacket)));
    }

    socket_->Send(pkt);
}

// ---------------------------------------------------------------------------
// ResetDevice — unicast kNotLinked to one device to trigger re-announce
// ---------------------------------------------------------------------------

void IpxPort::ResetDevice(std::uint8_t subnet, std::uint8_t node) {
    if (state_ != PortState::kInitialized) {
        return;  // Cannot reset a device until the port is initialised.
    }

    // Mark the device as Degraded while we wait for the re-announce cycle.
    registry_->SetLinkState(DeviceKey{subnet, node},
                            DeviceLinkState::kDegraded,
                            std::chrono::steady_clock::now());

    auto pkt = BuildLinkStateNormalReady(subnet, node);
    // Overwrite the LinkState field to kNotLinked (== 0x00) so the device
    // drops its link and re-announces via FUNCTION_VERSION.
    constexpr std::size_t kLinkStateOffset =
        sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) + 1U +  // Node byte
        sizeof(PhastSimplePacket) +
        offsetof(FunctionLinkState, LinkState);
    if (kLinkStateOffset < pkt.size()) {
        pkt[kLinkStateOffset] = static_cast<std::uint8_t>(LinkState::kNotLinked);
    }
    socket_->Send(pkt);
}

} // namespace panja
