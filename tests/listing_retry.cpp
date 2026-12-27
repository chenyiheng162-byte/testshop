// Run with python3 tests/listing_retry.py. Only the model handlers come from the app.
#include <cstdlib>
#include <iostream>
#include <iterator>
#include <map>
#include <set>
#include <string>
#include <vector>

using QString = std::string;
struct QByteArray : std::string {
    using std::string::string;
    bool isEmpty() const { return empty(); }
};
struct Keys : std::map<QString, int> {
    bool contains(const QString& key) const { return count(key); }
    bool isEmpty() const { return empty(); }
    void insert(const QString& key, int position) { (*this)[key] = position; }
    struct Cursor : const_iterator {
        Cursor(const_iterator it) : const_iterator(it) {}
        QString key() const { return (*this)->first; }
    };
    Cursor constBegin() const { return begin(); }
    Cursor constEnd() const { return end(); }
};
using QStringList = std::vector<QString>;
template<typename K, typename V> using QHash = Keys;
template<typename T> struct QVector : std::vector<T> {
    void operator<<(const T& value) { this->push_back(value); }
};
struct Missing : std::set<QString> {
    void remove(const QString& key) { erase(key); }
    bool isEmpty() const { return empty(); }
};
struct Timer {
    int delay = 0;
    bool isActive() const { return delay != 0; }
    void start(int ms) { delay = ms; }
    void stop() { delay = 0; }
};
struct ListingsLoader {
    static ListingsLoader* instance() { static ListingsLoader loader; return &loader; }
    std::map<QString, int> requests, viewers;
    QByteArray load(const QString& key) { ++requests[key]; ++viewers[key]; return {}; }
    void cancel(const QString& key) { --viewers[key]; }
};
struct ListingsModel {
    Keys positions, ratingListings;
    Missing missing;
    Timer retryTimer;
    std::size_t retryRound = 0;
    int visibleCount = 0;
    std::set<QString> rows;
    void beginResetModel() {}
    void endResetModel() {}
    void countChanged() {}
    void reload();
    bool active = true;
    std::vector<QString> index;
    auto findKeys() const { return index; }
    void setListing(const QString& key, const QByteArray&) { rows.insert(key); }
    QString findRow(const QString& key) { return key; }
    void removeRow(const QString& key) { rows.erase(key); }
    void setRating(const QString&, const QByteArray&) {}
    void onLoaded(const QString&, const QByteArray&, bool);
    void cancelAll();
    void scheduleRetry();
    void retryMissing();
    void tick() {
        if (retryTimer.isActive()) {
            retryTimer.stop();
            retryMissing();
        }
    }
};
#define emit
#include "handlers.inc"

#define CHECK(x) if (!(x)) { std::cerr << "FAIL " #x "\n"; return 1; }
int main() {
    ListingsModel model;
    auto& loader = *ListingsLoader::instance();
    model.index = {"early", "late", "ready"};
    model.reload();
    model.onLoaded("early", {}, true);  // Daemon answered before joining.
    model.onLoaded("late", {}, false);  // IPC timed out.
    model.onLoaded("ready", "item", false);
    model.onLoaded("unrelated", {}, true);
    CHECK(model.retryTimer.delay > 0)
    model.tick();
    CHECK(loader.requests["early"] == 2 && loader.requests["late"] == 2)
    CHECK(loader.requests["ready"] == 1 && !loader.requests.count("unrelated"))
    model.onLoaded("early", "item", false);
    model.onLoaded("late", {}, true);
    model.onLoaded("late", "item", false); // A different view already got it.
    CHECK(!model.retryTimer.isActive())
    model.tick();
    CHECK(model.rows.size() == 3 && loader.requests["late"] == 2)
    model.onLoaded("late", {}, false);
    CHECK(model.rows.count("late"))
    model.cancelAll();
    model.tick();
    CHECK(loader.requests["late"] == 2)
    for (auto& pair : loader.viewers) CHECK(pair.second == 0)

    model.index = {"trio"};
    model.reload();
    int clock = 0;
    while (clock < 293000) { // The provider recovers just before the next heartbeat.
        model.onLoaded("trio", {}, true);
        CHECK(model.retryTimer.delay > 0)
        clock += model.retryTimer.delay;
        model.tick();
        CHECK(loader.requests["trio"] <= 8)
    }
    model.onLoaded("trio", "item", false);
    CHECK(model.rows.count("trio") && !model.retryTimer.isActive())
    model.cancelAll();
    CHECK(loader.viewers["trio"] == 0)

    model.index.clear();
    model.reload(); // No index rows yet.
    model.tick();
    model.index = {"offline"};
    model.tick();
    CHECK(loader.requests["offline"] == 1)
    int elapsed = 0;
    for (int i = 0; i < 12; ++i) {
        model.onLoaded("offline", {}, true);
        elapsed += model.retryTimer.delay;
        model.tick();
    }
    CHECK(elapsed >= 240000 && loader.requests["offline"] < 12)
    model.cancelAll();
    CHECK(loader.viewers["offline"] == 0)
    model.active = false;
    model.index.clear();
    model.reload();
    CHECK(!model.retryTimer.isActive())
    std::cout << "Listing retry, late index, cancellation and backoff passed\n";
}
