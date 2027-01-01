"""Run from repo root with Qt 5.15 (Core, Network, Qml), moc and pkg-config on POSIX."""
from pathlib import Path
import os
import re
import shlex
import socket
import subprocess
import tempfile

gui = Path("src/gui")
main = (gui / "main.cpp").read_text()
proxy = (gui / "proxy_manager.cpp").read_text()
port = int(re.search(r"TOR_SOCKS_PORT = (\d+);", proxy)[1])
startup = main[main.index("    // Truncate Tor log"):main.index("    // Create an instance of DaemonManager")]
dialog = Path("qml/components/SettingsDialog.qml").read_text().split("id: proxyBox", 1)[1]
handlers = dialog[dialog.index("Component.onCompleted:"):dialog.index("onActivated:")]

program = r'''
#include <QCoreApplication>
#include <QDebug>
#include <QEventLoop>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QStandardPaths>
#include <QTcpSocket>
#include <sys/socket.h>
#include <cassert>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#define CONFIG_HPP_NEROSHOP
namespace neroshop {
std::string get_default_config_path() { return std::getenv("HOME"); }
}
#include "proxy_manager.cpp"
using namespace neroshop;

void startup() {
''' + startup + r'''
}

void waitMs(int ms) {
    QEventLoop loop;
    QTimer::singleShot(ms, &loop, &QEventLoop::quit);
    loop.exec();
}

struct View {
    ProxyManager manager;
    int ready = 0, progress = -1;
    QQmlEngine engine;
    std::unique_ptr<QObject> box;
    View() {
        QObject::connect(&manager, &ProxyManager::torReady, [&]{ ++ready; });
        QObject::connect(&manager, &ProxyManager::torProgressChanged, [&](int n){ progress = n; });
        engine.rootContext()->setContextProperty("ProxyManager", &manager);
        QQmlComponent component(&engine);
        component.setData(R"qml(
import QtQml 2.15
QtObject {
    id: proxyBox
    property var model: ["None", "Tor"]
    property int currentIndex: 0
    property QtObject toast: QtObject { function showNotification(message) {} }
    ''' + handlers.replace("Connections {", "property QtObject receiver: Connections {") + r'''
}
)qml", QUrl());
        box.reset(component.create());
        if (!box) qFatal("%s", qPrintable(component.errorString()));
    }
    int index() const { return box->property("currentIndex").toInt(); }
};

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
    const int fd = std::atoi(argv[1]);
    const std::string path = get_default_config_path() + "/tor/data/tor.log";
    const std::string opening = "Jan 01 01:00:00.000 [notice] Tor 0.4.8.16 opening log file.\n";
    const std::string partial = "[notice] Bootstrapped 30% (loading_status): Loading networkstatus consensus\n";
    const std::string done = "[notice] Bootstrapped 100% (done): Done\n";
    int failed = 0;
    auto check = [&](const char *name, View &v, int count, int percent) {
        bool ok = v.ready == count && v.progress == percent && v.index() == count
                  && v.manager.isTorReady() == bool(count) && v.manager.isTorEnabled() == bool(count);
        std::cout << name << " progress=" << v.progress << " ready=" << v.ready
                  << " index=" << v.index() << (ok ? " PASS" : " FAIL") << std::endl;
        failed += !ok;
    };
    {
        std::ofstream(path) << opening << done;
        startup();
        View v;
        waitMs(200);
        check("stale", v, 0, -1);
        if (std::filesystem::file_size(path) != 0) ++failed;
    }
    {
        startup();
        std::ofstream(path) << opening << done;
        View v;
        waitMs(200);
        check("stale-at-watch", v, 0, -1);
    }
    {
        std::filesystem::remove(path);
        startup();
        View v;
        waitMs(1300);
        check("missing", v, 0, -1);
        if (::listen(fd, 64) != 0) { perror("listen"); return 2; }
        std::ofstream(path) << opening << partial;
        waitMs(1200);
        check("gui-first", v, 0, 30);
        std::ofstream(path, std::ios::app) << done;
        waitMs(1300);
        check("gui-done", v, 1, 100);
    }
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
    {
        std::ofstream(path) << opening << done << opening;
        startup();
        View v;
        waitMs(300);
        check("reopened", v, 0, -1);
        std::ofstream(path, std::ios::app) << partial;
        waitMs(1300);
        check("reopened-progress", v, 0, 30);
    }
    for (bool mixed : {false, true}) {
        std::ofstream(path) << opening << done << (mixed ? opening + partial : "");
        startup();
        std::cout << "bytes=" << std::filesystem::file_size(path) << std::endl;
        View v;
        check("before-events", v, 0, -1);
        waitMs(300);
        if (mixed) {
            check("new-session", v, 0, 30);
            std::ofstream(path, std::ios::app) << done;
            waitMs(1300);
        }
        check(mixed ? "new-done" : "daemon-first", v, 1, 100);
        std::ofstream(path, std::ios::app) << done;
        waitMs(1300);
        check("repeat", v, 1, 100);
        QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
    }
    // Remove the path after QFile opens it but before addPath, with real Qt throughout.
    struct MoveOnChild : QObject {
        std::string file;
        bool moved = false;
        bool eventFilter(QObject *, QEvent *event) override {
            if (!moved && event->type() == QEvent::ChildAdded) {
                std::filesystem::rename(file, file+".held");
                moved = true;
            }
            return false;
        }
    };
    for (std::string mode : {"normal", "registration", "gap", "replace", "truncate"}) {
        QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
        std::ofstream(path) << opening << partial;
        startup();
        MoveOnChild hook;
        hook.file = path;
        View v;
        if (mode == "registration") v.manager.installEventFilter(&hook);
        waitMs(200);
        auto *watch = v.manager.findChild<QFileSystemWatcher*>();
        bool attached = watch && !watch->files().isEmpty();
        std::cout << mode << " moved=" << hook.moved << " attached=" << attached << std::endl;
        if (!watch || hook.moved != (mode == "registration") || attached == hook.moved)
            qFatal("did not exercise required QFileSystemWatcher state");
        check((mode+"-initial").c_str(), v, 0, 30);
        if (hook.moved) std::filesystem::rename(path+".held", path);
        if (mode == "gap") {
            std::filesystem::remove(path);
            waitMs(350);
            if (!watch->files().isEmpty()) qFatal("watch survived deletion");
            std::ofstream(path) << opening;
            waitMs(1350);
            std::ofstream(path,std::ios::app) << done;
        } else if (mode == "replace") {
            std::ofstream(path+".new") << opening << done;
            std::filesystem::rename(path+".new", path);
        } else if (mode == "truncate") {
            std::ofstream(path) << opening << done;
        } else {
            std::ofstream(path,std::ios::app) << done;
        }
        waitMs(1550);
        check((mode+"-ready").c_str(), v, 1, 100);
        if (mode == "registration") {
            std::ofstream(path,std::ios::app) << done;
            waitMs(1250);
            check("registration-repeat", v, 1, 100);
            for (auto* timer : watch->findChildren<QTimer*>())
                if (timer->isActive()) qFatal("continued polling after readiness");
        }
    }
    return failed ? 1 : 0;
}
'''

if __name__ == "__main__":
    with socket.socket() as sock, tempfile.TemporaryDirectory() as tmp:
        # Reserve the port before any probe. Listen only after the GUI starts.
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as err:
            raise SystemExit(f"STOP bind 127.0.0.1:{port}: {err}")
        home = Path(tmp)
        (home / "tor/data").mkdir(parents=True)
        os.environ.update(HOME=tmp, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp)
        (home / "test.cpp").write_text(program)
        subprocess.run(["moc", gui / "proxy_manager.hpp", "-o", home / "moc.cpp"], check=True)
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "Qt5Qml",
                                         "Qt5Network", "Qt5Core"], text=True)
        subprocess.run(["c++", "-std=c++17", "-fPIC", "-Isrc/gui", home / "test.cpp",
                        home / "moc.cpp", "-o", home / "test", *shlex.split(flags)], check=True)
        fd = sock.fileno()
        raise SystemExit(subprocess.run([home / "test", str(fd)], pass_fds=(fd,), timeout=60).returncode)
