// =============================================================================
// tests/unit/test_protocol.cpp
// Unit tests for panja::Serialize / Deserialize (hand-rolled JSON protocol).
// =============================================================================

#include "panja/protocol.h"

#include <gtest/gtest.h>

namespace panja::test {

// ===========================================================================
// Serialize — kEvent
// ===========================================================================

TEST(ProtocolSerialize, EventRoundTripBasic) {
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 5;
    msg.node_id     = 3;
    msg.function    = 1;
    msg.data        = {1};

    const std::string json = Serialize(msg);
    EXPECT_FALSE(json.empty());

    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kEvent);
    EXPECT_EQ(parsed->device_type, 5U);
    EXPECT_EQ(parsed->node_id, 3U);
    EXPECT_EQ(parsed->function, 1U);
    ASSERT_EQ(parsed->data.size(), 1U);
    EXPECT_EQ(parsed->data[0], 1U);
}

TEST(ProtocolSerialize, EventMultiByteData) {
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 10;
    msg.node_id     = 255;
    msg.function    = 2;
    msg.data        = {0, 128, 255};

    const std::string json = Serialize(msg);
    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->data.size(), 3U);
    EXPECT_EQ(parsed->data[0], 0U);
    EXPECT_EQ(parsed->data[1], 128U);
    EXPECT_EQ(parsed->data[2], 255U);
}

TEST(ProtocolSerialize, EventEmptyData) {
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 1;
    msg.node_id     = 1;
    msg.function    = 0;
    msg.data        = {};

    const std::string json = Serialize(msg);
    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->data.size(), 0U);
}

TEST(ProtocolSerialize, EventContainsTypeField) {
    Message msg;
    msg.type = MessageType::kEvent;
    const std::string json = Serialize(msg);
    EXPECT_NE(json.find("\"type\""), std::string::npos);
    EXPECT_NE(json.find("\"event\""), std::string::npos);
}

TEST(ProtocolSerialize, EventContainsRequiredFields) {
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 5;
    msg.node_id     = 3;
    msg.function    = 1;
    const std::string json = Serialize(msg);
    EXPECT_NE(json.find("\"device_type\""), std::string::npos);
    EXPECT_NE(json.find("\"node_id\""), std::string::npos);
    EXPECT_NE(json.find("\"function\""), std::string::npos);
    EXPECT_NE(json.find("\"data\""), std::string::npos);
}

// ===========================================================================
// Serialize — kCommand
// ===========================================================================

TEST(ProtocolSerialize, CommandRoundTrip) {
    Message msg;
    msg.type        = MessageType::kCommand;
    msg.device_type = 7;
    msg.node_id     = 12;
    msg.function    = 3;
    msg.data        = {42, 0};

    const std::string json = Serialize(msg);
    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kCommand);
    EXPECT_EQ(parsed->device_type, 7U);
    EXPECT_EQ(parsed->node_id, 12U);
    EXPECT_EQ(parsed->function, 3U);
    ASSERT_EQ(parsed->data.size(), 2U);
    EXPECT_EQ(parsed->data[0], 42U);
    EXPECT_EQ(parsed->data[1], 0U);
}

// ===========================================================================
// Serialize — kSubscribe
// ===========================================================================

TEST(ProtocolSerialize, SubscribeRoundTrip) {
    Message msg;
    msg.type = MessageType::kSubscribe;

    const std::string json = Serialize(msg);
    EXPECT_NE(json.find("\"subscribe\""), std::string::npos);

    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kSubscribe);
}

// ===========================================================================
// Serialize — kAck
// ===========================================================================

TEST(ProtocolSerialize, AckRoundTripOk) {
    Message msg;
    msg.type = MessageType::kAck;
    msg.seq  = 42;
    msg.ok   = true;

    const std::string json = Serialize(msg);
    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kAck);
    EXPECT_EQ(parsed->seq, 42U);
    EXPECT_TRUE(parsed->ok);
}

TEST(ProtocolSerialize, AckRoundTripFail) {
    Message msg;
    msg.type = MessageType::kAck;
    msg.seq  = 0;
    msg.ok   = false;

    const std::string json = Serialize(msg);
    auto parsed = Deserialize(json);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kAck);
    EXPECT_EQ(parsed->seq, 0U);
    EXPECT_FALSE(parsed->ok);
}

TEST(ProtocolSerialize, AckContainsOkField) {
    Message msg;
    msg.type = MessageType::kAck;
    msg.seq  = 1;
    msg.ok   = true;
    const std::string json = Serialize(msg);
    EXPECT_NE(json.find("\"ok\""), std::string::npos);
    EXPECT_NE(json.find("\"seq\""), std::string::npos);
}

// ===========================================================================
// Deserialize — error cases
// ===========================================================================

TEST(ProtocolDeserialize, EmptyStringReturnsNullopt) {
    auto parsed = Deserialize("");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, NotJsonReturnsNullopt) {
    auto parsed = Deserialize("not json at all");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, MissingTypeFieldReturnsNullopt) {
    auto parsed = Deserialize(R"({"device_type":1,"node_id":2})");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, UnknownTypeReturnsNullopt) {
    auto parsed = Deserialize(R"({"type":"bogus_type"})");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, EventWithoutNodeIdReturnsNullopt) {
    auto parsed = Deserialize(R"({"type":"event","device_type":1,"function":0,"data":[]})");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, CommandWithoutDeviceTypeReturnsNullopt) {
    auto parsed = Deserialize(R"({"type":"command","node_id":1,"function":0,"data":[]})");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, DataIsNotArrayReturnsNullopt) {
    auto parsed = Deserialize(R"({"type":"event","device_type":1,"node_id":1,"function":0,"data":42})");
    EXPECT_FALSE(parsed.has_value());
}

TEST(ProtocolDeserialize, ValidSubscribeWithExtraFieldsIsAccepted) {
    // subscribe messages from HA may carry optional fields
    auto parsed = Deserialize(R"({"type":"subscribe","version":"1.0"})");
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kSubscribe);
}

TEST(ProtocolDeserialize, LargeNodeIdRoundTrip) {
    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 1;
    msg.node_id     = 0xFFFFFFFFU;
    msg.function    = 0;

    auto parsed = Deserialize(Serialize(msg));
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->node_id, 0xFFFFFFFFU);
}

} // namespace panja::test
