#include "offline_client.hpp"
#include "offline_wallet.hpp"
#include "core/market/submission.hpp"
#include "core/market/inventory_edit.hpp"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <deque>
#include <functional>
#include <set>

using quint64 = uint64_t;
template<class T> using QPointer = T*;
#define emit
struct QString : std::string {
    using std::string::string;
    std::string toStdString() const { return *this; }
};
struct QStringList : std::vector<QString> {
    using std::vector<QString>::vector;
    bool isEmpty() const { return empty(); }
    QString takeFirst() { auto key = front(); erase(begin()); return key; }
    void removeAll(const QString& key) { erase(std::remove(begin(), end(), key), end()); }
    void removeDuplicates() {
        std::set<QString> seen;
        erase(std::remove_if(begin(), end(), [&](const auto& k) { return !seen.insert(k).second; }), end());
    }
};

namespace neroshop {
bool inWorker = false;
std::vector<std::string> updates;
void Client::set(const std::string& key, const std::string& data, std::vector<uint8_t>& reply) {
    assert(inWorker && nlohmann::json::parse(data).at("quantity") == 5);
    updates.push_back(key);
    reply = {'o', 'k'};
}
std::string Wallet::get_primary_address() const { assert(!inWorker); return "alice"; }
bool Wallet::verify_message(const std::string&, const std::string&) const { assert(!inWorker); return true; }
namespace timestamp { std::string get_current_utc_timestamp() { return "now"; } }
void log_error(const char*) {}

struct ListingsLoader {
    static ListingsLoader* instance() { static ListingsLoader queue; return &queue; }
    std::deque<std::function<void()>> work;
    bool connected = true;
    bool reject = false;
    void submit(std::function<bool(Client*)> job, void*, std::function<void(bool)> finish) {
        assert(!inWorker);
        if (reject) throw std::runtime_error("queue closed");
        work.push_back([=] {
            Client ipc;
            inWorker = true;
            bool result = job(connected ? &ipc : nullptr);
            inWorker = false;
            finish(result);
        });
    }
    void step() {
        assert(work.size() == 1);
        auto run = std::move(work.front());
        work.pop_front();
        run();
    }
};

struct UserManager {
    enum class Submit { Inventory };
    struct User {
        Wallet wallet;
        bool has_wallet() const { return true; }
        Wallet* get_wallet() { return &wallet; }
    } user;
    User* _user = &user;
    bool busy = false;
    int refreshes = 0;
    quint64 submissionSession = 1;
    std::shared_ptr<std::atomic_bool> submissionCancelled = std::make_shared<std::atomic_bool>(false);
    bool beginSubmit(Submit) { return !std::exchange(busy, true); }
    void finishSubmit(Submit, quint64) { assert(busy && !inWorker); busy = false; }
    void productsCountChanged() { assert(!inWorker && busy); }
    void inventoryChanged() { assert(!inWorker && busy); ++refreshes; }
    void delistProduct(const QString&);
    void delistProducts(const QStringList&);
    void setStockQuantity(const QString&, int);
    void editInventory(QStringList, std::optional<int>);
    void editNextInventoryItem(QStringList, std::optional<int>, quint64);
};
}
#include "inventory_methods.inc"

int main() {
    using namespace neroshop;
    UserManager user;
    auto& queue = *ListingsLoader::instance();
    listings["a"] = listings["b"] = R"({"metadata":"listing","seller_id":"alice","id":"i","signature":"s"})";
    listings["bad"] = "error";
    user.delistProducts({"", ""});
    user.setStockQuantity("a", -1);
    assert(!user.busy && queue.work.empty());
    user.delistProducts({"a", "", "bad", "b", "a"});
    user.delistProduct("a");
    user.setStockQuantity("a", 5);
    assert(user.busy && removed.empty() && updates.empty());
    for (int i = 0; i < 5; ++i) queue.step();
    assert((removed == std::vector<std::string>{"a", "b"}));
    assert(!user.busy && user.refreshes == 1 && updates.empty());

    user.setStockQuantity("a", 5);
    queue.step();
    assert(updates.empty() && user.busy);
    queue.step();
    assert(updates.size() == 1 && !user.busy && user.refreshes == 2);

    user.delistProduct("a");
    ++user.submissionSession; // late GET must not trigger a write as another user
    queue.step();
    assert(!user.busy && queue.work.empty() && user.refreshes == 2);
    user.delistProduct("b");
    queue.step();
    ++user.submissionSession; // late receipt must not refresh another account
    queue.step();
    assert(!user.busy && queue.work.empty() && user.refreshes == 2);
    user.delistProduct("a");
    queue.step();
    const auto previous = removed;
    *user.submissionCancelled = true;
    ++user.submissionSession; // a queued write must not run after an account switch
    queue.step();
    assert(!user.busy && removed == previous);
    user.submissionCancelled = std::make_shared<std::atomic_bool>(false);
    queue.reject = true;
    user.delistProduct("a");
    assert(!user.busy && queue.work.empty());
    queue.reject = false;
    user.delistProduct("a");
    queue.reject = true;
    queue.step();
    assert(!user.busy && queue.work.empty());
    queue.reject = false;
    queue.connected = false;
    user.setStockQuantity("a", 5);
    queue.step();
    assert(!user.busy && updates.size() == 1 && queue.work.empty());
}
