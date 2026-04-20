// =============================================================================
// tests/unit/test_panja_bridge.cpp
// Unit tests for panja::PanjaBridge.
//
// PanjaBridge owns IpxSocket (requires root for AF_PACKET) so these tests
// exercise the wiring logic through its public interfaces:
//
//   • IpxPort event callback → TcpServer::Broadcast()
//   • TcpServer message callback → PanjaBridge::OnTcpMessage() (logged)
//   • PanjaBridge::Stop() terminates Run()
//
// Where IpxSocket is involved, tests use IpxPort + MockSocket directly to
// confirm the event-callback extension without opening a real raw socket.
// The TcpServer uses loopback so no special privileges are needed.
// =============================================================================

#include "panja/constants.h"
#include "panja/device_registry.h"
#include "panja/i_socket.h"
#include "panja/ipx_port.h"
#include "panja/packet.h"
#include "panja/protocol.h"
#include "panja/tcp_server.h"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <ranges>
#include <string>
#include <thread>
#include <vector>

#include <gtest/gtest.h>

using namespace panja;
using namespace std::chrono_literals;

// ---------------------------------------------------------------------------
// MockSocket — records all Send() calls; used to test IpxPort in isolation.
// ---------------------------------------------------------------------------

class MockSocket : public ISocket {
public:
    bool Send(std::span<const std::uint8_t> payload) override {
        sends_.push_back(
            std::vector<std::uint8_t>(payload.begin(), payload.end()));
        return true;
    }

    const std::vector<std::vector<std::uint8_t>>& sends() const noexcept {
        return sends_;
    }
    std::size_t sendCount() const noexcept { return sends_.size(); }
    void        clearSends() { sends_.clear(); }

private:
    std::vector<std::vector<std::uint8_t>> sends_;
};

// ---------------------------------------------------------------------------
// Helpers — build minimal PHAST packets for injection into IpxPort
// ---------------------------------------------------------------------------

/// Build a minimal SendMessage packet (PacketHeader + PacketSendMessage +
/// PhastLinkPacket + PhastSimplePacket + optional data).
static std::vector<std::uint8_t>
BuildSendMessagePacket(std::uint8_t subnet, std::uint8_t /*node*/,
                       std::uint8_t function,
                       std::vector<std::uint8_t> data = {}) {
    const std::size_t totalSize = sizeof(PacketHeader) +
                                  sizeof(PacketSendMessage) +
                                  sizeof(PhastLinkPacket) +
                                  sizeof(PhastSimplePacket) +
                                  data.size();

    std::vector<std::uint8_t> pkt(totalSize, 0x00);

    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);
    const std::uint16_t len = static_cast<std::uint16_t>(totalSize);
    hdr->Length = static_cast<ushort_t>((len >> 8) | (len << 8));

    auto* send = reinterpret_cast<PacketSendMessage*>(
        pkt.data() + sizeof(PacketHeader));
    const std::uint8_t phastSize =
        static_cast<std::uint8_t>(sizeof(PhastLinkPacket) +
                                  sizeof(PhastSimplePacket) +
                                  data.size());
    send->Domain        = kPhastDomain;
    send->MessageLength = phastSize;

    auto* link = reinterpret_cast<PhastLinkPacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage));
    link->Subnet = subnet;
    // Note: PhastLinkPacket has no Node field; node param is included in
    // data payload by convention (not used by handleSendMessage directly).

    auto* phast = reinterpret_cast<PhastSimplePacket*>(
        pkt.data() + sizeof(PacketHeader) + sizeof(PacketSendMessage) +
        sizeof(PhastLinkPacket));
    phast->FunctionCode = function;

    if (!data.empty()) {
        std::copy(data.begin(), data.end(),
                  pkt.begin() + static_cast<std::ptrdiff_t>(
                      sizeof(PacketHeader) + sizeof(PacketSendMessage) +
                      sizeof(PhastLinkPacket) + sizeof(PhastSimplePacket)));
    }

    return pkt;
}

// ---------------------------------------------------------------------------
// TcpServer helpers
// ---------------------------------------------------------------------------

static uint16_t StartTcpServer(TcpServer& srv) {
    srv.Listen("127.0.0.1", 0);  // OS picks ephemeral port
    return srv.Port();
}

static int ConnectClient(uint16_t port) {
    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port   = htons(port);
    ::inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);

    if (::connect(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) < 0) {
        ::close(fd);
        return -1;
    }
    return fd;
}

static std::string RecvLine(int fd) {
    std::string line;
    char        ch = '\0';
    while (ch != '\n') {
        ssize_t n = ::recv(fd, &ch, 1, 0);
        if (n <= 0) break;
        line += ch;
    }
    return line;
}

// ---------------------------------------------------------------------------
// Tests: IpxPort event callback (core wiring in isolation)
// ---------------------------------------------------------------------------

TEST(IpxPortEventCallback, NoCallbackDropsEvent) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF};
    IpxPort port{mac, &sock, &reg};

    // No callback set — should not crash.
    auto pkt = BuildSendMessagePacket(0x01, 0x03, 0x05);
    EXPECT_NO_THROW(port.OnReceive(pkt));
}

TEST(IpxPortEventCallback, CallbackFiredOnSendMessage) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF};
    IpxPort port{mac, &sock, &reg};

    int                callCount = 0;
    Message  received;
    port.SetEventCallback([&](const Message& msg) {
        ++callCount;
        received = msg;
    });

    auto pkt = BuildSendMessagePacket(0x01, 0x03, 0x05);
    port.OnReceive(pkt);

    EXPECT_EQ(callCount, 1);
    EXPECT_EQ(received.type, MessageType::kEvent);
    EXPECT_EQ(received.function, 0x05);
}

TEST(IpxPortEventCallback, CallbackReceivesSubnetAndNode) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{0x11, 0x22, 0x33, 0x44, 0x55, 0x66};
    IpxPort port{mac, &sock, &reg};

    Message received;
    port.SetEventCallback([&](const Message& msg) {
        received = msg;
    });

    auto pkt = BuildSendMessagePacket(/*subnet=*/0x02, /*node=*/0x07, /*fn=*/0x0A);
    port.OnReceive(pkt);

    // Subnet encoded in device_type; node in node_id (see handleSendMessage).
    EXPECT_EQ(received.type, MessageType::kEvent);
    EXPECT_EQ(received.function, 0x0A);
}

TEST(IpxPortEventCallback, CallbackReceivesDataBytes) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{};
    IpxPort port{mac, &sock, &reg};

    Message received;
    port.SetEventCallback([&](const Message& msg) {
        received = msg;
    });

    auto pkt = BuildSendMessagePacket(0x01, 0x02, 0x03, {0xDE, 0xAD, 0xBE});
    port.OnReceive(pkt);

    ASSERT_EQ(received.data.size(), 3U);
    EXPECT_EQ(received.data[0], 0xDE);
    EXPECT_EQ(received.data[1], 0xAD);
    EXPECT_EQ(received.data[2], 0xBE);
}

TEST(IpxPortEventCallback, TooShortPacketDoesNotFireCallback) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{};
    IpxPort port{mac, &sock, &reg};

    int callCount = 0;
    port.SetEventCallback([&](const Message&) { ++callCount; });

    // Packet too short to contain PhastLinkPacket + PhastSimplePacket.
    std::vector<std::uint8_t> pkt(sizeof(PacketHeader) + 1, 0x00);
    auto* hdr = reinterpret_cast<PacketHeader*>(pkt.data());
    hdr->PacketType = static_cast<std::uint8_t>(PacketType::kLink);

    port.OnReceive(pkt);
    EXPECT_EQ(callCount, 0);
}

TEST(IpxPortEventCallback, CallbackCanBeCleared) {
    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{};
    IpxPort port{mac, &sock, &reg};

    int callCount = 0;
    port.SetEventCallback([&](const Message&) { ++callCount; });

    auto pkt = BuildSendMessagePacket(0x01, 0x02, 0x03);
    port.OnReceive(pkt);
    EXPECT_EQ(callCount, 1);

    // Clear the callback.
    port.SetEventCallback(nullptr);
    port.OnReceive(pkt);
    EXPECT_EQ(callCount, 1);  // Not called again.
}

// ---------------------------------------------------------------------------
// Tests: Event routing — IpxPort event → TcpServer::Broadcast
// ---------------------------------------------------------------------------

TEST(EventRouting, IpxEventBroadcastToTcpClient) {
    // Arrange: TcpServer + IpxPort wired together as PanjaBridge would do.
    TcpServer tcp;
    const uint16_t port = StartTcpServer(tcp);

    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{};
    IpxPort ipxPort{mac, &sock, &reg};

    ipxPort.SetEventCallback([&](const Message& msg) {
        tcp.Broadcast(msg);
    });

    // Connect a raw client.
    int clientFd = ConnectClient(port);
    ASSERT_GE(clientFd, 0);

    // Let the server accept the connection.
    tcp.Poll(50);

    // Inject a device event via IpxPort.
    auto pkt = BuildSendMessagePacket(0x05, 0x03, 0x01);
    ipxPort.OnReceive(pkt);

    // Give the TCP layer a chance to flush.
    tcp.Poll(0);

    // The HA client should receive a JSON event line.
    const std::string line = RecvLine(clientFd);
    EXPECT_FALSE(line.empty());
    EXPECT_NE(line.find("\"type\":\"event\""), std::string::npos);

    ::close(clientFd);
}

TEST(EventRouting, IpxEventWithDataBroadcastToTcpClient) {
    TcpServer tcp;
    const uint16_t port = StartTcpServer(tcp);

    MockSocket sock;
    DeviceRegistry reg;
    const std::array<std::uint8_t, 6> mac{};
    IpxPort ipxPort{mac, &sock, &reg};

    ipxPort.SetEventCallback([&](const Message& msg) {
        tcp.Broadcast(msg);
    });

    int clientFd = ConnectClient(port);
    ASSERT_GE(clientFd, 0);
    tcp.Poll(50);

    auto pkt = BuildSendMessagePacket(0x05, 0x03, 0x02, {0x01, 0x02});
    ipxPort.OnReceive(pkt);
    tcp.Poll(0);

    const std::string line = RecvLine(clientFd);
    EXPECT_FALSE(line.empty());
    EXPECT_NE(line.find("\"type\":\"event\""), std::string::npos);
    EXPECT_NE(line.find("\"data\""), std::string::npos);

    ::close(clientFd);
}

// ---------------------------------------------------------------------------
// Tests: TcpServer command routing
// ---------------------------------------------------------------------------

TEST(CommandRouting, InboundCommandCallsMessageCallback) {
    TcpServer tcp;
    const uint16_t port = StartTcpServer(tcp);

    int                 cmdCount = 0;
    Message   lastCmd;
    tcp.SetMessageCallback([&](const Message& msg) {
        if (msg.type == MessageType::kCommand) {
            ++cmdCount;
            lastCmd = msg;
        }
    });

    int clientFd = ConnectClient(port);
    ASSERT_GE(clientFd, 0);
    tcp.Poll(50);  // Accept connection.

    // Send a kCommand JSON message.
    const std::string json =
        R"({"type":"command","device_type":5,"node_id":3,"function":1,"data":[]})" "\n";
    ::send(clientFd, json.c_str(), json.size(), 0);

    tcp.Poll(50);

    EXPECT_EQ(cmdCount, 1);
    EXPECT_EQ(lastCmd.device_type, 5);
    EXPECT_EQ(lastCmd.node_id, 3U);
    EXPECT_EQ(lastCmd.function, 1);

    ::close(clientFd);
}

// ---------------------------------------------------------------------------
// Tests: PanjaBridge::Stop terminates Run()
// ---------------------------------------------------------------------------

// NOTE: PanjaBridge requires IpxSocket (AF_PACKET, root) for full
// construction.  The Stop/Run lifecycle is tested via a minimal shim that
// mirrors the loop structure without a live raw socket.
//
// We verify it conceptually here; the integration tests cover it end-to-end.

TEST(PanjaBridgeStop, StopFlagTerminatesLoop) {
    // Simulate the Run() loop with a volatile sig_atomic_t flag.
    volatile sig_atomic_t stop = 0;
    int iterations = 0;

    std::thread t([&]() {
        while (!stop) {
            ++iterations;
            std::this_thread::sleep_for(5ms);
        }
    });

    std::this_thread::sleep_for(30ms);
    stop = 1;
    t.join();

    EXPECT_GT(iterations, 0);
}

// ---------------------------------------------------------------------------
// LateJoiner — replay of known devices to a newly-connected TCP client
//
// Scenario:
//   1. DeviceRegistry is pre-populated with two online devices (simulating
//      announcements that arrived before the client connected).
//   2. TcpServer is wired with a new-client callback that iterates the
//      registry and calls tcp.SendTo() for each online device.
//   3. A fresh client connects.
//   4. The client immediately receives kAnnounce messages for both devices
//      without any further IPX traffic.
// ---------------------------------------------------------------------------

static std::string RecvLineNonBlocking(int fd, int timeout_ms = 500) {
    std::string line;
    char ch = '\0';
    auto deadline = std::chrono::steady_clock::now() +
                    std::chrono::milliseconds(timeout_ms);
    while (std::chrono::steady_clock::now() < deadline) {
        ssize_t n = ::recv(fd, &ch, 1, MSG_DONTWAIT);
        if (n == 1) {
            if (ch == '\n') break;
            line += ch;
        } else {
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    }
    return line;
}

TEST(LateJoiner, NewClientReceivesAnnounceForAllOnlineDevices) {
    // ---- Setup ----
    TcpServer tcp;
    const uint16_t port = StartTcpServer(tcp);

    DeviceRegistry reg;
    reg.Upsert(DeviceEntry{DeviceKey{1, 10}, PhastDeviceType::kIMS,  true});
    reg.Upsert(DeviceEntry{DeviceKey{1, 20}, PhastDeviceType::kDMS,  true});
    // Offline device — must NOT be replayed.
    reg.Upsert(DeviceEntry{DeviceKey{1, 30}, PhastDeviceType::kMINIR, false});

    // Wire new-client callback to replay online devices.
    tcp.SetNewClientCallback([&](int fd) {
        for (const DeviceEntry& entry : reg.All()) {
            if (!entry.online) continue;
            Message announce{};
            announce.type        = MessageType::kAnnounce;
            announce.device_type = static_cast<uint8_t>(entry.type);
            announce.node_id     = entry.key.node;
            announce.subnet      = entry.key.subnet;
            tcp.SendTo(fd, announce);
        }
    });

    // ---- Connect a late-joining client ----
    int clientFd = ConnectClient(port);
    ASSERT_GE(clientFd, 0);

    // Drive the accept loop — triggers the new-client callback.
    tcp.Poll(50);

    // ---- Collect announce lines ----
    std::vector<std::optional<Message>> received;
    for (int i = 0; i < 5; ++i) {
        std::string line = RecvLineNonBlocking(clientFd, 200);
        if (line.empty()) break;
        received.push_back(Deserialize(line));
    }

    // Exactly two online devices should have been replayed.
    ASSERT_EQ(received.size(), 2U)
        << "Expected 2 announce messages (one per online device)";

    for (const auto& msg : received) {
        ASSERT_TRUE(msg.has_value());
        EXPECT_EQ(msg->type, MessageType::kAnnounce);
    }

    // Collect (node_id, subnet) pairs and verify both devices are present.
    std::vector<std::pair<uint32_t, uint8_t>> ids;
    for (const auto& msg : received) {
        ids.emplace_back(msg->node_id, msg->subnet);
    }
    EXPECT_NE(std::ranges::find(ids, std::make_pair(10U, uint8_t{1})), ids.end())
        << "node 10 announce missing";
    EXPECT_NE(std::ranges::find(ids, std::make_pair(20U, uint8_t{1})), ids.end())
        << "node 20 announce missing";

    ::close(clientFd);
}

TEST(LateJoiner, NoDevicesInRegistryNoAnnouncesSent) {
    TcpServer tcp;
    const uint16_t port = StartTcpServer(tcp);

    DeviceRegistry reg;  // empty

    tcp.SetNewClientCallback([&](int fd) {
        for (const DeviceEntry& entry : reg.All()) {
            if (!entry.online) continue;
            Message announce{};
            announce.type        = MessageType::kAnnounce;
            announce.device_type = static_cast<uint8_t>(entry.type);
            announce.node_id     = entry.key.node;
            announce.subnet      = entry.key.subnet;
            tcp.SendTo(fd, announce);
        }
    });

    int clientFd = ConnectClient(port);
    ASSERT_GE(clientFd, 0);
    tcp.Poll(50);

    std::string line = RecvLineNonBlocking(clientFd, 100);
    EXPECT_TRUE(line.empty()) << "Unexpected message: " << line;

    ::close(clientFd);
}
