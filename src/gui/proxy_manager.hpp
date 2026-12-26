#pragma once

#include <QObject>
#include <QNetworkAccessManager>
#include <QQmlNetworkAccessManagerFactory>

namespace neroshop {

class ProxyManager : public QObject, public QQmlNetworkAccessManagerFactory {
    Q_OBJECT
    Q_PROPERTY(bool torEnabled READ isTorEnabled NOTIFY networkProxyChanged)
    Q_PROPERTY(bool networkAvailable READ networkAvailable NOTIFY networkProxyChanged)
    Q_PROPERTY(bool torFailed READ torFailed NOTIFY torStatusChanged)
    Q_PROPERTY(int torProgress READ torProgress NOTIFY torStatusChanged)
public:
    explicit ProxyManager(QObject *parent = nullptr);
    ~ProxyManager() override;

    QNetworkAccessManager *create(QObject *parent) override;
    void updateTor(bool ready, bool failed, quint16 port, int progress);
    bool isTorEnabled() const { return m_torEnabled; }
    bool networkAvailable() const { return !m_torEnabled || m_port != 0; }
    bool torFailed() const { return m_failed; }
    int torProgress() const { return m_progress; }

    Q_INVOKABLE void useDefaultProxy();
    Q_INVOKABLE void useTorProxy();

    // These read Qt's process-wide proxy, never UI state from a worker thread.
    static bool requestsAllowed();
    static bool prepareRequest(QNetworkAccessManager &manager);

signals:
    void networkProxyChanged();
    void torStatusChanged();
    void retryTorRequested();

private:
    void applyRoute();
    bool m_torEnabled = true;
    bool m_failed = false;
    quint16 m_port = 0;
    int m_progress = 0;
};

} // namespace neroshop
