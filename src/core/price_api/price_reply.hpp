#pragma once

#include <QCoreApplication>
#include <QEventLoop>
#include <QNetworkReply>
#include <QTimer>

namespace neroshop {

// A stalled provider must not keep checkout waiting indefinitely. Both the
// timer and the reply run on the thread that started this request.
inline bool waitForPrice(QNetworkReply& reply, int timeoutMs = 10000) {
    QEventLoop loop;
    QTimer deadline;
    deadline.setSingleShot(true);
    QObject::connect(&reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
    QObject::connect(&deadline, &QTimer::timeout, &loop, &QEventLoop::quit);
    if (!reply.isFinished() && !QCoreApplication::closingDown()) {
        deadline.start(timeoutMs);
        loop.exec();
    }
    if (!reply.isFinished()) {
        reply.abort();
        return false;
    }
    return reply.error() == QNetworkReply::NoError;
}

} // namespace neroshop
