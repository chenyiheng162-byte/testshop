#pragma once

#include "listings_model.hpp"

#include <QAbstractListModel>
#include <QDateTime>
#include <QFutureWatcher>
#include <QPointer>
#include <QQueue>
#include <QSet>
#include <QStringList>
#include <QVariantList>
#include <QVector>
#include <QtConcurrent>
#include <QTimer>

#include <algorithm>
#include <functional>
#include <optional>

namespace neroshop {

// Each row is a conversation. Move rows as replies arrive so the view can
// keep its selected sender when a newer conversation arrives.
class MessagesModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(bool loading READ loading NOTIFY statusChanged)
    Q_PROPERTY(bool failed READ failed NOTIFY statusChanged)
public:
    enum Role { SenderRole = Qt::UserRole + 1, DisplayRole, MessagesRole };
    using Batch = QVector<QPair<QString, QByteArray>>;
    using Decode = std::function<QVariantList(const Batch&)>;
    using Verify = std::function<bool(const std::string&, const std::string&, const std::string&)>;

    explicit MessagesModel(QObject* parent = nullptr)
        : QAbstractListModel(parent), loader(ListingsLoader::instance()) {
        connect(loader.data(), &ListingsLoader::freshLoaded, this, &MessagesModel::loaded, Qt::QueuedConnection);
    }

    ~MessagesModel() override { cancel(); }

    int rowCount(const QModelIndex& parent = {}) const override {
        return parent.isValid() ? 0 : rows.size();
    }

    QHash<int, QByteArray> roleNames() const override {
        return {{SenderRole, "senderId"}, {DisplayRole, "displayName"}, {MessagesRole, "messages"}};
    }

    QVariant data(const QModelIndex& index, int role) const override {
        if (!index.isValid() || index.row() < 0 || index.row() >= rows.size()) return {};
        const auto& row = rows[index.row()];
        if (role == SenderRole) return row.sender;
        if (role == DisplayRole) return row.name;
        if (role == MessagesRole) return row.messages;
        return {};
    }

    // StackView keeps hidden pages alive. Drop all decrypted data as soon
    // as the last page is hidden or destroyed.
    bool subscribe(QObject* page, bool active = true) {
        if (!page) return false;
        if (!active) {
            if (pages.contains(page)) {
                disconnect(pages.take(page));
                if (pages.isEmpty()) reload({}, {});
            }
            return false;
        }
        if (pages.contains(page)) return false;
        pages.insert(page, connect(page, &QObject::destroyed, this, [this, page] { subscribe(page, false); }));
        return !loading();
    }

    bool hasPages() const { return !pages.isEmpty(); }
    bool loading() const { return bool(decoder); }
    bool failed() const { return hasFailure; }

    void reload(std::function<std::optional<QStringList>()> keys, Decode decode, Verify verify = {}) {
        cancel();
        beginResetModel();
        rows.clear();
        endResetModel();
        if (keys && decode && verify) {
            decoder = std::move(decode);
            verifier = std::move(verify);
            run<std::optional<QStringList>>(std::move(keys), [this](const std::optional<QStringList>& keys) {
                hasFailure = !keys || !loader;
                if (!hasFailure) {
                    QSet<QString> seen;
                    for (const auto& key : *keys) {
                        if (key.isEmpty() || seen.contains(key)) continue;
                        seen.insert(key);
                        requests.insert(loader->loadFresh(key), key);
                    }
                }
                advance();
            });
        }
        emit statusChanged();
    }

signals:
    void statusChanged();

private:
    struct Conversation {
        QString sender, name;
        QVariantList messages;
    };

    void cancel() {
        ++generation;
        if (loader) {
            for (auto it = requests.cbegin(); it != requests.cend(); ++it) loader->cancelFresh(it.key());
        }
        requests.clear();
        pending.clear();
        ready.clear();
        decoding = 0;
        verifying = false;
        hasFailure = false;
        decoder = {};
        verifier = {};
    }

    // Work only owns snapshots. A destroyed model drops the completion, and
    // reloading invalidates key scans and batches already in the pool.
    template<class Result, class Work, class Ready>
    void run(Work work, Ready ready) {
        auto* watcher = new QFutureWatcher<Result>(this);
        connect(watcher, &QFutureWatcher<Result>::finished, this, [this, watcher, ready, id = generation] {
            watcher->deleteLater();
            if (id == generation) ready(watcher->result());
        });
        watcher->setFuture(QtConcurrent::run([work = std::move(work)]() -> Result {
            try { return work(); }
            catch (...) { return {}; } // No exception may escape into the GUI event loop
        }));
    }

    void loaded(quint64 token, const QString& key, const QByteArray& value, bool lost) {
        const auto it = requests.find(token);
        if (it == requests.end() || it.value() != key) return;
        requests.erase(it);
        if (!lost && !value.isEmpty()) pending.enqueue(qMakePair(key, value));
        else hasFailure = true;
        advance();
    }

    // Decrypt independent replies in small batches. Limit this inbox to two
    // workers so other pages can still use the shared pool.
    void advance() {
        while (decoding < 2 && !pending.isEmpty()) {
            ++decoding;
            Batch batch;
            while (!pending.isEmpty() && batch.size() < 8) batch.append(pending.dequeue());
            run<QVariantList>([decode = decoder, batch] { return decode(batch); },
                              [this, size = batch.size()](const QVariantList& result) {
                --decoding;
                if (result.size() < size) hasFailure = true;
                for (const auto& message : result) ready.append(message);
                advance();
            });
        }

        // Leave a turn of the event loop between local wallet checks.
        if (verifying) return;
        if (!ready.isEmpty()) {
            verifying = true;
            QTimer::singleShot(0, this, [this, id = generation] {
                if (id != generation) return;
                auto message = ready.takeFirst().toMap();
                try {
                    const auto signature = message.take("signature").toByteArray().toStdString();
                    const auto content = message.value("content").toByteArray().toStdString();
                    const auto sender = message.value("sender_id").toByteArray().toStdString();
                    message["verified"] = verifier(content, sender, signature);
                    message["content"] = QString::fromStdString(content);
                    message["sender_id"] = QString::fromStdString(sender);
                } catch (const std::exception&) {
                    hasFailure = true;
                    message.clear();
                }
                QPointer<MessagesModel> alive(this);
                if (!message.isEmpty()) insertMessage(message);
                // A row notification can close the page or replace the session.
                if (!alive || id != generation) return;
                verifying = false;
                advance();
            });
        } else if (!decoding && requests.isEmpty()) {
            decoder = {};
            verifier = {};
            emit statusChanged();
        }
    }

    static bool newer(const QVariant& a, const QVariant& b) {
        const auto left = a.toMap(), right = b.toMap();
        const auto first = QDateTime::fromString(left.value("timestamp").toString(), Qt::ISODateWithMs);
        const auto second = QDateTime::fromString(right.value("timestamp").toString(), Qt::ISODateWithMs);
        if (first != second) return first > second;
        return left.value("key").toString() < right.value("key").toString();
    }

    void insertMessage(const QVariantMap& message) {
        const QString sender = message.value("sender_id").toString();
        if (sender.isEmpty()) return;
        int row = 0;
        while (row < rows.size() && rows[row].sender != sender) ++row;
        const auto before = std::lower_bound(rows.cbegin(), rows.cbegin() + row, message,
            [](const Conversation& item, const QVariant& value) { return newer(item.messages.first(), value); });
        const int position = static_cast<int>(before - rows.cbegin());
        if (row == rows.size()) {
            beginInsertRows({}, position, position);
            rows.insert(position, Conversation{sender, message.value("display_name", sender).toString(), {message}});
            endInsertRows();
            return;
        }

        auto& messages = rows[row].messages;
        messages.insert(std::lower_bound(messages.begin(), messages.end(), message, newer), message);
        if (position < row) {
            const auto id = generation;
            QPointer<MessagesModel> alive(this);
            beginMoveRows({}, row, row, {}, position);
            rows.move(row, position);
            endMoveRows();
            if (!alive || id != generation) return;
        }
        emit dataChanged(index(position), index(position), {MessagesRole});
    }

    QPointer<ListingsLoader> loader;
    QHash<QObject*, QMetaObject::Connection> pages;
    quint64 generation = 0;
    QHash<quint64, QString> requests;
    QQueue<QPair<QString, QByteArray>> pending;
    QVariantList ready;
    Decode decoder;
    Verify verifier;
    int decoding = 0;
    bool verifying = false;
    bool hasFailure = false;
    QVector<Conversation> rows;
};

} // namespace neroshop
