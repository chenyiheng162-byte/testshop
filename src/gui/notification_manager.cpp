#include "notification_manager.hpp"
#include "../neroshop_config.hpp"

#include <QCoreApplication>
#include <QMetaObject>
#include <QVariant>

namespace neroshop {

NotificationManager::NotificationManager(QObject *toastObject, QObject *parent)
    : QObject(parent), m_toastObject(toastObject)
{
    // Load once, then run callbacks in arrival order, away from both GUI and wallet.
    m_worker.setMaxThreadCount(1);
    m_worker.start([this] {
        auto path = std::filesystem::u8path(get_default_config_path());
        if (!path.empty()) path /= "plugins";
        m_plugins = std::make_unique<PluginManager>(path);
        m_enabled = !m_plugins->empty();
    });
}

NotificationManager::~NotificationManager() {
    m_worker.clear();
    m_worker.waitForDone();
}

void NotificationManager::walletEvent(std::string hook, std::vector<std::string> args, const QString &message) {
    // Sync can report thousands of blocks. Limit the backlog of silent events.
    if (message.isEmpty() && (!m_enabled || m_pending >= 32)) return;
    ++m_pending;
    m_worker.start([this, hook = std::move(hook), args = std::move(args), message] {
        auto text = m_plugins->formatToast(hook, args, message.toStdString());
        if (!text.empty()) showToast(QString::fromStdString(text));
        --m_pending;
    });
}

void NotificationManager::showToast(const QString &message) {
    QMetaObject::invokeMethod(this, [this, message] {
        if (m_toastObject)
            QMetaObject::invokeMethod(m_toastObject, "showNotification", Q_ARG(QVariant, QVariant(message)));
    }, Qt::QueuedConnection);
}

NotificationManager* NotificationManager::instance(QObject* toastObject) {
    static auto* manager = new NotificationManager(nullptr, QCoreApplication::instance());
    if (toastObject) manager->m_toastObject = toastObject;
    return manager;
}

} // namespace neroshop
