#include <QtTest>
#include <QTimer>
#include <QPointer>
#include <QSemaphore>
#include <atomic>
#include <memory>
#include <stdexcept>

#include "loader_client.hpp"
#include "core/tools/logger.hpp"
#include "loader.hpp"
#include "loader.inc"

using namespace neroshop;

class SubmitTest : public QObject {
    Q_OBJECT
private slots:
    void eventLoopRunsDuringWork() {
        auto gate = std::make_shared<QSemaphore>();
        auto *gui = QThread::currentThread();
        QObject context;
        int replies = 0;
        bool succeeded = false;
        ListingsLoader::instance()->submit([=](Client *client) {
            return !client && QThread::currentThread() != gui && gate->tryAcquire(1, 3000);
        }, &context, [&](bool ok) {
            QCOMPARE(QThread::currentThread(), gui);
            ++replies;
            succeeded = ok;
        }, false);
        QCOMPARE(replies, 0);
        QTimer::singleShot(0, &context, [gate] { gate->release(); });
        QTRY_COMPARE(replies, 1);
        QVERIFY(succeeded);
        QCOMPARE(fake::connections.load(), 0);
    }

    void failedJobStillCompletes() {
        QObject context;
        int replies = 0;
        ListingsLoader::instance()->submit([](Client *) -> bool {
            throw std::runtime_error("worker failure");
        }, &context, [&](bool ok) {
            QVERIFY(!ok);
            ++replies;
        }, false);
        QTRY_COMPARE(replies, 1);
    }

    void pageClosesWhileWorkerRuns() {
        auto owner = std::make_unique<QObject>();
        auto started = std::make_shared<QSemaphore>();
        auto release = std::make_shared<QSemaphore>();
        auto marker = std::make_shared<int>(0);
        std::weak_ptr<int> pending = marker;
        auto replies = std::make_shared<std::atomic<int>>(0);
        ListingsLoader::instance()->submit([=](Client *) {
            started->release();
            return release->tryAcquire(1, 3000);
        }, owner.get(), [marker, replies](bool) { ++*replies; }, false);
        marker.reset();
        QVERIFY(started->tryAcquire(1, 3000));
        owner.reset();
        release->release();
        // Wait until the last copy of the callback is gone, including queued copies.
        QTRY_VERIFY(pending.expired());
        QCOMPARE(replies->load(), 0);
    }
};

QTEST_GUILESS_MAIN(SubmitTest)
#include "submit_qt.moc"
