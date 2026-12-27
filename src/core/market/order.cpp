#include "order.hpp"

#include "cart.hpp"
#include "../price_api/currency_converter.hpp" // currency converter, enums.hpp
#include "../settings.hpp" // neroshop::lua_state
#include "../database/database.hpp"
#include <cmath>
#include "../tools/logger.hpp"
#include "../tools/string.hpp"
#include "../tools/uuid.hpp" // neroshop::uuid::generate()
#include "../protocol/p2p/serializer.hpp"
#include "../protocol/transport/client.hpp"
#include "../tools/timestamp.hpp"
#include "../protocol/rpc/protobuf.hpp"

#include <unordered_set>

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
void Order::apply(Cart& cart, const Cart& snapshot, const Receipts& receipts) {
    if (cart.id != snapshot.id || cart.owner_id != snapshot.owner_id) return;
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

static bool remove_purchased(sqlite3 *db, const Cart& cart, const std::string& cart_id, const OrderItem& item) {
    static constexpr char sql[] =
        "DELETE FROM cart_item WHERE cart_id = (SELECT uuid FROM cart WHERE user_id = ?1 "
        "AND uuid = ?2) AND listing_key = ?3 AND seller_id = ?4 AND quantity = ?5";
    sqlite3_stmt *stmt = nullptr;
    if (sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr) != SQLITE_OK) return false;
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
    if (sqlite3_bind_text(stmt, 1, cart.get_owner_id().c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 2, cart_id.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 3, item.key.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_text(stmt, 4, item.seller_id.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
        sqlite3_bind_int64(stmt, 5, item.quantity) != SQLITE_OK ||
        sqlite3_step(stmt) != SQLITE_DONE) return false;
    return sqlite3_changes(db) == 1;
}

struct Order::Submission {
    Client& client;
    sqlite3* db;
    const Cart& cart;
    const std::string& cart_id;
    Receipts& receipts;
    const std::atomic_bool* stop;

    bool cancelled() const { return stop && *stop; }
    bool valid(double amount) const {
        return std::isfinite(amount) && amount >= 0 && amount < std::ldexp(1.0, 64) * 1e-12;
    }
    void remove(const OrderItem& item) {
        if (receipts.deferred.empty() && remove_purchased(db, cart, cart_id, item))
            receipts.removed.push_back(item);
        else
            receipts.deferred.push_back(item);
    }

    bool publish(const Order& order) {
        if (cancelled()) return false;
        auto data = Serializer::serialize(order);
        if (cancelled()) return false;
        std::vector<uint8_t> bytes;
        client.put(data.first, data.second, bytes);
        DhtMessage reply;
        if (bytes.empty() || !reply.ParseFromArray(bytes.data(), static_cast<int>(bytes.size())) ||
            !reply.has_response()) return false;
        receipts.confirmed.push_back(std::make_shared<Order>(order));
        for (const auto& item : order.items) remove(item);
        return receipts.deferred.empty();
    }
};

void Order::submit(const Cart& cart, const std::string& shipping_address, Client& client,
                   sqlite3 *db, Receipts& receipts, const std::atomic_bool *cancelled) {
    if (cart.is_empty()) {
        log_error("You are unable to place an order because your cart is empty");
        return;
    }
    if (!db || cart.owner_id.empty() || (cancelled && *cancelled)) return;

    for (const auto& line : cart.contents)
        if (!line.quantity || line.seller_id.empty() || line.seller_id == cart.owner_id) return;

    // Older callers can pass a cart created since login without its saved id.
    // Resolve it once, before any PUT, and never guess between multiple carts.
    std::string cart_id = cart.id;
    if (cart_id.empty()) {
        sqlite3_stmt *stmt = nullptr;
        if (sqlite3_prepare_v2(db, "SELECT uuid FROM cart WHERE user_id = ?1", -1, &stmt, nullptr) != SQLITE_OK) return;
        std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
        if (sqlite3_bind_text(stmt, 1, cart.owner_id.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK ||
            sqlite3_step(stmt) != SQLITE_ROW) return;
        const auto *id = reinterpret_cast<const char *>(sqlite3_column_text(stmt, 0));
        if (!id || !*id) return;
        cart_id = id;
        if (sqlite3_step(stmt) != SQLITE_DONE) return;
    }

    Submission run{client, db, cart, cart_id, receipts, cancelled};
    for (const auto& line : cart.contents) {
        const auto old = cart.pending_removals.find(line.key);
        if (old != cart.pending_removals.end() && old->second.seller_id == line.seller_id &&
            old->second.quantity == line.quantity)
            run.remove({line.key, line.quantity, line.seller_id});
    }
    if (!receipts.removed.empty() || !receipts.deferred.empty()) return;

    Order coordinator;
    coordinator.job = &run;
    coordinator.create_order(cart, shipping_address);
}

static nlohmann::json get_listing_object(const std::string& listing_key, Client* client) {
    // Get the value of the corresponding key from the DHT
    std::vector<uint8_t> response;
    client->get(listing_key, response);
    // Skip empty and invalid responses
    if(response.empty()) return nlohmann::json();
    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage resp_msg;
    if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
        return nlohmann::json(); // Parsing error, return empty object
    }
    if (resp_msg.has_error()) {
        log_trace("Received error (get): {}", resp_msg.error().DebugString());
        // Remove obsolete key from local storage
        std::vector<uint8_t> response2;
        client->remove(listing_key, response2);
        neroshop::DhtMessage resp_msg2;
        if (resp_msg2.ParseFromArray(response2.data(), static_cast<int>(response2.size()))) {
            if(resp_msg2.has_response()) log_info("Removed key {}", listing_key);//log_trace("Received response (remove): {}", resp_msg2.response().DebugString());
        }
        return nlohmann::json(); // Key is lost or missing from DHT, return empty object
    } else if(resp_msg.has_response()) {
        log_trace("Received response (get): {}", resp_msg.response().DebugString());
    }
    
    const auto& payload = resp_msg.response().response();
    const auto& data_map = payload.data();
    if (data_map.find("value") != data_map.end()) {
        std::string value = data_map.at("value");
    #endif
        nlohmann::json value_obj = nlohmann::json::parse(value);
        assert(value_obj.is_object());//std::cout << value_obj.dump(4) << "\n";
        std::string metadata = value_obj["metadata"].get<std::string>();
        if (metadata != "listing") { std::cerr << "Invalid metadata. \"listing\" expected, got \"" << metadata << "\" instead\n"; return nlohmann::json(); }
        return value_obj;
    }
    return nlohmann::json(); // Return an empty JSON object if "value" is not found or not a string
}
////////////////////
void Order::create_order(const neroshop::Cart& cart, const std::string& shipping_address) {
    // Transition from Sqlite to DHT:
    if(cart.is_empty()) {
        neroshop::log_error("You are unable to place an order because your cart is empty");
        return;
    }
    //----------------------------------------------------------------------------
    std::vector<OrderItem> order_items;
    double subtotal = 0.00, discount = 0.00, shipping_cost = 0.00, total = 0.00;
    std::string currency = "USD"; // default
    std::unordered_map<std::string, nlohmann::json> listing_cache;
    std::string first_seller_id;
    //----------------------------------------------------------------------------
    for (const auto& [listing_key, listing_qty, seller_id] : cart.contents) {
        if (job && job->cancelled()) return;
        nlohmann::json listing_obj = get_listing_object(listing_key, job ? &job->client : Client::get_main_client());
        if (job && (job->cancelled() || !listing_obj.contains("seller_id") || listing_obj["seller_id"] != seller_id)) return;
        if(listing_obj.contains("metadata")) {
            if(!listing_obj.contains("metadata")) { std::cout << "No metadata found"; return; }
            std::string metadata = listing_obj["metadata"].get<std::string>();
            if(metadata != "listing") { neroshop::log_error("Invalid metadata\n"); return; }
            listing_cache.insert({listing_key, listing_obj});
            std::string product_name = listing_obj["product"]["name"].get<std::string>();
        
            // Make sure there is a seller for the item
            if(seller_id.empty()) {
                neroshop::log_error("No seller found for the following item: " + product_name);
                // TODO: Remove this item from cart
                return;
            }
            
            // Prevent customer from purchasing their own products
            if(cart.owner_id == seller_id) {
                neroshop::log_error("You cannot order from yourself");
                return;
            }
            
            // Save the seller ID of the first item in the cart
            if (first_seller_id.empty()) {
                first_seller_id = seller_id;
            }
            // Compare the seller ID with the seller ID of the first item
            if (seller_id != first_seller_id) {
                ////neroshop::log_error("You cannot order items from different sellers in a single order");
                // TODO: Switch to batch mode (create order in batches)
                std::cout << "Order contains items from different sellers.\n\033[1;35mSwitching to batch mode\033[0m\n";
                create_order_batch(cart, shipping_address);
                return;
            }
            
            // Get currency that product is priced in
            currency = listing_obj["currency"].get<std::string>();
            
            // Get sales price
            double sales_price = listing_obj["price"].get<double>();
            
            // Calculate the subtotal (price of all items combined)
            subtotal += listing_qty * sales_price;
            // Deal with the discount later ...
        
            // Check again to see if item is still in stock
            int quantity = listing_obj["quantity"].get<int>();
            if(quantity < listing_qty) {
                neroshop::log_error("Order request failed (Reason: Quantity has surpassed the stock available for the following item: " + product_name + ")");
                return;
            }
            if(quantity <= 0) {
                neroshop::log_error("Order request failed (Reason: The following item is out of stock: " + listing_obj["product"]["name"].get<std::string>() + ")");
                return;
            }
            
            // Add each product to order_item of the same order_id
            order_items.emplace_back(OrderItem{listing_key, static_cast<unsigned int>(listing_qty), seller_id});
            // Only the seller can reduce stock quantity of each purchased item
        }
    }
    //----------------------------------------------------------------------------
    // Calculate total
    // Convert price to Monero (XMR)
    double subtotal_monero = neroshop::Converter::convert_to_xmr(subtotal, currency);
    double discount_monero = neroshop::Converter::convert_to_xmr(discount, currency);
    double shipping_cost_monero = neroshop::Converter::convert_to_xmr(shipping_cost, currency);
    total = (subtotal - discount) + shipping_cost;
    double total_monero = neroshop::Converter::convert_to_xmr(total, currency);
    if (job && (job->cancelled() || !job->valid(subtotal_monero) || !job->valid(discount_monero) ||
                !job->valid(shipping_cost_monero) || !job->valid(total_monero) || (total > 0 && total_monero == 0))) return;
    // Convert monero to piconero (for storing in DHT)
    double piconero = 0.000000000001;
    uint64_t subtotal_piconero = subtotal_monero / piconero;
    uint64_t discount_piconero = discount_monero / piconero;
    uint64_t shipping_cost_piconero = shipping_cost_monero / piconero;
    uint64_t total_piconero = total_monero / piconero;
    //----------------------------------------------------------------------------
    // Construct the order
    std::string order_id = neroshop::uuid::generate();
    std::string created_at = neroshop::timestamp::get_current_utc_timestamp();
    auto order_status = OrderStatus::New;
    std::string customer_id = cart.owner_id;
    auto payment_option = PaymentOption::Escrow;
    auto payment_coin = PaymentCoin::XMR;
    auto delivery_option = DeliveryOption::Shipping;
    std::string notes = shipping_address;
    
    /*std::string signature = wallet->sign_message(order_id, monero_message_signature_type::SIGN_WITH_SPEND_KEY);//std::cout << "signature: " << signature << "\n\n";
    
    #ifdef NEROSHOP_DEBUG
    auto result = wallet->verify_message(order_id, signature);
    std::cout << "\033[1mverified: " << (result == 1 ? "\033[32mpass" : "\033[91mfail") << "\033[0m\n";
    assert(result == true);
    #endif*/
    
    Order order = {
        order_id, created_at, order_status, customer_id, 
        subtotal_monero, discount_monero, shipping_cost_monero, total_monero, 
        payment_option, payment_coin, delivery_option, 
        notes, order_items
    };

    if (job) { job->publish(order); return; }
    auto data = Serializer::serialize(order);
    std::string key = data.first;
    std::string value = data.second;
    std::cout << "key: " << data.first << "\nvalue: " << data.second << "\n";
    
    // Send put request to neighboring nodes (and your node too JIC)
    Client * client = Client::get_main_client();
    std::vector<uint8_t> response;
    client->put(key, value, response);
    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage resp_msg;
    if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
        return;
    }

    if (resp_msg.has_error()) {
        log_trace("Received error (put): {}", resp_msg.error().DebugString());
    } else if(resp_msg.has_response()) {
        log_trace("Received response (put): {}", resp_msg.response().DebugString());
    }
    #endif
    //----------------------------------------------------------------------------
    // Print order message
    neroshop::log_info("Thank you for using neroshop.");
    neroshop::log_info("You have ordered: ");
    for (const auto& [listing_key, listing_qty, seller_id] : cart.contents) {
        nlohmann::json listing_obj = listing_cache.at(listing_key);
        std::string product_name = listing_obj["product"]["name"].get<std::string>();
        std::cout << "\033[0;94m" + product_name << " (x" << listing_qty << ")\033[0m" << std::endl;
    }    
    // Display order details
    nlohmann::json json = nlohmann::json::parse(neroshop::load_json(), nullptr, false); // allow_exceptions set to false
    std::string your_currency = (json.is_discarded()) ? "USD" : json["preferred_currency"].get<std::string>();
    if(your_currency.empty() || !neroshop::Converter::is_supported_currency(your_currency)) your_currency = "USD"; // default //neroshop::Converter::from_xmr(neroshop::Converter::to_xmr(, currency), your_currency);
    neroshop::log_info("Sit tight as we notify the seller(s) about your order.");
    auto from = Converter::get_currency_enum(currency);
    auto to = Converter::get_currency_enum(your_currency);
    std::cout << "Subtotal: " << std::fixed << std::setprecision(12) << subtotal_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * subtotal) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl; // (() ? : "")
    if(discount > 0) std::cout << "Discount: -" << std::fixed << std::setprecision(12) << discount_monero << " xmr" << std::fixed << std::setprecision(2) << " (-" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * discount) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;
    std::cout << "Shipping: " << std::fixed << std::setprecision(12) << shipping_cost_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * shipping_cost) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;
    std::cout << "Order total: " << std::fixed << std::setprecision(12) << total_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * total) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;
    //std::cout << "Estimated delivery date: " << delivery_date_est << std::endl;    

    // Empty cart after completing order
    const_cast<neroshop::Cart&>(cart).empty();
}
////////////////////
void Order::create_order_batch(const neroshop::Cart& cart, const std::string& shipping_address) {
    if(cart.is_empty()) {
        neroshop::log_error("You are unable to place an order because your cart is empty");
        return;
    }
    //----------------------------------------------------------------------------
    std::unordered_map<std::string, std::vector<std::tuple<std::string, int>>> orders_by_seller;
    //----------------------------------------------------------------------------
    // Grouped the items by seller_id so each seller has a separate vector containing their items.
    for (const auto& [listing_key, listing_qty, seller_id] : cart.contents) {
        // Check if the seller_id is already a key in the orders_by_seller map
        if (orders_by_seller.count(seller_id) == 0) {
            // Seller_id not found in the map, so this is a new seller
            // Create a new entry in the map for the seller and initialize the vector
            orders_by_seller[seller_id] = std::vector<std::tuple<std::string, int>>();
        }
        // Add the item to the corresponding seller's vector in the map
        orders_by_seller[seller_id].emplace_back(listing_key, listing_qty);
        ////std::cout << seller_id << "(" << listing_key << ", x" << listing_qty << ")\n";
    }
    //----------------------------------------------------------------------------
    // Create a separate order for each seller and store them in a vector
    std::vector<Order> orders;
    std::unordered_map<std::string, nlohmann::json> listing_cache;
    //----------------------------------------------------------------------------
    for (const auto& [seller_id, items] : orders_by_seller) {
        ////std::cout << "Seller ID: " << seller_id << std::endl;
        // Create a separate order for each seller
        // Process each item in the seller's order_items vector
        std::vector<OrderItem> order_items;
        double subtotal = 0.00, discount = 0.00, shipping_cost = 0.00, total = 0.00;
        std::string currency = "USD"; // default

        for (const auto& [listing_key, listing_qty] : items) {
            ////std::cout << "\tItem: " << listing_key << " Quantity: " << listing_qty << std::endl;
            // Look up listing_obj and perform calculations for each item in the seller's vector
            if (job && job->cancelled()) return;
            nlohmann::json listing_obj = get_listing_object(listing_key, job ? &job->client : Client::get_main_client());
            if (job && (job->cancelled() || !listing_obj.contains("seller_id") || listing_obj["seller_id"] != seller_id)) return;
            if(!listing_obj.contains("metadata")) { std::cout << "No metadata found"; return; }
            std::string metadata = listing_obj["metadata"].get<std::string>();
            if(metadata != "listing") { neroshop::log_error("Invalid metadata\n"); return; }
            listing_cache.insert({listing_key, listing_obj});
            // Get product name
            std::string product_name = listing_obj["product"]["name"].get<std::string>();
            
            // Get currency that product is priced in
            currency = listing_obj["currency"].get<std::string>();
            
            // Get sales price
            double sales_price = listing_obj["price"].get<double>();
            
            // Calculate the subtotal (price of all items combined)
            subtotal += listing_qty * sales_price;
            // Deal with the discount later ...
        
            // Check again to see if item is still in stock
            int quantity = listing_obj["quantity"].get<int>();
            if(quantity < listing_qty) {
                neroshop::log_error("Order request failed (Reason: Quantity has surpassed the stock available for the following item: " + product_name + ")");
                return;
            }
            if(quantity <= 0) {
                neroshop::log_error("Order request failed (Reason: The following item is out of stock: " + listing_obj["product"]["name"].get<std::string>() + ")");
                return;
            }
            
            // Add each product to order_item of the same order_id
            order_items.emplace_back(OrderItem{listing_key, static_cast<unsigned int>(listing_qty), seller_id});
            // Only the seller can reduce stock quantity of each purchased item
        }
        //----------------------------------------------------------------------------
        // Calculate total
        // Convert price to Monero (XMR)
        double subtotal_monero = neroshop::Converter::convert_to_xmr(subtotal, currency);
        double discount_monero = neroshop::Converter::convert_to_xmr(discount, currency);
        double shipping_cost_monero = neroshop::Converter::convert_to_xmr(shipping_cost, currency);
        total = (subtotal - discount) + shipping_cost;
        double total_monero = neroshop::Converter::convert_to_xmr(total, currency);
        if (job && (job->cancelled() || !job->valid(subtotal_monero) || !job->valid(discount_monero) ||
                    !job->valid(shipping_cost_monero) || !job->valid(total_monero) || (total > 0 && total_monero == 0))) return;
        // Convert monero to piconero (for storing in DHT)
        double piconero = 0.000000000001;
        uint64_t subtotal_piconero = subtotal_monero / piconero;
        uint64_t discount_piconero = discount_monero / piconero;
        uint64_t shipping_cost_piconero = shipping_cost_monero / piconero;
        uint64_t total_piconero = total_monero / piconero;
        //----------------------------------------------------------------------------
        // Construct the order
        std::string order_id = neroshop::uuid::generate();
        std::string created_at = neroshop::timestamp::get_current_utc_timestamp();
        auto order_status = OrderStatus::New;
        std::string customer_id = cart.owner_id;
        auto payment_option = PaymentOption::Escrow;
        auto payment_coin = PaymentCoin::XMR;
        auto delivery_option = DeliveryOption::Shipping;
        std::string notes = shipping_address;
    
        /*std::string signature = wallet->sign_message(order_id, monero_message_signature_type::SIGN_WITH_SPEND_KEY);//std::cout << "signature: " << signature << "\n\n";
    
        #ifdef NEROSHOP_DEBUG
        auto result = wallet->verify_message(order_id, signature);
        std::cout << "\033[1mverified: " << (result == 1 ? "\033[32mpass" : "\033[91mfail") << "\033[0m\n";
        assert(result == true);
        #endif*/
    
        Order order = {
            order_id, created_at, order_status, customer_id, 
            subtotal_monero, discount_monero, shipping_cost_monero, total_monero, 
            payment_option, payment_coin, delivery_option, 
            notes, order_items
        };
        
        orders.push_back(order);
    } // for loop
    //----------------------------------------------------------------------------
    Client * client = job ? &job->client : Client::get_main_client();
    for (const auto& order : orders) {
        if (job) {
            if (!job->publish(order)) return;
            continue;
        }
        auto data = Serializer::serialize(order);
        std::string key = data.first;
        std::string value = data.second;
        std::cout << "key: " << data.first << "\nvalue: " << data.second << "\n";
    
        // Send put request to neighboring nodes (and your node too JIC)
        std::vector<uint8_t> response;
        client->put(key, value, response);
        #if defined(NEROSHOP_USE_PROTOBUF)
        neroshop::DhtMessage resp_msg;
        if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
            return;
        }

        if (resp_msg.has_error()) {
            log_trace("Received error (put): {}", resp_msg.error().DebugString());
        } else if(resp_msg.has_response()) {
            log_trace("Received response (put): {}", resp_msg.response().DebugString());
        }
        #endif
        //----------------------------------------------------------------------------
        // Print order message
        neroshop::log_info("Thank you for using neroshop.");
        neroshop::log_info("You have ordered: ");
        for (const auto& [listing_key, listing_qty, seller_id] : cart.contents) {
            nlohmann::json listing_obj = listing_cache.at(listing_key);
            std::string product_name = listing_obj["product"]["name"].get<std::string>();
            std::cout << "\033[0;94m" + product_name << " (x" << listing_qty << ")\033[0m" << std::endl;
        }    
        /*// Display order details
        nlohmann::json json = nlohmann::json::parse(neroshop::load_json(), nullptr, false); // allow_exceptions set to false
        std::string your_currency = (json.is_discarded()) ? "USD" : json["preferred_currency"].get<std::string>();
        if(your_currency.empty() || !neroshop::Converter::is_supported_currency(your_currency)) your_currency = "USD"; // default //neroshop::Converter::from_xmr(neroshop::Converter::to_xmr(, currency), your_currency);
        neroshop::log_info("Sit tight as we notify the seller(s) about your order.");
        auto from = Converter::get_currency_enum(currency);
        auto to = Converter::get_currency_enum(your_currency);
        std::cout << "Subtotal: " << std::fixed << std::setprecision(12) << subtotal_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * order.subtotal) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl; // (() ? : "")
        if(discount > 0) std::cout << "Discount: -" << std::fixed << std::setprecision(12) << discount_monero << " xmr" << std::fixed << std::setprecision(2) << " (-" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * order.discount) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;
        std::cout << "Shipping: " << std::fixed << std::setprecision(12) << shipping_cost_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * order.shipping_cost) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;
        std::cout << "Order total: " << std::fixed << std::setprecision(12) << total_monero << " xmr" << std::fixed << std::setprecision(2) << " (" << neroshop::Converter::get_currency_sign(your_currency) << (neroshop::Converter::get_price(from, to) * order.total) << " " << neroshop::string_tools::upper(your_currency) << ")" <<  std::endl;*/
        //std::cout << "Estimated delivery date: " << delivery_date_est << std::endl;
    }
    //----------------------------------------------------------------------------
    // The worker already persisted each confirmed line.
    if (!job) const_cast<neroshop::Cart&>(cart).empty();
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
