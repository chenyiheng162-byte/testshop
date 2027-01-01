// Compile the real ValueLoader loop against a controlled daemon connection.
#include "gui/value_loader.hpp"
#include "core/market/image_timeouts.hpp"
#include <atomic>
#include <iostream>
#include <map>

using namespace std::chrono_literals;
namespace neroshop {
std::atomic<int> connects{0};
std::atomic<int> lookups{0}, started{0}, interrupted{0}, page{0}, remoteLocal{0}, unexpected{0};

std::atomic<bool> closing{false}, allowClose{false};
std::atomic<int> reopened{0};

struct Client {
    std::atomic<bool> closed{false};
    bool connect(uint16_t, const std::string&) { return ++connects > 1; }
    void shutdown() { closed = true; }
    void get_local(const std::string& key, std::vector<uint8_t>& out) {
        ++lookups;
        out.push_back(key == "image:local");
    }
    void get(const std::string& key, std::vector<uint8_t>& out, int) {
        if (key == "image:local") ++remoteLocal;
        else if (key == "image:19") ++page;
        else if (key == "image:reopen") {
            if (++reopened == 1) {
                while (!closed) std::this_thread::sleep_for(1ms);
                closing = true;
                while (!allowClose) std::this_thread::sleep_for(1ms);
                return;
            }
            if (closed) ++unexpected;
        }
        else if (key == "image:busy" || key == "image:tor") {
            out.push_back(key == "image:busy" ? 2 : 3);
            return;
        }
        else {
            ++started;
            while (!closed) std::this_thread::sleep_for(1ms);
            ++interrupted;
            return;
        }
        out.push_back(1);
    }
};

struct DhtMessage {
    std::map<std::string, std::string> fields;
    bool ParseFromArray(const uint8_t* b, int) {
        if (*b == 1) fields["value"] = "photo";
        if (*b > 1) fields["image_status"] = *b == 2 ? "busy" : "unavailable";
        return true;
    }
    bool has_error() const { return fields.empty(); }
    const DhtMessage& response() const { return *this; }
    const auto& data() const { return fields; }
};
}

#define NEROSHOP_USE_PROTOBUF 1
#include "value_loader.inc"

template<class Predicate> bool waitFor(Predicate done) {
    for (int i = 0; i < 2000 && !done(); ++i) std::this_thread::sleep_for(1ms);
    return done();
}

#define CHECK(test) do { if (!(test)) { std::cerr << "FAIL " #test "\n"; return 1; } } while (false)

int main() {
    using namespace neroshop;
    const int workers = images::network_workers;
    std::atomic<int> delivered{0};
    std::atomic<bool> miss{false};
    const auto timeout = std::chrono::duration_cast<std::chrono::milliseconds>(images::ipc_timeout);
    ValueLoader loader({}, 0, workers + 1, 0, timeout.count(), workers - 1);
    loader.load("image:offline", true, [&](auto&, auto&, auto result) {
        miss = result == ValueLoader::Result::NoReply;
    });
    CHECK(waitFor([&] { return miss.load(); }));
    CHECK(connects == 1);
    loader.cancel("image:offline", true);

    auto receive = [&](const auto&, const auto& value, auto result) {
        if (result == ValueLoader::Result::Found && value == "photo") ++delivered;
        else ++unexpected;
    };
    loader.load("image:local", true, receive);
    CHECK(waitFor([&] { return delivered == 1; }));
    CHECK(remoteLocal == 0);
    loader.cancel("image:local", true);

    auto key = [](int i) { return "image:" + std::to_string(i); };
    for (int i = 0; i < workers - 1; ++i) loader.load(key(i), true, receive);
    CHECK(waitFor([&] { return started == workers - 1; }));
    for (int i = workers - 1; i < 19; ++i) loader.load(key(i), true, receive);
    CHECK(waitFor([&] { return started >= workers - 1 && lookups >= 20; }));
    loader.load(key(19), true, receive);
    CHECK(waitFor([] { return lookups >= 21; }));
    loader.promote(key(19));
    CHECK(waitFor([&] { return delivered == 2; }));
    CHECK(page == 1 && started == workers - 1);
    loader.cancel(key(19));

    // Drop the queued views before releasing the blocked ones.
    for (int i = 18; i >= 0; --i) loader.cancel(key(i), true);
    CHECK(waitFor([&] { return interrupted == workers - 1; }));
    CHECK(started == interrupted && delivered == 2 && !unexpected);
    for (const auto& key : {"image:busy", "image:tor"}) {
        std::atomic<bool> classified{false};
        const auto expected = std::string(key) == "image:busy" ? ValueLoader::Result::Busy : ValueLoader::Result::Unavailable;
        loader.load(key, true, [&](auto&, auto&, auto result) { classified = result == expected; });
        CHECK(waitFor([&] { return classified.load(); }));
        loader.cancel(key, true);
    }
    // A page can arrive between shutdown() and the worker retiring the old client.
    loader.load("image:reopen", true, receive);
    CHECK(waitFor([] { return reopened == 1; }));
    loader.cancel("image:reopen", true);
    const bool shuttingDown = waitFor([] { return closing.load(); });
    loader.load("image:reopen", false, receive);
    allowClose = true;
    CHECK(shuttingDown);
    CHECK(waitFor([&] { return delivered == 3; }));
    CHECK(reopened == 2 && !unexpected);
    loader.cancel("image:reopen");
    std::cout << "Local hit, promotion, cancellation, reopening and transient image replies passed\n";
}
