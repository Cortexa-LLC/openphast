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

#include <chrono>
#include <cstdint>
#include <optional>
#include <unordered_map>
#include <vector>

namespace panja {

// ---------------------------------------------------------------------------
// DeviceEntry — one discovered PHAST device
// ---------------------------------------------------------------------------

/// Per-device PHAST link state.
/// Mirrors the Landmark UI slot indicator: green = NormalReady, yellow = Degraded.
enum class DeviceLinkState : uint8_t {
    kUnknown     = 0,  ///< Not yet seen a VERSION announce.
    kNormalReady = 1,  ///< Daemon sent FUNCTION_LINK_STATE{kNormalReadyMode}.
    kDegraded    = 2,  ///< No traffic for >300 s; reset in progress.
};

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

    // Link-state tracking (added for per-device connectivity monitoring).
    DeviceLinkState link_state{DeviceLinkState::kUnknown};

    /// Time of the most recent inbound application event from this device.
    /// Initialised to the epoch (zero); set on every HandleReceivedMessage hit.
    std::chrono::steady_clock::time_point last_event_at{};

    /// Time when the daemon last sent FUNCTION_LINK_STATE{kNormalReadyMode}
    /// to this device.  Used to detect stale links.
    std::chrono::steady_clock::time_point normal_ready_sent_at{};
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

    // -----------------------------------------------------------------------
    // Link-state helpers
    // -----------------------------------------------------------------------

    /// Update the link_state and normal_ready_sent_at of a known device.
    /// Does nothing if the key is not found.
    void SetLinkState(DeviceKey key, DeviceLinkState state,
                      std::chrono::steady_clock::time_point at);

    /// Record the time of the most recent inbound application event.
    /// Does nothing if the key is not found.
    void UpdateLastEventAt(DeviceKey key,
                           std::chrono::steady_clock::time_point at);

private:
    std::unordered_map<DeviceKey, DeviceEntry> entries_;

    // Secondary index: (device_type, subnet) → node_id, populated by
    // RegisterDevice() from Version packets.
    // A private, plain-data aggregate used only as a map key: public members
    // are required for aggregate initialisation and the defaulted operator==.
    struct DeviceTypeSubnetKey {
        std::uint8_t device_type{};
        std::uint8_t subnet{};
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
