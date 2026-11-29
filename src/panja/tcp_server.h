#pragma once

// =============================================================================
// panja/tcp_server.h
// TCP server that accepts connections from the Home Assistant panja_bridge
// Python component and exchanges newline-delimited JSON messages.
//
// Design:
//   • Single listening socket; multiple simultaneous client connections.
//   • Integrates with the same poll() event loop as IpxSocket via Poll().
//   • Incoming bytes are buffered per-client until a '\n' delimiter is found,
//     then the complete JSON line is dispatched to the message callback.
//   • Outgoing messages are sent to all connected clients (broadcast).
//   • Client disconnects are detected in Poll() and handled gracefully.
//
// Thread-safety: none — intended for single-threaded event-loop use.
// =============================================================================

#include "panja/protocol.h"

#include <cstdint>
#include <functional>
#include <stdexcept>
#include <string>
#include <vector>

namespace panja {

// ---------------------------------------------------------------------------
// TcpServer
// ---------------------------------------------------------------------------
class TcpServer {
public:
    /// Callback type invoked when a complete JSON message is received.
    using MessageCallback = std::function<void(const Message&)>;

    TcpServer();
    ~TcpServer();

    // Non-copyable, movable
    TcpServer(const TcpServer&)            = delete;
    TcpServer& operator=(const TcpServer&) = delete;
    TcpServer(TcpServer&&)                 = default;
    TcpServer& operator=(TcpServer&&)      = default;

    // -----------------------------------------------------------------------
    // Setup
    // -----------------------------------------------------------------------

    /// Bind and listen on <addr>:<port>.
    /// Pass port=0 to let the OS pick an ephemeral port; query it with Port().
    /// Throws std::runtime_error on failure.
    /// Must only be called once; throws if already listening.
    void Listen(const std::string& addr, uint16_t port);

    /// Register a callback to be invoked for each received Message.
    /// Only one callback is supported; a second call overwrites the first.
    void SetMessageCallback(MessageCallback cb);

    /// Register a callback invoked whenever a new client is accepted.
    /// The callback receives the file descriptor of the new client so the
    /// caller can send replay / welcome messages directly to that client.
    /// Only one callback is supported; a second call overwrites the first.
    using NewClientCallback = std::function<void(int fd)>;
    void SetNewClientCallback(NewClientCallback cb);

    /// Send msg to a single client identified by fd.  Useful for replaying
    /// state to a newly-connected client without broadcasting to all clients.
    /// Returns false if the send fails; the socket will be cleaned up on the
    /// next Poll().
    bool SendTo(int fd, const Message& msg);

    // -----------------------------------------------------------------------
    // Event loop integration
    // -----------------------------------------------------------------------

    /// Drive the I/O loop: accept new connections, read from all clients,
    /// detect disconnects.  timeout_ms is passed to poll(2).
    /// Should be called repeatedly from the application's main loop.
    void Poll(int timeout_ms);

    // -----------------------------------------------------------------------
    // Output
    // -----------------------------------------------------------------------

    /// Serialize msg and send it to every connected client.
    /// Clients that fail mid-send are closed and removed.
    void Broadcast(const Message& msg);

    // -----------------------------------------------------------------------
    // Observers
    // -----------------------------------------------------------------------

    [[nodiscard]] bool     IsListening()  const;
    [[nodiscard]] uint16_t Port()         const;
    [[nodiscard]] int      ListenFd()     const;
    [[nodiscard]] size_t   ClientCount()  const;

private:
    // -----------------------------------------------------------------------
    // Internal helpers
    // -----------------------------------------------------------------------
    void AcceptPending();
    void ReadClient(size_t idx);
    void RemoveClient(size_t idx);
    void ProcessLine(std::string_view line);

    // -----------------------------------------------------------------------
    // Per-client state
    // -----------------------------------------------------------------------
    struct Client {
        int         fd{-1};
        std::string recv_buf;
    };

    int                    listen_fd_{-1};
    uint16_t               port_{0};
    std::vector<Client>    clients_;
    MessageCallback        callback_;
    NewClientCallback      new_client_callback_;
};

} // namespace panja
