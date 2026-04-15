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
//
// Intended for integration tests only.  The test must have CAP_NET_RAW
// (typically: run as root) to open AF_PACKET sockets.  Tests should call
// IsAvailable() and GTEST_SKIP() if the simulator cannot be opened.
//
// Thread safety: Start()/Stop() are not re-entrant; call them from a single
// test thread.  The simulator thread only writes to internal state behind a
// mutex; the public API only reads after Stop().
//
// Linux only — AF_PACKET is a Linux-specific API.
// =============================================================================

#include <array>
#include <atomic>
#include <cstdint>
#include <span>
#include <string>
#include <thread>
#include <vector>

#include "panja/device_types.h"
#include "panja/packet.h"

namespace panja::test {

// ---------------------------------------------------------------------------
// SimulatedDevice — one logical PHAST device attached to the simulated MCU
// ---------------------------------------------------------------------------

struct SimulatedDevice {
    PhastDeviceType type;        ///< Device class (e.g. PhastDeviceType::MSP).
    std::uint8_t    subnet{1};   ///< PHAST subnet (non-zero).
    std::uint8_t    node{1};     ///< PHAST node within the subnet.
};

// ---------------------------------------------------------------------------
// PanjaSimulator
// ---------------------------------------------------------------------------

class PanjaSimulator {
public:
    // -----------------------------------------------------------------------
    // Construction / destruction
    // -----------------------------------------------------------------------

    /// Create a simulator that will open AF_PACKET on @p iface (e.g. "lo").
    ///
    /// @param iface      Network interface name.
    /// @param devices    Devices this MCU should announce.
    explicit PanjaSimulator(std::string iface, std::vector<SimulatedDevice> devices);

    ~PanjaSimulator();

    // Non-copyable, non-movable (owns a running thread + socket).
    PanjaSimulator(const PanjaSimulator&)            = delete;
    PanjaSimulator& operator=(const PanjaSimulator&) = delete;
    PanjaSimulator(PanjaSimulator&&)                 = delete;
    PanjaSimulator& operator=(PanjaSimulator&&)      = delete;

    // -----------------------------------------------------------------------
    // Privilege check
    // -----------------------------------------------------------------------

    /// Return true if this process has the privilege required to open an
    /// AF_PACKET socket (i.e. it is running as root or has CAP_NET_RAW).
    /// Always returns false on non-Linux platforms.
    static bool IsAvailable() noexcept;

    // -----------------------------------------------------------------------
    // Lifecycle
    // -----------------------------------------------------------------------

    /// Open the socket and start the simulator background thread.
    ///
    /// @throws std::runtime_error  if the socket cannot be opened, or on
    ///                             non-Linux platforms.
    void Start();

    /// Signal the background thread to stop and join it.
    /// Safe to call even if Start() was never called.
    void Stop() noexcept;

    // -----------------------------------------------------------------------
    // Accessors (safe to call after Start(), before Stop())
    // -----------------------------------------------------------------------

    /// The MAC address the simulator uses as its source address.
    [[nodiscard]] std::array<uint8_t, 6> Mac() const noexcept { return src_mac_; }

    /// Number of CLIENT_PRESENT packets received since Start().
    [[nodiscard]] int ClientPresentCount() const noexcept {
        return client_present_count_.load(std::memory_order_relaxed);
    }

    /// Number of MCU_PRESENT packets sent since Start().
    [[nodiscard]] int McuPresentSentCount() const noexcept {
        return mcu_present_sent_count_.load(std::memory_order_relaxed);
    }

private:
    // -----------------------------------------------------------------------
    // Internal helpers (Linux-only implementations)
    // -----------------------------------------------------------------------

#if defined(__linux__)
    void RunLoop();
    void SendMcuPresent();
    void AnnounceDevices();
    static std::vector<uint8_t> BuildPhastPayload(
        PacketType               pkt_type,
        std::span<const uint8_t> body);
#endif

    // -----------------------------------------------------------------------
    // Configuration
    // -----------------------------------------------------------------------
    std::string                  iface_;
    std::vector<SimulatedDevice> devices_;

    // Stable MAC / socket numbers used for the simulated MCU.
    // "PANJA" — locally-administered unicast MAC.
    std::array<uint8_t, 6> src_mac_{0x02, 0x50, 0x41, 0x4e, 0x4a, 0x41};

    // Destination IPX port for all MCU communication.
    static constexpr uint16_t kSimSocket = 0x1111;  // PANJA_PORT

    // -----------------------------------------------------------------------
    // Runtime state (populated by Start())
    // -----------------------------------------------------------------------
    int             fd_{-1};       ///< Raw AF_PACKET socket fd (Linux only).
    std::thread     thread_;
    std::atomic<bool> running_{false};

    // Statistics (updated by simulator thread, read by test thread after Stop).
    std::atomic<int> client_present_count_{0};
    std::atomic<int> mcu_present_sent_count_{0};
};

}  // namespace panja::test
