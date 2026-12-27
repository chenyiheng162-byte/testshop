#include "sam_client.hpp"
int main() {
    neroshop::SamClient c(neroshop::SamSessionStyle::Datagram, "keytest");
    if (c.hello(c.get_session_socket()).result != neroshop::SamResultType::Ok) return 2;
    c.session_prepare(); c.session_create();
    std::cout << "ADDRESS " << c.get_i2p_address() << std::endl; c.session_close(); return 0;
}
