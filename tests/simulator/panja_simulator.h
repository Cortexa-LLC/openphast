#pragma once

// =============================================================================
// tests/simulator/panja_simulator.h
// Test-only Panja MCU simulator.
//
// PanjaSimulator runs in a background thread and listens on a loopback
// AF_PACKET socket (e.g. "lo").  It:
//   1. Broadcasts MCU_PRESENT on start-up.
//   2. Responds to CLIENT_PRESENT with MCU_PRESENT.
//   3. Announces each configured simulated device via SendMessage/Version.
//   4. Emits periodic device state-change events (RL8 GetState every ~5 s,
//      IMS KeyState every ~10 s, AS16 Settings every ~8 s).
//   5. Handles inbound SetState/SwitchChannel commands from the daemon.
//
// Intended for integration tests and the standalone panja-sim binary.
// The implementation is Linux-only (AF_PACKET sockets).  On non-Linux
// platforms IsAvailable() returns false and Start() throws std::runtime_error.
// =============================================================================

#include "panja/device_types.h"
#include "panja/packet.h"

#include <atomic>
#include <chrono>
#include <cstdint>
#include <span>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

// ---------------------------------------------------------------------------
// SimulatedDevice — one device entry for the simulator
// ---------------------------------------------------------------------------
struct SimulatedDevice {
    panja::PhastDeviceType type;       ///< Device class (RL8, IMS, AS16, …)
    std::uint8_t           subnet;     ///< Physical subnet address (1..255)
    std::uint8_t           node;       ///< Physical node address (1..255)
    std::uint8_t           wireType;   ///< kWireDeviceType byte (link->Subnet); 0 = auto-detect

    /// Convenience ctor for 3-field aggregate init used by existing tests.
    SimulatedDevice(panja::PhastDeviceType t,
                    std::uint8_t           sn,
                    std::uint8_t           nd,
                    std::uint8_t           wt = 0)
        : type(t), subnet(sn), node(nd), wireType(wt) {}
};

// ---------------------------------------------------------------------------
// SimDeviceState — per-device mutable state
// ---------------------------------------------------------------------------
struct SimDeviceState {
    // RL8 relay box state
    std::uint8_t relayMask = 0x00;   ///< Relay bitmask (bit N = relay N+1 on)

    // IMS keypad state
    std::uint8_t keyMask     = 0x00; ///< Pressed keys bitmask
    std::uint8_t ledLevel    = 0x00; ///< LED brightness
    std::uint8_t releaseMask = 0x00; ///< Released keys bitmask

    // AS16 audio switcher state
    std::uint8_t outputChannel  = 1;   ///< Output zone (1-indexed)
    std::uint8_t inputChannel   = 1;   ///< Left input source
    std::uint8_t inputChannelR  = 1;   ///< Right input source
    std::uint8_t volume         = 50;  ///< Volume 0..100
    std::uint8_t balance        = 50;  ///< Balance 0..100
    std::uint8_t channelVolL    = 50;  ///< Per-channel volume L
    std::uint8_t channelVolR    = 50;  ///< Per-channel volume R
    std::uint8_t bass           = 50;  ///< Bass 0..100
    std::uint8_t treble         = 50;  ///< Treble 0..100
    std::uint8_t loudness       = 0;   ///< Loudness on/off
    std::uint8_t muteL          = 0;   ///< Left mute
    std::uint8_t muteR          = 0;   ///< Right mute

    // MLC dimmer state
    std::uint8_t mlcLevel = 50;        ///< Brightness 0..100
};

// ---------------------------------------------------------------------------
// PanjaSimulator
// ---------------------------------------------------------------------------
class PanjaSimulator {
public:
    /// Returns true only on Linux (where AF_PACKET sockets are available).
    static bool IsAvailable() noexcept;

    /// @param iface  Network interface name, e.g. "lo".
    /// @param devices  Devices to announce and simulate.
    /// @throws std::runtime_error on non-Linux or if socket creation fails.
    PanjaSimulator(std::string iface, std::vector<SimulatedDevice> devices);
    ~PanjaSimulator();

    // Non-copyable, non-movable
    PanjaSimulator(const PanjaSimulator&)            = delete;
    PanjaSimulator& operator=(const PanjaSimulator&) = delete;

    /// Start the background thread (idempotent — only starts once).
    void Start();

    /// Stop the background thread and close the socket.
    void Stop() noexcept;

    // ---- Test-observation counters -----------------------------------------
    int McuPresentCount()     const noexcept;
    int McuPresentSentCount() const noexcept;  ///< Alias for McuPresentCount
    int ClientPresentCount()  const noexcept;
    int DeviceEventCount()    const noexcept; ///< Total events emitted

    // ---- Accessors ---------------------------------------------------------
    std::array<std::uint8_t, 6> Mac() const noexcept {
        std::array<std::uint8_t, 6> m{};
        for (std::size_t i = 0; i < 6U; ++i) m[i] = src_mac_[i];
        return m;
    }

    // ---- Build helpers (public for unit testing) ---------------------------
    /// Build a PHAST payload with the given PacketType wrapper and body.
    static std::vector<std::uint8_t> BuildPhastPayload(
        panja::PacketType              pkt_type,
        std::span<const std::uint8_t>  body);

    /// Map PhastDeviceType to the kWireDeviceType byte (link->Subnet field).
    static std::uint8_t WireTypeFor(panja::PhastDeviceType t) noexcept;

    // Import PacketType into scope for callers using BuildPhastPayload
    using PacketType = panja::PacketType;

private:
    std::string                    iface_;
    std::vector<SimulatedDevice>   devices_;
    std::vector<SimDeviceState>    states_;   ///< Per-device mutable state

    std::atomic<bool>   running_{false};
    std::thread         thread_;
    int                 fd_{-1};

    std::uint8_t        src_mac_[6]{0x02, 0x00, 0x00, 0x00, 0xde, 0xad};

    // ---- Test-observation counters ----
    std::atomic<int>    mcu_present_count_{0};
    std::atomic<int>    client_present_count_{0};
    std::atomic<int>    device_event_count_{0};

    // ---- Timer state ----
    using Clock     = std::chrono::steady_clock;
    using TimePoint = Clock::time_point;

    TimePoint           last_relay_at_{};    ///< Last RL8 GetState emit
    TimePoint           last_key_at_{};      ///< Last IMS KeyState emit
    TimePoint           last_audio_at_{};    ///< Last AS16 Settings emit
    TimePoint           last_mlc_at_{};      ///< Last MLC BasicStatus emit
    TimePoint           last_dms_at_{};      ///< Last DMS KeyState emit

    static constexpr std::chrono::seconds kRelayInterval{5};
    static constexpr std::chrono::seconds kKeyInterval{10};
    static constexpr std::chrono::seconds kAudioInterval{8};
    static constexpr std::chrono::seconds kMlcInterval{5};
    static constexpr std::chrono::seconds kDmsInterval{10};

    // ---- Private implementation ----
    void RunLoop();
    void SendMcuPresent();
    void AnnounceDevices();
    void EmitPeriodicEvents();
    void EmitRL8State(std::size_t devIdx);
    void EmitIMSKeyState(std::size_t devIdx);
    void EmitAS16Settings(std::size_t devIdx);
    void EmitMLCStatus(std::size_t devIdx);
    void EmitDMSKeyState(std::size_t devIdx);

    /// Handle an inbound SendMessage payload (SetState / SwitchChannel).
    void HandleInboundMessage(std::span<const std::uint8_t> body);

    /// Send a raw AF_PACKET frame carrying the given PHAST payload.
    void SendDeviceEvent(std::size_t             devIdx,
                         std::uint8_t            functionCode,
                         std::span<const std::uint8_t> data);
};

// Inline accessors
inline int PanjaSimulator::McuPresentCount()     const noexcept { return mcu_present_count_.load(std::memory_order_relaxed); }
inline int PanjaSimulator::McuPresentSentCount() const noexcept { return mcu_present_count_.load(std::memory_order_relaxed); }
inline int PanjaSimulator::ClientPresentCount()  const noexcept { return client_present_count_.load(std::memory_order_relaxed); }
inline int PanjaSimulator::DeviceEventCount()    const noexcept { return device_event_count_.load(std::memory_order_relaxed); }
