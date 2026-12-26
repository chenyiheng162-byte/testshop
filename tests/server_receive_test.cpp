// The real Server, as neroshopd uses it for requests from the GUI, gets requests that are
// larger than one recv(), split into pieces, or queued one behind another. No daemon or network needed.
#include "../src/core/protocol/transport/client.hpp"
#include "../src/core/protocol/transport/server.hpp"
#include "message.pb.h"
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cerrno>
#include <iostream>
#include <thread>

static std::string put_request(const std::string& tid, size_t value_size) {
    neroshop::DhtMessage msg;
    msg.mutable_query()->set_query("put");
    msg.mutable_query()->set_tid(tid);
    (*msg.mutable_query()->mutable_args())["value"] = std::string(value_size, 'x');
    return msg.SerializeAsString();
}
static void write_all(int fd, const std::string& s) { ::send(fd, s.data(), s.size(), MSG_NOSIGNAL); }
static void pause_ms(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

// Reads like the loop in ipc_server() until a whole request or nothing more arrives
static std::string next_request(neroshop::Server& server) {
    for (int attempt = 0; attempt < 100; attempt++) {
        std::vector<uint8_t> request;
        ssize_t n = server.receive(request);
        if (n == -1 && (errno == EAGAIN || errno == EWOULDBLOCK)) { pause_ms(10); continue; }
        if (n <= 0) break;
        neroshop::DhtMessage msg;
        if (!msg.ParseFromArray(request.data(), request.size())) return "(unreadable)";
        auto value = msg.query().args().find("value");
        if (value == msg.query().args().end()) return "(unreadable)";
        return msg.query().tid() + ":" + std::to_string(value->second.size());
    }
    return "(nothing)";
}

int main() {
    neroshop::Server server("127.0.0.1", 0);
    server.listen();
    sockaddr_in a{}; socklen_t len = sizeof(a);
    getsockname(server.get_socket(), (sockaddr*)&a, &len);
    a.sin_addr.s_addr = inet_addr("127.0.0.1");
    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (::connect(fd, (sockaddr*)&a, sizeof(a)) != 0) return 2;
    if (!server.accept()) return 2;

    int failures = 0, i = 0;
    auto check = [&](const std::string& expected) {
        const std::string got = next_request(server);
        failures += got != expected;
        std::cout << (got == expected ? "PASS " : "FAIL ") << ++i << ": got " << got << ", expected " << expected << "\n";
    };
    write_all(fd, put_request("large", 20000));
    check("large:20000");
    auto split = put_request("split", 100);
    write_all(fd, split.substr(0, 1));
    std::thread rest([&] { pause_ms(200); write_all(fd, split.substr(1)); });
    check("split:100");
    rest.join();
    write_all(fd, put_request("first", 10) + put_request("second", 20));
    check("first:10");
    check("second:20");
    write_all(fd, put_request("after", 5));
    check("after:5");
    ::close(fd);
    std::cout << (failures ? "FAILED: " + std::to_string(failures) : std::string("all passed")) << "\n";
    return failures != 0;
}
