// CI only: real Qt requests through HavenoApi and Converter
#include <QCoreApplication>
#include <QElapsedTimer>
#include <iostream>
#include <thread>
#include "../src/core/price_api/currency_converter.hpp"
#include "../src/core/price_api/haveno/haveno.hpp"
using neroshop::Currency; using neroshop::Converter;
static void show(const char* n, std::optional<double> p, qint64 ms) { std::cout << n << " " << (p ? std::to_string(*p) : "no price") << " " << ms << " ms" << std::endl; }
int main(int c, char** v) {
    QCoreApplication app(c, v); QElapsedTimer t; HavenoApi h;
    auto ask = [&](const char* n, Currency a, Currency b) { t.start(); auto p = h.price(a, b); show(n, p, t.elapsed()); };
    ask("XMR->USD", Currency::XMR, Currency::USD);
    ask("XMR->USD again (cached)", Currency::XMR, Currency::USD);
    ask("USD->XMR (cached)", Currency::USD, Currency::XMR);
    if (c > 1) return 0;
    ask("XMR->EUR", Currency::XMR, Currency::EUR);
    ask("XMR->BTC", Currency::XMR, Currency::BTC);
    ask("BTC->XMR (cached)", Currency::BTC, Currency::XMR);
    ask("XMR->JPY (no trades)", Currency::XMR, Currency::JPY);
    ask("XMR->WOW (unknown pair)", Currency::XMR, Currency::WOW);
    ask("XMR->XMR", Currency::XMR, Currency::XMR);
    ask("USD->EUR", Currency::USD, Currency::EUR);
    std::thread w([&] { ask("XMR->CNY in a worker thread (old trades)", Currency::XMR, Currency::CNY); }); w.join();
    for (const char* s : {"Automatic", "Haveno", "Automatic", ""}) {
        Converter::set_preferred_source(s);
        std::cout << "source '" << s << "', first in list: " << int(Converter::get_price_sources().front()) << " of " << Converter::get_price_sources().size() << std::endl;
        t.start(); double p = Converter::get_price(Currency::XMR, Currency::USD); show("  get_price XMR->USD", p, t.elapsed());
        t.start(); p = Converter::get_price(Currency::XMR, Currency::JPY); show("  get_price XMR->JPY", p, t.elapsed());
    }
}
