#pragma once

#include <cmath>
#include <string_view>

namespace neroshop::catalog {

inline bool validPrice(double amount) {
    return std::isfinite(amount) && amount >= 0 && amount < 1e21;
}

// Rates are units per XMR. Zero is comparable without a quote.
inline bool matchesPrice(double amount, double from, double to, double low, double high) {
    if(!validPrice(amount)) return false;
    if(amount != 0) {
        if(!(from > 0 && to > 0) || !std::isfinite(from) || !std::isfinite(to)) return false;
        amount = (amount / from) * to;
        if(!std::isfinite(amount) || amount == 0) return false;
    }
    return (low < 0 || amount >= low) && (high < 0 || amount <= high);
}

inline bool matchesCondition(std::string_view condition, std::string_view choice) {
    if(choice == "Used") return condition == "Used" || condition.substr(0, 5) == "Used ";
    if(choice == "Refurbished/Renewed" && (condition == "Refurbished" || condition == "Renewed")) return true;
    return condition == choice;
}

inline bool matchesRating(int minimum, long long sum, int count) {
    return minimum <= 0 || (count > 0 && sum >= static_cast<long long>(minimum) * count);
}

// Unquoted currencies form separate groups after all comparable prices.
template<typename Currency>
bool priceBefore(const Currency& aCode, double a, int aPosition,
                 const Currency& bCode, double b, int bPosition, bool ascending) {
    if(aCode != bCode) return aCode < bCode;
    if(std::isfinite(a) != std::isfinite(b)) return std::isfinite(a);
    if(std::isfinite(a) && a != b) return ascending ? a < b : a > b;
    return aPosition < bPosition;
}

}
