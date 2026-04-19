// =============================================================================
// tests/unit/test_panja_sim_config.cpp
// Unit tests for the panja-sim JSON config-file loader.
//
// Tests cover:
//   • Happy-path: valid JSON loads correct device list and iface
//   • Schema error: missing "devices" array
//   • Entry error: missing "type", "subnet", or "node" fields
//   • Range error: subnet/node out of [1, 255]
//   • Unknown device type
//   • I/O error: non-existent file
//   • JSON parse error: malformed JSON
//   • "iface" field present in JSON is applied
//   • "iface" field absent leaves default unchanged
//   • demo.json and example.json parse without error
// =============================================================================

#include "simulator/sim_config.h"
#include "simulator/panja_simulator.h"
#include "panja/device_types.h"

#include <gtest/gtest.h>

#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using panja::PhastDeviceType;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/// Write content to a temp file and return its path.
static std::string WriteTempJson(const std::string& content) {
    fs::path tmp = fs::temp_directory_path() / "panja_sim_test.json";
    std::ofstream f(tmp);
    f << content;
    return tmp.string();
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

TEST(SimConfigTest, HappyPathSingleDevice) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    ASSERT_EQ(devices.size(), 1u);
    EXPECT_EQ(devices[0].subnet,   1);
    EXPECT_EQ(devices[0].node,     1);
    EXPECT_EQ(devices[0].wireType, panja::kWireDeviceType::kRL8);
    EXPECT_EQ(devices[0].type,  PhastDeviceType::kRL6);
}

TEST(SimConfigTest, HappyPathMultipleDeviceTypes) {
    const std::string json = R"({
        "devices": [
            { "type": "IMS",  "subnet": 1, "node": 2 },
            { "type": "AS16", "subnet": 1, "node": 3 },
            { "type": "MLC",  "subnet": 2, "node": 4 },
            { "type": "DMS",  "subnet": 3, "node": 5 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    ASSERT_EQ(devices.size(), 4u);
    EXPECT_EQ(devices[0].wireType, panja::kWireDeviceType::kIMS);
    EXPECT_EQ(devices[1].wireType, panja::kWireDeviceType::kAS16);
    EXPECT_EQ(devices[2].wireType, panja::kWireDeviceType::kMLC);
    EXPECT_EQ(devices[3].wireType, panja::kWireDeviceType::kDMS);
}

TEST(SimConfigTest, TypeStringIsCaseInsensitive) {
    const std::string json = R"({
        "devices": [
            { "type": "rl8",  "subnet": 1, "node": 1 },
            { "type": "Ims",  "subnet": 1, "node": 2 },
            { "type": "AS16", "subnet": 1, "node": 3 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    ASSERT_EQ(devices.size(), 3u);
    EXPECT_EQ(devices[0].wireType, panja::kWireDeviceType::kRL8);
    EXPECT_EQ(devices[1].wireType, panja::kWireDeviceType::kIMS);
    EXPECT_EQ(devices[2].wireType, panja::kWireDeviceType::kAS16);
}

TEST(SimConfigTest, IfaceFieldIsApplied) {
    const std::string json = R"({
        "iface": "eth0",
        "devices": [
            { "type": "IMS", "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_EQ(iface, "eth0");
}

TEST(SimConfigTest, IfaceFieldAbsentLeavesDefault) {
    const std::string json = R"({
        "devices": [
            { "type": "IMS", "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_EQ(iface, "lo");  // unchanged
}

TEST(SimConfigTest, EmptyIfaceFieldLeavesDefault) {
    const std::string json = R"({
        "iface": "",
        "devices": [
            { "type": "IMS", "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_EQ(iface, "lo");  // empty string is ignored
}

TEST(SimConfigTest, ErrorMissingDevicesArray) {
    const std::string json = R"({ "iface": "lo" })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorDevicesNotAnArray) {
    const std::string json = R"({ "devices": "not-an-array" })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorMissingTypeField) {
    const std::string json = R"({
        "devices": [
            { "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorMissingSubnetField) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorMissingNodeField) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "subnet": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorSubnetZero) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "subnet": 0, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorSubnetOver255) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "subnet": 256, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorNodeZero) {
    const std::string json = R"({
        "devices": [
            { "type": "IMS", "subnet": 1, "node": 0 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorNodeOver255) {
    const std::string json = R"({
        "devices": [
            { "type": "IMS", "subnet": 1, "node": 256 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, SubnetAndNodeBoundaryValues) {
    const std::string json = R"({
        "devices": [
            { "type": "MLC", "subnet": 1,   "node": 1   },
            { "type": "MLC", "subnet": 255, "node": 255 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    ASSERT_EQ(devices.size(), 2u);
    EXPECT_EQ(devices[0].subnet, 1);
    EXPECT_EQ(devices[0].node,   1);
    EXPECT_EQ(devices[1].subnet, 255);
    EXPECT_EQ(devices[1].node,   255);
}

TEST(SimConfigTest, ErrorUnknownDeviceType) {
    const std::string json = R"({
        "devices": [
            { "type": "BOGUS", "subnet": 1, "node": 1 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, ErrorFileNotFound) {
    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile("/nonexistent/path/to/config.json", iface, devices));
}

TEST(SimConfigTest, ErrorMalformedJson) {
    const std::string json = R"({ "devices": [ { BAD JSON } ] })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    EXPECT_FALSE(LoadSimConfigFile(path, iface, devices));
}

TEST(SimConfigTest, EmptyDevicesArray) {
    const std::string json = R"({ "devices": [] })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    // Empty array is not a parse error — the list is just empty.
    EXPECT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_TRUE(devices.empty());
}

TEST(SimConfigTest, AppendsBeyondExistingDevices) {
    const std::string json = R"({
        "devices": [
            { "type": "RL8", "subnet": 2, "node": 10 }
        ]
    })";
    const std::string path = WriteTempJson(json);

    std::string iface;
    std::vector<SimulatedDevice> devices;
    // Pre-populate one device.
    devices.emplace_back(PhastDeviceType::kIMS, 1, 1, panja::kWireDeviceType::kIMS);

    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    ASSERT_EQ(devices.size(), 2u);
    EXPECT_EQ(devices[0].wireType, panja::kWireDeviceType::kIMS);   // original
    EXPECT_EQ(devices[1].wireType, panja::kWireDeviceType::kRL8);   // from JSON
}

// ---------------------------------------------------------------------------
// Bundled config files
// ---------------------------------------------------------------------------

/// Verify that sim/demo.json parses and produces exactly 8 devices.
TEST(SimConfigTest, DemoJsonParsesOk) {
    // Build the path relative to the source root.  When run via CTest the
    // working directory is the CMake build directory, so use __FILE__ to
    // navigate back to the repository root.
    fs::path src_file = __FILE__;                      // tests/unit/test_panja_sim_config.cpp
    fs::path repo_root = src_file.parent_path()        // tests/unit/
                              .parent_path()           // tests/
                              .parent_path();          // repo root

    const std::string path = (repo_root / "sim" / "demo.json").string();

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_EQ(devices.size(), 8u)
        << "demo.json must contain exactly 8 devices (the default demo set)";
}

/// Verify that sim/example.json parses and produces exactly 90 devices.
TEST(SimConfigTest, exampleJsonParsesOk) {
    fs::path src_file  = __FILE__;
    fs::path repo_root = src_file.parent_path()
                              .parent_path()
                              .parent_path();

    const std::string path = (repo_root / "sim" / "example.json").string();

    std::string iface = "lo";
    std::vector<SimulatedDevice> devices;
    ASSERT_TRUE(LoadSimConfigFile(path, iface, devices));
    EXPECT_EQ(devices.size(), 90u)
        << "example.json must contain exactly 90 devices "
           "(71 MLC, 12 IMS, 3 DMS, 0 RL8, 1 AS16, 3 SB1). Synced from tools/example_device_cache.json 2026-04-17.";

    // Count by wire type.
    unsigned int mlc_count  = 0;
    unsigned int ims_count  = 0;
    unsigned int dms_count  = 0;
    unsigned int rl8_count  = 0;
    unsigned int as16_count = 0;
    unsigned int sb1_count  = 0;
    for (const auto& d : devices) {
        switch (d.wireType) {
            case panja::kWireDeviceType::kMLC:  ++mlc_count;  break;
            case panja::kWireDeviceType::kIMS:  ++ims_count;  break;
            case panja::kWireDeviceType::kDMS:  ++dms_count;  break;
            case panja::kWireDeviceType::kRL8:  ++rl8_count;  break;
            case panja::kWireDeviceType::kAS16: ++as16_count; break;
            case panja::kWireDeviceType::kSB1:  ++sb1_count;  break;
            default: break;
        }
    }
    EXPECT_EQ(mlc_count,  71u) << "expected 71 MLC";
    EXPECT_EQ(ims_count,  12u) << "expected 12 IMS";
    EXPECT_EQ(dms_count,   3u) << "expected 3 DMS";
    EXPECT_EQ(rl8_count,   0u) << "expected 0 RL8";
    EXPECT_EQ(as16_count,  1u) << "expected 1 AS16";
    EXPECT_EQ(sb1_count,   3u) << "expected 3 SB1";
}
