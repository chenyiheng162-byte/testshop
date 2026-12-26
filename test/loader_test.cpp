// The real ValueLoader and Client, against the real ipc_server() (bench) or a small fake daemon (tests)
#include "fake.hpp"
int main(int argc, char** argv) {
    std::cerr.rdbuf(nullptr); std::cout.rdbuf(nullptr);
    if (argc > 1) {
        auto keys = read_keys(argv[1]); Got g; double blocked = 0;
        { ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, NEROSHOP_IPC_DEFAULT_PORT); auto t = Clock::now(); for (auto& k : keys) l.load(k); blocked = since(t);
          g.wait(keys.size(), 280000); double first = -1, half = -1; int good = 0, wrong = 0, lost = 0; for (size_t i = 0; i < g.l.size(); i++) if (g.l[i].second == R::Found) { if (!good++) first = g.at[i]; if (g.v[g.l[i].first].find(g.l[i].first) == std::string::npos) wrong++; if (good * 2 >= (int) keys.size() && half < 0) half = g.at[i]; } else if (g.l[i].second == R::NotFound) lost++;
          std::printf("after:  first listing after %.1f s, half of them %.1f s, all done %.1f s, %d of %zu found (%d of them under the wrong key), %d not found; GUI blocked for %.4f s\n", first, half, g.at.back(), good, keys.size(), wrong, lost, blocked); }
        return 0;
    }
    { Fake d; Got g; ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, d.port); l.load("W900a"); l.load("W900b"); l.load("Lx"); l.load("Ey"); bool ok = g.wait(4, 5000); CHECK("our own value comes first, although slow ones were asked for before", ok && g.l[2].first[0] == 'W' && g.l[3].first[0] == 'W' && g.v["Lx"].size() > 20000); CHECK("not found: said so, but the key stays, the seller may be offline", g.result("Ey") == R::NotFound && d.removes.empty()); CHECK("slow ones arrive", g.v["W900a"] == "value of W900a" && g.v["W900b"] == "value of W900b");
      auto t = Clock::now(); std::string v = l.load("W900a"); g.wait(5, 3000); CHECK("asked for again: known value at once, no second request", v == "value of W900a" && since(t) < 0.5 && d.gets.size() == 3 && g.v["W900a"] == v); }
    { Fake d; Got g; ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, d.port); for (int i = 0; i < 40; i++) l.load("W100-" + std::to_string(i)); for (int i = 0; i < 40; i++) l.load("W100-" + std::to_string(i)); bool ok = g.wait(40, 9000); std::this_thread::sleep_for(100ms); CHECK("40 values, each requested once, at most 5 at once", ok && g.l.size() == 40 && d.gets.size() == 40 && d.most == 5); CHECK("not more than 6 connections", d.conns <= 6); }
    { Fake d; Got g; ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, d.port); for (int i = 0; i < 30; i++) l.load("W300-" + std::to_string(i)); std::this_thread::sleep_for(100ms); l.load("W10new"); for (int i = 0; i < 30; i++) l.cancel("W300-" + std::to_string(i)); auto t = Clock::now(); while (!g.v.count("W10new") && since(t) < 5) std::this_thread::sleep_for(5ms); CHECK("cancelled requests don't hold up the new search", since(t) < 0.6 && d.gets.size() <= 6); }
    { Fake d; Got g; ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, d.port); for (int i = 0; i < 5; i++) l.load("D" + std::to_string(i)); l.load("W10a"); CHECK("connections dropped by the daemon are replaced", g.wait(6, 5000) && g.result("D0") == R::NoReply && g.result("W10a") == R::Found && d.removes.empty()); }
    { Fake d; auto l = std::make_unique<ValueLoader>([](auto&, auto&, R) {}, d.port); for (int i = 0; i < 20; i++) l->load("S" + std::to_string(i)); std::this_thread::sleep_for(200ms); auto t = Clock::now(); l.reset(); CHECK("closing does not wait for the daemon", since(t) < 0.5); }
    { uint16_t port; { Fake d; port = d.port; } Got g; ValueLoader l([&](auto& k, auto& v, R r) { g.add(k, v, r); }, port); l.load("La"); l.load("W10b"); std::this_thread::sleep_for(1500ms); bool none = g.l.empty(); Fake d(port); CHECK("daemon starts later than the GUI", none && g.wait(2, 5000) && g.result("La") == R::Found && g.result("W10b") == R::Found); }
    for (int i = 0; i < 30; i++) { Fake d; ValueLoader l([](auto&, auto&, R) {}, d.port); for (int j = 0; j < 10; j++) l.load((j % 2 ? "L" : "W5-") + std::to_string(j)); std::this_thread::sleep_for(std::chrono::milliseconds(i)); }
    CHECK("closed at any moment", true);
    std::printf("%d failed\n", failures); return failures != 0;
}
