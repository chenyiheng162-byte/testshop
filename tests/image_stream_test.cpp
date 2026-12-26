#include "image_stream.hpp"

#include <chrono>
#include <future>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>

using namespace neroshop::images;
using namespace std::chrono_literals;

#define CHECK(condition) do { if (!(condition)) throw std::runtime_error(#condition); } while (false)

int main(int argc, char** argv) try {
    CHECK(argc == 5);
    const std::string mode(argv[1]), local(argv[3]), remote(argv[4]);
    SamSession session(mode == "download" ? "" : "image.key", static_cast<std::uint16_t>(std::stoi(argv[2])));
    CHECK(session.host().empty());
    CHECK(SamSession::valid_host(remote));
    CHECK(!SamSession::valid_host(remote.substr(0, 51) + "x.b32.i2p"));
    CHECK(!SamSession::valid_host(remote + "\n"));
    if (mode == "bad-key") {
        CHECK(!session.start());
        return 0;
    }
    if (mode == "slow") {
        auto starting = std::async(std::launch::async, [&] { return session.start(); });
        std::this_thread::sleep_for(200ms);
        session.stop();
        CHECK(starting.wait_for(1s) == std::future_status::ready && !starting.get());
        return 0;
    }
    CHECK(session.start() && session.alive());
    if (mode == "download") {
        CHECK(session.host().empty() && !session.accept());
        CHECK(session.connect(remote));
        return 0;
    }
    CHECK(session.host() == local);
    CHECK(!session.connect("example.com"));
    CHECK(!session.connect(remote + "\nSTREAM ACCEPT ID=x"));
    CHECK(!session.connect(remote.substr(0, 51) + "0.b32.i2p"));
    if (mode == "lost") {
        auto stream = session.accept();
        CHECK(stream && stream->write_all("x", 1));
        auto waiting = std::async(std::launch::async, [&] {
            char byte;
            return stream->read_exact(&byte, 1);
        });
        CHECK(waiting.wait_for(1s) == std::future_status::ready && !waiting.get());
        CHECK(!session.alive() && session.host().empty());
        return 0;
    }
    if (mode == "transfer") {
        std::vector<unsigned char> data(65539);
        for (std::size_t i = 0; i < data.size(); ++i) data[i] = static_cast<unsigned char>(i);
        auto serving = std::async(std::launch::async, [&] {
            auto incoming = session.accept();
            CHECK(incoming);
            std::vector<unsigned char> bytes(data.size());
            CHECK(incoming->read_exact(bytes.data(), bytes.size()) && bytes == data);
            CHECK(incoming->write_all(bytes.data(), bytes.size()));
        });
        auto outgoing = session.connect(remote);
        CHECK(outgoing);
        CHECK(outgoing->write_all(data.data(), data.size()));
        std::vector<unsigned char> reply(data.size());
        CHECK(outgoing->read_exact(reply.data(), reply.size()) && reply == data);
        serving.get();

        auto short_stream = session.accept();
        CHECK(short_stream && !short_stream->read_exact(reply.data(), 4));
    } else {
        CHECK(mode == "restore");
        CHECK(!session.connect(remote)); // mismatch between b32 and lookup result
        CHECK(!session.connect(remote)); // STREAM STATUS refusal
        CHECK(!session.accept()); // oversized SAM reply
    }
    auto accepting = std::async(std::launch::async, [&] { return session.accept(); });
    std::this_thread::sleep_for(200ms);
    session.stop();
    CHECK(accepting.wait_for(1s) == std::future_status::ready && !accepting.get());
    CHECK(session.host().empty() && !session.connect(remote));
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
