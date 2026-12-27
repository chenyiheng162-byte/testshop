// A reply can be lost after the daemon has stored the account.
#include "login_client.hpp"
#include "core/market/pending_write.hpp"
#include <cassert>

namespace neroshop {
static int writes = 0;
static std::string receipt;
inline void Client::put(const std::string& key, const std::string& value, std::vector<uint8_t>& reply) {
    ++writes;
    assert(key == "account" && value == "signed");
    reply.assign(receipt.begin(), receipt.end());
}
}

int main() {
    using namespace neroshop;
    Client client;
    PendingWrite pending;
    assert(!pending.send(client, {"account", "signed"}));
    replies["account"] = "";
    assert(!pending.check(client));
    replies["account"] = "different";
    assert(!pending.check(client));
    replies["account"] = "signed";
    assert(pending.check(client));
    assert(pending.send(client, {"different-key", "new signature"}));
    assert(writes == 1);

    PendingWrite rejected;
    receipt = "error";
    assert(!rejected.send(client, {"account", "signed"}));
    assert(!rejected.sent());
    assert(writes == 2);

    for (const auto* ok : {"ok", "partial", "self"}) {
        PendingWrite received;
        receipt = ok;
        assert(received.send(client, {"account", "signed"}));
        replies.clear();
        assert(received.check(client)); // The initiating page may already be gone.
    }
    assert(writes == 5);
}
