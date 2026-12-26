// Exercise the installed Qt runtime without starting neroshop or any daemon.
#include <QGuiApplication>
#include <QImageReader>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>

int main(int argc, char **argv) {
    QGuiApplication app(argc, argv);
    const auto formats = QImageReader::supportedImageFormats();
    for (const auto *format : {"gif", "jpeg", "svg", "tiff"}) {
        if (!formats.contains(format)) {
            qCritical("Missing %s reader", format);
            return 1;
        }
    }
    QQmlEngine engine;
    QQmlComponent component(&engine);
    component.setData(R"(
        import QtQuick 2.15
        import QtQuick.Controls 2.15
        import QtQuick.Dialogs 1.3 as Dialogs
        import QtQuick.Layouts 1.15
        import QtQuick.Shapes 1.12
        import QtQuick.Window 2.12
        import Qt.labs.platform 1.1 as Platform
        import QtGraphicalEffects 1.12
        Button { text: "Packaging test" }
    )", QUrl());
    QScopedPointer<QObject> root(component.create());
    if (!qobject_cast<QQuickItem *>(root.data())) {
        qCritical("%s", qPrintable(component.errorString()));
        return 1;
    }
    return 0;
}
