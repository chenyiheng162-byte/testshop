// LAB ONLY: several threads share the real Client. Built with ThreadSanitizer
#include "core/protocol/transport/client.hpp"
#include "message.pb.h"
#include <atomic>
#include <chrono>
#include <thread>
using namespace neroshop; using ms = std::chrono::milliseconds; static auto now() { return std::chrono::steady_clock::now(); }
int main() {
    int s = ::socket(AF_INET, SOCK_STREAM, 0), one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(45991); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (::bind(s, (sockaddr*)&a, sizeof a)) { perror("bind"); return 1; } ::listen(s, 1);
    std::thread([s] { int c = ::accept(s, nullptr, nullptr); char b[4096]; ssize_t k; while ((k = ::recv(c, b, sizeof b, 0)) > 0) { DhtMessage q, m; q.ParseFromArray(b, k); std::string key = q.query().args().at("key");
        if (key.rfind("slow", 0) == 0) std::this_thread::sleep_for(ms(20)); auto* r = m.mutable_response(); r->set_version("x"); r->set_tid(q.query().tid()); (*r->mutable_response()->mutable_data())["value"] = key + std::string(key.size() % 2 ? 9000 : 0, '.'); std::string o = m.SerializeAsString(); ::send(c, o.data(), o.size(), 0); } }).detach();
    Client* c = Client::get_main_client(); c->connect(45991, "127.0.0.1"); std::atomic<int> good{0}, bad{0}; std::atomic<bool> stop{false}; long worst = 0; int asked = 0;
    auto get = [&](const std::string& key) { std::vector<uint8_t> r; c->get(key, r); DhtMessage m; m.ParseFromArray(r.data(), r.size()); auto& d = m.response().response().data(); auto i = d.find("value"); (i != d.end() && i->second.rfind(key, 0) == 0 ? good : bad)++; };
    std::vector<std::thread> t; for (int i = 0; i < 4; i++) t.emplace_back([&, i] { for (int n = 0; n < 200; n++) get("t" + std::to_string(i) + "-" + std::to_string(n)); }); for (auto& x : t) x.join();
    std::cout << "4 threads, 200 gets each: right " << good << ", wrong " << bad << std::endl; good = bad = 0;
    std::thread w([&] { for (int n = 0; !stop; n++) get("slow" + std::to_string(n)); });
    for (int i = 0; i < 50; i++) { auto b = now(); get("gui" + std::to_string(i)); worst = std::max<long>(worst, std::chrono::duration_cast<ms>(now() - b).count()); asked++; std::this_thread::sleep_for(ms(7)); } stop = true; w.join();
    std::cout << "one thread always asking (20 ms each), " << asked << " gets from another: longest wait " << worst << " ms, wrong " << bad << std::endl; return bad != 0;
}
