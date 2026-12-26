// LAB ONLY: a status reply with N peers, sent like ipc_server() does, read with the real Client::get(); then late replies in one packet
#include "core/protocol/transport/client.hpp"
#include "message.pb.h"
#include <thread>
#include <chrono>
using namespace neroshop;
static DhtMessage status(const DhtMessage& q, int n) { DhtMessage m; auto* r = m.mutable_response(); r->set_version("x"); r->set_tid(q.query().tid());
    for (int i = 0; i < n; i++) { auto* p = r->mutable_response()->add_nodes(); p->set_address(std::string(56, 'a') + ".onion"); p->set_port(50881); p->set_id(std::string(64, 'b')); p->set_status(2); p->set_distance(200); } return m; }
int main() {
    int s = ::socket(AF_INET, SOCK_STREAM, 0), one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(45990); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (::bind(s, (sockaddr*)&a, sizeof a)) { perror("bind"); return 1; } ::listen(s, 1);
    std::vector<int> peers = {5, 20, 28, 40, 200};
    std::thread d([&] { int c = ::accept(s, nullptr, nullptr); char b[4096]; for (int n : peers) { ssize_t k = ::recv(c, b, sizeof b, 0); DhtMessage q; q.ParseFromArray(b, k); std::string o = status(q, n).SerializeAsString(); std::cout << "reply " << o.size() << " bytes, "; ::send(c, o.data(), o.size(), 0); }
        // the reply to request A is late: A and B arrive together
        ssize_t k = ::recv(c, b, sizeof b, 0); DhtMessage q1; q1.ParseFromArray(b, k); k = ::recv(c, b, sizeof b, 0); DhtMessage q2; q2.ParseFromArray(b, k);
        DhtMessage e; e.mutable_error()->set_code(11); e.mutable_error()->set_data(q1.query().tid()); DhtMessage v = status(q2, 0); (*v.mutable_response()->mutable_response()->mutable_data())["value"] = "B"; std::string o = e.SerializeAsString() + v.SerializeAsString(); ::send(c, o.data(), o.size(), 0); std::this_thread::sleep_for(std::chrono::seconds(1));
        // the reply to C comes after the client has given up, before it asks for D
        for (const char* x : {"C", "D"}) { k = ::recv(c, b, sizeof b, 0); DhtMessage q; q.ParseFromArray(b, k); if (std::string(x) == "C") std::this_thread::sleep_for(std::chrono::seconds(6));
            DhtMessage m = status(q, 0); (*m.mutable_response()->mutable_response()->mutable_data())["value"] = x; std::string o2 = m.SerializeAsString(); ::send(c, o2.data(), o2.size(), 0); }
        std::this_thread::sleep_for(std::chrono::seconds(1)); });
    Client* c = Client::get_main_client(); c->connect(45990, "127.0.0.1"); std::vector<uint8_t> r;
    for (int n : peers) { auto t = std::chrono::steady_clock::now(); c->get("status", r); DhtMessage m; m.ParseFromArray(r.data(), r.size());
        std::cout << n << " peers: got " << m.response().response().nodes_size() << " after " << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t).count() << " ms" << std::endl; }
    c->get("A", r); std::cout << "A: " << (r.empty() ? "no reply (5 s timeout)" : "?") << std::endl; c->get("B", r); DhtMessage m; m.ParseFromArray(r.data(), r.size()); std::cout << "B: " << m.ShortDebugString() << std::endl;
    c->get("C", r); std::cout << "C: " << (r.empty() ? "no reply (5 s timeout)" : "?") << std::endl; std::this_thread::sleep_for(std::chrono::seconds(2));
    c->get("D", r); DhtMessage md; md.ParseFromArray(r.data(), r.size()); std::cout << "asked for D, got " << md.response().response().data().at("value") << std::endl; d.join();
}
