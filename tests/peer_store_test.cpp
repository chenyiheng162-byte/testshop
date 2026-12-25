// Tests for the list of known peers. Needs no network. From the project root:
//   cc -c external/sqlite/sqlite3.c -o /tmp/sqlite3.o
//   g++ -std=c++17 -pthread -DFMT_HEADER_ONLY -Iexternal/sqlite -Iexternal/json/single_include -Iexternal/fmt/include \
//       tests/peer_store_test.cpp src/core/database/sqlite3/sqlite3.cpp /tmp/sqlite3.o -ldl -o /tmp/peer_store_test && /tmp/peer_store_test
#undef NDEBUG
#include "../src/core/protocol/p2p/peer_store.hpp"

#include <cassert>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <thread>

using namespace neroshop;

static const std::string file = (std::filesystem::temp_directory_path() / "neroshop_peer_store_test.sqlite3").string();
static const int64_t now = 1800000000;

static void remove_files() {
    for (const char * suffix : { "", "-wal", "-shm" }) std::filesystem::remove(file + suffix);
}

// A valid address that is different for every number
static std::string address(const std::string& network, int number) {
    std::string name(network == "Tor" ? 56 : 52, 'a');
    for (int i = 0; number > 0; ++i, number /= 26) name[i] = 'a' + number % 26;
    return name + (network == "Tor" ? ".onion" : ".b32.i2p");
}

static bool on_disk(const std::string& text) {
    for (const char * suffix : { "", "-wal" }) {
        std::ifstream in(file + suffix, std::ios::binary);
        std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        if (content.find(text) != std::string::npos) return true;
    }
    return false;
}

static void test_restart_and_order() {
    remove_files();
    {
        db::Sqlite3 database(file);
        PeerStore store(database);
        for (int i = 1; i <= 3; ++i) store.save("I2P", address("I2P", i), 50881, now); // the same hour
        store.save("I2P", address("I2P", 1), 50882, now); // seen again, on another port
        store.save("Tor", address("Tor", 9), 50881, now);
    }
    db::Sqlite3 database(file);
    PeerStore store(database);
    auto peers = store.load("I2P");
    assert(peers.size() == 3);
    assert(peers[0].first == address("I2P", 1) && peers[0].second == 50882);
    assert(peers[1].first == address("I2P", 3));
    assert(store.load("Tor").size() == 1 && store.load("Tor")[0].first == address("Tor", 9));
    assert(database.get_integer("SELECT MAX(last_seen) FROM known_peers;") % 3600 == 0);
}

static void test_limits() {
    remove_files();
    db::Sqlite3 database(file);
    PeerStore store(database);
    store.save("Tor", address("Tor", 1), 50881, now);
    for (int i = 1; i <= 500; ++i) store.save("I2P", address("I2P", i), 50881, now + i);
    auto peers = store.load("I2P");
    assert(peers.size() == PEER_STORE_MAX_PEERS && peers[0].first == address("I2P", 500));
    assert(store.load("Tor").size() == 1); // one network does not push out the other

    // Old entries stay until another node has answered
    PeerStore later(database);
    assert(later.load("Tor").size() == 1);
    later.save("I2P", address("I2P", 1), 50881, now + PEER_STORE_MAX_AGE + 2 * 3600);
    assert(later.load("I2P").size() == 1 && later.load("Tor").empty());

    // The clock was wrong once
    later.save("I2P", address("I2P", 2), 50881, now + 10 * PEER_STORE_MAX_AGE);
    later.save("I2P", address("I2P", 3), 50881, now);
    assert(later.load("I2P").size() == 1 && later.load("I2P")[0].first == address("I2P", 3));
}

static void test_bad_addresses() {
    remove_files();
    db::Sqlite3 database(file);
    PeerStore store(database);
    const std::string good = address("I2P", 5);
    for (const std::string& bad : { std::string(), std::string("127.0.0.1"), std::string("example.com"), address("Tor", 5), good + "\n", "\n" + good.substr(1),
        "A" + good.substr(1), "1" + good.substr(1), " " + good.substr(1), good + good, std::string(100000, 'a') + ".b32.i2p", std::string("x' OR 1=1 --") }) {
        store.save("I2P", bad, 50881, now);
    }
    store.save("I2P", good, 0, now);
    store.save("Clearnet", good, 50881, now);
    assert(database.get_integer("SELECT COUNT(*) FROM known_peers;") == 0);

    // Somebody edited the file
    store.save("I2P", good, 50881, now);
    for (const std::string& values : { std::string("'I2P', '127.0.0.1', 80"), "'I2P', '" + address("I2P", 6) + "', 70000", "'I2P', '" + address("I2P", 7) + "', 'x'", std::string("'I2P', x'00ff', 1") }) {
        assert(database.execute("INSERT INTO known_peers VALUES (" + values + ", " + std::to_string(now) + ");") == SQLITE_OK);
    }
    assert(store.load("I2P").size() == 1 && store.load("I2P")[0].first == good);
}

static void test_older_and_damaged_databases() {
    // v0.0.3: other tables, no known_peers
    remove_files();
    {
        db::Sqlite3 database(file);
        database.execute("CREATE TABLE routing_table(address TEXT, port INTEGER, UNIQUE(address, port));");
        database.execute("INSERT INTO routing_table VALUES ('seed-only.b32.i2p', 50881);");
        PeerStore store(database);
        store.save("I2P", address("I2P", 1), 50881, now);
        assert(store.load("I2P").size() == 1);
        assert(database.get_integer("SELECT COUNT(*) FROM routing_table;") == 1);
    }
    // A table with other columns
    remove_files();
    {
        db::Sqlite3 database(file);
        database.execute("CREATE TABLE known_peers(something TEXT);");
        PeerStore store(database);
        store.save("I2P", address("I2P", 1), 50881, now);
        assert(store.load("I2P").size() == 1);
    }
    // Not a database at all: nothing is remembered, but nothing breaks either
    remove_files();
    {
        std::ofstream(file, std::ios::binary) << std::string(8192, 'x');
        db::Sqlite3 database(file);
        PeerStore store(database);
        store.save("I2P", address("I2P", 1), 50881, now);
        assert(store.load("I2P").empty());
        store.clear();
    }
}

static void test_clear() {
    remove_files();
    db::Sqlite3 database(file);
    PeerStore store(database);
    store.save("I2P", address("I2P", 1), 50881, now);
    store.save("Tor", address("Tor", 1), 50881, now);
    assert(on_disk(address("I2P", 1)));
    store.clear();
    assert(store.load("I2P").empty() && store.load("Tor").empty());
    assert(!on_disk(address("I2P", 1)) && !on_disk(address("Tor", 1)));
}

static void test_threads() {
    remove_files();
    db::Sqlite3 database(file);
    PeerStore store(database);
    std::vector<std::thread> threads;
    for (int t = 0; t < 8; ++t) {
        threads.emplace_back([&store, t] {
            for (int i = 0; i < 100; ++i) {
                store.save(t % 2 ? "I2P" : "Tor", address(t % 2 ? "I2P" : "Tor", t * 1000 + i), 50881, now);
                assert(store.load("I2P").size() <= PEER_STORE_MAX_PEERS);
            }
        });
    }
    for (auto& thread : threads) thread.join();
    assert(store.load("I2P").size() == PEER_STORE_MAX_PEERS && store.load("Tor").size() == PEER_STORE_MAX_PEERS);
}

int main() {
    test_restart_and_order();
    test_limits();
    test_bad_addresses();
    test_older_and_damaged_databases();
    test_clear();
    test_threads();
    remove_files();
    std::puts("peer_store_test: all passed");
}
