from pathlib import Path
f=Path('orw/driver.cpp')
s=f.read_text()
key='    if (op == "find") {'
assert key in s
s=s.replace(key,'''    if (op == "capture") {
        for (auto *w : QGuiApplication::topLevelWindows())
            if (auto *win=qobject_cast<QQuickWindow *>(w)) if (win->isVisible() && win->width()>600) {
                auto img=win->grabWindow();
                return {{"ok",img.save(q["file"].toString())},{"width",img.width()},{"height",img.height()}};
            }
        return {{"ok",false}};
    }
'''+key)
f.write_text('#include <QImage>\n'+s)
f=Path('orw/lab.py')
s=f.read_text().replace("r'4[A-Za-z0-9]{94}'","r'5[A-Za-z0-9]{94}'")
# The isolated Tor stand-in has no public connections. Its only peer is an ephemeral seed.
s=s.replace("'1200x1080x24'","'1320x1080x24'")
f.write_text(s)
