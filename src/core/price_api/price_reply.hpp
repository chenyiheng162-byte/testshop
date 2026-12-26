#pragma once

#include <QEventLoop>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QTimer>
#include <atomic>

namespace neroshop {

// The GUI checkout supplies a cancellation flag. Other callers retain their
// existing wait and fallback policy. All reply access is on the worker thread.
inline QByteArray readPriceReply(QNetworkReply& reply, const std::atomic_bool *cancelled,
                                 int timeoutMs = 10000) {
    QEventLoop loop;
    QObject::connect(&reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
    QTimer poll, deadline;
    if (cancelled) {
        QObject::connect(&poll, &QTimer::timeout, &loop, [&] {
            if (*cancelled) loop.quit();
        });
        QObject::connect(&deadline, &QTimer::timeout, &loop, &QEventLoop::quit);
        poll.start(100);
        deadline.setSingleShot(true);
        deadline.start(timeoutMs);
    }
    if (!reply.isFinished() && !(cancelled && *cancelled)) loop.exec();
    if (!reply.isFinished()) {
        reply.abort();
        return {};
    }
    if (cancelled && (*cancelled || reply.error() != QNetworkReply::NoError)) return {};
    return reply.readAll();
}

inline QByteArray requestPrice(const QUrl& url, const std::atomic_bool *cancelled) {
    if (cancelled && *cancelled) return {};
    QNetworkAccessManager manager;
    return readPriceReply(*manager.get(QNetworkRequest(url)), cancelled);
}

} // namespace neroshop
