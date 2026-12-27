// Loaded into the unchanged neroshop program with LD_PRELOAD. It finds the visible QML controls and sends them real
// mouse and key events through Qt's window system layer; it never calls a slot, a QML function or the backend.
// One JSON request per line on the socket $CLICK_SOCKET, one JSON answer per line. Test only.
#include <QApplication>
#include <QClipboard>
#include <QQmlExpression>
#include <QCoreApplication>
#include <QDialogButtonBox>
#include <QFileDialog>
#include <QLineEdit>
#include <QPushButton>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalServer>
#include <QLocalSocket>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QFile>
#include <QPointer>
#include <QSet>
#include <QTimer>
#include <QWheelEvent>
#include <QtTest/qtestkeyboard.h>
#include <QtTest/qtestmouse.h>

#include <cxxabi.h>
#include <dlfcn.h>
#include <cstdio>
#include <functional>
#include <ctime>
#include <unistd.h>

// Exceptions that a background task of neroshop swallows still show up in the log
void seen_throw(void * thrown, std::type_info * type, void (*destroy)(void *)) __asm__("__cxa_throw");
__attribute__((visibility("default"), used)) void seen_throw(void * thrown, std::type_info * type, void (*destroy)(void *)) {
    static const auto real = reinterpret_cast<void (*)(void *, std::type_info *, void (*)(void *))>(dlsym(RTLD_NEXT, "__cxa_throw"));
    if (getenv("CLICK_SOCKET")) {
        int status = 0; char * name = abi::__cxa_demangle(type->name(), nullptr, nullptr, &status);
        void * base = thrown;
        const bool is_exception = typeid(std::exception).__do_catch(type, &base, 0);
        fprintf(stderr, "[throw] %s: %.300s\n", name ? name : type->name(), is_exception ? static_cast<std::exception *>(base)->what() : "");
        free(name);
    }
    real(thrown, type, destroy);
    __builtin_unreachable();
}

std::function<void()> before_event; // restarts the clock of a measurement after the control has been found
namespace {
QString id_of(QQuickItem * item) {
    QString id;
    for (QQmlContext * context = qmlContext(item); context && id.isEmpty(); context = context->parentContext()) id = context->nameForObject(item);
    return id;
}
struct Found { QQuickItem * item; QQuickWindow * window; QRectF rect, seen; };

QString text_of(QQuickItem * item, const char * name) {
    const QVariant value = item->property(name);
    return value.canConvert<QString>() ? value.toString() : QString();
}
void walk(QQuickItem * item, QQuickWindow * window, QRectF clip, QList<Found>& out) {
    if (!item->isVisible() || item->opacity() == 0) return;
    const QRectF rect = item->mapRectToScene(QRectF(0, 0, item->width(), item->height()));
    if (item->clip()) clip &= rect;
    out.append({ item, window, rect, rect & clip });
    for (QQuickItem * child : item->childItems()) walk(child, window, clip, out);
}
QList<Found> everything() {
    QList<Found> out;
    for (QWindow * w : QGuiApplication::topLevelWindows())
        if (auto * window = qobject_cast<QQuickWindow *>(w)) if (window->isVisible())
            walk(window->contentItem(), window, QRectF(0, 0, window->width(), window->height()), out);
    return out;
}
bool matches(const Found& f, const QJsonObject& want) {
    if (want.contains("id") && id_of(f.item) != want["id"].toString()) return false;
    if (want.contains("text") && text_of(f.item, "text") != want["text"].toString()) return false;
    if (want.contains("has") && !text_of(f.item, "text").contains(want["has"].toString())) return false;
    if (want.contains("hint") && text_of(f.item, "placeholderText") != want["hint"].toString()) return false;
    if (want.contains("type") && !QString(f.item->metaObject()->className()).contains(want["type"].toString())) return false;
    return true;
}
QJsonObject describe(const Found& f) {
    QJsonObject o { { "id", id_of(f.item) }, { "type", f.item->metaObject()->className() }, { "text", text_of(f.item, "text") },
        { "hint", text_of(f.item, "placeholderText") }, { "enabled", f.item->isEnabled() }, { "window", f.window->title() },
        { "y", f.rect.center().y() }, { "x", f.rect.center().x() }, { "h", f.rect.height() }, { "w", f.rect.width() }, { "window_h", f.window->height() },
        { "shown", f.seen.width() >= 2 && f.seen.height() >= qMin(8.0, f.rect.height()) },
        { "whole", f.seen.contains(f.rect.center()) } };
    const QPoint screen = f.window->mapToGlobal(f.rect.topLeft().toPoint());
    o["sx"] = screen.x(); o["sy"] = screen.y();
    if (f.item->property("status").isValid() && QString(f.item->metaObject()->className()).contains("Image")) {
        o["status"] = f.item->property("status").toInt(); // Image: 0 null, 1 ready, 2 loading, 3 error
        o["source"] = f.item->property("source").toString();
        o["sw"] = f.item->property("sourceSize").toSize().width(); o["sh"] = f.item->property("sourceSize").toSize().height();
    }
    for (const char * name : { "checked", "displayText", "currentText" })
        if (f.item->property(name).isValid()) o[name] = QJsonValue::fromVariant(f.item->property(name));
    return o;
}
QJsonObject answer(const QJsonObject& q) {
    const QString op = q["op"].toString();
    QList<Found> found;
    for (const Found& f : everything()) if (matches(f, q)) found.append(f);
    if (op == "find") {
        QJsonArray list;
        for (const Found& f : found)
            if (!q["texts"].toBool() || !text_of(f.item, "text").isEmpty()) list.append(describe(f));
        return { { "found", list } };
    }
    if (op == "file") { // the open dialog of Qt itself: type the path, press Open
        for (QWidget * w : QApplication::topLevelWidgets()) if (auto * dialog = qobject_cast<QFileDialog *>(w)) if (dialog->isVisible()) {
            auto * name = dialog->findChild<QLineEdit *>("fileNameEdit");
            auto * buttons = dialog->findChild<QDialogButtonBox *>();
            if (!name || !buttons) return { { "error", "strange file dialog" } };
            QTest::mouseClick(name, Qt::LeftButton);
            QTest::keyClick(name, Qt::Key_A, Qt::ControlModifier);
            QTest::keyClicks(name, q["value"].toString());
            while (QWidget * popup = QApplication::activePopupWidget()) if (!popup->close()) break; // the suggestions would stay on the screen
            QPushButton * open = buttons->button(QDialogButtonBox::Open);
            if (!open || !open->isEnabled()) return { { "error", "Open is disabled" } };
            QTest::mouseClick(open, Qt::LeftButton);
            return { { "ok", true } };
        }
        return { { "error", "no file dialog" } };
    }
    if (op == "wheel") { // over a point of the window that holds the control
        if (found.isEmpty()) return { { "error", "not found" } };
        const Found& f = found[0];
        const QPointF at(q["x"].toDouble(), q["y"].toDouble());
        QWheelEvent wheel(at, f.window->mapToGlobal(at.toPoint()), QPoint(), QPoint(0, q["delta"].toInt()), Qt::NoButton, Qt::NoModifier, Qt::NoScrollPhase, false);
        QCoreApplication::sendEvent(f.window, &wheel);
        return { { "ok", true } };
    }
    if (op == "resize") { // the window, so that many delegates are on screen at once
        for (QWindow * w : QGuiApplication::topLevelWindows())
            if (auto * window = qobject_cast<QQuickWindow *>(w)) if (window->isVisible() && window->width() > 600) {
                window->setMaximumSize(QSize(16777215, 16777215)); window->setGeometry(0, 0, q["w"].toInt(), q["h"].toInt());
                return { { "ok", true } };
            }
        return { { "error", "no window" } };
    }
    // Read-only checks, and the few test shortcuts that lab.py names (a QML expression in the context of one control)
    if (op == "eval") {
        QList<Found> where = found;
        if (!q.contains("id")) where = everything();
        for (const Found& f : where) if (QQmlContext * context = qmlContext(f.item)) {
            QQmlExpression expression(context, f.item, q["expr"].toString());
            if (before_event) before_event();
            const QVariant value = expression.evaluate();
            if (expression.hasError()) return { { "error", expression.error().toString() } };
            return { { "ok", true }, { "value", QJsonValue::fromVariant(value) } };
        }
        return { { "error", "not found" } };
    }
    const int nth = q["nth"].toInt(0);
    if (found.size() <= nth) return { { "error", "not found" } };
    const Found f = found[nth];
    if (!f.item->isEnabled()) return { { "error", "disabled" } };
    if (!f.seen.contains(f.rect.center()) && f.seen.isEmpty()) return { { "error", "not on screen" } };
    const QPoint at = f.seen.center().toPoint();
    if (before_event) before_event();
    if (op == "click") {
        QTest::mouseMove(f.window, at);
        QTest::mouseClick(f.window, Qt::LeftButton, Qt::NoModifier, at);
        return { { "ok", true } };
    }
    if (op == "type") {
        QTest::mouseClick(f.window, Qt::LeftButton, Qt::NoModifier, at);
        QTest::keyClick(f.window, Qt::Key_A, Qt::ControlModifier);
        QTest::keyClick(f.window, Qt::Key_Delete);
        for (const QChar c : q["value"].toString()) QTest::keyClick(f.window, c.toLatin1());
        return { { "ok", true }, { "length", f.item ? text_of(f.item, "text").size() : -1 } };
    }
    if (op == "paste") { // text that is not ASCII
        QTest::mouseClick(f.window, Qt::LeftButton, Qt::NoModifier, at);
        QTest::keyClick(f.window, Qt::Key_A, Qt::ControlModifier);
        QGuiApplication::clipboard()->setText(q["value"].toString());
        QTest::keyClick(f.window, Qt::Key_V, Qt::ControlModifier);
        return { { "ok", true } };
    }
    if (op == "key") {
        QTest::keyClick(f.window, Qt::Key(q["key"].toInt()));
        return { { "ok", true } };
    }
    return { { "error", "unknown request" } };
}

// ---- measurements ------------------------------------------------------------------------------------------
double mono() { timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
double own_cpu() { timespec t; clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
double proc_cpu(int pid) { // ms of CPU of another process (neroshopd)
    if (pid <= 0) return 0;
    QFile f(QString("/proc/%1/stat").arg(pid));
    if (!f.open(QIODevice::ReadOnly)) return 0;
    const QByteArray all = f.readAll();
    const QList<QByteArray> p = all.mid(all.lastIndexOf(')') + 2).split(' ');
    return p.size() > 12 ? (p[11].toDouble() + p[12].toDouble()) * 1000.0 / sysconf(_SC_CLK_TCK) : 0;
}
struct Meter {
    double first_frame_ever = 0, last_beat = 0, worst = 0, blocked = 0;
    long frames = 0;
    bool active = false;
    double t0 = 0, first = -1;
    QList<double> * pending_frame = nullptr;
} meter;
QTimer * beat = nullptr;
struct Cond { QJsonObject q; double met = -1, shown = -1; };
struct Act {
    QJsonObject q; QLocalSocket * socket = nullptr; QList<Cond> conds;
    double t0 = 0, handler = 0, last_busy = 0, cpu0 = 0, dcpu0 = 0, s_at = 0, s_cpu = 0, s_dcpu = 0; long frames0 = 0;
    QTimer * timer = nullptr; QString error; double check_cost = 0, next_check = 0;
} act;
struct Scroll { QPointer<QQuickItem> item; QLocalSocket * socket = nullptr; int left = 0; double dy = 40, sent = 0; QJsonArray ms; bool waiting = false; QTimer * guard = nullptr; } scrolling;
void scroll_step();
void on_frame() {
    const double now = mono();
    ++meter.frames;
    if (meter.first_frame_ever == 0) meter.first_frame_ever = now;
    if (meter.active) {
        if (meter.first < 0) meter.first = now - meter.t0;
        for (Cond& c : act.conds) if (c.met >= 0 && c.shown < 0) c.shown = now - meter.t0;
    }
    if (scrolling.waiting) {
        scrolling.waiting = false;
        scrolling.ms.append(now - scrolling.sent);
        QTimer::singleShot(0, [] { scroll_step(); });
    }
}
void watch_windows() {
    static QSet<QObject *> seen;
    for (QWindow * w : QGuiApplication::topLevelWindows())
        if (auto * window = qobject_cast<QQuickWindow *>(w)) if (!seen.contains(window)) {
            seen.insert(window);
            QObject::connect(window, &QQuickWindow::frameSwapped, window, [] { on_frame(); }, Qt::DirectConnection);
        }
}
void heartbeat() {
    const double now = mono(), gap = now - meter.last_beat;
    meter.last_beat = now;
    if (gap > meter.worst) meter.worst = gap;
    if (gap > 50) meter.blocked += gap;
    if (gap > 30 && meter.active) act.last_busy = now;
}
bool evaluate(const Cond& c) {
    const QJsonObject& q = c.q;
    const QList<Found> all = everything();
    if (q.contains("expr")) {
        for (const Found& f : all) if (id_of(f.item) == q["id"].toString("pageStack")) if (QQmlContext * context = qmlContext(f.item)) {
            QQmlExpression expression(context, f.item, q["expr"].toString());
            const QVariant value = expression.evaluate();
            return !expression.hasError() && value.toBool();
        }
        return false;
    }
    int n = 0;
    for (const Found& f : all) {
        if (f.seen.width() < 2 || f.seen.height() < 2) continue;
        if (q.contains("images")) {
            if (QString(f.item->metaObject()->className()).contains("Image") && f.item->property("source").toString().startsWith("image://listing") && f.item->property("status").toInt() == 1) ++n;
        } else if (matches(f, q)) ++n;
    }
    return n >= (q.contains("images") ? q["images"].toInt() : q["min"].toInt(1));
}
void finish_act() {
    const double now = mono();
    heartbeat();
    meter.active = false;
    act.timer->stop();
    QJsonObject conds, shown;
    bool all = true;
    for (const Cond& c : act.conds) { conds[c.q["name"].toString()] = c.shown >= 0 ? c.shown : c.met; all &= c.met >= 0; }
    QJsonObject o { { "ok", act.error.isEmpty() }, { "error", act.error }, { "handler_ms", act.handler }, { "first_frame_ms", meter.first },
        { "conds", conds }, { "all_met", all }, { "stall_max_ms", meter.worst }, { "blocked_ms", meter.blocked },
        { "settled_ms", act.last_busy - act.t0 }, { "waited_ms", now - act.t0 }, { "frames", double(meter.frames - act.frames0) },
        { "gui_cpu_ms", own_cpu() - act.cpu0 }, { "daemon_cpu_ms", proc_cpu(act.q["daemon"].toInt()) - act.dcpu0 }, { "check_cost_ms", act.check_cost } };
    act.socket->write(QJsonDocument(o).toJson(QJsonDocument::Compact) + "\n");
    act.socket->flush();
}
void check_act() {
    const double now = mono();
    bool all = true;
    for (Cond& c : act.conds) {
        if (c.met < 0 && now < act.next_check) { all = false; continue; }
        if (c.met < 0) {
            const double a = mono();
            if (evaluate(c)) c.met = mono() - act.t0;
            act.check_cost = qMax(act.check_cost, mono() - a);
            act.next_check = mono() + 5 * (mono() - a); // looking takes less than a fifth of the time
        } else if (c.shown < 0 && now - act.t0 - c.met > 200) c.shown = c.met; // nothing more to paint
        all &= c.met >= 0;
    }
    if (now - act.s_at >= 100) {
        const double cpu = own_cpu(), dcpu = proc_cpu(act.q["daemon"].toInt());
        if ((cpu - act.s_cpu) + (dcpu - act.s_dcpu) > (now - act.s_at) * act.q["busy"].toDouble(0.25)) act.last_busy = now;
        act.s_at = now; act.s_cpu = cpu; act.s_dcpu = dcpu;
    }
    const bool quiet = now - act.last_busy > act.q["settle"].toDouble(1500);
    if ((all && quiet) || now - act.t0 > act.q["timeout"].toDouble(60000)) finish_act();
}
void begin_act(QLocalSocket * socket, const QJsonObject& q) {
    act.q = q; act.socket = socket; act.error.clear(); act.conds.clear(); act.check_cost = 0; act.next_check = 0;
    for (const QJsonValue& v : q["until"].toArray()) act.conds.append({ v.toObject() });
    if (!act.timer) { act.timer = new QTimer(QCoreApplication::instance()); act.timer->setInterval(15); QObject::connect(act.timer, &QTimer::timeout, act.timer, [] { check_act(); }); }
    const QJsonObject how = q["do"].toObject();
    act.cpu0 = act.s_cpu = own_cpu(); act.dcpu0 = act.s_dcpu = proc_cpu(q["daemon"].toInt()); act.frames0 = meter.frames;
    act.t0 = meter.t0 = meter.last_beat = act.last_busy = act.s_at = mono();
    meter.worst = 0; meter.blocked = 0; meter.first = -1; meter.active = true;
    if (!how.isEmpty()) {
        before_event = [] { act.cpu0 = act.s_cpu = own_cpu(); act.t0 = meter.t0 = meter.last_beat = act.last_busy = act.s_at = mono(); meter.worst = 0; meter.blocked = 0; meter.first = -1; act.frames0 = meter.frames; };
        const QJsonObject r = answer(how);
        if (r.contains("error")) act.error = r["error"].toString();
        before_event = nullptr;
    }
    act.handler = mono() - act.t0;
    act.timer->start();
}
void finish_scroll() {
    meter.active = false;
    scrolling.guard->stop();
    scrolling.socket->write(QJsonDocument(QJsonObject { { "ok", true }, { "ms", scrolling.ms } }).toJson(QJsonDocument::Compact) + "\n");
    scrolling.socket->flush();
}
void scroll_step() {
    if (!scrolling.item || scrolling.left <= 0) { finish_scroll(); return; }
    --scrolling.left;
    const double y = scrolling.item->property("contentY").toDouble();
    const double max = scrolling.item->property("contentHeight").toDouble() - scrolling.item->height();
    if (max <= 0) { finish_scroll(); return; }
    if ((y >= max - 1 && scrolling.dy > 0) || (y <= 0 && scrolling.dy < 0)) scrolling.dy = -scrolling.dy;
    scrolling.sent = mono();
    scrolling.waiting = true;
    scrolling.item->setProperty("contentY", qBound(0.0, y + scrolling.dy, max));
}
void begin_scroll(QLocalSocket * socket, const QJsonObject& q) {
    scrolling.socket = socket; scrolling.ms = QJsonArray(); scrolling.item = nullptr; scrolling.left = q["steps"].toInt(200); scrolling.dy = q["dy"].toDouble(40);
    for (const Found& f : everything()) if (matches(f, q) && f.item->property("contentY").isValid()) { scrolling.item = f.item; break; }
    if (!scrolling.guard) {
        scrolling.guard = new QTimer(QCoreApplication::instance()); scrolling.guard->setInterval(100);
        QObject::connect(scrolling.guard, &QTimer::timeout, scrolling.guard, [] { if (scrolling.waiting && mono() - scrolling.sent > 2000) { scrolling.waiting = false; scroll_step(); } });
    }
    scrolling.guard->start();
    scroll_step();
}
void start() {
    if (!qobject_cast<QApplication *>(QCoreApplication::instance())) return;
    const QString path = qEnvironmentVariable("CLICK_SOCKET");
    qunsetenv("LD_PRELOAD"); // not for the programs that neroshop starts
    QLocalServer::removeServer(path);
    beat = new QTimer(QCoreApplication::instance());
    beat->setTimerType(Qt::PreciseTimer);
    meter.last_beat = mono();
    QObject::connect(beat, &QTimer::timeout, beat, [] { heartbeat(); watch_windows(); });
    beat->start(2);
    watch_windows();
    auto * server = new QLocalServer(QCoreApplication::instance());
    if (!server->listen(path)) qFatal("click driver: cannot listen");
    QObject::connect(server, &QLocalServer::newConnection, server, [server] {
        QLocalSocket * socket = server->nextPendingConnection();
        QObject::connect(socket, &QLocalSocket::disconnected, socket, &QObject::deleteLater);
        QObject::connect(socket, &QLocalSocket::readyRead, socket, [socket] {
            while (socket->canReadLine()) {
                const QJsonObject q = QJsonDocument::fromJson(socket->readLine()).object();
                // out of this slot, a click may open a dialog that runs its own event loop
                QTimer::singleShot(0, socket, [socket, q] {
                    const QString op = q["op"].toString();
                    if (op == "act") { begin_act(socket, q); return; }
                    if (op == "scroll") { begin_scroll(socket, q); return; }
                    if (op == "stats") {
                        socket->write(QJsonDocument(QJsonObject { { "first_frame", meter.first_frame_ever }, { "frames", double(meter.frames) }, { "start", meter.last_beat } }).toJson(QJsonDocument::Compact) + "\n");
                        socket->flush(); return;
                    }
                    if (op == "quiet") { beat->stop(); socket->write("{\"ok\":true}\n"); socket->flush(); return; }
                    if (op == "awake") { meter.last_beat = mono(); beat->start(); socket->write("{\"ok\":true}\n"); socket->flush(); return; }
                    socket->write(QJsonDocument(answer(q)).toJson(QJsonDocument::Compact) + "\n");
                    socket->flush();
                });
            }
        });
    });
}
// too early for sockets here, so wait for the event loop
void later() { if (qEnvironmentVariableIsSet("CLICK_SOCKET")) QMetaObject::invokeMethod(QCoreApplication::instance(), [] { start(); }, Qt::QueuedConnection); }
}
Q_COREAPP_STARTUP_FUNCTION(later)
