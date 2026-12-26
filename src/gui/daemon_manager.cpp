#include "daemon_manager.hpp"

#include <QFile>

#include <iostream>
#include <QFutureWatcher>
#include <QTimer>
#include <QProcessEnvironment>
#include <QtConcurrent>

#include "../neroshop_config.hpp"
#include "../core/protocol/transport/client.hpp"

neroshop::DaemonManager::DaemonManager(QObject *parent)
    : QObject{parent}, m_daemonRunning(false), m_daemonConnected(false)//, pid(-1)
{}

neroshop::DaemonManager::~DaemonManager() {
    if(m_daemonConnected) {
        disconnect();
    }
    #ifdef NEROSHOP_DEBUG    
    std::cout << "daemon manager deleted\n";
    #endif
}

qint64 neroshop::DaemonManager::pid(-1);

void neroshop::DaemonManager::startDaemonProcess()
{
    // Check if the daemon is already running
    if (m_daemonRunning)
        return;

    #ifdef Q_OS_WIN
    QString program = "neroshopd.exe";
    #else
    QString program;
    if (QFile::exists("neroshopd.AppImage")) {
        program = "./neroshopd.AppImage";
    } else {
        program = "./neroshopd";
    }
    #endif
    QStringList arguments;  // Optional command-line arguments for the daemon

    if(isDaemonRunningAlready()) {
        std::cout << "\033[35m" << program.toStdString() << " was already running in the background\033[0m\n";
        setDaemonRunning(true);
        return;
    }
    
    // Start the daemon process
    daemonProcess.start(program, arguments, QIODevice::ReadWrite);
    if (daemonProcess.waitForStarted()) {
        // Daemon process started successfully
        setDaemonRunning(true);
    } else {
        // Failed to start the daemon process
    }
}

void neroshop::DaemonManager::startDaemonProcessDetached() {
    // Check if an internally started daemon is already running (and also connected)
    if (m_daemonRunning)
        return;

    if (!isDaemonRunningAlready()) {
        const auto bin = QCoreApplication::applicationDirPath();
#ifdef Q_OS_WIN
        const auto program = bin + "/neroshopd.exe";
#else
        const auto program = QFile::exists(bin + "/neroshopd.AppImage")
                           ? bin + "/neroshopd.AppImage" : bin + "/neroshopd";
#endif
        QProcess daemon;
        daemon.setProgram(program);
        auto env = QProcessEnvironment::systemEnvironment();
        env.insert("NEROSHOP_GUI_PID", QString::number(QCoreApplication::applicationPid()));
        daemon.setProcessEnvironment(env);
        if (!daemon.startDetached(&pid)) {
            std::cerr << "Could not launch neroshopd\n";
            return;
        }
    }
    setDaemonRunning(true);
    connectToDaemon();
}

void neroshop::DaemonManager::terminateDaemonProcess() {
    #ifdef Q_OS_WIN
    QString program = "neroshopd.exe";
    #else
    QString program = "neroshopd";
    #endif
    
    // Create a QProcess object
    QProcess process;

    // Set the program to the name or path of the daemon process
    process.setProgram(program);

    // Terminate the process
    process.terminate();
    process.waitForFinished();
}

void neroshop::DaemonManager::connectToDaemon() {
    // A failed Tor startup may leave no IPC server. Retry without keeping
    // a detached waiter alive past the Qt object it was going to notify.
    auto* watcher = new QFutureWatcher<bool>(this);
    QObject::connect(watcher, &QFutureWatcher<bool>::finished, this, [this, watcher] {
        const bool connected = watcher->result();
        watcher->deleteLater();
        if (connected) setDaemonConnected(true);
        else QTimer::singleShot(1000, this, &DaemonManager::connectToDaemon);
    });
    watcher->setFuture(QtConcurrent::run([] {
        return DaemonManager::isDaemonServerBound() &&
               Client::get_main_client()->connect(NEROSHOP_IPC_DEFAULT_PORT, "127.0.0.1");
    }));
}

void neroshop::DaemonManager::disconnect() {
    Client * client = Client::get_main_client();
    if(client->get_socket() != -1) { // also after the daemon dropped the connection
        client->disconnect();
        setDaemonConnected(false);
        setDaemonRunning(false);
        std::cout << "\033[91;1mdisconnected from neroshopd\033[0m\n";
    }
}

// TODO: don't use isSAMBridgePortBound() when network is set to Tor

double neroshop::DaemonManager::getDaemonProgress() const {
    // Return the progress value (between 0.0 and 1.0) based on the daemon state
    if(m_daemonConnected) return 1.0;
    bool samEnabled = isSAMBridgePortBound();
    if(m_daemonRunning && samEnabled) return 0.5; // Waiting or Launching state
    return 0.0;
}

QString neroshop::DaemonManager::getDaemonStatusText() const {
    // Return the appropriate status text based on the daemon state
    if(m_daemonConnected) return "Connected";
    bool samEnabled = isSAMBridgePortBound();
    if(m_daemonRunning && samEnabled) return "Starting";
    return "Disconnected";
}

void neroshop::DaemonManager::setDaemonRunning(bool running) {
    if (m_daemonRunning != running) {
        m_daemonRunning = running;
        emit daemonRunningChanged(running);
        emit daemonProgressChanged();
        emit daemonStatusTextChanged();
    }
}

void neroshop::DaemonManager::setDaemonConnected(bool connected) {
    if (m_daemonConnected != connected) {
        m_daemonConnected = connected;
        emit daemonConnectedChanged();
        emit daemonProgressChanged();
        emit daemonStatusTextChanged();
    }
}

bool neroshop::DaemonManager::isDaemonRunning() const
{
    return m_daemonRunning;
}

bool neroshop::DaemonManager::isDaemonRunningAlready()
{
    #ifdef Q_OS_WIN
    QString program = "neroshopd.exe";
    #else
    QString program = "neroshopd"; // will work with AppImage as well
    #endif
    
    QProcess process;
    process.start("pgrep", QStringList() << program); // specific to Linux-based systems
    if (!process.waitForFinished(250)) {
        if (process.state() != QProcess::NotRunning) process.kill();
        return false;
    }
    return process.exitStatus() == QProcess::NormalExit && process.exitCode() == 0;
}

bool neroshop::DaemonManager::isDaemonServerBound() {
    int sockfd = socket(AF_INET, SOCK_STREAM, 0);
    if (sockfd == -1) {
        std::cerr << "Failed to create socket\n";
        return false;
    }

    struct sockaddr_in serverAddress{};
    serverAddress.sin_family = AF_INET;
    serverAddress.sin_addr.s_addr = INADDR_ANY;
    serverAddress.sin_port = htons(NEROSHOP_IPC_DEFAULT_PORT);

    int result = bind(sockfd, (struct sockaddr*) &serverAddress, sizeof(serverAddress));
    close(sockfd);

    return (result == -1); // If bind fails, daemon is already bound to port
}

bool neroshop::DaemonManager::isDaemonConnected() const {
    return m_daemonConnected;
}

bool neroshop::DaemonManager::isDaemonDHTServerBound() {
    int sockfd = socket(AF_INET, SOCK_DGRAM, 0);
    if (sockfd == -1) {
        std::cerr << "Failed to create socket\n";
        return false;
    }

    struct sockaddr_in serverAddress{};
    serverAddress.sin_family = AF_INET;
    serverAddress.sin_addr.s_addr = INADDR_ANY;
    serverAddress.sin_port = htons(NEROSHOP_P2P_DEFAULT_PORT);

    int result = bind(sockfd, (struct sockaddr*) &serverAddress, sizeof(serverAddress));
    close(sockfd);

    return (result == -1);
}

bool neroshop::DaemonManager::isSAMBridgePortBound() {
    constexpr int SAM_BRIDGE_PORT = 7656;  // Default SAM bridge port

    int sockfd = socket(AF_INET, SOCK_STREAM, 0);
    if (sockfd == -1) {
        std::cerr << "Failed to create socket for SAM bridge port check\n";
        return false; // Assume not bound if socket can't be created
    }

    struct sockaddr_in serverAddress{};
    serverAddress.sin_family = AF_INET;
    serverAddress.sin_addr.s_addr = INADDR_ANY;  // Listen on all interfaces (localhost included)
    serverAddress.sin_port = htons(SAM_BRIDGE_PORT);

    // Try to bind the port
    int result = bind(sockfd, (struct sockaddr*) &serverAddress, sizeof(serverAddress));
    close(sockfd);

    // If bind fails (returns -1), port is already bound => SAM bridge likely running
    return (result == -1);
}

