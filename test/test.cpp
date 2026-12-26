// Runs the real wallet_manager.cpp with a fake wallet. REAL_QT: real QObject, moc and event loop.
#include <cassert>
#include <chrono>
#include <cstdio>
#include <future>
#include <thread>
#ifdef REAL_QT
#include <QCoreApplication>
#endif
#include "gui/wallet_manager.hpp"
using neroshop::WalletManager;
using neroshop::Wallet;
using Fake = monero::monero_wallet_full;
using Clock = std::chrono::steady_clock;
static int changed = 0; // transfersChanged count
static double ms(Clock::time_point t) { return std::chrono::duration<double, std::milli>(Clock::now() - t).count(); }

#ifndef REAL_QT
void WalletManager::walletChanged() {}
void WalletManager::isOpenedChanged() {}
void WalletManager::balanceChanged() {}
void WalletManager::transfersChanged() { ++changed; }
static void processEvents() {
    for (;;) {
        std::function<void()> f; std::shared_ptr<int> alive;
        { std::lock_guard<std::mutex> g(Loop::get().m); auto& q = Loop::get().q; if (q.empty()) return; alive = q.front().first.lock(); f = std::move(q.front().second); q.pop_front(); }
        if (alive) f();
    }
}
#else
static void processEvents() { QCoreApplication::processEvents(); }
#endif

// runs the "GUI thread" for t milliseconds
static void run(int t) { auto s = Clock::now(); do { processEvents(); std::this_thread::sleep_for(std::chrono::milliseconds(1)); } while (ms(s) < t); processEvents(); }
static std::string firstHash(const WalletManager& m) { auto l = m.getTransfers(); return l.empty() ? "" : QVariant(l[0]).toMap().value("hash").toString().toStdString(); }
static void reset() { Fake::reads = 0; Fake::delay_ms = 0; Fake::fail = false; Wallet::next_count = 3; changed = 0; }
static void watch(WalletManager& m) {
#ifdef REAL_QT
    QObject::connect(&m, &WalletManager::transfersChanged, &m, [] { ++changed; });
#else
    (void) m;
#endif
}
#define TEST(name) reset(); std::printf("- %s\n", name);

int main(int argc, char** argv) {
#ifdef REAL_QT
    QCoreApplication app(argc, argv);
#else
    (void) argc; (void) argv;
#endif
    {
        TEST("no wallet: empty list, no exception")
        WalletManager m; watch(m);
        assert(m.getTransfers().empty()); m.refreshTransfers(); run(20); assert(Fake::reads == 0);
    }
    {
        TEST("a slow read does not block the caller; result arrives by signal")
        WalletManager m; watch(m); m.open("a", "pw"); run(30); assert(firstHash(m) == "a0");
        m.getWallet()->get_monero_wallet()->add(1); Fake::delay_ms = 400; changed = 0;
        auto t = Clock::now(); m.refreshTransfers(); auto l = m.getTransfers(); double took = ms(t);
        std::printf("  GUI thread held for %.2f ms while a 400 ms read runs\n", took);
        assert(took < 100 && l.size() == 3);
        run(700); assert(m.getTransfers().size() == 4 && changed == 1);
    }
    {
        TEST("many triggers during a read: one more read, not one each")
        WalletManager m; watch(m); Fake::delay_ms = 150; m.open("a", "pw"); run(20); assert(Fake::reads == 1);
        m.getWallet()->get_monero_wallet()->add(2);
        std::thread sync([&] { monero_output_wallet o; o.m_tx = std::make_shared<monero_tx_wallet>(); for (int i = 0; i < 100; ++i) { m.on_output_spent(o); m.on_output_received(o); } });
        for (int i = 0; i < 100; ++i) m.refreshTransfers();
        sync.join(); run(600);
        assert(Fake::reads == 2 && m.getTransfers().size() == 5);
    }
    {
        TEST("same data again: no signal, so the list view is not reset")
        WalletManager m; watch(m); m.open("a", "pw"); run(30); changed = 0;
        m.refreshTransfers(); run(30); assert(changed == 0 && Fake::reads == 2);
    }
    {
        TEST("close during a read: the wallet outlives the read, the late result is dropped")
        WalletManager m; watch(m); m.open("a", "pw"); run(30);
        Fake::delay_ms = 200; m.refreshTransfers(); run(20); changed = 0;
        m.close(); assert(m.getTransfers().empty());
        run(400); assert(m.getTransfers().empty() && changed == 1);
    }
    {
        TEST("another wallet opened during a read: only the new history is ever shown")
        WalletManager m; watch(m); Fake::delay_ms = 200; m.open("old", "pw"); run(20);
        m.open("new", "pw"); assert(m.getTransfers().empty());
        auto s = Clock::now(); while (ms(s) < 500) { processEvents(); assert(m.getTransfers().empty() || firstHash(m) == "new0"); std::this_thread::sleep_for(std::chrono::milliseconds(1)); }
        assert(firstHash(m) == "new0");
    }
    {
        TEST("a new empty wallet still tells the view to clear")
        WalletManager m; watch(m); m.open("a", "pw"); run(30); changed = 0;
        Wallet::next_count = 0; m.createRandomWallet("p", "p", "b"); run(30);
        assert(m.getTransfers().empty() && changed >= 1);
    }
    {
        TEST("open() from a worker thread while the GUI thread waits (as Backend does)")
        WalletManager m; watch(m); Fake::delay_ms = 100; m.open("a", "pw"); run(20);
        std::async(std::launch::async, [&] { m.open("b", "pw"); }).get();
        run(400); assert(firstHash(m) == "b0");
    }
    {
        TEST("wrong password: the old wallet stays and its history comes back")
        WalletManager m; watch(m); m.open("a", "pw"); run(30);
        assert(m.open("z", "wrong") == 1); run(30); assert(firstHash(m) == "a0");
    }
    {
        TEST("restore from seed and from keys load too")
        WalletManager m; watch(m);
        m.restoreFromSeed("seed", 0); run(30); assert(firstHash(m) == "seed0");
        m.restoreFromKeys("addr", "v", "s"); run(30); assert(firstHash(m) == "addr0");
    }
    {
        TEST("a failing read keeps the last list and the next one works")
        WalletManager m; watch(m); m.open("a", "pw"); run(30);
        Fake::fail = true; m.getWallet()->get_monero_wallet()->add(1); m.refreshTransfers(); run(30); assert(m.getTransfers().size() == 3);
        Fake::fail = false; m.refreshTransfers(); run(30); assert(m.getTransfers().size() == 4);
    }
    {
        TEST("quit during a read")
        { WalletManager m; watch(m); Fake::delay_ms = 200; m.open("a", "pw"); run(20); assert(Fake::reads == 1); }
        run(30);
    }
    {
        TEST("stress: open, close and refresh against a sync thread")
        WalletManager m; watch(m); m.open("a", "pw");
        for (int i = 0; i < 300; ++i) {
            Fake::delay_ms = i % 3;
            if (i % 7 == 0) m.open("w", "pw"); else if (i % 11 == 0 && m.isOpened()) m.close(); else m.refreshTransfers();
            if (m.isOpened()) { Fake* f = m.getWallet()->get_monero_wallet(); std::thread sync([&, f] { f->add(1); monero_output_wallet o; m.on_output_spent(o); }); processEvents(); sync.join(); }
            run(i % 4);
        }
    }
    assert(Fake::destroyed_while_reading == 0 && Fake::readers == 0);
    std::printf("OK\n");
}
