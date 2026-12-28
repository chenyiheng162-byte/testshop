// Leaving the application must not wait for price sites that never answer. No network is used.
#include "../src/gui/currency_rate_provider.hpp"

#include <QCoreApplication>
#include <QEventLoop>
#include <QNetworkProxy>
#include <QStandardPaths>
#include <QTcpServer>
#include <QThreadPool>

#include <chrono>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>

#if __has_include("../src/core/price_api/reply_wait.hpp")
#include "../src/core/price_api/reply_wait.hpp"
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QTcpSocket>
#endif

namespace neroshop {
bool create_json() { return true; }
std::string load_json(std::string&) { return "{}"; }
void modify_json(const std::string&) {}
}

namespace {
void idle(int ms)
{
    QEventLoop loop;
    QTimer::singleShot(ms, &loop, &QEventLoop::quit);
    loop.exec();
}
}

int main(int argc, char** argv)
{
    QCoreApplication app(argc, argv);
    QStandardPaths::setTestModeEnabled(true);
    const std::string mode = argc > 1 ? argv[1] : "destroy";

    if (mode == "answer") {
#if __has_include("../src/core/price_api/reply_wait.hpp")
        QTcpServer server;
        if (!server.listen(QHostAddress::LocalHost)) return 1;
        QObject::connect(&server, &QTcpServer::newConnection, [&] {
            auto* socket = server.nextPendingConnection();
            QObject::connect(socket, &QTcpSocket::readyRead, [socket] {
                socket->readAll();
                socket->write("HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}");
            });
        });
        QNetworkAccessManager manager;
        manager.setProxy(QNetworkProxy::NoProxy);
        auto* reply = manager.get(QNetworkRequest(QUrl(QString("http://127.0.0.1:%1/").arg(server.serverPort()))));
        neroshop::wait_for_reply(reply, 3000);
        if (reply->error() == QNetworkReply::NoError && reply->readAll() == "{}") return 0;
        std::cerr << "FAIL an answered request was not delivered\n";
#endif
        return 1;
    }

    if (mode == "dns") {
        // Run with name lookup blocked, as the packaged application is in acceptance
        auto* provider = new CurrencyExchangeRatesProvider;
        Q_UNUSED(provider)
        idle(2000);
        const auto began = std::chrono::steady_clock::now();
        auto seconds = [began] {
            return std::chrono::duration<double>(std::chrono::steady_clock::now() - began).count();
        };
        QTimer::singleShot(0, &app, &QCoreApplication::quit);
        app.exec();
        std::cerr << "quit returned " << seconds() << "\n";
        const bool done = QThreadPool::globalInstance()->waitForDone(60000);
        std::cerr << "pool done=" << done << " after " << seconds() << " s\n";
        std::_Exit(done ? 0 : 1);
    }

    // A proxy which accepts the connection and then says nothing
    QTcpServer silent;
    if (!silent.listen(QHostAddress::LocalHost)) return 1;
    QNetworkProxy::setApplicationProxy(
        QNetworkProxy(QNetworkProxy::HttpProxy, "127.0.0.1", silent.serverPort()));

    auto* rates = new CurrencyExchangeRatesProvider;
    idle(1000); // The first request is now waiting
    if (QThreadPool::globalInstance()->activeThreadCount() == 0) {
        std::cerr << "FAIL no request is pending\n";
        return 1;
    }
    std::thread([] {
        std::this_thread::sleep_for(std::chrono::seconds(5));
        std::cerr << "FAIL still waiting for a price site\n";
        std::_Exit(1);
    }).detach();

    if (mode == "quit") {
        // What closing the window does, before Qt waits for its worker threads
        QTimer::singleShot(0, &app, &QCoreApplication::quit);
        app.exec();
        const bool done = QThreadPool::globalInstance()->waitForDone(3000);
        if (!done) std::cerr << "FAIL the worker outlived quit\n";
        std::_Exit(done ? 0 : 1);
    }
    delete rates;
    return 0;
}
