#include "daemon_manager.hpp"
#include "daemon_recovery.hpp"
#include "../neroshop_config.hpp"

#include <QCoreApplication>
#include "daemon_path.hpp"
#include <QLockFile>
#include <QProcess>
#include <QStandardPaths>

#ifdef Q_OS_WIN
#include <windows.h>
#include <tlhelp32.h>
#endif

namespace neroshop {

// An unavailable process list is not evidence that the daemon has exited.
static bool daemonAbsent() {
#ifdef Q_OS_WIN
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE) return false;
    PROCESSENTRY32W entry{};
    entry.dwSize = sizeof(entry);
    bool absent = false;
    if (Process32FirstW(snapshot, &entry)) {
        do {
            if (QString::fromWCharArray(entry.szExeFile).compare("neroshopd.exe", Qt::CaseInsensitive) == 0) {
                CloseHandle(snapshot);
                return false;
            }
        } while (Process32NextW(snapshot, &entry));
        absent = GetLastError() == ERROR_NO_MORE_FILES;
    }
    CloseHandle(snapshot);
    return absent;
#elif defined(Q_OS_UNIX)
    QProcess process;
    // Linux truncates the executable name to 15 characters.
    process.start("pgrep", QStringList{"-x", "neroshopd(\\.AppIm(age)?)?"});
    return process.waitForFinished(1000) && process.exitStatus() == QProcess::NormalExit
        && process.exitCode() == 1;
#else
    return false;
#endif
}

bool DaemonManager::tryLaunch(const std::atomic<bool>& stopping) {
    // Serialize check-and-start across windows. The process check also covers
    // a daemon that is starting Tor and has not bound IPC yet.
    const auto dir = QStandardPaths::writableLocation(QStandardPaths::AppConfigLocation);
    if (dir.isEmpty()) return false;
    QLockFile lock(dir + "/neroshopd-start.lock");
    if (!lock.tryLock(0) || !daemonAbsent() || !ipcPortAvailable(NEROSHOP_IPC_DEFAULT_PORT)) return false;

    const auto program = find_daemon(std::filesystem::u8path(QCoreApplication::applicationDirPath().toStdString()),
                                     qEnvironmentVariable("PATH").toStdString());
    if (stopping) return false;
    QProcess process;
    process.setProgram(QString::fromStdString(program.u8string()));
#ifdef Q_OS_WIN
    process.setStandardOutputFile(QProcess::nullDevice());
    process.setStandardErrorFile(QProcess::nullDevice());
    process.setCreateProcessArgumentsModifier([](QProcess::CreateProcessArguments* args) {
        args->flags &= ~CREATE_NEW_CONSOLE;
        args->flags |= CREATE_NO_WINDOW;
    });
#endif
    if (program.empty() || !process.startDetached()) {
        QMetaObject::invokeMethod(this, [this] {
            if (!this->stopping && !isDaemonServerBound())
                emit requestFailed(tr("Could not start neroshopd. Check that it is executable and next to neroshop or on PATH."));
        }, Qt::QueuedConnection);
    }
    return true;
}

DaemonManager::DaemonManager(QObject *parent) : QObject(parent) {
    connect(&timer, &QTimer::timeout, this, &DaemonManager::updateStatus);
    connect(QCoreApplication::instance(), &QCoreApplication::aboutToQuit, this, &DaemonManager::stop);
}

DaemonManager::~DaemonManager() {
    stop();
}

void DaemonManager::startDaemonProcessDetached() {
    if (stopping || recovery) return;
    recovery = std::make_unique<DaemonRecovery>(*Client::get_main_client(), [] {
        auto candidate = std::make_unique<Client>();
        if (!candidate->connect(NEROSHOP_IPC_DEFAULT_PORT, NEROSHOP_LOOPBACK_ADDRESS)) candidate.reset();
        return candidate;
    }, &Client::ping, [this](const auto& stop) { return tryLaunch(stop); });
    timer.start(100);
}

void DaemonManager::stop() {
    stopping = true;
    timer.stop();
    if (recovery) recovery->requestStop();
}

void DaemonManager::updateStatus() {
    const bool connected = isDaemonServerBound();
    if (m_daemonConnected != connected) {
        m_daemonConnected = connected;
        emit daemonRunningChanged(connected);
        emit daemonConnectedChanged();
        emit daemonProgressChanged();
        emit daemonStatusTextChanged();
    }
    switch (Client::get_main_client()->take_request_failure()) {
    case RequestFailure::ReadFailed:
        emit requestFailed(tr("Could not reach neroshopd. Please try again."));
        break;
    case RequestFailure::WriteNotSent:
        emit requestFailed(tr("Your request was not sent. Please try again."));
        break;
    case RequestFailure::WriteUnconfirmed:
        emit requestFailed(tr("No reply from neroshopd. Check whether your changes went through before trying again."));
        break;
    case RequestFailure::None:
        break;
    }
}

bool DaemonManager::isDaemonServerBound() {
    // Login and registration also need a verified connection, not just a busy port.
    return Client::get_main_client()->is_connected();
}

bool DaemonManager::isDaemonRunning() const {
    return m_daemonConnected;
}

bool DaemonManager::isDaemonConnected() const {
    return m_daemonConnected;
}

double DaemonManager::getDaemonProgress() const {
    return m_daemonConnected ? 1.0 : 0.0;
}

QString DaemonManager::getDaemonStatusText() const {
    return m_daemonConnected ? tr("Connected") : tr("Disconnected");
}

}
