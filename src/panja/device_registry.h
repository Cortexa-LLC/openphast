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
    PhastDeviceType type{PhastDeviceType::kInvalid};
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
    void Upsert(DeviceEntry entry);

    /// Mark a device as offline.  Does nothing if the device is unknown.
    void MarkOffline(DeviceKey key);

    /// Retrieve a device entry by key.
    /// @return std::nullopt if the key is not found.
    std::optional<DeviceEntry> Find(DeviceKey key) const;

    /// Return all known device entries (online and offline).
    std::vector<DeviceEntry> All() const;

    /// Return the number of entries (online and offline) in the registry.
    std::size_t Size() const noexcept;

    /// Remove all entries.
    void Clear();

    // -----------------------------------------------------------------------
    // Version-packet announcement support
    // -----------------------------------------------------------------------

    /// Register a device discovered via a SendMessage/Version packet.
    /// Stores the mapping (device_type, subnet) → node_id so that
    /// subsequent non-Version SendMessage events can resolve their node_id.
    /// Also calls Upsert() to ensure the device is in the main registry.
    void RegisterDevice(std::uint8_t device_type, std::uint8_t subnet,
                        std::uint8_t node_id);

    /// Look up the node_id for a device identified by (device_type, subnet).
    /// @return the node_id, or std::nullopt if not yet registered.
    std::optional<std::uint8_t> LookupNode(std::uint8_t device_type,
                                           std::uint8_t subnet) const;

    /// Look up the node_id for a device identified by subnet alone.
    /// Returns the node_id of the first device registered on @p subnet, or
    /// std::nullopt if none.  Useful for non-Version SendMessage events where
    /// only the routing subnet is known.
    std::optional<std::uint8_t> LookupNodeBySubnet(std::uint8_t subnet) const;

private:
    std::unordered_map<DeviceKey, DeviceEntry> entries_;

    // Secondary index: (device_type, subnet) → node_id, populated by
    // RegisterDevice() from Version packets.
    struct DeviceTypeSubnetKey {
        // NOLINTBEGIN(misc-non-private-member-variables-in-classes)
        std::uint8_t device_type{};
        std::uint8_t subnet{};
        // NOLINTEND(misc-non-private-member-variables-in-classes)
        bool operator==(const DeviceTypeSubnetKey&) const noexcept = default;
    };
    struct DeviceTypeSubnetHash {
        std::size_t operator()(const DeviceTypeSubnetKey& k) const noexcept {
            return std::hash<std::uint16_t>{}(
                static_cast<std::uint16_t>(k.device_type) << 8 | k.subnet);
        }
    };
    std::unordered_map<DeviceTypeSubnetKey, std::uint8_t,
                       DeviceTypeSubnetHash> announce_index_;
};

} // namespace panja
