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

namespace panja {

// ===========================================================================
// Wire protocol string constants (eliminates magic string literals)
// ===========================================================================

namespace kFieldName {
constexpr std::string_view kType       = "type";
constexpr std::string_view kDeviceType = "device_type";
constexpr std::string_view kNodeId     = "node_id";
constexpr std::string_view kFunction   = "function";
constexpr std::string_view kData       = "data";
constexpr std::string_view kSeq        = "seq";
constexpr std::string_view kOk         = "ok";
constexpr std::string_view kSubnet     = "subnet";
constexpr std::string_view kLinkState  = "link_state";
constexpr std::string_view kAction     = "action";
constexpr std::string_view kLines      = "lines";
}  // namespace kFieldName

namespace kTypeStr {
constexpr std::string_view kEvent     = "event";
constexpr std::string_view kCommand   = "command";
constexpr std::string_view kSubscribe = "subscribe";
constexpr std::string_view kAck       = "ack";
constexpr std::string_view kAnnounce  = "announce";
}  // namespace kTypeStr

// ===========================================================================
// Serialization helpers
// ===========================================================================

static std::string SerializeData(const std::vector<uint8_t>& data) {
    std::string out{"["};
    for (size_t i = 0; i < data.size(); ++i) {
        if (i > 0) {
            out += ',';
        }
        out += std::to_string(static_cast<unsigned>(data[i]));
    }
    out += ']';
    return out;
}

static std::string SerializeStringArray(const std::vector<std::string>& strs) {
    std::string out{"["};
    for (size_t i = 0; i < strs.size(); ++i) {
        if (i > 0) {
            out += ',';
        }
        out += '"';
        for (char c : strs[i]) {
            if (c == '"') {
                out += "\\\"";
            } else if (c == '\\') {
                out += "\\\\";
            } else {
                out += c;
            }
        }
        out += '"';
    }
    out += ']';
    return out;
}

// Serialize helpers use constexpr field/type name constants (defined below
// the class section) — forward declarations satisfy the compiler here.
// The constants are defined in the anonymous namespace later in this TU.

// Build the common device-message JSON prefix shared by event and command.
static std::string SerializeDeviceMsg(std::string_view type_str, const Message& msg) {
    std::string out = std::string{"{\""}
        + std::string{kFieldName::kType} + "\":\""
        + std::string{type_str} + "\",\""
        + std::string{kFieldName::kDeviceType} + "\":"
        + std::to_string(msg.device_type) + ",\""
        + std::string{kFieldName::kNodeId} + "\":"
        + std::to_string(msg.node_id) + ",\""
        + std::string{kFieldName::kFunction} + "\":"
        + std::to_string(msg.function) + ",\""
        + std::string{kFieldName::kData} + "\":"
        + SerializeData(msg.data);
    if (!msg.lines.empty()) {
        out += ",\"";
        out += std::string{kFieldName::kLines};
        out += "\":";
        out += SerializeStringArray(msg.lines);
    }
    out += '}';
    return out;
}

std::string Serialize(const Message& msg) {
    switch (msg.type) {
        case MessageType::kEvent:
            return SerializeDeviceMsg(kTypeStr::kEvent, msg);

        case MessageType::kCommand:
            return SerializeDeviceMsg(kTypeStr::kCommand, msg);

        case MessageType::kSubscribe:
            return std::string{"{\""}
                + std::string{kFieldName::kType} + "\":\""
                + std::string{kTypeStr::kSubscribe} + "\"}";

        case MessageType::kAck:
            return std::string{"{\""}
                + std::string{kFieldName::kType} + "\":\""
                + std::string{kTypeStr::kAck} + "\",\""
                + std::string{kFieldName::kSeq} + "\":"
                + std::to_string(msg.seq) + ",\""
                + std::string{kFieldName::kOk} + "\":"
                + (msg.ok ? "true" : "false")
                + '}';

        case MessageType::kAnnounce:
            return std::string{"{\""}
                + std::string{kFieldName::kType} + "\":\""
                + std::string{kTypeStr::kAnnounce} + "\",\""
                + std::string{kFieldName::kDeviceType} + "\":"
                + std::to_string(msg.device_type) + ",\""
                + std::string{kFieldName::kSubnet} + "\":"
                + std::to_string(msg.subnet) + ",\""
                + std::string{kFieldName::kNodeId} + "\":"
                + std::to_string(msg.node_id) + ",\""
                + std::string{kFieldName::kLinkState} + "\":"
                + std::to_string(msg.link_state)
                + '}';

        default:
            return std::string{R"({")"} + std::string{kFieldName::kType} + R"(":"unknown"})";
    }
}

// ===========================================================================
// JsonLexer character classification helpers (free functions, not class methods,
// so they do not contribute to JsonLexer's class complexity metric)
// ===========================================================================

static bool IsJsonWhitespace(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

static bool IsNumericChar(char c) {
    return std::isdigit(static_cast<unsigned char>(c))
        || c == '.' || c == 'e' || c == 'E' || c == '+' || c == '-';
}

// ===========================================================================
// JsonLexer — low-level token scanning primitives
// ===========================================================================
//
// Handles character-level operations: whitespace skipping, string/number/bool
// parsing, and value-skipping for unknown keys.
// JsonParser derives from this to compose field-level dispatch on top.

class JsonLexer {
protected:
    std::string_view src_;
    size_t           pos_{0};

    [[nodiscard]] char Peek() const {
        return (pos_ < src_.size()) ? src_[pos_] : '\0';
    }

    void Advance() {
        if (pos_ < src_.size()) {
            ++pos_;
        }
    }

    void SkipWs() {
        while (pos_ < src_.size() && IsJsonWhitespace(src_[pos_])) {
            ++pos_;
        }
    }

    bool Expect(char c) {
        if (Peek() != c) {
            return false;
        }
        Advance();
        return true;
    }

    bool ParseString(std::string& out) {
        if (!Expect('"')) {
            return false;
        }
        out.clear();
        while (pos_ < src_.size()) {
            char c = src_[pos_++];
            if (c == '"') {
                return true;
            }
            if (c == '\\') {
                if (pos_ < src_.size()) {
                    out += src_[pos_++];
                }
                continue;
            }
            out += c;
        }
        return false;  // unterminated string
    }

    bool ParseUInt(uint64_t& out) {
        if (pos_ >= src_.size() || !std::isdigit(static_cast<unsigned char>(src_[pos_]))) {
            return false;
        }
        const char* begin = src_.data() + pos_;
        const char* end   = src_.data() + src_.size();
        auto [ptr, ec] = std::from_chars(begin, end, out);
        if (ec != std::errc{}) {
            return false;
        }
        pos_ = static_cast<size_t>(ptr - src_.data());
        return true;
    }

    bool ParseBool(bool& out) {
        if (src_.substr(pos_, 4) == "true") {
            out = true;
            pos_ += 4;
            return true;
        }
        if (src_.substr(pos_, 5) == "false") {
            out = false;
            pos_ += 5;
            return true;
        }
        return false;
    }

    bool ParseByteArray(std::vector<uint8_t>& out) {
        if (!Expect('[')) {
            return false;
        }
        out.clear();
        SkipWs();
        if (Peek() == ']') {
            Advance();
            return true;  // empty array
        }
        while (pos_ < src_.size()) {
            SkipWs();
            uint64_t v{};
            if (!ParseUInt(v)) {
                return false;
            }
            if (v > 255) {
                return false;
            }
            out.push_back(static_cast<uint8_t>(v));
            SkipWs();
            if (Peek() == ']') {
                Advance();
                return true;
            }
            if (!Expect(',')) {
                return false;
            }
        }
        return false;  // unterminated array
    }

    bool ParseStringArray(std::vector<std::string>& out) {
        if (!Expect('[')) {
            return false;
        }
        out.clear();
        SkipWs();
        if (Peek() == ']') {
            Advance();
            return true;  // empty array
        }
        while (pos_ < src_.size()) {
            SkipWs();
            std::string s;
            if (!ParseString(s)) {
                return false;
            }
            out.push_back(std::move(s));
            SkipWs();
            if (Peek() == ']') {
                Advance();
                return true;
            }
            if (!Expect(',')) {
                return false;
            }
        }
        return false;  // unterminated array
    }

    // Skip a quoted string body (opening '"' already consumed).
    void SkipStringBody() {
        while (pos_ < src_.size()) {
            char s = src_[pos_++];
            if (s == '\\') {
                if (pos_ < src_.size()) {
                    ++pos_;
                }
            } else if (s == '"') {
                break;
            }
        }
    }

    // Skip a balanced bracket sequence (opening bracket already consumed).
    bool SkipBalanced(char open_ch, char close_ch) {
        int depth = 1;
        while (pos_ < src_.size() && depth > 0) {
            char ch = src_[pos_++];
            if (ch == open_ch) {
                ++depth;
            } else if (ch == close_ch) {
                --depth;
            } else if (ch == '"') {
                SkipStringBody();
            }
        }
        return depth == 0;
    }

    bool SkipNumber() {
        while (pos_ < src_.size() && IsNumericChar(src_[pos_])) {
            ++pos_;
        }
        return true;
    }

    bool SkipKeywordOrNumber(char c) {
        if (c == 't' && src_.substr(pos_, 4) == "true") {
            pos_ += 4;
            return true;
        }
        if (c == 'f' && src_.substr(pos_, 5) == "false") {
            pos_ += 5;
            return true;
        }
        if (c == 'n' && src_.substr(pos_, 4) == "null") {
            pos_ += 4;
            return true;
        }
        if (std::isdigit(static_cast<unsigned char>(c)) || c == '-') {
            return SkipNumber();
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
            Advance();
            return SkipBalanced('{', '}');
        }
        if (c == '[') {
            Advance();
            return SkipBalanced('[', ']');
        }
        return SkipKeywordOrNumber(c);
    }
};

// ===========================================================================
// JsonParser — field-level dispatch over the fixed protocol schema
// ===========================================================================
//
// Derives from JsonLexer for token primitives; adds per-field and object-level
// parsing for the panja-bridge wire protocol message types.

class JsonParser : private JsonLexer {
public:
    explicit JsonParser(std::string_view src) {
        src_ = src;
        pos_ = 0;
    }

    // Top-level entry: parse a JSON object into a Message.
    // Returns false on any parse error.
    bool ParseObject(Message& out) {
        SkipWs();
        if (!Expect('{')) {
            return false;
        }
        SkipWs();
        if (Peek() == '}') {
            Advance();
            return true;  // empty object
        }
        while (pos_ < src_.size()) {
            SkipWs();
            std::string key;
            if (!ParseString(key)) {
                return false;
            }
            SkipWs();
            if (!Expect(':')) {
                return false;
            }
            SkipWs();
            if (!ParseFieldValue(key, out)) {
                return false;
            }
            SkipWs();
            if (Peek() == '}') {
                Advance();
                return true;
            }
            if (!Expect(',')) {
                return false;
            }
        }
        return false;  // unterminated object
    }

private:
    bool ParseFieldType(Message& out) {
        std::string val;
        if (!ParseString(val)) {
            return false;
        }
        if (val == kTypeStr::kEvent) {
            out.type = MessageType::kEvent;
        } else if (val == kTypeStr::kCommand) {
            out.type = MessageType::kCommand;
        } else if (val == kTypeStr::kSubscribe) {
            out.type = MessageType::kSubscribe;
        } else if (val == kTypeStr::kAck) {
            out.type = MessageType::kAck;
        } else if (val == kTypeStr::kAnnounce) {
            out.type = MessageType::kAnnounce;
        } else {
            return false;  // unknown type
        }
        return true;
    }

    bool ParseFieldUInt8(uint8_t& field) {
        uint64_t v{};
        if (!ParseUInt(v)) {
            return false;
        }
        field = static_cast<uint8_t>(v);
        return true;
    }

    bool ParseFieldUInt32(uint32_t& field) {
        uint64_t v{};
        if (!ParseUInt(v)) {
            return false;
        }
        field = static_cast<uint32_t>(v);
        return true;
    }

    bool ParseFieldValue(const std::string& key, Message& out) {
        if (key == kFieldName::kType) {
            return ParseFieldType(out);
        }
        if (key == kFieldName::kDeviceType) {
            return ParseFieldUInt8(out.device_type);
        }
        if (key == kFieldName::kNodeId) {
            return ParseFieldUInt32(out.node_id);
        }
        if (key == kFieldName::kFunction) {
            return ParseFieldUInt8(out.function);
        }
        if (key == kFieldName::kData) {
            return ParseByteArray(out.data);
        }
        if (key == kFieldName::kSeq) {
            return ParseFieldUInt32(out.seq);
        }
        if (key == kFieldName::kOk) {
            return ParseBool(out.ok);
        }
        if (key == kFieldName::kSubnet) {
            return ParseFieldUInt8(out.subnet);
        }
        if (key == kFieldName::kLinkState) {
            return ParseFieldUInt8(out.link_state);
        }
        if (key == kFieldName::kAction) {
            return ParseString(out.action);
        }
        if (key == kFieldName::kLines) {
            return ParseStringArray(out.lines);
        }
        return SkipValue();  // unknown key — skip
    }
};

// ===========================================================================
// Deserialize
// ===========================================================================

// Returns true if line contains all required fields for event/command messages.
// Uses a simple string search heuristic rather than full re-parse.
static bool HasRequiredEventFields(std::string_view line) {
    // Build quoted field name (e.g. "node_id" → "\"node_id\"") for search.
    auto quoted = [](std::string_view name) {
        return std::string{"\""} + std::string{name} + "\"";
    };
    bool has_node    = (line.find(quoted(kFieldName::kNodeId))     != std::string_view::npos);
    bool has_devtype = (line.find(quoted(kFieldName::kDeviceType)) != std::string_view::npos);
    bool has_data    = (line.find(quoted(kFieldName::kData))       != std::string_view::npos);
    return has_node && has_devtype && has_data;
}

static bool HasRequiredAnnounceFields(std::string_view line) {
    auto quoted = [](std::string_view name) {
        return std::string{"\""} + std::string{name} + "\"";
    };
    bool has_node    = (line.find(quoted(kFieldName::kNodeId))     != std::string_view::npos);
    bool has_devtype = (line.find(quoted(kFieldName::kDeviceType)) != std::string_view::npos);
    bool has_subnet  = (line.find(quoted(kFieldName::kSubnet))     != std::string_view::npos);
    return has_node && has_devtype && has_subnet;
}

std::optional<Message> Deserialize(std::string_view line) {
    if (line.empty()) {
        return std::nullopt;
    }

    Message msg;
    JsonParser parser(line);
    if (!parser.ParseObject(msg)) {
        return std::nullopt;
    }
    if (msg.type == MessageType::kUnknown) {
        return std::nullopt;
    }

    // Validate required fields per message type
    bool is_device_msg = (msg.type == MessageType::kEvent)
                      || (msg.type == MessageType::kCommand && msg.action.empty());
    if (is_device_msg && !HasRequiredEventFields(line)) {
        return std::nullopt;
    }

    if (msg.type == MessageType::kAnnounce && !HasRequiredAnnounceFields(line)) {
        return std::nullopt;
    }

    return msg;
}

} // namespace panja
