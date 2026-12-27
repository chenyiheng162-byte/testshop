// Adds to the cart while a stand-in for the daemon is late, gone or answers without the stock. cart_stock.sh builds it.
#include "src/core/market/cart.hpp"
#include "src/core/database/database.hpp"
#include "src/core/protocol/rpc/protobuf.hpp"
#include "src/core/protocol/transport/client.hpp"

#include <atomic>
#include <csignal>
#include <set>
#include <thread>

using namespace neroshop;
static db::Sqlite3 * database;
namespace neroshop {
db::Sqlite3 * get_database() { return database; }
db::Sqlite3 * get_client_database() { return database; }
}
enum Answer { Normal, Late, Refused, NoQuantity, TextQuantity, NegativeQuantity, SoldOut, HangUp };
static std::atomic<int> answer{Normal};
static std::mutex guard;
static std::set<std::string> searchIndex; // What the daemon would still find
static int failed = 0;

static void serve(int fd) {
    std::vector<uint8_t> in(65536);
    while (true) {
        const auto size = recv(fd, in.data(), in.size(), 0); // The requests are small and come one at a time
        DhtMessage asked;
        if (size <= 0 || !asked.ParseFromArray(in.data(), static_cast<int>(size))) break;
        const auto& query = asked.query();
        DhtMessage reply;
        const int now = answer;
        if (query.query() == "remove") {
            std::scoped_lock lock(guard); searchIndex.erase(query.args().at("key"));
        } else if (now == HangUp) {
            break;
        } else if (now == Late) {
            std::this_thread::sleep_for(std::chrono::seconds(6));
        }
        if (now == Refused && query.query() == "get") {
            reply.mutable_error()->set_code(1); reply.mutable_error()->set_message("Key not found");
        } else {
            nlohmann::json listing{{"metadata", "listing"}, {"seller_id", "seller"}, {"quantity", 5u}, {"product", {{"name", "Mug"}}}};
            if (now == NoQuantity) listing.erase("quantity");
            if (now == TextQuantity) listing["quantity"] = "five";
            if (now == NegativeQuantity) listing["quantity"] = -1;
            if (now == SoldOut) listing["quantity"] = 0u;
            reply.mutable_response()->set_tid(query.tid());
            (*reply.mutable_response()->mutable_response()->mutable_data())["value"] = listing.dump();
        }
        std::vector<uint8_t> out(reply.ByteSizeLong());
        reply.SerializeToArray(out.data(), static_cast<int>(out.size()));
        send(fd, out.data(), out.size(), 0);
    }
    close(fd);
}

int main() {
    signal(SIGPIPE, SIG_IGN); std::cout << std::unitbuf;
    database = new db::Sqlite3(":memory:");
    database->execute("CREATE TABLE cart(uuid TEXT, user_id TEXT);");
    database->execute("CREATE TABLE cart_item(cart_id TEXT, listing_key TEXT, quantity INTEGER, seller_id TEXT);");
    const int listener = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in address{}; address.sin_family = AF_INET; address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t length = sizeof address;
    if (bind(listener, reinterpret_cast<sockaddr *>(&address), length) || listen(listener, 4)) return 2;
    getsockname(listener, reinterpret_cast<sockaddr *>(&address), &length);
    std::thread([&] { while (true) std::thread(serve, accept(listener, nullptr, nullptr)).detach(); }).detach();
    if (!Client::get_main_client()->connect(ntohs(address.sin_port), "127.0.0.1")) return 2;

    const std::string key(64, 'a');
    searchIndex.insert(key);
    Cart cart;
    auto rows = [&] { return std::to_string(database->get_integer("SELECT COUNT(*) FROM cart")) + " carts, " +
        std::to_string(database->get_integer("SELECT COUNT(*) FROM cart_item")) + " items, " +
        std::to_string(database->get_integer("SELECT COALESCE(SUM(quantity), 0) FROM cart_item")) + " stored, " +
        std::to_string(cart.get_quantity()) + " in memory"; };
    constexpr int UNKNOWN = 7;
    auto expect = [&](const char * what, int mode, int count, int error, const char * after = nullptr) {
        const auto before = rows(); answer = mode;
        int got = -1; // It threw
        try { got = static_cast<int>(cart.add("buyer", key, count)); } catch (const std::exception& e) { std::cout << e.what() << "\n"; }
        answer = Normal;
        const auto now = rows();
        bool found; { std::scoped_lock lock(guard); found = searchIndex.count(key); searchIndex.insert(key); }
        const bool ok = got == error && now == (after ? std::string(after) : before) && found;
        if (!ok) ++failed;
        std::cout << (ok ? "ok    " : "FAIL  ") << what << ": error " << got << ", want " << error << "; " << before << " -> " << now
                  << (found ? "" : "; gone from the search index") << "\n";
    };
    expect("answer after 6 s", Late, 4, UNKNOWN);
    expect("error", Refused, 4, UNKNOWN);
    expect("no quantity", NoQuantity, 4, UNKNOWN);
    expect("quantity is text", TextQuantity, 4, UNKNOWN);
    expect("quantity is negative", NegativeQuantity, 4, UNKNOWN);
    expect("five in stock", Normal, 4, 0, "1 carts, 1 items, 4 stored, 4 in memory");
    expect("sold out", SoldOut, 1, static_cast<int>(CartError::ItemOutOfStock));
    expect("error, 4 in the cart", Refused, 1, UNKNOWN);
    expect("answer after 6 s, 4 in the cart", Late, 1, UNKNOWN);
    expect("one more", Normal, 1, 0, "1 carts, 1 items, 5 stored, 5 in memory");
    expect("connection lost", HangUp, 1, UNKNOWN);
    std::cout << (failed ? "FAILED\n" : "passed\n");
    _exit(failed ? 1 : 0);
}
