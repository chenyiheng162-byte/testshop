#ifndef HAVENO_API_HPP_NEROSHOP
#define HAVENO_API_HPP_NEROSHOP

#include "../price_api.hpp"

#include <cstdint>
#include <string>

// Prices from trades made on Haveno (RetoSwap), served by https://haveno.markets/api
class HavenoApi : public neroshop::PriceApi
{
public:
    std::optional<double> price(neroshop::Currency from, neroshop::Currency to) const override;

    // Turns a /api/v1/trades/{pair} response into one price, in the unit the pair is quoted in.
    // Fiat pairs are XMR_USD (USD per XMR), coin pairs are BTC_XMR (XMR per BTC, is_coin_pair = true).
    // Returns nullopt if there are not enough recent trades to trust. Does not use the network.
    static std::optional<double> parse_trades(const std::string& response, bool is_coin_pair, std::int64_t now_ms);
};

#endif // HAVENO_API_HPP_NEROSHOP
