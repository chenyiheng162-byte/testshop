"""Test-only: add a GUI-thread heartbeat and a QML driver to main.cpp. Usage: hook.py <repo>"""
import pathlib, sys
p = pathlib.Path(sys.argv[1]) / 'src/gui/main.cpp'
s = p.read_text()
bench = r'''
#include <QElapsedTimer>
#include <QTimer>
#include <QQmlComponent>
#include <QFile>
#include <cstdlib>

class Bench : public QObject {
    Q_OBJECT
public:
    Bench() {
        clock.start();
        auto *beat = new QTimer(this);
        beat->setTimerType(Qt::PreciseTimer);
        connect(beat, &QTimer::timeout, this, [this] { tick(); });
        beat->start(2);
    }
    // longest time the GUI thread did not get back to its event loop
    Q_INVOKABLE void begin() { last = clock.elapsed(); worst = 0; }
    Q_INVOKABLE int stall() { tick(); return int(worst); }
    Q_INVOKABLE int now() { return int(clock.elapsed()); }
    Q_INVOKABLE void log(const QString& s) { std::fprintf(stdout, "BENCH %s\n", s.toUtf8().constData()); std::fflush(stdout); }
    Q_INVOKABLE QString env(const QString& n) { return qEnvironmentVariable(n.toUtf8().constData()); }
    Q_INVOKABLE QString read(const QString& path) { QFile f(path); return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString(); }
    Q_INVOKABLE void write(const QString& path, const QString& data) { QFile f(path); if (f.open(QIODevice::WriteOnly)) f.write(data.toUtf8()); }
    Q_INVOKABLE void quit() { std::fflush(stdout); std::_Exit(0); }
private:
    void tick() { qint64 n = clock.elapsed(); worst = qMax(worst, n - last); last = n; }
    QElapsedTimer clock;
    qint64 last = 0, worst = 0;
};
'''
mark = 'int main(int argc, char *argv[])'
assert s.count(mark) == 1
s = s.replace(mark, bench + '\n' + mark)
mark = '    return app.exec();'
assert s.count(mark) == 1
s = s.replace(mark, r'''    Bench bench;
    if (qEnvironmentVariableIsSet("NS_BENCH")) {
        engine.rootContext()->setContextProperty("Bench", &bench);
        // created in the context of main.qml, so the driver sees pageStack like any page does
        QQmlComponent driver(&engine, QUrl::fromLocalFile(qEnvironmentVariable("NS_BENCH")));
        QObject *object = driver.create(QQmlEngine::contextForObject(rootObject));
        if (!object) { std::fprintf(stdout, "BENCH driver error %s\n", driver.errorString().toUtf8().constData()); return 3; }
        object->setParent(rootObject);
        return app.exec();
    }
''' + mark)
s += '\n#include "main.moc"\n'
p.write_text(s)

# log what the daemon answered to each write
c = pathlib.Path(sys.argv[1]) / 'src/core/protocol/transport/client.cpp'; t = c.read_text()
a = '        reply = response;\n        return;\n'
assert t.count(a) == 1
t = t.replace(a, '        if (method == "put" || method == "set")\n            std::fprintf(stderr, "BENCH ipc %s error_code=%d\\n", method.c_str(), resp_msg.has_error() ? resp_msg.error().code() : 0);\n' + a)
c.write_text('#include <cstdio>\n' + t)
