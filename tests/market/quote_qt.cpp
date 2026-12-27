// No network. Exercise successful, stalled and failed replies.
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
    Reply complete;
    complete.finish();
    assert(neroshop::waitForPrice(complete));
    Reply ready;
    QTimer::singleShot(0, &ready, [&ready] { ready.finish(); });
    assert(neroshop::waitForPrice(ready));
    assert(!ready.aborted);
    Reply timeout;
    assert(!neroshop::waitForPrice(timeout, 10));
    assert(timeout.aborted);
    struct Failed : Reply {
        Failed() {
            setError(QNetworkReply::ConnectionRefusedError, QStringLiteral("failed"));
            finish();
        }
    } error;
    assert(!neroshop::waitForPrice(error));
}
