#include "gui/proxy_manager.hpp"
#include "core/network/tor_manager.hpp"
#include "core/network/qt_http.hpp"

#include <QCoreApplication>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QNetworkAccessManager>
#include <QNetworkProxy>
#include <QNetworkProxyFactory>
#include <QNetworkReply>
#include <QStandardPaths>
#include <QTimer>
#include <cassert>
#include <memory>
#include <future>

namespace {
void expectSocks(quint16 port) {
    const auto route = QNetworkProxy::applicationProxy();
    assert(route.type() == QNetworkProxy::Socks5Proxy);
    assert(route.hostName() == QStringLiteral("127.0.0.1"));
    assert(route.port() == port);
    assert(route.capabilities().testFlag(QNetworkProxy::HostNameLookupCapability));
    // The application default must also be closed for other Qt clients.
    const auto routes = QNetworkProxyFactory::proxyForQuery(
        QNetworkProxyQuery(QUrl(QStringLiteral("https://example.invalid/price"))));
    assert(routes.size() == 1 && routes.constFirst() == route);
}

class PendingReply final : public QNetworkReply {
public:
    explicit PendingReply(QObject *parent) : QNetworkReply(parent) {
        open(ReadOnly);
    }
    void complete() {
        setFinished(true);
        emit finished();
    }
    void abort() override {
        setError(OperationCanceledError, QStringLiteral("Aborted"));
        complete();
    }
    qint64 readData(char *, qint64) override { return -1; }
};

class PriceManager final : public QNetworkAccessManager {
public:
    PendingReply *reply = nullptr;
    QNetworkReply *createRequest(Operation, const QNetworkRequest &, QIODevice *) override {
        return reply = new PendingReply(this);
    }
};

void expectPriceDeadline(neroshop::ProxyManager &proxy) {
    const QUrl price(QStringLiteral("https://example.invalid/price"));
    PriceManager manager;
    const auto request = [&](int timeout) {
        if (!neroshop::qt_http::prepareRequest(manager)) return false;
        QEventLoop loop;
        QObject::connect(&manager, &QNetworkAccessManager::finished, &loop, &QEventLoop::quit);
        auto *reply = manager.get(QNetworkRequest(price));
        return neroshop::qt_http::waitForReply(*reply, loop, timeout);
    };
    assert(!request(50));
    assert(!manager.reply); // startup must not issue a request

    proxy.updateTor(true, false, 23456, 100);
    QTimer::singleShot(1, &manager, [&manager] { manager.reply->complete(); });
    assert(request(1000));
    QElapsedTimer elapsed;
    elapsed.start();
    assert(!request(50));
    assert(manager.proxy().port() == 23456);
    assert(manager.reply && manager.reply->error() == QNetworkReply::OperationCanceledError);
    assert(elapsed.elapsed() < 2000);

    // Switching routes should interrupt an outstanding request before its deadline.
    elapsed.restart();
    manager.reply = nullptr;
    QTimer::singleShot(1, &proxy, [&proxy] { proxy.updateTor(false, true, 0, 0); });
    assert(!request(5000));
    assert(manager.reply && manager.reply->error() == QNetworkReply::OperationCanceledError);
    assert(elapsed.elapsed() < 2000);
}

void expectBlocked(QNetworkAccessManager &manager) {
    // There must be no network target at all for a denied QML request.
    QEventLoop loop;
    QTimer::singleShot(2000, &loop, &QEventLoop::quit);
    auto *reply = manager.get(QNetworkRequest(QUrl(QStringLiteral("https://127.0.0.1:1/test"))));
    QObject::connect(reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
    if (!reply->isFinished()) loop.exec();
    assert(reply->isFinished() && reply->error() != QNetworkReply::NoError);
    assert(reply->request().url().isEmpty());
    reply->deleteLater();
}
}

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QStandardPaths::setTestModeEnabled(true);
    using neroshop::ProxyManager;
    neroshop::TorManager tor; // compile the GUI path without starting a process
    ProxyManager proxy;
    proxy.updateTor(tor.is_tor_ready(), tor.has_failed(), tor.get_socks_port(),
                    tor.get_bootstrap_progress());
    std::unique_ptr<QNetworkAccessManager> qml(proxy.create(nullptr));
    assert(proxy.isTorEnabled() && !proxy.networkAvailable());
    assert(!ProxyManager::requestsAllowed());
    int retries = 0;
    QObject::connect(&proxy, &ProxyManager::retryTorRequested, [&] { ++retries; });
    expectSocks(0);
    expectBlocked(*qml);
    expectPriceDeadline(proxy);
    proxy.updateTor(false, false, 9052, 90);
    expectSocks(0);
    proxy.updateTor(true, false, 0, 100);
    assert(!proxy.networkAvailable());
    expectSocks(0);

    proxy.updateTor(true, false, 19237, 100);
    assert(proxy.networkAvailable());
    expectSocks(19237);
    assert(std::async(std::launch::async, &ProxyManager::requestsAllowed).get());
    assert(ProxyManager::prepareRequest(*qml));
    assert(qml->proxy().port() == 19237);
    proxy.updateTor(true, false, 19239, 100);
    expectSocks(19239);
    assert(ProxyManager::prepareRequest(*qml));
    assert(qml->proxy().port() == 19239);
    proxy.updateTor(true, true, 19239, 100); // failure wins over stale readiness
    expectSocks(0);
    expectBlocked(*qml);

    // Losing Qt's application proxy is not permission to use clearnet.
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
    assert(!ProxyManager::requestsAllowed());
    expectBlocked(*qml);
    proxy.useTorProxy();
    assert(retries == 1);
    proxy.useDefaultProxy(); // only this explicit choice allows direct access
    assert(!proxy.isTorEnabled() && proxy.networkAvailable());
    assert(ProxyManager::prepareRequest(*qml));
    assert(qml->proxy().type() == QNetworkProxy::NoProxy);
    proxy.updateTor(false, false, 19239, 10);
    assert(QNetworkProxy::applicationProxy().type() == QNetworkProxy::NoProxy);
    proxy.useTorProxy();
    expectSocks(0);
    expectBlocked(*qml);
    proxy.updateTor(true, false, 19239, 100);
    expectSocks(19239);
}
