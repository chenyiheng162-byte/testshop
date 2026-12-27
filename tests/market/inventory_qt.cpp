#include <QtTest>
#include <QThreadPool>
#include <QAbstractItemModelTester>
#include <memory>
#include "qt_mappings.hpp"
#include "inventory_model.cpp"

using namespace neroshop;

class InventoryTest : public QObject {
    Q_OBJECT
    TestMappings mappings{R"SQL(INSERT INTO mappings VALUES
        ('me','first','listing'), ('me','first','listing'), ('me','second','listing'),
        ('me','unrelated','listing'), ('me','pending','listing'), ('other','third','listing'))SQL"};
    ListingsLoader *loader = ListingsLoader::instance();

    static QVariantMap item(const InventoryModel &model, int row) {
        return model.data(model.index(row), InventoryModel::ModelDataRole).toMap();
    }

private slots:
    void init() {
        QVERIFY(loader->pending.isEmpty());
        loader->requests.clear();
    }

    void coalescesOwnerChangesWhileReadingKeys() {
        InventoryModel model;
        model.setSellerId("me");
        model.setSellerId("other");
        model.reload();
        QTRY_VERIFY(loader->token("third"));
        QCOMPARE(loader->requests.size(), 1);
        QCOMPARE(loader->requests.value("third"), 1);
    }

    void destructionWhileReadingKeys() {
        auto model = std::make_unique<InventoryModel>();
        model->setSellerId("me");
        model.reset();
        QVERIFY(QThreadPool::globalInstance()->waitForDone(5000));
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QVERIFY(loader->requests.isEmpty());
    }

    void logoutDropsOutstandingAndQueuedReplies() {
        InventoryModel model;
        model.setSellerId("me");
        model.reload();
        model.reload();
        QTRY_COMPARE(loader->pending.size(), 4);
        QCOMPARE(loader->requests.value("first"), 1);
        loader->reply(loader->token("pending"), "pending", {}); // No reply
        loader->reply(loader->token("first"), "first", R"({"seller_id":"me","quantity":1})");
        QTRY_COMPARE(model.rowCount(), 1);
        QCOMPARE(model.productsCount(), 4);
        loader->reply(loader->token("second"), "second", R"({"seller_id":"me","quantity":2})");
        model.setSellerId({});
        QVERIFY(loader->pending.isEmpty());
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCOMPARE(model.rowCount(), 0);
        QCOMPARE(model.productsCount(), 0);
    }

    void togglingStockKeepsLoadedRows() {
        InventoryModel model;
        QAbstractItemModelTester tester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
        model.setShowOutOfStock(false);
        model.setSellerId("me");
        QTRY_COMPARE(model.productsCount(), 4);
        QCOMPARE(loader->pending.size(), 4);
        QCOMPARE(model.rowCount(), 0);
        loader->reply(loader->token("second"), "second", R"({"seller_id":"me","quantity":4})");
        loader->reply(loader->token("first"), "first", R"({"seller_id":"me","quantity":0})");
        loader->reply(loader->token("unrelated"), "unrelated", R"({"seller_id":"other","quantity":8})");
        loader->reply(loader->token("pending"), "pending", {}, true);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCOMPARE(model.rowCount(), 1);
        QCOMPARE(item(model, 0).value("key").toString(), QString("second"));
        model.setShowOutOfStock(true);
        QCOMPARE(model.rowCount(), 2);
        QCOMPARE(item(model, 0).value("key").toString(), QString("first"));
        model.setShowOutOfStock(false);
        QCOMPARE(model.rowCount(), 1);
        QCOMPARE(loader->requests.value("first"), 1);
        QVERIFY(loader->pending.isEmpty());
    }

    void reloadRejectsOldRepliesAndDestructionCancelsRequests() {
        auto model = std::make_unique<InventoryModel>();
        model->setSellerId("me");
        QTRY_COMPARE(loader->pending.size(), 4);
        auto old = loader->token("first");
        model->reload();
        QTRY_COMPARE(loader->requests.value("first"), 2);
        QCOMPARE(loader->pending.size(), 4);
        loader->reply(old, "first", R"({"seller_id":"me","quantity":7})");
        loader->reply(loader->token("first"), "first", R"({"seller_id":"me","quantity":9})");
        QTRY_COMPARE(model->rowCount(), 1);
        QCOMPARE(item(*model, 0).value("quantity").toInt(), 9);
        model->setSellerId("other");
        QCOMPARE(model->rowCount(), 0);
        QTRY_VERIFY(loader->token("third"));
        QCOMPARE(loader->pending.size(), 1);
        const auto last = loader->token("third");
        model.reset();
        QVERIFY(loader->pending.isEmpty());
        loader->reply(last, "third", R"({"seller_id":"other","quantity":1})");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
};

QTEST_GUILESS_MAIN(InventoryTest)
#include "inventory_qt.moc"
