// main2.cpp from the issue, but tolerates the exception that main throws when no datagram is queued.
#include "sam_client.hpp"
#include <memory>
#include <chrono>
#include <thread>
int main() {
    auto c = std::make_unique<neroshop::SamClient>(neroshop::SamSessionStyle::Datagram, "tres");
    c->hello(c->get_session_socket());
    c->session_prepare();
    c->session_create();
    std::cout << "drain ready" << std::endl;
    while (true) {
        try { c->datagram_receive(); } catch (const std::exception&) {}
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
}
