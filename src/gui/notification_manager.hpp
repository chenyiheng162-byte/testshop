#pragma once

#ifndef NOTIFICATION_MANAGER_HPP_NEROSHOP
#define NOTIFICATION_MANAGER_HPP_NEROSHOP

#include <QObject>
#include <QPointer>
#include <QThreadPool>
#include <atomic>
#include "plugin_manager.hpp"

namespace neroshop {

class NotificationManager : public QObject
{
    Q_OBJECT

public:
    explicit NotificationManager(QObject *toastObject, QObject *parent = nullptr);

    ~NotificationManager() override;

    Q_INVOKABLE void showToast(const QString &message);
    void walletEvent(std::string hook, std::vector<std::string> args, const QString &message = {});

    static NotificationManager* instance(QObject* toastObject = nullptr);

private:
    QPointer<QObject> m_toastObject;
    QThreadPool m_worker;
    std::unique_ptr<PluginManager> m_plugins;
    std::atomic<bool> m_enabled{true};
    std::atomic<int> m_pending{0};
};

}

#endif
