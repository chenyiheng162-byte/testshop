import pathlib,sys
p=pathlib.Path(sys.argv[1])/'src/gui/main.cpp'; s=p.read_text()
m='    Q_INVOKABLE void quit()'; assert s.count(m)==1
s=s.replace(m,r'''    Q_INVOKABLE QString rawPut(const QString& key, const QString& value) {
        std::vector<uint8_t> r; neroshop::Client::get_main_client()->put(key.toStdString(), value.toStdString(), r);
        neroshop::DhtMessage m; if (r.empty() || !m.ParseFromArray(r.data(), int(r.size()))) return "no reply";
        return m.has_error() ? QString::fromStdString(m.error().message()) : QString("ok");
    }
    Q_INVOKABLE void rawRemove(const QString& key) { std::vector<uint8_t> r; neroshop::Client::get_main_client()->remove(key.toStdString(), r); }
    Q_INVOKABLE QString deep(int n) { return QString(n, '[') + QString(n, ']'); }
'''+m)
s='#include "../core/protocol/transport/client.hpp"\n#include "../core/protocol/rpc/protobuf.hpp"\n#include <vector>\n'+s
p.write_text(s)
