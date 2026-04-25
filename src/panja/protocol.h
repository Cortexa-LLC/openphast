#pragma once

// =============================================================================
// panja/protocol.h
// Wire protocol between the panja-bridge daemon and the Home Assistant
// panja_bridge Python component.
//
// Messages are newline-terminated JSON strings exchanged over a TCP connection.
// No external JSON library is used — serialization is hand-rolled for the fixed
// schemas defined here.
//
// Wire format examples:
//   {"type":"event","device_type":5,"node_id":3,"function":1,"data":[1]}
//   {"type":"command","device_type":5,"node_id":3,"function":1,"data":[1]}
//   {"type":"command","action":"reset_device","subnet":2,"node_id":3}
//   {"type":"subscribe"}
//   {"type":"ack","seq":42,"ok":true}
//   {"type":"announce","device_type":5,"subnet":2,"node_id":3,"link_state":1}
// =============================================================================

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace panja {

// ---------------------------------------------------------------------------
// Message type enumeration
// ---------------------------------------------------------------------------
enum class MessageType : uint8_t {
    kEvent     = 0,  // daemon → HA: device state change
    kCommand   = 1,  // HA → daemon: control a device
    kSubscribe = 2,  // HA → daemon: subscribe to all events (sent on connect)
    kAck       = 3,  // daemon → HA: command acknowledgement
    kAnnounce  = 4,  // daemon → HA: device discovered (Version packet)
    kUnknown   = 255,
};

// ---------------------------------------------------------------------------
// Message struct — fixed schema for all message types
// ---------------------------------------------------------------------------
struct Message {
    MessageType type{MessageType::kUnknown};

    // kEvent and kCommand fields
    uint8_t  device_type{0};
    uint32_t node_id{0};
    uint8_t  function{0};
    std::vector<uint8_t> data;

    // kAck fields
    uint32_t seq{0};
    bool     ok{false};

    // kAnnounce fields
    uint8_t  subnet{0};
    uint8_t  link_state{0};  // DeviceLinkState as int: 0=Unknown,1=NormalReady,2=Degraded

    // kCommand action field (used for reset_device and similar meta-commands)
    std::string action;

    // kEvent display field — set for kDisplayInformation/kFillScreen events
    // emitted from outbound MCU→keypad packets captured in promiscuous mode.
    // Empty when the event carries raw button/key data rather than display text.
    std::vector<std::string> lines;
};

// ---------------------------------------------------------------------------
// Serialization
// ---------------------------------------------------------------------------

/// Serialize a Message to a JSON string WITHOUT the trailing newline.
/// The caller appends '\n' before sending over the wire.
std::string Serialize(const Message& msg);

// ---------------------------------------------------------------------------
// Deserialization
// ---------------------------------------------------------------------------

/// Parse a single JSON line (without the trailing newline) into a Message.
/// Returns std::nullopt on parse error.
std::optional<Message> Deserialize(std::string_view line);

} // namespace panja
