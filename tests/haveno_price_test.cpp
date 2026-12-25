// Offline test for the haveno.markets price source. The samples are real responses saved on 2026-12-25.
//
// g++ -std=c++17 -Iexternal/json/single_include tests/haveno_price_test.cpp src/core/price_api/haveno/haveno.cpp -o haveno_price_test
// ./haveno_price_test
//
// To check against the live API:
// curl -s "https://haveno.markets/api/v1/trades/XMR_USD?limit=100" | ./haveno_price_test XMR_USD

#include "../src/core/price_api/haveno/haveno.hpp"

#include <chrono>
#include <cmath>
#include <iostream>
#include <iterator>
#include <string>

namespace {
const std::string XMR_USD = R"([
{"currency":"USD","price":349.48,"date":1798041241630,"paymentMethod":"ZELLE","base_vol":510.48,"rel_vol":1.461},
{"currency":"USD","price":431.71,"date":1798023074787,"paymentMethod":"VENMO","base_vol":459.55,"rel_vol":1.064},
{"currency":"USD","price":398.86,"date":1798013986067,"paymentMethod":"ZELLE","base_vol":673.24,"rel_vol":1.688},
{"currency":"USD","price":408.12,"date":1797983962422,"paymentMethod":"ZELLE","base_vol":190.84,"rel_vol":0.4676},
{"currency":"USD","price":371.34,"date":1797926200783,"paymentMethod":"ZELLE","base_vol":225.86,"rel_vol":0.6082},
{"currency":"USD","price":465.56,"date":1797905629816,"paymentMethod":"ZELLE","base_vol":59.57,"rel_vol":0.128},
{"currency":"USD","price":354.98,"date":1797587824606,"paymentMethod":"US_POSTAL_MONEY_ORDER","base_vol":1092.24,"rel_vol":3.077},
{"currency":"USD","price":335.94,"date":1797556806657,"paymentMethod":"PAY_BY_MAIL","base_vol":3611.24,"rel_vol":10.75}
])";
const std::string XMR_EUR = R"([
{"currency":"EUR","price":369.17,"date":1798132900423,"paymentMethod":"SEPA_INSTANT","base_vol":1101.14,"rel_vol":2.983},
{"currency":"EUR","price":437.47,"date":1798081221310,"paymentMethod":"TRANSFERWISE","base_vol":47.33,"rel_vol":0.1082},
{"currency":"EUR","price":380.91,"date":1798032778325,"paymentMethod":"PAYPAL","base_vol":26.67,"rel_vol":0.07003},
{"currency":"EUR","price":351.18,"date":1798016356317,"paymentMethod":"TRANSFERWISE","base_vol":1139.23,"rel_vol":3.244},
{"currency":"EUR","price":438.2,"date":1797998026347,"paymentMethod":"SEPA_INSTANT","base_vol":54.52,"rel_vol":0.1244},
{"currency":"EUR","price":439.57,"date":1797946353282,"paymentMethod":"REVOLUT","base_vol":56.65,"rel_vol":0.1289},
{"currency":"EUR","price":354.16,"date":1797611273977,"paymentMethod":"SEPA_INSTANT","base_vol":361.5,"rel_vol":1.021}
])";
const std::string BTC_XMR = R"([
{"currency":"BTC","price":126.55,"date":1798077015465,"paymentMethod":"BLOCK_CHAINS","base_vol":0.9136,"rel_vol":0.007219},
{"currency":"BTC","price":126.22,"date":1798073505564,"paymentMethod":"BLOCK_CHAINS","base_vol":3.218,"rel_vol":0.0255},
{"currency":"BTC","price":123.76,"date":1798046751481,"paymentMethod":"BLOCK_CHAINS_INSTANT","base_vol":22.14,"rel_vol":0.1789},
{"currency":"BTC","price":114.07,"date":1798006012524,"paymentMethod":"BLOCK_CHAINS","base_vol":0.1246,"rel_vol":0.001092},
{"currency":"BTC","price":124.12,"date":1797975783492,"paymentMethod":"BLOCK_CHAINS_INSTANT","base_vol":9.345,"rel_vol":0.07529},
{"currency":"BTC","price":124.72,"date":1797582109811,"paymentMethod":"BLOCK_CHAINS","base_vol":2.753,"rel_vol":0.02207}
])";
const std::string XMR_CNY = R"([
{"currency":"CNY","price":2646.8,"date":1764311034294,"paymentMethod":"WECHAT_PAY","base_vol":7945.23,"rel_vol":3.002},
{"currency":"CNY","price":1342.82,"date":1734625037539,"paymentMethod":"WECHAT_PAY","base_vol":404.74,"rel_vol":0.3014},
{"currency":"CNY","price":1422.54,"date":1733975438902,"paymentMethod":"WECHAT_PAY","base_vol":818.74,"rel_vol":0.5755}
])";
const std::int64_t HOUR_MS = 60LL * 60 * 1000;
const std::int64_t DAY_MS = 24 * HOUR_MS;
const std::int64_t SAVED_AT = 1798217040000; // 2026-12-25 16:44:00 UTC
int failures = 0;

void expect(const std::string& name, const std::optional<double>& actual, const std::optional<double>& expected)
{
    const bool ok = (actual.has_value() == expected.has_value())
        && (!actual || std::abs(*actual - *expected) < 1e-9);
    std::cout << (ok ? "PASS " : "FAIL ") << name << ": " << (actual ? std::to_string(*actual) : "no price") << "\n";
    if (!ok) failures++;
}

std::string trade(double price, double xmr, std::int64_t date)
{
    return "{\"currency\":\"USD\",\"price\":" + std::to_string(price) + ",\"date\":" + std::to_string(date)
        + ",\"base_vol\":" + std::to_string(price * xmr) + ",\"rel_vol\":" + std::to_string(xmr) + "}";
}

std::optional<double> parse_usd(const std::string& response)
{
    return HavenoApi::parse_trades(response, false, SAVED_AT);
}
}

int main(int argc, char** argv)
{
    if (argc > 1) {
        const std::string pair = argv[1];
        const std::string response{std::istreambuf_iterator<char>(std::cin), {}};
        const bool is_coin_pair = pair.size() > 4 && pair.compare(pair.size() - 4, 4, "_XMR") == 0;
        const auto now_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        const auto price = HavenoApi::parse_trades(response, is_coin_pair, now_ms);
        std::cout << pair << ": " << (price ? std::to_string(*price) : "no price") << "\n";
        return 0;
    }

    // saved responses. The last USD trade was at 349.48 while Kraken was at 392
    expect("USD per XMR", parse_usd(XMR_USD), 398.86);
    expect("EUR per XMR", parse_usd(XMR_EUR), 369.17);
    expect("XMR per BTC", HavenoApi::parse_trades(BTC_XMR, true, SAVED_AT), 123.76);
    expect("last CNY trade is a year old", parse_usd(XMR_CNY), std::nullopt);
    expect("USD trades, looked at 30 days later", HavenoApi::parse_trades(XMR_USD, false, SAVED_AT + 30 * DAY_MS), std::nullopt);

    // nothing usable
    expect("no trades (XMR_JPY)", parse_usd("[]"), std::nullopt);
    expect("unknown pair", parse_usd("{\"status\":404,\"message\":\"Pair doesn't exist.\"}"), std::nullopt);
    expect("empty response", parse_usd(""), std::nullopt);
    expect("html error page", parse_usd("<html>502 Bad Gateway</html>"), std::nullopt);
    expect("cut off response", parse_usd(XMR_USD.substr(0, XMR_USD.size() / 2)), std::nullopt);

    // format changes
    expect("prices sent as strings", parse_usd("[{\"price\":\"390\",\"date\":1798217040000,\"rel_vol\":1},"
        "{\"price\":\"391\",\"date\":1798217040000,\"rel_vol\":1},{\"price\":\"392\",\"date\":1798217040000,\"rel_vol\":1}]"), std::nullopt);
    expect("dates sent in seconds", parse_usd("[" + trade(390, 1, SAVED_AT / 1000) + "," + trade(391, 1, SAVED_AT / 1000) + ","
        + trade(392, 1, SAVED_AT / 1000) + "]"), std::nullopt);
    expect("bad rows are skipped", parse_usd("[null,1,{},{\"price\":null}," + trade(0, 5, SAVED_AT) + "," + trade(-1, 5, SAVED_AT) + ","
        + trade(390, 1, SAVED_AT) + "," + trade(391, 1, SAVED_AT) + "," + trade(392, 1, SAVED_AT) + "]"), 391.0);

    // thin market
    const std::string good = trade(390, 1, SAVED_AT - HOUR_MS) + "," + trade(391, 1, SAVED_AT - 2 * HOUR_MS) + "," + trade(392, 1, SAVED_AT - 3 * HOUR_MS);
    expect("only two trades", parse_usd("[" + trade(390, 5, SAVED_AT) + "," + trade(391, 5, SAVED_AT) + "]"), std::nullopt);
    expect("less than 1 XMR traded", parse_usd("[" + trade(390, 0.1, SAVED_AT) + "," + trade(391, 0.1, SAVED_AT) + "," + trade(392, 0.1, SAVED_AT) + "]"), std::nullopt);
    expect("one small trade at 10x", parse_usd("[" + good + "," + trade(3900, 0.1, SAVED_AT) + "]"), 391.0);
    expect("one big trade at 10x", parse_usd("[" + good + "," + trade(3900, 50, SAVED_AT) + "]"), std::nullopt);
    expect("many tiny trades at 10x", parse_usd("[" + good + "," + trade(3900, 0.01, SAVED_AT) + "," + trade(3900, 0.01, SAVED_AT) + ","
        + trade(3900, 0.01, SAVED_AT) + "," + trade(3900, 0.01, SAVED_AT) + "]"), std::nullopt);

    std::cout << (failures ? "FAILED: " + std::to_string(failures) : std::string("all passed")) << "\n";
    return failures ? 1 : 0;
}
