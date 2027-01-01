import QtQuick 2.12
import QtTest 1.2
import "../../qml/components/ListingData.js" as ListingData

TestCase {
    name: "ListingData"

    function test_untrustedFields() {
        const backend = {
            isSupportedCurrency: function(code) { return code === "USD" },
            getDisplayNameByUserId: function() { return "<b>seller</b>\u202e" }
        }
        compare(ListingData.text("<b>name</b>" + "x".repeat(200), 160).length, 160)
        compare(ListingData.text(null, 80), "")
        compare(ListingData.seller({seller_id: "abc"}, backend), "<b>seller</b>")
        compare(ListingData.price({price: 0, currency: "USD"}, backend), 0)
        for (const price of [null, -1, NaN, Infinity, 1e300, "12"])
            verify(isNaN(ListingData.price({price: price, currency: "USD"}, backend)))
        verify(isNaN(ListingData.price({price: 5}, backend)))
    }
}
