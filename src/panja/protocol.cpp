// =============================================================================
// panja/protocol.cpp
// Newline-delimited JSON protocol for the panja-bridge ↔ HA IPC channel.
//
// Serialization is hand-rolled (no external JSON library).
// Deserialization uses a minimal recursive-descent parser sufficient for
// the fixed schema defined in protocol.h.
// =============================================================================

#include "panja/protocol.h"

#include <charconv>
#include <cstring>
#include <stdexcept>

namespace panja {

// ===========================================================================
// Serialization helpers
// ===========================================================================

static std::string SerializeData(const std::vector<uint8_t>& data) {
    std::string out{"["};
    for (size_t i = 0; i < data.size(); ++i) {
        if (i > 0) out += ',';
        out += std::to_string(static_cast<unsigned>(data[i]));
    }
    out += ']';
    return out;
}

std::string Serialize(const Message& msg) {
    switch (msg.type) {
        case MessageType::kEvent:
            return std::string{R"({"type":"event","device_type":)"}
                + std::to_string(msg.device_type)
                + R"(,"node_id":)"
                + std::to_string(msg.node_id)
                + R"(,"function":)"
                + std::to_string(msg.function)
                + R"(,"data":)"
                + SerializeData(msg.data)
                + '}';

        case MessageType::kCommand:
            return std::string{R"({"type":"command","device_type":)"}
                + std::to_string(msg.device_type)
                + R"(,"node_id":)"
                + std::to_string(msg.node_id)
                + R"(,"function":)"
                + std::to_string(msg.function)
                + R"(,"data":)"
                + SerializeData(msg.data)
                + '}';

        case MessageType::kSubscribe:
            return R"({"type":"subscribe"})";

        case MessageType::kAck:
            return std::string{R"({"type":"ack","seq":)"}
                + std::to_string(msg.seq)
                + R"(,"ok":)"
                + (msg.ok ? "true" : "false")
                + '}';

        default:
            return R"({"type":"unknown"})";
    }
}

// ===========================================================================
// Minimal JSON parser — sufficient for the fixed schema
// ===========================================================================
//
// The parser is intentionally narrow: it handles only the subset of JSON that
// the wire protocol produces/consumes.  It does NOT handle:
//   • Escaped characters inside strings (field names/values are ASCII)
//   • Nested objects
//   • Negative numbers or floats
//   • null / boolean values in the "data" array

class JsonParser {
public:
    explicit JsonParser(std::string_view src) : src_(src), pos_(0) {}

    // -----------------------------------------------------------------------
    // Top-level: parse a JSON object and extract the fields we care about.
    // Returns false on any parse error.
    // -----------------------------------------------------------------------
    bool ParseObject(Message& out) {
        SkipWs();
        if (!Expect('{')) return false;
        SkipWs();
        if (Peek() == '}') { Advance(); return true; }  // empty object

        // Parse key/value pairs
        while (pos_ < src_.size()) {
            SkipWs();
            std::string key;
            if (!ParseString(key)) return false;
            SkipWs();
            if (!Expect(':')) return false;
            SkipWs();

            if (key == "type") {
                std::string val;
                if (!ParseString(val)) return false;
                if      (val == "event")     out.type = MessageType::kEvent;
                else if (val == "command")   out.type = MessageType::kCommand;
                else if (val == "subscribe") out.type = MessageType::kSubscribe;
                else if (val == "ack")       out.type = MessageType::kAck;
                else return false;  // unknown type
            } else if (key == "device_type") {
                uint64_t v{};
                if (!ParseUInt(v)) return false;
                out.device_type = static_cast<uint8_t>(v);
            } else if (key == "node_id") {
                uint64_t v{};
                if (!ParseUInt(v)) return false;
                out.node_id = static_cast<uint32_t>(v);
            } else if (key == "function") {
                uint64_t v{};
                if (!ParseUInt(v)) return false;
                out.function = static_cast<uint8_t>(v);
            } else if (key == "data") {
                if (!ParseByteArray(out.data)) return false;
            } else if (key == "seq") {
                uint64_t v{};
                if (!ParseUInt(v)) return false;
                out.seq = static_cast<uint32_t>(v);
            } else if (key == "ok") {
                if (!ParseBool(out.ok)) return false;
            } else {
                // Unknown key — skip its value
                if (!SkipValue()) return false;
            }

            SkipWs();
            if (Peek() == '}') { Advance(); return true; }
            if (!Expect(',')) return false;
        }
        return false;  // unterminated object
    }

private:
    std::string_view src_;
    size_t pos_;

    char Peek() const {
        return (pos_ < src_.size()) ? src_[pos_] : '\0';
    }
    void Advance() { if (pos_ < src_.size()) ++pos_; }

    void SkipWs() {
        while (pos_ < src_.size() && (src_[pos_] == ' ' || src_[pos_] == '\t'
                                   || src_[pos_] == '\r' || src_[pos_] == '\n'))
            ++pos_;
    }

    bool Expect(char c) {
        if (Peek() != c) return false;
        Advance();
        return true;
    }

    bool ParseString(std::string& out) {
        if (!Expect('"')) return false;
        out.clear();
        while (pos_ < src_.size()) {
            char c = src_[pos_++];
            if (c == '"') return true;
            if (c == '\\') { if (pos_ < src_.size()) out += src_[pos_++]; continue; }
            out += c;
        }
        return false;  // unterminated string
    }

    bool ParseUInt(uint64_t& out) {
        if (pos_ >= src_.size() || !std::isdigit(static_cast<unsigned char>(src_[pos_])))
            return false;
        const char* begin = src_.data() + pos_;
        const char* end   = src_.data() + src_.size();
        auto [ptr, ec] = std::from_chars(begin, end, out);
        if (ec != std::errc{}) return false;
        pos_ = static_cast<size_t>(ptr - src_.data());
        return true;
    }

    bool ParseBool(bool& out) {
        if (src_.substr(pos_, 4) == "true")  { out = true;  pos_ += 4; return true; }
        if (src_.substr(pos_, 5) == "false") { out = false; pos_ += 5; return true; }
        return false;
    }

    bool ParseByteArray(std::vector<uint8_t>& out) {
        if (!Expect('[')) return false;
        out.clear();
        SkipWs();
        if (Peek() == ']') { Advance(); return true; }  // empty array
        while (pos_ < src_.size()) {
            SkipWs();
            uint64_t v{};
            if (!ParseUInt(v)) return false;
            if (v > 255) return false;
            out.push_back(static_cast<uint8_t>(v));
            SkipWs();
            if (Peek() == ']') { Advance(); return true; }
            if (!Expect(',')) return false;
        }
        return false;
    }

    bool SkipValue() {
        SkipWs();
        char c = Peek();
        if (c == '"') {
            std::string dummy;
            return ParseString(dummy);
        }
        if (c == '{') {
            // Skip nested object
            Advance();
            int depth = 1;
            while (pos_ < src_.size() && depth > 0) {
                char ch = src_[pos_++];
                if (ch == '{') ++depth;
                else if (ch == '}') --depth;
                else if (ch == '"') {
                    // skip string contents
                    while (pos_ < src_.size()) {
                        char s = src_[pos_++];
                        if (s == '\\') { if (pos_ < src_.size()) ++pos_; }
                        else if (s == '"') break;
                    }
                }
            }
            return depth == 0;
        }
        if (c == '[') {
            // Skip array
            Advance();
            int depth = 1;
            while (pos_ < src_.size() && depth > 0) {
                char ch = src_[pos_++];
                if (ch == '[') ++depth;
                else if (ch == ']') --depth;
                else if (ch == '"') {
                    while (pos_ < src_.size()) {
                        char s = src_[pos_++];
                        if (s == '\\') { if (pos_ < src_.size()) ++pos_; }
                        else if (s == '"') break;
                    }
                }
            }
            return depth == 0;
        }
        if (c == 't' && src_.substr(pos_, 4) == "true")  { pos_ += 4; return true; }
        if (c == 'f' && src_.substr(pos_, 5) == "false") { pos_ += 5; return true; }
        if (c == 'n' && src_.substr(pos_, 4) == "null")  { pos_ += 4; return true; }
        if (std::isdigit(static_cast<unsigned char>(c)) || c == '-') {
            while (pos_ < src_.size() && (std::isdigit(static_cast<unsigned char>(src_[pos_]))
                                        || src_[pos_] == '.' || src_[pos_] == 'e'
                                        || src_[pos_] == 'E' || src_[pos_] == '+'
                                        || src_[pos_] == '-'))
                ++pos_;
            return true;
        }
        return false;
    }
};

// ===========================================================================
// Deserialize
// ===========================================================================

std::optional<Message> Deserialize(std::string_view line) {
    if (line.empty()) return std::nullopt;

    Message msg;
    JsonParser parser(line);
    if (!parser.ParseObject(msg)) return std::nullopt;
    if (msg.type == MessageType::kUnknown) return std::nullopt;

    // Validate required fields per message type
    switch (msg.type) {
        case MessageType::kEvent:
        case MessageType::kCommand: {
            // Require device_type, node_id — function and data may be 0/empty
            // We detect "missing" by checking if the JSON had the key at all.
            // Simple heuristic: look for the key name in the raw string.
            bool has_node    = (line.find("\"node_id\"") != std::string_view::npos);
            bool has_devtype = (line.find("\"device_type\"") != std::string_view::npos);
            bool has_data    = (line.find("\"data\"") != std::string_view::npos);
            if (!has_node || !has_devtype || !has_data) return std::nullopt;
            break;
        }
        case MessageType::kSubscribe:
        case MessageType::kAck:
            break;
        default:
            return std::nullopt;
    }

    return msg;
}

} // namespace panja
