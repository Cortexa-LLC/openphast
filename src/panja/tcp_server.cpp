// =============================================================================
// panja/tcp_server.cpp
// TCP server for the panja-bridge ↔ Home Assistant IPC channel.
// =============================================================================

#include "panja/tcp_server.h"

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cerrno>
#include <cstring>
#include <stdexcept>
#include <string>

namespace panja {

// ---------------------------------------------------------------------------
// Helper: set O_NONBLOCK on a file descriptor
// ---------------------------------------------------------------------------
static void SetNonBlocking(int fd) {
    int flags = ::fcntl(fd, F_GETFL, 0);
    if (flags < 0) {
        flags = 0;
    }
    ::fcntl(fd, F_SETFL, flags | O_NONBLOCK);
}

// ---------------------------------------------------------------------------
// Constructor / Destructor
// ---------------------------------------------------------------------------

TcpServer::TcpServer() = default;

TcpServer::~TcpServer() {
    for (auto& c : clients_) {
        if (c.fd >= 0) {
            ::close(c.fd);
        }
    }
    if (listen_fd_ >= 0) {
        ::close(listen_fd_);
    }
}

// ---------------------------------------------------------------------------
// Listen
// ---------------------------------------------------------------------------

void TcpServer::Listen(const std::string& addr, uint16_t port) {
    if (listen_fd_ >= 0)
        throw std::runtime_error("TcpServer: already listening");

    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0)
        throw std::runtime_error(std::string("TcpServer: socket(): ") + std::strerror(errno));
    SetNonBlocking(fd);

    // Allow rapid restart
    int one = 1;
    ::setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_port   = htons(port);
    if (::inet_pton(AF_INET, addr.c_str(), &sa.sin_addr) != 1) {
        ::close(fd);
        throw std::runtime_error("TcpServer: invalid address: " + addr);
    }

    if (::bind(fd, reinterpret_cast<sockaddr*>(&sa), sizeof(sa)) < 0) {
        ::close(fd);
        throw std::runtime_error(std::string("TcpServer: bind(): ") + std::strerror(errno));
    }

    if (::listen(fd, /*backlog=*/16) < 0) {
        ::close(fd);
        throw std::runtime_error(std::string("TcpServer: listen(): ") + std::strerror(errno));
    }

    // Discover the actual port (important when port=0 was requested)
    sockaddr_in bound{};
    socklen_t   len = sizeof(bound);
    if (::getsockname(fd, reinterpret_cast<sockaddr*>(&bound), &len) == 0)
        port_ = ntohs(bound.sin_port);
    else
        port_ = port;

    listen_fd_ = fd;
}

// ---------------------------------------------------------------------------
// SetMessageCallback
// ---------------------------------------------------------------------------

void TcpServer::SetMessageCallback(MessageCallback cb) {
    callback_ = std::move(cb);
}

// ---------------------------------------------------------------------------
// Poll
// ---------------------------------------------------------------------------

void TcpServer::Poll(int timeout_ms) {
    if (listen_fd_ < 0) {
        return;
    }

    // Build pollfd array: [listen_fd, client_0, client_1, ...]
    const size_t n_clients = clients_.size();
    std::vector<pollfd> fds;
    fds.reserve(1 + n_clients);

    fds.push_back({listen_fd_, POLLIN, 0});
    for (const auto& c : clients_)
        fds.push_back({c.fd, POLLIN, 0});

    int rc = ::poll(fds.data(), static_cast<nfds_t>(fds.size()), timeout_ms);
    if (rc <= 0) {
        return;
    }

    // Check listen socket first
    if (fds[0].revents & POLLIN)
        AcceptPending();

    // Check clients in reverse order so removal by index is safe
    // Note: clients_ may have grown if AcceptPending() was called, but we only
    // iterate up to n_clients (the count before poll).
    for (size_t i = n_clients; i > 0; --i) {
        size_t idx = i - 1;
        if (idx >= clients_.size()) {
            continue;  // safety check
        }

        short revents = fds[1 + idx].revents;
        if (revents & (POLLIN | POLLHUP | POLLERR))
            ReadClient(idx);
    }
}

// ---------------------------------------------------------------------------
// Broadcast
// ---------------------------------------------------------------------------

void TcpServer::Broadcast(const Message& msg) {
    if (clients_.empty()) {
        return;
    }

    std::string line = Serialize(msg);
    line += '\n';

    // Iterate in reverse so we can safely erase failed clients
    for (size_t i = clients_.size(); i > 0; --i) {
        size_t idx = i - 1;
        int fd = clients_[idx].fd;
        ssize_t sent = ::send(fd, line.data(), line.size(), MSG_NOSIGNAL);
        if (sent < 0) {
            RemoveClient(idx);
        }
    }
}

// ---------------------------------------------------------------------------
// Observers
// ---------------------------------------------------------------------------

bool     TcpServer::IsListening()  const {
    return listen_fd_ >= 0;
}
uint16_t TcpServer::Port()         const {
    return port_;
}
int      TcpServer::ListenFd()     const {
    return listen_fd_;
}
size_t   TcpServer::ClientCount()  const {
    return clients_.size();
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

void TcpServer::AcceptPending() {
    while (true) {
        sockaddr_in peer{};
        socklen_t   len = sizeof(peer);
        int cfd = ::accept(listen_fd_,
                           reinterpret_cast<sockaddr*>(&peer),
                           &len);
        if (cfd < 0) {
            break;  // EAGAIN / EWOULDBLOCK — no more pending connections
        }
        SetNonBlocking(cfd);
        clients_.push_back({cfd, {}});
    }
}

void TcpServer::ReadClient(size_t idx) {
    static constexpr int kBufSize = 4096;
    char buf[kBufSize];

    Client& client = clients_[idx];
    ssize_t n = ::recv(client.fd, buf, kBufSize, 0);

    if (n <= 0) {
        // n == 0  → peer closed connection
        // n <  0  → EAGAIN (no data) or real error
        if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK))
            RemoveClient(idx);
        return;
    }

    client.recv_buf.append(buf, static_cast<size_t>(n));

    // Dispatch all complete lines
    std::string& rbuf = client.recv_buf;
    size_t start = 0;
    while (true) {
        size_t nl = rbuf.find('\n', start);
        if (nl == std::string::npos) {
            break;
        }

        std::string_view line{rbuf.data() + start, nl - start};
        if (!line.empty())
            ProcessLine(line);

        start = nl + 1;
    }
    rbuf.erase(0, start);  // consume processed bytes
}

void TcpServer::RemoveClient(size_t idx) {
    ::close(clients_[idx].fd);
    clients_.erase(clients_.begin() + static_cast<ptrdiff_t>(idx));
}

void TcpServer::ProcessLine(std::string_view line) {
    auto msg = Deserialize(line);
    if (!msg.has_value()) {
        return;      // silently drop invalid JSON
    }
    if (callback_) {
        callback_(*msg);
    }
}

} // namespace panja
