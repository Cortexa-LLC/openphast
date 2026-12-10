// =============================================================================
// src/simulator/sim_config.cpp
// JSON config-file loader for panja-sim.
// See sim_config.h for the public interface.
// =============================================================================

#include "simulator/sim_config.h"
#include "panja/device_types.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iostream>
#include <ranges>
#include <string>

using nlohmann::json;
using panja::PhastDeviceType;

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

static std::string ToUpperInternal(std::string s) {
    std::ranges::transform(s, s.begin(),
                           [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    return s;
}

/// Resolve a device type string to PhastDeviceType and wire type.
/// Returns false if the type is unrecognised.
bool ResolveSimDeviceType(const std::string& type_str,
                          PhastDeviceType& dev_type,
                          uint8_t& wire_type) {
    const std::string upper = ToUpperInternal(type_str);
    if (upper == "RL8") {
        dev_type  = PhastDeviceType::kRL6;  // RL8 uses RL6 PhastDeviceType
        wire_type = panja::kWireDeviceType::kRL8;
    } else if (upper == "RL6") {
        dev_type  = PhastDeviceType::kRL6;
        wire_type = panja::kWireDeviceType::kRL6;
    } else if (upper == "IN7") {
        // No PhastDeviceType exists for the IN7; kIN5 is the nearest input
        // module and only names the registry class.  The announced wire byte
        // is kIN7, which is what the component matches on to create covers.
        dev_type  = PhastDeviceType::kIN5;
        wire_type = panja::kWireDeviceType::kIN7;
    } else if (upper == "IMS") {
        dev_type  = PhastDeviceType::kIMS;
        wire_type = panja::kWireDeviceType::kIMS;
    } else if (upper == "AS16") {
        dev_type  = PhastDeviceType::kAS16;
        wire_type = panja::kWireDeviceType::kAS16;
    } else if (upper == "AS8") {
        dev_type  = PhastDeviceType::kAS8;
        wire_type = panja::kWireDeviceType::kAS8;
    } else if (upper == "MLC") {
        dev_type  = PhastDeviceType::kMLCMedium;
        wire_type = panja::kWireDeviceType::kMLC;
    } else if (upper == "DMS") {
        dev_type  = PhastDeviceType::kDMS;
        wire_type = panja::kWireDeviceType::kDMS;
    } else if (upper == "SB1") {
        dev_type  = PhastDeviceType::kSB1;
        wire_type = panja::kWireDeviceType::kSB1;
    } else if (upper == "SB2") {
        dev_type  = PhastDeviceType::kSB2;
        wire_type = panja::kWireDeviceType::kSB2;
    } else {
        std::cerr << "panja-sim: unknown device type '" << type_str << "'\n";
        return false;
    }
    return true;
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

bool LoadSimConfigFile(const std::string& path,
                       std::string& iface_out,
                       std::vector<SimulatedDevice>& devices) {
    std::ifstream file(path);
    if (!file.is_open()) {
        std::cerr << "panja-sim: cannot open config file '" << path << "'\n";
        return false;
    }

    json root;
    try {
        file >> root;
    } catch (const json::parse_error& ex) {
        std::cerr << "panja-sim: JSON parse error in '" << path << "': "
                  << ex.what() << '\n';
        return false;
    }

    // Optional iface override from JSON (CLI --iface takes precedence).
    if (root.contains("iface") && root["iface"].is_string()) {
        const std::string json_iface = root["iface"].get<std::string>();
        if (!json_iface.empty()) {
            iface_out = json_iface;
        }
    }

    if (!root.contains("devices") || !root["devices"].is_array()) {
        std::cerr << "panja-sim: config file '" << path
                  << "' must contain a top-level \"devices\" array\n";
        return false;
    }

    const json& devs = root["devices"];
    for (std::size_t i = 0; i < devs.size(); ++i) {
        const json& entry = devs[i];

        if (!entry.contains("type") || !entry["type"].is_string()) {
            std::cerr << "panja-sim: devices[" << i
                      << "] missing string field \"type\"\n";
            return false;
        }
        if (!entry.contains("subnet") || !entry["subnet"].is_number_integer()) {
            std::cerr << "panja-sim: devices[" << i
                      << "] missing integer field \"subnet\"\n";
            return false;
        }
        if (!entry.contains("node") || !entry["node"].is_number_integer()) {
            std::cerr << "panja-sim: devices[" << i
                      << "] missing integer field \"node\"\n";
            return false;
        }

        const std::string type_str = entry["type"].get<std::string>();
        const int subnet_int       = entry["subnet"].get<int>();
        const int node_int         = entry["node"].get<int>();

        if (subnet_int < 1 || subnet_int > 255 || node_int < 1 || node_int > 255) {
            std::cerr << "panja-sim: devices[" << i
                      << "] subnet/node out of range [1, 255]\n";
            return false;
        }

        PhastDeviceType dev_type  = PhastDeviceType::kIMS;
        uint8_t         wire_type = 0;
        if (!ResolveSimDeviceType(type_str, dev_type, wire_type)) {
            return false;
        }

        devices.emplace_back(dev_type,
                             static_cast<uint8_t>(subnet_int),
                             static_cast<uint8_t>(node_int),
                             wire_type);
    }

    std::cerr << "panja-sim: loaded " << devices.size()
              << " device(s) from '" << path << "'\n";
    return true;
}
