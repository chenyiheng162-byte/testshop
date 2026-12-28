// Qt 5 generic plugin for the isolated test runner. Adapted from the GUI
// harness. Read-only wallet getters. No evaluator, clipboard or raw text dump.
#include <QApplication>
#include <QBuffer>
#include <QDialogButtonBox>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QGenericPlugin>
#include <QHostAddress>
#include <QJSValue>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeyEvent>
#include <QLineEdit>
#include <QMessageBox>
#include <QMouseEvent>
#include <QNetworkProxy>
#include <QPainter>
#include <QPointer>
#include <QPushButton>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QThread>
#include <QRegion>
#include <QRegularExpression>
#include <QTransform>
#include <QtMath>
#include <QSet>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTimer>

namespace {
using Json = QJsonObject;
Json ok() { return {{"ok", true}}; }
Json error(const QString &reason) { return {{"ok", false}, {"error", reason}}; }

struct Control {
    QQuickItem *item;
    QQuickWindow *window;
    QRectF rect, visible;
    QString id;
    QString text() const { return item->property("text").toString(); }
    bool shown() const { return visible.width() >= 2 && visible.height() >= 2; }
};

void walk(QList<Control> &out, QQuickItem *item, QQuickWindow *window, QRectF clip) {
    if (!item || !item->isVisible() || item->opacity() <= 0) return;
    const QRectF rect = item->mapRectToScene({0, 0, item->width(), item->height()});
    if (item->clip()) clip &= rect;
    QString id;
    for (auto *ctx = qmlContext(item); ctx && id.isEmpty(); ctx = ctx->parentContext())
        id = ctx->nameForObject(item);
    out.append(Control{item, window, rect, rect & clip, id});
    for (auto *child : item->childItems()) walk(out, child, window, clip);
}

bool matches(const Control &c, const Json &q) {
    if (q.contains("placeholder") && c.item->property("placeholderText").toString()
            != q["placeholder"].toString()) return false;
    if (q.contains("password") && (c.item->property("echoMode").toInt() != QLineEdit::Password
            || c.item->property("editIndex").toInt() != 1 || c.window != QGuiApplication::modalWindow()))
        return false;
    if (q.contains("xmr")) {
        // Compare decimal values exactly, allowing only extra trailing zeros.
        auto value = c.text();
        if (value.contains('.')) {
            while (value.endsWith('0')) value.chop(1);
            if (value.endsWith('.')) value.chop(1);
        }
        if (value != q["xmr"].toString()) return false;
    }
    return (!q.contains("id") || c.id == q["id"].toString() || c.item->objectName() == q["id"].toString())
        && (!q.contains("type") || QString::fromLatin1(c.item->metaObject()->className()).contains(q["type"].toString()))
        && (!q.contains("text") || c.text() == q["text"].toString())
        && (!q.contains("has") || c.text().contains(q["has"].toString()));
}

Json seed(const QList<Control> &controls) {
    static const QRegularExpression word("^([1-9]|1[0-9]|2[0-5])\\.   [a-z]+$");
    int count = 0;
    QSet<int> shown;
    QQuickItem *display = nullptr;
    for (const auto &c : controls) {
        if (c.id == "walletSeedDisplay") display = c.item;
        auto *parent = c.item->parentItem();
        while (parent && parent != display) parent = parent->parentItem();
        if (!parent) continue;
        const auto match = word.match(c.text());
        if (!match.hasMatch()) continue;
        ++count;
        if (c.shown() && c.visible.contains(c.rect))
            shown.insert(match.captured(1).toInt());
    }
    return {{"ok", true}, {"count", count}, {"shown", shown.size()}};
}

QString classify(const QString &text) {
    for (const auto *prefix : {
        "Could not open the local database", "Could not read settings.json",
        "Could not start neroshopd", "Please wait for the local daemon",
        "A wallet file with the same name", "Wallet password is too short",
        "Wallet passwords do not match", "Could not load the wallet seed phrase",
        "Failed to save RSA key pair", "The daemon did not confirm",
        "Account saved, but", "Invalid password", "Bad network type",
        "Invalid mnemonic", "User not found", "Can't read the account",
        "Could not connect to the remote node", "Could not connect to the local node",
        "No reply from neroshopd", "Changes couldn't be saved locally",
        "Wallet sync failed.", "Still waiting for the node.",
        "Please enter your wallet password", "Payment not sent.", "Payment sent.",
        "The payment may have been sent.", "wallet must be fully synced with daemon"
    }) {
        if (text.contains(QLatin1String(prefix))) return QLatin1String(prefix);
    }
    return {};
}

Json dialog(const QList<Control> &controls) {
    QString reason;
    for (auto *widget : QApplication::topLevelWidgets()) {
        if (auto *box = qobject_cast<QMessageBox *>(widget); box && box->isVisible()) {
            reason = classify(box->text());
            if (reason.isEmpty()) reason = "QMessageBox";
        }
    }
    for (const auto &c : controls) {
        if (c.id == "messageBoxTextArea"
                || (c.id == "walletMessageArea" && c.item->property("messageCode").toInt() == 1)) {
            reason = classify(c.text());
            if (reason.isEmpty()) reason = "Application message";
            break;
        }
        if (c.id == "message" && c.shown() && !classify(c.text()).isEmpty())
            reason = classify(c.text());
    }
    return {{"ok", true}, {"visible", !reason.isEmpty()}, {"reason", reason}};
}

// Positive pixel selection. Start with a blank canvas, retain actual pixels
// only from public controls, and remove any overlapping credential fields.
// Neither the desktop nor any unfiltered grab is encoded, logged or saved.
Json screenshot(QQuickWindow *window, const QList<Control> &controls) {
    static const QSet<QString> publicIds = {
        "loginPageTitle", "restoreFromFileButton", "restoreFromSeedButton",
        "restoreFromKeysButton", "restoreFromHWButton", "walletFileBrowseButton",
        "rememberWalletCheckBox", "loginButton", "newUserButton",
        "walletPageBackButton", "walletPageNextButton", "walletNameText",
        "walletPathText", "walletPathChangeButton", "generateKeysButton",
        "seedMessageArea", "seedCopyButton", "registerButton", "registrationPageBackButton",
        "walletButton", "shopButton", "messagesButton", "ordersButton",
        "accountButton", "cartButton", "neroshopLogoImageButton", "addProductButton",
        "chooseFileButton", "listProductButton", "filterButton", "detailsButton",
        "payment0", "payment1", "payment2", "riskAccepted", "placeOrder",
        "orderTitle", "orderAmount", "steps", "productTitleText", "productQuantityStepper"
    };
    static const QSet<QString> privateIds = {
        "walletPasswordField", "walletPasswordConfirmField", "walletPasswordRestoreField",
        "seedInput", "walletSeedDisplay", "backupView", "backupText",
        "walletPathField", "walletFileField", "walletMessageArea"
    };
    QImage grab = window->grabWindow();
    if (grab.isNull() || grab.width() > 8192 || grab.height() > 8192)
        return error("Window capture failed");
    grab.setDevicePixelRatio(1);
    const qreal sx = qreal(grab.width()) / window->width();
    const qreal sy = qreal(grab.height()) / window->height();
    QRegion keep, exclude;
    for (const auto &c : controls) {
        if (c.id == "backupText") return error("Escrow backup still open");
        if (c.window != window || !c.shown()) continue;
        const QRect area = QTransform::fromScale(sx, sy).mapRect(c.visible).toAlignedRect();
        if (publicIds.contains(c.id) || publicIds.contains(c.item->objectName())) keep |= area;
        if (c.text().startsWith(QLatin1String("Enable escrow in Settings"))) keep |= area;
        if (privateIds.contains(c.id) || c.item->property("echoMode").isValid())
            exclude |= area.adjusted(-8, -8, 8, 8);
    }
    keep -= exclude;
    if (keep.isEmpty()) return error("No public region to capture");
    QImage safe(grab.size(), QImage::Format_RGB32);
    safe.fill(QColor("#252933"));
    {
        QPainter painter(&safe);
        painter.setClipRegion(keep);
        painter.drawImage(0, 0, grab);
    }
    QByteArray png;
    QBuffer buffer(&png);
    if (!buffer.open(QIODevice::WriteOnly) || !safe.save(&buffer, "PNG"))
        return error("PNG encoding failed");
    return {{"ok", true}, {"png", QString::fromLatin1(png.toBase64())}};
}

void key(QObject *target, int code, Qt::KeyboardModifiers modifiers = {}, const QString &text = {}) {
    QKeyEvent down(QEvent::KeyPress, code, modifiers, text);
    QKeyEvent up(QEvent::KeyRelease, code, modifiers, text);
    QCoreApplication::sendEvent(target, &down);
    QCoreApplication::sendEvent(target, &up);
}

void type(QObject *target, const QString &input) {
    key(target, Qt::Key_A, Qt::ControlModifier);
    key(target, Qt::Key_Delete);
    for (const auto ch : input)
        key(target, ch.toUpper().unicode(), {}, QString(ch));
}

void click(QQuickWindow *w, QPointF p) {
    const QPointF global = w->mapToGlobal(p.toPoint());
    QMouseEvent move(QEvent::MouseMove, p, p, global, Qt::NoButton, Qt::NoButton, Qt::NoModifier);
    QMouseEvent down(QEvent::MouseButtonPress, p, p, global, Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
    QMouseEvent up(QEvent::MouseButtonRelease, p, p, global, Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
    QCoreApplication::sendEvent(w, &move);
    QCoreApplication::sendEvent(w, &down);
    QCoreApplication::sendEvent(w, &up);
}

Json file(const QString &path) {
    const QFileInfo info(path);
    if (!info.isAbsolute() || !info.isFile() || !QStringList{"png","jpg","jpeg","keys"}.contains(info.suffix().toLower()))
        return error("Invalid file selection");
    for (auto *widget : QApplication::topLevelWidgets()) {
        auto *picker = qobject_cast<QFileDialog *>(widget);
        if (!picker || !picker->isVisible()) continue;
        auto *edit = picker->findChild<QLineEdit *>("fileNameEdit");
        auto *buttons = picker->findChild<QDialogButtonBox *>();
        auto *open = buttons ? buttons->button(QDialogButtonBox::Open) : nullptr;
        if (!edit || !open) return error("Unknown picker layout");
        edit->setFocus();
        type(edit, path);
        if (auto *popup = QApplication::activePopupWidget()) popup->close();
        if (!open->isEnabled() || QFileInfo(edit->text()) != info) return error("Open is disabled");
        open->click();
        return ok();
    }
    return error("No file dialog");
}

// Scroll only ancestors containing the selected item. A later find confirms
// the new visible rectangle before the controller attempts the click.
void reveal(const Control &c) {
    for (auto *p = c.item->parentItem(); p; p = p->parentItem()) {
        if (p->property("contentX").isValid() && p->property("contentWidth").isValid()) {
            const qreal limit = p->property("contentWidth").toReal() - p->width();
            const qreal x = c.item->mapToItem(p, c.item->boundingRect().center()).x();
            if (limit > 0) p->setProperty("contentX", qBound(qreal(0),
                p->property("contentX").toReal() + x - p->width()/2, limit));
        }
        if (!p->property("contentY").isValid() || !p->property("contentHeight").isValid()) continue;
        const qreal max = p->property("contentHeight").toReal() - p->height();
        if (max <= 0) continue;
        const qreal y = c.item->mapToItem(p, c.item->boundingRect().center()).y();
        p->setProperty("contentY", qBound(qreal(0), p->property("contentY").toReal() + y - p->height()/2, max));
    }
}

// Only call fixed, read-only getters. Never invoke a payment or expose seeds.
// Public addresses stay inside the endpoint controller for exact comparisons.
Json walletStatus(QQuickWindow *main) {
    auto *context = main ? qmlContext(main) : nullptr;
    auto *wallet = context ? context->contextProperty("Wallet").value<QObject *>() : nullptr;
    if (!wallet || !wallet->property("opened").toBool()) return error("Wallet not open");
    QString network, address;
    bool synced = false, connected = false, daemonSynced = false;
    if (!QMetaObject::invokeMethod(wallet, "getNetworkTypeString", Q_RETURN_ARG(QString, network))
            || network != "stagenet") return error("Expected a stagenet wallet");
    if (!QMetaObject::invokeMethod(wallet, "getPrimaryAddress", Q_RETURN_ARG(QString, address))
            || !QMetaObject::invokeMethod(wallet, "isSynced", Q_RETURN_ARG(bool, synced))
            || !QMetaObject::invokeMethod(wallet, "isConnectedToDaemon", Q_RETURN_ARG(bool, connected))
            || !QMetaObject::invokeMethod(wallet, "isDaemonSynced", Q_RETURN_ARG(bool, daemonSynced)))
        return error("Missing wallet status getters");
    const auto history = wallet->property("transfers");
    const auto balance = wallet->property("balanceUnlocked");
    const auto pending = wallet->property("paymentPending");
    if (!history.canConvert<QVariantList>() || !balance.isValid() || !pending.isValid())
        return error("Missing wallet history, balance or payment state");
    QJsonArray transfers;
    for (const auto &item : history.toList()) {
        const auto row = item.toMap();
        if (!row.contains("amount") || !row.contains("is_incoming") || !row.contains("is_outgoing")
                || row.value("is_incoming").toBool() == row.value("is_outgoing").toBool())
            return error("Incomplete wallet history");
        transfers.append(Json{{"txid", row.value("tx_id").toString()},
                              {"incoming", row.value("is_incoming").toBool()},
                              {"amount", QString::number(row.value("amount").toDouble(), 'f', 12)},
                              {"fee", row.value("fee").toString()}});
    }
    return {{"ok", true}, {"address", address}, {"synced", synced}, {"connected", connected},
            {"daemon_synced", daemonSynced}, {"pending", pending.toBool()}, {"transfers", transfers},
            {"unlocked", qIsFinite(balance.toDouble()) ? QString::number(balance.toDouble(), 'f', 12) : QString()}};
}

// Inspect the list the page actually bound to, including off-screen cards.
// Do not serialize shipping details or free-form messages.
QVariant unpack(const QVariant &value) {
    return value.userType() == qMetaTypeId<QJSValue>() ? value.value<QJSValue>().toVariant() : value;
}

Json orders(const QList<Control> &controls) {
    for (const auto &c : controls) {
        if (c.id != "ordersPage") continue;
        const auto cards = unpack(c.item->property("cards"));
        if (!cards.canConvert<QVariantList>()) return error("Unknown card list");
        QJsonArray snapshot;
        for (const auto &value : cards.toList()) {
            const auto row = unpack(value).toMap();
            const auto order = unpack(row.value("order")).toMap();
            const auto escrow = unpack(row.value("escrow")).toMap();
            const auto id = row.value("ref").toString().section('@', 0, 0);
            static const QRegularExpression uuid(
                "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$");
            if (!uuid.match(id).hasMatch()) return error("Invalid order reference");
            const auto shipping = order.value("shipping_address").toString();
            Json card{{"id", id}, {"role", row.value("role").toString()},
                      {"signed", order.value("signed").toBool()},
                      {"shipping", shipping.contains("Test Buyer") && shipping.contains("1 Sample Road")},
                      {"escrow", !escrow.isEmpty()},
                      {"mode", escrow.isEmpty() ? QStringLiteral("Direct") : escrow.value("mode").toString()}};
            const auto address = order.value("pay_address").toString();
            card["directMatch"] = !address.isEmpty() && address == order.value("seller_id").toString()
                && order.value("pay_amount").toString() == order.value("total").toString();
            for (const auto *field : {"total", "payment_option", "status", "customer_id", "seller_id", "pay_address"})
                card[field] = order.value(field).toString();
            for (const auto *field : {"amount", "stage", "phase", "address", "hint", "arbiter_id",
                                      "arbiter_fee", "release_amount", "refund_amount", "ruling_amount"})
                card[field] = escrow.value(field).toString();
            card["actions"] = QJsonArray::fromVariantList(unpack(escrow.value("actions")).toList());
            const auto state = escrow.value("state").toString();
            QString outcome;
            if (state.endsWith(" (Release to the seller)")) outcome = "release";
            else if (state.endsWith(" (Refund to the buyer)")) outcome = "refund";
            else if (state.endsWith(" (Ruling for the seller)")) outcome = "ruling:seller";
            else if (state.endsWith(" (Ruling for the buyer)")) outcome = "ruling:buyer";
            card["outcome"] = outcome;
            for (const auto *field : {"pending", "finished", "needs_confirmation"})
                card[field] = escrow.value(field).toBool();
            for (const auto *field : {"alarm", "error"})
                card[field] = !escrow.value(field).toString().isEmpty();
            snapshot.append(card);
        }
        return {{"ok", true}, {"cards", snapshot}};
    }
    return error("Orders page is not visible");
}

// Shutdown progress, readable while the event loop still serves this socket.
int closeEvents = 0;
bool quitSeen = false;
struct CloseSpy : QObject {
    bool eventFilter(QObject *object, QEvent *event) override {
        if (event->type() == QEvent::Close && qobject_cast<QWindow *>(object)) ++closeEvents;
        return false;
    }
};

Json state() {
    QJsonArray windows, widgets;
    for (auto *w : QGuiApplication::allWindows())
        windows.append(Json{{"class", w->metaObject()->className()}, {"title", w->title()},
                            {"visible", w->isVisible()}, {"modality", int(w->modality())},
                            {"top", !w->parent()}});
    for (auto *w : QApplication::topLevelWidgets())
        if (w->isVisible()) widgets.append(w->metaObject()->className());
    auto *modal = QGuiApplication::modalWindow();
    return {{"ok", true}, {"windows", windows}, {"widgets", widgets}, {"close_events", closeEvents},
            {"quit_seen", quitSeen}, {"modal", modal ? modal->title() : QString()},
            {"loop_level", QThread::currentThread()->loopLevel()}};
}

Json answer(const Json &q) {
    const auto op = q["op"].toString();
    if (op == "state") return state();
    if (op == "file") return file(q["value"].toString());
    QList<Control> controls;
    QQuickWindow *main = nullptr;
    for (auto *w : QGuiApplication::topLevelWindows()) {
        auto *window = qobject_cast<QQuickWindow *>(w);
        if (!window || !window->isVisible()) continue;
        if (window->title().startsWith("neroshop v")) main = window;
        if (op != "ping" && op != "wallet") walk(controls, window->contentItem(), window, QRectF(QPointF(), window->size()));
    }
    if (op == "ping") {
        Json result = ok();
        result["connected"] = QJsonValue::Null;
        result["logged"] = false;
        if (auto *context = main ? qmlContext(main) : nullptr) {
            const auto user = context->contextProperty("User").value<QObject *>();
            const auto wallet = context->contextProperty("Wallet").value<QObject *>();
            result["logged"] = user && wallet && user->property("logged").toBool()
                && wallet->property("opened").toBool();
            const auto daemon = context->contextProperty("DaemonManager").value<QObject *>();
            if (daemon && daemon->property("daemonConnected").isValid())
                result["connected"] = daemon->property("daemonConnected").toBool();
        }
        return result;
    }
    if (op == "wallet") return walletStatus(main);
    if (op == "dialog") return dialog(controls);
    if (op == "seed") return seed(controls);
    if (op == "orders") return orders(controls);
    if (op == "shot" || op == "close" || op == "resize") {
        if (!main) return error("No main window");
        if (op == "shot") return screenshot(main, controls);
        if (op == "close") {
            QTimer::singleShot(50, main, [main] { main->close(); });
        } else {
            main->resize(qBound(1024, q["w"].toInt(), 1920), qBound(600, q["h"].toInt(), 1200));
        }
        return ok();
    }
    QList<Control> matchesFound;
    for (const auto &c : controls)
        if (matches(c, q)) matchesFound.append(c);
    if (op == "find") {
        QJsonArray list;
        for (const auto &c : matchesFound) {
            list.append(Json{{"id", c.id}, {"objectName", c.item->objectName()}, {"enabled", c.item->isEnabled()},
                             {"shown", c.shown()}, {"whole", c.visible.contains(c.rect.center())},
                             {"x", c.window->mapToGlobal(c.visible.center().toPoint()).x()},
                             {"y", c.window->mapToGlobal(c.visible.center().toPoint()).y()},
                             {"filled", !c.text().isEmpty()},
                             {"checked", c.item->property("checked").toBool()}});
        }
        return {{"ok", true}, {"found", list}};
    }
    int nth = q["nth"].toInt();
    if (nth < 0 || nth >= matchesFound.size()) return error("Control not found");
    const auto c = matchesFound.at(nth);
    if (op == "reveal") {
        c.window->requestActivate();
        reveal(c);
        return ok();
    }
    if (!c.item->isEnabled() || !c.shown()) return error("Control is disabled or clipped");
    if (auto *modal = QGuiApplication::modalWindow(); modal && modal != c.window)
        return error("A modal window is blocking input");
    if (op == "click") {
        c.window->requestActivate();
        // Respond before a file picker enters a nested event loop.
        QTimer::singleShot(50, c.window, [c] { click(c.window, c.visible.center()); });
    } else if (op == "type") {
        const auto value = q["value"].toString();
        QPointer<QQuickItem> field(c.item);
        click(c.window, c.visible.center());
        if (!field || !field->hasActiveFocus()) return error("Cannot focus input");
        type(c.window, value);
        if (!field || c.text() != value) return error("Input was not accepted");
    } else if (op == "key") {
        key(c.window, q["key"].toInt());
    } else return error("Unsupported operation");
    return ok();
}
} // namespace

class CrossDriver final : public QGenericPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QGenericPluginFactoryInterface_iid FILE "cross.json")
public:
    QObject *create(const QString &name, const QString &) override {
        const int port = qEnvironmentVariableIntValue("CROSS_PORT");
        const auto token = qEnvironmentVariable("CROSS_TOKEN");
        if (name != "cross" || port < 1 || port > 65535 || token.size() < 16) return nullptr;
        qunsetenv("CROSS_TOKEN");
        qunsetenv("CROSS_PORT");
        // Exercise Qt's picker on both platforms. The test never drives the desktop.
        QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
        auto *server = new QTcpServer;
        server->setProxy(QNetworkProxy::NoProxy);
        if (!server->listen(QHostAddress::LocalHost, quint16(port))) {
            delete server;
            return nullptr;
        }
        qApp->installEventFilter(new CloseSpy);
        const auto mark = qEnvironmentVariable("CROSS_MARK");
        connect(qApp, &QCoreApplication::aboutToQuit, qApp, [mark] {
            quitSeen = true;
            QFile file(mark);
            if (file.open(QIODevice::Append)) file.write("aboutToQuit\n");
        });
        connect(server, &QTcpServer::newConnection, server, [server, token] {
            auto *socket = server->nextPendingConnection();
            if (!socket) return;
            socket->setReadBufferSize(65536);
            connect(socket, &QTcpSocket::disconnected, socket, &QObject::deleteLater);
            connect(socket, &QTcpSocket::readyRead, socket, [socket, token] {
                while (socket->canReadLine()) {
                    auto request = QJsonDocument::fromJson(socket->readLine()).object();
                    if (request.take("token").toString() != token) {
                        socket->abort();
                        return;
                    }
                    const auto result = answer(request);
                    socket->write(QJsonDocument(result).toJson(QJsonDocument::Compact) + "\n");
                    socket->flush();
                }
                if (socket->bytesAvailable() >= socket->readBufferSize()) socket->abort();
            });
        });
        return server;
    }
};

#include "cross.moc"
