// Qt 5 Core only. No daemon, database, window or network.
// moc src/gui/catalog_page_model.hpp -o moc_catalog_page_model.cpp
// c++ -std=c++17 -fPIC tests/catalog_page_model_test.cpp moc_catalog_page_model.cpp $(pkg-config --cflags --libs Qt5Core) -o catalog_page_model_test
#include "../../src/gui/catalog_page_model.hpp"

#include <QCoreApplication>
#include <QStringListModel>

#include <algorithm>
#include <iostream>

class Listings : public QStringListModel {
public:
    enum { Listing = Qt::UserRole + 1, Ratings };
    mutable int ratingsRead = -1;

    QHash<int, QByteArray> roleNames() const override {
        return { { Listing, "modelData" }, { Ratings, "ratings" } };
    }

    QVariant data(const QModelIndex& index, int role) const override {
        if(role == Ratings) {
            ratingsRead = index.row();
            return ratingsRead;
        }
        return QStringListModel::data(index, role == Listing ? Qt::DisplayRole : role);
    }

    void rate(int row) { emit dataChanged(index(row), index(row), { Ratings }); }
};

int main(int argc, char ** argv) {
    QCoreApplication app(argc, argv);
    constexpr int n = neroshop::CatalogPage::pageSize;
    int failures = 0;
    auto check = [&](bool ok, const char * name) {
        std::cout << (ok ? "ok    " : "FAIL  ") << name << "\n";
        if(!ok) ++failures;
    };

    QVector<int> changes;
    neroshop::CatalogPageModel model;
    auto listing = [&](int row) { return model.data(model.index(row), Listings::Listing).toString(); };
    {
        Listings source;
        model.setSourceModel(&source);
        model.setCurrentPage(5);
        check(!model.currentPage() && !model.pageCount() && !model.rowCount(), "empty");
        check(model.roleNames() == source.roleNames(), "delegate roles");

        QStringList items;
        for(int i = 0; i <= 2 * n; ++i) items << QString::number(i);
        source.setStringList(items);
        app.processEvents();
        check(model.currentPage() == 1 && model.total() == items.size() && model.pageCount() == 3
              && model.rowCount() == n && listing(n - 1) == items[n - 1], "first page");
        model.setCurrentPage(2);
        check(listing(0) == items[n] && listing(n - 1) == items[2 * n - 1]
              && !model.index(n).isValid() && model.rowCount(model.index(0)) == 0, "second page bounds");
        check(source.ratingsRead == -1, "paging does not request ratings");
        model.data(model.index(1), Listings::Ratings);
        check(source.ratingsRead == n + 1, "ratings use the source index");

        QObject::connect(&model, &QAbstractItemModel::dataChanged, &app,
            [&](const QModelIndex& first, const QModelIndex&, const QVector<int>& roles) {
                if(roles.contains(Listings::Ratings)) changes.append(first.row());
            });
        source.rate(0);
        source.rate(n + 1);
        source.rate(2 * n);
        check(changes == QVector<int>{1}, "only visible ratings notify the right delegate");

        int resets = 0;
        QObject::connect(&model, &QAbstractItemModel::modelReset, &source, [&] { ++resets; });
        source.insertRow(source.rowCount());
        app.processEvents();
        check(!resets && model.total() == 2 * n + 2, "off-page insert changes only the total");
        source.insertRow(0);
        source.setData(source.index(0), "new");
        app.processEvents();
        check(model.currentPage() == 2 && listing(0) == items[n] && !resets, "insert before page does not move it");
        source.insertRow(n + 5);
        app.processEvents();
        check(listing(0) == items[n] && model.rowCount() == n && !resets, "insert on the page keeps the other cards");
        std::reverse(items.begin(), items.end());
        source.setStringList(items);
        app.processEvents();
        check(model.currentPage() == 2 && listing(1) == items[n + 1], "background reorder");
        // A view may look at the model before the page is rebuilt
        auto complete = [&] {
            for(int i = 0; i < model.rowCount(); ++i)
                if(!model.data(model.index(i), Listings::Listing).isValid()) return false;
            return true;
        };
        source.removeRow(n);
        check(complete() && model.rowCount() == n - 1, "no empty row right after a removal");
        source.insertRow(n);
        source.setData(source.index(n), items[n]);
        app.processEvents();
        check(model.rowCount() == n && listing(0) == items[n], "replaced listing is back");
        source.setStringList(items);
        check(complete() && !model.rowCount() && model.currentPage() == 2, "no empty rows right after a reset");
        app.processEvents();
        check(model.currentPage() == 2 && model.rowCount() == n && listing(0) == items[n], "same page after a reset");

        model.setCurrentPage(999);
        check(model.currentPage() == 3 && model.rowCount() == 1 && listing(0) == items.last(), "partial page");
        source.removeRow(2 * n);
        source.insertRow(2 * n);
        source.setData(source.index(2 * n), "changed");
        app.processEvents();
        check(model.currentPage() == 3 && listing(0) == "changed", "replace the only item on the last page");
        source.removeRow(2 * n);
        app.processEvents();
        check(model.currentPage() == 2 && model.pageCount() == 2 && model.rowCount() == n, "last page removed");
        model.setCurrentPage(1);
        check(listing(0) == items.first(), "return to first page");
    }
    check(!model.sourceModel() && !model.total() && !model.rowCount(), "source destroyed");
    return failures != 0;
}
