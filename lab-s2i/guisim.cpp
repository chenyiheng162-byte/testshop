// LAB ONLY: the loop of Backend::getListings() (query, get, remove on error) without Qt, one line of output per listing
#include "core/protocol/transport/client.hpp"
#include "core/database/database.hpp"
#include "message.pb.h"
#include "neroshop_config.hpp"
#include <nlohmann/json.hpp>
#include <iostream>
#include <chrono>
#include "core/crypto/sha3.hpp"
using namespace neroshop;
static std::string crypto_key(const std::string& id) { return crypto::sha3_256(id); }
int main() {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    Client* client = Client::get_main_client();
    if (!client->connect(NEROSHOP_IPC_DEFAULT_PORT, "127.0.0.1")) return 1;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.rfind("delist ", 0) == 0) { // Seller::delist_item() ends with this call
            std::vector<uint8_t> r; client->remove(crypto_key(line.substr(7)), r); DhtMessage m; m.ParseFromArray(r.data(), r.size());
            std::cout << "GUI " << line << ": " << (m.has_error() ? "error " + m.error().message() : "ok") << ", left in index "
                      << get_database()->get_integer_params("SELECT COUNT(DISTINCT key) FROM mappings WHERE content = ?1", {"listing"}) << std::endl; continue; }
        auto t = std::chrono::steady_clock::now(); int n = 0, ok = 0, err = 0, none = 0, wrong = 0;
        db::Sqlite3* database = get_database(); sqlite3_stmt* stmt = nullptr;
        sqlite3_prepare_v2(database->get_handle(), "SELECT DISTINCT key FROM mappings WHERE content = 'listing';", -1, &stmt, nullptr);
        while (sqlite3_step(stmt) == SQLITE_ROW) {
            std::string key = reinterpret_cast<const char*>(sqlite3_column_text(stmt, 0)); n++;
            std::vector<uint8_t> response; client->get(key, response);
            if (response.empty()) { none++; continue; }
            DhtMessage m; if (!m.ParseFromArray(response.data(), response.size())) { none++; continue; }
            if (m.has_error()) { err++; std::vector<uint8_t> response2; client->remove(key, response2); continue; }
            auto& d = m.response().response().data(); auto it = d.find("value");
            if (it == d.end()) { wrong++; continue; } // the GUI adds an empty listing here
            auto j = nlohmann::json::parse(it->second); std::vector<uint8_t> unused;
            if (crypto_key(j["id"]) == key) ok++; else wrong++;
        }
        sqlite3_finalize(stmt);
        std::cout << "GUI " << line << ": in index " << n << ", shown " << ok << ", error " << err << ", no reply " << none << ", wrong reply " << wrong
                  << ", left in index " << database->get_integer_params("SELECT COUNT(DISTINCT key) FROM mappings WHERE content = ?1", {"listing"})
                  << ", " << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t).count() << " ms" << std::endl;
    }
}
