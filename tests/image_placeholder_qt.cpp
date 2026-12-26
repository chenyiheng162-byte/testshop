// A missing picture must still be visible on a white tile.
#include <QGuiApplication>
#include <QImage>
#include <QQmlComponent>
#include <QQuickItem>
#include <QQuickView>

#include <memory>

int main(int argc, char** argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    QQuickView view;
    view.setColor(Qt::white);
    view.resize(120, 120);
    QQmlComponent component(view.engine(), QUrl::fromLocalFile(LISTING_IMAGE));
    std::unique_ptr<QQuickItem> item(qobject_cast<QQuickItem*>(component.create()));
    if (!item) qFatal("cannot load ListingImage: %s", qPrintable(component.errorString()));
    item->setParentItem(view.contentItem());
    item->setSize(QSizeF(120, 120));
    view.show();
    const QImage shot = view.grabWindow().convertToFormat(QImage::Format_RGB32);
    int drawn = 0;
    for (int y = 0; y < shot.height(); ++y)
        for (int x = 0; x < shot.width(); ++x)
            if (qGray(shot.pixel(x, y)) < 200) ++drawn;
    if (drawn < shot.width() * shot.height() / 4) qFatal("placeholder is invisible on white: %d pixels", drawn);
}
