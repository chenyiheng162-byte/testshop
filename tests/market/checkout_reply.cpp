#include "order_fixture.hpp"

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Logger::instance().set_level(LogLevel::Error);
    Cart cart;
    line("one", 12, "USD", 2);
    Buyer::load(cart);

    for (const auto& response : {"error", ""}) {
        put_replies = {response};
        Order().create_order(cart, "");
        assert(put_replies.empty());
        assert(cart.get_quantity() == 2);
        assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 2);
    }
    // An unrelated line saved after this cart was loaded is not in this order.
    line("later", 5, "USD");
    Order().create_order(cart, "");
    assert(cart.is_empty() && db.get_integer("SELECT count(*) FROM cart_item") == 1);
    assert(db.get_text("SELECT listing_key FROM cart_item") == "later");
    db.execute("DELETE FROM cart_item");

    line("a", 10, "USD");
    line("b", 15, "USD", 2);
    line("c", 20, "USD", 3, "other");
    Buyer::load(cart);
    sent.clear();
    put_replies = {"ok", "error"};
    Order().create_order(cart, "");
    assert(sent.size() == 2 && put_replies.empty());
    // Seller iteration order is unspecified. Only the unconfirmed seller remains.
    for (const auto& item : sent.front().get_items()) assert(!cart.in_cart(item.key));
    for (const auto& item : sent.back().get_items()) assert(cart.in_cart(item.key));
    assert(cart.get_quantity() == 3);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 3);

    Cart reopened;
    Buyer::load(reopened);
    sent.clear();
    Order().create_order(reopened, "");
    assert(sent.size() == 1 && reopened.is_empty());
    assert(db.get_integer("SELECT count(*) FROM cart_item") == 0);

    line("a", 10, "USD");
    line("b", 15, "USD", 1, "other");
    Buyer::load(reopened);
    sent.clear();
    put_replies = {""};
    Order().create_order(reopened, "");
    assert(sent.size() == 1 && reopened.get_quantity() == 2);
}
