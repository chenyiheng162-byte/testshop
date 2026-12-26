// The real ipc_server(), protobuf_process(), Server, Client and send_get(), with a simulated network behind them.
// usage: daemon_sim <port-ready-file> <scenario>; the scenario has one line per key: key delay mode [delay mode ...]
#include "src/core/protocol/p2p/node.hpp"
#include "src/core/protocol/transport/server.hpp"
#include "src/core/protocol/rpc/protobuf.hpp"
#include <poll.h>
#include <csignal>
#include <fstream>
const char* color_reset_ = "";
namespace neroshop {
#include "tid.inc"
#include "body.inc"
}
using namespace neroshop;
static Node* the_node;
#include "ipc.inc"
int main(int argc, char** argv) {
    std::signal(SIGINT, [](int) { the_node->running = false; });
    std::cerr.rdbuf(nullptr); std::cout.rdbuf(nullptr);
    Node node; the_node = &node;
    std::ifstream in(argv[1]); std::string line;
    while (std::getline(in, line)) {
        std::istringstream l(line); std::string key; int delay; char mode; int i = 0; l >> key;
        while (l >> delay >> mode) {
            if (mode == 'L') { node.data[key] = "listing " + key + " local"; continue; } // our own node has it
            node.give(key + "/" + std::to_string(i++), {delay, mode == '-' ? '\0' : mode}, key);
        }
    }
    ipc_server(node);
    std::printf("daemon: %d network requests, at most %d at once, asked to remove %zu, republished %d\n", node.sent.load(), node.most.load(), node.removed.size(), (int) node.republished);
    std::fflush(stdout);
}
