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

    case PortState::Linking: {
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

    // Debug: log every inbound packet with OriginAddress and hex dump.
    std::cerr << "[ipx_port] RX size=" << payload.size()
              << " PacketType=0x" << std::hex << std::setw(2) << std::setfill('0')
              << static_cast<int>(hdr->PacketType)
              << " origin=" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[0])
              << ":" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[1])
              << ":" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[2])
              << ":" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[3])
              << ":" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[4])
              << ":" << std::setw(2) << static_cast<int>(hdr->OriginAddress.id[5])
              << std::dec << " state=" << static_cast<int>(state_) << "\n";
    // Hex dump entire payload for diagnosis.
    std::cerr << "[ipx_port] HEX:";
    for (std::size_t i = 0; i < payload.size(); ++i) {
        std::cerr << " " << std::hex << std::setw(2) << std::setfill('0')
                  << static_cast<int>(payload[i]);
    }
    std::cerr << std::dec << "\n";

    // If the MCU sends kMcuAck while we are still in Broadcasting state it means
    // the MCU is already active on the network (e.g., connected to Landmark).
    // Synthesise MCU presence: extract MAC from OriginAddress, enter Linking state,
    // and send LINK_RESET.  The next kMcuAck (either a specific response to our
    // LINK_RESET or the MCU's periodic heartbeat) will cause HandleAckMessage to
    // send NOT_LINKED and transition to Initialized.
    if (ptype == PacketType::kMcuAck && state_ == PortState::Broadcasting) {
        // Only act when the packet is from an external source (not our own MAC).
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
            std::cerr << "[ipx_port] MCU detected via kMcuAck in Broadcasting → "
                         "Linking; sending LINK_RESET\n";
            state_ = PortState::Linking;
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
        std::cerr << "[ipx_port] MCU_PRESENT body too small: " << body.size()
                  << " < " << sizeof(PacketMcuPresent) << "\n";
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
    state_ = PortState::Linking;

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

    if (state_ == PortState::Linking) {
        // kLinkReset was ACK'd — broadcast FUNCTION_LINK_STATE{kNotLinked}
        // to all devices.  This triggers every device on the MCU to send a
        // FUNCTION_VERSION announcement so we can populate the registry.
        SendLinkStateNotLinked();
        last_not_linked_at_    = std::chrono::steady_clock::now();
        linking_burst_remaining_ = kLinkingBurstCount - 1;  // Already sent one.
        std::cerr << "[ipx_port] NOT_LINKED sent → Initialized, burst=" << linking_burst_remaining_ << "\n";
        state_ = PortState::Initialized;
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
    send->MessageLength = static_cast<std::uint8_t>(msg_body);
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
    phast->Length       = static_cast<std::uint8_t>(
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
    send->MessageLength = static_cast<std::uint8_t>(msg_body);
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
    if (device_type == kWireDeviceType::kMLC) {
        return ExtractMlcPayload(fn, payload, out);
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

            // Tell the device to enter normal ready mode.  Per PanjaDriver,
            // this is sent unicast (SUBNET_NODE) after each VERSION announce.
            SendLinkStateNormalReady(subnet, node);

            // Emit the announce message to Home Assistant.
            if (event_callback_) {
                Message ann;
                ann.type        = MessageType::kAnnounce;
                ann.device_type = fv->DeviceType;
                ann.subnet      = subnet;
                ann.node_id     = node;
                event_callback_(ann);
            }
        }
        // Other management packets are silently ignored.
        return;
    }

    if (!event_callback_) {
        return;
    }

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
