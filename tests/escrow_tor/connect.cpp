// Connects with the Socks5Client of the daemon and stays connected, for circuits.py
#include "core/network/socks5_client.hpp"
#include <cstdlib>
#include <iostream>
#include <unistd.h>
int main(int, char ** argv) {
    neroshop::Socks5Client client("127.0.0.1", std::atoi(argv[1]));
    try { client.connect(argv[2], std::atoi(argv[3])); } catch(const std::exception& e) { std::cout << "failed " << e.what() << std::endl; return 1; }
    std::cout << "connected" << std::endl;
    ::sleep(600);
}
