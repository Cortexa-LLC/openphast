// =============================================================================
// src/simulator/main.cpp
// panja-sim — standalone Panja MCU simulator binary.
//
// Usage:
//   panja-sim [--iface <iface>] [--devices <dev-list>]
//
// <dev-list> is a comma-separated list of <type>:<subnet>:<node> triples, e.g.:
//   RL8:1:1,IMS:1:2,AS16:1:3
//
// Supported device types (case-insensitive):
//   RL8, IMS, AS16
//
// The simulator broadcasts MCU_PRESENT, announces devices, and then emits
// periodic state-change events:
//   RL8  GetState  every ~5 s
//   IMS  KeyState  every ~10 s
//   AS16 Settings  every ~8 s
//
// It also handles inbound SetState (RL8) and SwitchChannel (AS16) commands
// from the daemon, updating internal state and echoing an event back.
//
// Only available on Linux (requires CAP_NET_RAW for AF_PACKET sockets).
// On non-Linux systems the binary prints an error and exits with code 1.
// =============================================================================

#include "simulator/panja_simulator.h"
#include "panja/device_types.h"

#include <algorithm>
#include <cctype>
#include <csignal>
#include <cstring>
#include <ctime>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace panja;

// ---------------------------------------------------------------------------
// Signal handling — graceful shutdown on SIGINT / SIGTERM
// ---------------------------------------------------------------------------
static volatile std::sig_atomic_t g_stop = 0;

static void OnSignal(int) noexcept { g_stop = 1; }

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
static std::string ToUpper(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(),
                   [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    return s;
}

/// Parse a single device token of the form "TYPE:SUBNET:NODE".
/// Returns false on parse error.
static bool ParseDevice(const std::string& token, SimulatedDevice& out) {
    std::istringstream ss(token);
    std::string type_str;
    std::string subnet_str;
    std::string node_str;

    if (!std::getline(ss, type_str,  ':')) return false;
    if (!std::getline(ss, subnet_str, ':')) return false;
    if (!std::getline(ss, node_str,   ':')) return false;

    int subnet = 0;
    int node   = 0;
    try {
        subnet = std::stoi(subnet_str);
        node   = std::stoi(node_str);
    } catch (...) {
        return false;
    }
    if (subnet < 1 || subnet > 255 || node < 1 || node > 255) return false;

    std::string upper = ToUpper(type_str);

    PhastDeviceType dev_type;
    uint8_t         wire_type = 0;

    if (upper == "RL8") {
        dev_type  = PhastDeviceType::RL6;  // RL8 uses RL6 PhastDeviceType
        wire_type = kWireDeviceType::RL8;
    } else if (upper == "RL6") {
        dev_type  = PhastDeviceType::RL6;
        wire_type = kWireDeviceType::RL6;
    } else if (upper == "IMS") {
        dev_type  = PhastDeviceType::IMS;
        wire_type = kWireDeviceType::IMS;
    } else if (upper == "AS16") {
        dev_type  = PhastDeviceType::AS16;
        wire_type = kWireDeviceType::AS16;
    } else if (upper == "AS8") {
        dev_type  = PhastDeviceType::AS8;
        wire_type = kWireDeviceType::AS8;
    } else {
        std::cerr << "panja-sim: unknown device type '" << type_str << "'\n";
        return false;
    }

    out = SimulatedDevice(dev_type,
                          static_cast<uint8_t>(subnet),
                          static_cast<uint8_t>(node),
                          wire_type);
    return true;
}

/// Split a comma-separated device list into tokens.
static std::vector<std::string> SplitComma(const std::string& s) {
    std::vector<std::string> result;
    std::istringstream ss(s);
    std::string token;
    while (std::getline(ss, token, ',')) {
        if (!token.empty()) result.push_back(token);
    }
    return result;
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------
int main(int argc, char* argv[]) {
    std::string              iface   = "lo";
    std::string              devices_str;
    std::vector<SimulatedDevice> devices;

    // ---- Parse arguments ----
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "--iface" || arg == "-i") && i + 1 < argc) {
            iface = argv[++i];
        } else if ((arg == "--devices" || arg == "-d") && i + 1 < argc) {
            devices_str = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            std::cout <<
                "Usage: panja-sim [--iface <iface>] [--devices <dev-list>]\n"
                "\n"
                "  --iface  <iface>    Network interface (default: lo)\n"
                "  --devices <list>    Comma-separated TYPE:SUBNET:NODE list\n"
                "                     Supported types: RL8, RL6, IMS, AS16, AS8\n"
                "                     Example: RL8:1:1,IMS:1:2,AS16:1:3\n"
                "\n"
                "Emits periodic state events and responds to daemon commands.\n"
                "Requires CAP_NET_RAW (Linux only).\n";
            return 0;
        } else {
            std::cerr << "panja-sim: unknown option '" << arg << "'\n"
                      << "Try 'panja-sim --help' for usage.\n";
            return 1;
        }
    }

    // ---- Check availability ----
    if (!PanjaSimulator::IsAvailable()) {
        std::cerr << "panja-sim: not available on this platform "
                     "(Linux + CAP_NET_RAW required)\n";
        return 1;
    }

    // ---- Parse device list ----
    if (!devices_str.empty()) {
        for (const auto& token : SplitComma(devices_str)) {
            SimulatedDevice dev(PhastDeviceType::IMS, 1, 1, 0);
            if (!ParseDevice(token, dev)) {
                std::cerr << "panja-sim: invalid device spec '" << token << "'\n"
                          << "Expected TYPE:SUBNET:NODE, e.g. RL8:1:1\n";
                return 1;
            }
            devices.push_back(dev);
        }
    }

    if (devices.empty()) {
        // Default demo devices if none specified
        devices.emplace_back(PhastDeviceType::RL6,  1, 1, kWireDeviceType::RL8);
        devices.emplace_back(PhastDeviceType::IMS,  1, 2, kWireDeviceType::IMS);
        devices.emplace_back(PhastDeviceType::AS16, 1, 3, kWireDeviceType::AS16);
        std::cerr << "panja-sim: no --devices specified; using defaults "
                     "(RL8:1:1, IMS:1:2, AS16:1:3)\n";
    }

    // ---- Install signal handlers ----
    std::signal(SIGINT,  OnSignal);
    std::signal(SIGTERM, OnSignal);

    // ---- Start simulator ----
    std::cout << "panja-sim: starting on interface '" << iface << "' with "
              << devices.size() << " device(s)\n";
    for (const auto& d : devices) {
        std::cout << "  subnet=" << static_cast<int>(d.subnet)
                  << " node="   << static_cast<int>(d.node)
                  << " wire="   << static_cast<int>(d.wireType) << '\n';
    }

    PanjaSimulator sim(std::move(iface), std::move(devices));
    try {
        sim.Start();
    } catch (const std::exception& ex) {
        std::cerr << "panja-sim: failed to start: " << ex.what() << '\n';
        return 1;
    }

    std::cout << "panja-sim: running. Press Ctrl-C to stop.\n";

    // ---- Wait for stop signal ----
    while (!g_stop) {
        struct timespec ts{0, 100'000'000L};  // 100 ms
        nanosleep(&ts, nullptr);
    }

    std::cout << "\npanja-sim: stopping...\n";
    sim.Stop();
    std::cout << "panja-sim: stopped. Events emitted: "
              << sim.DeviceEventCount() << '\n';
    return 0;
}
