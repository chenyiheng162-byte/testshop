#pragma once

#include "order_cache.hpp"
#include "../neroshop_config.hpp"

#include <QAbstractListModel>
#include <QFutureWatcher>
#include <QQmlParserStatus>
#include <QTimer>
#include <QVariantMap>
#include <QtConcurrent/QtConcurrentRun>

#include <functional>
#include <utility>

namespace neroshop {

// Buyer summaries for one visit to OrdersPage. The local cache already has the
// complete values, so these reads do not need a ValueLoader network lookup.
class OrdersModel : public QAbstractListModel, public QQmlParserStatus {
    Q_OBJECT
    Q_INTERFACES(QQmlParserStatus)
    Q_PROPERTY(QString customerId MEMBER customerId NOTIFY queryChanged)
    Q_PROPERTY(bool active MEMBER active NOTIFY queryChanged)
    Q_PROPERTY(int count READ getCount NOTIFY countChanged)

public:
    using Rows = std::vector<OrderSummary>;
    using Read = std::function<Rows(const std::string&)>;
    enum Roles { ModelDataRole = Qt::UserRole + 1 };

    explicit OrdersModel(QObject* parent = nullptr)
        : OrdersModel([path = get_default_database_path() + "/" + NEROSHOP_DATABASE_FILENAME](const std::string& id) {
            return readOrders(path, id);
        }, parent) {}

    explicit OrdersModel(Read read, QObject* parent = nullptr)
        : QAbstractListModel(parent), read(std::move(read)) {
        // As in ListingsModel, let all bindings settle before starting a query.
        timer.setSingleShot(true);
        connect(&timer, &QTimer::timeout, this, &OrdersModel::load);
        connect(this, &OrdersModel::queryChanged, this, [this] {
            reload();
            if (!rows.empty()) replace({});
        });
    }

    void classBegin() override {}
    void componentComplete() override {
        complete = true;
        timer.start();
    }

    Q_INVOKABLE void reload() {
        ++generation;
        if (complete) timer.start();
    }

    int getCount() const { return static_cast<int>(rows.size()); }
    int rowCount(const QModelIndex& parent = QModelIndex()) const override {
        return parent.isValid() ? 0 : getCount();
    }
    QHash<int, QByteArray> roleNames() const override {
        return {{ModelDataRole, "modelData"}};
    }
    QVariant data(const QModelIndex& index, int role) const override {
        if (!index.isValid() || index.model() != this || role != ModelDataRole) return {};
        return get(index.row());
    }
    Q_INVOKABLE QVariantMap get(int row) const {
        if (row < 0 || row >= getCount()) return {};
        const auto& item = rows[row];
        return {{"id", QString::fromStdString(item.id)},
                {"created_at", QString::fromStdString(item.created_at)},
                {"status", QString::fromStdString(item.status)},
                {"total", item.total}};
    }

signals:
    void queryChanged();
    void countChanged();

private:
    void load() {
        if (!active || customerId.isEmpty() || loading) return;
        loading = true;
        auto* watcher = new QFutureWatcher<Rows>(this);
        connect(watcher, &QFutureWatcher<Rows>::finished, this, [this, watcher, request = generation] {
            watcher->deleteLater();
            loading = false;
            if (request != generation) {
                timer.start(); // Only start the newest pending query.
                return;
            }
            replace(watcher->result());
        });
        // The page and user can disappear before this task starts.
        watcher->setFuture(QtConcurrent::run([read = read, id = customerId.toStdString()] {
            try {
                return read(id);
            } catch (const std::exception&) {
                return Rows{};
            }
        }));
    }

    void replace(Rows next) {
        beginResetModel();
        rows = std::move(next);
        endResetModel();
        emit countChanged();
    }

    Read read;
    Rows rows;
    QTimer timer;
    QString customerId;
    quint64 generation = 0;
    bool complete = false;
    bool active = false;
    bool loading = false;
};

} // namespace neroshop
