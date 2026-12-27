#pragma once

#ifndef LISTINGS_MODEL_HPP_NEROSHOP
#define LISTINGS_MODEL_HPP_NEROSHOP

#include <map>

#include <QAbstractListModel>
#include <QByteArray>
#include <QHash>
#include <QMap>
#include <QPointer>
#include <QTimer>
#include <QQmlParserStatus>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>
#include <QVector>

#include "enum_wrapper.hpp"
#include "value_loader.hpp"

namespace neroshop {

// Loads values from the daemon without blocking the GUI. Shared by all models
class ListingsLoader : public QObject {
    Q_OBJECT
public:
    static ListingsLoader * instance();
    QByteArray load(const QString& key); // Returns the last known value. loaded() follows in any case
    void cancel(const QString& key);

    // job runs in a worker. Only finished may touch the GUI or its context.
    void submit(std::function<bool(Client *)> job, QObject * context,
                std::function<void(bool)> finished, bool connect = true);

signals:
    void loaded(const QString& key, const QByteArray& value, bool lost); // value is empty if there is none

private:
    explicit ListingsLoader(QObject * parent);

    ValueLoader loader;
};

// The detail page may outlive the delegate that opened it.
class ProductRatings : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString listingUuid MEMBER listingUuid NOTIFY listingUuidChanged)
    Q_PROPERTY(QVariantList ratings READ ratings NOTIFY ratingsChanged)
public:
    explicit ProductRatings(QObject * parent = nullptr);
    ~ProductRatings() override;
    QVariantList ratings() const { return entries.values(); }

signals:
    void listingUuidChanged();
    void ratingsChanged();

private:
    void cancel();
    void reload();
    bool update(const QString& key, const QByteArray& value);
    void onLoaded(const QString& key, const QByteArray& value, bool lost);

    QString listingUuid;
    QSet<QString> keys;
    QVariantMap entries;
};

// A list of listings that fills up while they are being loaded. The delegates get each listing as "modelData"
// and its product ratings as "ratings"
class ListingsModel : public QAbstractListModel, public QQmlParserStatus {
    Q_OBJECT
    Q_INTERFACES(QQmlParserStatus)
    Q_PROPERTY(bool active MEMBER active NOTIFY activeChanged) // Set to false to keep the list empty
    Q_PROPERTY(QString searchTerm MEMBER searchTerm NOTIFY queryChanged) // All listings if empty
    Q_PROPERTY(QString sellerId MEMBER sellerId NOTIFY queryChanged)
    Q_PROPERTY(int categoryId MEMBER categoryId NOTIFY queryChanged) // -1 for all categories
    Q_PROPERTY(bool hideNsfw MEMBER hideNsfw NOTIFY queryChanged)
    Q_PROPERTY(bool hideIllicit MEMBER hideIllicit NOTIFY queryChanged)
    Q_PROPERTY(bool inStockOnly MEMBER inStockOnly NOTIFY queryChanged)
    Q_PROPERTY(int limit MEMBER limit NOTIFY queryChanged) // Shows only the first ones. -1 for no limit
    Q_PROPERTY(int sorting MEMBER sorting NOTIFY sortingChanged)
    Q_PROPERTY(int count READ getCount NOTIFY countChanged)
public:
    enum Roles { ModelDataRole = Qt::UserRole + 1, RatingsRole };

    explicit ListingsModel(QObject * parent = nullptr);
    ~ListingsModel();

    int rowCount(const QModelIndex& parent = QModelIndex()) const override;
    QVariant data(const QModelIndex& index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    void classBegin() override {}
    void componentComplete() override;

    int getCount() const;
    Q_INVOKABLE QVariantMap get(int row) const;
    Q_INVOKABLE void refresh() { emit queryChanged(); }

signals:
    void activeChanged(); // Not queryChanged(), so that it can be bound to the search term
    void queryChanged();
    void sortingChanged();
    void countChanged();

private:
    struct Row {
        QString key;
        QVariantMap listing;
        qint64 date = 0; // For sorting
        int position = 0; // Position of the key in the search result
        double amount = 0;
        QString unconvertedCurrency; // Empty for comparable prices
        QStringList ratingKeys;
        QVariantMap ratings; // By key
        bool ratingsRequested = false;
    };

    void reload(); // Forgets the old results
    void cancelAll();
    bool sortsByPrice() const;
    void updatePrice(Row& row);
    void sort();
    bool isBefore(const Row& a, const Row& b) const;
    QStringList findKeys() const;
    void onLoaded(const QString& key, const QByteArray& value, bool lost);
    void setListing(const QString& key, const QByteArray& value);
    void setRating(const QString& key, const QByteArray& value);
    void requestRatings(int row);
    void insertRow(Row row);
    void removeRow(int row);
    int findRow(const QString& key) const;

    bool active = true;
    QString searchTerm;
    QString sellerId;
    int categoryId = -1;
    bool hideNsfw = false;
    bool hideIllicit = true;
    bool inStockOnly = false;
    int limit = -1;
    int sorting = static_cast<int>(EnumWrapper::Sorting::SortNone);

    bool complete = false;
    std::map<QString, double> priceRates; // Shared by sorted rows and later arrivals
    QVector<Row> rows; // Sorted. May contain more than the limit
    int visibleCount = 0;
    QHash<QString, int> positions; // The keys of all listings in the search result
    QHash<QString, QString> ratingListings; // Rating key -> listing key
};

class SellerProfile : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString sellerId MEMBER sellerId NOTIFY sellerIdChanged)
    Q_PROPERTY(QVariantMap user READ user NOTIFY userChanged)
    Q_PROPERTY(QVariantList ratings READ ratings NOTIFY ratingsChanged)
public:
    explicit SellerProfile(QObject * parent = nullptr);
    ~SellerProfile() override { cancel(); }
    QVariantMap user() const { return account; }
    QVariantList ratings() const { return feedback.values(); }

signals:
    void sellerIdChanged();
    void userChanged();
    void ratingsChanged();

private:
    void reload();
    void cancel();
    void onLoaded(const QString& key, const QByteArray& value, bool lost);

    QPointer<ListingsLoader> loader;
    QString sellerId, accountKey;
    QVariantMap account;
    QHash<QString, int> ratingKeys;
    QMap<int, QVariant> feedback;
    QTimer feedbackTimer;
};

}

#endif
