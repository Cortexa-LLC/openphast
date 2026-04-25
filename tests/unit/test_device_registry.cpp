// =============================================================================
// tests/unit/test_device_registry.cpp
// Unit tests for panja::DeviceRegistry.
// =============================================================================

#include "panja/device_registry.h"

#include <chrono>

#include <gtest/gtest.h>

using namespace panja;
using Clock = std::chrono::steady_clock;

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
    DeviceEntry e{{3, 7}, PhastDeviceType::kIMS, true};
    registry.Upsert(e);

    auto found = registry.Find({3, 7});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->key.subnet, 3);
    EXPECT_EQ(found->key.node, 7);
    EXPECT_EQ(found->type, PhastDeviceType::kIMS);
    EXPECT_TRUE(found->online);
}

TEST_F(DeviceRegistryTest, UpsertUpdatesExistingEntry) {
    registry.Upsert({{1, 2}, PhastDeviceType::kIMS, true});
    registry.Upsert({{1, 2}, PhastDeviceType::kTCC, false});

    auto found = registry.Find({1, 2});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->type, PhastDeviceType::kTCC);
    EXPECT_FALSE(found->online);
}

TEST_F(DeviceRegistryTest, FindMissingKeyReturnsNullopt) {
    registry.Upsert({{1, 2}, PhastDeviceType::kIMS, true});
    EXPECT_EQ(registry.Find({1, 3}), std::nullopt);
    EXPECT_EQ(registry.Find({2, 2}), std::nullopt);
}

// ---------------------------------------------------------------------------
// markOffline
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, MarkOfflineExistingDevice) {
    registry.Upsert({{5, 5}, PhastDeviceType::kAMP8, true});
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
    EXPECT_EQ(registry.Size(), 0U);
    registry.Upsert({{1, 1}, PhastDeviceType::kIMS, true});
    EXPECT_EQ(registry.Size(), 1U);
    registry.Upsert({{2, 2}, PhastDeviceType::kTCC, true});
    EXPECT_EQ(registry.Size(), 2U);
    // Same key — size stays 2.
    registry.Upsert({{1, 1}, PhastDeviceType::kAMP8, true});
    EXPECT_EQ(registry.Size(), 2U);
}

TEST_F(DeviceRegistryTest, AllReturnsAllEntries) {
    registry.Upsert({{1, 1}, PhastDeviceType::kIMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::kTCC, false});

    auto entries = registry.All();
    EXPECT_EQ(entries.size(), 2U);
}

TEST_F(DeviceRegistryTest, AllIncludesOfflineEntries) {
    registry.Upsert({{1, 1}, PhastDeviceType::kIMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::kTCC, true});
    registry.MarkOffline({2, 2});

    auto entries = registry.All();
    EXPECT_EQ(entries.size(), 2U);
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
    registry.Upsert({{1, 1}, PhastDeviceType::kIMS, true});
    registry.Upsert({{2, 2}, PhastDeviceType::kTCC, true});
    registry.Clear();

    EXPECT_EQ(registry.Size(), 0U);
    EXPECT_EQ(registry.Find({1, 1}), std::nullopt);
}

// ---------------------------------------------------------------------------
// Large number of entries
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, LargeNumberOfEntries) {
    for (std::uint8_t subnet = 1; subnet <= 10; ++subnet) {
        for (std::uint8_t node = 1; node <= 20; ++node) {
            registry.Upsert({{subnet, node}, PhastDeviceType::kIMS, true});
        }
    }
    EXPECT_EQ(registry.Size(), 200U);

    // Spot-check a few.
    EXPECT_TRUE(registry.Find({1, 1}).has_value());
    EXPECT_TRUE(registry.Find({10, 20}).has_value());
    EXPECT_EQ(registry.Find({11, 1}), std::nullopt);
}

// ---------------------------------------------------------------------------
// LinkState helpers
// ---------------------------------------------------------------------------

TEST_F(DeviceRegistryTest, DefaultLinkStateIsUnknown) {
    registry.Upsert({{1, 2}, PhastDeviceType::kIMS, true});
    auto found = registry.Find({1, 2});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->link_state, DeviceLinkState::kUnknown);
}

TEST_F(DeviceRegistryTest, SetLinkStateUpdatesEntry) {
    registry.Upsert({{1, 2}, PhastDeviceType::kIMS, true});
    const auto now = Clock::now();
    registry.SetLinkState({1, 2}, DeviceLinkState::kNormalReady, now);

    auto found = registry.Find({1, 2});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->link_state, DeviceLinkState::kNormalReady);
    EXPECT_EQ(found->normal_ready_sent_at, now);
}

TEST_F(DeviceRegistryTest, SetLinkStateOnUnknownKeyIsNoOp) {
    EXPECT_NO_THROW(registry.SetLinkState({99, 99}, DeviceLinkState::kNormalReady,
                                          Clock::now()));
    EXPECT_EQ(registry.Find({99, 99}), std::nullopt);
}

TEST_F(DeviceRegistryTest, UpdateLastEventAtUpdatesEntry) {
    registry.Upsert({{3, 4}, PhastDeviceType::kTCC, true});
    const auto now = Clock::now();
    registry.UpdateLastEventAt({3, 4}, now);

    auto found = registry.Find({3, 4});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->last_event_at, now);
}

TEST_F(DeviceRegistryTest, UpdateLastEventAtOnUnknownKeyIsNoOp) {
    EXPECT_NO_THROW(registry.UpdateLastEventAt({99, 99}, Clock::now()));
}

TEST_F(DeviceRegistryTest, SetLinkStateToDegraded) {
    registry.Upsert({{2, 5}, PhastDeviceType::kAMP8, true});
    registry.SetLinkState({2, 5}, DeviceLinkState::kNormalReady, Clock::now());
    registry.SetLinkState({2, 5}, DeviceLinkState::kDegraded, Clock::now());

    auto found = registry.Find({2, 5});
    ASSERT_TRUE(found.has_value());
    EXPECT_EQ(found->link_state, DeviceLinkState::kDegraded);
}
