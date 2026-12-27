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

    // Persist purchases before handing results to the UI, even if it has closed.
    const Cart original = cart;
    Cart snapshot = cart;
    put_replies = {"partial", "error"};
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(sent.size() == 2 && confirmed.size() == 1);
    assert(cart.get_quantity() == 5 && snapshot.get_quantity() == 5);
    assert(lookups["USD"] == 1);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 5 - sent.front().get_items().front().quantity);

    // Only the seller that acknowledged the order should disappear.
    Order::apply(cart, snapshot, result);
    const auto first = sent.front().get_items().front();
    const auto second = sent.back().get_items().front();
    assert(!cart.in_cart(first.key) && cart.in_cart(second.key));
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == second.quantity);

    snapshot = cart;
    result = {};
    put_replies = {"error"};
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && put_replies.empty());
    Order::apply(cart, snapshot, result);
    assert(cart.in_cart(second.key));
    // Missing data must not turn into an incomplete submission.
    const auto listing = listings[second.key];
    listings[second.key] = "";
    const auto count = sent.size();
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == count);
    auto shortStock = nlohmann::json::parse(listing);
    shortStock["quantity"] = second.quantity - 1;
    listings[second.key] = shortStock.dump();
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

    // A second session can load the old cart while the first PUT is in flight.
    // Losing the UI callback must not let it buy an already removed line again.
    const auto attempts = sent.size();
    Order::Receipts duplicate;
    Order::submit(original, "address", connection, db.get_handle(), duplicate);
    assert(duplicate.confirmed.empty() && sent.size() == attempts);

    // A changed row and a failed DELETE both stay untouched in memory.
    db.execute("UPDATE cart_item SET quantity=7");
    Order::submit(snapshot, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == attempts && result.removed.empty());
    Order::apply(cart, snapshot, result);
    assert(cart.get_quantity() == second.quantity);
    Cart changed;
    Buyer::load(changed);
    assert(changed.get_quantity() == 7);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 7);
    result = {};
    db.execute("PRAGMA query_only = ON");
    put_replies = {"self"};
    Order::submit(changed, "address", connection, db.get_handle(), result);
    assert(confirmed.size() == 1 && result.removed.empty());
    Order::apply(changed, changed, result);
    // Adding more of the same item cannot turn local cleanup into another purchase.
    assert(changed.add("buyer", second.key, 1) != CartError::Ok);
    assert(changed.get_quantity() == 7);
    const auto accepted = sent.size();
    result = {};
    Order::submit(changed, "address", connection, db.get_handle(), result);
    assert(confirmed.empty() && sent.size() == accepted && result.removed.empty());
    Order::apply(changed, changed, result);
    db.execute("PRAGMA query_only = OFF");

    // A fresh login has no in-memory cleanup flags. The manager passes on
    // only the matching buyer's outstanding local work.
    Cart loggedBackIn;
    Buyer::load(loggedBackIn);
    auto cleanup = result.deferred;
    assert(cleanup.size() == 1);
    result = {};
    result.deferred = cleanup;
    Order::submit(loggedBackIn, "address", connection, db.get_handle(), result);
    assert(result.removed.size() == 1 && confirmed.empty() && sent.size() == accepted);
    assert(!changed.is_empty() && db.get_integer("SELECT count(*) FROM cart_item") == 0);
    // A late receipt cannot clear another version of this cart.
    Order::apply(cart, changed, result);
    assert(cart.get_quantity() == second.quantity);
    Order::apply(changed, changed, result);
    assert(changed.is_empty());

    // If SQLite already lost that row or the buyer changed it, the old
    // cleanup is complete. It must neither lock checkout nor erase new data.
    for (int quantity : {0, 8}) {
        if (quantity) line(second.key, 10, "USD", quantity, second.seller_id);
        Cart reopened;
        Buyer::load(reopened);
        result = {};
        result.deferred = cleanup;
        Order::submit(reopened, "address", connection, db.get_handle(), result);
        Order::apply(reopened, reopened, result);
        assert(result.deferred.empty() && sent.size() == accepted);
        assert(reopened.get_quantity() == quantity);
        assert(db.get_integer("SELECT coalesce(sum(quantity), 0) FROM cart_item") == quantity);
    }
    db.execute("DELETE FROM cart_item");

    // A timeout leaves the outcome unknown. A second click can check only
    // the original order, even if the daemon still has no answer.
    line("hat", 10, "USD", 1);
    Cart retry;
    Buyer::load(retry);
    result = {};
    put_replies = {"", "ok"};
    Order::submit(retry, "address", connection, db.get_handle(), result);
    Order::apply(retry, retry, result);
    const auto pendingId = sent.back().get_id();
    const auto pending = result.pending;
    Cart returned;
    Buyer::load(returned);
    assert(result.confirmed.empty() && put_replies.size() == 1);
    for (const auto& value : {std::string{}, std::string{"different order"}, pendingId}) {
        listings["key"] = value;
        result = {};
        if (value == pendingId) {
            result.pending = pending;
            Order::submit(returned, "address", connection, db.get_handle(), result);
        } else {
            Order::submit(retry, "address", connection, db.get_handle(), result);
        }
        Order::apply(retry, retry, result);
        assert(put_replies.size() == 1 && sent.back().get_id() == pendingId);
        assert(retry.is_empty() == (value == pendingId));
    }
    assert(result.confirmed.size() == 1 && result.confirmed[0]->get_id() == pendingId);
}
