#include <QtTest>
#include <QAbstractItemModelTester>
#include <QAbstractListModel>
#include <QMap>
#include <QFutureWatcher>
#include <QPointer>
#include <QTimer>
#include <QtConcurrent>
#include <algorithm>
#include <memory>
#include "qt_mappings.hpp"
#include "seller_keys.hpp"
#include "profile.hpp"

namespace neroshop {
static bool parseListing(const QString &key, const QByteArray &value, QVariantMap &listing) {
    listing = ListingsModel::parse(key, value);
    return !listing.isEmpty();
}
struct Backend {
    static bool hasNsfwTag(const QVariantMap &row) { return row.value("nsfw").toBool(); }
    static bool isIllicitItem(const QVariantMap &row) { return row.value("illicit").toBool(); }
};
#include "profile.inc"
}

using namespace neroshop;

class SellerTest : public QObject {
    Q_OBJECT
    TestMappings mappings{R"SQL(INSERT INTO mappings VALUES
        ('one','user','user'), ('one','review','seller_rating'), ('one','hat','listing'),
        ('one','hat','listing'), ('one','book','listing'), ('one','invalid','listing'),
        ('two','hat','listing'))SQL"};
    ListingsLoader *loader = ListingsLoader::instance();

private slots:
    void init() {
        QVERIFY(loader->pending.isEmpty());
        loader->requests.clear();
    }

    void deliversRowsAndRatingsIndependently() {
        SellerProfile profile;
        QAbstractItemModelTester tester(&profile, QAbstractItemModelTester::FailureReportingMode::QtTest);
        QVERIFY(profile.setProperty("sellerId", QString("one")));
        QTRY_COMPARE(loader->pending.size(), 5);
        QCOMPARE(profile.rowCount(), 0);
        QSignalSpy ratings(&profile, &SellerProfile::ratingsChanged);
        loader->reply(loader->token("review"), "review",
            R"({"metadata":"seller_rating","seller_id":"one","rater_id":"r","score":1,"comments":"ok","signature":"s"})");
        QTRY_COMPARE(ratings.count(), 1);
        QCOMPARE(profile.ratings().size(), 1);
        QCOMPARE(profile.ratings().first().toMap().value("score").toInt(), 1);
        QVERIFY(profile.user().isEmpty());

        loader->reply(loader->token("user"), "user",
            R"({"metadata":"user","monero_address":"one","created_at":"2025-01-01T00:00:00Z","public_key":"k","signature":"s"})");
        loader->reply(loader->token("invalid"), "invalid", R"({"seller_id":"two"})");
        loader->reply(loader->token("book"), "book", R"({"seller_id":"one","illicit":true})");
        loader->reply(loader->token("hat"), "hat", R"({"seller_id":"one","nsfw":true})");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCOMPARE(profile.user().value("user_id").toString(), QString("one"));
        QCOMPARE(profile.rowCount(), 1);
        QCOMPARE(profile.data(profile.index(0), ListingsModel::ModelDataRole).toMap().value("key").toString(),
                 QString("hat"));
        QVERIFY(profile.setProperty("hideNsfw", true));
        QCOMPARE(profile.rowCount(), 0);
        QVERIFY(profile.setProperty("hideIllicit", false));
        QCOMPARE(profile.rowCount(), 1);
        QVERIFY(profile.setProperty("hideNsfw", false));
        QCOMPARE(profile.rowCount(), 2);
        QCOMPARE(profile.data(profile.index(0), ListingsModel::ModelDataRole).toMap().value("key").toString(),
                 QString("hat")); // Arrived after book, but comes first in the mappings
        QCOMPARE(loader->requests.value("hat"), 1);
        QVERIFY(loader->pending.isEmpty());
    }

    void noReplyAndLeavingThePage() {
        SellerProfile page;
        page.setProperty("sellerId", QString("one"));
        QTRY_COMPARE(loader->pending.size(), 5);
        page.setProperty("sellerId", QString("one")); // repeated selection
        loader->reply(loader->token("user"), "user", {}); // no daemon reply
        loader->reply(loader->token("hat"), "hat", R"({"seller_id":"one"})");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QVERIFY(page.user().isEmpty());
        QCOMPARE(page.rowCount(), 1);
        QCOMPARE(loader->requests.value("user"), 1);

        // The profile can stay on the stack after navigation or sign-out.
        const auto late = loader->token("book");
        page.setProperty("sellerId", QString());
        QVERIFY(loader->pending.isEmpty());
        loader->reply(late, "book", R"({"seller_id":"one"})");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCOMPARE(page.rowCount(), 0);
        QVERIFY(page.user().isEmpty());
        QVERIFY(page.ratings().isEmpty());
    }

    void noRequestsWhenPageClosesDuringLookup() {
        auto page = std::make_unique<SellerProfile>();
        page->setProperty("sellerId", QString("one"));
        page.reset();
        QVERIFY(QThreadPool::globalInstance()->waitForDone(5000));
        QCoreApplication::processEvents();
        QVERIFY(loader->requests.isEmpty());
    }

    void switchAwayAndBackWhileRequestsArePending() {
        auto page = std::make_unique<SellerProfile>();
        page->setProperty("sellerId", QString("one"));
        QTRY_COMPARE(loader->pending.size(), 5);
        const auto previous = loader->token("hat");
        page->setProperty("sellerId", QString("two"));
        page->setProperty("sellerId", QString("one"));
        QTRY_COMPARE(loader->requests.value("hat"), 2);
        QCOMPARE(loader->pending.size(), 5);
        loader->reply(loader->token("hat"), "hat", R"({"seller_id":"one","quantity":4})");
        loader->reply(previous, "hat", R"({"seller_id":"one","quantity":1})");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCOMPARE(page->rowCount(), 1);
        QCOMPARE(page->data(page->index(0), ListingsModel::ModelDataRole).toMap().value("quantity").toInt(), 4);
        const auto last = loader->token("review");
        page.reset();
        QVERIFY(loader->pending.isEmpty());
        loader->reply(last, "review", {}, true);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
};

QTEST_GUILESS_MAIN(SellerTest)
#include "profile.moc"
#include "seller_qt.moc"
