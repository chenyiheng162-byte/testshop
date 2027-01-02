#include "tor_manager.hpp"
#include <thread>
#include <chrono>
int main(int argc, char**) {
    neroshop::TorManager manager(9052);
    manager.start_tor();
    if (argc == 2) return manager.is_tor_external() ? 0 : 1;
    if (manager.is_tor_external() || manager.get_onion_address().empty()) return 2;
    std::cout << "managed" << std::endl;
    while (true) std::this_thread::sleep_for(std::chrono::seconds(1));
}
