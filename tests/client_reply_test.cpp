// A fake daemon on 127.0.0.1 answers the real Client with late, split, large and error replies.
// No daemon or network needed. Takes about 5 seconds, because one request is left to time out.
#include "../src/core/protocol/transport/client.hpp"
#include "message.pb.h"
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <iostream>
#include <thread>

static neroshop::Query read_query(int fd) {
    char buf[65536];
    ssize_t n = ::recv(fd, buf, sizeof(buf), 0);
    neroshop::DhtMessage msg;
    if (n > 0) msg.ParseFromArray(buf, n);
    return msg.query();
}
static std::string ok(const std::string& tid, const std::string& value) {
    neroshop::DhtMessage msg;
    msg.mutable_response()->set_tid(tid);
    (*msg.mutable_response()->mutable_response()->mutable_data())["value"] = value;
    return msg.SerializeAsString();
}
static std::string value_of(const std::vector<uint8_t>& reply) {
    neroshop::DhtMessage msg;
    if (reply.empty() || !msg.ParseFromArray(reply.data(), reply.size())) return "(none)";
    if (msg.has_error()) return "error:" + msg.error().message();
    auto& data = msg.response().response().data();
    return data.count("value") ? data.at("value") : "(no value)";
}
static void put(int fd, const std::string& s) { ::send(fd, s.data(), s.size(), MSG_NOSIGNAL); }
static void pause_ms(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

int main() {
    int ls = ::socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a{}; a.sin_family = AF_INET; a.sin_addr.s_addr = inet_addr("127.0.0.1");
    ::bind(ls, (sockaddr*)&a, sizeof(a)); ::listen(ls, 1);
    socklen_t len = sizeof(a); getsockname(ls, (sockaddr*)&a, &len);
    const std::string big(20000, 'x');
    std::thread server([&] {
        int fd = ::accept(ls, nullptr, nullptr);
        timeval limit{ 15, 0 }; // do not wait forever for a client that lost its place
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit));
        auto first = read_query(fd);                 // 1: no answer in time
        auto q = read_query(fd);                     // 2: the late answer to 1 comes first
        put(fd, ok(first.tid(), "one")); pause_ms(200); put(fd, ok(q.tid(), "two"));
        q = read_query(fd);                          // 3: in two pieces
        auto r = ok(q.tid(), "three"); put(fd, r.substr(0, 3)); pause_ms(200); put(fd, r.substr(3));
        q = read_query(fd);                          // 4: larger than one recv()
        put(fd, ok(q.tid(), big));
        q = read_query(fd);                          // 5: an error
        neroshop::DhtMessage e; e.mutable_error()->set_code(1); e.mutable_error()->set_message("nope"); e.mutable_error()->set_data(q.tid());
        put(fd, e.SerializeAsString());
        q = read_query(fd);                          // 6: back to normal
        put(fd, ok(q.tid(), "six"));
        pause_ms(500); ::close(fd);
    });
    neroshop::Client client;
    if (!client.connect(ntohs(a.sin_port), "127.0.0.1")) return 2;
    int failures = 0, i = 0;
    for (const std::string& expected : { std::string("(none)"), std::string("two"), std::string("three"), big, std::string("error:nope"), std::string("six") }) {
        std::vector<uint8_t> reply;
        client.get("key", reply);
        const std::string got = value_of(reply);
        const bool pass = got == expected;
        failures += !pass;
        std::cout << (pass ? "PASS " : "FAIL ") << ++i << ": got " << got.substr(0, 30) << " (" << got.size() << " bytes)\n";
    }
    server.join();
    std::cout << (failures ? "FAILED: " + std::to_string(failures) : std::string("all passed")) << "\n";
    return failures != 0;
}
