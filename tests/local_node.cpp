// Run with python3 tests/local_node.py
#include <future>
#include <iostream>
#include <memory>
#include <string>
#include <thread>

namespace monero {
struct monero_rpc_connection {
    std::string address, username, password;
    monero_rpc_connection(std::string a, std::string u, std::string p)
        : address(a), username(u), password(p) {}
};
}
static std::string WalletNetworkPortMap[][1] = {{"38081"}};
struct Wallet {
    struct Mock {
        std::shared_ptr<monero::monero_rpc_connection> connection;
        void set_daemon_connection(decltype(connection) c) { connection = c; }
        bool online = false;
        int probes = 0;
        bool is_connected_to_daemon() {
            if (++probes > 1) throw std::logic_error("retried in a loop");
            return online;
        }
        void sync(int, Wallet&) {}
        int get_restore_height() { return 0; }
        void start_syncing(int) {}
        bool is_daemon_synced() { return false; }
        void add_listener(Wallet&) {}
    };
    std::unique_ptr<Mock> monero_wallet_obj = std::make_unique<Mock>();
    bool synced = false;
    int starts = 0;
    bool is_daemon_synced() const { return synced; }
    void start_local_sync() { ++starts; }
    int get_wallet_network_type() { return 0; }
    bool daemon_connect_local(const std::string&, const std::string&);
};
#include "local.inc"

#if __has_include("manager.inc")
#include <functional>

struct QString {
    std::string toStdString() const { return {}; }
};
static std::promise<void> started, resume;
static bool blocked = true;
namespace QtConcurrent {
template<class F> auto run(F f) {
    return std::async(std::launch::async, [f] {
        if (blocked) {
            started.set_value();
            resume.get_future().wait();
        }
        return f();
    });
}
}
template<class T> struct QFutureWatcher {
    explicit QFutureWatcher(void*) {}
    std::future<T> job;
    void finished() {}
    void setFuture(std::future<T> result) { job = std::move(result); }
    void waitForFinished() { job.wait(); }
    T result() { return job.get(); }
    void deleteLater() { delete this; }
};
namespace neroshop {
struct WalletManager {
    enum class LocalResult { Failed, Connected, AlreadySynced };
    QFutureWatcher<LocalResult>* localProbe = nullptr;
    std::unique_ptr<Wallet> _wallet = std::make_unique<Wallet>();
    bool connectingLocal() const { return localProbe != nullptr; }
    bool isOpened() const { return true; }
    std::function<void()> finish;
    int successes = 0, failures = 0;
    void connectingLocalChanged() {}
    void localConnectionFinished(bool connected) { connected ? ++successes : ++failures; }
    template<class T, class F> void connect(T*, void (T::*)(), WalletManager*, F f) { finish = f; }
    void daemonConnect(const QString&, const QString&);
    void cancelLocalProbe();
};
}
#define emit
#include "manager.inc"

static bool checkManager() {
    neroshop::WalletManager manager;
    auto& mock = *manager._wallet->monero_wallet_obj;
    manager.daemonConnect({}, {});
    started.get_future().wait();
    auto* first = manager.localProbe;
    manager.daemonConnect({}, {});
    if (!first || manager.localProbe != first) return false;
    resume.set_value();
    manager.finish();
    if (manager.failures != 1 || manager._wallet->starts || manager.connectingLocal()) return false;
    blocked = false;
    mock.online = true;
    mock.probes = 0;
    manager.daemonConnect({}, {});
    manager.cancelLocalProbe();
    if (manager.connectingLocal() || manager._wallet->starts) return false;
    mock.probes = 0;
    manager.daemonConnect({}, {});
    manager.finish();
    manager._wallet->synced = true;
    manager.daemonConnect({}, {});
    manager.finish();
    return manager.successes == 1 && manager._wallet->starts == 1 && manager.failures == 1;
}
#endif

int main() {
    Wallet wallet;
    auto& mock = *wallet.monero_wallet_obj;
    try {
        if (wallet.daemon_connect_local("", "") || mock.probes != 1) return 1;
    } catch (const std::logic_error& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
    mock.probes = 0;
    mock.online = true;
    if (!wallet.daemon_connect_local("user", "pass") || mock.probes != 1) return 1;
    auto& c = *mock.connection;
    if (c.address != "http://127.0.0.1:38081" || c.username != "user" || c.password != "pass") return 1;
#if __has_include("manager.inc")
    if (!checkManager()) return 1;
    std::cout << "Background dispatch, duplicate click, cancellation and retry passed\n";
#endif
    std::cout << "One probe per attempt, offline then online\n";
}
