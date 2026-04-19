// =============================================================================
// tests/unit/test_tcp_server.cpp
// Unit tests for panja::TcpServer.
//
// Tests use loopback connections so no special privileges are required.
// Each test creates a TcpServer, connects a raw POSIX client socket, and
// exercises the server's send/receive behaviour.
// =============================================================================

#include "panja/tcp_server.h"
#include "panja/protocol.h"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <array>
#include <chrono>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include <gtest/gtest.h>

namespace panja::test {

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/// Bind a TcpServer to an ephemeral port and return the port chosen.
static uint16_t StartServer(TcpServer& srv) {
    srv.Listen("127.0.0.1", 0);  // port 0 = OS picks ephemeral
    return srv.Port();
}

/// Connect a raw client socket to 127.0.0.1:<port>.
/// Returns the connected fd or -1 on failure.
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

/// Send a newline-terminated string through fd.
static void ClientSend(int fd, std::string_view line) {
    std::string buf(line);
    buf += '\n';
    ::send(fd, buf.data(), buf.size(), 0);
}

/// Read bytes from fd until a '\n' is found or timeout (1 s).
/// Returns the line WITHOUT the trailing newline.
static std::string ClientReadLine(int fd) {
    std::string result;
    char ch{};
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
    while (std::chrono::steady_clock::now() < deadline) {
        ssize_t n = ::recv(fd, &ch, 1, MSG_DONTWAIT);
        if (n == 1) {
            if (ch == '\n') break;
            result += ch;
        } else {
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    }
    return result;
}

/// Drive the server's Poll() loop for up to <ms> milliseconds.
static void PollFor(TcpServer& srv, int ms) {
    auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    while (std::chrono::steady_clock::now() < deadline) {
        srv.Poll(10);
    }
}

// ---------------------------------------------------------------------------
// Construction / Listen
// ---------------------------------------------------------------------------

TEST(TcpServer, DefaultConstructed) {
    TcpServer srv;
    EXPECT_EQ(srv.Port(), 0U);
    EXPECT_FALSE(srv.IsListening());
}

TEST(TcpServer, ListenBindsPort) {
    TcpServer srv;
    srv.Listen("127.0.0.1", 0);
    EXPECT_TRUE(srv.IsListening());
    EXPECT_GT(srv.Port(), 0U);
}

TEST(TcpServer, ListenTwiceThrows) {
    TcpServer srv;
    srv.Listen("127.0.0.1", 0);
    EXPECT_THROW(srv.Listen("127.0.0.1", 0), std::runtime_error);
}

TEST(TcpServer, InvalidAddressThrows) {
    TcpServer srv;
    EXPECT_THROW(srv.Listen("999.999.999.999", 0), std::runtime_error);
}

// ---------------------------------------------------------------------------
// Poll — accepts incoming connection
// ---------------------------------------------------------------------------

TEST(TcpServer, PollAcceptsClient) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);

    // Poll once so server can accept
    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 1U);

    ::close(client);
}

TEST(TcpServer, PollAcceptsMultipleClients) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int c1 = ConnectClient(port);
    int c2 = ConnectClient(port);
    ASSERT_GE(c1, 0);
    ASSERT_GE(c2, 0);

    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 2U);

    ::close(c1);
    ::close(c2);
}

// ---------------------------------------------------------------------------
// Disconnect handling — client close doesn't crash server
// ---------------------------------------------------------------------------

TEST(TcpServer, ClientDisconnectDecreasesCount) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);

    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 1U);

    ::close(client);

    // Allow server to detect disconnect
    PollFor(srv, 100);
    EXPECT_EQ(srv.ClientCount(), 0U);
}

TEST(TcpServer, ServerContinuesAfterClientDisconnect) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    // Connect and immediately disconnect
    {
        int client = ConnectClient(port);
        ASSERT_GE(client, 0);
        PollFor(srv, 50);
        ::close(client);
        PollFor(srv, 100);
    }
    EXPECT_EQ(srv.ClientCount(), 0U);

    // Connect again — server must still accept
    int client2 = ConnectClient(port);
    ASSERT_GE(client2, 0);
    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 1U);

    ::close(client2);
}

// ---------------------------------------------------------------------------
// Receive — server reads newline-delimited JSON
// ---------------------------------------------------------------------------

TEST(TcpServer, ReceivesLineFromClient) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    std::vector<Message> received;
    srv.SetMessageCallback([&](const Message& m) {
        received.push_back(m);
    });

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);

    PollFor(srv, 50);  // accept

    ClientSend(client, R"({"type":"subscribe"})");
    PollFor(srv, 100);  // read message

    EXPECT_EQ(received.size(), 1U);
    if (!received.empty()) {
        EXPECT_EQ(received[0].type, MessageType::kSubscribe);
    }

    ::close(client);
}

TEST(TcpServer, ReceivesCommandMessage) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    std::vector<Message> received;
    srv.SetMessageCallback([&](const Message& m) {
        received.push_back(m);
    });

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);
    PollFor(srv, 50);

    ClientSend(client, R"({"type":"command","device_type":5,"node_id":3,"function":1,"data":[42]})");
    PollFor(srv, 100);

    ASSERT_EQ(received.size(), 1U);
    EXPECT_EQ(received[0].type, MessageType::kCommand);
    EXPECT_EQ(received[0].device_type, 5U);
    EXPECT_EQ(received[0].node_id, 3U);
    EXPECT_EQ(received[0].function, 1U);
    ASSERT_EQ(received[0].data.size(), 1U);
    EXPECT_EQ(received[0].data[0], 42U);

    ::close(client);
}

TEST(TcpServer, InvalidJsonIsIgnored) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    std::vector<Message> received;
    srv.SetMessageCallback([&](const Message& m) {
        received.push_back(m);
    });

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);
    PollFor(srv, 50);

    ClientSend(client, "not json at all");
    PollFor(srv, 100);

    EXPECT_EQ(received.size(), 0U);  // bad JSON silently dropped

    ::close(client);
}

// ---------------------------------------------------------------------------
// Broadcast — server sends to all connected clients
// ---------------------------------------------------------------------------

TEST(TcpServer, BroadcastSendsToAllClients) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int c1 = ConnectClient(port);
    int c2 = ConnectClient(port);
    ASSERT_GE(c1, 0);
    ASSERT_GE(c2, 0);

    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 2U);

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 5;
    msg.node_id     = 1;
    msg.function    = 0;
    msg.data        = {1};
    srv.Broadcast(msg);

    PollFor(srv, 50);

    std::string line1 = ClientReadLine(c1);
    std::string line2 = ClientReadLine(c2);

    EXPECT_FALSE(line1.empty());
    EXPECT_FALSE(line2.empty());

    auto p1 = Deserialize(line1);
    auto p2 = Deserialize(line2);

    ASSERT_TRUE(p1.has_value());
    ASSERT_TRUE(p2.has_value());
    EXPECT_EQ(p1->type, MessageType::kEvent);
    EXPECT_EQ(p2->type, MessageType::kEvent);

    ::close(c1);
    ::close(c2);
}

TEST(TcpServer, BroadcastWithNoClientsDoesNotCrash) {
    TcpServer srv;
    StartServer(srv);

    Message msg;
    msg.type = MessageType::kEvent;
    EXPECT_NO_THROW(srv.Broadcast(msg));
}

TEST(TcpServer, BroadcastMessageIsNewlineTerminated) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);
    PollFor(srv, 50);

    Message msg;
    msg.type        = MessageType::kEvent;
    msg.device_type = 1;
    msg.node_id     = 1;
    msg.function    = 0;
    srv.Broadcast(msg);
    PollFor(srv, 50);

    // Read raw bytes to confirm '\n' terminator
    std::string raw;
    char ch{};
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(1);
    while (std::chrono::steady_clock::now() < deadline) {
        ssize_t n = ::recv(client, &ch, 1, MSG_DONTWAIT);
        if (n == 1) {
            raw += ch;
            if (ch == '\n') break;
        } else {
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
    }
    EXPECT_EQ(raw.back(), '\n');

    ::close(client);
}

// ---------------------------------------------------------------------------
// Poll — fd returned is usable in poll()/select() by caller
// ---------------------------------------------------------------------------

TEST(TcpServer, ListenFdIsValid) {
    TcpServer srv;
    StartServer(srv);
    EXPECT_GE(srv.ListenFd(), 0);
}

// ---------------------------------------------------------------------------
// SetNewClientCallback — fired once per accepted connection
// ---------------------------------------------------------------------------

TEST(TcpServer, NewClientCallbackFiredOnConnect) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    std::vector<int> accepted_fds;
    srv.SetNewClientCallback([&](int fd) {
        accepted_fds.push_back(fd);
    });

    int client = ConnectClient(port);
    ASSERT_GE(client, 0);

    PollFor(srv, 50);

    EXPECT_EQ(accepted_fds.size(), 1U);
    EXPECT_GE(accepted_fds[0], 0);

    ::close(client);
}

TEST(TcpServer, NewClientCallbackFiredForEachConnection) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    int callback_count = 0;
    srv.SetNewClientCallback([&](int /*fd*/) {
        ++callback_count;
    });

    int c1 = ConnectClient(port);
    int c2 = ConnectClient(port);
    ASSERT_GE(c1, 0);
    ASSERT_GE(c2, 0);

    PollFor(srv, 50);

    EXPECT_EQ(callback_count, 2);

    ::close(c1);
    ::close(c2);
}

// ---------------------------------------------------------------------------
// SendTo — sends a message to a single client fd
// ---------------------------------------------------------------------------

TEST(TcpServer, SendToDeliversMsgToSingleClient) {
    TcpServer srv;
    uint16_t port = StartServer(srv);

    // Set up callback to capture the new client's fd
    int new_fd = -1;
    srv.SetNewClientCallback([&](int fd) {
        new_fd = fd;
    });

    int c1 = ConnectClient(port);
    int c2 = ConnectClient(port);
    ASSERT_GE(c1, 0);
    ASSERT_GE(c2, 0);

    PollFor(srv, 50);
    EXPECT_EQ(srv.ClientCount(), 2U);

    // Send only to the last accepted client
    ASSERT_GE(new_fd, 0);
    Message msg;
    msg.type        = MessageType::kAnnounce;
    msg.device_type = 7;
    msg.node_id     = 4;
    msg.subnet      = 2;
    srv.SendTo(new_fd, msg);

    // c2 (most recently accepted) should receive the message
    std::string line = ClientReadLine(c2);
    EXPECT_FALSE(line.empty());
    auto parsed = Deserialize(line);
    ASSERT_TRUE(parsed.has_value());
    EXPECT_EQ(parsed->type, MessageType::kAnnounce);
    EXPECT_EQ(parsed->device_type, 7U);
    EXPECT_EQ(parsed->node_id, 4U);
    EXPECT_EQ(parsed->subnet, 2U);

    // c1 must NOT receive anything
    std::string line1 = ClientReadLine(c1);
    EXPECT_TRUE(line1.empty());

    ::close(c1);
    ::close(c2);
}

} // namespace panja::test
