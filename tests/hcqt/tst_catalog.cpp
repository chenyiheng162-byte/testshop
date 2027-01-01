#include "catalog_page_model.hpp"
#include "currency_rate_provider.hpp"
#include "listings_model.hpp"
#include "services.hpp"

#include <QAbstractItemModelTester>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQmlError>
#include <QQuickItem>
#include <QQuickWidget>
#include <QPixmap>
#include <QThread>
#include <QtTest>
#include <memory>
#include <thread>

using namespace neroshop;
using IDs = QVector<int>;
using Tester = QAbstractItemModelTester;
constexpr auto report = Tester::FailureReportingMode::QtTest;

static void sql(const QString &command) {
    if(sqlite3_exec(fixture::database, command.toUtf8().constData(), nullptr, nullptr, nullptr) != SQLITE_OK)
        qFatal("Fixture SQL: %s", sqlite3_errmsg(fixture::database));
}

static QString key(int i) { return "k" + QString::number(i); }
static QString review(int i) { return "r" + QString::number(i); }

static QByteArray listing(int i, QJsonValue price, QString unit = "USD") {
    const QString condition = i % 2 ? "New" : (i % 4 ? "Used" : "Used Good");
    return QJsonDocument(QJsonObject{
        {"metadata", "listing"}, {"id", key(i)}, {"seller_id", "Seller"},
        {"condition", condition}, {"price", price}, {"currency", unit},
        {"quantity", i % 3 ? 2 : 0}, {"date", "2025-01-01T00:00:00.000Z"},
        {"product", QJsonObject{{"name", "Item " + QString::number(i)},
                                 {"description", "Sample"}, {"category", "Electronics"}}}
    }).toJson(QJsonDocument::Compact);
}

static QByteArray rating(double stars) {
    return QJsonDocument(QJsonObject{
        {"metadata", "product_rating"}, {"rater_id", "Buyer"}, {"signature", "sample"},
        {"comments", "Review"}, {"stars", stars}
    }).toJson(QJsonDocument::Compact);
}

static IDs range(int first, int last) {
    IDs result;
    for(int i = first; i <= last; ++i) result.append(i);
    return result;
}

static void seed(int count = 28) {
    for(int i = 1; i <= count; ++i) {
        sql(QString("INSERT INTO mappings VALUES('k%1','Electronics','listing'),"
                    "('r%1','k%1','product_rating')").arg(i));
        fixture::cache.insert(key(i), listing(i, i));
        fixture::cache.insert(review(i), rating(1 + i % 5));
    }
}

static void reply(const QString &id, const QByteArray &value, bool lost = false) {
    emit ListingsLoader::instance()->loaded(id, value, lost);
}

static void quote(double usd) {
    fixture::rates["USD"] = usd;
    emit CurrencyExchangeRatesProvider::instance()->ratesUpdated();
}

static IDs ids(const QAbstractItemModel &model) {
    IDs result;
    for(int i = 0; i < model.rowCount(); ++i) {
        const auto item = model.index(i, 0).data(ListingsModel::ModelDataRole).toMap();
        result.append(item.value("key").toString().mid(1).toInt());
    }
    return result;
}

class PageContext : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool logged MEMBER logged CONSTANT)
public:
    bool logged = false;
    Q_INVOKABLE bool hasFavorited(const QString &) const { return true; }
    Q_INVOKABLE bool getBool(const QString &) const { return true; }
    Q_INVOKABLE QString getString(const QString &name) const {
        return name == "theme" ? "DefaultDark" : "USD";
    }
    Q_INVOKABLE QString getDisplayNameByUserId(const QString &id) const { return id; }
    Q_INVOKABLE bool isSupportedCurrency(const QString &code) const {
        return code == "USD" || code == "XMR";
    }
    Q_INVOKABLE QString getCurrencySign(const QString &) const { return "$"; }
    Q_INVOKABLE int getCurrencyDecimals(const QString &code) const { return code == "XMR" ? 12 : 2; }
    Q_INVOKABLE QVariantList getCategoryList(bool) const {
        return {QVariantMap{{"name", "Electronics"}, {"id", 2}}};
    }
    Q_INVOKABLE int getCategoryProductCount(int) const { return 28; }
    Q_INVOKABLE int getProductStarCount(const QVariantList &values) const { return values.size(); }
    Q_INVOKABLE double getProductAverageStars(const QVariantList &values) const {
        double sum = 0;
        for(const auto &v : values) sum += v.toMap().value("stars").toInt();
        return values.isEmpty() ? 0 : sum / values.size();
    }
signals:
    void userChanged();
    void userLogged();
};

static QQuickItem *firstCard(QQuickItem *root) {
    if(!root) return nullptr;
    if(root->isVisible() && root->property("listingKey").toString() == key(1)
       && root->property("favorited").isValid()) return root;
    for(auto *child : root->childItems())
        if(auto *card = firstCard(child)) return card;
    return nullptr;
}

class CatalogTest : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() {
        qmlRegisterType<ListingsModel>("neroshop.ListingsModel", 1, 0, "ListingsModel");
        qmlRegisterUncreatableType<EnumWrapper>("neroshop.Enums", 1, 0, "Enum", "Enums only");
        qmlRegisterSingletonType<CurrencyExchangeRatesProvider>(
            "neroshop", 1, 0, "CurrencyExchangeRatesProvider", &CurrencyExchangeRatesProvider::qmlInstance);
        qmlRegisterSingletonType(QUrl("qrc:/qml/components/CurrencyExchangeRates.qml"),
                                 "neroshop.CurrencyExchangeRates", 1, 0, "CurrencyExchangeRates");
        QCOMPARE(sqlite3_open(":memory:", &fixture::database), SQLITE_OK);
        sql("CREATE VIRTUAL TABLE mappings USING fts5(key, search_term, content)");
    }

    void init() {
        sql("DELETE FROM mappings");
        fixture::cache.clear();
        fixture::reads.clear();
        fixture::rates.clear();
    }

    void cleanupTestCase() {
        QCOMPARE(sqlite3_close(fixture::database), SQLITE_OK);
    }

    void search() {
        sql("INSERT INTO mappings VALUES('k1','tea bags','listing'),('k2','coffee beans','listing')");
        fixture::cache.insert(key(1), listing(1, 1).replace("Item 1", "Tea bags"));
        fixture::cache.insert(key(2), listing(2, 2).replace("Item 2", "Coffee beans"));
        PageContext context;
        QQuickWidget view;
        view.rootContext()->setContextProperty("Settings", &context);
        view.setResizeMode(QQuickWidget::SizeRootObjectToView);
        view.resize(520,180);
        view.setSource(QUrl::fromLocalFile(QFileInfo("tests/hcqt/Query.qml").absoluteFilePath()));
        QCOMPARE(view.status(), QQuickWidget::Ready);
        auto *root=view.rootObject();
        auto *model=root->findChild<ListingsModel *>();
        QVERIFY(model);
        view.show();
        QTest::qWait(100);
        auto click=[&](int y){ QTest::mouseClick(&view,Qt::LeftButton,Qt::NoModifier,QPoint(125,y)); };
        click(40);
        QTest::keyClicks(&view,"tea");
        QTRY_COMPARE(model->rowCount(),1);
        QCOMPARE(model->get(0)["product_name"].toString(),QString("Tea bags"));
        QTest::qWait(50);
        for(int i=0;i<3;i++) QTest::keyClick(&view,Qt::Key_Backspace);
        QTest::keyClicks(&view,"coffee");
        QTest::qWait(30);
        QCOMPARE(root->property("committed").toString(),QString("tea"));
        QCOMPARE(root->property("query").toString(),QString("coffee"));
        click(76);
        QTest::qWait(10);
        qInfo() << "pending" << root->property("query") << root->property("searches");
        QVERIFY2(root->property("searches").toInt()==0 && root->property("query")=="coffee","old suggestion replaced new input");
        QTRY_COMPARE(model->get(0)["product_name"].toString(),QString("Coffee beans"));
        click(40);
        QTest::qWait(60);
        click(76);
        QCOMPARE(root->property("result").toString(),QString("coffee beans"));
        QCOMPARE(root->property("searches").toInt(),1);
    }
};

QTEST_MAIN(CatalogTest)
#include "tst_catalog.moc"
