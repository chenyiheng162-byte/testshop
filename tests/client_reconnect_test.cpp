// The GUI's connection to neroshopd has to come back after the daemon was restarted.
// Runs the real Client against a fake daemon on a loopback port.
#include "../src/core/protocol/transport/client.hpp"
#include "../src/core/protocol/rpc/protobuf.hpp"

#include <iostream>
#include <thread>

static int failures = 0;

static void check(bool ok, const char * what) {
    std::cout << (ok ? "PASS " : "FAIL ") << what << std::endl;
    if(!ok) failures++;
}

static int listen_on(uint16_t & port) { // 0 = any free port
    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    sockaddr_in addr = {};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons(port);
    if(::bind(fd, (sockaddr *)&addr, sizeof(addr)) < 0 || ::listen(fd, 4) < 0) { perror("listen"); exit(2); }
    socklen_t length = sizeof(addr);
    getsockname(fd, (sockaddr *)&addr, &length);
    port = ntohs(addr.sin_port);
    return fd;
}

static void answer_one(int connection) {
    uint8_t buffer[4096];
    ssize_t size = ::recv(connection, buffer, sizeof(buffer), 0);
    neroshop::DhtMessage query, reply;
    if(size <= 0 || !query.ParseFromArray(buffer, size)) return;
    reply.mutable_response()->set_tid(query.query().tid());
    std::string data = reply.SerializeAsString();
    ::send(connection, data.data(), data.size(), 0);
}

static bool request_works(neroshop::Client & client, int connection) {
    std::thread daemon(answer_one, connection);
    std::vector<uint8_t> reply;
    client.get("key", reply);
    ::shutdown(connection, SHUT_RD); // ends the daemon thread if nothing was sent
    daemon.join();
    return !reply.empty();
}

int main() {
    uint16_t port = 0;
    int server = listen_on(port);
    neroshop::Client client;
    check(client.connect(port, "127.0.0.1"), "connects");
    int connection = ::accept(server, nullptr, nullptr);
    check(client.reconnect_if_lost(port, "127.0.0.1") && client.is_connected(), "an idle connection is kept");

    // The daemon stops while the client is idle
    ::close(connection);
    ::close(server);
    check(!client.reconnect_if_lost(port, "127.0.0.1"), "no reconnect while the daemon is down");
    check(!client.is_connected(), "the loss is noticed without a request");

    // It starts again
    server = listen_on(port);
    check(client.reconnect_if_lost(port, "127.0.0.1"), "reconnects");
    check(client.is_connected(), "is connected again");
    connection = ::accept(server, nullptr, nullptr);
    check(request_works(client, connection), "a request is answered again");
    ::close(connection);

    // reconnect() on its own, as declared in client.hpp
    check(client.reconnect(port, "127.0.0.1"), "reconnect() opens a new connection");
    connection = ::accept(server, nullptr, nullptr);
    check(request_works(client, connection), "a request works after reconnect()");
    ::close(connection);
    ::close(server);

    std::cout << failures << " failed" << std::endl;
    return failures ? 1 : 0;
}
