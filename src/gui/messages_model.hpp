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

#include <algorithm>
#include <functional>

namespace neroshop {

// Each row is a conversation. Move rows as replies arrive so the view can
// keep its selected sender when a newer conversation arrives.
class MessagesModel : public QAbstractListModel {
public:
    enum Role { SenderRole = Qt::UserRole + 1, DisplayRole, MessagesRole };
    using Batch = QVector<QPair<QString, QByteArray>>;
    using Decode = std::function<QVariantList(const Batch&)>;

    explicit MessagesModel(QObject* parent = nullptr)
        : QAbstractListModel(parent), loader(ListingsLoader::instance()) {}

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

    // StackView can keep another inbox page alive. Share its in-flight work,
    // and forget all decrypted data when the last page goes away.
    bool subscribe(QObject* page) {
        if (!page || pages.contains(page)) return false;
        pages.insert(page);
        connect(page, &QObject::destroyed, this, [this, page] {
            pages.remove(page);
            if (pages.isEmpty()) reload({}, {});
        });
        return !decoder;
    }

    bool hasPages() const { return !pages.isEmpty(); }

    void reload(std::function<QStringList()> keys, Decode decode) {
        cancel();
        beginResetModel();
        rows.clear();
        endResetModel();
        if (!keys || !decode) return;
        decoder = std::move(decode);
        run<QStringList>(std::move(keys), [this](const QStringList& keys) {
            if (!loader) { decoder = {}; return; }
            // Message keys identify immutable values. Share the listing loader's
            // workers and release each interest exactly once, even on a miss.
            subscription = connect(loader.data(), &ListingsLoader::loaded, this,
                [this, id = generation](const QString& key, const QByteArray& value, bool lost) {
                    if (id != generation || !requests.remove(key)) return;
                    if (loader) loader->cancel(key);
                    if (!lost && !value.isEmpty()) pending.enqueue(qMakePair(key, value));
                    decodeNext();
                }, Qt::QueuedConnection);
            for (const auto& key : keys) {
                if (key.isEmpty() || requests.contains(key)) continue;
                requests.insert(key);
                loader->load(key);
            }
            if (requests.isEmpty()) finish();
        });
    }

private:
    struct Conversation {
        QString sender, name;
        QVariantList messages;
    };

    void finish() {
        disconnect(subscription);
        decoder = {};
    }

    void cancel() {
        ++generation;
        finish();
        if (loader) for (const auto& key : requests) loader->cancel(key);
        requests.clear();
        pending.clear();
        decoding = false;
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

    void decodeNext() {
        if (decoding) return;
        if (pending.isEmpty()) {
            if (requests.isEmpty()) finish();
            return;
        }
        // Keep at most one batch per page in the pool, and avoid opening a
        // verification wallet and a database connection for every single row.
        decoding = true;
        Batch batch;
        while (!pending.isEmpty() && batch.size() < 16) batch.append(pending.dequeue());
        run<QVariantList>([decode = decoder, batch] { return decode(batch); }, [this](const QVariantList& result) {
            const auto id = generation;
            QPointer<MessagesModel> alive(this);
            for (const auto& value : result) {
                insertMessage(value.toMap());
                // A row notification can close the page or replace the session.
                if (!alive || id != generation) return;
            }
            decoding = false;
            decodeNext();
        });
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
    QSet<QObject*> pages;
    quint64 generation = 0;
    QMetaObject::Connection subscription;
    QSet<QString> requests;
    QQueue<QPair<QString, QByteArray>> pending;
    Decode decoder;
    bool decoding = false;
    QVector<Conversation> rows;
};

} // namespace neroshop
