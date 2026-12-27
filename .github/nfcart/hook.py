"""Test-only hooks, applied in CI before the second build. Usage: hook.py <repo>
- main.cpp: a QML driver with click, shell and log helpers
- client.cpp: simulated missing replies and stock changes, read from $NS_FAULT; every put is logged to $NS_PUTS
- currency_converter.cpp: fixed rates when $NS_FAULT is set (the run has no network)"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, mark, new, before=False):
    p = root / path
    s = p.read_bytes().decode()
    assert s.count(mark) == 1, (path, mark, s.count(mark))
    p.write_bytes(s.replace(mark, new + mark if before else mark + new).encode())

edit('src/daemon/main.cpp', 'Server server("127.0.0.1", ', 'std::getenv("NS_IPC_PORT") ? std::atoi(std::getenv("NS_IPC_PORT")) : ')
edit('src/daemon/main.cpp', 'int main(int argc', '#include <cstdlib>\n', before=True)

# the test node has no network: do not keep trying the public bootstrap node, it stalls the local IPC for 30 s at a time
p = root / 'src/daemon/main.cpp'
s = p.read_bytes().decode()
assert s.count('node.join_until_connected();') == 1
p.write_bytes(s.replace('node.join_until_connected();', 'if (!std::getenv("NS_IPC_PORT")) node.join_until_connected();').encode())

bench = r'''
#include <QElapsedTimer>
#include <QQmlComponent>
#include <QFile>
#include <cstdlib>
class Bench : public QObject {
    Q_OBJECT
public:
    Bench() { clock.start(); }
    Q_INVOKABLE int now() { return int(clock.elapsed()); }
    Q_INVOKABLE void log(const QString& s) { std::fprintf(stdout, "BENCH %s\n", s.toUtf8().constData()); std::fflush(stdout); }
    Q_INVOKABLE QString env(const QString& n) { return qEnvironmentVariable(n.toUtf8().constData()); }
    Q_INVOKABLE QString read(const QString& path) { QFile f(path); return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString(); }
    Q_INVOKABLE void write(const QString& path, const QString& data) { QFile f(path); if (f.open(QIODevice::WriteOnly)) f.write(data.toUtf8()); }
    Q_INVOKABLE int sh(const QString& cmd) { return std::system(cmd.toUtf8().constData()); }
    Q_INVOKABLE void quit() { std::fflush(stdout); std::_Exit(0); }
private:
    QElapsedTimer clock;
};
'''
edit('src/gui/main.cpp', 'int main(int argc, char *argv[])', bench + '\n', before=True)
edit('src/gui/main.cpp', '    return app.exec();', r'''    Bench bench;
    if (qEnvironmentVariableIsSet("NS_BENCH")) {
        engine.rootContext()->setContextProperty("Bench", &bench);
        QQmlComponent driver(&engine, QUrl::fromLocalFile(qEnvironmentVariable("NS_BENCH")));
        QObject *object = driver.create(QQmlEngine::contextForObject(rootObject));
        if (!object) { std::fprintf(stdout, "BENCH driver error %s\n", driver.errorString().toUtf8().constData()); return 3; }
        object->setParent(rootObject);
        return app.exec();
    }
''', before=True)
with open(root / 'src/gui/main.cpp', 'a') as f:
    f.write('\n#include "main.moc"\n')

fault = r'''
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <nlohmann/json.hpp>
namespace {
struct NsFault {
    std::string method, key, value;
    std::vector<uint8_t>& reply;
    ~NsFault() {
        const char* puts = std::getenv("NS_PUTS");
        if (method == "put" && puts) std::ofstream(puts, std::ios::app) << value << "\n";
        if (method == "put") {
            neroshop::DhtMessage real;
            const bool error = real.ParseFromArray(reply.data(), static_cast<int>(reply.size())) && real.has_error();
            std::fprintf(stdout, "BENCH daemon put reply: %s %s\n", reply.empty() ? "none" : error ? "error" : "response",
                         error ? real.error().message().c_str() : "");
        }
        const char* path = std::getenv("NS_FAULT");
        if (!path) return;
        std::ifstream file(path);
        std::string line;
        while (std::getline(file, line)) {
            std::istringstream in(line);
            std::string rule, what;
            long n = 0;
            in >> rule >> what >> n;
            if (what.empty()) continue;
            if ((rule == "get-drop" && method == "get" && key == what) ||
                (rule == "put-drop" && method == "put" && value.find(what) != std::string::npos)) {
                reply.clear();
                std::fprintf(stdout, "BENCH fault %s %s\n", rule.c_str(), what.c_str());
            } else if (rule == "put-ok" && method == "put") {
                neroshop::DhtMessage msg;
                msg.mutable_response()->set_version("simulated");
                msg.mutable_response()->mutable_response();
                reply.resize(msg.ByteSizeLong());
                msg.SerializeToArray(reply.data(), static_cast<int>(reply.size()));
                std::fprintf(stdout, "BENCH fault put-ok (simulated success)\n");
            } else if (rule == "get-stock" && method == "get" && key == what) {
                neroshop::DhtMessage msg;
                if (!msg.ParseFromArray(reply.data(), static_cast<int>(reply.size())) || !msg.has_response()) continue;
                auto* data = msg.mutable_response()->mutable_response()->mutable_data();
                if (!data->count("value")) continue;
                auto listing = nlohmann::json::parse((*data)["value"], nullptr, false);
                if (!listing.is_object()) continue;
                listing["quantity"] = n;
                (*data)["value"] = listing.dump();
                reply.resize(msg.ByteSizeLong());
                msg.SerializeToArray(reply.data(), static_cast<int>(reply.size()));
                std::fprintf(stdout, "BENCH fault get-stock %s %ld\n", what.c_str(), n);
            }
        }
    }
};
}
'''
client = 'src/core/protocol/transport/client.cpp'
edit(client, '#include "../rpc/protobuf.hpp"', fault)
edit(client, 'void Client::get(const std::string& key, std::vector<uint8_t>& reply) {', '\n    NsFault ns_fault{"get", key, "", reply};')
edit(client, 'void Client::put(const std::string& key, const std::string& value, std::vector<uint8_t>& reply) {', '\n    NsFault ns_fault{"put", key, value, reply};')

price = 'src/core/price_api/currency_converter.cpp'
edit(price, 'double Converter::get_price(neroshop::Currency from, neroshop::Currency to) {',
     '\n    if (std::getenv("NS_FAULT")) return from == to ? 1.0 : 200.0;')
p = root / price
p.write_bytes(b'#include <cstdlib>\n' + p.read_bytes())
