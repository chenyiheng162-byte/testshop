// Compile the actual UserManager method with a deterministic worker queue.
#include <atomic>
#include <cassert>
#include <cstdlib>
#include <deque>
#include <functional>
#include <memory>
#include <sqlite3.h>
#include <stdexcept>
#include <string>
#include <vector>
template<typename T> using QPointer = T *;
#define emit
#define Q_INVOKABLE
struct QString : std::string {
    using std::string::string;
    std::string toStdString() const { return *this; }
};
namespace neroshop {
constexpr auto NEROSHOP_USERDATA_FILENAME = "client.sqlite3";
std::string get_default_database_path() { return std::getenv("TMPDIR"); }
bool worker = false;
int sent = 0;
struct Client {};
struct ListingsLoader {
    std::deque<std::function<void()>> pending;
    bool online = true, reject = false;
    static ListingsLoader *instance() { static ListingsLoader instance; return &instance; }
    void submit(std::function<bool(Client *)> job, void *, std::function<void(bool)> done) {
        assert(!worker);
        if (reject) throw std::runtime_error("queue closed");
        pending.push_back([=] {
            worker = true;
            Client client;
            const bool ok = job(online ? &client : nullptr);
            worker = false;
            done(ok);
        });
    }
    void step() {
        assert(!pending.empty());
        auto next = std::move(pending.front());
        pending.pop_front();
        next();
    }
};
struct Cart {
    bool empty = false;
    bool is_empty() const { return empty; }
    std::string get_owner_id() const { return "buyer"; }
};
struct Order {
    struct Receipts { std::vector<int> confirmed, removed; };
    static void submit(const Cart&, const std::string& address, Client&, sqlite3 *db,
                       Receipts& receipts, const std::atomic_bool *stop) {
        assert(worker && db && !*stop && address == "checkout");
        receipts.confirmed.push_back(++sent);
        receipts.removed.push_back(sent);
    }
    static void apply(Cart& cart, const Cart& snapshot, const Receipts& receipts) {
        assert(!worker && &cart != &snapshot);
        if (!receipts.removed.empty()) cart.empty = true;
    }
};
struct User {
    Cart cart;
    std::vector<int> order_list;
    std::string get_id() const { assert(!worker); return cart.get_owner_id(); }
    Cart *get_cart() { assert(!worker); return &cart; }
    void create_order(const std::string&) {
        assert(worker && "checkout performs synchronous work on the GUI thread");
    }
};
struct UserManager {
    User user;
    User *_user = &user;
    std::shared_ptr<std::atomic_bool> activeOrder;
    void changeSession() { *activeOrder = true; activeOrder.reset(); }
    void createOrder(const QString&);
    bool isOrdering() const { return bool(activeOrder); }
    void orderingChanged() { assert(!worker); }
    int successes = 0, failures = 0;
    void orderSubmitted(bool ok) { assert(!worker); ok ? ++successes : ++failures; }
    void cartQuantityChanged() { assert(!worker); }
};
}
#include "dispatch.inc"

int main() {
    using namespace neroshop;
    sqlite3 *db = nullptr;
    const auto path = get_default_database_path() + "/" + NEROSHOP_USERDATA_FILENAME;
    assert(sqlite3_open(path.c_str(), &db) == SQLITE_OK);
    sqlite3_close(db);
    UserManager manager;
    auto& loader = *ListingsLoader::instance();
    manager.createOrder("checkout");
    manager.createOrder("second");
    assert(loader.pending.size() == 1 && !sent && manager.isOrdering());
    loader.step();
    assert(manager.user.order_list.size() == 1 && !manager.isOrdering());
    assert(manager.successes == 1 && !manager.failures);
    manager.user.cart.empty = false;
    manager.createOrder("checkout");
    manager.changeSession();
    manager.createOrder("checkout");
    loader.step();
    assert(sent == 1 && manager.successes == 1 && manager.isOrdering());
    manager.user.cart.empty = true; // A local edit does not confirm a purchase.
    loader.online = false;
    loader.step();
    assert(!manager.isOrdering() && manager.failures == 1);
    manager.user.cart.empty = false;
    loader.reject = true;
    manager.createOrder("checkout");
    assert(!manager.isOrdering() && loader.pending.empty() && manager.failures == 2);
}
