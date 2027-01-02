from pathlib import Path
p=Path('driver.cpp')
s=p.read_text()
mark='    if (op == "find") {'
assert s.count(mark)==1
p.write_text(s.replace(mark,'''    if (op == "photos") {
        QJsonArray images, labels;
        for (const auto& f : found) {
            auto *it=f.item;
            if (it->property("imageIndex").isValid() && it->property("retries").isValid()
                && it->property("source").toUrl().host()=="listing") {
                bool spinning=false;
                QString pen,fill;
                for (auto *v:it->childItems()) if(v->inherits("QQuickBusyIndicator")) {
                    auto *content=v->property("contentItem").value<QQuickItem*>();
                    if (content) {
                        pen=content->property("pen").value<QColor>().name();
                        fill=content->property("fill").value<QColor>().name();
                    }
                }
                QFile qml(":/qml/components/ListingImage.qml");
                qml.open(QIODevice::ReadOnly);
                auto sha=QCryptographicHash::hash(qml.readAll(),QCryptographicHash::Sha256).toHex();
                for (auto *v:it->childItems())
                    if(v->inherits("QQuickBusyIndicator")) spinning=v->isVisible() && v->property("running").toBool();
                images.append(QJsonObject{{"pen",pen},{"fill",fill},{"sourceHash",QString::fromLatin1(sha)},{"spin",spinning},{"main",it->width()>110},
                    {"slot",it->property("imageIndex").toInt()},
                    {"state",it->property("status").toInt()},
                    {"w",it->property("sourceSize").toSize().width()},
                    {"n",it->property("retries").toInt()}});
            }
            if (f.id=="message" && !f.seen.isEmpty())
                labels.append(text_of(it,"text"));
        }
        return {{"images",images},{"labels",labels}};
    }
    if (op == "photoClick") {
        for (const auto& f : found) {
            if (f.item->property("retries").isValid() && f.item->width()>110 && !f.seen.isEmpty()) {
                QTest::mouseClick(f.window,Qt::LeftButton,Qt::NoModifier,f.seen.center().toPoint());
                return {{"ok",true}};
            }
        }
        return {{"ok",false}};
    }
'''+mark))
p=Path('faketor')
s=p.read_text()
mark='            b.sendall(d)'
assert s.count(mark)==1
p.write_text(s.replace(mark,'''            if (len(d)>=3500 and off==3000 and (LOOP/'slow').exists()
                and a.family==socket.AF_UNIX and (LOOP/'slow').read_text() in str(a.getpeername())):
                with (LOOP/'packets').open('ab') as trace:
                    trace.write(b'.')
                time.sleep(.075)
            b.sendall(d)'''))
# For the separate Tor run, keep the application's fixed bootstrap alias but route
# every connection through a real Tor client and its peer's test onion service.
s=p.read_text()
i=s.index("        try:\n            if not re.fullmatch")
j=s.index("        except OSError: c.sendall",i)
s=s[:i]+'''        try:
            if not re.fullmatch(r"[a-z2-7]{56}\\.onion", host) or port not in (50881, 50882): raise OSError('refused')
            if (LOOP/'use-onion').exists():
                u.close()
                if host=='a'*56+'.onion':
                    host=(LOOP/'use-onion').read_text().strip()
                if host not in (LOOP/'private-peers').read_text().split(): raise OSError('unknown local peer')
                u=socket.create_connection(('127.0.0.1',9400+off//1000),12)
                u.sendall(bytes([5,1,0]))
                if read(u,2)!=bytes([5,0]): raise OSError('bad greeting')
                u.sendall(bytes([5,1,0,3,len(host)])+host.encode()+port.to_bytes(2,'big'))
                if read(u,10)[1]: raise OSError('not connected')
                u.settimeout(None)
                with (LOOP/('tor-'+str(off))).open('a') as f:
                    print((LOOP/'private-peers').read_text().split().index(host)+1,port,file=f)
            else:
                try:
                    u.connect(str(LOOP / f'{host}-{port}'))
                except OSError:
                    if off==3000 and (LOOP/'defer-error').exists():
                        time.sleep(1.1)
                    raise
'''+s[j:]
s=s.replace('            b.sendall(d)', '''            if len(d)>2000 and (LOOP/'use-onion').exists():
                with (LOOP/('rx-'+str(off))).open('a') as f: print(len(d),file=f)
            b.sendall(d)''')
p.write_text(s)

# Qt uses event timestamps to distinguish a new wheel gesture.
p = Path('driver.cpp')
s = p.read_text()
point = '        QCoreApplication::sendEvent(f.window, &wheel);'
assert s.count(point) == 1
p.write_text('#include <QFile>\n#include <QCryptographicHash>\n#include <QElapsedTimer>\n' + s.replace(point, '''        static QElapsedTimer wheelTime;
        if (!wheelTime.isValid()) wheelTime.start();
        wheel.setTimestamp(1000 + wheelTime.elapsed());
''' + point))
