#include <cassert>
#include <functional>
#include <memory>

namespace neroshop {
using QVariantMap = int;
struct Client {};
int readNetworkStatus(Client *) { return 42; }
struct Backend {
    bool statusPending = false;
    int displayed = -1;
    void requestNetworkStatus();
    void networkStatusReady(QVariantMap value) { displayed = value; }
};
struct ListingsLoader {
    static ListingsLoader * instance() {
        static ListingsLoader queue;
        return &queue;
    }
    int calls = 0;
    std::function<bool(Client *)> job;
    std::function<void(bool)> done;
    void submit(decltype(job) task, Backend *, decltype(done) callback) {
        ++calls;
        job = task;
        done = callback;
    }
};
}
#define emit
#include "dispatch.inc"

int main() {
    neroshop::Backend backend;
    auto * queue = neroshop::ListingsLoader::instance();
    backend.requestNetworkStatus();
    backend.requestNetworkStatus();
    assert(queue->calls == 1 && backend.displayed == -1);
    queue->done(queue->job(nullptr));
    assert(backend.displayed == 0);
    neroshop::Client client;
    backend.requestNetworkStatus();
    assert(queue->calls == 2);
    assert(queue->job(&client) && backend.displayed == 0);
    queue->done(true);
    assert(backend.displayed == 42);
}
