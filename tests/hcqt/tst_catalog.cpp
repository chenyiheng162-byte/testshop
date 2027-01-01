#include "catalog_page_model.hpp"
#include "currency_rate_provider.hpp"
#include "listings_model.hpp"
#include "services.hpp"

#include <QAbstractItemModelTester>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQmlError>
#include <QQuickItem>
#include <QQuickView>
#include <QPixmap>
#include <QThread>
#include <QtTest>
#include <memory>
#include <thread>

using namespace neroshop;
using IDs = QVector<int>;
using Tester = QAbstractItemModelTester;
constexpr auto report = Tester::FailureReportingMode::QtTest;

static void sql(const QString &command) {
    if(sqlite3_exec(fixture::database, command.toUtf8().constData(), nullptr, nullptr, nullptr) != SQLITE_OK)
        qFatal("Fixture SQL: %s", sqlite3_errmsg(fixture::database));
}

static QString key(int i) { return "k" + QString::number(i); }
static QString review(int i) { return "r" + QString::number(i); }

static QByteArray listing(int i, QJsonValue price, QString unit = "USD") {
    const QString condition = i % 2 ? "New" : (i % 4 ? "Used" : "Used Good");
    return QJsonDocument(QJsonObject{
        {"metadata", "listing"}, {"id", key(i)}, {"seller_id", "Seller"},
        {"condition", condition}, {"price", price}, {"currency", unit},
        {"quantity", i % 3 ? 2 : 0}, {"date", "2025-01-01T00:00:00.000Z"},
        {"product", QJsonObject{{"name", "Item " + QString::number(i)},
                                 {"description", "Sample"}, {"category", "Electronics"}}}
    }).toJson(QJsonDocument::Compact);
}

static QByteArray rating(double stars) {
    return QJsonDocument(QJsonObject{
        {"metadata", "product_rating"}, {"rater_id", "Buyer"}, {"signature", "sample"},
        {"comments", "Review"}, {"stars", stars}
    }).toJson(QJsonDocument::Compact);
}

static IDs range(int first, int last) {
    IDs result;
    for(int i = first; i <= last; ++i) result.append(i);
    return result;
}

static void seed(int count = 28) {
    for(int i = 1; i <= count; ++i) {
        sql(QString("INSERT INTO mappings VALUES('k%1','Electronics','listing'),"
                    "('r%1','k%1','product_rating')").arg(i));
        fixture::cache.insert(key(i), listing(i, i));
        fixture::cache.insert(review(i), rating(1 + i % 5));
    }
}

static void reply(const QString &id, const QByteArray &value, bool lost = false) {
    emit ListingsLoader::instance()->loaded(id, value, lost);
}

static void quote(double usd) {
    fixture::rates["USD"] = usd;
    emit CurrencyExchangeRatesProvider::instance()->ratesUpdated();
}

static IDs ids(const QAbstractItemModel &model) {
    IDs result;
    for(int i = 0; i < model.rowCount(); ++i) {
        const auto item = model.index(i, 0).data(ListingsModel::ModelDataRole).toMap();
        result.append(item.value("key").toString().mid(1).toInt());
    }
    return result;
}

struct Chain {
    ListingsModel source;
    CatalogFilterModel filter;
    CatalogPageModel page;
    Tester sourceTester{&source, report};
    Tester filterTester{&filter, report};
    Tester pageTester{&page, report};

    Chain() {
        filter.setSourceModel(&source);
        filter.setProperty("currency", "USD");
        page.setSourceModel(&filter);
        source.componentComplete();
    }

    // Check the unassisted timer refresh before any call to setCurrentPage.
    void current(const IDs &all, int number) {
        qInfo() << "expected" << all << "page" << number << "current filter" << ids(filter)
                << "current page" << ids(page);
        QTRY_COMPARE(ids(filter), all);
        QTRY_COMPARE(page.total(), all.size());
        QCOMPARE(page.pageSize(), 24);
        QCOMPARE(page.pageCount(), (all.size() + 23) / 24);
        QCOMPARE(page.currentPage(), number);
        const IDs slice = number ? all.mid((number - 1) * 24, 24) : IDs{};
        QTRY_COMPARE(ids(page), slice);
        QCOMPARE(page.rowCount(), slice.size());
        QVERIFY(!page.index(-1, 0).isValid());
        QVERIFY(!page.index(page.rowCount(), 0).isValid());
    }

    void pages(const IDs &all) {
        current(all, all.isEmpty() ? 0 : 1);
        IDs seen;
        for(int p = 1; p <= (all.size() + 23) / 24; ++p) {
            page.setCurrentPage(p);
            current(all, p);
            seen += ids(page);
        }
        QCOMPARE(seen, all);
        page.setCurrentPage(1);
    }

    void used(bool enabled) {
        QVERIFY(filter.setProperty("conditions", enabled ? QStringList{"Used"} : QStringList{}));
    }
    void prices(int low, int high) {
        QVERIFY(filter.setProperty("minimumPrice", low));
        QVERIFY(filter.setProperty("maximumPrice", high));
    }
    void sort(EnumWrapper::Sorting value) {
        QVERIFY(source.setProperty("sorting", int(value)));
    }
};

class PageContext : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool logged MEMBER logged CONSTANT)
public:
    bool logged = false;
    Q_INVOKABLE bool hasFavorited(const QString &) const { return true; }
    Q_INVOKABLE bool getBool(const QString &) const { return true; }
    Q_INVOKABLE QString getString(const QString &name) const {
        return name == "theme" ? "DefaultDark" : "USD";
    }
    Q_INVOKABLE QString getDisplayNameByUserId(const QString &id) const { return id; }
    Q_INVOKABLE bool isSupportedCurrency(const QString &code) const {
        return code == "USD" || code == "XMR";
    }
    Q_INVOKABLE QString getCurrencySign(const QString &) const { return "$"; }
    Q_INVOKABLE int getCurrencyDecimals(const QString &code) const { return code == "XMR" ? 12 : 2; }
    Q_INVOKABLE QVariantList getCategoryList(bool) const {
        return {QVariantMap{{"name", "Electronics"}, {"id", 2}}};
    }
    Q_INVOKABLE int getCategoryProductCount(int) const { return 28; }
    Q_INVOKABLE int getProductStarCount(const QVariantList &values) const { return values.size(); }
    Q_INVOKABLE double getProductAverageStars(const QVariantList &values) const {
        double sum = 0;
        for(const auto &v : values) sum += v.toMap().value("stars").toInt();
        return values.isEmpty() ? 0 : sum / values.size();
    }
signals:
    void userChanged();
    void userLogged();
};

static QQuickItem *firstCard(QQuickItem *root) {
    if(!root) return nullptr;
    if(root->isVisible() && root->property("listingKey").toString() == key(1)
       && root->property("favorited").isValid()) return root;
    for(auto *child : root->childItems())
        if(auto *card = firstCard(child)) return card;
    return nullptr;
}

class CatalogTest : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() {
        qmlRegisterType<ListingsModel>("neroshop.ListingsModel", 1, 0, "ListingsModel");
        qmlRegisterType<CatalogFilterModel>("neroshop.ListingsModel", 1, 0, "CatalogFilterModel");
        qmlRegisterType<CatalogPageModel>("neroshop.ListingsModel", 1, 0, "CatalogPageModel");
        qmlRegisterUncreatableType<EnumWrapper>("neroshop.Enums", 1, 0, "Enum", "Enums only");
        qmlRegisterSingletonType<CurrencyExchangeRatesProvider>(
            "neroshop", 1, 0, "CurrencyExchangeRatesProvider", &CurrencyExchangeRatesProvider::qmlInstance);
        qmlRegisterSingletonType(QUrl("qrc:/qml/components/CurrencyExchangeRates.qml"),
                                 "neroshop.CurrencyExchangeRates", 1, 0, "CurrencyExchangeRates");
        QCOMPARE(sqlite3_open(":memory:", &fixture::database), SQLITE_OK);
        sql("CREATE TABLE mappings(key TEXT, search_term TEXT, content TEXT)");
    }

    void init() {
        sql("DELETE FROM mappings");
        fixture::cache.clear();
        fixture::reads.clear();
        fixture::rates.clear();
    }

    void cleanupTestCase() {
        QCOMPARE(sqlite3_close(fixture::database), SQLITE_OK);
    }

    void filters() {
        seed();
        Chain c;
        const auto all = range(1, 28);
        c.pages(all);
        c.used(true);
        c.pages({2,4,6,8,10,12,14,16,18,20,22,24,26,28});
        c.used(false);
        c.prices(2, 27);
        c.pages(range(2, 27));
        c.prices(4, 24);
        c.pages(range(4, 24));
        c.prices(-1, -1);
        QVERIFY(c.filter.setProperty("inStockOnly", true));
        c.pages({1,2,4,5,7,8,10,11,13,14,16,17,19,20,22,23,25,26,28});
        QVERIFY(c.filter.setProperty("inStockOnly", false));
        QVERIFY(c.filter.setProperty("minimumRating", 4));
        c.pages({3,4,8,9,13,14,18,19,23,24,28});
        for(int i : all) QTRY_COMPARE(fixture::reads.value(review(i)), 1);
        c.used(true);
        c.prices(4, 24);
        c.pages({4,8,14,18,24});
        QVERIFY(c.filter.setProperty("inStockOnly", true));
        c.pages({4,8,14});
        c.prices(9, 9);
        c.pages({});
        c.used(false);
        c.prices(-1, -1);
        QVERIFY(c.filter.setProperty("minimumRating", 0));
        QVERIFY(c.filter.setProperty("inStockOnly", false));
        c.pages(all);
    }

    void pageBoundaries() {
        seed();
        fixture::cache.remove(key(1));
        Chain c;
        c.pages(range(2, 28));
        c.page.setCurrentPage(99);
        c.current(range(2, 28), 2);
        QPersistentModelIndex kept(c.page.index(0, 0)); // k26
        reply(key(1), listing(1, 1));
        c.current(range(1, 28), 2);
        QCOMPARE(kept.row(), 1);
        reply(key(1), {}, true);
        c.current(range(2, 28), 2);
        QCOMPARE(kept.row(), 0);
        reply(key(1), listing(1, 1));
        c.current(range(1, 28), 2);
        for(int i = 28; i >= 26; --i) {
            reply(key(i), {}, true);
            c.current(range(1, i - 1), 2);
        }
        QVERIFY(!kept.isValid());
        reply(key(25), {}, true);
        reply(key(25), listing(25, 25));
        c.current(range(1, 25), 2);
        reply(key(25), {}, true);
        c.pages(range(1, 24));
        c.page.setCurrentPage(-10);
        QCOMPARE(c.page.currentPage(), 1);
    }

    void lateRatings() {
        seed(1);
        sql("INSERT INTO mappings VALUES('other','k1','product_rating')");
        fixture::cache.remove(review(1));
        Chain c;
        QVERIFY(c.filter.setProperty("minimumRating", 4));
        c.pages({});
        QTRY_COMPARE(fixture::reads.value("other"), 1);
        QCOMPARE(fixture::reads.value(review(1)), 1);

        // Emit on a worker as in the IPC callback. Only the GUI thread may
        // touch model state. No event delivery until the worker has joined.
        auto *loader = ListingsLoader::instance();
        bool wrongThread = false;
        int changes = 0;
        connect(&c.source, &QAbstractItemModel::dataChanged, &c.source,
                [&](const QModelIndex &first, const QModelIndex &last, const QVector<int> &roles) {
            wrongThread |= QThread::currentThread() != c.source.thread();
            ++changes;
            QCOMPARE(first.row(), 0);
            QCOMPARE(last, first);
            QCOMPARE(roles, QVector<int>{ListingsModel::RatingsRole});
        }, Qt::DirectConnection);
        std::thread worker([loader] { emit loader->loaded(review(1), rating(5), false); });
        worker.join();
        QCOMPARE(changes, 0);
        c.pages({1});
        QVERIFY(!wrongThread);
        QCOMPARE(changes, 1);
        int forwarded = 0;
        connect(&c.page, &QAbstractItemModel::dataChanged, &c.page,
                [&](const QModelIndex &first, const QModelIndex &last, const QVector<int> &roles) {
            QCOMPARE(first, c.page.index(0, 0));
            QCOMPARE(last, first);
            QCOMPARE(roles, QVector<int>{ListingsModel::RatingsRole});
            ++forwarded;
        });
        reply("other", rating(3)); // average exactly 4, same page row
        QCOMPARE(forwarded, 1);
        c.pages({1});
        QCOMPARE(c.page.index(0, 0).data(ListingsModel::RatingsRole).toList().size(), 2);
        reply("other", rating(2));
        c.pages({});
        reply("other", {}, true);
        c.pages({1});
        reply(review(1), {}, false); // no reply, retain the last value
        c.pages({1});
        reply(review(1), rating(4.5));
        c.pages({});
        reply(review(1), rating(4));
        c.pages({1});
        reply(review(1), {}, true);
        c.pages({});
    }

    void currencies() {
        seed(10);
        fixture::cache[key(1)] = listing(1, 2, "XMR");
        fixture::cache[key(2)] = listing(2, 200);
        fixture::cache[key(3)] = listing(3, 100);
        fixture::cache[key(4)] = listing(4, 0, "GBP");
        fixture::cache[key(5)] = listing(5, 5, "EUR");
        fixture::cache[key(6)] = listing(6, 2, "XMR");
        fixture::cache[key(7)] = listing(7, -1);
        fixture::cache[key(8)] = listing(8, "12");
        fixture::cache[key(9)] = listing(9, 1e21);
        fixture::cache[key(10)] = listing(10, QJsonValue::Null);
        Chain c;
        QCOMPARE(ids(c.source), range(1, 6));
        // No reordering or source dataChanged to mask missed rate notifications.
        c.prices(200, 200);
        c.pages({2});
        quote(100);
        c.pages({1,2,6});
        quote(200);
        c.pages({2});
        quote(0);
        c.prices(-1, -1);
        c.sort(EnumWrapper::Sorting::SortByPriceLowest);
        c.pages({4,1,6,5,3,2});
        quote(100);
        c.pages({4,3,1,2,6,5});
        c.sort(EnumWrapper::Sorting::SortByPriceHighest);
        c.pages({1,2,6,3,4,5});
        c.prices(0, 200);
        c.pages({1,2,6,3,4});
        quote(200); // XMR 2 now costs USD 400
        c.pages({2,3,4});
        quote(0);
        c.pages({4,2,3}); // USD still passes, but cannot be ranked against XMR
        c.prices(-1, -1);
        c.pages({1,6,4,5,2,3});
        fixture::rates["EUR"] = 5;
        quote(100);
        c.pages({1,2,6,3,5,4});
        c.prices(100, 100);
        c.pages({3,5});
        fixture::rates.remove("EUR");
        quote(100);
        c.pages({3});
    }

    void frequentUpdates() {
        seed();
        fixture::cache[key(1)] = listing(1, 1, "XMR");
        Chain c;
        quote(100);
        c.sort(EnumWrapper::Sorting::SortByPriceLowest);
        QVERIFY(c.filter.setProperty("minimumRating", 1));
        c.prices(0, 100);
        IDs sorted = range(2, 28);
        sorted.append(1);
        c.pages(sorted);

        QElapsedTimer elapsed;
        elapsed.start();
        QEventLoop loop;
        QTimer beat, burst;
        int ticks = 0, batches = 0, changes = 0;
        qint64 previous = 0, worst = 0;
        auto sample = [&] {
            const auto now = elapsed.elapsed();
            worst = std::max(worst, now - previous);
            previous = now;
        };
        connect(&c.source, &QAbstractItemModel::dataChanged, &loop, [&] { ++changes; });
        connect(&beat, &QTimer::timeout, &loop, [&] { ++ticks; sample(); });
        connect(&burst, &QTimer::timeout, &loop, [&] {
            ++batches;
            quote(batches % 2 ? 101 : 100);
            for(int i = 2; i <= 9; ++i) reply(review(i), rating(batches % 2 ? 5 : 4));
            if(batches == 120) loop.quit();
        });
        QTimer::singleShot(10000, &loop, &QEventLoop::quit);
        beat.start(5);
        burst.start(2);
        loop.exec();
        beat.stop();
        burst.stop();
        sample();
        qInfo() << "batches" << batches << "changes" << changes << "elapsed ms" << elapsed.elapsed()
                << "heartbeats" << ticks << "longest gap ms" << worst;
        QCOMPARE(batches, 120);
        QVERIFY(changes >= 119 * 8 && changes <= 120 * 8);
        QVERIFY(elapsed.elapsed() < 10000);
        QVERIFY(ticks >= 10);
        QVERIFY(worst < 500);
        c.pages(sorted);
        for(int i : sorted) QCOMPARE(fixture::reads.value(review(i)), 1);
    }

    void destruction() {
        seed();
        auto source = std::make_unique<ListingsModel>();
        auto proxy = std::make_unique<CatalogFilterModel>();
        CatalogPageModel page;
        source->componentComplete();
        proxy->setSourceModel(source.get());
        page.setSourceModel(proxy.get());
        Tester pageTester(&page, report);
        new Tester(proxy.get(), report, proxy.get());
        page.setCurrentPage(2);
        QCOMPARE(ids(page), range(25, 28));
        QPersistentModelIndex saved(page.index(0, 0));
        page.index(0, 0).data(ListingsModel::RatingsRole); // timer pending
        source.reset();
        QVERIFY(!proxy->sourceModel());
        QCOMPARE(proxy->rowCount(), 0);
        QTRY_COMPARE(page.total(), 0);
        QCOMPARE(page.currentPage(), 0);
        QCOMPARE(page.rowCount(), 0);
        QVERIFY(!saved.isValid());
        // As in CatalogPage, interpret the price floor in the user's currency.
        QVERIFY(proxy->setProperty("currency", "USD"));
        QVERIFY(proxy->setProperty("minimumPrice", 1));
        quote(100);

        auto old = std::make_unique<ListingsModel>();
        old->componentComplete();
        proxy->setSourceModel(old.get());
        ListingsModel replacement;
        replacement.componentComplete();
        proxy->setSourceModel(&replacement);
        old.reset();
        QCOMPARE(proxy->sourceModel(), static_cast<QAbstractItemModel *>(&replacement));
        QCOMPARE(ids(replacement), range(1, 28));
        QCOMPARE(ids(*proxy), range(1, 28));
        QTRY_COMPARE(page.total(), 28);
        QCOMPARE(ids(page), range(1, 24));
        reply(key(1), {}, true); // destroy the proxy with a page refresh pending
        proxy.reset();
        QVERIFY(!page.sourceModel());
        QCOMPARE(page.rowCount(), 0);
        QCOMPARE(page.total(), 0);
        QTest::qWait(30);
        QCOMPARE(page.currentPage(), 0);
    }

    void qmlPages_data() {
        QTest::addColumn<QString>("name");
        QTest::addColumn<bool>("logged");
        QTest::newRow("home-guest") << QString("HomePage") << false;
        QTest::newRow("home-member") << QString("HomePage") << true;
        QTest::newRow("catalog-guest") << QString("CatalogPage") << false;
        QTest::newRow("catalog-member") << QString("CatalogPage") << true;
    }

    void qmlPages() {
        QFETCH(QString, name);
        QFETCH(bool, logged);
        seed();
        quote(100);
        PageContext context;
        context.logged = logged;
        QStringList warnings;
        {
            QQuickView view;
            const bool compact = qEnvironmentVariableIsSet("SMALL_VIEW");
            const QSize target = compact ? QSize(1024,600) : QSize(1280,900);
            if(!compact) view.setFlags(Qt::Window | Qt::FramelessWindowHint);
            view.setMinimumSize(target);
            QCOMPARE(QGuiApplication::platformName(), QString("cocoa"));
            // In the app these transparent pages inherit the DefaultDark window.
            view.setColor(QColor("#131415"));
            auto *engine = view.engine();
            connect(engine, &QQmlEngine::warnings, this, [&](const QList<QQmlError> &errors) {
                for(const auto &error : errors) warnings.append(error.toString());
            });
            engine->addImportPath("qrc:/assets/fonts");
            for(const auto *role : {"Backend", "Settings", "User"})
                view.rootContext()->setContextProperty(role, &context);
            const QVariantMap choice{{"currentIndex", 0}};
            view.rootContext()->setContextProperty("settingsDialog", QVariantMap{
                {"currency", QVariantMap{{"currentText", "USD"}}},
                {"catalogPriceBox", choice}, {"catalogViewBox", choice},
                {"lastUsedListingSorting", 0}, {"gridDetailsAlignCenter", false},
                {"hideProductDetails", false}, {"hideNsfwProducts", true}, {"hideIllicitProducts", true}
            });
            view.setResizeMode(QQuickView::SizeRootObjectToView);
            view.resize(target);
            view.setSource(QUrl("qrc:/qml/pages/" + name + ".qml"));
            view.setTitle(QString::fromLatin1(QTest::currentDataTag()));
            view.show();
            QVERIFY(QTest::qWaitForWindowExposed(&view, 10000));
            QVERIFY(view.isVisible() && view.isExposed());
            qInfo() << QGuiApplication::platformName() << view.title()
                    << "exposed" << view.isExposed() << view.size() << view.devicePixelRatio();
            QTRY_VERIFY(view.status() != QQuickView::Loading);
            view.resize(target);
            QTest::qWait(450);
            // Capture only the exposed Cocoa window, at native scale.
            const QImage shot = view.grabWindow();
            qInfo() << "final view" << view.size() << "frame buffer" << shot.size();
            if(!shot.isNull()) shot.save("capture-" + QString::fromLatin1(QTest::currentDataTag()) + ".png");
            QCOMPARE(view.size(), target);
            QCOMPARE(shot.size(), view.size() * view.devicePixelRatio());
            QCOMPARE(shot.pixelColor(0,0).rgba(), QColor("#131415").rgba());
            bool painted = false;
            for(int y = 0; y < shot.height() && !painted; y += 8)
                for(int x = 0; x < shot.width(); x += 8)
                    if(shot.pixel(x,y) != shot.pixel(0,0)) { painted = true; break; }
            QVERIFY(painted);
            const auto file = QString::fromLatin1(QTest::currentDataTag()) + ".png";
            const bool saved = !shot.isNull() && shot.save(file);
            for(const auto &error : view.errors()) qInfo().noquote() << error.toString();
            QCOMPARE(view.status(), QQuickView::Ready);
            QVERIFY2(saved, qPrintable(file));
            QFile::remove("capture-" + file);
            auto *root = view.rootObject();
            QVERIFY(root);
            auto *source = root->findChild<ListingsModel *>();
            QVERIFY(source);
            if(name == "CatalogPage") {
                auto *proxy = root->findChild<CatalogFilterModel *>();
                auto *page = root->findChild<CatalogPageModel *>();
                QVERIFY(proxy && page);
                QVERIFY(proxy->sourceModel() == source);
                QVERIFY(page->sourceModel() == proxy);
                QTRY_COMPARE(root->property("activeTotal").toInt(), 28);
                QCOMPARE(ids(*page), range(1, 24));
            } else {
                if(compact) {
                    QTRY_COMPARE(source->rowCount(),3);
                    QCOMPARE(ids(*source),range(1,3));
                } else {
                view.setMinimumSize(QSize(0,0));
                QTRY_COMPARE(source->rowCount(), 8);
                QCOMPARE(ids(*source), range(1, 8));
                // A shorter viewport keeps one row. Growing it must restore the second row.
                view.resize(1280, 600);
                QTRY_COMPARE(source->rowCount(), 4);
                QCOMPARE(ids(*source), range(1, 4));
                view.resize(1280, 900);
                QTRY_COMPARE(source->rowCount(), 8);
                QCOMPARE(ids(*source), range(1, 8));
                }
            }
            QTRY_VERIFY(firstCard(root));
            QPointer<QQuickItem> card = firstCard(root);
            QCOMPARE(card->property("favorited").toBool(), logged);
            QCOMPARE(card->property("productName").toString(), QString("Item 1"));
            int buttons = 0;
            for(auto *item : card->findChildren<QQuickItem *>()) {
                if(item->property("variant").toString() != "icon") continue;
                ++buttons;
                QCOMPARE(item->isVisible(), logged);
            }
            QCOMPARE(buttons, 1);
            QTRY_VERIFY(card && card->property("ratingsCount").toInt() == 1);
            if(name == "CatalogPage") {
                auto *page = root->findChild<CatalogPageModel *>();
                auto *box = root->findChild<QObject *>("filterBox");
                QVERIFY(page && box);
                if (qEnvironmentVariableIsSet("PAGE_BURST")) {
                    auto *grid = root->findChild<QQuickItem *>("catalogGrid");
                    QVERIFY(grid && grid->isVisible());
                    qInfo() << "cacheBuffer" << grid->property("cacheBuffer").toInt();
                    for(int dwell : {8, 16, 24, 32, 50, 65, 80, 100, 125, 160}) {
                        page->setCurrentPage(2);
                        QCOMPARE(ids(*page), range(25,28));
                        QTest::qWait(50);
                        QCOMPARE(grid->property("count").toInt(),4);
                        page->setCurrentPage(1);
                        QCOMPARE(ids(*page), range(1,24));
                        QTest::qWait(dwell);
                        QCOMPARE(grid->property("count").toInt(),24);
                        qInfo() << "round trip, first-page dwell in ms" << dwell;
                    }
                }
                page->setCurrentPage(2);
                QCOMPARE(ids(*page), range(25,28));
                QVERIFY(QMetaObject::invokeMethod(box, "toggleCondition", Q_ARG(QVariant, QVariant("Used"))));
                QTRY_COMPARE(root->property("activeTotal").toInt(), 14);
                QCOMPARE(page->currentPage(), 1);
                QVERIFY(box->setProperty("minPriceText", "4"));
                QVERIFY(box->setProperty("maxPriceText", "24"));
                QVERIFY(box->setProperty("minRating", 4));
                QVERIFY(box->setProperty("inStockOnly", true));
                const IDs expected{4,8,14};
                QTRY_COMPARE(ids(*page), expected);
                // Rows are removed synchronously. Pagination coalesces changes
                // with a zero timer; check both after its own notification.
                const int initialTotal = root->property("activeTotal").toInt();
                QSignalSpy updates(page, &CatalogPageModel::totalChanged);
                QElapsedTimer settle;
                settle.start();
                qInfo() << "before refresh: rows/total" << page->rowCount() << initialTotal;
                if(initialTotal != 3) QVERIFY(updates.wait(1000));
                qInfo() << "after refresh: signals/ms/total" << updates.count() << settle.elapsed() << page->total();
                QCOMPARE(root->property("activeTotal").toInt(), 3);
                QCOMPARE(page->total(), 3);
                QCOMPARE(ids(*page), expected);
                QTest::qWait(100);
                QCOMPARE(root->property("activeTotal").toInt(), 3);
                QCOMPARE(ids(*page), expected);
                QVERIFY(view.isExposed());
                QVERIFY(view.grabWindow().save("filtered-" + file));
                QVERIFY(QMetaObject::invokeMethod(root, "clearAllFilters"));
                QTRY_COMPARE(root->property("activeTotal").toInt(), 28);
                QCOMPARE(ids(*page), range(1,24));
            }
        }
        QVERIFY2(warnings.isEmpty(), qPrintable(warnings.join('\n')));
    }
};

QTEST_MAIN(CatalogTest)
#include "tst_catalog.moc"
