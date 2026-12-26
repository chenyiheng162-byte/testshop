// What Backend::getListings*() did: one get after the other over the only connection, in the GUI thread, with a remove after an error
#include "scenario.hpp"
#include "src/core/protocol/transport/client.hpp"
#include "src/core/protocol/rpc/protobuf.hpp"
#include "src/neroshop_config.hpp"
int main(int, char** argv) {
    auto keys = read_keys(argv[1]); std::cerr.rdbuf(nullptr);
    neroshop::Client c; if (!c.connect(NEROSHOP_IPC_DEFAULT_PORT, "127.0.0.1")) return 2;
    auto t = Clock::now(); double first = 0; int good = 0, wrong = 0, none = 0;
    for (auto& k : keys) {
        std::vector<uint8_t> r, r2; c.get(k, r); neroshop::DhtMessage m;
        if (r.empty() || !m.ParseFromArray(r.data(), r.size())) { none++; continue; }
        if (m.has_error()) { c.remove(k, r2); none++; continue; }
        auto& d = m.response().response().data(); auto it = d.find("value"); if (it == d.end()) { none++; continue; }
        if (!good++) first = since(t); if (it->second.find(k) == std::string::npos) wrong++;
    }
    double all = since(t);
    std::printf("before: first listing after %.1f s (nothing is shown until %.1f s), all done %.1f s, %d of %zu found (%d of them under the wrong key); GUI blocked for %.1f s\n", first, all, all, good, keys.size(), wrong, all);
}
