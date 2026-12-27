#include <QtTest>
#include <QAbstractItemModelTester>
#include <QSemaphore>
#include <QThreadPool>
#include <atomic>
#include <memory>
#include "orders_model.hpp"

using namespace neroshop;

class OrdersTest : public QObject {
    Q_OBJECT
    struct Read {
        QSemaphore entered, resume;
        std::atomic<int> calls{0};
        std::atomic<bool> timedOut{false};

        std::vector<OrderSummary> operator()(const std::string &customer) {
            if (QThread::currentThread() == qApp->thread()) qFatal("lookup on GUI thread");
            const int scan = ++calls;
            if (scan == 1) {
                entered.release();
                timedOut = !resume.tryAcquire(1, 3000);
            }
            return {{customer, "2025-01-01T00:00:00Z", "Pending", scan * 2.5}};
        }
    };

private slots:
    void onlyNewestCustomerIsShown() {
        auto read = std::make_shared<Read>();
        OrdersModel model([read](const std::string &id) { return (*read)(id); });
        QAbstractItemModelTester tester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
        QVERIFY(model.setProperty("customerId", QString("first")));
        model.componentComplete();
        QCoreApplication::processEvents();
        QCOMPARE(read->calls.load(), 0);
        QVERIFY(model.setProperty("active", true));
        QTRY_VERIFY(read->entered.available());
        QCOMPARE(model.rowCount(), 0);
        QVERIFY(model.setProperty("customerId", QString("second")));
        QVERIFY(model.setProperty("customerId", QString("latest")));
        QCoreApplication::processEvents();
        QCOMPARE(read->calls.load(), 1);
        read->resume.release();
        QTRY_COMPARE(model.getCount(), 1);
        QVERIFY(!read->timedOut);
        QCOMPARE(read->calls.load(), 2);
        const QList<QString> columns{"created_at", "id", "status", "total"};
        QCOMPARE(model.get(0).keys(), columns);
        QCOMPARE(model.get(0).value("id").toString(), QString("latest"));
        QCOMPARE(model.data(model.index(0), OrdersModel::ModelDataRole).toMap(), model.get(0));
        QVERIFY(model.get(-1).isEmpty());
        QVERIFY(model.get(1).isEmpty());
        QVERIFY(model.setProperty("active", false));
        QTRY_COMPARE(model.getCount(), 0);
    }

    void refreshDuringRead_data() {
        QTest::addColumn<bool>("sameBuyerSignsInAgain");
        QTest::newRow("two receipts") << false;
        QTest::newRow("new session") << true;
    }

    void refreshDuringRead() {
        QFETCH(bool, sameBuyerSignsInAgain);
        auto read = std::make_shared<Read>();
        OrdersModel model([read](const std::string &id) { return (*read)(id); });
        model.setProperty("customerId", QString("buyer"));
        model.setProperty("active", true);
        QSignalSpy resets(&model, &QAbstractItemModel::modelReset);
        model.componentComplete();
        QTRY_VERIFY(read->entered.available());
        if (sameBuyerSignsInAgain) {
            model.setProperty("customerId", QString());
            model.setProperty("active", false);
            model.setProperty("active", true);
            model.setProperty("customerId", QString("buyer"));
        } else {
            model.reload();
            model.reload();
        }
        QCoreApplication::processEvents();
        QCOMPARE(read->calls.load(), 1);
        read->resume.release();
        QTRY_COMPARE(model.getCount(), 1);
        QCOMPARE(model.get(0).value("total").toDouble(), 5.0);
        QCOMPARE(read->calls.load(), 2);
        QCOMPARE(resets.count(), 1);
        model.setProperty("customerId", QString());
        QCOMPARE(model.getCount(), 0);
    }

    void hiddenPageDropsItsReply() {
        auto read = std::make_shared<Read>();
        OrdersModel model([read](const std::string &id) { return (*read)(id); });
        model.setProperty("customerId", QString("owner"));
        model.setProperty("active", true);
        model.componentComplete();
        QTRY_VERIFY(read->entered.available());
        model.setProperty("active", false);
        read->resume.release();
        QVERIFY(QThreadPool::globalInstance()->waitForDone(5000));
        QCoreApplication::sendPostedEvents();
        QCoreApplication::processEvents();
        QCOMPARE(read->calls.load(), 1);
        QCOMPARE(model.getCount(), 0);
    }

    void pageCanCloseWhileReading() {
        auto read = std::make_shared<Read>();
        auto model = std::make_unique<OrdersModel>([read](const std::string &id) { return (*read)(id); });
        model->setProperty("customerId", QString("owner"));
        model->setProperty("active", true);
        model->componentComplete();
        QTRY_VERIFY(read->entered.available());
        model.reset();
        read->resume.release();
        QVERIFY(QThreadPool::globalInstance()->waitForDone(5000));
        QVERIFY(!read->timedOut);
        QCoreApplication::sendPostedEvents();
    }
};

QTEST_GUILESS_MAIN(OrdersTest)
#include "orders_qt.moc"
