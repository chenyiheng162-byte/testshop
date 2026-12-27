#include "../src/gui/notification_manager.hpp"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QStandardPaths>
#include <QStringList>
#include <QTemporaryDir>
#include <QThread>
#include <QTimer>
#include <QVariant>
#include <thread>

class Toast : public QObject {
    Q_OBJECT
public:
    QStringList messages;
    Q_INVOKABLE void showNotification(QVariant text) {
        if (QThread::currentThread() != thread()) qFatal("Toast delivered off the main thread");
        messages << text.toString();
        if (messages.size() == 2) QCoreApplication::quit();
    }
};

int main(int argc, char **argv) {
    QTemporaryDir temp;
    if (!temp.isValid()) return 1;
    qputenv("XDG_CONFIG_HOME", temp.path().toUtf8());
    QCoreApplication app(argc, argv);
    app.setApplicationName("neroshop");
    QDir config(QStandardPaths::writableLocation(QStandardPaths::AppConfigLocation));
    if (!config.path().startsWith(temp.path() + '/')) return 77;
    if (!config.mkpath("plugins")) return 1;
    QFile file(config.filePath("plugins/test.lua"));
    if (!file.open(QIODevice::WriteOnly)) return 1;
    file.write(R"(
        local block
        function onNewBlock(height) block = height return "ignored" end
        function onOutputReceived(amount, status, text)
            if status == "incoming" then while true do end end
            return text .. " at block " .. block
        end
    )");
    file.close();

    Toast toast;
    auto *manager = neroshop::NotificationManager::instance(&toast);
    std::thread([manager] {
        manager->walletEvent("onNewBlock", {"42"});
        manager->walletEvent("onOutputReceived", {"1", "incoming"}, "Incoming");
        manager->walletEvent("onOutputReceived", {"1", "confirmed"}, "Received");
    }).join();
    QTimer::singleShot(5000, &app, &QCoreApplication::quit);
    app.exec();
    return toast.messages == QStringList{"Incoming", "Received at block 42"} ? 0 : 1;
}

#include "notification_manager_test.moc"
