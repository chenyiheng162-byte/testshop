#include <QtTest>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QPointer>
#include <memory>
#include "account.hpp"

class LoginTest : public QObject {
    Q_OBJECT
private slots:
    void dispatchesOnlyToTheInitiatingPage() {
        Account backend;
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("Backend", &backend);
        QQmlComponent page(&engine);
        page.setData(R"QML(
            import QtQml 2.12
            QtObject {
                id: mainPage
                property string received: ""
                property QtObject button: QtObject {
                    id: loginButton
                    function finishFileLogin(error, count) { mainPage.received += "file/" + error + "/" + count + ";" }
                    function finishSeedLogin(error) { mainPage.received += "seed/" + error + ";" }
                }
                function finishRegistration(result) { received += "registration/" + result[0] + "/" + result[1] + ";" }
                function finishGeneration(error, path, words) { received += "generate/" + error + "/" + path + "/" + words.length + ";" }
                function finishWalletSync(missing, connected, node) {
                    received += "sync/" + missing + "/" + connected + "/" + node + ";"
                }
                property QtObject subscription:
        )QML"
#include "connections.inc"
        "\n}", QUrl());
        QVERIFY2(page.isReady(), qPrintable(page.errorString()));
        std::unique_ptr<QObject> original(page.create());
        std::unique_ptr<QObject> next(page.create());
        QVERIFY(original && next);
        QPointer<QObject> owner = original.get();
        QMetaObject::invokeMethod(&backend, [&] {
            emit backend.fileLoginFinished(owner.data(), 7, 11);
            emit backend.seedLoginFinished(owner.data(), 13);
            emit backend.registrationFinished(owner.data(), QVariantList{true, "key"});
            emit backend.generationFinished(owner.data(), 17, "folder", QStringList{"example"});
            emit backend.walletSyncStarted(owner.data(), false, true, "node");
        }, Qt::QueuedConnection);
        QCOMPARE(original->property("received").toString(), QString());
        QTRY_COMPARE(original->property("received").toString(),
                     QString("file/7/11;seed/13;registration/true/key;generate/17/folder/1;sync/false/true/node;"));
        QCOMPARE(next->property("received").toString(), QString());
        original.reset();
        QVERIFY(owner.isNull());
        emit backend.seedLoginFinished(owner.data(), 23);
        emit backend.fileLoginFinished(next.get(), 0, 29);
        QCOMPARE(next->property("received").toString(), QString("file/0/29;"));
    }
};

QTEST_GUILESS_MAIN(LoginTest)
#include "login_qt.moc"
