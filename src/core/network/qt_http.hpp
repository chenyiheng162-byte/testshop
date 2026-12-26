#pragma once

#include <atomic>
#include <QEventLoop>
#include <QNetworkAccessManager>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QTimer>

namespace neroshop::qt_http {
// A missing or replaced Qt application proxy must not authorize direct access.
// A positive value is a ready local SOCKS port. Zero pauses network requests.
inline constexpr int direct = -1;
inline std::atomic<int> selectedRoute{0};

inline QNetworkProxy torProxy(quint16 port) {
    // Port zero is an unusable local SOCKS endpoint. Default Qt managers
    // must not inherit a direct route during startup, failure or teardown.
    return QNetworkProxy(QNetworkProxy::Socks5Proxy, QStringLiteral("127.0.0.1"), port);
}

inline bool allowed(const QNetworkProxy &route) {
    const int expected = selectedRoute.load();
    if (expected == direct) return route.type() == QNetworkProxy::NoProxy;
    return expected > 0 && route.type() == QNetworkProxy::Socks5Proxy &&
           route.hostName() == QStringLiteral("127.0.0.1") && route.port() == expected &&
           route.capabilities().testFlag(QNetworkProxy::HostNameLookupCapability);
}

inline bool prepareRequest(QNetworkAccessManager &manager) {
    auto route = QNetworkProxy::applicationProxy();
    const bool canRequest = allowed(route);
    if (!canRequest) route = torProxy(0);
    if (manager.proxy() != route) {
        manager.clearConnectionCache();
        manager.setProxy(route);
    }
    return canRequest;
}

inline void setRoute(bool torEnabled, quint16 port) {
    selectedRoute.store(0);
    QNetworkProxy::setApplicationProxy(torEnabled ? torProxy(port)
                                                 : QNetworkProxy(QNetworkProxy::NoProxy));
    selectedRoute.store(torEnabled ? port : direct);
}

// Price adapters run their own event loops. Limit the entire request, even if
// the peer trickles data, and stop waiting when the selected route disappears.
inline bool waitForReply(QNetworkReply &reply, QEventLoop &loop, int timeoutMs = 10000) {
    const auto route = reply.manager()->proxy();
    const auto current = [&] {
        return allowed(route) && route == QNetworkProxy::applicationProxy();
    };
    QTimer deadline, poll;
    deadline.setSingleShot(true);
    QObject::connect(&deadline, &QTimer::timeout, &loop, &QEventLoop::quit);
    QObject::connect(&poll, &QTimer::timeout, &loop, [&] {
        if (!current()) loop.quit();
    });
    deadline.start(timeoutMs);
    poll.start(100);
    if (!reply.isFinished() && current()) loop.exec();
    if (!reply.isFinished()) {
        reply.abort();
        return false;
    }
    return deadline.isActive() && current() && reply.error() == QNetworkReply::NoError;
}
} // namespace neroshop::qt_http
