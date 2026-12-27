#include "order_fixture.hpp"

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Logger::instance().set_level(LogLevel::Error);
    line("one", 12, "USD", 2);
    line("two", 15, "USD", 3, "other");
    Cart cart;
    Buyer::load(cart);
    Client connection;
    Order::Receipts result;
    auto& confirmed = result.confirmed;

    // A cart created after login can still have no in-memory id.
    Buyer::forgetId(cart);
    db.execute("UPDATE cart SET user_id='other'");
    Order::submit(cart, "", connection, db.get_handle(), result);
    assert(sent.empty());
    db.execute("UPDATE cart SET user_id='buyer'");

    // Persist purchases before handing results to the UI, even if it has closed.
    Cart snapshot = cart;
    put_replies = {"ok", "error"};
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(sent.size() == 2 && confirmed.size() == 1);
    assert(cart.get_quantity() == 5 && snapshot.get_quantity() == 5);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 5 - sent.front().get_items().front().quantity);

    // Only the seller that acknowledged the order should disappear.
    Order::apply(cart, snapshot, result);
    const auto first = sent.front().get_items().front();
    const auto second = sent.back().get_items().front();
    assert(!cart.in_cart(first.key) && cart.in_cart(second.key));
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == second.quantity);

    snapshot = cart;
    result = {};
    for (const auto& response : {"error", ""}) {
        put_replies = {response};
        Order::submit(snapshot, "address", connection, db.get_handle(), result);
        assert(confirmed.empty() && put_replies.empty());
        Order::apply(cart, snapshot, result);
        assert(cart.in_cart(second.key));
    }
    // Missing data must not turn into an incomplete submission.
    const auto listing = listings[second.key];
    listings[second.key] = "";
    const auto count = sent.size();
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == count);
    auto tampered = nlohmann::json::parse(listing);
    tampered["seller_id"] = "wrong";
    listings[second.key] = tampered.dump();
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == count);
    listings[second.key] = listing;
    std::atomic_bool cancelled{true};
    Order::submit(snapshot, "address", connection, db.get_handle(), result, &cancelled);
    assert(confirmed.empty() && sent.size() == count);
    rates["USD"] = 0;
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == count);
    rates["USD"] = 200;

    // A changed row and a failed DELETE both stay untouched in memory.
    db.execute("UPDATE cart_item SET quantity=7");
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.size() == 1 && result.removed.empty());
    Order::apply(cart, snapshot, result);
    assert(cart.get_quantity() == second.quantity);
    Cart changed;
    Buyer::load(changed);
    assert(changed.get_quantity() == 7);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 7);
    result = {};
    db.execute("PRAGMA query_only = ON");
    Order::submit(changed, "address", connection, db.get_handle(), result);
    assert(confirmed.size() == 1 && result.removed.empty());
    Order::apply(changed, changed, result);
    const auto accepted = sent.size();
    result = {};
    Order::submit(changed, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == accepted && result.removed.empty());
    Order::apply(changed, changed, result);
    db.execute("PRAGMA query_only = OFF");

    result = {};
    Order::submit(changed, "address", connection, db.get_handle(), result);
    assert(result.removed.size() == 1 && confirmed.empty() && sent.size() == accepted);
    assert(!changed.is_empty() && db.get_integer("SELECT count(*) FROM cart_item") == 0);
    // A late receipt cannot clear another version of this cart.
    Order::apply(cart, changed, result);
    assert(cart.get_quantity() == second.quantity);
    Order::apply(changed, changed, result);
    assert(changed.is_empty());
}
