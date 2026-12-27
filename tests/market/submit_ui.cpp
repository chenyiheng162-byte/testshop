#include <atomic>
#include <cassert>
#include <cstdlib>
#include <cstdint>
#include <deque>
#include <functional>
#include <memory>
#include <map>
#include <sqlite3.h>
#include <stdexcept>
#include <string>
#include <vector>

using quint64 = uint64_t;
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
struct PendingWrite {
    static inline bool verified = false;
    bool missing = false;
    bool sent() const { return missing; }
    bool check(Client&) { assert(worker); return verified; }
};
struct PendingOrder {};
struct ListingsLoader {
    std::deque<std::function<void()>> pending;
    bool online = true, reject = false;
    std::function<void()> beforeDone;
    static ListingsLoader *instance() { static ListingsLoader instance; return &instance; }
    void submit(std::function<bool(Client *)> job, void *, std::function<void(bool)> done) {
        assert(!worker);
        if (reject) throw std::runtime_error("queue closed");
        pending.push_back([=] {
            worker = true;
            Client client;
            const bool ok = job(online ? &client : nullptr);
            worker = false;
            if (beforeDone) beforeDone();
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
    bool checking = true;
    void invalidate_stock_checks() { assert(!worker); checking = false; }
    std::string get_owner_id() const { return owner; }
};
struct Order {
    struct Receipts { std::vector<int> confirmed; std::shared_ptr<PendingOrder> pending; std::vector<int> deferred; };
    static inline int sent = 0;
    static inline bool timeout = false;
    static void submit(const Cart& cart, const std::string& address, Client&, sqlite3 *db,
                       Receipts& receipts, const std::atomic_bool *stop) {
        assert(worker && db && !*stop && cart.owner == "buyer" && address == "address");
        if (receipts.pending) {
            receipts.pending.reset();
            receipts.confirmed.push_back(sent);
            receipts.deferred.push_back(sent);
        } else if (!receipts.deferred.empty()) {
            receipts.deferred.clear();
        } else if (timeout) {
            ++sent;
            receipts.pending = std::make_shared<PendingOrder>();
        } else {
            receipts.confirmed.push_back(++sent);
        }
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
    static inline bool timeout = false;
    static bool submit_message(Client&, const std::string& sender, const std::string& recipient,
                               const std::string& text, const std::string& key, const std::string& signature, PendingWrite *write) {
        assert(worker && sender == "buyer" && recipient == "shop");
        assert(key == "key" && text == "first" && signature == "first signed");
        ++sent;
        write->missing = timeout;
        return !timeout;
    }
};
struct UserManager {
    enum class Submit { Order, Message, Rating, Listing };
    User user;
    User *_user = &user;
    std::map<std::pair<Submit, quint64>, std::string> submissions;
    std::map<std::pair<Submit, std::string>, std::shared_ptr<PendingWrite>> unconfirmed;
    std::map<std::string, std::shared_ptr<Order::Receipts>> pendingOrders;
    int submissionSession = 0, orders = 0, messages = 0, changes = 0, replies = 0;
    auto static newFlag() { return std::make_shared<std::atomic_bool>(false); }
    std::shared_ptr<std::atomic_bool> submissionCancelled = std::make_shared<std::atomic_bool>(false);
    void changeSession() {
        *submissionCancelled = true;
        ++submissionSession;
        submissionCancelled = newFlag();
    }
    bool isSubmitting(Submit kind) const;
    bool beginSubmit(Submit kind);
    bool needsCheck(Submit kind) const;
    void checkSubmit(Submit kind);
    void completeWrite(Submit kind, quint64 session, const std::shared_ptr<PendingWrite>& write, bool ok, int error = 0);
    void listingSubmitted(bool, int) {}
    void productsCountChanged() {}
    void inventoryChanged() {}
    void finishSubmit(Submit kind, quint64 session);
    void createOrder(const QString&);
    bool sendMessage(const QString&, const QString&, const QString&);
    void submissionsChanged() { assert(!worker); ++changes; }
    void messageSubmitted(bool ok) { assert(!worker); messages += ok; ++replies; }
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
    assert(!manager.user.cart.checking); // Retire the login check before the receipt arrives.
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

    assert(manager.replies == 1); // no stale failure signal either

    // Pending writes follow their owner, even across page changes or re-login.
    assert(send());
    manager.changeSession();
    assert(!send());
    manager.user.cart.owner = "another";
    manager.changeSession();
    assert(send());
    loader.step(); // the buyer's cancelled request cannot unlock another account
    assert(!send() && manager.replies == 1);
    manager.user.cart.owner = "buyer";
    manager.changeSession();
    assert(send());
    loader.step();
    assert(!send() && manager.replies == 1);

    loader.online = false;
    loader.step();
    assert(manager.replies == 2 && manager.messages == 1 && loader.pending.empty());
    manager.createOrder("address");
    assert(send());
    loader.step();
    loader.step();
    assert(manager.submissions.empty() && manager.orders == 1 && manager.messages == 1);
    loader.online = true;
    User::timeout = true;
    assert(send());
    loader.step();
    const auto attempts = User::sent;
    using Submit = UserManager::Submit;
    assert(manager.needsCheck(Submit::Message));
    assert(!send()); // never generate a new encrypted record on a lost receipt
    manager.checkSubmit(Submit::Message);
    manager.checkSubmit(Submit::Message);
    assert(loader.pending.size() == 1);
    loader.step();
    assert(manager.needsCheck(Submit::Message) && attempts == User::sent);
    manager.changeSession();
    manager.user.cart.owner = "other";
    assert(!manager.needsCheck(Submit::Message));
    manager.user.cart.owner = "buyer";
    manager.changeSession();
    PendingWrite::verified = true;
    manager.checkSubmit(Submit::Message);
    loader.step();
    assert(!manager.needsCheck(Submit::Message) && attempts == User::sent);
    User::timeout = false;
    // The old receipt arrives after switching users. Returning to the same
    // buyer must check the old key, then retry only a failed cart deletion.
    Order::timeout = true;
    loader.beforeDone = [&] {
        manager.changeSession();
        manager.user.cart.owner = "other";
    };
    for (int step = 0; step < 3; ++step) {
        manager.createOrder("address");
        loader.step();
        assert(Order::sent == 2 && manager.orders == 1);
        assert(manager.pendingOrders.count("buyer") == (step < 2));
        assert(!manager.pendingOrders.count("other"));
        manager.user.cart.owner = "buyer";
        manager.changeSession();
    }
    loader.beforeDone = {};
    loader.reject = true;
    manager.createOrder("address");
    assert(!send());
    assert(manager.submissions.empty() && loader.pending.empty());
}
