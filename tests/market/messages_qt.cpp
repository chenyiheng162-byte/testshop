#include <QtTest>
#include <QAbstractItemModelTester>
#include <QSemaphore>
#include <QThreadPool>
#include <memory>
#define LISTINGS_MODEL_HPP_NEROSHOP
namespace neroshop {
class ListingsLoader : public QObject {
    Q_OBJECT
public:
    static ListingsLoader *instance() {
        static ListingsLoader loader;
        return &loader;
    }
    QByteArray load(const QString &key) {
        if (QThread::currentThread() != thread() || pending.contains(key)) qFatal("invalid request");
        ++requests[key];
        pending.insert(key);
        return {};
    }
    void cancel(const QString &key) {
        if (QThread::currentThread() != thread() || !pending.remove(key)) qFatal("invalid cancel");
    }
    QHash<QString, int> requests;
    QSet<QString> pending;
signals:
    void loaded(const QString &key, const QByteArray &value, bool lost = false);
};
}
#include "messages_model.hpp"

using namespace neroshop;

class MessagesTest : public QObject {
    Q_OBJECT
    ListingsLoader *loader = ListingsLoader::instance();

    static QVariantList decode(const MessagesModel::Batch &batch) {
        QVariantList result;
        for (const auto &entry : batch) {
            const auto row = message(entry.first, entry.second);
            if (!row.isEmpty()) result.append(row);
        }
        return result;
    }

    static QVariantMap message(const QString &key, const QByteArray &value) {
        if (QThread::currentThread() == qApp->thread()) qFatal("decoding on the GUI thread");
        if (value == "bad") return {};
        return {{"key", key}, {"sender_id", key == "b" ? "Bob" : "Alice"},
                {"display_name", "Name"}, {"content", QString::fromUtf8(value)},
                {"timestamp", key == "a2" ? "2025-01-02T12:00:00Z" :
                              key == "b" ? "2025-01-01T12:00:00Z" : "2025-01-01T06:00:00Z"},
                {"verified", true}, {"recipient_id", "recipient"}};
    }

    static QVariantList messages(const MessagesModel &model) {
        return model.data(model.index(0), MessagesModel::MessagesRole).toList();
    }

private slots:
    void init() {
        QVERIFY(loader->pending.isEmpty());
        loader->requests.clear();
    }

    void groupsRepliesAndIgnoresDuplicates() {
        MessagesModel model;
        QAbstractItemModelTester tester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
        model.reload([] {
            if (QThread::currentThread() == qApp->thread()) qFatal("key lookup on the GUI thread");
            return QStringList{"a1", "a1", "a2", "b", "bad"};
        }, decode);
        QTRY_COMPARE(loader->pending.size(), 4);
        QCOMPARE(loader->requests.value("a1"), 1);
        QCOMPARE(model.rowCount(), 0);
        loader->loaded("a1", "first");
        loader->loaded("a1", "duplicate");
        loader->loaded("b", "other");
        QTRY_COMPARE(model.rowCount(), 2);
        QCOMPARE(model.data(model.index(0), MessagesModel::SenderRole).toString(), QString("Bob"));
        loader->loaded("bad", "bad");
        loader->loaded("a2", "newest");
        QTRY_COMPARE(messages(model).size(), 2);
        QCOMPARE(model.data(model.index(0), MessagesModel::SenderRole).toString(), QString("Alice"));
        QCOMPARE(messages(model).at(0).toMap().value("content").toString(), QString("newest"));
        QCOMPARE(messages(model).at(1).toMap().value("content").toString(), QString("first"));
    }

    void failedLookupReleasesTheRequestAndAllowsRetry() {
        MessagesModel model;
        const auto keys = [] { return QStringList{"a1"}; };
        model.reload(keys, decode);
        QTRY_VERIFY(loader->pending.contains("a1"));
        loader->loaded("a1", {}, true);
        QTRY_VERIFY(loader->pending.isEmpty());
        QCOMPARE(model.rowCount(), 0);
        model.reload(keys, decode);
        QTRY_COMPARE(loader->requests.value("a1"), 2);
        loader->loaded("a1", "restored");
        QTRY_COMPARE(messages(model).size(), 1);
    }

    void sharesInFlightRequestsUntilTheLastPageCloses() {
        MessagesModel model;
        auto first = std::make_unique<QObject>();
        auto second = std::make_unique<QObject>();
        QVERIFY(model.subscribe(first.get()));
        model.reload([] { return QStringList{"a1", "pending"}; }, decode);
        QVERIFY(!model.subscribe(first.get()));
        QVERIFY(!model.subscribe(second.get()));
        QTRY_COMPARE(loader->pending.size(), 2);
        first.reset();
        QVERIFY(model.hasPages());
        QCOMPARE(loader->pending.size(), 2);
        loader->loaded("a1", "first");
        QTRY_COMPARE(model.rowCount(), 1);
        second.reset();
        QVERIFY(!model.hasPages());
        QCOMPARE(model.rowCount(), 0);
        QVERIFY(loader->pending.isEmpty());
    }

    void closingDuringInsertionDropsTheRestOfTheBatch() {
        MessagesModel model;
        auto page = std::make_unique<QObject>();
        QVERIFY(model.subscribe(page.get()));
        connect(&model, &QAbstractItemModel::rowsInserted, this, [&] { page.reset(); });
        model.reload([] { return QStringList{"a1"}; }, [](const MessagesModel::Batch&) {
            return QVariantList{message("a1", "first"), message("b", "second")};
        });
        QTRY_VERIFY(loader->pending.contains("a1"));
        loader->loaded("a1", "first");
        QTRY_VERIFY(!page);
        QCOMPARE(model.rowCount(), 0);
        QVERIFY(!model.hasPages());
    }

    void dropsDecodedMessagesAfterLogout() {
        auto started = std::make_shared<QSemaphore>();
        auto resume = std::make_shared<QSemaphore>();
        MessagesModel model;
        model.reload([] { return QStringList{"secret"}; }, [=](const MessagesModel::Batch &batch) {
            started->release();
            resume->tryAcquire(1, 3000);
            return decode(batch);
        });
        QTRY_VERIFY(loader->pending.contains("secret"));
        loader->loaded("secret", "previous account");
        QTRY_VERIFY(started->available());
        model.reload({}, {});
        resume->release();
        QVERIFY(QThreadPool::globalInstance()->waitForDone(5000));
        QCoreApplication::sendPostedEvents();
        QCOMPARE(model.rowCount(), 0);
    }

    void ignoresPreviousSessionAndClosedPage() {
        auto model = std::make_unique<MessagesModel>();
        auto keys = [] { return QStringList{"shared", "pending"}; };
        model->reload(keys, decode);
        QTRY_COMPARE(loader->pending.size(), 2);
        loader->loaded("shared", "old"); // already queued when this session closes
        model->reload(keys, decode);
        QTRY_COMPARE(loader->requests.value("shared"), 2);
        QCOMPARE(loader->pending.size(), 2);
        loader->loaded("shared", "current");
        QTRY_COMPARE(messages(*model).size(), 1);
        QCOMPARE(messages(*model).first().toMap().value("content").toString(), QString("current"));

        model.reset();
        QVERIFY(loader->pending.isEmpty());
        loader->loaded("pending", "after destruction");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
};

QTEST_GUILESS_MAIN(MessagesTest)
#include "messages_qt.moc"
