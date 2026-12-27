#include <cassert>
#include <functional>
#include <memory>
#include <string>
#include <utility>

#define emit
template<class T> using QPointer = T*;
struct Wallet {};
struct Client {};
std::string events;
struct WalletManager {
    struct SyncSession {
        SyncSession(WalletManager *, bool) {}
        std::shared_ptr<Wallet> wallet = std::make_shared<Wallet>();
        void start() { events += "start "; }
        void detach() { events += "detach "; }
        void stop() { events += "stop "; }
    };
    bool accountAction = false, connecting = false;
    bool isOpened() const { return true; }
    void connectingChanged() {}
    std::shared_ptr<SyncSession> sync;
    void connectWallet(bool, bool, std::function<bool(Wallet&)>, std::function<void(bool)>);
};
struct ListingsLoader {
    static ListingsLoader *instance() { static ListingsLoader queue; return &queue; }
    std::function<bool(Client*)> job;
    std::function<void(bool)> done;
    void submit(decltype(job) run, WalletManager*, decltype(done) finish, bool connect) {
        assert(!job && !connect);
        job = run;
        done = finish;
    }
    void complete() {
        auto run = std::exchange(job, {});
        auto finish = std::exchange(done, {});
        finish(run(nullptr));
    }
};
#include "connect.inc"

int main() {
    WalletManager manager;
    auto* queue = ListingsLoader::instance();
    auto connected = [](Wallet&) { events += "connect "; return true; };
    auto finish = [](bool ok) { events += ok ? "ready " : "failed "; };
    manager.connectWallet(true, true, connected, finish);
    manager.connectWallet(false, true, connected, finish);
    assert(events.empty() && manager.connecting);
    queue->complete();
    manager.connectWallet(true, true, connected, finish);
    assert(!queue->job && events == "connect start ready ");
    events.clear();
    manager.connectWallet(false, false, [](Wallet&) { return false; }, finish);
    assert(events == "detach ");
    queue->complete();
    assert(events == "detach stop failed " && !manager.connecting && !manager.sync);
    manager.connectWallet(true, true, connected, finish);
    manager.sync.reset(); // stale callback
    queue->complete();
    assert(events == "detach stop failed connect start ");
}
