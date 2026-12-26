"""Test-only, never committed to the product branch: fixed exchange rates and a QML driver."""
import pathlib, sys
repo = pathlib.Path(sys.argv[1])

def patch(path, mark, new):
    s = path.read_text()
    assert s.count(mark) == 1, mark
    path.write_text(s.replace(mark, new))

patch(repo / 'src/core/price_api/currency_converter.cpp',
      'double Converter::get_price(neroshop::Currency from, neroshop::Currency to) {\n',
      '''double Converter::get_price(neroshop::Currency from, neroshop::Currency to) {
    if (from == to) return 1.0; // TEST ONLY: fixed rate 1 XMR = 200 USD
    if (from == neroshop::Currency::XMR && to == neroshop::Currency::USD) return 200.0;
    return 0.0;
''')

bench = r'''
#include <QTimer>
#include <QQmlComponent>
#include <cstdio>

class Bench : public QObject {
    Q_OBJECT
public:
    Q_INVOKABLE void log(const QString& s) { std::fprintf(stdout, "BENCH %s\\n", s.toUtf8().constData()); std::fflush(stdout); }
    Q_INVOKABLE QString env(const QString& n) { return qEnvironmentVariable(n.toUtf8().constData()); }
};
'''
main = repo / 'src/gui/main.cpp'
patch(main, 'int main(int argc, char *argv[])', bench + '\nint main(int argc, char *argv[])')
patch(main, '    return app.exec();', '''    Bench bench;
    if (qEnvironmentVariableIsSet("NS_BENCH")) {
        engine.rootContext()->setContextProperty("Bench", &bench);
        QQmlComponent driver(&engine, QUrl::fromLocalFile(qEnvironmentVariable("NS_BENCH")));
        QObject *object = driver.create(QQmlEngine::contextForObject(rootObject));
        if (!object) { std::fprintf(stdout, "BENCH driver error %s\\n", driver.errorString().toUtf8().constData()); return 3; }
        object->setParent(rootObject);
    }
    return app.exec();''')
main.write_text(main.read_text() + '\n#include "main.moc"\n')
