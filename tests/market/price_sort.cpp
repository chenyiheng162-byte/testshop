#include <algorithm>
#include <cassert>
#include <cctype>
#include <cstdlib>
#include <cmath>
#include <iostream>
#include <limits>
#include <map>
#include <string>
#include <vector>

struct EnumWrapper { enum class Sorting { SortByPriceLowest, SortByPriceHighest,
    SortByMostRecent, SortByOldest, SortByAlphabeticalOrder }; };
namespace Qt { enum { CaseInsensitive }; }
struct QString : std::string {
    using std::string::string;
    bool isEmpty() const { return empty(); }
    QString toUpper() const {
        auto result = *this;
        for (char& ch : result) ch = std::toupper(static_cast<unsigned char>(ch));
        return result;
    }
    static int compare(const QString& a, const QString& b, int) { return a.std::string::compare(b); }
};
struct Value {
    double number;
    QString text;
    double toDouble() const { return number; }
    QString toString() const { return text; }
    bool operator!=(const Value& other) const { return number != other.number; }
};
struct Listing : std::map<std::string, Value> {
    using map::map;
    const Value& operator[](const std::string& key) const { return at(key); }
};
struct CurrencyExchangeRatesProvider {
    double rate = 0;
    std::map<QString, int> calls;
    static CurrencyExchangeRatesProvider* instance() { static CurrencyExchangeRatesProvider p; return &p; }
    double getPrice(const QString& from, const QString& to) {
        assert(from == "XMR" && (to == "USD" || to == "EUR"));
        ++calls[to];
        return to == "USD" ? rate : 0.0;
    }
};
struct QModelIndex {};
#define emit
struct ListingsModel {
    struct Row {
        int position;
        Listing listing;
        int date = 0;
        double amount = 0;
        QString unconvertedCurrency;
    };
    struct Rows : std::vector<Row> {
        using vector::operator=;
        void insert(int index, const Row& row) { vector::insert(begin() + index, row); }
    } rows;
    int limit = -1, visibleCount = 0;
    void beginRemoveRows(QModelIndex, int, int) {}
    void endRemoveRows() {}
    void beginInsertRows(QModelIndex, int, int) {}
    void endInsertRows() {}
    void countChanged() {}
    void insertRow(Row row);
    std::map<QString, double> priceRates;
    int sorting = 0, resets = 0;
    void beginResetModel() { ++resets; }
    void endResetModel() {}
    bool sortsByPrice() const;
    void updatePrice(Row&);
    void sort();
    bool isBefore(const Row&, const Row&) const;
};
#include "sort.inc"

int main() {
    ListingsModel model;
    auto row = [](char id, const QString& currency, double price) {
        return ListingsModel::Row{id, {{"currency",{0,currency}}, {"price",{price,{}}},
            {"price_xmr",{currency == "XMR" ? price : 0,{}}}}};
    };
    model.rows = {row('A',"USD",300), row('B',"XMR",0.25), row('C',"usd",20),
                  row('D',"XMR",0), row('E',"USD",20)};
    auto* provider = CurrencyExchangeRatesProvider::instance();
    auto check = [&](double rate, bool ascending, std::string expected) {
        provider->rate = rate;
        provider->calls.clear();
        model.sorting = static_cast<int>(ascending ? EnumWrapper::Sorting::SortByPriceLowest :
            EnumWrapper::Sorting::SortByPriceHighest);
        model.sort();
        std::string order;
        for (const auto& item : model.rows) order += char(item.position);
        std::cerr << "Expected " << expected << ", got " << order << '\n';
        if (order != expected) std::exit(1);
        assert(provider->calls["USD"] == 1);
        assert(provider->calls["EUR"] == (model.rows.size() > 5 ? 1 : 0));
    };
    check(200, true, "DCEBA");
    check(200, false, "ABCED");
    check(50, true, "DBCEA");
    check(0, false, "BDACE");
    check(std::numeric_limits<double>::quiet_NaN(), true, "DBCEA");
    model.rows.push_back(row('F',"EUR",99));
    model.rows.push_back(row('G',"EUR",0));
    check(200, false, "ABCEDGF");
    check(0, true, "DGBFCEA");
    check(std::numeric_limits<double>::infinity(), false, "BDGFACE");
    check(200, true, "DGCEBAF");
    const int resets = model.resets;
    check(200, true, "DGCEBAF");
    assert(model.resets == resets);

    // An item arriving between updates must use the same rates as its neighbors.
    provider->rate = 50;
    model.visibleCount = int(model.rows.size());
    model.insertRow(row('H',"USD",40));
    assert(model.rows.at(4).position == 'H' && provider->calls["USD"] == 1);
    check(50, true, "DGBCEHAF");
    check(50, false, "AHCEBDGF");
    model.rows.push_back(row('I',"",0.1));
    check(-1, true, "DGBIFCEHA");
    model.sorting = int(EnumWrapper::Sorting::SortByOldest);
    provider->calls.clear();
    model.sort();
    assert(provider->calls.empty() && model.rows.front().position == 'A');
}
