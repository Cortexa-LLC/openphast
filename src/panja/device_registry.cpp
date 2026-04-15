// =============================================================================
// panja/device_registry.cpp
// =============================================================================

#include "panja/device_registry.h"

#include <algorithm>

namespace panja {

void DeviceRegistry::Upsert(DeviceEntry entry) {
    entries_[entry.key] = std::move(entry);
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
}

} // namespace panja
