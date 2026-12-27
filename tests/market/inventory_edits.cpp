// Run with sh tests/market/inventory_edits.sh
#include <algorithm>
#include <atomic>
#include <cassert>
#include <deque>
#include <functional>
#include <iostream>
#include <memory>
#include <optional>
#include <set>
#include <nlohmann/json.hpp>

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

enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
namespace neroshop {
bool worker = false;
std::vector<std::string> updates, removed;
std::map<std::string, std::string> listings;
std::string receipt = "ok";
struct Client {
    void get(const std::string& key, std::vector<uint8_t>& reply) {
        assert(worker);
        reply.assign(listings.at(key).begin(), listings.at(key).end());
    }
    void set(const std::string& key, const std::string& data, std::vector<uint8_t>& reply) {
        assert(worker);
        const auto value = nlohmann::json::parse(data);
        assert(value["quantity"] == 0 && value["signature"] == "new" && value["last_updated"] == "now");
        updates.push_back(key);
        reply.assign(receipt.begin(), receipt.end());
    }
    void remove(const std::string& key, std::vector<uint8_t>& reply) {
        assert(worker);
        removed.push_back(key);
        reply.assign(receipt.begin(), receipt.end());
    }
};
struct DhtMessage {
    std::map<std::string, std::string> fields;
    bool ParseFromArray(const void* bytes, int size) {
        fields["value"] = std::string(static_cast<const char*>(bytes), size);
        return fields["value"] != "malformed";
    }
    bool has_response() const { return !fields.empty() && fields.at("value") != "error"; }
    const DhtMessage& response() const { return *this; }
    const auto& data() const { return fields; }
};
struct Wallet {
    std::string sign_message(const std::string&, monero_message_signature_type) const { assert(!worker); return "new"; }
    std::string get_primary_address() const { assert(!worker); return "alice"; }
    bool verify_message(const std::string& id, const std::string& sig) const {
        assert(!worker);
        return id == "i" && sig == "s";
    }
};
namespace timestamp { std::string get_current_utc_timestamp() { return "now"; } }
struct ListingsLoader {
    static ListingsLoader* instance() { static ListingsLoader queue; return &queue; }
    std::deque<std::function<void()>> work;
    bool connected = true;
    void submit(std::function<bool(Client*)> job, void*, std::function<void(bool)> finish) {
        assert(!worker);
        work.push_back([=] {
            Client client;
            worker = true;
            bool result = job(connected ? &client : nullptr);
            worker = false;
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
struct Seller {
    Wallet wallet;
    bool has_wallet() const { return true; }
    Wallet* get_wallet() { return &wallet; }
    void delist_item(const std::string& key) { removed.push_back(key); }
    void set_stock_quantity(const std::string& key, int) { updates.push_back(key); }
};
struct UserManager {
    std::unique_ptr<Seller> _user = std::make_unique<Seller>();
    int refreshes = 0, errors = 0;
    void productsCountChanged() { assert(!worker); }
    void inventoryChanged() { assert(!worker); ++refreshes; }
    void editingInventoryChanged() { assert(!worker); }
    void inventoryEditFailed() { ++errors; }
    void delistProduct(const QString&);
    void delistProducts(const QStringList&);
    void setStockQuantity(const QString&, int);
    struct InventoryEdit {
        QStringList keys;
        std::optional<int> quantity;
        std::atomic_bool cancelled{false};
        bool failed = false;
    };
    std::shared_ptr<InventoryEdit> inventoryEdit;
    void editInventory(QStringList, std::optional<int>);
    void nextInventoryEdit(bool ok = true);
    void cancelInventoryEdit();
};
}

#define WALLET_HPP_NEROSHOP
#if __has_include("core/market/inventory_edit.hpp")
#include "core/market/inventory_edit.hpp"
#define HAS_INVENTORY_EDIT
#endif
#include "inventory_methods.inc"

int main() {
    using namespace neroshop;
    UserManager user;
    auto& queue = *ListingsLoader::instance();
    listings["a"] = listings["b"] = R"({"metadata":"listing","seller_id":"alice","id":"i","signature":"s"})";
    listings["bad"] = "error";
    listings["other"] = R"({"metadata":"listing","seller_id":"bob","id":"i","signature":"s"})";
    listings["unsigned"] = R"({"metadata":"listing","seller_id":"alice","id":"i","signature":""})";
    user.delistProducts({"a", "", "bad", "b", "other", "unsigned", "a"});
    if (!removed.empty() || queue.work.empty()) {
        std::cerr << "Delisting ran synchronously before returning to the GUI\n";
        return 1;
    }
#ifdef HAS_INVENTORY_EDIT
    user.delistProduct("a"); // refuse overlapping submissions
    user.setStockQuantity("a", 0);
    for (int i = 0; i < 7; ++i) queue.step();
    assert((removed == std::vector<std::string>{"a", "b"}));
    assert(!user.inventoryEdit && user.refreshes == 1 && user.errors == 1 && updates.empty());
    user.delistProducts({"", ""});
    user.setStockQuantity("a", -1);
    user.setStockQuantity("a", 1000000000);
    assert(!user.inventoryEdit && queue.work.empty());
    user.setStockQuantity("a", 0);
    queue.step();
    assert(updates.empty() && user.inventoryEdit);
    queue.step();
    assert(updates.size() == 1 && !user.inventoryEdit && user.refreshes == 2 && user.errors == 1);
    for (auto reply : {"", "malformed", "error"}) {
        receipt = reply;
        user.setStockQuantity("a", 0);
        queue.step();
        queue.step();
        assert(!user.inventoryEdit && queue.work.empty());
    }
    assert(user.errors == 4 && updates.size() == 4);
    const auto previous = removed;
    for (bool cancelBeforeRead : {false, true}) {
        user.delistProduct("a");
        if (!cancelBeforeRead) queue.step();
        user.cancelInventoryEdit(); // account switched
        queue.step();
        assert(!user.inventoryEdit && queue.work.empty() && removed == previous);
    }
    queue.connected = false;
    user.setStockQuantity("a", 0);
    queue.step();
    assert(!user.inventoryEdit && user.errors == 5 && updates.size() == 4 && queue.work.empty());
    user._user.reset();
    user.delistProduct("a");
    assert(!user.inventoryEdit && user.errors == 6 && queue.work.empty());
#endif
}
