#include "services.hpp"
#include "value_loader.hpp"
#include "currency_rate_provider.hpp"
#include <QQmlEngine>

// Keep ListingsLoader itself, including its real Qt signals. Replace IPC and
// the rate fetcher at link time. Tests deliver subsequent replies explicitly.
namespace neroshop {
ValueLoader::ValueLoader(Callback cb, uint16_t p, int, size_t size, int ms)
    : callback(std::move(cb)), port(p), maxValues(size), timeout(ms) {}
ValueLoader::~ValueLoader() = default;

std::string ValueLoader::load(const std::string &key, bool, Callback) {
    const auto id = QString::fromStdString(key);
    ++fixture::reads[id];
    return fixture::cache.value(id).toStdString();
}
void ValueLoader::cancel(const std::string &, bool) {}
void ValueLoader::acknowledge() {}
uint64_t ValueLoader::loadFresh(const std::string &, FreshCallback) {
    qFatal("Unexpected cart or seller request");
}
void ValueLoader::cancelFresh(uint64_t) {}
}

CurrencyExchangeRatesProvider::CurrencyExchangeRatesProvider() = default;
CurrencyExchangeRatesProvider::~CurrencyExchangeRatesProvider() = default;
CurrencyExchangeRatesProvider *CurrencyExchangeRatesProvider::instance() {
    static CurrencyExchangeRatesProvider provider;
    return &provider;
}
QObject *CurrencyExchangeRatesProvider::qmlInstance(QQmlEngine *, QJSEngine *) {
    QQmlEngine::setObjectOwnership(instance(), QQmlEngine::CppOwnership);
    return instance();
}
int CurrencyExchangeRatesProvider::reevaluate() const { return 42; }
double CurrencyExchangeRatesProvider::getPrice(const QString &from, const QString &to) const {
    return from == "XMR" ? fixture::rates.value(to) : 0;
}
