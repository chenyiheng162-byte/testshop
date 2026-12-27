// Test the real loader with a scripted transport, no socket, wallet or Qt.
#include "gui/value_loader.hpp"
#include "core/protocol/transport/client.hpp"

#include <atomic>
#include <cassert>
#include <future>
#include <map>

using namespace std::chrono_literals;
namespace {
std::promise<void> inFlight, resume, outage, release;
std::atomic<int> localReads{0}, remoteReads{0};
std::atomic<bool> online{true};
}

// Only exercise the subset of the protobuf response read by request().
#define NEROSHOP_USE_PROTOBUF
#define PROTOBUF_HPP_NEROSHOP
namespace neroshop {
class DhtMessage {
    std::map<std::string, std::string> fields;
public:
    bool ParseFromArray(const void *bytes, int n) {
        fields["value"] = std::string(static_cast<const char *>(bytes), n);
        return true;
    }
    bool has_error() const { return false; }
    const DhtMessage& response() const { return *this; }
    const auto& data() const { return fields; }
};

Client::Client() = default;
Client::~Client() = default;
bool Client::connect(uint16_t, std::string) {
    if (online) return true;
    static std::once_flag once;
    std::call_once(once, [] {
        outage.set_value();
        assert(release.get_future().wait_for(5s) == std::future_status::ready);
    });
    return false;
}
void Client::shutdown() {}
void Client::get_local(const std::string&, std::vector<uint8_t>&) { ++localReads; }
void Client::get(const std::string&, std::vector<uint8_t>& reply, int) {
    const auto n = ++remoteReads;
    if (n == 1) {
        inFlight.set_value();
        assert(resume.get_future().wait_for(5s) == std::future_status::ready);
    }
    reply = {static_cast<uint8_t>('0' + n)};
}
}

#include "gui/value_loader.cpp"

int main() {
    using neroshop::ValueLoader;
    using Result = ValueLoader::Result;
    std::promise<uint64_t> second;
    std::promise<void> regular;
    std::atomic<int> callbacks{0};
    {
        ValueLoader loader([&](const auto&, const auto& value, Result result) {
            assert(result == Result::Found && value == "3");
            regular.set_value();
        }, 1);
        auto callback = [&](uint64_t ticket, const auto& key, const auto& value, Result result) {
            ++callbacks;
            assert(key == "same" && result == Result::Found && value == "2");
            second.set_value(ticket);
        };
        const auto stale = loader.loadFresh("same", callback);
        assert(inFlight.get_future().wait_for(5s) == std::future_status::ready);
        loader.cancelFresh(stale);
        const auto current = loader.loadFresh("same", callback);
        assert(stale != current && current != 0);
        auto answer = second.get_future();
        assert(answer.wait_for(5s) == std::future_status::ready && answer.get() == current);
        loader.cancelFresh(current); // already delivered
        resume.set_value();
        // Fresh requests should neither reuse nor populate the shared cache.
        assert(loader.load("same").empty());
        assert(regular.get_future().wait_for(5s) == std::future_status::ready);
        loader.cancel("same");
    }
    assert(callbacks == 1 && localReads == 3 && remoteReads == 3);

    online = false;
    // While disconnected there is one worker. Page requests should bypass
    // retries but still process the account before the rest of its listings.
    std::promise<void> offline;
    std::vector<std::string> seen;
    ValueLoader loader({}, 1);
    loader.load("catalog");
    assert(outage.get_future().wait_for(5s) == std::future_status::ready);
    for (int i = 0; i < 12; ++i) loader.load("item" + std::to_string(i));
    auto record = [&](uint64_t, const auto& key, const auto&, Result result) {
        assert(result == Result::NoReply);
        seen.push_back(key);
        if (seen.size() == 2) offline.set_value();
    };
    loader.loadFresh("account", record);
    loader.loadFresh("listing", record);
    release.set_value();
    assert(offline.get_future().wait_for(5s) == std::future_status::ready);
    assert(seen[0] == "account" && seen[1] == "listing");
}
