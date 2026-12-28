"""Run from the repo root. Hold a peer reply until the same IPC session has handled more writes."""
from pathlib import Path
import subprocess
import tempfile

client = Path("src/core/protocol/transport/client.cpp").read_text()
rpc = Path("src/core/protocol/rpc/protobuf.cpp").read_text()
daemon = Path("src/daemon/main.cpp").read_text()


def body(source, signature):
    start = source.index("{", source.index(signature))
    return source[start:source.index("\n}", start) + 2]


start = rpc.index("// Save here first.")
end = rpc.index("if (code == static_cast<int>(DhtResultCode::Success) ||", start)
program = r"""
#include "src/core/tools/thread_pool.hpp"
#include "src/core/protocol/p2p/dht_rescode.hpp"
#include <cassert>
#include <future>
#include <map>
using namespace neroshop;
using namespace std::chrono_literals;
using Bytes = std::vector<uint8_t>;
using Args = std::map<std::string, std::string>;
constexpr int NEROSHOP_DHT_REPLICATION_FACTOR = 3;
int errors = 0;
namespace neroshop { template<class... T> void log_error(T&&...) { ++errors; } }

struct Node {
    Args records;
    std::atomic<int> replies{0};
    std::promise<void> started, release;
    std::vector<std::string> sent;
    bool is_running() const { return true; }
    bool store(const std::string&, const std::string& value) { return value != "invalid"; }
    bool cache(const std::string& key, const std::string& value) {
        if (value == "disk full") return false;
        records[key] = value;
        return true;
    }
    void map(const std::string&, const std::string&) {}
    static bool is_value_publishable(const std::string& value) { return value != "listing"; }
    std::string get_cached(const std::string& key) { return records.count(key) ? records.at(key) : ""; }
    std::string get(const std::string& key) { return records.at(key); }
    int send_put(const std::string& key, const std::string& value) {
        assert(replies > 0 && "peer send held up the first IPC reply");
        if (key == "throw") throw std::runtime_error("peer failed");
        sent.push_back(value);
        if (key == "first") {
            started.set_value();
            assert(release.get_future().wait_for(3s) == std::future_status::ready);
        }
        return 0;
    }
};

// Use indexes in place of wire encoding. Exercise the actual client arguments and IPC loop.
std::vector<Args> requests;
struct Client {
    Node& node;
    size_t next = 0;
    void request(std::string method, Args args, Bytes&, int, int timeout_ms = 5000) {
        assert(timeout_ms == 5000);
        assert(method == (requests.empty() ? "put" : "set"));
        requests.push_back(args);
    }
    void put(const std::string& key, const std::string& value, Bytes& reply)
""" + body(client, "void Client::put(") + r"""
    void set(const std::string& key, const std::string& value, Bytes& reply)
""" + body(client, "void Client::set(") + r"""
    bool is_connected() { return next < requests.size(); }
    int receive(Bytes& request, int) {
        if (next == 1) assert(node.started.get_future().wait_for(3s) == std::future_status::ready);
        request.push_back(next++);
        return 1;
    }
    void send(const Bytes& response) {
        const auto& args = requests[node.replies++];
        const auto& value = args.at("value");
        if (value == "invalid" || value == "disk full") {
            assert(response.at(0) == int(DhtResultCode::StoreFailed));
        } else {
            assert(response.at(0) == 0 && response.at(1));
            assert(node.records.at(args.at("key")) == value);
        }
    }
};

namespace neroshop::rpc {
Bytes protobuf_process(const Bytes& request, Node& node, bool ipc, std::string* publish_key = nullptr) {
    assert(ipc);
    const auto& args_map = requests.at(request.at(0));
    const auto& key = args_map.at("key");
    const auto& value = args_map.at("value");
    Args data;
    auto* data_map = &data;
    int code = 0;
""" + rpc[start:end] + r"""
    return {uint8_t(code), uint8_t(data["stored"] == "local")};
}
}
#define NEROSHOP_USE_PROTOBUF
void ipc_session(Node& node, Client& client, ThreadPool& publisher)
""" + body(daemon, "void ipc_session(") + r"""
int main() {
    Node node;
    Client client{node};
    Bytes reply;
    client.put("first", "account", reply);
    client.set("removed", "old", reply);
    client.set("throw", "peer error", reply);
    client.set("second", "rating", reply);
    client.set("third", "invalid", reply);
    client.set("fourth", "disk full", reply);
    client.set("fifth", "listing", reply);
    {
        ThreadPool publisher(1);
        ipc_session(node, client, publisher);
        assert(node.replies == 7);
        node.records.erase("removed");
        node.release.set_value();
    }
    assert(errors == 1);
    assert((node.sent == std::vector<std::string>{"account", "rating"}));
}
"""
with tempfile.TemporaryDirectory() as temp:
    (Path(temp) / "test.cpp").write_text(program)
    subprocess.run(["c++", "-std=c++17", "-pthread", "-I", str(Path.cwd()), "test.cpp", "-o", "test"],
                   cwd=temp, check=True)
    subprocess.run([str(Path(temp) / "test")], cwd=temp, check=True, timeout=10)
print("put_reply_test: ok")
