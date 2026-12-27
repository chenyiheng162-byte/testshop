// Fork only. How long a signature check takes with a new wallet each time (before) and with one wallet for all
// (after), and that sharing it between threads gives the right answers.
#include <atomic>
#include <chrono>
#include <cstdio>
#include <functional>
#include <memory>
#include <thread>
#include <vector>
#include <wallet/monero_wallet_full.h>

using Wallet = monero::monero_wallet_full;
static Wallet * make() {
    monero::monero_wallet_config config;
    config.m_path = ""; config.m_password = ""; config.m_network_type = monero::monero_network_type::MAINNET;
    return Wallet::create_wallet(config, nullptr);
}
static double seconds(const std::function<void()>& f) {
    const auto start = std::chrono::steady_clock::now(); f();
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}
int main() {
    std::unique_ptr<Wallet> signer(make()), other(make());
    const std::string text = "message", address = signer->get_primary_address(), wrong = other->get_primary_address();
    const std::string signature = signer->sign_message(text, monero::monero_message_signature_type::SIGN_WITH_SPEND_KEY, 0, 0);
    int bad = 0;
    for(int i = 0; i < 5; ++i) printf("new wallet each time: %.3f s\n", seconds([&] { std::unique_ptr<Wallet> w(make()); bad += !w->verify_message(text, address, signature).m_is_good; w->close(false); }));
    const Wallet * shared = nullptr;
    printf("the shared wallet, once: %.3f s\n", seconds([&] { shared = make(); }));
    std::atomic<int> wrong_answers(0);
    printf("8 threads, 1600 checks: %.3f s\n", seconds([&] {
        std::vector<std::thread> threads;
        for(int t = 0; t < 8; ++t) threads.emplace_back([&] { for(int i = 0; i < 100; ++i) {
            wrong_answers += !shared->verify_message(text, address, signature).m_is_good;
            wrong_answers += shared->verify_message(i % 2 ? text : text + "x", i % 2 ? wrong : address, signature).m_is_good;
        } });
        for(auto& t : threads) t.join();
    }));
    printf("wrong answers: %d\n", bad + wrong_answers.load());
    return bad || wrong_answers;
}
