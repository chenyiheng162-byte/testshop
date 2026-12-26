#include "proxy_manager.hpp"

#include "../core/network/qt_http.hpp"
#include <QNetworkDiskCache>
#include <QNetworkProxy>
#include <QNetworkRequest>
#include <QStandardPaths>

namespace neroshop {
namespace {
// Qt can create multiple QML managers on different threads. Sample the route
// for each request on the manager's own thread, including after a mode change.
class QmlAccessManager final : public QNetworkAccessManager {
public:
    using QNetworkAccessManager::QNetworkAccessManager;

protected:
    QNetworkReply *createRequest(Operation op, const QNetworkRequest &request,
                                 QIODevice *outgoingData) override {
        const auto scheme = request.url().scheme();
        if ((scheme == QStringLiteral("https") || scheme == QStringLiteral("http")) &&
            !ProxyManager::prepareRequest(*this)) {
            // Return Qt's asynchronous invalid-URL reply without a network target.
            return QNetworkAccessManager::createRequest(GetOperation, QNetworkRequest(), nullptr);
        }
        return QNetworkAccessManager::createRequest(op, request, outgoingData);
    }
};
} // namespace

ProxyManager::ProxyManager(QObject *parent) : QObject(parent) {
    applyRoute();
}

ProxyManager::~ProxyManager() {
    qt_http::setRoute(true, 0);
}

QNetworkAccessManager *ProxyManager::create(QObject *parent) {
    auto *manager = new QmlAccessManager(parent);
    auto *cache = new QNetworkDiskCache(manager);
    cache->setCacheDirectory(QStandardPaths::writableLocation(QStandardPaths::CacheLocation));
    manager->setCache(cache);
    return manager;
}

bool ProxyManager::requestsAllowed() {
    return qt_http::allowed(QNetworkProxy::applicationProxy());
}

bool ProxyManager::prepareRequest(QNetworkAccessManager &manager) {
    return qt_http::prepareRequest(manager);
}

void ProxyManager::applyRoute() {
    qt_http::setRoute(m_torEnabled, m_port);
    emit networkProxyChanged();
}

void ProxyManager::updateTor(bool ready, bool failed, quint16 port, int progress) {
    const quint16 nextPort = ready && !failed ? port : 0;
    const bool routeChanged = nextPort != m_port;
    const bool statusChanged = m_failed != failed || m_progress != progress;
    m_port = nextPort;
    m_failed = failed;
    m_progress = progress;
    if (routeChanged && m_torEnabled) applyRoute();
    if (statusChanged) emit torStatusChanged();
}

void ProxyManager::useDefaultProxy() {
    // Only an explicit selection in Settings can opt out, for this session.
    m_torEnabled = false;
    applyRoute();
}

void ProxyManager::useTorProxy() {
    if (!m_torEnabled) {
        m_torEnabled = true;
        applyRoute();
    }
    if (m_failed) emit retryTorRequested();
}
} // namespace neroshop
