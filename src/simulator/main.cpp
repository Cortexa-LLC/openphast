// =============================================================================
// src/simulator/main.cpp
// panja-sim — standalone Panja MCU simulator binary.
//
// Usage:
//   panja-sim [--iface <iface>] [--devices <dev-list>] [--config <file>]
//
// <dev-list> is a comma-separated list of <type>:<subnet>:<node> triples, e.g.:
//   RL8:1:1,IMS:1:2,AS16:1:3
//
// <file> is a JSON file with the schema:
//   { "iface": "eth0", "devices": [ { "type": "RL8", "subnet": 1, "node": 1 }, ... ] }
//
// Supported device types (case-insensitive):
//   RL8, RL6, IMS, AS16, AS8, MLC, DMS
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
#include "simulator/sim_config.h"
#include "panja/device_types.h"

#include <algorithm>
#include <cctype>
#include <csignal>
#include <cstring>
#include <ctime>
#include <iostream>
#include <ranges>
#include <sstream>
#include <string>
#include <vector>

using namespace panja;

// ---------------------------------------------------------------------------
// Signal handling — graceful shutdown on SIGINT / SIGTERM
// ---------------------------------------------------------------------------
static volatile std::sig_atomic_t g_stop = 0;

static void OnSignal(int /*signum*/) noexcept { g_stop = 1; }

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
static std::string ToUpper(std::string s) {
    std::ranges::transform(s, s.begin(),
                           [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    return s;
}

/// Resolve a device type string to PhastDeviceType and wire type.
/// Returns false if the type is unknown.
static bool ResolveDeviceType(const std::string& type_str,
                               PhastDeviceType& dev_type,
                               uint8_t& wire_type) {
    const std::string upper = ToUpper(type_str);
    if (upper == "RL8") {
        dev_type  = PhastDeviceType::kRL6;  // RL8 uses RL6 PhastDeviceType
        wire_type = kWireDeviceType::kRL8;
    } else if (upper == "RL6") {
        dev_type  = PhastDeviceType::kRL6;
        wire_type = kWireDeviceType::kRL6;
    } else if (upper == "IMS") {
        dev_type  = PhastDeviceType::kIMS;
        wire_type = kWireDeviceType::kIMS;
    } else if (upper == "AS16") {
        dev_type  = PhastDeviceType::kAS16;
        wire_type = kWireDeviceType::kAS16;
    } else if (upper == "AS8") {
        dev_type  = PhastDeviceType::kAS8;
        wire_type = kWireDeviceType::kAS8;
    } else if (upper == "MLC") {
        dev_type  = PhastDeviceType::kMLCMedium;
        wire_type = kWireDeviceType::kMLC;
    } else if (upper == "DMS") {
        dev_type  = PhastDeviceType::kDMS;
        wire_type = kWireDeviceType::kDMS;
    } else {
        std::cerr << "panja-sim: unknown device type '" << type_str << "'\n";
        return false;
    }
    return true;
}

/// Parse subnet and node integers from their string representations.
/// Returns false if conversion fails or values are out of range [1, 255].
static bool ParseSubnetNode(const std::string& subnet_str,
                             const std::string& node_str,
                             int& subnet,
                             int& node) {
    try {
        subnet = std::stoi(subnet_str);
        node   = std::stoi(node_str);
    } catch (...) {
        return false;
    }
    return (subnet >= 1 && subnet <= 255 && node >= 1 && node <= 255);
}

/// Parse a single device token of the form "TYPE:SUBNET:NODE".
/// Returns false on parse error.
static bool ParseDevice(const std::string& token, SimulatedDevice& out) {
    std::istringstream ss(token);
    std::string type_str;
    std::string subnet_str;
    std::string node_str;

    if (!std::getline(ss, type_str, ':')) {
        return false;
    }
    if (!std::getline(ss, subnet_str, ':')) {
        return false;
    }
    if (!std::getline(ss, node_str, ':')) {
        return false;
    }

    int subnet = 0;
    int node   = 0;
    if (!ParseSubnetNode(subnet_str, node_str, subnet, node)) {
        return false;
    }

    PhastDeviceType dev_type  = PhastDeviceType::kIMS;
    uint8_t         wire_type = 0;
    if (!ResolveDeviceType(type_str, dev_type, wire_type)) {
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
        if (!token.empty()) {
            result.push_back(token);
        }
    }
    return result;
}

/// Print usage information to stdout.
static void PrintUsage() {
    std::cout <<
        "Usage: panja-sim [--iface <iface>] [--devices <dev-list>] [--config <file>]\n"
        "\n"
        "  --iface   <iface>   Network interface (default: lo)\n"
        "  --devices <list>    Comma-separated TYPE:SUBNET:NODE list\n"
        "                      Supported types: RL8, RL6, IMS, AS16, AS8, MLC, DMS\n"
        "                      Example: RL8:1:1,IMS:1:2,AS16:1:3\n"
        "  --config  <file>    JSON config file (alternative to --devices)\n"
        "                      Schema: {\"iface\":\"eth0\","
                                       "\"devices\":[{\"type\":\"RL8\",\"subnet\":1,\"node\":1}]}\n"
        "\n"
        "Emits periodic state events and responds to daemon commands.\n"
        "Requires CAP_NET_RAW (Linux only).\n";
}

/// Populate default demo devices when none are specified.
static void AddDefaultDevices(std::vector<SimulatedDevice>& devices) {
    devices.emplace_back(PhastDeviceType::kRL6,        1, 1, kWireDeviceType::kRL8);
    devices.emplace_back(PhastDeviceType::kIMS,        1, 2, kWireDeviceType::kIMS);
    devices.emplace_back(PhastDeviceType::kAS16,       1, 3, kWireDeviceType::kAS16);
    devices.emplace_back(PhastDeviceType::kDMS,        2, 1, kWireDeviceType::kDMS);
    devices.emplace_back(PhastDeviceType::kMLCMedium,  2, 2, kWireDeviceType::kMLC);
    devices.emplace_back(PhastDeviceType::kMLCMedium,  2, 3, kWireDeviceType::kMLC);
    devices.emplace_back(PhastDeviceType::kMLCMedium,  2, 4, kWireDeviceType::kMLC);
    devices.emplace_back(PhastDeviceType::kMLCMedium,  2, 5, kWireDeviceType::kMLC);
    std::cerr << "panja-sim: no --devices or --config specified; using defaults "
                 "(RL8:1:1, IMS:1:2, AS16:1:3, DMS:2:1, MLC:2:2-2:5)\n";
}

/// Parse command-line arguments.
/// Returns 0 on success, 1 on error, -1 if --help was shown.
static int ParseArgs(int argc, char* argv[],
                     std::string& iface_override,
                     std::string& devices_str,
                     std::string& config_path) {
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "--iface" || arg == "-i") && i + 1 < argc) {
            iface_override = argv[++i];
        } else if ((arg == "--devices" || arg == "-d") && i + 1 < argc) {
            devices_str = argv[++i];
        } else if ((arg == "--config" || arg == "-c") && i + 1 < argc) {
            config_path = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            PrintUsage();
            return -1;
        } else {
            std::cerr << "panja-sim: unknown option '" << arg << "'\n"
                      << "Try 'panja-sim --help' for usage.\n";
            return 1;
        }
    }
    if (!devices_str.empty() && !config_path.empty()) {
        std::cerr << "panja-sim: --devices and --config are mutually exclusive\n";
        return 1;
    }
    return 0;
}

/// Parse device list string into a vector of SimulatedDevice.
/// Returns false on any parse error.
static bool ParseDeviceList(const std::string& devices_str,
                             std::vector<SimulatedDevice>& devices) {
    for (const auto& token : SplitComma(devices_str)) {
        SimulatedDevice dev(PhastDeviceType::kIMS, 1, 1, 0);
        if (!ParseDevice(token, dev)) {
            std::cerr << "panja-sim: invalid device spec '" << token
                      << "' (expected TYPE:SUBNET:NODE)\n";
            return false;
        }
        devices.push_back(dev);
    }
    return !devices.empty();
}

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------
int main(int argc, char* argv[]) {
    std::string iface        = "lo";
    std::string iface_override;
    std::string devices_str;
    std::string config_path;
    std::vector<SimulatedDevice> devices;

    // ---- Parse arguments ----
    const int parse_result = ParseArgs(argc, argv, iface_override, devices_str, config_path);
    if (parse_result != 0) {
        return (parse_result < 0) ? 0 : parse_result;
    }

    // ---- Check availability ----
    if (!PanjaSimulator::IsAvailable()) {
        std::cerr << "panja-sim: not available on this platform "
                     "(Linux + CAP_NET_RAW required)\n";
        return 1;
    }

    // ---- Load device list ----
    // Precedence:
    //   1. --config sets iface from JSON (if present) and loads devices.
    //   2. --iface (CLI) always overrides the JSON iface value.
    //   3. --devices (CLI) replaces the device list from --config.
    //   4. If no devices were specified, use built-in defaults.
    if (!config_path.empty()) {
        if (!LoadSimConfigFile(config_path, iface, devices)) {
            return 1;
        }
    }
    if (!iface_override.empty()) {
        iface = iface_override;
    }
    if (!devices_str.empty()) {
        devices.clear();
        if (!ParseDeviceList(devices_str, devices)) {
            return 1;
        }
    }

    if (devices.empty()) {
        AddDefaultDevices(devices);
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
