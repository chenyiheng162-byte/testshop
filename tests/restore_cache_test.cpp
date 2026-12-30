// Offline test: cached data comes back after a restart, and expired data can be purged
#include "core/crypto/sha3.hpp"
#include "core/protocol/p2p/node.hpp"
#include "core/protocol/rpc/protobuf.hpp"
#include "core/version.hpp"
#include "core/database/database.hpp"
#include "core/database/sqlite3/sqlite3.hpp"
#include "core/tools/filesystem.hpp"
#include "core/tools/timestamp.hpp"
#include "neroshop_config.hpp"

#include <chrono>
#include <iostream>
#include <thread>

static int failures = 0;
static void check(bool ok, const char * what) {
    std::cout << (ok ? "PASS " : "FAIL ") << what << "\n";
    if(!ok) failures++;
}

// A request from the local client, as neroshop sends it to its daemon
static bool ipc(neroshop::Node& node, const std::string& method, const std::string& key, const std::string& value = "") {
    neroshop::DhtMessage request;
    auto * query = request.mutable_query();
    query->set_query(method);
    query->set_version(NEROSHOP_DHT_VERSION);
    query->set_tid("1");
    (*query->mutable_args())["key"] = key;
    if(!value.empty()) (*query->mutable_args())["value"] = value;
    std::vector<uint8_t> bytes(request.ByteSizeLong());
    request.SerializeToArray(bytes.data(), bytes.size());
    const std::vector<uint8_t> reply = neroshop::rpc::protobuf_process(bytes, node, true);
    neroshop::DhtMessage response;
    if(!response.ParseFromArray(reply.data(), reply.size())) return false;
    // With no peers to send to, a set reports that only this node stored it
    return !response.has_error() || method == "set";
}

int main() {
    std::string data_dir = neroshop::get_default_database_path();
    if(!neroshop::filesystem::is_directory(data_dir)) neroshop::filesystem::make_directory(data_dir);
    auto * database = neroshop::get_database();
    database->execute("CREATE TABLE IF NOT EXISTS hash_table(key TEXT, value TEXT, UNIQUE(key));");
    if(!database->table_exists("mappings")) { // Same table as the daemon's
        database->execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\");");
    }
    // It uses the daemon's database, so never run over real data
    if(database->get_integer("SELECT COUNT(*) FROM hash_table;") != 0) {
        std::cout << "SKIP: hash_table is not empty, not touching it\n";
        return 1;
    }

    // Messages are not signature checked by peers, so no wallet is needed here
    // A message is stored under the hash of its value
    using neroshop::crypto::sha3_256;
    const std::string kept = R"({"metadata":"message","content":"hello"})";
    const std::string expired = R"({"metadata":"message","expiration_date":"2001-01-01T00:00:00Z"})";
    const std::string key_kept = sha3_256(kept), key_expired = sha3_256(expired), key_broken(64, 'c');

    // The address is never contacted
    neroshop::Node node("test.onion", 50881);

    check(node.restore_cache() == 0, "empty cache restores nothing");
    node.cache(key_kept, kept);
    node.cache(key_expired, expired);
    node.cache(key_broken, "not json");
    check(node.get_data_count() == 0, "hash table starts empty, like after a restart");
    check(node.restore_cache() == 1, "one valid key is restored");
    check(node.get(key_kept) == kept, "restored value is unchanged");
    check(!node.has_key(key_expired) && !node.has_key_cached(key_expired), "expired data is dropped from the cache");
    check(!node.has_key(key_broken) && node.has_key_cached(key_broken), "invalid data is skipped, not deleted");

    // Several entries that expire while in the hash table, so purge erases during its pass
    auto soon_time = std::chrono::system_clock::now() + std::chrono::seconds(3);
    std::time_t t = std::chrono::system_clock::to_time_t(soon_time);
    char date[32];
    std::strftime(date, sizeof(date), "%Y-%m-%dT%H:%M:%SZ", std::gmtime(&t));
    const std::string soon = std::string(R"({"metadata":"message","expiration_date":")") + date + R"("})";
    const std::string soon2 = std::string(R"({"metadata":"message","content":"2","expiration_date":")") + date + R"("})";
    const std::string key_soon = sha3_256(soon), key_soon2 = sha3_256(soon2);
    check(node.put(key_soon, soon) && node.put(key_soon2, soon2), "data that has not expired yet is stored");
    std::this_thread::sleep_for(std::chrono::seconds(5));
    node.purge_once();
    check(!node.has_key(key_soon) && !node.has_key(key_soon2), "expired data is purged");
    check(node.has_key(key_kept), "other data is kept");

    // A copy sent by another node is saved, so it comes back after a restart
    const std::string replica = R"({"metadata":"message","content":"replica"})";
    const std::string key_replica = sha3_256(replica);
    check(node.put_replica(key_replica, replica) && node.get(key_replica) == replica, "a replica is stored");
    check(node.get_cached(key_replica) == replica, "a replica is saved on disk");
    node.remove_all(); // What a restart does to the hash table
    node.restore_cache();
    check(node.get(key_replica) == replica, "a replica comes back after a restart");
    check(!node.put_replica(std::string(64, 'd'), "not json") && !node.has_key_cached(std::string(64, 'd')),
          "an invalid replica is not saved");

    // An older copy must not replace a newer one, in memory or on disk, even before the restore has run
    const std::string newer = R"({"metadata":"message","content":"new","signature":"2","last_updated":"2026-02-01T00:00:00Z"})";
    const std::string older = R"({"metadata":"message","content":"old","signature":"1","last_updated":"2026-01-01T00:00:00Z"})";
    const std::string key_updated(64, 'e');
    check(node.put_replica(key_updated, older) && node.put_replica(key_updated, newer), "an updated replica is stored");
    check(node.get_cached(key_updated) == newer, "the update is saved on disk");
    node.put_replica(key_updated, older);
    check(node.get(key_updated) == newer && node.get_cached(key_updated) == newer, "an older copy is ignored");
    node.remove_all();
    node.put_replica(key_updated, older);
    check(node.get(key_updated) == newer && node.get_cached(key_updated) == newer,
          "an older copy is ignored after a restart too");

    // What the local user removed must not come back to disk when a peer sends it again
    const std::string listed = R"({"metadata":"message","content":"listed"})";
    const std::string key_listed = sha3_256(listed);
    check(ipc(node, "set", key_listed, listed) && node.get_cached(key_listed) == listed, "own data is saved");
    check(ipc(node, "remove", key_listed) && !node.has_key_cached(key_listed), "own data is removed");
    node.put_replica(key_listed, listed); // A peer still has it and republishes it
    check(!node.has_key_cached(key_listed), "removed data is not saved again when a peer sends it back");
    node.remove_all();
    node.restore_cache();
    check(!node.has_key(key_listed), "removed data stays gone after a restart");
    check(ipc(node, "set", key_listed, listed) && node.get_cached(key_listed) == listed, "it can be stored again");

    // Data from other nodes only gets so much disk space
    database->execute("DELETE FROM hash_table;");
    const std::string first = R"({"metadata":"message","content":"first"})";
    const std::string second = R"({"metadata":"message","content":"second"})";
    const std::string key_first = sha3_256(first), key_second = sha3_256(second);
    node.replica_byte_limit = first.size() + second.size() - 1;
    check(node.put_replica(key_first, first) && node.put_replica(key_second, second), "both replicas are accepted");
    check(node.has_key_cached(key_first) && !node.has_key_cached(key_second), "only what fits is saved");
    check(node.get(key_second) == second, "the other one is still held in memory");
    check(ipc(node, "set", key_second, second) && node.get_cached(key_second) == second, "own data has no limit");

    // Space is freed however a replica leaves the disk
    database->execute("DELETE FROM hash_table;");
    check(database->get_integer("SELECT bytes FROM replica_total") == 0, "deleted records give their space back");
    check(node.put_replica(key_first, first) && node.has_key_cached(key_first), "so a new replica is saved");
    check(ipc(node, "set", key_first, first)
          && database->get_integer("SELECT bytes FROM replica_total") == 0, "own data is not counted");

    database->execute("DELETE FROM hash_table;");
    database->execute("DELETE FROM replicas;");
    database->execute("DELETE FROM removed_keys;");
    std::cout << failures << " failures\n";
    return failures == 0 ? 0 : 1;
}
