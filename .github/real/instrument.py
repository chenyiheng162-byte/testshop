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
                images.append(QJsonObject{{"main",it->width()>110},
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
p.write_text(s.replace(mark,'''            if len(d)>=3500 and off==3000 and (LOOP/'slow').exists():
                with (LOOP/'packets').open('ab') as trace:
                    trace.write(b'.')
                time.sleep(.095)
            b.sendall(d)'''))
