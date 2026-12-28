// Use the real provider with an in-memory loader. From the project root:
// moc src/gui/image_loader.hpp -o moc_image_loader.cpp
// c++ -std=c++17 -fPIC -pthread tests/image_provider_test.cpp src/gui/image_provider.cpp moc_image_loader.cpp $(pkg-config --cflags --libs Qt5Quick) -o image_provider_test
#include "../src/gui/image_provider.hpp"
#include "../src/gui/image_loader.hpp"

#include <atomic>
#include <cassert>
#include <iostream>
#include <thread>

static std::atomic<int> loads{0};
static QImage photo;

ImageLoader::ImageLoader(QObject *parent) : QObject(parent) {}

ImageLoader *ImageLoader::instance() {
    static ImageLoader loader;
    return &loader;
}

QImage ImageLoader::load(const QString &) const {
    ++loads;
    return photo;
}

int main() {
    ImageProvider provider("listing");
    const int limit = provider.cacheSize();
    assert(limit == 10 * 1024 * 1024);
    QSize size;
    assert(provider.requestImage("late", &size, {}).isNull());
    photo = QImage(32, 16, QImage::Format_RGB32);
    assert(!provider.requestImage("late", &size, {}).isNull());
    assert(size == QSize(32, 16));
    provider.requestImage("late", &size, QSize(8, 8));
    assert(size == QSize(8, 4) && loads == 2);

    photo = QImage(2048, 2048, QImage::Format_RGB32);
    for (int i = 0; i < 2; ++i) {
        assert(provider.requestImage("large", nullptr, {}).size() == photo.size());
    }
    assert(loads == 4);
    provider.setCacheSize(0);
    assert(!provider.requestImage("disabled", nullptr, {}).isNull());

    photo = QImage(64, 64, QImage::Format_RGB32);
    auto read = [&] {
        for (int i = 0; i < 1000; ++i)
            assert(provider.requestImage("small", nullptr, {}).size() == photo.size());
    };
    std::thread reader(read);
    for (int i = 0; i < 1000; ++i) provider.setCacheSize(i % 2 ? limit : 0);
    read();
    reader.join();
    std::cout << "PASS missing, scaled, oversized and concurrent image requests\n";
}
