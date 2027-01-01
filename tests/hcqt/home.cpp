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
#include <QQuickView>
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
        sql("CREATE TABLE mappings(key TEXT, search_term TEXT, content TEXT)");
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

    void qmlPages_data() {
        QTest::addColumn<QString>("name");
        QTest::addColumn<bool>("logged");
        QTest::newRow("home-guest") << QString("HomePage") << false;
        QTest::newRow("home-member") << QString("HomePage") << true;
    }

    void qmlPages() {
        QFETCH(QString, name);
        QFETCH(bool, logged);
        seed();
        quote(100);
        PageContext context;
        context.logged = logged;
        QStringList warnings;
        {
            QQuickView view;
            const bool compact = qEnvironmentVariableIsSet("SMALL_VIEW");
            const QSize target = compact ? QSize(1024,600) : QSize(1280,900);
            if(!compact) view.setFlags(Qt::Window | Qt::FramelessWindowHint);
            view.setMinimumSize(target);
            QCOMPARE(QGuiApplication::platformName(), QString("cocoa"));
            auto *engine = view.engine();
            connect(engine, &QQmlEngine::warnings, this, [&](const QList<QQmlError> &errors) {
                for(const auto &error : errors) warnings.append(error.toString());
            });
            engine->addImportPath("qrc:/assets/fonts");
            for(const auto *role : {"Backend", "Settings", "User"})
                view.rootContext()->setContextProperty(role, &context);
            const QVariantMap choice{{"currentIndex", 0}};
            view.rootContext()->setContextProperty("settingsDialog", QVariantMap{
                {"currency", QVariantMap{{"currentText", "USD"}}},
                {"catalogPriceBox", choice}, {"catalogViewBox", choice},
                {"lastUsedListingSorting", 0}, {"gridDetailsAlignCenter", false},
                {"hideProductDetails", false}, {"hideNsfwProducts", true}, {"hideIllicitProducts", true}
            });
            view.setResizeMode(QQuickView::SizeRootObjectToView);
            view.setColor(QColor("#131415"));
            view.resize(target);
            view.setSource(QUrl("qrc:/qml/pages/" + name + ".qml"));
            view.setTitle(QString::fromLatin1(QTest::currentDataTag()));
            view.show();
            QVERIFY(QTest::qWaitForWindowExposed(&view, 10000));
            QVERIFY(view.isVisible() && view.isExposed());
            qInfo() << QGuiApplication::platformName() << view.title()
                    << "exposed" << view.isExposed() << view.size() << view.devicePixelRatio();
            QTRY_VERIFY(view.status() != QQuickView::Loading);
            view.resize(target);
            QTest::qWait(450);
            // Capture only the exposed Cocoa window, at native scale.
            const QImage shot = view.grabWindow();
            qInfo() << "final view" << view.size() << "frame buffer" << shot.size();
            if(!shot.isNull()) shot.save("capture-" + QString::fromLatin1(QTest::currentDataTag()) + ".png");
            QCOMPARE(view.size(), target);
            QCOMPARE(shot.size(), view.size() * view.devicePixelRatio());
            bool painted = false;
            for(int y = 0; y < shot.height() && !painted; y += 8)
                for(int x = 0; x < shot.width(); x += 8)
                    if(shot.pixel(x,y) != shot.pixel(0,0)) { painted = true; break; }
            QVERIFY(painted);
            const auto file = QString::fromLatin1(QTest::currentDataTag()) + ".png";
            const bool saved = !shot.isNull() && shot.save(file);
            for(const auto &error : view.errors()) qInfo().noquote() << error.toString();
            QCOMPARE(view.status(), QQuickView::Ready);
            QVERIFY2(saved, qPrintable(file));
            QFile::remove("capture-" + file);
            auto *root = view.rootObject();
            QVERIFY(root);
            auto *source = root->findChild<ListingsModel *>();
            QVERIFY(source);
            {
                if(compact) {
                    QTRY_COMPARE(source->rowCount(),3);
                    QCOMPARE(ids(*source),range(1,3));
                } else {
                view.setMinimumSize(QSize(0,0));
                QTRY_COMPARE(source->rowCount(), 8);
                QCOMPARE(ids(*source), range(1, 8));
                // A shorter viewport keeps one row. Growing it must restore the second row.
                view.resize(1280, 600);
                QTRY_COMPARE(source->rowCount(), 4);
                QCOMPARE(ids(*source), range(1, 4));
                view.resize(1280, 900);
                QTRY_COMPARE(source->rowCount(), 8);
                QCOMPARE(ids(*source), range(1, 8));
                }
            }
            QTRY_VERIFY(firstCard(root));
            QPointer<QQuickItem> card = firstCard(root);
            QCOMPARE(card->property("favorited").toBool(), logged);
            QCOMPARE(card->property("productName").toString(), QString("Item 1"));
            int buttons = 0;
            for(auto *item : card->findChildren<QQuickItem *>()) {
                if(item->property("variant").toString() != "icon") continue;
                ++buttons;
                QCOMPARE(item->isVisible(), logged);
            }
            QCOMPARE(buttons, 1);
            QTRY_VERIFY(card && card->property("ratingsCount").toInt() == 1);
        }
        QVERIFY2(warnings.isEmpty(), qPrintable(warnings.join('\n')));
    }
};

QTEST_MAIN(CatalogTest)
#include "tst_catalog.moc"
