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
#include "panja/device_types.h"

#include <cstdint>
#include <string>
#include <vector>

/// Resolve a device-type string ("RL8", "in7", ...) to its registry class and
/// its announced wire byte.  Case-insensitive.  Returns false and writes to
/// stderr if the type is unknown.
///
/// Exported because panja-sim accepts a topology from two places -- a JSON
/// config file and the --devices command line -- and both must understand the
/// same type names.  They used to hold separate copies of this mapping, which
/// drifted: the command line silently did not accept SB1 or SB2.
bool ResolveSimDeviceType(const std::string& type_str,
                          panja::PhastDeviceType& dev_type,
                          std::uint8_t& wire_type);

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
