// =============================================================================
// tests/simulator/panja_simulator.cpp
// Test-only Panja MCU simulator implementation.
//
// Linux only — AF_PACKET sockets are not available on other platforms.
// On non-Linux builds this file provides the stub implementations of
// IsAvailable() → false and Start() → throw.
// =============================================================================

#include "simulator/panja_simulator.h"

#include "panja/ipx_socket.h"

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
/// EtherType used on the wire — must match kEthPIpx in ipx_socket.cpp.
static constexpr uint16_t kSimEthPIpx = 0x8137U;

// Use panja::kPanjaPort from constants.h (included via panja_simulator.h →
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

// ---------------------------------------------------------------------------
// SendRawFrame — transmit one IPX/Ethernet frame via IpxSocket::BuildFrame
// ---------------------------------------------------------------------------
/// Builds a proper Ethernet + IPX header frame (matching what panja-bridge
/// expects) and transmits it via sendto() on the given AF_PACKET fd.
static void SendRawFrame(int                          fd,
                         unsigned int                 ifindex,
                         const uint8_t                src[6],
                         const uint8_t                dst[6],
                         uint16_t                     /*ethertype — always kSimEthPIpx*/,
                         std::span<const uint8_t>     payload)
{
    // Build a proper IPX frame via IpxSocket::BuildFrame so the EtherType
    // (0x8137) and 30-byte IPX header match what panja-bridge expects.
    std::array<uint8_t, 6> src_arr, dst_arr;
    std::copy(src, src + 6, src_arr.begin());
    std::copy(dst, dst + 6, dst_arr.begin());

    // Use kPanjaPort as the IPX source and destination socket numbers.
    auto frame = panja::IpxSocket::BuildFrame(
        src_arr, panja::kPanjaPort,
        dst_arr, panja::kPanjaPort,
        payload);

    sockaddr_ll addr{};
    addr.sll_family   = AF_PACKET;
    addr.sll_protocol = htons(kSimEthPIpx);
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

    // Open socket for ETH_P_IPX (0x8137) — must match panja-bridge's EtherType.
    fd_ = ::socket(AF_PACKET, SOCK_RAW, htons(kSimEthPIpx));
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
        case PhastDeviceType::kRL6:        return kWireDeviceType::kRL6;
        case PhastDeviceType::kIMS:        return kWireDeviceType::kIMS;
        case PhastDeviceType::kAS16:       return kWireDeviceType::kAS16;
        case PhastDeviceType::kAS8:        return kWireDeviceType::kAS8;
        case PhastDeviceType::kMLCMedium: return kWireDeviceType::kMLC;
        case PhastDeviceType::kDMS:        return kWireDeviceType::kDMS;
        default:                          return 0;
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
    auto payload = BuildPhastPayload(PacketType::kMcuPresent, body_span);

    SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, kPanjaPort,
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
        send_msg.Domain        = kPhastDomain;

        PhastLinkPacket link_pkt{};
        link_pkt.Type    = 0;
        link_pkt.Service = static_cast<uint8_t>(PhastLinkMessageService::kUnacknowledged);
        link_pkt.Subnet  = dev.wireType;  // wire device-type routing key

        PhastSimplePacket simple_pkt{};
        simple_pkt.Flags        = kPhastPacketFlagManagement;
        simple_pkt.Priority     = 0;
        simple_pkt.PacketNumber = 0;
        simple_pkt.FunctionCode =
            static_cast<uint8_t>(FunctionCodeManagement::kVersion);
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

        auto payload = BuildPhastPayload(PacketType::kSendMessage,
                                         std::span<const uint8_t>(body));

        SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, kPanjaPort,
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

            // Parse via IpxSocket::ParseFrame so EtherType check (0x8137)
            // and IPX header skip (30 bytes) are handled correctly.
            auto parsed = panja::IpxSocket::ParseFrame(
                std::span<const uint8_t>(frame, static_cast<std::size_t>(n)));
            if (!parsed.has_value()) continue;

            // parsed->payload is the PHAST payload after the IPX header.
            if (parsed->payload.size() < sizeof(PacketHeader)) continue;

            const auto* hdr = reinterpret_cast<const PacketHeader*>(
                parsed->payload.data());
            auto pkt_type = static_cast<PacketType>(hdr->PacketType);

            std::span<const uint8_t> body(
                parsed->payload.data() + sizeof(PacketHeader),
                parsed->payload.size() - sizeof(PacketHeader));

            switch (pkt_type) {
                case PacketType::kClientPresent:
                    client_present_count_.fetch_add(1, std::memory_order_relaxed);
                    SendMcuPresent();
                    AnnounceDevices();
                    break;
                case PacketType::kSendMessage:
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
            if (devices_[i].wireType == kWireDeviceType::kRL8) {
                EmitRL8State(i);
            }
        }
    }

    if (now - last_key_at_ >= kKeyInterval) {
        last_key_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::kIMS) {
                EmitIMSKeyState(i);
            }
        }
    }

    if (now - last_audio_at_ >= kAudioInterval) {
        last_audio_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::kAS16) {
                EmitAS16Settings(i);
            }
        }
    }

    if (now - last_mlc_at_ >= kMlcInterval) {
        last_mlc_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::kMLC) {
                EmitMLCStatus(i);
            }
        }
    }

    if (now - last_dms_at_ >= kDmsInterval) {
        last_dms_at_ = now;
        for (std::size_t i = 0; i < devices_.size(); ++i) {
            if (devices_[i].wireType == kWireDeviceType::kDMS) {
                EmitDMSKeyState(i);
            }
        }
    }
}

// ---------------------------------------------------------------------------
// EmitRL8State — send a FunctionCodeRL::kGetState event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitRL8State(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionRlState rl{};
    rl.RelayState = st.relayMask;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&rl), sizeof(rl));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeRL::kGetState),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitIMSKeyState — send a FunctionCodeIMS::kKeyState event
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
                    static_cast<uint8_t>(FunctionCodeIMS::kKeyState),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitAS16Settings — send a FunctionCodeAS::kSettings event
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
                    static_cast<uint8_t>(FunctionCodeAS::kSettings),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitMLCStatus — send a FunctionCodeMLC::kBasicStatus event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitMLCStatus(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionMlcBasicStatus ms{};
    ms.Brightness     = st.mlcLevel;
    ms.ButtonState    = 0;
    ms.ButtonAttached = 0;
    ms.LEDLevel       = st.mlcLevel;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&ms), sizeof(ms));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeMLC::kBasicStatus),
                    data);
    device_event_count_.fetch_add(1, std::memory_order_relaxed);
}

// ---------------------------------------------------------------------------
// EmitDMSKeyState — send a FunctionCodeDMS::kKeyState event
// ---------------------------------------------------------------------------
void PanjaSimulator::EmitDMSKeyState(std::size_t devIdx) {
    const auto& st = states_[devIdx];
    FunctionImsKeyState ks{};
    ks.KeyMask     = st.keyMask;
    ks.LedLevel    = st.ledLevel;
    ks.ReleaseMask = st.releaseMask;

    std::span<const uint8_t> data(
        reinterpret_cast<const uint8_t*>(&ks), sizeof(ks));
    SendDeviceEvent(devIdx,
                    static_cast<uint8_t>(FunctionCodeDMS::kKeyState),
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
    send_msg.Domain   = kPhastDomain;
    send_msg.MessageLength = static_cast<uint8_t>(
        sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket) + data.size());

    // link->Subnet is the wire device-type routing key
    PhastLinkPacket link_pkt{};
    link_pkt.Type    = 0;
    link_pkt.Service = static_cast<uint8_t>(PhastLinkMessageService::kUnacknowledged);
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

    auto payload = BuildPhastPayload(PacketType::kSendMessage,
                                     std::span<const uint8_t>(body));

    SendRawFrame(fd_, ifindex, src_mac_, kBroadcastMac, kPanjaPort,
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

    if (wire_type == kWireDeviceType::kRL8) {
        if (fn == static_cast<uint8_t>(FunctionCodeRL::kSetState) &&
            data.size() >= sizeof(FunctionRlState)) {
            const auto* rl = reinterpret_cast<const FunctionRlState*>(data.data());
            st.relayMask = rl->RelayState;
            // Echo the new state back immediately
            EmitRL8State(idx);
        }
    } else if (wire_type == kWireDeviceType::kIMS) {
        // IMS typically receives key-LED commands; no standard inbound SetState
    } else if (wire_type == kWireDeviceType::kAS16) {
        if (fn == static_cast<uint8_t>(FunctionCodeAS::kSwitchChannel) &&
            data.size() >= sizeof(FunctionAsSwitchInput)) {
            const auto* si = reinterpret_cast<const FunctionAsSwitchInput*>(data.data());
            st.outputChannel = si->OutputChannel;
            st.inputChannel  = si->InputChannel;
            // Echo the new settings
            EmitAS16Settings(idx);
        }
    } else if (wire_type == kWireDeviceType::kMLC) {
        if (fn == static_cast<uint8_t>(FunctionCodeMLC::kGotoLevel) &&
            data.size() >= sizeof(FunctionMlcGotoLevel)) {
            const auto* gl = reinterpret_cast<const FunctionMlcGotoLevel*>(data.data());
            st.mlcLevel = gl->TargetLevel;
            // Echo the new brightness status back immediately
            EmitMLCStatus(idx);
        }
    }
}

#endif  // __linux__
