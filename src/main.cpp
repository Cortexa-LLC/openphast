// =============================================================================
// main.cpp — panja-bridge daemon entry point.
//
// Usage:
//   panja-bridge [--promisc] <interface> <host-mac> [<tcp-addr> [<tcp-port>]]
//
// Example:
//   panja-bridge eth0 AA:BB:CC:DD:EE:FF 127.0.0.1 4196
//
// Arguments:
//   --promisc   Enable promiscuous mode (captures all frames, not just ours)
//   interface   Ethernet interface name (e.g. eth0)
//   host-mac    Local MAC address in AA:BB:CC:DD:EE:FF format
//   tcp-addr    (optional) Address to bind the TCP server (default: 127.0.0.1)
//   tcp-port    (optional) TCP port to listen on (default: 4196)
// =============================================================================

#include "panja/panja_bridge.h"
#include "panja/version.hpp"

#include <csignal>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>

// ---------------------------------------------------------------------------
// Global stop flag — set by the signal handler.
// ---------------------------------------------------------------------------

namespace {
// Namespace-scope state is unavoidable here: a POSIX signal handler takes no
// user argument, so the object it must reach cannot be passed in. Suppressed
// at project level (sonar-project.properties, entry e7) rather than inline.
panja::PanjaBridge* g_bridge = nullptr;
} // namespace

static void signal_handler(int /*signum*/) noexcept {
    if (g_bridge) {
        g_bridge->Stop();
    }
}

// ---------------------------------------------------------------------------
// Parse "AA:BB:CC:DD:EE:FF" → 6-byte array.
// Returns false on parse failure.
// ---------------------------------------------------------------------------

static bool ParseMac(const char* str, std::array<std::uint8_t, 6>& out) {
    // Expect exactly 17 characters: XX:XX:XX:XX:XX:XX
    if (std::strlen(str) != 17) {
        return false;
    }
    for (int i = 0; i < 6; ++i) {
        const char* p = str + i * 3;
        char* end = nullptr;
        const unsigned long val = std::strtoul(p, &end, 16);
        if (end != p + 2 || val > 0xFF) {
            return false;
        }
        if (i < 5 && *(p + 2) != ':') {
            return false;
        }
        out[static_cast<std::size_t>(i)] = static_cast<std::uint8_t>(val);
    }
    return true;
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------

int main(int argc, char* argv[]) {
    // Consume optional --promisc flag before positional arguments.
    int arg = 1;
    panja::BridgeConfig config;

    if (arg < argc && std::strcmp(argv[arg], "--promisc") == 0) {
        config.promisc = true;
        ++arg;
    }

    // Require at least <interface> and <host-mac>.
    if (argc - arg < 2) {
        std::cerr << "panja-bridge v" << panja::version() << "\n"
                  << "Usage: " << argv[0]
                  << " [--promisc] <interface> <host-mac> [<tcp-addr> [<tcp-port>]]\n"
                  << "Example: " << argv[0]
                  << " eth0 AA:BB:CC:DD:EE:FF 127.0.0.1 4196\n";
        return EXIT_FAILURE;
    }

    config.iface = argv[arg++];

    if (!ParseMac(argv[arg], config.host_mac)) {
        std::cerr << "panja-bridge: invalid MAC address: " << argv[arg] << "\n";
        return EXIT_FAILURE;
    }
    ++arg;

    if (arg < argc) {
        config.tcp_addr = argv[arg++];
    }

    if (arg < argc) {
        char* end = nullptr;
        const unsigned long port = std::strtoul(argv[arg], &end, 10);
        if (*end != '\0' || port == 0 || port > 65535) {
            std::cerr << "panja-bridge: invalid TCP port: " << argv[arg] << "\n";
            return EXIT_FAILURE;
        }
        config.tcp_port = static_cast<std::uint16_t>(port);
        ++arg;
    }

    std::cerr << "panja-bridge v" << panja::version()
              << " starting on " << config.iface
              << " TCP " << config.tcp_addr << ":" << config.tcp_port
              << (config.promisc ? " [promisc]" : "") << "\n";

    try {
        panja::PanjaBridge bridge{config};
        g_bridge = &bridge;

        // Install signal handlers for graceful shutdown.
        std::signal(SIGINT,  signal_handler);
        std::signal(SIGTERM, signal_handler);

        bridge.Run();

        g_bridge = nullptr;
        std::cerr << "panja-bridge: shutdown complete.\n";
        return EXIT_SUCCESS;
    } catch (const std::exception& ex) {
        g_bridge = nullptr;
        std::cerr << "panja-bridge: fatal error: " << ex.what() << "\n";
        return EXIT_FAILURE;
    } catch (...) {
        g_bridge = nullptr;
        std::cerr << "panja-bridge: unknown fatal error\n";
        return EXIT_FAILURE;
    }
}
