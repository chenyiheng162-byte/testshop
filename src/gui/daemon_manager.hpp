#pragma once

#include <atomic>
#include <memory>
#include <QObject>
#include <QTimer>

namespace neroshop {

class DaemonRecovery;

class DaemonManager : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool daemonRunning READ isDaemonRunning NOTIFY daemonRunningChanged)
    Q_PROPERTY(bool daemonConnected READ isDaemonConnected NOTIFY daemonConnectedChanged)
    Q_PROPERTY(double daemonProgress READ getDaemonProgress NOTIFY daemonProgressChanged)
    Q_PROPERTY(QString daemonStatusText READ getDaemonStatusText NOTIFY daemonStatusTextChanged)
public:
    explicit DaemonManager(QObject *parent = nullptr);
    ~DaemonManager() override;

    double getDaemonProgress() const;
    QString getDaemonStatusText() const;
    Q_INVOKABLE bool isDaemonRunning() const;
    Q_INVOKABLE bool isDaemonConnected() const;
    static bool isDaemonServerBound();

public slots:
    void startDaemonProcessDetached();
    void stop();

signals:
    void daemonRunningChanged(bool running);
    void daemonConnectedChanged();
    void daemonProgressChanged();
    void daemonStatusTextChanged();
    void requestFailed(const QString& reason);

private:
    bool tryLaunch(const std::atomic<bool>& stopping);
    void updateStatus();
    QTimer timer;
    std::unique_ptr<DaemonRecovery> recovery;
    bool m_daemonConnected = false;
    bool stopping = false;
};

}
