// No network. Simulate a source that replies, one that stalls and a checkout
// cancelled while waiting for a reply.
#include "core/price_api/price_reply.hpp"
#include <QCoreApplication>
#include <cassert>

class Reply : public QNetworkReply {
public:
    Reply() { open(QIODevice::ReadOnly); }
    void finish() {
        setFinished(true);
        emit finished();
    }
    void abort() override {
        aborted = true;
        finish();
    }
    bool aborted = false;
private:
    qint64 readData(char *data, qint64 capacity) override {
        if (!capacity || consumed) return -1;
        *data = '1';
        consumed = true;
        return 1;
    }
    bool consumed = false;
};

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    std::atomic_bool cancelled{false};
    Reply complete;
    complete.finish();
    assert(neroshop::readPriceReply(complete, nullptr) == "1");
    Reply ready;
    QTimer::singleShot(0, &ready, [&ready] { ready.finish(); });
    assert(neroshop::readPriceReply(ready, &cancelled) == "1");
    assert(!ready.aborted);
    Reply timeout;
    assert(neroshop::readPriceReply(timeout, &cancelled, 10).isEmpty());
    assert(timeout.aborted);
    Reply pending;
    QTimer::singleShot(0, &pending, [&cancelled] { cancelled = true; });
    assert(neroshop::readPriceReply(pending, &cancelled).isEmpty());
    assert(pending.aborted);
    Reply stopped;
    assert(neroshop::readPriceReply(stopped, &cancelled).isEmpty());
    assert(stopped.aborted);
}
