// =============================================================================
// tests/unit/test_device_registry.cpp
// Unit tests for panja::DeviceRegistry.
// =============================================================================

#include "panja/device_registry.h"

#include <gtest/gtest.h>

using namespace panja;

// ---------------------------------------------------------------------------
// Fixture
// ---------------------------------------------------------------------------
class DeviceRegistryTest : public ::testing::Test {
protected:
    DeviceRegistry registry;
};

// ---------------------------------------------------------------------------
// Basic insertion and retrieval
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, EmptyRegistryReturnsNullopt) {
    EXPECT_EQ(registry.find({1, 2}), std::nullopt);
}

TEST_F(DeviceRegistryTest, UpsertAndFind) {
    DeviceEntry e{{3, 7}, PhastDeviceType::IMS, true};
    registry.upsert(e);

    auto found = registry.find({3, 7});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->key.subnet, 3);
    EXPECT_EQ(found->key.node, 7);
    EXPECT_EQ(found->type, PhastDeviceType::IMS);
    EXPECT_TRUE(found->online);
}

TEST_F(DeviceRegistryTest, UpsertUpdatesExistingEntry) {
    registry.upsert({{1, 2}, PhastDeviceType::IMS, true});
    registry.upsert({{1, 2}, PhastDeviceType::TCC, false});

    auto found = registry.find({1, 2});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->type, PhastDeviceType::TCC);
    EXPECT_FALSE(found->online);
}

TEST_F(DeviceRegistryTest, FindMissingKeyReturnsNullopt) {
    registry.upsert({{1, 2}, PhastDeviceType::IMS, true});
    EXPECT_EQ(registry.find({1, 3}), std::nullopt);
    EXPECT_EQ(registry.find({2, 2}), std::nullopt);
}

// ---------------------------------------------------------------------------
// markOffline
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, MarkOfflineExistingDevice) {
    registry.upsert({{5, 5}, PhastDeviceType::AMP8, true});
    registry.markOffline({5, 5});

    auto found = registry.find({5, 5});
    ASSERT_TRUE(found.has_value());
    EXPECT_FALSE(found->online);
}

TEST_F(DeviceRegistryTest, MarkOfflineUnknownDeviceIsNoOp) {
    // Should not throw or add a new entry.
    EXPECT_NO_THROW(registry.markOffline({99, 99}));
    EXPECT_EQ(registry.find({99, 99}), std::nullopt);
}

// ---------------------------------------------------------------------------
// size() and all()
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, SizeReflectsEntryCount) {
    EXPECT_EQ(registry.size(), 0u);
    registry.upsert({{1, 1}, PhastDeviceType::IMS, true});
    EXPECT_EQ(registry.size(), 1u);
    registry.upsert({{2, 2}, PhastDeviceType::TCC, true});
    EXPECT_EQ(registry.size(), 2u);
    // Same key — size stays 2.
    registry.upsert({{1, 1}, PhastDeviceType::AMP8, true});
    EXPECT_EQ(registry.size(), 2u);
}

TEST_F(DeviceRegistryTest, AllReturnsAllEntries) {
    registry.upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.upsert({{2, 2}, PhastDeviceType::TCC, false});

    auto entries = registry.all();
    EXPECT_EQ(entries.size(), 2u);
}

TEST_F(DeviceRegistryTest, AllIncludesOfflineEntries) {
    registry.upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.upsert({{2, 2}, PhastDeviceType::TCC, true});
    registry.markOffline({2, 2});

    auto entries = registry.all();
    EXPECT_EQ(entries.size(), 2u);
    int onlineCount  = 0;
    int offlineCount = 0;
    for (const auto& e : entries) {
        e.online ? ++onlineCount : ++offlineCount;
    }
    EXPECT_EQ(onlineCount,  1);
    EXPECT_EQ(offlineCount, 1);
}

// ---------------------------------------------------------------------------
// clear()
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, ClearEmptiesRegistry) {
    registry.upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.upsert({{2, 2}, PhastDeviceType::TCC, true});
    registry.clear();

    EXPECT_EQ(registry.size(), 0u);
    EXPECT_EQ(registry.find({1, 1}), std::nullopt);
}

// ---------------------------------------------------------------------------
// Large number of entries
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, LargeNumberOfEntries) {
    for (std::uint8_t subnet = 1; subnet <= 10; ++subnet) {
        for (std::uint8_t node = 1; node <= 20; ++node) {
            registry.upsert({{subnet, node}, PhastDeviceType::IMS, true});
        }
    }
    EXPECT_EQ(registry.size(), 200u);

    // Spot-check a few.
    EXPECT_TRUE(registry.find({1, 1}).has_value());
    EXPECT_TRUE(registry.find({10, 20}).has_value());
    EXPECT_EQ(registry.find({11, 1}), std::nullopt);
}
