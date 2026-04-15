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
    EXPECT_EQ(registry.Find({1, 2}), std::nullopt);
}

TEST_F(DeviceRegistryTest, UpsertAndFind) {
    DeviceEntry e{{3, 7}, PhastDeviceType::IMS, true};
    registry.Upsert(e);

    auto found = registry.Find({3, 7});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->key.subnet, 3);
    EXPECT_EQ(found->key.node, 7);
    EXPECT_EQ(found->type, PhastDeviceType::IMS);
    EXPECT_TRUE(found->online);
}

TEST_F(DeviceRegistryTest, UpsertUpdatesExistingEntry) {
    registry.Upsert({{1, 2}, PhastDeviceType::IMS, true});
    registry.Upsert({{1, 2}, PhastDeviceType::TCC, false});

    auto found = registry.Find({1, 2});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->type, PhastDeviceType::TCC);
    EXPECT_FALSE(found->online);
}

TEST_F(DeviceRegistryTest, FindMissingKeyReturnsNullopt) {
    registry.Upsert({{1, 2}, PhastDeviceType::IMS, true});
    EXPECT_EQ(registry.Find({1, 3}), std::nullopt);
    EXPECT_EQ(registry.Find({2, 2}), std::nullopt);
}

// ---------------------------------------------------------------------------
// markOffline
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, MarkOfflineExistingDevice) {
    registry.Upsert({{5, 5}, PhastDeviceType::AMP8, true});
    registry.MarkOffline({5, 5});

    auto found = registry.Find({5, 5});
    ASSERT_TRUE(found.has_value());
    EXPECT_FALSE(found->online);
}

TEST_F(DeviceRegistryTest, MarkOfflineUnknownDeviceIsNoOp) {
    // Should not throw or add a new entry.
    EXPECT_NO_THROW(registry.MarkOffline({99, 99}));
    EXPECT_EQ(registry.Find({99, 99}), std::nullopt);
}

// ---------------------------------------------------------------------------
// size() and all()
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, SizeReflectsEntryCount) {
    EXPECT_EQ(registry.Size(), 0u);
    registry.Upsert({{1, 1}, PhastDeviceType::IMS, true});
    EXPECT_EQ(registry.Size(), 1u);
    registry.Upsert({{2, 2}, PhastDeviceType::TCC, true});
    EXPECT_EQ(registry.Size(), 2u);
    // Same key — size stays 2.
    registry.Upsert({{1, 1}, PhastDeviceType::AMP8, true});
    EXPECT_EQ(registry.Size(), 2u);
}

TEST_F(DeviceRegistryTest, AllReturnsAllEntries) {
    registry.Upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::TCC, false});

    auto entries = registry.All();
    EXPECT_EQ(entries.size(), 2u);
}

TEST_F(DeviceRegistryTest, AllIncludesOfflineEntries) {
    registry.Upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::TCC, true});
    registry.MarkOffline({2, 2});

    auto entries = registry.All();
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
    registry.Upsert({{1, 1}, PhastDeviceType::IMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::TCC, true});
    registry.Clear();

    EXPECT_EQ(registry.Size(), 0u);
    EXPECT_EQ(registry.Find({1, 1}), std::nullopt);
}

// ---------------------------------------------------------------------------
// Large number of entries
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, LargeNumberOfEntries) {
    for (std::uint8_t subnet = 1; subnet <= 10; ++subnet) {
        for (std::uint8_t node = 1; node <= 20; ++node) {
            registry.Upsert({{subnet, node}, PhastDeviceType::IMS, true});
        }
    }
    EXPECT_EQ(registry.Size(), 200u);

    // Spot-check a few.
    EXPECT_TRUE(registry.Find({1, 1}).has_value());
    EXPECT_TRUE(registry.Find({10, 20}).has_value());
    EXPECT_EQ(registry.Find({11, 1}), std::nullopt);
}
