#pragma once

#include <QEventLoop>
#include <QNetworkReply>
#include <QTimer>

#include <atomic>
#include <cstdio>
#include <QUrl>

namespace neroshop {

// Set when the application is leaving. Price requests run on a worker thread which
// Qt waits for on exit, so they must not outlive the window by the network's timeout.
inline std::atomic<bool> price_requests_cancelled{false};

// Waits on the calling thread until the reply finishes, times out or gets cancelled.
inline void wait_for_reply(QNetworkReply* reply, int timeout_ms = 10000)
{
    if (reply->isFinished()) return;
    QEventLoop loop;
    QTimer cancel;
    QObject::connect(reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
    QObject::connect(&cancel, &QTimer::timeout, reply, [reply] {
        if (price_requests_cancelled) reply->abort();
    });
    int ticks = 0;
    QObject::connect(&cancel, &QTimer::timeout, reply, [reply, &ticks] {
        if (++ticks % 40 == 0 || price_requests_cancelled)
            if (ticks < 2000) std::fprintf(stderr, "tick %d cancelled=%d finished=%d running=%d %s\n", ticks,
                int(price_requests_cancelled), int(reply->isFinished()), int(reply->isRunning()),
                reply->url().host().toUtf8().constData());
    });
    std::fprintf(stderr, "wait %s cancelled=%d\n", reply->url().host().toUtf8().constData(), int(price_requests_cancelled));
    cancel.start(50);
    QTimer::singleShot(timeout_ms, reply, &QNetworkReply::abort);
    loop.exec();
    std::fprintf(stderr, "done %s error=%d\n", reply->url().host().toUtf8().constData(), int(reply->error()));
}

} // namespace neroshop
