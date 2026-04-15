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
#include <stdexcept>

namespace panja {

// ---------------------------------------------------------------------------
// Construction
// ---------------------------------------------------------------------------

IpxPort::IpxPort(std::array<std::uint8_t, 6> hostMac,
                 ISocket&                    socket,
                 DeviceRegistry&             registry)
    : hostMac_{hostMac}, socket_{socket}, registry_{registry} {}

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
        lastBroadcastAt_ = now;
        break;

    case PortState::Broadcasting: {
        auto elapsed = std::chrono::duration_cast<Ms>(now - lastBroadcastAt_).count();
        if (elapsed >= kBroadcastIntervalMs) {
            SendClientPresent();
            lastBroadcastAt_ = now;
        }
        break;
    }

    case PortState::Initialized: {
        // --- ACK timeout handling ---
        if (ackPending_.has_value()) {
            auto elapsed =
                std::chrono::duration_cast<Ms>(now - ackPending_->sentAt).count();
            if (elapsed >= kAckTimeoutMs) {
                if (ackPending_->retriesLeft > 0) {
                    --ackPending_->retriesLeft;
                    socket_.Send(ackPending_->payload);
                    ackPending_->sentAt = now;
                } else {
                    // All retries exhausted.
                    ++timeoutCount_;
                    ackPending_.reset();
                }
            }
        }

        // --- Heartbeat ---
        auto hbElapsed =
            std::chrono::duration_cast<Ms>(now - lastHeartbeatAt_).count();
        if (hbElapsed >= kHeartbeatIntervalMs) {
            SendHeartbeat();
            lastHeartbeatAt_ = now;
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

    const std::size_t bodyOffset = sizeof(PacketHeader);
    const auto body = payload.subspan(bodyOffset);

    switch (ptype) {
    case PacketType::McuPresent:
        HandleMcuPresent(body);
        break;
    case PacketType::DeviceOffline:
        HandleDeviceOffline(body);
        break;
    case PacketType::AckMessage:
        HandleAckMessage(body);
        break;
    case PacketType::SendMessage:
        HandleSendMessage(body);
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
    std::copy(mcu->McuAddress.id,
              mcu->McuAddress.id + 6,
              mcuAddress_.begin());
    // Port in packet is network byte order (big-endian).
    mcuPort_ = static_cast<std::uint16_t>(
        (static_cast<std::uint16_t>(mcu->Port >> 8) & 0x00ff) |
        (static_cast<std::uint16_t>(mcu->Port << 8) & 0xff00));

    // Transition to Initialized state.
    state_ = PortState::Initialized;

    // Send MCU_ACK reply.
    SendMcuAck();

    // Start the heartbeat clock from now (no immediate send).
    lastHeartbeatAt_ = std::chrono::steady_clock::now();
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
    registry_.MarkOffline({offline->Subnet, offline->Node});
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
    // Simpler approach: clear ackPending_ on any inbound ACK_MESSAGE.
    // The protocol only allows one outstanding ACK at a time in the original
    // driver, so any ACK clears the pending slot.
    (void)body;
    ackPending_.reset();
    timeoutCount_ = 0;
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

    std::copy(hostMac_.begin(), hostMac_.end(), hdr->OriginAddress.id);

    hdr->SequenceNumber    = 0;  // CLIENT_PRESENT never uses sequence numbers.
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::ClientPresent);

    return pkt;
}

std::vector<std::uint8_t> IpxPort::BuildMcuAck(
    const std::array<std::uint8_t, 6>& mcuAddr,
    std::uint16_t                      mcuPort) const
{
    const std::size_t total = sizeof(PacketHeader) + sizeof(PacketMcuAck);
    std::vector<std::uint8_t> pkt(total, 0);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));  // htons

    std::copy(hostMac_.begin(), hostMac_.end(), hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::McuAck);

    auto* ack = reinterpret_cast<PacketMcuAck*>(pkt.data() + sizeof(PacketHeader));
    std::copy(mcuAddr.begin(), mcuAddr.end(), ack->McuAddress.id);
    // Store port in network byte order.
    ack->Port = static_cast<ushort_t>((mcuPort >> 8) | (mcuPort << 8));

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

    std::copy(hostMac_.begin(), hostMac_.end(), hdr->OriginAddress.id);
    const std::uint16_t seq = nextSeq_;  // Read only — does NOT advance.
    hdr->SequenceNumber    = static_cast<ushort_t>((seq >> 8) | (seq << 8));
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::SendMessage);

    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    send->Priority      = DEFAULT_PRIORITY;
    send->MessageLength = static_cast<std::uint8_t>(sizeof(PhastSimplePacket));
    send->Domain        = PHAST_DOMAIN;

    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    phast->Flags        = PHAST_PACKET_FLAG_MANAGEMENT;
    phast->Length       = static_cast<std::uint8_t>(sizeof(PhastSimplePacket));
    phast->PacketNumber = 0;
    phast->Priority     = DEFAULT_PRIORITY;
    phast->FunctionCode = 0x02;  // FUNCTION_CODE_NETWORK_HEARTBEAT

    return pkt;
}

// ---------------------------------------------------------------------------
// Private send helpers
// ---------------------------------------------------------------------------

void IpxPort::SendClientPresent() {
    auto pkt = BuildClientPresent();
    socket_.Send(pkt);
}

void IpxPort::SendMcuAck() {
    auto pkt = BuildMcuAck(mcuAddress_, mcuPort_);
    socket_.Send(pkt);
}

void IpxPort::SendHeartbeat() {
    auto pkt = BuildHeartbeat();
    SendWithAck(std::move(pkt));
}

void IpxPort::SendWithAck(std::vector<std::uint8_t> payload) {
    if (ackPending_.has_value()) {
        // Already have an outstanding send — overwrite (shouldn't happen in
        // normal flow but safer to handle).
        ackPending_.reset();
    }

    AckPending pending;
    pending.sequenceNumber = NextSequence();
    pending.payload        = payload;
    pending.retriesLeft    = kMaxRetries - 1;  // Already sending once.
    pending.sentAt         = std::chrono::steady_clock::now();

    socket_.Send(payload);
    ackPending_ = std::move(pending);
}

std::uint16_t IpxPort::NextSequence() {
    std::uint16_t seq = nextSeq_++;
    if (nextSeq_ == 0) {
        nextSeq_ = 1;  // Skip zero; sequence numbers are always non-zero.
    }
    return seq;
}

// ---------------------------------------------------------------------------
// handleSendMessage — inbound device event from MCU
// ---------------------------------------------------------------------------

void IpxPort::HandleSendMessage(std::span<const std::uint8_t> body) {
    if (!eventCallback_) {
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

    // Build a base message; DispatchDeviceEvent may refine and fire it.
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = link->Subnet;   // Subnet used as device-type routing key.
    msg.node_id     = 0;              // Node not yet parsed (Type-dependent).
    msg.function    = phast->FunctionCode;

    // Any bytes after the fixed headers are payload data.
    const std::size_t dataOffset = kMinSize;
    const auto phastData = body.subspan(sizeof(PacketSendMessage) +
                                        sizeof(PhastLinkPacket));
    if (body.size() > dataOffset) {
        const auto dataSpan = body.subspan(dataOffset);
        msg.data.assign(dataSpan.begin(), dataSpan.end());
    }

    DispatchDeviceEvent(msg.device_type, phastData);
}

// ---------------------------------------------------------------------------
// DispatchDeviceEvent — validate per-device packet and fire the callback.
//
// phastData spans: PhastSimplePacket (5 bytes) + optional payload.
// ---------------------------------------------------------------------------

void IpxPort::DispatchDeviceEvent(std::uint8_t                      device_type,
                                  std::span<const std::uint8_t>     phastData) {
    if (phastData.size() < sizeof(PhastSimplePacket)) {
        return;
    }

    const auto* phast =
        reinterpret_cast<const PhastSimplePacket*>(phastData.data());
    const std::uint8_t fn = phast->FunctionCode;
    const auto payload = phastData.subspan(sizeof(PhastSimplePacket));

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = device_type;
    msg.node_id     = 0;
    msg.function    = fn;

    // -----------------------------------------------------------------------
    // RL8 / RL6 relay box
    // -----------------------------------------------------------------------
    if (device_type == kWireDeviceType::RL8 ||
        device_type == kWireDeviceType::RL6) {
        if (fn == static_cast<std::uint8_t>(FunctionCodeRL::GetState)) {
            // Relay state packet: at least one byte for the bitmask.
            if (payload.size() < sizeof(FunctionRlState)) {
                return;
            }
            msg.data.assign(payload.begin(),
                            payload.begin() + sizeof(FunctionRlState));
            eventCallback_(msg);
            return;
        }
        // Fall through: unrecognised fn on a known device fires raw event.
    }

    // -----------------------------------------------------------------------
    // IMS / DMS keypad — button press event
    // -----------------------------------------------------------------------
    else if (device_type == kWireDeviceType::IMS ||
             device_type == kWireDeviceType::DMS) {
        if (fn == static_cast<std::uint8_t>(FunctionCodeIMS::KeyState)) {
            // Key-state event: at least the IMS key-state payload.
            if (payload.size() < sizeof(FunctionImsKeyState)) {
                return;
            }
            msg.data.assign(payload.begin(),
                            payload.begin() + sizeof(FunctionImsKeyState));
            eventCallback_(msg);
            return;
        }
        // Fall through: unrecognised fn on a known device fires raw event.
    }

    // -----------------------------------------------------------------------
    // AS16 / AS8 audio switcher — settings (source change event)
    // -----------------------------------------------------------------------
    else if (device_type == kWireDeviceType::AS16 ||
             device_type == kWireDeviceType::AS8) {
        if (fn == static_cast<std::uint8_t>(FunctionCodeAS::Settings)) {
            // Settings packet: at least the per-zone settings struct.
            if (payload.size() < sizeof(FunctionAsSettings)) {
                return;
            }
            msg.data.assign(payload.begin(),
                            payload.begin() + sizeof(FunctionAsSettings));
            eventCallback_(msg);
            return;
        }
        // Fall through: unrecognised fn on a known device fires raw event.
    }

    // Unknown device type or known device type with unrecognised function —
    // pass through the raw event so higher layers can observe all packets.
    msg.data.assign(payload.begin(), payload.end());
    eventCallback_(msg);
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

    // Packet layout:
    //   PacketHeader (12) + PacketSendMessage (3) + PhastLinkPacket (3) +
    //   PhastSimplePacket (5) + data
    const std::size_t dataLen = msg.data.size();
    const std::size_t total =
        sizeof(PacketHeader) +
        sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) +
        sizeof(PhastSimplePacket) +
        dataLen;

    std::vector<std::uint8_t> pkt(total, 0);

    // ---- PacketHeader ----
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    const auto len16 = static_cast<std::uint16_t>(total);
    hdr->Length = static_cast<ushort_t>((len16 >> 8) | (len16 << 8)); // htons
    std::copy(hostMac_.begin(), hostMac_.end(), hdr->OriginAddress.id);
    hdr->SequenceNumber    = 0;
    hdr->AckSequenceNumber = 0;
    hdr->unknown           = 0;
    hdr->PacketType        = static_cast<std::uint8_t>(PacketType::SendMessage);

    // ---- PacketSendMessage ----
    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    send->Priority      = DEFAULT_PRIORITY;
    send->MessageLength = static_cast<std::uint8_t>(
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) + dataLen);
    send->Domain = PHAST_DOMAIN;

    // ---- PhastLinkPacket — subnet = device_type routing key ----
    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Type    = 0;                // Subnet/Node addressing.
    link->Service = static_cast<std::uint8_t>(
        PhastLinkMessageService::Unacknowledged);
    link->Subnet  = msg.device_type;

    // ---- PhastSimplePacket ----
    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) +
        sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));
    phast->Flags        = PHAST_PACKET_FLAG_MANAGEMENT;
    phast->Length       = static_cast<std::uint8_t>(
        sizeof(PhastSimplePacket) + dataLen);
    phast->PacketNumber = 0;
    phast->Priority     = DEFAULT_PRIORITY;
    phast->FunctionCode = msg.function;

    // ---- Payload ----
    if (dataLen > 0) {
        std::copy(msg.data.begin(), msg.data.end(),
                  pkt.begin() +
                      static_cast<std::ptrdiff_t>(
                          sizeof(PacketHeader) +
                          sizeof(PacketSendMessage) +
                          sizeof(PhastLinkPacket) +
                          sizeof(PhastSimplePacket)));
    }

    socket_.Send(pkt);
}
} // namespace panja
