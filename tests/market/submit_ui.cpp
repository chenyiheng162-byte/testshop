#include <atomic>
#include <cassert>
#include <cstdlib>
#include <deque>
#include <functional>
#include <memory>
#include <set>
#include <sqlite3.h>
#include <stdexcept>
#include <string>
#include <vector>

template<typename T> using QPointer = T *;
#define emit
struct QString : std::string {
    using std::string::string;
    std::string toStdString() const { return *this; }
};

namespace neroshop {
constexpr auto NEROSHOP_USERDATA_FILENAME = "client.sqlite3";
std::string get_default_database_path() { return std::getenv("TMPDIR"); }
bool worker = false;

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
    std::string owner;
    std::string get_owner_id() const { return owner; }
};
struct Order {
    struct Receipts { std::vector<int> confirmed; };
    static inline int sent = 0;
    static void submit(const Cart& cart, const std::string& address, Client&, sqlite3 *db,
                       Receipts& receipts, const std::atomic_bool *stop) {
        assert(worker && db && !*stop && cart.owner == "buyer" && address == "address");
        receipts.confirmed.push_back(++sent);
    }
    static void apply(Cart& cart, const Cart& snapshot, const Receipts&) {
        assert(!worker && cart.owner == snapshot.owner && &cart != &snapshot);
    }
};
enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
struct User {
    Cart cart{"buyer"};
    std::vector<int> order_list;
    bool has_wallet() const { assert(!worker); return true; }
    User *get_wallet() { assert(!worker); return this; }
    std::string sign_message(const std::string& text, monero_message_signature_type) {
        assert(!worker);
        return text + " signed";
    }
    std::string get_id() const { assert(!worker); return cart.owner; }
    Cart *get_cart() { assert(!worker); return &cart; }
    static inline int sent = 0;
    static bool submit_message(Client&, const std::string& sender, const std::string& recipient,
                               const std::string& text, const std::string& key, const std::string& signature) {
        assert(worker && sender == "buyer" && recipient == "shop");
        assert(key == "key" && text == "first" && signature == "first signed");
        ++sent;
        return true;
    }
};
struct UserManager {
    enum class Submit { Order, Message };
    User user;
    User *_user = &user;
    std::set<Submit> submissions;
    int submissionSession = 0, orders = 0, messages = 0, changes = 0;
    auto static newFlag() { return std::make_shared<std::atomic_bool>(false); }
    std::shared_ptr<std::atomic_bool> submissionCancelled = std::make_shared<std::atomic_bool>(false);
    void changeSession() {
        *submissionCancelled = true;
        ++submissionSession;
        submissionCancelled = newFlag();
    }
    bool beginSubmit(Submit kind);
    void finishSubmit(Submit kind);
    void createOrder(const QString&);
    bool sendMessage(const QString&, const QString&, const QString&);
    void submissionsChanged() { assert(!worker); ++changes; }
    void messageSubmitted(bool ok) { assert(!worker); messages += ok; }
    void ordersChanged() { assert(!worker); ++orders; }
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
    auto send = [&] { return manager.sendMessage("shop", "first", "key"); };
    manager.createOrder("address");
    manager.createOrder("second");
    assert(send());
    assert(!manager.sendMessage("shop", "second", "key"));
    assert(loader.pending.size() == 2 && !Order::sent && !User::sent);
    loader.step();
    loader.step();
    assert(manager.orders == 1 && manager.user.order_list.size() == 1 && manager.messages == 1);
    assert(manager.changes == 4 && manager.submissions.empty());

    manager.createOrder("address");
    assert(send());
    manager.changeSession();
    loader.step();
    loader.step();
    assert(Order::sent == 1 && User::sent == 1 && manager.orders == 1 && manager.messages == 1);
    assert(manager.user.order_list.size() == 1 && manager.submissions.empty());

    loader.online = false;
    manager.createOrder("address");
    assert(send());
    loader.step();
    loader.step();
    assert(manager.submissions.empty() && manager.orders == 1 && manager.messages == 1);
    loader.reject = true;
    manager.createOrder("address");
    assert(!send());
    assert(manager.submissions.empty() && loader.pending.empty());
}
