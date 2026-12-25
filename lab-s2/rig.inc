// LAB ONLY: runs inside the real main.cpp instead of app.exec(). Types into the real SearchBar and measures how long the GUI thread is stuck
#include <QElapsedTimer>
#include <QTimer>
#include <QQuickItem>
#include <QQuickWindow>
#include <functional>
static int run_rig(QCoreApplication& app, QObject* root) {
    QQuickItem* bar = nullptr;
    std::function<void(QQuickItem*)> visit = [&](QQuickItem* i) { if (!bar && i->property("searchButton").isValid() && i->property("model").isValid()) bar = i; for (auto* c : i->childItems()) visit(c); };
    visit(qobject_cast<QQuickWindow*>(root)->contentItem());
    if (!bar) for (auto* i : root->findChildren<QQuickItem*>()) visit(i);
    if (!bar) { std::cout << "RIG no search bar" << std::endl; return 1; }
    QQuickItem* field = bar->childItems()[0];
    QObject* button = bar->property("searchButton").value<QObject*>();
    QObject* stack = nullptr; for (auto* i : root->findChildren<QQuickItem*>()) if (i->property("lastPushedSource").isValid()) stack = i;
    QElapsedTimer clock; clock.start(); qint64 last = 0, worst = 0, total = 0; QTimer tick; tick.setTimerType(Qt::PreciseTimer);
    QObject::connect(&tick, &QTimer::timeout, [&] { qint64 now = clock.elapsed(), gap = now - last; last = now; if (gap > worst) worst = gap; if (gap > 100) total += gap; }); tick.start(5);
    auto wait = [&](int ms) { QElapsedTimer t; t.start(); while (t.elapsed() < ms) app.processEvents(QEventLoop::WaitForMoreEvents, 20); };
    auto count = [&] { return bar->property("model").toList().size(); };
    auto begin = [&](const char* name) { std::cout << "RIG BEGIN " << name << std::endl; last = clock.elapsed(); worst = total = 0; };
    auto end = [&](const char* name, qint64 t) { wait(60); std::cout << "RIG RESULT " << name << ": longest freeze " << worst << " ms, frozen for " << total << " ms in all, results " << count() << " after " << t << " ms" << std::endl; };
    auto type = [&](const QString& text) { for (int i = 1; i <= text.size(); i++) { field->setProperty("text", text.left(i)); wait(120); } };
    auto settle = [&](int want, int limit) { QElapsedTimer t; t.start(); while (t.elapsed() < limit && count() != want) wait(20); return t.elapsed(); };
    wait(7000); std::cout << "RIG started, stack " << (stack != nullptr) << std::endl;
    begin("idle"); wait(11000); end("idle", 0);
    QElapsedTimer t;
    begin("typing 'shoes', 5 sellers online"); t.start(); type("shoes"); settle(5, 30000); end("typing 'shoes', 5 sellers online", t.elapsed()); wait(1000);
    begin("clear"); field->setProperty("text", ""); wait(3000); end("clear", 0);
    begin("typing 'boots', 1 of 3 sellers offline"); t.start(); type("boots"); settle(2, 60000); wait(12000); end("typing 'boots', 1 of 3 sellers offline", t.elapsed()); wait(1000);
    begin("clear2"); field->setProperty("text", ""); wait(12000); end("clear2", 0);
    begin("typing 'shoes' and Enter at once"); t.start(); type("shoes"); QMetaObject::invokeMethod(button, "activate");
    { QElapsedTimer u; u.start(); auto shown = [&] { return stack && stack->property("lastPushedSource").toString().contains("Catalog"); }; while (u.elapsed() < 30000 && !shown()) wait(20); std::cout << "RIG catalog page " << shown() << std::endl; }
    end("typing 'shoes' and Enter at once", t.elapsed());
    wait(1000); field->setProperty("text", ""); wait(3000);
    begin("home page, 1 of 8 sellers offline"); t.start(); int recent = -1;
    if (stack) { std::cout << "RIG push " << QMetaObject::invokeMethod(stack, "pushPage", Q_ARG(QVariant, QString("qrc:/qml/pages/HomePage.qml")), Q_ARG(QVariant, 1)) << std::endl;
        while (t.elapsed() < 40000 && recent <= 0) { wait(50); for (auto* i : root->findChildren<QQuickItem*>()) { QByteArray c = i->metaObject()->className(); if (c.startsWith("QQuickRepeater") && i->parentItem() && QByteArray(i->parentItem()->metaObject()->className()) == "QQuickFlow") recent = std::max(recent, i->property("count").toInt()); } } }
    std::cout << "RIG recent listings shown " << recent << std::endl; end("home page, 1 of 8 sellers offline", t.elapsed());
    wait(1000); std::cout << "RIG exit" << std::endl;
    return 0;
}
