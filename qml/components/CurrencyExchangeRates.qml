pragma Singleton

import QtQuick 2.12
import neroshop 1.0

QtObject {
    function getPrice(from, to) {
        let reevaluate = CurrencyExchangeRatesProvider.reevaluate;
        return CurrencyExchangeRatesProvider.getPrice(from, to);
    }

    function getXmrPrice(currency) {
        if (currency && currency.toUpperCase() === "XMR") return 1
        const rate = getPrice("XMR", currency)
        return rate > 0 && isFinite(rate) ? rate : 0
    }

    // An unavailable quote is different from an explicitly free listing.
    function convertToXmr(amount, currency) {
        if (amount === 0) return 0
        const rate = getXmrPrice(currency)
        return rate > 0 && isFinite(amount / rate) ? amount / rate : null
    }

    function convertFromXmr(amount, currency) {
        if (amount === 0) return 0
        const rate = getXmrPrice(currency)
        return rate > 0 && isFinite(amount * rate) ? amount * rate : null
    }
}
