// node echo [ADDRESS]             answers every Q<n> with R<n>. With ADDRESS it also asks that peer until one answer has come back
// node probe ADDRESS SECONDS      asks ADDRESS every 5 seconds and prints which questions were answered
// CLOSE=1 ends the SAM session properly on SIGINT, otherwise the process is just killed like main.cpp from the issue
#include "sam_client.hpp"
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <thread>
static volatile sig_atomic_t stopping = 0;
int main(int argc, char** argv) {
    using Clock = std::chrono::steady_clock;
    const bool probe = std::string(argv[1]) == "probe";
    const std::string peer = argc > 2 ? argv[2] : "";
    if (std::getenv("CLOSE")) std::signal(SIGINT, [](int) { stopping = 1; });
    neroshop::SamClient client(neroshop::SamSessionStyle::Datagram);
    client.hello(client.get_session_socket());
    client.session_prepare();
    client.session_create();
    std::cerr << "RESULT ready " << client.get_i2p_address() << std::endl;
    const auto end = Clock::now() + std::chrono::seconds(argc > 3 ? std::stoi(argv[3]) : 86400);
    auto next = Clock::now(); int n = 0; bool ask = !peer.empty();
    while (!stopping && Clock::now() < end) {
        if (ask && Clock::now() >= next) {
            next = Clock::now() + std::chrono::seconds(5); ++n;
            std::cerr << "RESULT ask " << n << std::endl;
            try { client.datagram_send(peer, "Q" + std::to_string(n)); } catch (const std::exception& e) { std::cerr << "RESULT error " << e.what() << std::endl; }
        }
        std::vector<uint8_t> raw;
        try { raw = client.datagram_receive(); } catch (const std::exception&) {} // main throws if nothing is queued
        if (raw.empty()) { std::this_thread::sleep_for(std::chrono::milliseconds(20)); continue; }
        try {
            auto d = neroshop::SamClient::datagram_parse(raw); std::string s(d.payload.begin(), d.payload.end());
            if (s[0] == 'Q') { client.datagram_send(d.destination, "R" + s.substr(1)); std::cerr << "RESULT echo " << s << std::endl; }
            else { std::cerr << "RESULT answer " << s.substr(1) << std::endl; if (!probe) ask = false; }
        } catch (const std::exception& e) { std::cerr << "RESULT error " << e.what() << std::endl; }
    }
    client.session_close(); std::cerr << "RESULT closed" << std::endl;
}
