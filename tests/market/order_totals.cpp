#include "order_fixture.hpp"
#include <limits>

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Logger::instance().set_level(LogLevel::Error);
    Cart cart;
    auto order = [&] {
        sent.clear();
        lookups.clear();
        Buyer::load(cart);
        Order().create_order(cart, "");
    };
    auto check = [](double expected) {
        assert(sent.size() == 1);
        std::cerr << "Expected " << expected << " XMR, got " << sent[0].get_total() << '\n';
        assert(sent[0].get_total() == expected && sent[0].get_subtotal() == expected);
        assert(sent[0].get_discount() == 0 && sent[0].get_shipping_cost() == 0);
    };

    line("a", 50, "USD", 2);
    line("b", 0.25, "XMR");
    order();
    check(0.75);
    assert(lookups["USD"] == 1 && lookups["XMR"] == 0);

    line("a", 0.25, "XMR");
    line("b", 50, "USD", 2);
    order();
    check(0.75);

    line("a", 0.25, "XMR");
    line("b", 50, "USD", 2);
    line("c", 10, "USD", 5, "another");
    order();
    assert(sent.size() == 2 && lookups["USD"] == 1);
    for (const auto& part : sent) {
        const auto seller = part.get_items().front().seller_id;
        assert(part.get_total() == (seller == "another" ? 0.25 : 0.75));
    }

    line("a", 0.125, "XMR", 3);
    order();
    check(0.375);
    assert(lookups.empty());

    line("a", 0.01, "USD", 3);
    line("b", 0.05, "usd");
    order();
    check(0.0004);
    assert(lookups["USD"] == 1);

    rates["USD"] = 3;
    line("a", 1, "USD");
    order();
    check(0.333333333333);

    for (double bad : {0.0, -1.0, std::numeric_limits<double>::infinity(),
                       std::numeric_limits<double>::quiet_NaN()}) {
        rates["USD"] = bad;
        line("a", 20, "USD");
        order();
        assert(sent.empty() && cart.get_quantity() == 1);
        assert(db.get_integer("SELECT count(*) FROM cart_item") == 1);
        cart.empty();
    }
    line("a", 0.125, "XMR");
    line("b", 5, "USD", 2, "another");
    order();
    assert(sent.empty() && cart.get_quantity() == 3);
    cart.empty();

    line("a", 10, "UNKNOWN");
    order();
    assert(sent.empty() && cart.get_quantity() == 1);
    cart.empty();

    line("a", 1e-14, "XMR");
    order();
    assert(sent.empty() && cart.get_quantity() == 1);
    cart.empty();

    line("a", 1e30, "XMR");
    order();
    assert(sent.empty() && cart.get_quantity() == 1);
}
