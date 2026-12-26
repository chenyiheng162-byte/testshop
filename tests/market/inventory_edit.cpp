// c++ -std=c++17 -Isrc -isystem external/json/single_include tests/market/inventory_edit.cpp -o inventory_edit
#include "offline_client.hpp"
#include "offline_wallet.hpp"
#include "core/market/submission.hpp"
#include "core/market/inventory_edit.hpp"
#include <cassert>

namespace neroshop {
std::string receipt;
void Client::put(const std::string&, const std::string&, std::vector<uint8_t>& response) {
    response.assign(receipt.begin(), receipt.end());
}
void Client::set(const std::string&, const std::string&, std::vector<uint8_t>& response) {
    response.assign(receipt.begin(), receipt.end());
}
bool Wallet::verify_message(const std::string& id, const std::string& signature) const {
    return id == "id1" && signature == "old";
}
std::string Wallet::get_primary_address() const { return "alice"; }
}

int main() {
    using namespace neroshop;
    Client ipc;
    Wallet wallet;
    std::string data = "stale";
    for (auto reply : {"", "error"}) {
        listings["a"] = reply;
        assert(!readValue(ipc, "a", data));
        assert(data.empty() && removed.empty());
        receipt = reply;
        assert(!putValue(ipc, "a", "value"));
        assert(!updateValue(ipc, "a", "value"));
    }
    receipt = "ok";
    assert(putValue(ipc, "a", "value"));
    assert(updateValue(ipc, "a", "value"));
    assert(!removeValue(ipc, "a")); // fake remove records the call but sends no reply
    assert(removed == std::vector<std::string>{"a"});

    nlohmann::json listing = {{"metadata","listing"}, {"seller_id","alice"}, {"id","id1"},
                              {"signature","old"}, {"quantity",9}, {"price",20}};
    listings["a"] = listing.dump();
    assert(readValue(ipc, "a", data));
    assert(prepareInventoryEdit(data, wallet, std::nullopt, ""));
    assert(data == listings.at("a"));
    assert(prepareInventoryEdit(data, wallet, 0, "now"));
    listing["quantity"] = 0;
    listing["signature"] = "test";
    listing["last_updated"] = "now";
    assert(nlohmann::json::parse(data) == listing);
    for (auto field : {"metadata", "seller_id", "id", "signature"}) {
        auto invalid = nlohmann::json::parse(listings.at("a"));
        invalid[field] = "wrong";
        data = invalid.dump();
        assert(!prepareInventoryEdit(data, wallet, 3, "now"));
        assert(!prepareInventoryEdit(data, wallet, std::nullopt, ""));
        assert(data == invalid.dump());
    }
    for (auto invalid : {"", "[]", "{", "{}", R"({"metadata":3})"}) {
        data = invalid;
        assert(!prepareInventoryEdit(data, wallet, 3, "now"));
        assert(!prepareInventoryEdit(data, wallet, std::nullopt, ""));
    }
}
