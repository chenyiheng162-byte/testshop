"""Small stand-ins for the wallet daemon and its replies."""
common = r'''
#include "database/database.hpp"
#include "protocol/p2p/dht_rescode.hpp"
#include "tools/timestamp.hpp"
#include <chrono>
#include <iomanip>
#include <sstream>
#define LOGGER_HPP_NEROSHOP
#define NEROSHOP_USE_PROTOBUF
#define PROTOBUF_HPP_NEROSHOP
namespace neroshop {
template<class... T> void log_debug(T&&...) {}
template<class... T> void log_trace(T&&...) {}
template<class... T> void log_info(T&&...) {}
template<class... T> void log_warn(T&&...) {}
template<class... T> void log_error(T&&...) {}
struct DhtMessage {
    int result = -1;
    bool ParseFromArray(const void* p, int n) {
        if(!n) return false;
        result = *static_cast<const uint8_t*>(p);
        return result != 255;
    }
    bool has_error() const { return result > 0 && result < 100; }
    bool has_response() const { return result == 0 || result == 100 || result == 101; }
    const DhtMessage& error() const { return *this; }
    const DhtMessage& response() const { return *this; }
    int code() const { return result; }
    std::string DebugString() const { return {}; }
    std::map<std::string,std::string> data() const {
        return {{"value", nlohmann::json{{"metadata", result == 100 ? "seller_rating" : "product_rating"},
            {"rater_id","buyer"}, {"comments","old"}, {"signature","previous"}}.dump()}};
    }
};
struct Client {
    static Client* get_main_client() { static Client client; return &client; }
    std::vector<uint8_t> reply;
    bool readable = true;
    int writes = 0;
    bool is_connected() const { return true; }
    void get(std::string key, std::vector<uint8_t>& out) { if(readable) out = {uint8_t(key == "s" ? 100 : 101)}; }
    void remove(std::string, std::vector<uint8_t>&) {}
    void set(std::string, std::string, std::vector<uint8_t>& out) { ++writes; out = reply; }
    void put(std::string, std::string, std::vector<uint8_t>& out) { ++writes; out = reply; }
};
inline bool get_dht_value(Client& client, const std::string& key, std::string& value, bool) {
    std::vector<uint8_t> bytes;
    client.get(key, bytes);
    DhtMessage reply;
    if (!reply.ParseFromArray(bytes.data(), bytes.size()) || !reply.has_response()) return false;
    value = reply.data().at("value");
    return true;
}
struct Serializer {
    template<class T> static std::pair<std::string,std::string> sign(std::string s, T&) { return {"key", s}; }
    template<class T> static std::pair<std::string,std::string> serialize(const T&) { return {"new","rating"}; }
};
}
#include "protocol/transport/put_result.hpp"
'''
