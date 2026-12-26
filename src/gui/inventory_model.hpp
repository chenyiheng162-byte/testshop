#pragma once

#include <QAbstractListModel>
#include <QHash>
#include <QPointer>
#include <QString>
#include <QVariantMap>
#include <QVector>

namespace neroshop {

class ListingsLoader;

// One model per store page. Keep the mapping order independent of reply order.
class InventoryModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(QString sellerId READ sellerId WRITE setSellerId NOTIFY sellerIdChanged)
    Q_PROPERTY(bool showOutOfStock READ showOutOfStock WRITE setShowOutOfStock NOTIFY showOutOfStockChanged)
    Q_PROPERTY(int productsCount READ productsCount NOTIFY productsCountChanged)

public:
    enum Roles { ModelDataRole = Qt::UserRole + 1 };

    explicit InventoryModel(QObject * parent = nullptr);
    ~InventoryModel() override;

    int rowCount(const QModelIndex& parent = QModelIndex()) const override;
    QVariant data(const QModelIndex& index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    QString sellerId() const { return owner; }
    void setSellerId(const QString& seller);
    bool showOutOfStock() const { return showAll; }
    void setShowOutOfStock(bool show);
    int productsCount() const { return rows.size(); } // All mapped keys, including hidden or unavailable items
    Q_INVOKABLE void reload();

signals:
    void sellerIdChanged();
    void showOutOfStockChanged();
    void productsCountChanged();

private:
    struct Row {
        QString key;
        QVariantMap listing;
    };

    void cancelPending();
    void readKeys();
    void onLoaded(quint64 token, const QString& key, const QByteArray& value, bool lost);
    bool isVisible(const Row& row) const;

    QPointer<ListingsLoader> loader;
    QString owner;
    bool showAll = true;
    bool reading = false;
    bool readAgain = false;
    QVector<Row> rows;
    QVector<int> visible; // Positions in rows
    QHash<quint64, int> pending; // Fresh request token -> position
};

}
