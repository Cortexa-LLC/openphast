#pragma once

// =============================================================================
// panja/device_registry.h
// Registry of discovered PHAST devices indexed by (subnet, node).
//
// DeviceRegistry is populated when an MCU responds to CLIENT_PRESENT and
// reports the devices it has seen.  It is also updated when
// PACKETTYPE_DEVICE_OFFLINE packets arrive.
// =============================================================================

#include "panja/device_types.h"

#include <cstdint>
#include <optional>
#include <unordered_map>
#include <vector>

namespace panja {

// ---------------------------------------------------------------------------
// DeviceEntry — one discovered PHAST device
// ---------------------------------------------------------------------------

/// Uniquely identifies a device on the PHAST bus.
struct DeviceKey {
    std::uint8_t subnet{};
    std::uint8_t node{};

    bool operator==(const DeviceKey&) const noexcept = default;
};

/// A discovered PHAST device and its metadata.
struct DeviceEntry {
    DeviceKey       key{};
    PhastDeviceType type{PhastDeviceType::INVALID};
    bool            online{true};
};

} // namespace panja

// ---------------------------------------------------------------------------
// std::hash specialisation for DeviceKey (must be in ::std)
// ---------------------------------------------------------------------------
namespace std {
template <>
struct hash<panja::DeviceKey> {
    std::size_t operator()(const panja::DeviceKey& k) const noexcept {
        // Combine subnet and node into a single size_t.
        return std::hash<std::uint16_t>{}(
            static_cast<std::uint16_t>(k.subnet) << 8 | k.node);
    }
};
} // namespace std

namespace panja {

// ---------------------------------------------------------------------------
// DeviceRegistry
// ---------------------------------------------------------------------------

/// Stores and retrieves PHAST device entries by (subnet, node) key.
///
/// Thread-safety: NOT thread-safe.  All calls must be made from the same
/// thread (the IpxBridge event loop).
class DeviceRegistry {
public:
    DeviceRegistry() = default;

    /// Insert or update a device entry.
    /// If an entry for the same key already exists it is replaced.
    void upsert(DeviceEntry entry);

    /// Mark a device as offline.  Does nothing if the device is unknown.
    void markOffline(DeviceKey key);

    /// Retrieve a device entry by key.
    /// @return std::nullopt if the key is not found.
    std::optional<DeviceEntry> find(DeviceKey key) const;

    /// Return all known device entries (online and offline).
    std::vector<DeviceEntry> all() const;

    /// Return the number of entries (online and offline) in the registry.
    std::size_t size() const noexcept;

    /// Remove all entries.
    void clear();

private:
    std::unordered_map<DeviceKey, DeviceEntry> entries_;
};

} // namespace panja
