from pathlib import Path
f=Path('orw/driver.cpp')
s=f.read_text()
key='    if (op == "find") {'
assert key in s
s=s.replace(key,'''    if (op == "capture") {
        for (auto *w : QGuiApplication::topLevelWindows())
            if (auto *win=qobject_cast<QQuickWindow *>(w)) if (win->isVisible() && win->width()>600) {
                auto img=win->grabWindow();
                int white=0;
                if (img.width()==1024 && img.height()>=600)
                    for (int y=240;y<300;y+=2) for (int x=120;x<480;x+=2)
                        if (img.pixelColor(x,y).lightness()>240) ++white;
                static QImage previous;
                auto banner=img.copy(25,130,970,287);
                bool stable = banner == previous;
                previous=banner;
                return {{"welcome",white>150 && stable},{"ok",img.save(q["file"].toString())},{"width",img.width()},{"height",img.height()}};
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
