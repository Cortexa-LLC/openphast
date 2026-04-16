// =============================================================================
// tests/simulator/panja_simulator.cpp
// Test-only Panja MCU simulator implementation.
//
// Linux only — AF_PACKET sockets are not available on other platforms.
// On non-Linux builds this file provides the stub implementations of
// IsAvailable() → false and Start() → throw.
// =============================================================================

#include "simulator/panja_simulator.h"

#include "panja/constants.h"

#include <cstring>
#include <stdexcept>

using namespace panja;

// =============================================================================
// Non-Linux stub implementations
// =============================================================================
#ifndef __linux__

bool PanjaSimulator::IsAvailable() noexcept { return false; }

PanjaSimulator::PanjaSimulator(std::string iface,
                               std::vector<SimulatedDevice> devices)
    : iface_(std::move(iface)), devices_(std::move(devices)) {}

PanjaSimulator::~PanjaSimulator() = default;

void PanjaSimulator::Start() {
    throw std::runtime_error("PanjaSimulator requires Linux (AF_PACKET)");
}

void PanjaSimulator::Stop() noexcept {}

// static
std::vector<uint8_t> PanjaSimulator::BuildPhastPayload(
    PacketType, std::span<const uint8_t>) {
    return {};
}

// static
uint8_t PanjaSimulator::WireTypeFor(PhastDeviceType) noexcept {
    return 0;
}

#else  // __linux__

// =============================================================================
// Linux implementation
// =============================================================================

#include <arpa/inet.h>
#include <linux/if_packet.h>
#include <net/ethernet.h>
#include <net/if.h>
#include <netinet/ether.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>

#include <array>
#include <cstddef>
#include <span>
#include <thread>

// ---------------------------------------------------------------------------
// Wire constants (must match IpxSocket / PanjaBridge expectations)
// ---------------------------------------------------------------------------
// Use panja::PANJA_PORT from constants.h (included via panja_simulator.h →
// device_types.h → indirectly, or directly via the include above).
// Do NOT redefine here — causes ambiguity with 'using namespace panja'.
static constexpr uint8_t  kBroadcastMac[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

// ---------------------------------------------------------------------------
// Little-endian / big-endian helpers
// ---------------------------------------------------------------------------
static inline void WriteU16BE(uint8_t* buf, uint16_t val) {
    buf[0] = static_cast<uint8_t>((val >> 8) & 0xff);
    buf[1] = static_cast<uint8_t>( val       & 0xff);
}
static inline uint16_t ReadU16BE(const uint8_t* buf) {
    return static_cast<uint16_t>((static_cast<uint16_t>(buf[0]) << 8) | buf[1]);
}

// ---------------------------------------------------------------------------
// SendRawFrame — transmit one Ethernet frame
// ---------------------------------------------------------------------------
static void SendRawFrame(int                          fd,
                         unsigned int                 ifindex,
                         const uint8_t                src[6],
                         const uint8_t                dst[6],
                         uint16_t                     ethertype,
                         std::span<const uint8_t>     payload)
{
    std::vector<uint8_t> frame;
    frame.reserve(14 + payload.size());

    // Ethernet header
    for (int i = 0; i < 6; ++i) frame.push_back(dst[i]);
    for (int i = 0; i < 6; ++i) frame.push_back(src[i]);
    frame.push_back(static_cast<uint8_t>(ethertype >> 8));
    frame.push_back(static_cast<uint8_t>(ethertype & 0xff));

    for (auto b : payload) frame.push_back(b);

    sockaddr_ll addr{};
    addr.sll_family   = AF_PACKET;
    addr.sll_protocol = htons(ethertype);
    addr.sll_ifindex  = static_cast<int>(ifindex);
    addr.sll_halen    = 6;
    std::memcpy(addr.sll_addr, dst, 6);

    ::sendto(fd, frame.data(), frame.size(), 0,
             reinterpret_cast<sockaddr*>(&addr),
             sizeof(addr));
}

// =============================================================================
// PanjaSimulator public API
// =============================================================================

// static
bool PanjaSimulator::IsAvailable() noexcept { return true; }

PanjaSimulator::PanjaSimulator(std::string iface,
                               std::vector<SimulatedDevice> devices)
    : iface_(std::move(iface))
    , devices_(std::move(devices))
{
    // Auto-derive wireType for any device that didn't supply it
    for (auto& d : devices_) {
        if (d.wireType == 0) {
            d.wireType = WireTypeFor(d.type);
        }
    }
    states_.resize(devices_.size());
    // Set distinct default outputChannel per AS16 device
    for (std::size_t i = 0; i < devices_.size(); ++i) {
        states_[i].outputChannel = static_cast<uint8_t>(i + 1);
    }
}

PanjaSimulator::~PanjaSimulator() { Stop(); }

void PanjaSimulator::Start() {
    if (running_.exchange(true)) return;  // Already started

    fd_ = ::socket(AF_PACKET, SOCK_RAW, htons(PANJA_PORT));
    if (fd_ < 0) {
        running_.store(false);
        throw std::runtime_error("PanjaSimulator: socket() failed");
    }

    // Initialise timers so first emit happens after the first interval
    auto now = Clock::now();
    last_relay_at_ = now;
    last_key_at_   = now;
    last_audio_at_ = now;

    thread_ = std::thread([this] {
        SendMcuPresent();
        AnnounceDevices();
        RunLoop();
    });
}

void PanjaSimulator::Stop() noexcept {
    running_.store(false, std::memory_order_release);
    if (thread_.joinable()) {
        thread_.join();
    }
    if (fd_ >= 0) {
        ::close(fd_);
        fd_ = -1;
    }
}

// =============================================================================
// Private helpers (Linux)
// =============================================================================

// ---------------------------------------------------------------------------
// WireTypeFor — map PhastDeviceType to kWireDeviceType byte
// ---------------------------------------------------------------------------
// static
uint8_t PanjaSimulator::WireTypeFor(PhastDeviceType type) noexcept {
    switch (type) {
        case PhastDeviceType::RL6:  return kWireDeviceType::RL6;
        case PhastDeviceType::IMS:  return kWireDeviceType::IMS;
        case PhastDeviceType::AS16: return kWireDeviceType::AS16;
        case PhastDeviceType::AS8:  return kWireDeviceType::AS8;
        default:                    return 0;
    }
}

// ---------------------------------------------------------------------------
// BuildPhastPayload
// ---------------------------------------------------------------------------
// static
std::vector<uint8_t> PanjaSimulator::BuildPhastPayload(
    PacketType               pkt_type,
    std::span<const uint8_t> body)
{
    std::vector<uint8_t> payload(sizeof(PacketHeader) + body.size(), 0U);

    PacketHeader hdr{};
    WriteU16BE(reinterpret_cast<uint8_t*>(&hdr.Length),
                static_cast<uint16_t>(sizeof(PacketHeader) + body.size()));
    hdr.PacketType = static_cast<uint8_t>(pkt_type);
    std::memcpy(payload.data(), &hdr, sizeof(hdr));
    if (!body.empty()) {
        std::memcpy(payload.data() + sizeof(hdr), body.data(), body.size());
    }
    return payload;
}

// ---------------------------------------------------------------------------
// SendMcuPresent
// ---------------------------------------------------------------------------
void PanjaSimulator::SendMcuPresent() {
    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) return;

    PacketMcuPresent pres{};
    std::span<const uint8_t> body_span(
        reinterpret_cast<const uint8_t*>(&pres), sizeof(pres));
    auto payload = BuildPhastPayload(PacketType::McuPresent, body_span);

    SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, PANJA_PORT,
                 std::span<const uint8_t>(payload));
    mcu_present_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// AnnounceDevices — send a Version message for every configured device
// ---------------------------------------------------------------------------
void PanjaSimulator::AnnounceDevices() {
    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) return;

    for (const auto& dev : devices_) {
        // Body: PacketSendMessage + PhastLinkPacket + PhastSimplePacket + FunctionVersion
        PacketSendMessage send_msg{};
        send_msg.Priority      = 0;
        send_msg.Domain        = PHAST_DOMAIN;

        PhastLinkPacket link_pkt{};
        link_pkt.Type    = 0;
        link_pkt.Service = static_cast<uint8_t>(PhastLinkMessageService::Unacknowledged);
        link_pkt.Subnet  = dev.wireType;  // wire device-type routing key

        PhastSimplePacket simple_pkt{};
        simple_pkt.Flags        = 0;
        simple_pkt.Priority     = 0;
        simple_pkt.PacketNumber = 0;
        simple_pkt.FunctionCode =
            static_cast<uint8_t>(FunctionCodeManagement::Version);
        simple_pkt.Length =
            static_cast<uint8_t>(sizeof(PhastSimplePacket) + sizeof(FunctionVersion));

        FunctionVersion ver{};
        ver.DeviceType  = static_cast<uint8_t>(dev.type);
        ver.Subnet      = dev.subnet;
        ver.Node        = dev.node;

        send_msg.MessageLength = static_cast<uint8_t>(
            sizeof(PhastLinkPacket) +
            sizeof(PhastSimplePacket) +
            sizeof(FunctionVersion));

        std::vector<uint8_t> body(sizeof(send_msg) + sizeof(link_pkt) +
                                   sizeof(simple_pkt) + sizeof(ver), 0U);
        std::size_t off = 0;
        std::memcpy(body.data() + off, &send_msg,   sizeof(send_msg));   off += sizeof(send_msg);
        std::memcpy(body.data() + off, &link_pkt,   sizeof(link_pkt));   off += sizeof(link_pkt);
        std::memcpy(body.data() + off, &simple_pkt, sizeof(simple_pkt)); off += sizeof(simple_pkt);
        std::memcpy(body.data() + off, &ver,        sizeof(ver));

        auto payload = BuildPhastPayload(PacketType::SendMessage,
                                         std::span<const uint8_t>(body));

        SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, PANJA_PORT,
                     std::span<const uint8_t>(payload));
    }
}

// ---------------------------------------------------------------------------
// RunLoop — select() loop: receive frames + drive periodic event emission
// ---------------------------------------------------------------------------
void PanjaSimulator::RunLoop() {
    constexpr int kPollMs = 100; // poll every 100 ms

    while (running_.load(std::memory_order_acquire)) {
        fd_set rfds;
        FD_ZERO(&rfds);
        FD_SET(fd_, &rfds);

        timeval tv{0, kPollMs * 1000};  // 100 ms timeout
        int ret = ::select(fd_ + 1, &rfds, nullptr, nullptr, &tv);

        if (ret > 0 && FD_ISSET(fd_, &rfds)) {
            uint8_t frame[2048];
            ssize_t n = ::recv(fd_, frame, sizeof(frame), 0);
            if (n < 14) continue;  // too short for Ethernet header

            // Skip our own frames (src MAC matches src_mac_)
            if (std::memcmp(frame + 6, src_mac_, 6) == 0) continue;

            // Validate ethertype
            uint16_t etype = ReadU16BE(frame + 12);
            if (etype != PANJA_PORT) continue;

            // The PHAST payload follows the Ethernet header (14 bytes)
            ssize_t payload_len = n - 14;
            if (payload_len < static_cast<ssize_t>(sizeof(PacketHeader))) continue;

            const auto* hdr = reinterpret_cast<const PacketHeader*>(frame + 14);
            auto pkt_type = static_cast<PacketType>(hdr->PacketType);

            std::span<const uint8_t> body(
                frame + 14 + sizeof(PacketHeader),
                static_cast<std::size_t>(payload_len) - sizeof(PacketHeader));

            switch (pkt_type) {
                case PacketType::ClientPresent:
                    client_present_count_.fetch_add(1, std::memory_order_relaxed);
                    SendMcuPresent();
                    AnnounceDevices();
                    break;
                case PacketType::SendMessage:
                    HandleInboundMessage(body);
                    break;
                default:
                    break;
            }
        }

        // Drive periodic event emission
        EmitPeriodicEvents();
    }
}

// ---------------------------------------------------------------------------
// EmitPeriodicEvents — check timers and emit events as needed
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitPeriodicEvents() {
    auto now = Clock::now();

    if (now - last_relay_at_ >= kRelayInterval) {
        last_relay_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::RL8) {
                EmitRL8State(i);
            }
        }
    }

    if (now - last_key_at_ >= kKeyInterval) {
        last_key_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::IMS) {
                EmitIMSKeyState(i);
            }
        }
    }

    if (now - last_audio_at_ >= kAudioInterval) {
        last_audio_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::AS16) {
                EmitAS16Settings(i);
            }
        }
    }
}

// ---------------------------------------------------------------------------
// EmitRL8State — send a FunctionCodeRL::GetState event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitRL8State(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionRlState rl{};
    rl.RelayState = st.relayMask;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&rl), sizeof(rl));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeRL::GetState),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitIMSKeyState — send a FunctionCodeIMS::KeyState event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitIMSKeyState(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionImsKeyState ks{};
    ks.KeyMask     = st.keyMask;
    ks.LedLevel    = st.ledLevel;
    ks.ReleaseMask = st.releaseMask;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&ks), sizeof(ks));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeIMS::KeyState),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitAS16Settings — send a FunctionCodeAS::Settings event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitAS16Settings(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionAsSettings s{};
    s.OutputChannel    = st.outputChannel;
    s.InputChannel[0]  = st.inputChannel;
    s.InputChannel[1]  = st.inputChannelR;
    s.Volume           = st.volume;
    s.Balance          = st.balance;
    s.ChannelVolume[0] = st.channelVolL;
    s.ChannelVolume[1] = st.channelVolR;
    s.Bass             = st.bass;
    s.Treble           = st.treble;
    s.Loudness         = st.loudness;
    s.Mute[0]          = st.muteL;
    s.Mute[1]          = st.muteR;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&s), sizeof(s));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeAS::Settings),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// SendDeviceEvent — transmit one device event frame
// Body layout: PacketSendMessage + PhastLinkPacket + PhastSimplePacket + data
// ---------------------------------------------------------------------------
void PanjaSimulator::SendDeviceEvent(std::size_t                  devIdx,
                                      uint8_t                       functionCode,
                                      std::span<const uint8_t>      data)
{
    unsigned int ifindex = ::if_nametoindex(iface_.c_str());
    if (ifindex == 0) return;

    const auto& dev = devices_[devIdx];

    PacketSendMessage send_msg{};
    send_msg.Priority = 0;
    send_msg.Domain   = PHAST_DOMAIN;
    send_msg.MessageLength = static_cast<uint8_t>(
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) + data.size());

    // link->Subnet is the wire device-type routing key
    PhastLinkPacket link_pkt{};
    link_pkt.Type    = 0;
    link_pkt.Service = static_cast<uint8_t>(PhastLinkMessageService::Unacknowledged);
    link_pkt.Subnet  = dev.wireType;  // wire device-type routing key

    PhastSimplePacket simple_pkt{};
    simple_pkt.Flags        = 0;
    simple_pkt.Priority     = 0;
    simple_pkt.PacketNumber = 0;
    simple_pkt.FunctionCode = functionCode;
    simple_pkt.Length       = static_cast<uint8_t>(sizeof(PhastSimplePacket) + data.size());

    std::vector<uint8_t> body(
        sizeof(send_msg) + sizeof(link_pkt) + sizeof(simple_pkt) + data.size(), 0U);
    std::size_t off = 0;
    std::memcpy(body.data() + off, &send_msg,   sizeof(send_msg));   off += sizeof(send_msg);
    std::memcpy(body.data() + off, &link_pkt,   sizeof(link_pkt));   off += sizeof(link_pkt);
    std::memcpy(body.data() + off, &simple_pkt, sizeof(simple_pkt)); off += sizeof(simple_pkt);
    std::memcpy(body.data() + off, data.data(), data.size());

    auto payload = BuildPhastPayload(PacketType::SendMessage,
                                     std::span<const uint8_t>(body));

    SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, PANJA_PORT,
                 std::span<const uint8_t>(payload));
}

// ---------------------------------------------------------------------------
// HandleInboundMessage — parse SetState / SwitchChannel and update state
// ---------------------------------------------------------------------------
void PanjaSimulator::HandleInboundMessage(std::span<const uint8_t> body) {
    // body = PacketSendMessage (3) + PhastLinkPacket (3) + PhastSimplePacket (5) + data
    constexpr std::size_t kMinSize =
        sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket) +
        sizeof(PhastSimplePacket);
    if (body.size() < kMinSize) return;

    const auto* link = reinterpret_cast<const PhastLinkPacket*>(
        body.data() + sizeof(PacketSendMessage));
    const auto* phast = reinterpret_cast<const PhastSimplePacket*>(
        body.data() + sizeof(PacketSendMessage) + sizeof(PhastLinkPacket));

    const uint8_t wire_type  = link->Subnet;  // wire device-type routing key
    const uint8_t fn         = phast->FunctionCode;
    auto          data       = body.subspan(kMinSize);

    // Find the first device matching this wire_type
    std::size_t idx = SIZE_MAX;
    for (std::size_t i = 0; i < devices_.size(); ++i) {
        if (devices_[i].wireType == wire_type) { idx = i; break; }
    }
    if (idx == SIZE_MAX) return;

    auto& st = states_[idx];

    if (wire_type == kWireDeviceType::RL8) {
        if (fn == static_cast<uint8_t>(FunctionCodeRL::SetState) &&
            data.size() >= sizeof(FunctionRlState)) {
            const auto* rl = reinterpret_cast<const FunctionRlState*>(data.data());
            st.relayMask = rl->RelayState;
            // Echo the new state back immediately
            EmitRL8State(idx);
        }
    } else if (wire_type == kWireDeviceType::IMS) {
        // IMS typically receives key-LED commands; no standard inbound SetState
    } else if (wire_type == kWireDeviceType::AS16) {
        if (fn == static_cast<uint8_t>(FunctionCodeAS::SwitchChannel) &&
            data.size() >= sizeof(FunctionAsSwitchInput)) {
            const auto* si = reinterpret_cast<const FunctionAsSwitchInput*>(data.data());
            st.outputChannel = si->OutputChannel;
            st.inputChannel  = si->InputChannel;
            // Echo the new settings
            EmitAS16Settings(idx);
        }
    }
}

#endif  // __linux__
