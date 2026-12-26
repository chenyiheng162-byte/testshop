// Runs the real wallet_manager.cpp (built from the change, or from main with -DOLD) on a real monero wallet
// and a private regtest chain. Throw-away wallet only; the seed stays in a file that is not uploaded.
//   real mine <daemon uri> <seed file> <blocks>     every block pays the test wallet, so N blocks = N outputs
//   real sync <port> <seed file> <blocks> app|none  time of the first sync with/without the WalletManager listener
#include <QElapsedTimer>
#include <QGuiApplication>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QTimer>
#include <cstdio>
#include <fstream>
#include <daemon/monero_daemon_rpc.h>
#include "gui/wallet_manager.hpp"
using neroshop::WalletManager;

struct Nothing : monero::monero_wallet_listener {
    std::atomic<long> outputs{0};
    void on_output_received(const monero::monero_output_wallet&) override { ++outputs; }
};

static double gap = 0; // longest time the GUI thread did not get to a 2 ms timer
static QElapsedTimer beat;
static void spin(int ms) { QElapsedTimer t; t.start(); do { QCoreApplication::processEvents(QEventLoop::AllEvents, 5); std::this_thread::sleep_for(std::chrono::milliseconds(1)); } while(t.elapsed() < ms); }
static void resetGap() { spin(20); gap = 0; beat.restart(); }
static double takeGap() { spin(20); return gap; }

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IOLBF, 0); // _exit() does not flush
    QGuiApplication app(argc, argv);
    const std::string cmd = argv[1], seedFile = argv[3];
    const int blocks = std::stoi(argv[4]);
    if(cmd == "mine") {
        monero::monero_wallet_config config;
        config.m_password = std::string("throwaway"); config.m_server = std::make_shared<monero::monero_rpc_connection>(argv[2]);
        config.m_network_type = monero::monero_network_type::MAINNET; config.m_regtest = true;
        std::unique_ptr<monero::monero_wallet_full> wallet(monero::monero_wallet_full::create_wallet(config));
        std::ofstream(seedFile) << wallet->get_seed();
        monero::monero_daemon_rpc daemon(argv[2]);
        for(int left = blocks; left > 0; left -= 500) daemon.generate_blocks(wallet->get_primary_address(), std::min(left, 500));
        std::printf("RESULT mined height %llu\n", (unsigned long long) daemon.get_height());
        return 0;
    }
    const std::string mode = argv[5];
    std::string seed; std::getline(std::ifstream(seedFile), seed);
    QTimer timer; timer.setTimerType(Qt::PreciseTimer);
    QObject::connect(&timer, &QTimer::timeout, [] { gap = std::max(gap, beat.nsecsElapsed() / 1e6); beat.restart(); });
    beat.start(); timer.start(2);

    WalletManager* manager = new WalletManager; // never destroyed: the process ends while the wallet syncs
    Nothing* nothing = new Nothing;
    int changed = 0;
    QObject::connect(manager, &WalletManager::transfersChanged, manager, [&] { ++changed; });
    manager->restoreFromSeed(QString::fromStdString(seed), 0);
    auto* wallet = manager->getWallet();
    spin(50);
    resetGap(); changed = 0;
    QElapsedTimer t; t.start();
    if(mode == "app") manager->nodeConnect("127.0.0.1", argv[2]);
    else wallet->daemon_connect_remote("127.0.0.1", argv[2], "", "", nothing);
    while(!wallet->first_sync_done) { spin(5); if(t.elapsed() > 900000) { std::printf("RESULT sync TIMEOUT\n"); std::fflush(stdout); _exit(1); } }
    const double syncS = t.nsecsElapsed() / 1e9, syncGap = gap;
#ifndef OLD
    if(mode == "app") {
        // the list must end up complete (miner outputs; the genesis block pays nobody we know)
        while(manager->getTransfers().size() < blocks && t.elapsed() < 900000) spin(5);
    }
#endif
    spin(200);
    std::printf("RESULT sync blocks=%d mode=%s first_sync_s=%.2f gui_max_gap_ms=%.0f list_complete_s=%.2f list=%d signals=%d\n",
                blocks, mode.c_str(), syncS, syncGap, t.nsecsElapsed() / 1e9 - 0.2, mode == "app" ? manager->getTransfers().size() : -1, changed);
    if(mode != "none") { std::fflush(stdout); _exit(0); }

    // open the wallet page after the sync: how long is the GUI thread held
    for(int i = 0; i < 3; ++i) {
        resetGap();
        QElapsedTimer r; r.start();
#ifdef OLD
        QVariantList list = manager->getTransfers();
        const double call = r.nsecsElapsed() / 1e6, total = call;
#else
        changed = 0;
        manager->refreshTransfers();
        const double call = r.nsecsElapsed() / 1e6;
        while((i == 0 && !changed) && r.elapsed() < 300000) spin(1);
        const double total = r.nsecsElapsed() / 1e6;
        if(i > 0) spin(int(total) + 5000); // same data: no signal, just let the read finish
        QVariantList list = manager->getTransfers();
#endif
        std::printf("RESULT read blocks=%d run=%d transfers=%d call_ms=%.1f result_after_ms=%.0f gui_max_gap_ms=%.0f\n",
                    blocks, i, list.size(), call, i == 0 ? total : -1.0, takeGap());
#ifndef OLD
        if(i == 2) {
            // not the real page: only three texts per row in a Repeater, as a lower bound of what the list view costs
            QQmlEngine engine;
            QQmlComponent component(&engine);
            component.setData("import QtQuick 2.12\nItem { property var list: []; Column { Repeater { model: list; delegate: Rectangle { width: 500; height: 40;"
                              " Text { text: modelData.hash } Text { text: modelData.amount } Text { text: modelData.account_index } } } } }", QUrl());
            QObject* root = component.create();
            if(root) {
                QElapsedTimer b; b.start(); root->setProperty("list", list);
                std::printf("RESULT rows blocks=%d rows=%d build_ms=%lld\n", blocks, list.size(), (long long) b.elapsed());
            } else std::printf("RESULT rows FAIL %s\n", component.errorString().toUtf8().constData());
        }
#endif
        std::fflush(stdout);
    }
    std::fflush(stdout);
    _exit(0);
}
