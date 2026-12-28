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
#include <QTimer>
#include <QWheelEvent>
#include <QtTest/qtestkeyboard.h>
#include <QtTest/qtestmouse.h>

#include <cxxabi.h>
#include <dlfcn.h>
#include <cstdio>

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

namespace {
struct Found { QQuickItem * item; QQuickWindow * window; QRectF rect, seen; QString id; };

QString text_of(QQuickItem * item, const char * name) {
    const QVariant value = item->property(name);
    return value.canConvert<QString>() ? value.toString() : QString();
}
void walk(QQuickItem * item, QQuickWindow * window, QRectF clip, QList<Found>& out) {
    if (!item->isVisible() || item->opacity() == 0) return;
    const QRectF rect = item->mapRectToScene(QRectF(0, 0, item->width(), item->height()));
    if (item->clip()) clip &= rect;
    QString id;
    for (QQmlContext * context = qmlContext(item); context && id.isEmpty(); context = context->parentContext()) id = context->nameForObject(item);
    out.append({ item, window, rect, rect & clip, id });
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
    if (want.contains("id") && f.id != want["id"].toString()) return false;
    if (want.contains("text") && text_of(f.item, "text") != want["text"].toString()) return false;
    if (want.contains("has") && !text_of(f.item, "text").contains(want["has"].toString())) return false;
    if (want.contains("hint") && text_of(f.item, "placeholderText") != want["hint"].toString()) return false;
    if (want.contains("type") && !QString(f.item->metaObject()->className()).contains(want["type"].toString())) return false;
    return true;
}
QJsonObject describe(const Found& f) {
    QJsonObject o { { "id", f.id }, { "type", f.item->metaObject()->className() }, { "text", text_of(f.item, "text") },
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
    // for finding cut off or spilling text
    if (f.item->property("text").isValid()) {
        for (const char * name : { "contentWidth", "contentHeight", "truncated", "wrapMode", "elide" })
            if (f.item->property(name).isValid()) o[name] = QJsonValue::fromVariant(f.item->property(name));
        if (QQuickItem * p = f.item->parentItem()) { o["px"] = f.item->x(); o["pw"] = p->width(); o["ptype"] = p->metaObject()->className(); }
    }
    for (const char * name : { "checked", "displayText", "currentText" })
        if (f.item->property(name).isValid()) o[name] = QJsonValue::fromVariant(f.item->property(name));
    return o;
}
QJsonObject answer(const QJsonObject& q) {
    const QString op = q["op"].toString();
    if (op == "ping") return { { "ok", true } }; // answered from the GUI thread: the delay is how long the window is stuck
    if (op == "clip") return { { "text", QGuiApplication::clipboard()->text() } };
    if (op == "clip_set") { QGuiApplication::clipboard()->setText(q["value"].toString()); return { { "ok", true } }; }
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
                window->setMaximumSize(QSize(16777215, 16777215)); if (q.contains("min")) window->setMinimumSize(QSize(q["min"].toInt(), 400)); window->setGeometry(0, 0, q["w"].toInt(), q["h"].toInt());
                return { { "ok", true } };
            }
        return { { "error", "no window" } };
    }
    // Read-only checks, and the few test shortcuts that lab.py names (a QML expression in the context of one control)
    if (op == "eval") {
        QList<Found> where = found;
        if (!q.contains("id") && !q.contains("has") && !q.contains("text") && !q.contains("type")) where = everything();
        if (q.contains("nth")) where = where.mid(q["nth"].toInt(), 1);
        for (const Found& f : where) if (QQmlContext * context = qmlContext(f.item)) {
            QQmlExpression expression(context, f.item, q["expr"].toString());
            const QVariant value = expression.evaluate();
            if (expression.hasError()) return { { "error", expression.error().toString() } };
            return { { "ok", true }, { "value", QJsonValue::fromVariant(value) } };
        }
        return { { "error", "not found" } };
    }
    if (op == "park") { // move the pointer somewhere harmless so that nothing looks hovered in a screenshot
        for (QWindow * w : QGuiApplication::topLevelWindows())
            if (auto * window = qobject_cast<QQuickWindow *>(w)) if (window->isVisible()) QTest::mouseMove(window, QPoint(4, 140));
        return { { "ok", true } };
    }
    const int nth = q["nth"].toInt(0);
    if (found.size() <= nth) return { { "error", "not found" } };
    const Found f = found[nth];
    if (!f.item->isEnabled()) return { { "error", "disabled" } };
    if (!f.seen.contains(f.rect.center()) && f.seen.isEmpty()) return { { "error", "not on screen" } };
    const QPoint at = f.seen.center().toPoint();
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
void start() {
    if (!qobject_cast<QApplication *>(QCoreApplication::instance())) return;
    const QString path = qEnvironmentVariable("CLICK_SOCKET");
    // the programs neroshop starts keep only the no-network shim, never the click driver
    qputenv("LD_PRELOAD", qgetenv("NONET_SO"));
    QLocalServer::removeServer(path);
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
