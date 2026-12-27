#include <QtTest>
#include <QAbstractItemModelTester>
#include <QSemaphore>
#include <QThreadPool>
#include <memory>
#include <stdexcept>
#include "qt_loader.hpp"
#include "messages_model.hpp"
#include "moc_messages.cpp"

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
                {"signature", "signed"}, {"recipient_id", "recipient"}};
    }

    static bool verify(const std::string&, const std::string&, const std::string &signature) {
        if (QThread::currentThread() != qApp->thread()) qFatal("wallet used on a worker");
        return signature == "signed";
    }

    static QVariantList messages(const MessagesModel &model) {
        return model.data(model.index(0), MessagesModel::MessagesRole).toList();
    }

private slots:
    void init() {
        QVERIFY(loader->pending.isEmpty());
        loader->requests.clear();
    }

    void inboxLatency_data() {
        QTest::addColumn<int>("delay");
        QTest::newRow("local") << 0;
        QTest::newRow("slow daemon") << 100;
    }

    void inboxLatency() {
        QFETCH(int, delay);
        MessagesModel model;
        int checks = 0, beats = 0, firstReply = -1;
        QTimer heartbeat;
        connect(&heartbeat, &QTimer::timeout, this, [&] { ++beats; });
        heartbeat.start(5);
        model.reload([] {
            QStringList keys;
            for (int i = 0; i < 15; ++i) keys.append(QString::number(i));
            return keys;
        }, decode, [&](const auto &content, const auto &sender, const auto &signature) {
            ++checks;
            return verify(content, sender, signature);
        });
        QTRY_COMPARE(loader->pending.size(), 15);
        QVERIFY(model.loading());
        const auto pending = loader->pending;
        beats = 0;
        for (auto it = pending.cbegin(); it != pending.cend(); ++it) {
            QTimer::singleShot(delay, &model, [&, key = it.value(), token = it.key()] {
                if (firstReply < 0) firstReply = beats;
                loader->reply(token, key, "hello");
            });
        }
        QTRY_VERIFY(!model.loading());
        QCOMPARE(messages(model).size(), 15);
        QCOMPARE(checks, 15);
        if (delay) QVERIFY(firstReply > 0);
        for (const auto &message : messages(model)) {
            QVERIFY(message.toMap().value("verified").toBool());
            QVERIFY(!message.toMap().contains("signature"));
        }
    }

    void verificationFailureDoesNotDropOtherMessages() {
        MessagesModel model;
        model.reload([] { return QStringList{"unavailable", "unverified"}; }, decode,
                     [](const std::string &content, const auto&, const auto&) {
            if (content == "error") throw std::runtime_error("wallet unavailable");
            return false;
        });
        QTRY_COMPARE(loader->pending.size(), 2);
        loader->reply(loader->token("unavailable"), "unavailable", "error");
        loader->reply(loader->token("unverified"), "unverified", "text");
        QTRY_VERIFY(!model.loading());
        QVERIFY(model.failed());
        QCOMPARE(messages(model).size(), 1);
        const auto row = messages(model).first().toMap();
        QCOMPARE(row.value("content").toString(), QString("text"));
        QVERIFY(row.contains("verified") && !row.value("verified").toBool());
    }

    void failedLookupIsNotAnEmptyInbox() {
        MessagesModel model;
        model.reload([] { return std::optional<QStringList>{}; }, decode, verify);
        QTRY_VERIFY(!model.loading());
        QVERIFY(model.failed());
        QVERIFY(loader->requests.isEmpty());
        model.reload([] { return QStringList{}; }, decode, verify);
        QTRY_VERIFY(!model.loading());
        QVERIFY(!model.failed());
        QCOMPARE(model.rowCount(), 0);
    }

    void timeoutAndReturnToHiddenPage() {
        QObject page;
        MessagesModel model;
        auto keys = [] { return QStringList{"key"}; };
        QVERIFY(model.subscribe(&page));
        model.reload(keys, decode, verify);
        QTRY_VERIFY(loader->token("key"));
        loader->reply(loader->token("key"), "key", {});
        QTRY_VERIFY(!model.loading());
        QVERIFY(model.failed());
        QCOMPARE(model.rowCount(), 0);

        QVERIFY(!model.subscribe(&page, false));
        QVERIFY(!model.hasPages());
        QVERIFY(model.subscribe(&page));
        model.reload(keys, decode, verify);
        QTRY_VERIFY(loader->token("key"));
        const auto stale = loader->token("key");
        model.subscribe(&page, false);
        QVERIFY(loader->pending.isEmpty());
        QVERIFY(model.subscribe(&page));
        model.reload(keys, decode, verify);
        QTRY_VERIFY(loader->token("key"));
        loader->reply(stale, "key", "hidden");
        loader->reply(loader->token("key"), "key", "back");
        QTRY_VERIFY(!model.loading());
        QVERIFY(!model.failed());
        QCOMPARE(messages(model).size(), 1);
        QCOMPARE(messages(model).first().toMap().value("content").toString(), QString("back"));
    }

    void groupsRepliesAndIgnoresDuplicates() {
        MessagesModel model;
        QAbstractItemModelTester tester(&model, QAbstractItemModelTester::FailureReportingMode::QtTest);
        model.reload([] {
            if (QThread::currentThread() == qApp->thread()) qFatal("key lookup on the GUI thread");
            return QStringList{"a1", "a1", "a2", "b", "bad"};
        }, decode, verify);
        QTRY_COMPARE(loader->pending.size(), 4);
        QCOMPARE(loader->requests.value("a1"), 1);
        QCOMPARE(model.rowCount(), 0);
        auto first = loader->token("a1");
        loader->reply(first, "a1", "first");
        loader->reply(first, "a1", "duplicate");
        loader->reply(loader->token("b"), "b", "other");
        QTRY_COMPARE(model.rowCount(), 2);
        QCOMPARE(model.data(model.index(0), MessagesModel::SenderRole).toString(), QString("Bob"));
        loader->reply(loader->token("bad"), "bad", "bad");
        loader->reply(loader->token("a2"), "a2", "newest");
        QTRY_COMPARE(messages(model).size(), 2);
        QCOMPARE(model.data(model.index(0), MessagesModel::SenderRole).toString(), QString("Alice"));
        QCOMPARE(messages(model).at(0).toMap().value("content").toString(), QString("newest"));
        QCOMPARE(messages(model).at(1).toMap().value("content").toString(), QString("first"));
    }

    void sharesInFlightRequestsUntilTheLastPageCloses() {
        MessagesModel model;
        auto first = std::make_unique<QObject>();
        auto second = std::make_unique<QObject>();
        QVERIFY(model.subscribe(first.get()));
        model.reload([] { return QStringList{"a1", "pending"}; }, decode, verify);
        QVERIFY(!model.subscribe(first.get()));
        QVERIFY(!model.subscribe(second.get()));
        QTRY_COMPARE(loader->pending.size(), 2);
        first.reset();
        QVERIFY(model.hasPages());
        QCOMPARE(loader->pending.size(), 2);
        loader->reply(loader->token("a1"), "a1", "first");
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
        }, verify);
        QTRY_VERIFY(loader->token("a1"));
        loader->reply(loader->token("a1"), "a1", "first");
        QTRY_VERIFY(!page);
        QCOMPARE(model.rowCount(), 0);
        QVERIFY(!model.hasPages());
    }

    void slowDecryptionDoesNotBlockOtherSenders() {
        if (QThreadPool::globalInstance()->maxThreadCount() < 2) QSKIP("Single worker");
        auto started = std::make_shared<QSemaphore>();
        auto resume = std::make_shared<QSemaphore>();
        MessagesModel model;
        model.reload([] { return QStringList{"a1", "b"}; }, [=](const MessagesModel::Batch &batch) {
            if (batch.first().first == "a1") {
                started->release();
                resume->tryAcquire(1, 5000);
            }
            return decode(batch);
        }, verify);
        QTRY_COMPARE(loader->pending.size(), 2);
        loader->reply(loader->token("a1"), "a1", "slow");
        QTRY_VERIFY(started->available());
        loader->reply(loader->token("b"), "b", "ready");
        QTRY_COMPARE_WITH_TIMEOUT(model.rowCount(), 1, 1500);
        QCOMPARE(model.data(model.index(0), MessagesModel::SenderRole).toString(), QString("Bob"));
        QVERIFY(model.loading());
        resume->release();
        QTRY_VERIFY(!model.loading());
        QCOMPARE(model.rowCount(), 2);
    }

    void dropsDecodedMessagesAfterLogout() {
        auto started = std::make_shared<QSemaphore>();
        auto resume = std::make_shared<QSemaphore>();
        MessagesModel model;
        model.reload([] { return QStringList{"secret"}; }, [=](const MessagesModel::Batch &batch) {
            started->release();
            resume->tryAcquire(1, 3000);
            return decode(batch);
        }, verify);
        QTRY_VERIFY(loader->token("secret"));
        loader->reply(loader->token("secret"), "secret", "previous account");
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
        model->reload(keys, decode, verify);
        QTRY_COMPARE(loader->pending.size(), 2);
        const auto previous = loader->token("shared");
        model->reload(keys, decode, verify);
        QTRY_COMPARE(loader->requests.value("shared"), 2);
        const auto current = loader->token("shared");
        QVERIFY(current && current != previous);
        QCOMPARE(loader->pending.size(), 2);
        loader->reply(previous, "shared", "old");
        loader->reply(current, "shared", "current");
        QTRY_COMPARE(messages(*model).size(), 1);
        QCOMPARE(messages(*model).first().toMap().value("content").toString(), QString("current"));

        const auto last = loader->token("pending");
        model.reset();
        QVERIFY(loader->pending.isEmpty());
        loader->reply(last, "pending", "after destruction");
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
};

QTEST_GUILESS_MAIN(MessagesTest)
#include "messages_qt.moc"
