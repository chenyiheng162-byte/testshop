// Test only. Built in place of src/gui/main.cpp, so that it links the real ListingsModel, CatalogPageModel, ValueLoader
// and Client. A stand-in for neroshopd listens on the IPC port and decides what each listing answers and when.
// Run in a network namespace of its own: model_test NAME
#define private public // test only: to print what a model still waits for
#include "listings_model.hpp"
#undef private
#include "catalog_page_model.hpp"
#include "../neroshop_config.hpp"
#include "../core/protocol/transport/client.hpp"
#include "../../build/pb/message.pb.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QElapsedTimer>
#include <QTemporaryDir>
#include <sqlite3.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <atomic>
#include <functional>
#include <iostream>
#include <map>
#include <random>

Q_DECLARE_METATYPE(std::string)
using namespace neroshop;
static int failures = 0;
static void check(bool ok, const std::string& what) { std::cout << (ok ? "ok    " : "FAIL  ") << what << std::endl; if(!ok) ++failures; }

struct Reply { int ms = 0; bool found = true; };
struct Daemon {
    std::mutex m;
    std::map<std::string, std::string> values;
    std::function<Reply(const std::string&, bool local)> rule;
    std::map<std::string, int> local, remote;
    std::vector<std::string> remoteOrder;
    std::atomic<bool> down{false}; // closes every connection, as if neroshopd was gone
    int remoteNow = 0, remoteMost = 0;
    void reset() { std::scoped_lock l(m); local.clear(); remote.clear(); remoteOrder.clear(); remoteMost = 0; }
    int remotes() { std::scoped_lock l(m); return remoteOrder.size(); }
    int locals() { std::scoped_lock l(m); int n = 0; for(auto& [k, c] : local) n += c; return n; }
    void serve(int fd) {
        std::vector<uint8_t> buf; char tmp[65536];
        while(true) {
            size_t size;
            while((size = get_message_size(buf)) == 0 || size > buf.size()) {
                const ssize_t n = recv(fd, tmp, sizeof tmp, 0);
                if(n <= 0) { close(fd); return; }
                buf.insert(buf.end(), tmp, tmp + n);
            }
            DhtMessage q; q.ParseFromArray(buf.data(), size); buf.erase(buf.begin(), buf.begin() + size);
            if(down) { close(fd); return; }
            const auto& args = q.query().args();
            const std::string key = args.count("key") ? args.at("key") : "";
            const bool isLocal = args.count("local");
            Reply r; std::string value;
            {
                std::scoped_lock l(m);
                ++(isLocal ? local : remote)[key];
                if(!isLocal) { remoteOrder.push_back(key); remoteMost = std::max(remoteMost, ++remoteNow); }
                r = rule(key, isLocal);
                if(values.count(key)) value = values[key]; else r.found = false;
            }
            if(r.ms) std::this_thread::sleep_for(std::chrono::milliseconds(r.ms));
            DhtMessage a;
            if(r.found) { a.mutable_response()->set_version("1.0"); a.mutable_response()->set_tid(q.query().tid()); (*a.mutable_response()->mutable_response()->mutable_data())["value"] = value; }
            else { a.mutable_error()->set_code(1); a.mutable_error()->set_message("Key not found"); }
            const std::string d = a.SerializeAsString();
            if(!isLocal) { std::scoped_lock l(m); --remoteNow; }
            if(send(fd, d.data(), d.size(), MSG_NOSIGNAL) < 0) { close(fd); return; }
        }
    }
    void start() {
        const int s = socket(AF_INET, SOCK_STREAM, 0); int on = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
        sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(NEROSHOP_IPC_DEFAULT_PORT); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if(bind(s, reinterpret_cast<sockaddr *>(&a), sizeof a) || listen(s, 64)) { std::cout << "FAIL  cannot listen\n"; exit(2); }
        std::thread([this, s] { while(true) { const int c = accept(s, nullptr, nullptr); std::thread([this, c] { serve(c); }).detach(); } }).detach();
    }
} node;

static sqlite3 * db = nullptr;
static void sql(const std::string& s) { char * e = nullptr; if(sqlite3_exec(db, s.c_str(), nullptr, nullptr, &e)) { std::cout << "FAIL  sql " << e << "\n"; exit(2); } }
static std::string keyOf(int i) { char b[65]; snprintf(b, sizeof b, "%064x", i + 0x1000); return b; }
static int indexOf(const std::string& k) { return std::stoi(k.substr(56), nullptr, 16) - 0x1000; }
static std::string uuidOf(int i) { char b[37]; snprintf(b, sizeof b, "00000000-0000-4000-8000-%012x", i); return b; }
// Listing n-1 is the newest one, so the newest come last in search order
static std::string listing(int i, const std::string& name = "", double price = 1) {
    const auto date = QDateTime::fromSecsSinceEpoch(1700000000 + i * 60, Qt::UTC).toString("yyyy-MM-ddTHH:mm:ss.zzzZ").toStdString();
    return R"({"metadata":"listing","id":")" + uuidOf(i) + R"(","seller_id":"s","quantity":3,"price":)" + std::to_string(price) + R"(,"currency":"XMR","condition":"New","date":")" + date
        + R"(","product":{"name":")" + (name.empty() ? "item " + std::to_string(i) : name) + R"(","description":"d","category":"Books"}})";
}
static void fill(int n) {
    sql("BEGIN; DELETE FROM mappings;");
    for(int i = 0; i < n; ++i) {
        node.values[keyOf(i)] = listing(i);
        sql("INSERT INTO mappings VALUES('item " + std::to_string(i) + "','" + keyOf(i) + "','listing'),('" + (i % 2 ? "Books" : "Electronics") + "','" + keyOf(i) + "','listing');");
    }
    sql("COMMIT;");
}
static bool until(const std::function<bool()>& f, int ms) {
    QElapsedTimer t; t.start();
    while(t.elapsed() < ms) { if(f()) return true; QCoreApplication::processEvents(QEventLoop::AllEvents, 5); std::this_thread::sleep_for(std::chrono::microseconds(200)); }
    return f();
}
static void wait(int ms) { until([] { return false; }, ms); }
struct Model : ListingsModel {
    Model(int limit, int sorting, const QString& term = "") {
        setProperty("limit", limit); setProperty("sorting", sorting); setProperty("searchTerm", term); setProperty("hideIllicit", false);
        componentComplete();
    }
    QStringList names() const { QStringList out; for(int i = 0; i < getCount(); ++i) out << get(i)["product_name"].toString(); return out; }
};
static const int NONE = static_cast<int>(EnumWrapper::Sorting::SortNone), RECENT = static_cast<int>(EnumWrapper::Sorting::SortByMostRecent);
static const auto offline = [](int ms) { return Reply{ms, false}; };

// Home asks for 10,000 local listings. A search for the last one must not wait for them.
static void searchFirst() {
    fill(10000); node.rule = [](const std::string&, bool) { return Reply{1, true}; };
    Model home(6, RECENT);
    QElapsedTimer t; t.start();
    Model search(-1, NONE, "9990");
    check(until([&] { return search.getCount() == 1; }, 5000), "the search has its result");
    std::cout << "INFO  search result after " << t.elapsed() << " ms, home has asked for " << node.locals() << "\n";
    check(t.elapsed() < 500, "it came before the home page was done");
    // A catalog that opens and closes again must not leave its 10,000 requests in front of the next search
    { Model all(-1, NONE); wait(30); }
    t.restart(); Model again(-1, NONE, "9991");
    check(until([&] { return again.getCount() == 1; }, 5000) && t.elapsed() < 500, "nor for a catalog that was closed (" + std::to_string(t.elapsed()) + " ms)");
    check(until([&] { return home.names() == QStringList{"item 9999", "item 9998", "item 9997", "item 9996", "item 9995", "item 9994"}; }, 60000), "home ends with the newest six");
    wait(500); int twice = 0; for(auto& [k, n] : node.local) twice += n > 2;
    check(twice == 0, "no listing was asked for again and again");
}
// The first sellers are offline. They must not hold up the ones that are not, nor a search.
static void offlineFirst(int n) {
    fill(200);
    node.rule = [n](const std::string& k, bool local) { const int i = indexOf(k); return local ? Reply{1, i >= 100} : i < n ? offline(5000) : Reply{50, true}; };
    Model home(6, RECENT); QElapsedTimer t; t.start();
    until([&] { return home.getCount() >= 6; }, 60000);
    std::cout << "INFO  " << n << " offline, half of the rest on our own node: six after " << t.elapsed() << " ms\n";
    check(t.elapsed() < 1500, "listings on our own node do not wait for offline sellers");
    until([&] { return node.remoteMost >= 5; }, 2000);
    QElapsedTimer s; s.start(); Model search(-1, NONE, "50"); // item 50 is remote
    check(until([&] { return search.getCount() == 1; }, 20000) && s.elapsed() < 1500, "a search gets through to other nodes (" + std::to_string(s.elapsed()) + " ms)");
    check(node.remoteMost <= 12, "at most twelve wait for other nodes");
}
// No peers at first, then everybody is there. A search gives at most 1,000 results (NEROSHOP_MAX_SEARCH_RESULTS, on main
// too), a category has no limit. What arrives late has to be the same as with the network up from the start.
static void lateNetwork() {
    fill(10000); std::atomic<bool> up{true};
    node.rule = [&](const std::string&, bool local) { return local ? Reply{0, false} : Reply{1, up.load()}; };
    QStringList searched, category;
    auto keys = [](const ListingsModel& m) { QStringList out; for(int i = 0; i < m.getCount(); ++i) out << m.get(i)["key"].toString(); return out; };
    struct Category : ListingsModel { Category() { setProperty("categoryId", 7); setProperty("hideIllicit", false); componentComplete(); } }; // Books
    {
        Model books(-1, NONE, "Books"); Category all;
        until([&] { return books.getCount() >= 1000 && all.getCount() >= 5000; }, 60000); wait(1000); searched = keys(books); category = keys(all);
    }
    check(searched.size() == 1000 && category.size() == 5000, "network up from the start: " + std::to_string(searched.size()) + " found, " + std::to_string(category.size()) + " in the category");
    // New listings with the same terms, so that nothing is known from before
    sql("BEGIN; DELETE FROM mappings;");
    for(int i = 0; i < 10000; ++i) { const int k = i + 20000; node.values[keyOf(k)] = listing(k); sql("INSERT INTO mappings VALUES('item " + std::to_string(i) + "','" + keyOf(k) + "','listing'),('" + (i % 2 ? "Books" : "Electronics") + "','" + keyOf(k) + "','listing');"); }
    sql("COMMIT;"); for(QStringList * l : { &searched, &category }) for(QString& k : *l) k = QString::fromStdString(keyOf(indexOf(k.toStdString()) + 20000));
    up = false; node.reset();
    Model home(6, RECENT); Model books(-1, NONE, "Books"); Category all;
    check(until([&] { return node.remotes() >= 10000; }, 60000), "everything was asked for once");
    wait(200); check(!books.getCount() && !all.getCount(), "nothing without a network"); up = true; QElapsedTimer t; t.start();
    check(until([&] { return home.getCount() == 6; }, 60000), "home fills up"); std::cout << "INFO  home after " << t.elapsed() << " ms\n";
    check(until([&] { return books.getCount() == searched.size(); }, 60000), "the search is complete"); std::cout << "INFO  search after " << t.elapsed() << " ms\n";
    check(until([&] { return all.getCount() == category.size(); }, 60000), "the category is complete"); std::cout << "INFO  category after " << t.elapsed() << " ms\n";
    check(until([&] { return home.names().value(0) == "item 29999" && home.names().value(5) == "item 29994"; }, 60000), "home ends with the newest six");
    wait(1000); for(auto [n, m] : { std::pair<const char *, ListingsModel *>{"home", &home}, {"search", &books}, {"category", &all} })
        std::cout << "INFO  " << n << ": " << m->rows.size() << " rows, missing " << m->missing.size() << ", retrying " << m->retrying.size() << "\n";
    check(keys(books) == searched && keys(all) == category, "the same listings in the same order, each once");
    check(QSet<QString>(category.begin(), category.end()).size() == category.size(), "no key twice");
}
// 10,000 listings, almost all sellers offline: how much more is asked for
static void mostlyOffline(int percentOnline) {
    fill(10000); node.rule = [=](const std::string& k, bool local) { return local ? Reply{0, false} : Reply{1, (indexOf(k) * 7919) % 100 < percentOnline}; };
    int found = 0; for(int i = 0; i < 10000; ++i) found += (i * 7919) % 100 < percentOnline;
    Model all(-1, NONE);
    until([&] { return node.remotes() >= 10000; }, 60000); wait(500);
    // Those that answer do so at once, so whatever is missing now stays missing
    check(all.getCount() == found, "the others are there"); node.reset();
    wait(330000);
    int most = 0; for(auto& [k, n] : node.remote) most = std::max(most, n);
    std::cout << "INFO  " << percentOnline << "% online: " << node.remotes() << " more requests in 330 s, at most " << most << " for one listing\n";
    check(node.remotes() == 7 * 24, "seven rounds of 24"); check(most == 1, "never the same one twice while others wait");
    node.reset(); wait(100000); check(node.remotes() == 0, "then it stops");
}
// A new query or closing the page ends the retries of the old one
static void cancelled() {
    fill(300); node.rule = [](const std::string&, bool local) { return local ? Reply{0, false} : offline(300); };
    auto * model = new Model(-1, NONE, "Books");
    until([&] { return node.remotes() >= 150; }, 60000); wait(500); node.reset();
    check(until([&] { return node.remotes() > 0; }, 10000), "a retry has started");
    model->setProperty("searchTerm", "Electronics"); wait(50); node.reset(); wait(600);
    int old = 0; for(auto& [k, n] : node.remote) old += indexOf(k) % 2;
    check(old == 0, "nothing more is asked for the old search"); check(node.remotes() > 0, "the new search runs");
    until([&] { return node.remotes() >= 145; }, 60000); wait(500); node.reset(); until([&] { return node.remotes() > 0; }, 10000);
    delete model; wait(400); node.reset(); wait(15000);
    check(node.remotes() == 0 && node.locals() == 0, "nothing is asked for after the page is gone");
}
// The page that is open stays where it is while missing listings come back
static void steadyPage() {
    fill(100); std::atomic<bool> up{false};
    node.rule = [&](const std::string& k, bool local) { return local ? Reply{0, false} : Reply{1, indexOf(k) % 3 != 0 || up.load()}; };
    Model all(-1, NONE); CatalogPageModel page; page.setSourceModel(&all);
    until([&] { return node.remotes() >= 100; }, 10000); wait(100);
    auto shown = [&] { QStringList out; for(int i = 0; i < page.rowCount(); ++i) out << page.data(page.index(i), ListingsModel::ModelDataRole).toMap()["product_name"].toString(); return out; };
    page.setCurrentPage(2); const QStringList before = shown(); int resets = 0;
    QObject::connect(&page, &QAbstractItemModel::modelReset, &page, [&] { ++resets; });
    up = true; check(until([&] { return all.getCount() == 100; }, 20000), "the missing third came back"); wait(50);
    const QStringList after = shown();
    std::cout << "INFO  page 2 began with " << before.first().toStdString() << ", now " << after.first().toStdString() << "\n";
    check(page.currentPage() == 2 && page.total() == 100 && page.pageCount() == 5, "still on page 2, new total");
    check(after.first() == before.first() && after.size() == 24, "the same listing is still at the top"); check(resets == 0, "the cards were not made again");
    page.setCurrentPage(1); check(shown().first() == "item 0", "page 1 has all of them");
    page.setCurrentPage(3); check(shown().first() == "item 48", "and so has page 3");
}
// Random answers, removals, changes and reloads. Rows must stay unique and in order.
static void churn() {
    fill(120); std::mt19937 rng(7);
    sql("INSERT INTO mappings VALUES('" + uuidOf(5) + "','" + std::string(64, 'a') + "','product_rating')");
    node.values[std::string(64, 'a')] = R"({"metadata":"product_rating","rater_id":"r","comments":"c","signature":"s","stars":4})";
    std::atomic<int> percent{60};
    // an answer from our own node, so that a later miss counts as lost
    node.rule = [&](const std::string& k, bool local) { if(k[0] == 'a') return Reply{0, true}; const bool on = static_cast<int>(rng() % 100) < percent; return Reply{0, on && local}; };
    Model all(-1, RECENT); Model six(6, RECENT);
    bool ok = true, ratingBack = true;
    for(int round = 0; round < 40; ++round) {
        percent = round % 4 == 3 ? 100 : 40;
        if(round % 5 == 4) { std::scoped_lock l(node.m); for(int i = 0; i < 120; ++i) node.values[keyOf(i)] = listing(i, round % 2 ? "" : "changed " + std::to_string(i)); }
        Model other(-1, NONE); wait(120); // asks for the same listings, and everybody hears the answers
        for(Model * m : { &all, &six, &other }) {
            QSet<QString> seen; qint64 before = LLONG_MAX;
            for(int i = 0; i < m->getCount(); ++i) {
                const auto l = m->get(i); if(seen.contains(l["key"].toString())) ok = false; seen << l["key"].toString();
                const qint64 d = QDateTime::fromString(l["date"].toString(), Qt::ISODateWithMs).toMSecsSinceEpoch();
                if(m != &other) { if(d > before) ok = false; before = d; }
            }
        }
        if(six.getCount() > 6) ok = false;
        if(percent == 100) {
            for(int i = 0; i < all.getCount(); ++i) if(all.get(i)["key"].toString().toStdString() == keyOf(5)) {
                until([&] { return !all.data(all.index(i), ListingsModel::RatingsRole).toList().isEmpty(); }, 1000);
                if(all.data(all.index(i), ListingsModel::RatingsRole).toList().size() != 1) ratingBack = false;
            }
        }
    }
    check(ok, "rows are unique and in order through 40 rounds"); check(ratingBack, "a listing that comes back has its review again");
    percent = 100; { Model other(-1, NONE); wait(1500); }
    check(all.getCount() == 120 && six.getCount() == 6, "all of them in the end (" + std::to_string(all.getCount()) + ")");
}
// The first announcements arrive after the page opened
static void lateIndex() {
    fill(0); node.rule = [](const std::string&, bool) { return Reply{0, true}; };
    Model home(6, RECENT); Model word(-1, NONE, "Books"); wait(500); check(home.getCount() == 0, "empty at first"); fill(20);
    check(until([&] { return home.getCount() == 6 && word.getCount() == 10; }, 15000), "both find them without a new search");
}

// The same query again, a changed listing and another order: the rows stay in place
static void refresh() {
    fill(100); node.rule = [](const std::string&, bool) { return Reply{0, true}; };
    Model all(-1, NONE); CatalogPageModel page; page.setSourceModel(&all);
    check(until([&] { return all.getCount() == 100 && page.rowCount() == 24; }, 10000), "100 listings"); wait(100);
    int resets = 0, gone = 0, least = 100, changed = 0;
    for(QAbstractItemModel * m : { static_cast<QAbstractItemModel *>(&all), static_cast<QAbstractItemModel *>(&page) }) {
        QObject::connect(m, &QAbstractItemModel::modelReset, m, [&] { ++resets; });
        QObject::connect(m, &QAbstractItemModel::rowsRemoved, m, [&] { ++gone; });
    }
    QObject::connect(&all, &ListingsModel::countChanged, &all, [&] { least = std::min(least, all.getCount()); });
    QObject::connect(&page, &QAbstractItemModel::dataChanged, &page, [&](const QModelIndex& a, const QModelIndex& b) { changed += b.row() - a.row() + 1; });
    const QStringList before = all.names(); emit all.queryChanged(); wait(1500);
    check(!resets && !gone && least == 100 && all.names() == before, "a refresh with the same result changes nothing");
    check(changed == 0, "no card was painted again (" + std::to_string(changed) + ")");
    { std::scoped_lock l(node.m); node.values[keyOf(3)] = listing(3, "another name"); }
    { Model other(-1, NONE); wait(1500); }
    check(all.names().value(3) == "another name" && !resets && !gone && changed == 1, "one changed listing, one changed card (" + std::to_string(changed) + ")");
    all.setProperty("sorting", RECENT); wait(100);
    check(all.names().value(0) == "item 99" && !resets && !gone && all.getCount() == 100, "sorting keeps the cards");
    all.setProperty("searchTerm", "Books"); check(until([&] { return all.getCount() == 50; }, 5000), "a smaller result"); wait(100);
    check(all.names().value(0) == "item 99" && all.names().value(49) == "item 1" && page.total() == 50 && page.rowCount() == 24, "in the right order");
}
// neroshopd goes away while listings come from other nodes, then it is back
static void reconnect() {
    fill(300); node.rule = [](const std::string&, bool local) { return local ? Reply{0, false} : Reply{20, true}; };
    Model all(-1, NONE); until([&] { return all.getCount() >= 40; }, 20000); node.down = true; wait(4000);
    const int then = all.getCount(); node.down = false; QElapsedTimer t; t.start();
    check(then < 300, "it stopped at " + std::to_string(then));
    check(until([&] { return all.getCount() == 300; }, 30000), "all of them arrive after it is back"); std::cout << "INFO  after " << t.elapsed() << " ms\n";
}

int main(int argc, char ** argv) {
    QTemporaryDir root; qputenv("XDG_CONFIG_HOME", root.path().toUtf8()); qputenv("HOME", root.path().toUtf8());
    QCoreApplication app(argc, argv); app.setApplicationName("neroshop");
    qRegisterMetaType<std::string>();
    const QString dir = QString::fromStdString(get_default_database_path()); QDir().mkpath(dir);
    sqlite3_open((dir + "/" + NEROSHOP_DATABASE_FILENAME).toUtf8().constData(), &db); sqlite3_busy_timeout(db, 5000);
    sql("PRAGMA journal_mode=WAL; CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\");");
    node.rule = [](const std::string&, bool) { return Reply{}; }; node.start();
    const std::map<std::string, std::function<void()>> all = { {"search-first", searchFirst}, {"offline-4", [] { offlineFirst(4); }}, {"offline-12", [] { offlineFirst(12); }},
        {"late-network", lateNetwork}, {"mostly-offline-5", [] { mostlyOffline(5); }}, {"mostly-offline-0", [] { mostlyOffline(0); }}, {"cancelled", cancelled},
        {"steady-page", steadyPage}, {"churn", churn}, {"late-index", lateIndex}, {"refresh", refresh}, {"reconnect", reconnect} };
    const std::string name = argc > 1 ? argv[1] : "";
    if(!all.count(name)) { for(auto& [n, f] : all) std::cout << n << "\n"; return 0; }
    std::cout << "== " << name << std::endl; all.at(name)();
    std::cout << "== " << name << (failures ? " FAILED" : " passed") << std::endl;
    std::_Exit(failures != 0);
}
