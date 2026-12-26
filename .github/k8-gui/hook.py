"""Test-only: let a QML driver run inside the real window (screenshots, log, quit). Usage: hook.py <repo>"""
import pathlib, sys
p = pathlib.Path(sys.argv[1]) / 'src/gui/main.cpp'
s = p.read_text()
bench = r'''
#include <QQmlComponent>
#include <QQuickWindow>
#include <QDateTime>
#include <QFile>
#include <cstdio>
#include <cstdlib>

class Bench : public QObject {
    Q_OBJECT
public:
    QQuickWindow *window = nullptr;
    Q_INVOKABLE void log(const QString& s) { std::fprintf(stdout, "BENCH %s\n", s.toUtf8().constData()); std::fflush(stdout); }
    Q_INVOKABLE QString env(const QString& n) { return qEnvironmentVariable(n.toUtf8().constData()); }
    Q_INVOKABLE double now() { return double(QDateTime::currentMSecsSinceEpoch()); }
    Q_INVOKABLE bool exists(const QString& path) { return QFile::exists(path); }
    Q_INVOKABLE QString read(const QString& path) { QFile f(path); return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString(); }
    Q_INVOKABLE void write(const QString& path, const QString& data) { QFile f(path); if (f.open(QIODevice::WriteOnly)) f.write(data.toUtf8()); }
    Q_INVOKABLE void shot(const QString& name) {
        const bool ok = window && window->grabWindow().save(env("NS_SHOTS") + "/" + name + ".png");
        log("shot " + name + (ok ? " ok" : " FAILED"));
    }
    Q_INVOKABLE void quit() { std::fflush(stdout); std::_Exit(0); }
};
'''
mark = 'int main(int argc, char *argv[])'
assert s.count(mark) == 1
s = s.replace(mark, bench + '\n' + mark)
mark = '    return app.exec();'
assert s.count(mark) == 1
s = s.replace(mark, r'''    Bench bench;
    if (qEnvironmentVariableIsSet("NS_BENCH")) {
        bench.window = qobject_cast<QQuickWindow *>(rootObject);
        engine.rootContext()->setContextProperty("Bench", &bench);
        // created in the context of main.qml, so the driver sees its ids like any page does
        QQmlComponent driver(&engine, QUrl::fromLocalFile(qEnvironmentVariable("NS_BENCH")));
        QObject *object = driver.create(QQmlEngine::contextForObject(rootObject));
        if (!object) { std::fprintf(stdout, "BENCH driver error %s\n", driver.errorString().toUtf8().constData()); return 3; }
        object->setParent(rootObject);
        return app.exec();
    }
''' + mark)
s += '\n#include "main.moc"\n'
p.write_text(s)
