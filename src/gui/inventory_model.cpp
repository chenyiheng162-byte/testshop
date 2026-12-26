#include "inventory_model.hpp"

#include "inventory_keys.hpp"
#include "listings_model.hpp"
#include "../neroshop_config.hpp"

#include <QDebug>
#include <QFutureWatcher>
#include <QtConcurrent>

#include <algorithm>
#include <utility>

namespace neroshop {

InventoryModel::InventoryModel(QObject * parent)
    : QAbstractListModel(parent), loader(ListingsLoader::instance()) {
    connect(loader.data(), &ListingsLoader::freshLoaded,
            this, &InventoryModel::onLoaded, Qt::QueuedConnection);
}

InventoryModel::~InventoryModel() {
    cancelPending();
}

int InventoryModel::rowCount(const QModelIndex& parent) const {
    return parent.isValid() ? 0 : visible.size();
}

QVariant InventoryModel::data(const QModelIndex& index, int role) const {
    if(role != ModelDataRole || index.model() != this || index.column() != 0 ||
       index.row() < 0 || index.row() >= visible.size()) return {};
    return rows.at(visible.at(index.row())).listing;
}

QHash<int, QByteArray> InventoryModel::roleNames() const {
    return {{ModelDataRole, "modelData"}};
}

void InventoryModel::setSellerId(const QString& seller) {
    if(owner == seller) return;
    owner = seller;
    reload();
    emit sellerIdChanged();
}

bool InventoryModel::isVisible(const Row& row) const {
    return !row.listing.isEmpty() && (showAll || row.listing.value("quantity").toInt() > 0);
}

void InventoryModel::setShowOutOfStock(bool show) {
    if(showAll == show) return;
    beginResetModel();
    showAll = show;
    visible.clear();
    for(int pos = 0; pos < rows.size(); ++pos) {
        if(isVisible(rows.at(pos))) visible.append(pos);
    }
    endResetModel();
    emit showOutOfStockChanged();
}

void InventoryModel::cancelPending() {
    if(loader) {
        for(auto it = pending.cbegin(); it != pending.cend(); ++it) loader->cancelFresh(it.key());
    }
    pending.clear();
}

void InventoryModel::reload() {
    cancelPending();
    if(!rows.isEmpty()) {
        beginResetModel();
        visible.clear();
        rows.clear();
        endResetModel();
        emit productsCountChanged();
    }

    if(reading) {
        readAgain = true; // Discard the old snapshot, even if the same seller edited a listing.
    } else if(!owner.isEmpty()) {
        readKeys();
    }
}

void InventoryModel::readKeys() {
    reading = true;
    auto * watcher = new QFutureWatcher<InventoryKeys>(this);
    connect(watcher, &QFutureWatcher<InventoryKeys>::finished, this, [this, watcher] {
        watcher->deleteLater();
        reading = false;
        if(readAgain) {
            readAgain = false;
            if(!owner.isEmpty()) readKeys();
            return;
        }

        const auto result = watcher->result();
        if(!result.error.empty()) {
            qWarning() << "Could not read inventory keys:" << QString::fromStdString(result.error);
            return;
        }
        if(!loader) return;
        for(const auto& key : result.keys) {
            const int pos = rows.size();
            rows.append(Row{QString::fromStdString(key), {}});
            if(key.empty() || key == "NULL") continue;
            pending.insert(loader->loadFresh(rows.at(pos).key), pos);
        }
        if(!rows.isEmpty()) emit productsCountChanged();
    });

    // The worker owns the query and only sees copies, even if the page goes away.
    const auto path = get_default_database_path() + "/" + NEROSHOP_DATABASE_FILENAME;
    watcher->setFuture(QtConcurrent::run([path, seller = owner.toStdString()] {
        return readInventoryKeys(path, seller);
    }));
}

void InventoryModel::onLoaded(quint64 token, const QString& key, const QByteArray& value, bool lost) {
    const auto request = pending.find(token);
    if(!loader || request == pending.end()) return; // Another model or an earlier refresh
    const int pos = request.value();
    if(rows.at(pos).key != key) return;
    pending.erase(request);
    if(lost || value.isEmpty()) return;

    auto listing = ListingsModel::parse(key, value);
    if(listing.value("seller_id").toString() != owner) return;
    rows[pos].listing = std::move(listing);
    if(!isVisible(rows.at(pos))) return;

    const int index = std::lower_bound(visible.cbegin(), visible.cend(), pos) - visible.cbegin();
    beginInsertRows(QModelIndex(), index, index);
    visible.insert(index, pos);
    endInsertRows();
}

}
