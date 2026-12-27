// Exercise the page subscription without a Qt event loop or live requests.
#include <cassert>
#include <map>
#include <set>
#include <string>
#include <vector>

struct QString : std::string {
    using std::string::string;
    bool isEmpty() const { return empty(); }
};
using QByteArray = QString;
using QVariantMap = QString;
struct ListingsLoader {
    static ListingsLoader* instance() { static ListingsLoader loader; return &loader; }
    std::multiset<QString> wanted;
    QByteArray load(const QString& key) {
        wanted.insert(key);
        return key == "cached" ? "4" : "";
    }
    void cancel(const QString& key) {
        assert(wanted.count(key));
        wanted.erase(wanted.find(key));
    }
};
std::vector<QString> findRatingKeys(const QString& uuid) {
    assert(!uuid.empty());
    if (uuid == "first") return {"cached", "pending"};
    return {"other"};
}
bool parseRating(const QString&, const QByteArray& value, QVariantMap& rating) {
    if (value == "invalid") return false;
    rating = value;
    return true;
}
struct ProductRatings {
    struct Keys : std::set<QString> {
        bool contains(const QString& key) const { return count(key); }
    } keys;
    struct Ratings : std::map<QString, QVariantMap> {
        QVariantMap value(const QString& key) const { return count(key) ? at(key) : ""; }
        void insert(const QString& key, const QVariantMap& rating) { (*this)[key] = rating; }
        int remove(const QString& key) { return erase(key); }
    } entries;
    QString listingUuid;
    int changes = 0;
    void ratingsChanged() { ++changes; }
    ~ProductRatings();
    void cancel();
    void reload();
    bool update(const QString&, const QByteArray&);
    void onLoaded(const QString&, const QByteArray&, bool);
};
#define emit
#include "ratings.inc"

int main() {
    auto& wanted = ListingsLoader::instance()->wanted;
    {
        ProductRatings page;
        page.reload();
        assert(wanted.empty() && page.entries.empty());
        page.listingUuid = "first";
        page.reload();
        assert(wanted.size() == 2 && page.entries.at("cached") == "4");
        const int changes = page.changes;
        page.onLoaded("unrelated", "1", false);
        page.onLoaded("cached", "4", false);
        page.onLoaded("pending", "invalid", false);
        page.onLoaded("cached", "", false);
        assert(page.changes == changes && page.entries.size() == 1);
        page.onLoaded("pending", "5", false);
        assert(page.changes == changes + 1 && page.entries.size() == 2);
        page.onLoaded("pending", "3", false);
        assert(page.entries.at("pending") == "3");
        page.onLoaded("cached", "", true);
        assert(!page.entries.count("cached"));
        page.listingUuid = "second";
        page.reload();
        assert(wanted.size() == 1 && wanted.count("other") && page.entries.empty());
        page.onLoaded("pending", "2", false);
        assert(page.entries.empty());
        page.onLoaded("other", "5", false);
        assert(page.entries.size() == 1 && page.entries.at("other") == "5");
    }
    assert(wanted.empty());
}
