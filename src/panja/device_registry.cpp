// =============================================================================
// panja/device_registry.cpp
// =============================================================================

#include "panja/device_registry.h"

#include <algorithm>

namespace panja {

void DeviceRegistry::Upsert(DeviceEntry entry) {
    entries_[entry.key] = entry;
}

void DeviceRegistry::MarkOffline(DeviceKey key) {
    auto it = entries_.find(key);
    if (it != entries_.end()) {
        it->second.online = false;
    }
}

std::optional<DeviceEntry> DeviceRegistry::Find(DeviceKey key) const {
    auto it = entries_.find(key);
    if (it == entries_.end()) {
        return std::nullopt;
    }
    return it->second;
}

std::vector<DeviceEntry> DeviceRegistry::All() const {
    std::vector<DeviceEntry> result;
    result.reserve(entries_.size());
    for (const auto& [key, entry] : entries_) {
        result.push_back(entry);
    }
    return result;
}

std::size_t DeviceRegistry::Size() const noexcept {
    return entries_.size();
}

void DeviceRegistry::Clear() {
    entries_.clear();
    announce_index_.clear();
}

void DeviceRegistry::RegisterDevice(std::uint8_t device_type,
                                    std::uint8_t subnet,
                                    std::uint8_t node_id) {
    // Update the announcement index.
    announce_index_[{device_type, subnet}] = node_id;

    // Also keep the main DeviceEntry registry up-to-date so downstream
    // code that calls Find() by (subnet, node) still works.
    DeviceKey dk{subnet, node_id};
    auto it = entries_.find(dk);
    if (it == entries_.end()) {
        DeviceEntry entry;
        entry.key    = dk;
        entry.type   = static_cast<PhastDeviceType>(device_type);
        entry.online = true;
        entries_[dk] = entry;
    }
}

std::optional<std::uint8_t> DeviceRegistry::LookupNode(
    std::uint8_t device_type, std::uint8_t subnet) const
{
    auto it = announce_index_.find({device_type, subnet});
    if (it == announce_index_.end()) {
        return std::nullopt;
    }
    return it->second;
}

std::optional<std::uint8_t> DeviceRegistry::LookupNodeBySubnet(
    std::uint8_t subnet) const
{
    for (const auto& [key, node_id] : announce_index_) {
        if (key.subnet == subnet) {
            return node_id;
        }
    }
    return std::nullopt;
}

void DeviceRegistry::SetLinkState(DeviceKey key, DeviceLinkState state,
                                  std::chrono::steady_clock::time_point at)
{
    auto it = entries_.find(key);
    if (it == entries_.end()) {
        return;
    }
    it->second.link_state = state;
    it->second.normal_ready_sent_at = at;
}

void DeviceRegistry::UpdateLastEventAt(DeviceKey key,
                                       std::chrono::steady_clock::time_point at)
{
    auto it = entries_.find(key);
    if (it == entries_.end()) {
        return;
    }
    it->second.last_event_at = at;
}

}  // namespace panja
