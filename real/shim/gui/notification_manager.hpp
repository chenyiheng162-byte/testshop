#pragma once
#include <QString>
struct NotificationManager { static NotificationManager* instance() { static NotificationManager n; return &n; } void showToast(const QString&) {} };
