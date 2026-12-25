#include "haveno.hpp"

#if defined(NEROSHOP_USE_QT)
#include <QEventLoop>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QString>
#include <QTimer>
#include <QUrl>
#endif

#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <map>
#include <mutex>
#include <vector>

#include "../currency_map.hpp"

namespace {
constexpr std::int64_t DAY_MS = 24LL * 60 * 60 * 1000;
constexpr std::int64_t MAX_TRADE_AGE_MS = 7 * DAY_MS;
constexpr std::size_t MIN_TRADES = 3;
constexpr double MIN_VOLUME_XMR = 1.0;
constexpr double MAX_MEDIAN_GAP = 1.2; // plain median vs. volume-weighted median

#if defined(NEROSHOP_USE_QT)
constexpr int TIMEOUT_MS = 10000;
// The GUI asks for prices every 3 seconds, but there are only a few trades per day
constexpr std::chrono::seconds CACHE_TIME{300};
constexpr std::chrono::seconds CACHE_TIME_NO_PRICE{60};

struct CachedPrice {
    std::chrono::steady_clock::time_point expires;
    std::optional<double> price;
};
#endif
}

std::optional<double> HavenoApi::parse_trades(const std::string& response, bool is_coin_pair, std::int64_t now_ms)
{
    const auto trades = nlohmann::json::parse(response, nullptr, false);
    if (!trades.is_array()) { // invalid json or {"status":404,"message":"Pair doesn't exist."}
        return std::nullopt;
    }

    const char* volume_key = is_coin_pair ? "base_vol" : "rel_vol"; // whichever one is in XMR
    std::vector<std::pair<double, double>> recent; // price, volume in XMR
    double total_volume = 0.0;
    for (const auto& trade : trades) {
        if (!trade.is_object()) continue;
        const auto price = trade.find("price");
        const auto volume = trade.find(volume_key);
        const auto date = trade.find("date");
        if (price == trade.end() || !price->is_number()) continue;
        if (volume == trade.end() || !volume->is_number()) continue;
        if (date == trade.end() || !date->is_number()) continue;

        const double price_value = price->get<double>();
        const double volume_value = volume->get<double>();
        const double age_ms = static_cast<double>(now_ms) - date->get<double>();
        if (!std::isfinite(price_value) || price_value <= 0.0) continue;
        if (!std::isfinite(volume_value) || volume_value <= 0.0) continue;
        if (age_ms > MAX_TRADE_AGE_MS || age_ms < -DAY_MS) continue; // allow for a clock that is a bit off
        recent.emplace_back(price_value, volume_value);
        total_volume += volume_value;
    }
    if (recent.size() < MIN_TRADES || total_volume < MIN_VOLUME_XMR) {
        return std::nullopt;
    }

    // Single trades can be 20% or more off the market, so never use just the last one
    std::sort(recent.begin(), recent.end());
    const std::size_t mid = recent.size() / 2;
    const double median = (recent.size() % 2) ? recent[mid].first : (recent[mid - 1].first + recent[mid].first) / 2;
    double weighted_median = recent.back().first;
    double volume_so_far = 0.0;
    for (const auto& [price_value, volume_value] : recent) {
        volume_so_far += volume_value;
        if (volume_so_far >= total_volume / 2) {
            weighted_median = price_value;
            break;
        }
    }
    // One big trade or a bunch of tiny ones can move one of the medians, but not both
    if (std::max(median, weighted_median) > std::min(median, weighted_median) * MAX_MEDIAN_GAP) {
        return std::nullopt;
    }
    return weighted_median;
}

std::optional<double> HavenoApi::price(neroshop::Currency from, neroshop::Currency to) const
{
    // Everything on Haveno is traded against XMR
    if ((from == neroshop::Currency::XMR) == (to == neroshop::Currency::XMR)) {
        return std::nullopt;
    }
    const auto other = (from == neroshop::Currency::XMR) ? to : from;
    const bool is_coin_pair = (other == neroshop::Currency::BTC || other == neroshop::Currency::ETH
        || other == neroshop::Currency::LTC || other == neroshop::Currency::WOW);

    std::string code;
    for (const auto& [key, value] : neroshop::CurrencyMap) {
        if (std::get<0>(value) == other) {
            code = key;
            break;
        }
    }
    if (code.empty()) {
        return std::nullopt;
    }
    const std::string pair = is_coin_pair ? (code + "_XMR") : ("XMR_" + code);

    #if defined(NEROSHOP_USE_QT)
    static std::mutex cache_mutex;
    static std::map<std::string, CachedPrice> cache;

    std::optional<double> pair_price;
    bool is_cached = false;
    {
        std::lock_guard<std::mutex> lock(cache_mutex);
        const auto it = cache.find(pair);
        if (it != cache.end() && std::chrono::steady_clock::now() < it->second.expires) {
            pair_price = it->second.price;
            is_cached = true;
        }
    }

    if (!is_cached) {
        const QString BASE_URL{QStringLiteral("https://haveno.markets/api/v1/trades/%1?limit=100")};
        QNetworkAccessManager manager;
        QEventLoop loop;
        QObject::connect(&manager, &QNetworkAccessManager::finished, &loop, &QEventLoop::quit);

        const QUrl url(BASE_URL.arg(QString::fromStdString(pair)));
        auto reply = manager.get(QNetworkRequest(url));
        QTimer::singleShot(TIMEOUT_MS, reply, &QNetworkReply::abort);
        loop.exec();
        if (reply->error() == QNetworkReply::NoError) {
            const auto now_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::system_clock::now().time_since_epoch()).count();
            pair_price = parse_trades(reply->readAll().toStdString(), is_coin_pair, now_ms);
        }

        std::lock_guard<std::mutex> lock(cache_mutex);
        cache[pair] = { std::chrono::steady_clock::now() + (pair_price ? CACHE_TIME : CACHE_TIME_NO_PRICE), pair_price };
    }

    if (!pair_price) {
        return std::nullopt;
    }
    // XMR_USD is already "1 XMR = ? USD", BTC_XMR is "1 BTC = ? XMR"
    const bool is_quoted_from_xmr = !is_coin_pair;
    return ((from == neroshop::Currency::XMR) == is_quoted_from_xmr) ? *pair_price : 1.0 / *pair_price;
    #else
    #endif

    return std::nullopt;
}
