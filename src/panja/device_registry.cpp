// =============================================================================
// panja/device_registry.cpp
// =============================================================================

#include "panja/device_registry.h"

#include <algorithm>

namespace panja {

void DeviceRegistry::upsert(DeviceEntry entry) {
    entries_[entry.key] = std::move(entry);
}

void DeviceRegistry::markOffline(DeviceKey key) {
    auto it = entries_.find(key);
    if (it != entries_.end()) {
        it->second.online = false;
    }
}

std::optional<DeviceEntry> DeviceRegistry::find(DeviceKey key) const {
    auto it = entries_.find(key);
    if (it == entries_.end()) {
        return std::nullopt;
    }
    return it->second;
}

std::vector<DeviceEntry> DeviceRegistry::all() const {
    std::vector<DeviceEntry> result;
    result.reserve(entries_.size());
    for (const auto& [key, entry] : entries_) {
        result.push_back(entry);
    }
    return result;
}

std::size_t DeviceRegistry::size() const noexcept {
    return entries_.size();
}

void DeviceRegistry::clear() {
    entries_.clear();
}

} // namespace panja
