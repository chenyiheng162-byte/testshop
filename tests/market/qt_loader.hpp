#pragma once
// Stand in for the transport only. Keep signal delivery asynchronous even
// when the test controls the exact order in which the replies arrive.
#define LISTINGS_MODEL_HPP_NEROSHOP
#include <QByteArray>
#include <QHash>
#include <QObject>
#include <QString>
#include <QThread>
#include <thread>

namespace neroshop {
class ListingsLoader : public QObject {
    Q_OBJECT
public:
    static ListingsLoader *instance() {
        static ListingsLoader loader;
        return &loader;
    }

    quint64 loadFresh(const QString &key) {
        if (QThread::currentThread() != thread()) qFatal("request outside the GUI thread");
        ++requests[key];
        pending.insert(++serial, key);
        return serial;
    }

    void cancelFresh(quint64 token) {
        if (QThread::currentThread() != thread()) qFatal("cancel outside the GUI thread");
        pending.remove(token);
    }

    quint64 token(const QString &key) const { return pending.key(key, 0); }

    // Also permit a reply already on its way at the time of cancellation.
    void reply(quint64 id, const QString &key, const QByteArray &value, bool lost = false) {
        if (!id) qFatal("no request for %s", qPrintable(key));
        pending.remove(id);
        std::thread([=] { emit freshLoaded(id, key, value, lost); }).join();
    }

    QHash<QString, int> requests;
    QHash<quint64, QString> pending;

signals:
    void freshLoaded(quint64 token, const QString &key, const QByteArray &value, bool lost);

private:
    quint64 serial = 0;
};
}
