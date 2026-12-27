#pragma once

#include "catalog_page.hpp"

#include <QAbstractListModel>
#include <QTimer>
#include <QVector>

namespace neroshop {

// Keep only the indices on this page. In particular, reading the ratings role
// must still go through ListingsModel, which loads ratings on demand.
class CatalogPageModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(QAbstractItemModel * sourceModel READ sourceModel WRITE setSourceModel NOTIFY sourceModelChanged)
    Q_PROPERTY(int currentPage READ currentPage WRITE setCurrentPage NOTIFY currentPageChanged)
    Q_PROPERTY(int pageCount READ pageCount NOTIFY totalChanged)
    Q_PROPERTY(int total READ total NOTIFY totalChanged)

public:
    explicit CatalogPageModel(QObject * parent = nullptr) : QAbstractListModel(parent) {
        // ListingsModel replaces a listing by removing and reinserting it.
        // Clamp the page only after both signals, even on a one-item last page.
        pending.setSingleShot(true);
        connect(&pending, &QTimer::timeout, this, [this] { refresh(page.number); });
    }

    QAbstractItemModel * sourceModel() const { return source; }
    void setSourceModel(QAbstractItemModel * model) {
        if(source == model) return;
        if(source) disconnect(source, nullptr, this, nullptr);
        source = model;
        if(source) {
            auto changed = [this] { if(!pending.isActive()) pending.start(0); };
            connect(source, &QAbstractItemModel::rowsInserted, this, changed);
            connect(source, &QAbstractItemModel::rowsRemoved, this, changed);
            connect(source, &QAbstractItemModel::modelReset, this, changed);
            connect(source, &QAbstractItemModel::rowsMoved, this, changed);
            connect(source, &QAbstractItemModel::layoutChanged, this, changed);
            connect(source, &QAbstractItemModel::dataChanged, this, &CatalogPageModel::forwardChanges);
            // Rows that the source drops can't stay here until the page is rebuilt. A view may
            // lay itself out before that and would get delegates without a listing.
            connect(source, &QAbstractItemModel::rowsAboutToBeRemoved, this, &CatalogPageModel::dropRows);
            connect(source, &QAbstractItemModel::modelAboutToBeReset, this, &CatalogPageModel::dropAll);
            connect(source, &QObject::destroyed, this, [this] { setSourceModel(nullptr); });
        }
        refresh(1, true);
        emit sourceModelChanged();
    }

    int currentPage() const { return page.number; }
    int pageCount() const { return page.count(); }
    int total() const { return page.total; }
    void setCurrentPage(int number) { refresh(number); }

    int rowCount(const QModelIndex& parent = {}) const override {
        return parent.isValid() ? 0 : rows.size();
    }

    QVariant data(const QModelIndex& index, int role) const override {
        if(index.model() != this || index.row() < 0 || index.row() >= rows.size()) return {};
        return rows.at(index.row()).data(role);
    }

    QHash<int, QByteArray> roleNames() const override {
        return source ? source->roleNames() : QHash<int, QByteArray>();
    }

signals:
    void sourceModelChanged();
    void currentPageChanged();
    void totalChanged();

private:
    void refresh(int requested, bool newSource = false) {
        pending.stop();
        CatalogPage next;
        next.update(source ? source->rowCount() : 0, requested);
        QVector<QPersistentModelIndex> indices;
        indices.reserve(next.size());
        for(int i = 0; i < next.size(); ++i) indices.append(source->index(next.offset() + i, 0));

        const auto previous = page;
        const bool reset = newSource || indices != rows;
        if(reset) beginResetModel();
        page = next;
        if(reset) {
            rows.swap(indices);
            endResetModel();
        }
        if(previous.total != page.total) emit totalChanged();
        if(previous.number != page.number) emit currentPageChanged();
    }

    void dropRows(const QModelIndex&, int first, int last) {
        for(int i = rows.size() - 1; i >= 0; --i) {
            const int row = rows.at(i).row();
            if(row < first || row > last) continue;
            beginRemoveRows(QModelIndex(), i, i);
            rows.remove(i);
            endRemoveRows();
        }
    }

    void dropAll() {
        if(rows.isEmpty()) return;
        beginResetModel();
        rows.clear();
        endResetModel();
    }

    void forwardChanges(const QModelIndex& first, const QModelIndex& last, const QVector<int>& roles) {
        for(int i = 0; i < rows.size(); ++i) {
            const int row = rows.at(i).row();
            if(row >= first.row() && row <= last.row()) emit dataChanged(index(i), index(i), roles);
        }
    }

    QAbstractItemModel * source = nullptr;
    QTimer pending;
    CatalogPage page;
    QVector<QPersistentModelIndex> rows;
};

}
