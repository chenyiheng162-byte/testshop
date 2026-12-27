#include "order.hpp"

#include "cart.hpp"
#include "../price_api/currency_converter.hpp" // currency converter, enums.hpp
#include "../settings.hpp" // neroshop::lua_state
#include "../database/database.hpp"
#include "submission.hpp"
#include <cmath>
#include "../tools/logger.hpp"
#include "../tools/string.hpp"
#include "../tools/uuid.hpp" // neroshop::uuid::generate()
#include "../protocol/p2p/serializer.hpp"
#include "../protocol/transport/client.hpp"
#include "../tools/timestamp.hpp"
#include "../protocol/rpc/protobuf.hpp"

#include <limits>
#include <optional>
#include <map>
#include <sstream>
#include <unordered_map>

#include <nlohmann/json.hpp>

namespace neroshop {
////////////////////
Order::Order() : status(OrderStatus::New), subtotal(0.00), discount(0.00), shipping_cost(0.00), total(0.00), 
    payment_option(PaymentOption::Escrow), payment_coin(PaymentCoin::XMR), delivery_option(DeliveryOption::Shipping)
{}

Order::Order(const std::string& id, const std::string& date, OrderStatus status, const std::string& customer_id,
	    double subtotal, double discount, double shipping_cost, double total, PaymentOption payment_option,
	    PaymentCoin payment_coin, DeliveryOption delivery_option, const std::string& notes,
	    const std::vector<OrderItem>& items)
	: id(id), date(date), status(status), customer_id(customer_id), subtotal(subtotal), discount(discount),
	  shipping_cost(shipping_cost), total(total), payment_option(payment_option), payment_coin(payment_coin),
	  delivery_option(delivery_option), notes(notes), items(items)
{}

Order::~Order() {
#ifdef NEROSHOP_DEBUG
    std::cout << "order deleted\n";
#endif    
}
////////////////////
////////////////////
void Order::create_order(Cart& cart, const std::string& shipping_address) {
    auto *database = get_client_database();
    if (!database) return;
    Receipts receipts;
    submit(cart, shipping_address, *Client::get_main_client(), database->get_handle(), receipts);
    apply(cart, cart, receipts);
}

struct PendingOrder {
    std::shared_ptr<Order> order;
    PendingWrite write;
};

void Order::apply(Cart& cart, const Cart& snapshot, const Receipts& receipts) {
    if (cart.id != snapshot.id || cart.owner_id != snapshot.owner_id) return;
    cart.pending_order = receipts.pending;
    // The worker has already updated SQLite. Never erase a row that has changed
    // since the click, even if the same listing is still in the cart.
    auto find = [&](const OrderItem& item) {
        return std::find_if(cart.contents.begin(), cart.contents.end(), [&](const CartItem& line) {
            return line.key == item.key && line.seller_id == item.seller_id && line.quantity == item.quantity;
        });
    };
    for (const auto& item : receipts.removed) {
        auto row = find(item);
        if (row == cart.contents.end()) continue;
        cart.pending_removals.erase(item.key);
        cart.contents.erase(row);
    }
    for (const auto& item : receipts.deferred) {
        auto row = find(item);
        if (row != cart.contents.end()) cart.pending_removals[item.key] = *row;
    }
}

enum class CartRow { Matched, Changed, Failed };

static CartRow match_cart_row(sqlite3 *db, const Cart& cart, const OrderItem& item, bool remove) {
    // Cart::add can create a cart after login, leaving its in-memory ID empty.
    const std::string sql = std::string(remove ? "DELETE" : "SELECT 1") +
        " FROM cart_item WHERE cart_id = (SELECT uuid FROM cart WHERE user_id = ?1 "
        "AND (?2 = '' OR uuid = ?2) LIMIT 1) AND listing_key = ?3 AND seller_id = ?4 AND quantity = ?5";
    sqlite3_stmt *stmt = nullptr;
    if (sqlite3_prepare_v2(db, sql.c_str(), -1, &stmt, nullptr) != SQLITE_OK) return CartRow::Failed;
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
    if (sqlite3_bind_text(stmt, 1, cart.get_owner_id().c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 2, cart.get_id().c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 3, item.key.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 4, item.seller_id.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_int64(stmt, 5, item.quantity) != SQLITE_OK) return CartRow::Failed;
    const int status = sqlite3_step(stmt);
    if (!remove) return status == SQLITE_ROW ? CartRow::Matched : CartRow::Changed;
    if (status != SQLITE_DONE) return CartRow::Failed;
    return sqlite3_changes(db) == 1 ? CartRow::Matched : CartRow::Changed;
}

static bool valid_listing(const nlohmann::json& listing, const CartItem& line) {
    if (!listing.is_object() || listing.value("metadata", nlohmann::json{}) != "listing" ||
        listing.value("seller_id", nlohmann::json{}) != line.seller_id ||
        !listing.contains("product") || !listing["product"].contains("name") ||
        !listing["product"]["name"].is_string() || !listing.contains("quantity") ||
        !listing["quantity"].is_number_integer() || listing["quantity"] < 0 ||
        listing["quantity"] > std::numeric_limits<int>::max()) return false;
    const auto limit = listing.find("quantity_per_order");
    return limit == listing.end() || (limit->is_number_integer() &&
        (*limit == 0 || *limit >= line.quantity));
}

// One lookup per currency across all sellers in this checkout.
static std::optional<double> subtotal_in_xmr(
    const std::vector<OrderItem>& items, const std::unordered_map<std::string, nlohmann::json>& listings,
    std::map<std::string, double>& rates, const std::atomic_bool* cancelled) {
    std::map<std::string, long double> amounts;
    for (const auto& item : items) {
        const auto& listing = listings.at(item.key);
        if (!listing.contains("currency") || !listing["currency"].is_string() ||
            !listing.contains("price") || !listing["price"].is_number()) return std::nullopt;
        const auto currency = string_tools::upper(listing["currency"].get<std::string>());
        const auto price = listing["price"].get<long double>();
        if (!std::isfinite(price) || price < 0) return std::nullopt;
        amounts[currency] += item.quantity * price;
    }

    long double subtotal = 0;
    for (const auto& [currency, amount] : amounts) {
        if (cancelled && *cancelled) return std::nullopt;
        auto [quote, inserted] = rates.emplace(currency, 1.0);
        if (inserted && currency != "XMR") {
#if defined(NEROSHOP_USE_QT)
            quote->second = Converter::get_xmr_price(currency, cancelled);
#else
            quote->second = Converter::get_xmr_price(currency);
#endif
        }
        if (!std::isfinite(quote->second) || quote->second <= 0) return std::nullopt;
        subtotal += amount / quote->second;
    }
    constexpr long double scale = 1'000'000'000'000.0L;
    const auto atomic = std::round(subtotal * scale);
    if (!std::isfinite(atomic) || atomic >= std::ldexp(1.0L, 64) ||
        (subtotal > 0 && atomic == 0)) return std::nullopt;
    return static_cast<double>(atomic / scale);
}

void Order::submit(const Cart& cart, const std::string& shipping_address, Client& client,
                   sqlite3 *db, Receipts& receipts, const std::atomic_bool *cancelled) {
    if (!db || cart.owner_id.empty() || (cancelled && *cancelled)) return;

    // Stop attempting writes in this batch after the first SQLite error. A
    // second click for the same lines retries local cleanup, never the order.
    bool failed = false;
    auto remove = [&](const OrderItem& item) {
        auto result = failed ? CartRow::Failed : match_cart_row(db, cart, item, true);
        if (result == CartRow::Failed) {
            failed = true;
            receipts.deferred.push_back(item);
        } else {
            // The old line is gone even if another session already removed
            // or changed it. apply() leaves a replacement quantity alone.
            receipts.removed.push_back(item);
        }
    };
    // A different login may have reloaded the cart before SQLite could
    // remove a confirmed order. Never send it again to retry the cleanup.
    if (!receipts.deferred.empty()) {
        std::vector<OrderItem> retry;
        retry.swap(receipts.deferred);
        for (const auto& item : retry) remove(item);
        return;
    }
    // A lost reply can still mean success. Check the original order ID
    // and payload before allowing this cart to start another purchase.
    if (!receipts.pending) receipts.pending = cart.pending_order;
    if (receipts.pending) {
        auto& pending = *receipts.pending;
        if (!pending.write.check(client)) return;
        receipts.confirmed.push_back(pending.order);
        for (const auto& item : pending.order->items) remove(item);
        receipts.pending.reset();
        return;
    }
    if (cart.is_empty()) {
        log_error("You are unable to place an order because your cart is empty");
        return;
    }
    for (const auto& line : cart.contents) {
        const auto old = cart.pending_removals.find(line.key);
        if (old != cart.pending_removals.end() && old->second.seller_id == line.seller_id &&
            old->second.quantity == line.quantity) {
            remove({line.key, line.quantity, line.seller_id});
        }
    }
    if (!receipts.removed.empty() || !receipts.deferred.empty()) return;

    // Validate the whole snapshot before the first PUT. Grouping while reading
    // avoids requesting the first lines twice when switching to a batch.
    std::unordered_map<std::string, nlohmann::json> listings;
    std::unordered_map<std::string, std::vector<OrderItem>> groups;
    for (const auto& line : cart.contents) {
        if ((cancelled && *cancelled) || line.key.empty() || !line.quantity ||
            line.seller_id.empty() || listings.count(line.key)) return;
        if (line.seller_id == cart.owner_id) {
            log_error("You cannot order from yourself");
            return;
        }
        // The buyer may have signed back in before an earlier receipt arrived.
        // Never submit lines already purchased or edited.
        const OrderItem item{line.key, line.quantity, line.seller_id};
        if (match_cart_row(db, cart, item, false) != CartRow::Matched) return;
        std::string bytes;
        if (!readValue(client, line.key, bytes)) return;
        auto listing = nlohmann::json::parse(bytes, nullptr, false);
        if (!valid_listing(listing, line)) return;
        if (listing["quantity"] < line.quantity) {
            log_error("Order request failed (Reason: Quantity has surpassed the stock available for the following item: {})",
                      listing["product"]["name"].get<std::string>());
            return;
        }
        listings.emplace(line.key, std::move(listing));
        groups[line.seller_id].push_back(item);
    }

    std::map<std::string, double> rates;
    History orders;
    for (const auto& [seller, items] : groups) {
        const auto subtotal = subtotal_in_xmr(items, listings, rates, cancelled);
        if (!subtotal) return;
        orders.push_back(std::make_shared<Order>(uuid::generate(), timestamp::get_current_utc_timestamp(),
            OrderStatus::New, cart.owner_id, *subtotal, 0.0, 0.0, *subtotal, PaymentOption::Escrow,
            PaymentCoin::XMR, DeliveryOption::Shipping, shipping_address, items));
    }

    receipts.confirmed.reserve(orders.size());
    receipts.removed.reserve(cart.contents.size());
    receipts.deferred.reserve(cart.contents.size());
    for (const auto& order : orders) {
        if (cancelled && *cancelled) return;
        auto data = Serializer::serialize(*order);
        if (cancelled && *cancelled) return;
        receipts.pending = std::make_shared<PendingOrder>();
        receipts.pending->order = order;
        if (!receipts.pending->write.send(client, std::move(data))) {
            if (!receipts.pending->write.sent()) receipts.pending.reset();
            return;
        }
        receipts.pending.reset();
        receipts.confirmed.push_back(order);
        // The page may already be gone. Persist each seller's receipt here,
        // even on shutdown, without holding a database lock during IPC.
        for (const auto& item : order->items) remove(item);
        if (!receipts.deferred.empty()) {
            log_error("Order {} was submitted but the cart could not be updated", order->id);
            return;
        }
        log_info("Thank you for using neroshop.");
        log_info("You have ordered: ");
        for (const auto& item : order->items) {
            const auto name = listings.at(item.key)["product"]["name"].get<std::string>();
            std::cout << "\033[0;94m" << name << " (x" << item.quantity << ")\033[0m" << std::endl;
        }
    }
    if (orders.size() != 1) return;
    log_info("Sit tight as we notify the seller(s) about your order.");
    // Reuse a quote already fetched for this order for the optional display.
    const auto settings = nlohmann::json::parse(load_json(), nullptr, false);
    const auto preferred = settings.find("preferred_currency");
    const auto currency = preferred != settings.end() && preferred->is_string()
        ? string_tools::upper(preferred->get<std::string>()) : "USD";
    const auto quote = rates.find(currency);
    const auto print_amount = [&](const char* label, double xmr) {
        std::ostringstream amount;
        amount << label << std::fixed << std::setprecision(12) << xmr << " xmr";
        if (currency != "XMR" && quote != rates.end()) {
            amount << " (" << Converter::get_currency_sign(currency)
                   << std::setprecision(2) << xmr * quote->second << " " << currency << ")";
        }
        std::cout << amount.str() << '\n';
    };
    print_amount("Subtotal: ", orders.front()->subtotal);
    print_amount("Shipping: ", orders.front()->shipping_cost);
    print_amount("Order total: ", orders.front()->total);
}
////////////////////
void Order::cancel_order()
{
    // cannot cancel order if it has been at least 12 hours or more
    // sellers can request that a buyer cancels an order
    // only a buyer can cancel an order
    set_status( OrderStatus::Cancelled );
}
////////////////////
void Order::change_order()
{}
////////////////////
////////////////////
void Order::set_id(const std::string& id) {
    this->id = id;
}

void Order::set_date(const std::string& date) {
    this->date = date;
}

void Order::set_status(OrderStatus status) { 
    this->status = status;
}

void Order::set_status_by_string(const std::string& status) {
    if(status == "New") set_status(OrderStatus::New);
    if(status == "Pending") set_status(OrderStatus::Pending);
    if(status == "Processing") set_status(OrderStatus::Processing);
    if(status == "Shipped") set_status(OrderStatus::Shipped);
    if(status == "Ready For Pickup") set_status(OrderStatus::ReadyForPickup);
    if(status == "Delivered") set_status(OrderStatus::Delivered);
    if(status == "Cancelled") set_status(OrderStatus::Cancelled);
    if(status == "Failed") set_status(OrderStatus::Failed);
    if(status == "Returned") set_status(OrderStatus::Returned);
    if(status == "Disputed") set_status(OrderStatus::Disputed);
    if(status == "Declined") set_status(OrderStatus::Declined);
    //if(status == "") set_status(OrderStatus::);
}

void Order::set_customer_id(const std::string& customer_id) {
    this->customer_id = customer_id;
}

void Order::set_subtotal(double subtotal) {
    this->subtotal = subtotal;
}

void Order::set_discount(double discount) {
    this->discount = discount;
}

void Order::set_shipping_cost(double shipping_cost) {
    this->shipping_cost = shipping_cost;
}

void Order::set_total(double total) {
    this->total = total;
}

void Order::set_payment_method(PaymentMethod payment_method) {
    this->payment_method = payment_method;
}

void Order::set_payment_method_by_string(const std::string& payment_method) {
    if(payment_method == "Crypto") set_payment_method(PaymentMethod::Crypto);
    if(payment_method == "Cash") set_payment_method(PaymentMethod::Cash);
    if(payment_method == "Card") set_payment_method(PaymentMethod::Card);
    if(payment_method == "DigitalApp") set_payment_method(PaymentMethod::DigitalApp);
    if(payment_method == "PreciousMetal") set_payment_method(PaymentMethod::PreciousMetal);
    if(payment_method == "Goldback") set_payment_method(PaymentMethod::Goldback);
}

void Order::set_payment_option(PaymentOption payment_option) {
    this->payment_option = payment_option;
}

void Order::set_payment_option_by_string(const std::string& payment_option) {
    if(payment_option == "Escrow") set_payment_option(PaymentOption::Escrow);
    if(payment_option == "Multisig") set_payment_option(PaymentOption::Multisig);
    if(payment_option == "Finalize") set_payment_option(PaymentOption::Finalize);
}

void Order::set_payment_coin(PaymentCoin payment_coin) {
    this->payment_coin = payment_coin;
}

void Order::set_payment_coin_by_string(const std::string& payment_coin) {
    if(payment_coin == "None") set_payment_coin(PaymentCoin::None);
    if(payment_coin == "XMR") set_payment_coin(PaymentCoin::XMR);
    if(payment_coin == "WOW") set_payment_coin(PaymentCoin::WOW);
    //if(payment_coin == "") set_payment_coin(PaymentCoin::);
}

void Order::set_delivery_option(DeliveryOption delivery_option) {
    this->delivery_option = delivery_option;
}

void Order::set_delivery_option_by_string(const std::string& delivery_option) {
    if(delivery_option == "Shipping") set_delivery_option(DeliveryOption::Shipping);
    if(delivery_option == "Pickup") set_delivery_option(DeliveryOption::Pickup);
    if(delivery_option == "Digital") set_delivery_option(DeliveryOption::Digital);
}

void Order::set_notes(const std::string& notes) {
    this->notes = notes;
}

void Order::set_items(const std::vector<OrderItem>& items) {
    this->items = items;
}
////////////////////
////////////////////
std::string Order::get_id() const {
    return id;
}

neroshop::OrderStatus Order::get_status() const {
    return status;
}

std::string Order::get_status_as_string() const {
    switch(status) {
        case OrderStatus::New: return "New";
        case OrderStatus::Pending: return "Pending";
        case OrderStatus::Processing: return "Processing";
        case OrderStatus::Shipped: return "Shipped";
        case OrderStatus::ReadyForPickup: return "Ready For Pickup"; //case OrderStatus::Ready: return "Ready For Pickup";
        case OrderStatus::Delivered: return "Delivered"; //case OrderStatus::Done: return "Delivered";
        case OrderStatus::Cancelled: return "Cancelled";
        case OrderStatus::Failed: return "Failed";
        case OrderStatus::Returned: return "Returned";
        case OrderStatus::Disputed: return "Disputed";
        case OrderStatus::Declined: return "Declined";
        //case OrderStatus::: return "";
        default: return "New";
    }
}

std::string Order::get_date() const {
    return date;
}

std::string Order::get_customer_id() const {
    return customer_id;
}

double Order::get_subtotal() const {
    return subtotal;
}

double Order::get_discount() const {
    return discount;
}

double Order::get_shipping_cost() const {
    return shipping_cost;
}

double Order::get_total() const {
    return total;
}

PaymentMethod Order::get_payment_method() const {
    return payment_method;
}

neroshop::PaymentOption Order::get_payment_option() const {
    return payment_option;
}

neroshop::PaymentCoin Order::get_payment_coin() const {
    return payment_coin;
}

neroshop::DeliveryOption Order::get_delivery_option() const {
    return delivery_option;
}

std::string Order::get_notes() const {
    return notes;
}

std::vector<neroshop::OrderItem> Order::get_items() const {
    return items;
}
////////////////////
////////////////////
bool Order::is_cancelled() const {
    return (status == OrderStatus::Cancelled);
}
////////////////////
////////////////////
}
