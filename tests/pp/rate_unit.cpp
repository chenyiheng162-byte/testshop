// The real currency_rate_provider.cpp with a scripted price source, a movable clock and a stand-in for the settings.
#include "currency_rate_provider.hpp"
#include "settings_manager.hpp"
#include "../core/price_api/currency_converter.hpp"
#include "../core/price_api/currency_map.hpp"
#include <QCoreApplication>
#include <QDateTime>
#include <QElapsedTimer>
#include <QThread>
#include <atomic>
#include <cmath>
#include <cstdio>
static std::atomic<double> quote{200};
static std::atomic<bool> block{false}, entered{false}, release{false};
static std::atomic<qint64> offset{0};
qint64 fakeNow() { return QDateTime::currentMSecsSinceEpoch() + offset; }
double neroshop::Converter::get_price(neroshop::Currency, neroshop::Currency to) {
    if (to == neroshop::Currency::USD && block.exchange(false)) {
        entered = true;
        while (!release) QThread::msleep(10);
        return 777;
    }
    return quote;
}
int main(int argc, char** argv) {
    QCoreApplication app(argc, argv);
    auto* p = CurrencyExchangeRatesProvider::instance();
    auto& settings = neroshop::SettingsManager::instance();
    auto usd = [&] { return p->getPrice("XMR", "USD"); };
    auto spin = [&](int ms) { QElapsedTimer t; t.start(); while (t.elapsed() < ms) { app.processEvents(); QThread::msleep(10); } };
    int failed = 0;
    auto check = [&](bool ok, const char* name) { printf("%s %s (shown rate %g)\n", ok ? "ok  " : "FAIL", name, usd()); failed += !ok; };
    spin(1000); check(usd() == 200, "first quote");
    quote = 0; spin(7000); check(usd() == 200, "refreshes returning 0 keep the rate");
    const auto key = qMakePair(int(neroshop::Currency::XMR), int(neroshop::Currency::USD));
    for (double bad : { std::nan(""), -5.0, HUGE_VAL, 0.0 }) {
        p->setRates({ { key, bad } });
        char name[64]; snprintf(name, sizeof name, "%g does not replace the rate", bad); check(usd() == 200, name);
    }
    offset = 5 * 60 * 1000 - 20000; check(usd() == 200, "still shown before 5 minutes");
    offset = 5 * 60 * 1000 + 1000; check(usd() == 0, "gone after 5 minutes");
    offset = 0; quote = 210; spin(4000); check(usd() == 210, "comes back with the source");
    quote = 0; emit settings.priceSourceChanged(); check(usd() == 0, "source change clears at once");
    quote = 220; spin(4000); check(usd() == 220, "new source");
    block = true; while (!entered) spin(20);           // a request to the old source is waiting
    quote = 0; emit settings.priceSourceChanged(); check(usd() == 0, "cleared while the old request waits");
    release = true; bool late = false; for (int i = 0; i < 100; ++i) { spin(50); late |= usd() != 0; }
    check(!late, "late answer from the old source is not stored");
    printf("%d failed\n", failed); fflush(stdout);
    return failed != 0;
}
