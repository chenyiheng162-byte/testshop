#include "openalias_resolver.hpp"
#include "../core/network/openalias.hpp"

#include <QHostAddress>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

namespace neroshop {
namespace {
constexpr int maxResponse = 65535;
constexpr int timeoutMs = 15000;

bool permittedProxy(const QNetworkProxy& proxy) {
    return proxy.type() == QNetworkProxy::Socks5Proxy
        && proxy.hostName() == QStringLiteral("127.0.0.1") && proxy.port() != 0
        && proxy.capabilities().testFlag(QNetworkProxy::TunnelingCapability)
        && proxy.capabilities().testFlag(QNetworkProxy::HostNameLookupCapability);
}

bool validResolver(const QUrl& url) {
    // Qt may bypass a proxy for loopback destinations. Only accept an HTTPS
    // service with an ordinary DNS hostname, without credentials or URL templates.
    const QString host = url.host();
    return url.isValid() && url.scheme() == QStringLiteral("https")
        && !url.authority().contains('@') && !url.hasQuery() && !url.hasFragment()
        && url.port(443) > 0 && !url.path().isEmpty()
        && QHostAddress(host).isNull() && !host.endsWith(".localhost", Qt::CaseInsensitive)
        && !host.endsWith(".local", Qt::CaseInsensitive)
        && !host.contains('@') && openalias::normalize(host.toStdString()).has_value();
}
} // namespace

OpenAliasResolver::OpenAliasResolver(QObject* parent)
    : OpenAliasResolver(*new QNetworkAccessManager, parent) {
    network_->setParent(this);
}

OpenAliasResolver::OpenAliasResolver(QNetworkAccessManager& network, QObject* parent)
    : QObject(parent), network_(&network) {
    deadline_.setSingleShot(true);
    connect(&deadline_, &QTimer::timeout, this, [this] {
        reset(tr("The OpenAlias lookup timed out."));
    });
}

void OpenAliasResolver::reset(const QString& error) {
    deadline_.stop();
    if (reply_) {
        auto* old = reply_;
        reply_ = nullptr;
        old->disconnect(this);
        if (!old->isFinished()) old->abort();
        old->deleteLater();
    }
    alias_.clear();
    endpoint_.clear();
    candidate_.clear();
    error_ = error;
    emit changed();
}

void OpenAliasResolver::cancel() {
    reset();
}

bool OpenAliasResolver::isCurrent(const QString& alias, const QString& endpoint) const {
    const auto active = QNetworkProxy::applicationProxy();
    return !candidate_.isEmpty() && alias == alias_ && endpoint == endpoint_
        && permittedProxy(active) && proxy_ == active;
}

void OpenAliasResolver::lookup(const QString& alias, const QString& endpoint) {
    cancel();
    const auto query = openalias::make_query(alias.toStdString());
    if (!query) return reset(tr("Invalid OpenAlias name."));
    const QUrl url(endpoint, QUrl::StrictMode);
    if (!validResolver(url))
        return reset(tr("Enter the HTTPS URL of a DNS-over-HTTPS resolver."));
    proxy_ = QNetworkProxy::applicationProxy();
    if (!permittedProxy(proxy_))
        return reset(tr("The Tor proxy is not ready. Try again later."));

    alias_ = alias;
    endpoint_ = endpoint;
    // This manager belongs to the dialog. Never reuse a connection opened
    // before a change of proxy, even when the resolver URL is unchanged.
    network_->clearConnectionCache();
    network_->setProxy(proxy_);
    QNetworkRequest request(url);
    request.setRawHeader("Accept", "application/dns-message");
    request.setRawHeader("Content-Type", "application/dns-message");
    request.setRawHeader("Accept-Encoding", "identity");
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    request.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    request.setAttribute(QNetworkRequest::CacheSaveControlAttribute, false);
    request.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::AuthenticationReuseAttribute, QNetworkRequest::Manual);

    reply_ = network_->post(request, QByteArray::fromStdString(*query));
    reply_->setReadBufferSize(maxResponse + 1);
    connect(reply_, &QNetworkReply::readyRead, this, [this] {
        if (reply_->bytesAvailable() > maxResponse)
            reset(tr("The resolver response was too large."));
    });
    connect(reply_, &QNetworkReply::finished, this, &OpenAliasResolver::finish);
    deadline_.start(timeoutMs);
    emit changed();
}

void OpenAliasResolver::finish() {
    deadline_.stop();
    auto* reply = reply_;
    reply_ = nullptr;
    reply->disconnect(this);
    reply->deleteLater();

    const auto active = QNetworkProxy::applicationProxy();
    if (!permittedProxy(active) || proxy_ != active
        || reply->error() != QNetworkReply::NoError
        || reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200
        || reply->rawHeader("Content-Type").split(';').value(0).trimmed().toLower() != "application/dns-message"
        || reply->bytesAvailable() > maxResponse) {
        return reset(tr("OpenAlias lookup failed. Check the proxy and resolver."));
    }
    const auto answer = openalias::parse_response(alias_.toStdString(), reply->read(maxResponse + 1).toStdString());
    if (!answer) {
        return reset(tr("No unique Monero address with the resolver’s DNSSEC flag was found."));
    }
    candidate_ = QString::fromStdString(*answer);
    emit changed();
}

} // namespace neroshop
