// Run with python3 tests/status_poll.py
#include <atomic>
#include <functional>
#include <future>
#include <iostream>
#include <map>
#include <string>
#include <vector>

using QVariantList = std::vector<int>;
using QVariantMap = std::map<std::string, QVariantList>;
constexpr int NEROSHOP_IPC_DEFAULT_PORT = 50880;
constexpr auto NEROSHOP_LOOPBACK_ADDRESS = "127.0.0.1";
static std::atomic<int> requests, shared, delivered;
static std::promise<void> entered, release;
static std::function<void()> finish;

namespace QtConcurrent {
template<class F> auto run(F task) { return std::async(std::launch::async, task); }
}
template<class T> struct QFutureWatcher {
    explicit QFutureWatcher(void*) {}
    std::future<T> job;
    void setFuture(std::future<T> result) { job = std::move(result); }
    T result() { return job.get(); }
    void deleteLater() { delete this; }
    void finished() {}
};
namespace neroshop {
struct DaemonManager { static bool isDaemonServerBound() { return true; } };
struct Client {
    static Client* get_main_client() { static Client client; ++shared; return &client; }
    bool connect(int port, std::string host) { return port == 50880 && host == "127.0.0.1"; }
    void get(std::string key, std::vector<uint8_t>&, int = 5000) {
        if (key != "status") std::abort();
        if (++requests == 1) {
            entered.set_value();
            release.get_future().wait();
        }
    }
};
struct Backend {
    bool statusPending = false;
    void requestNetworkStatus();
#ifdef OLD_STATUS
    QVariantMap getNetworkStatus() const;
#else
    static QVariantMap getNetworkStatus();
#endif
    template<class F> void connect(QFutureWatcher<QVariantMap>*, void (QFutureWatcher<QVariantMap>::*)(), Backend*, F fn) {
        finish = fn;
    }
    void networkStatusReady(const QVariantMap&) { ++delivered; }
};
}
#define emit
#include "status.inc"

int main() {
    neroshop::Backend backend;
    auto tick = std::async(std::launch::async, [&] { backend.requestNetworkStatus(); });
    entered.get_future().wait();
    const bool blocked = tick.wait_for(std::chrono::seconds(1)) != std::future_status::ready;
    if (!blocked) backend.requestNetworkStatus();
    release.set_value();
    tick.get();
    if (blocked || shared || requests != 1 || !finish) {
        std::cerr << "blocked=" << blocked << " main client=" << shared << " requests=" << requests << '\n';
        return 1;
    }
    finish();
    backend.requestNetworkStatus();
    finish();
    if (requests != 2 || delivered != 2 || shared) return 1;
    std::cout << "Status poll returned before the reply, skipped overlap and polled again\n";
}
