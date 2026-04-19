#pragma once

// =============================================================================
// src/simulator/sim_config.h
// JSON config-file loader for panja-sim.
//
// Provides LoadSimConfigFile() which parses a JSON file of the form:
//
//   {
//     "iface":   "eth0",              // optional
//     "devices": [
//       { "type": "RL8",  "subnet": 1, "node": 1 },
//       { "type": "IMS",  "subnet": 1, "node": 2 },
//       ...
//     ]
//   }
//
// On success the function appends SimulatedDevice entries to 'devices' and
// optionally writes a non-empty "iface" value into 'iface_out'.
// Returns false on any I/O or parse error (messages are written to stderr).
// =============================================================================

#include "simulator/panja_simulator.h"

#include <string>
#include <vector>

/// Load devices (and optionally iface) from a JSON config file.
///
/// @param path       Path to the JSON file.
/// @param iface_out  Receives the "iface" field value if present and non-empty.
///                   Left unchanged if the field is absent or empty.
/// @param devices    Parsed devices are appended to this vector.
/// @return           true on success; false on I/O or JSON parse error.
bool LoadSimConfigFile(const std::string& path,
                       std::string& iface_out,
                       std::vector<SimulatedDevice>& devices);
