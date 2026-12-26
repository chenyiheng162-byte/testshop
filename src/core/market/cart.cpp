#include "cart.hpp"

#include "../database/database.hpp"
#include "../tools/logger.hpp"
#include "../protocol/transport/client.hpp"
#include "../tools/uuid.hpp"
#include "../protocol/rpc/protobuf.hpp"

namespace neroshop {
////////////////////
Cart::Cart() : id("") {} // Note: cart can only hold up to 10 unique items. Cart items can only add up to a quantity of 100
////////////////////
unsigned int Cart::max_items(10); 
unsigned int Cart::max_quantity(100);
////////////////////
Cart::~Cart() {
    contents.clear();
#ifdef NEROSHOP_DEBUG
    std::cout << "cart deleted\n";
#endif
}
////////////////////
////////////////////
static nlohmann::json get_listing_object(const std::string& listing_key) {
    neroshop::Client * client = neroshop::Client::get_main_client();
    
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
    if (!resp_msg.has_response()) return {};
    const auto& data = resp_msg.response().response().data();
    const auto value = data.find("value");
    if (value == data.end()) return {};
    auto listing = nlohmann::json::parse(value->second, nullptr, false);
    if (listing.is_object() && listing.contains("metadata") && listing["metadata"] == "listing") {
        return listing;
    }
    #endif
    return {};
}

////////////////////
////////////////////
void Cart::load(const std::string& user_id) {
    neroshop::db::Sqlite3 * database = neroshop::get_client_database();
    if(!database) throw std::runtime_error("database is NULL");
    // Set the cart's id
    this->id = database->get_text_params("SELECT uuid FROM cart WHERE user_id = $1", { user_id });
    // Set the cart's owner id
    this->owner_id = user_id;
    contents.clear();
    // Lock only for raw handle usage
    {
        ////if (database->is_mutex_enabled()) std::lock_guard<std::mutex> db_lock(database->get_mutex());
        // Prepare (compile) statement
        std::string command = "SELECT listing_key, quantity, seller_id FROM cart_item WHERE cart_id = $1";
        sqlite3_stmt * stmt = nullptr;
        if(sqlite3_prepare_v2(database->get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
            neroshop::log_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database->get_handle())));
            return;
        }
        // Check whether the prepared statement returns no data (for example an UPDATE)
        if(sqlite3_column_count(stmt) == 0) {
            neroshop::log_debug("Cart::load(): You have no items your cart");
            return;
        }
        // Bind cart_id to first argument
        if(sqlite3_bind_text(stmt, 1, this->id.c_str(), this->id.length(), SQLITE_STATIC) != SQLITE_OK) {
            neroshop::log_error("sqlite3_bind_text (arg: 1): " + std::string(sqlite3_errmsg(database->get_handle())));
            sqlite3_finalize(stmt);
            return;////database->execute("ROLLBACK;"); return;
        }
        // Get all table values row by row
        while(sqlite3_step(stmt) == SQLITE_ROW) {
            CartItem cart_item; // Create a CartItem object for each row
            for(int i = 0; i < sqlite3_column_count(stmt); i++) {
                std::string column_value = (sqlite3_column_text(stmt, i) == nullptr) ? "NULL" : reinterpret_cast<const char *>(sqlite3_column_text(stmt, i));
                if(column_value == "NULL") { std::cout << "NULL cart_item column skipped"; continue; }
                if(i == 0) cart_item.key = column_value; // listing key
                if(i == 1) cart_item.quantity = std::stoi(column_value); // quantity
                if(i == 2) cart_item.seller_id = column_value; // seller id
            }
            contents.push_back(cart_item);
            ////neroshop::log_info("loaded cart item (id: " + cart_item.key + ", qty: " + std::to_string(cart_item.quantity) + ")");
        }
        // Finalize statement
        sqlite3_finalize(stmt);
    } // Mutex released here
    //----------------------------------
    // A failed lookup says nothing about stock. Keep the saved quantity until
    // a listing explicitly confirms a reduction, including zero stock.
    for (auto it = contents.begin(); it != contents.end();) {
        const auto listing = get_listing_object(it->key);
        const auto stock = listing.find("quantity");
        if (stock == listing.end() || !stock->is_number_integer() || *stock < 0) {
            ++it;
            continue;
        }
        const auto available = stock->get<uint64_t>();
        if (available == 0) {
            if (database->execute_params("DELETE FROM cart_item WHERE cart_id = $1 AND listing_key = $2",
                                         {id, it->key}) == SQLITE_OK) {
                it = contents.erase(it);
                continue;
            }
        } else if (available < it->quantity) {
            if (database->execute_params("UPDATE cart_item SET quantity = $1 WHERE cart_id = $2 AND listing_key = $3",
                                         {std::to_string(available), id, it->key}) == SQLITE_OK) {
                it->quantity = static_cast<unsigned int>(available);
            }
        }
        ++it;
    }
}
////////////////////
neroshop::CartError Cart::add(const std::string& user_id, const std::string& listing_key, int quantity) {
    neroshop::db::Sqlite3 * database = neroshop::get_client_database();
    if(!database) throw std::runtime_error("database is NULL");
    if(quantity < 1) return CartError::ItemQuantityNotSpecified;
    const auto index = get_listing_index(listing_key);
    const bool existing = index < contents.size();
    const auto total = get_quantity();
    if ((!existing && contents.size() >= max_items) || total >= get_max_quantity()) {
        return CartError::Full;
    }

    const auto listing = get_listing_object(listing_key);
    if (!listing.contains("seller_id") || !listing["seller_id"].is_string() ||
        !listing.contains("quantity") || !listing["quantity"].is_number_integer()) {
        return CartError::ItemOutOfStock;
    }
    const auto seller = listing["seller_id"].get<std::string>();
    if (seller == user_id) return CartError::SellerAddOwnItem;
    if (seller.empty() || (existing && contents[index].seller_id != seller) || listing["quantity"] <= 0) {
        return CartError::ItemOutOfStock;
    }

    // Bound the increment before adding it. A smaller stock count must never
    // turn an add into a reduction, or an insert into an update.
    auto limit = listing["quantity"].get<uint64_t>();
    const auto per_order = listing.find("quantity_per_order");
    if (per_order != listing.end() && per_order->is_number_integer() && *per_order > 0) {
        limit = std::min(limit, per_order->get<uint64_t>());
    }
    const auto current = existing ? contents[index].quantity : 0u;
    if (current >= limit) return CartError::ItemQuantitySurpassed;
    const auto requested = std::min(quantity, get_max_quantity() - total);
    const auto added = std::min<uint64_t>(requested, limit - current);
    const auto updated = current + static_cast<unsigned int>(added);

    auto cart_id = database->get_text_params("SELECT uuid FROM cart WHERE user_id = ?1", {user_id});
    if (cart_id.empty()) {
        cart_id = uuid::generate();
        if (database->execute_params("INSERT INTO cart (uuid, user_id) VALUES (?1, ?2)",
                                     {cart_id, user_id}) != SQLITE_OK) return CartError::Missing;
    }
    id = cart_id;
    owner_id = user_id;

    if (existing) {
        const int result = database->execute_params(
            "UPDATE cart_item SET quantity = ?1 WHERE cart_id = ?2 AND listing_key = ?3 AND quantity = ?4",
            {std::to_string(updated), id, listing_key, std::to_string(current)});
        if (result != SQLITE_OK || sqlite3_changes(database->get_handle()) != 1) return CartError::Missing;
        contents[index].quantity = updated;
    } else {
        const int result = database->execute_params(
            "INSERT INTO cart_item (cart_id, listing_key, quantity, seller_id) VALUES (?1, ?2, ?3, ?4)",
            {id, listing_key, std::to_string(updated), seller});
        if (result != SQLITE_OK) return CartError::Missing;
        contents.push_back({listing_key, updated, seller});
    }
    return CartError::Ok;
}
////////////////////
void Cart::remove(const std::string& user_id, const std::string& listing_key, int quantity) {
    neroshop::db::Sqlite3 * database = neroshop::get_client_database();
    if(!database) throw std::runtime_error("database is NULL");
    
}
////////////////////
void Cart::empty() {
    if(id.empty()) { neroshop::log_error("No cart found"); return; }
    neroshop::db::Sqlite3 * database = neroshop::get_client_database();
    if(!database) throw std::runtime_error("database is NULL");
    database->execute_params("DELETE FROM cart_item WHERE cart_id = $1;", { this->id });
    contents.clear();
}
////////////////////
void Cart::change_quantity(const std::string& user_id, const std::string& listing_key, int quantity) {
}
////////////////////
////////////////////
////////////////////
////////////////////
void Cart::print_cart() {
    for (const auto& item : contents) { 
        std::cout << item.key << " (x" << item.quantity << "), sold by " << item.seller_id << std::endl; 
    }
    std::cout << "cart_qty: " << get_quantity() << std::endl;
    std::cout << "cart_items (rows): " << contents.size() << std::endl;
}
////////////////////
////////////////////
////////////////////
void Cart::set_id(const std::string& id) {
    this->id = id;
}

void Cart::set_owner_id(const std::string& owner_id) {
    this->owner_id = owner_id;
}

void Cart::set_contents(const std::vector<CartItem>& contents) {
    this->contents = contents;
}
////////////////////
////////////////////
////////////////////
std::string Cart::get_id() const {
    return id;
}
////////////////////
std::string Cart::get_owner_id() const {
    return owner_id;
}
////////////////////
////////////////////
int Cart::get_max_items() {
    return max_items;
}
////////////////////
int Cart::get_max_quantity() {
    return max_quantity;
}
////////////////////
int Cart::get_quantity() const {
    int quantity = 0;
    for (const auto& item : contents) {
        quantity += item.quantity;
    }
    return quantity;
}
////////////////////
int Cart::get_contents_count() const {
    return contents.size();
}
////////////////////
std::size_t Cart::get_listing_index(const std::string& listing_key) {
    auto it = std::find_if(contents.begin(), contents.end(), [&listing_key](const CartItem& item) {
        return item.key == listing_key;
    });
    return (it != contents.end()) ? std::distance(contents.begin(), it) : contents.size(); // return index if found, else size of vector
}
////////////////////
////////////////////
////////////////////
////////////////////
bool Cart::is_empty() const {
    return contents.empty();
}
////////////////////
bool Cart::is_full() const {
    int quantity = get_quantity();
    return ((contents.size() >= max_items) || (quantity >= max_quantity)); // either cart.contents has reached its capacity (max_items:10) or all items have a combined quantity of 100 (max_quantity:100)
}
////////////////////
bool Cart::in_cart(const std::string& listing_key) const {
    for (const auto& item : contents) {
        if (item.key == listing_key) {
            return true;
        }
    }
    return false;
}
////////////////////
////////////////////
////////////////////
////////////////////
}
