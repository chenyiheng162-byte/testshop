#pragma once
// Just enough of Qt to compile wallet_manager.cpp without Qt. NOT Qt. invokeMethod is a queue run by the test's main thread.
#include <condition_variable>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <variant>
#include <vector>
struct QString {
    std::string s; QString() {} QString(const char* c) : s(c) {}
    static QString fromStdString(const std::string& x) { QString q; q.s = x; return q; }
    static QString number(double d, char, int) { return fromStdString(std::to_string(d)); }
    QString arg(const QString&) const { return *this; }
    std::string toStdString() const { return s; }
    bool operator==(const QString& o) const { return s == o.s; }
    bool operator<(const QString& o) const { return s < o.s; }
    std::vector<QString> split(char) const { return {*this}; }
    QString toLower() const { return *this; }
};
struct QStringList : std::vector<QString> { QStringList() {} QStringList(std::vector<QString> v) : std::vector<QString>(std::move(v)) {} void append(const QString& v) { push_back(v); } QStringList& operator<<(const QString& v) { push_back(v); return *this; } };
using qulonglong = unsigned long long;
struct QVariantMap;
struct QVariant {
    std::variant<std::monostate, bool, unsigned long long, double, QString, std::shared_ptr<QVariantMap>> v;
    QVariant() {} QVariant(bool x) : v(x) {} QVariant(unsigned int x) : v((unsigned long long) x) {} QVariant(unsigned long long x) : v(x) {} QVariant(double x) : v(x) {} QVariant(const QString& x) : v(x) {}
    QVariant(const QVariantMap& m);
    QVariantMap toMap() const;
    QString toString() const { auto* p = std::get_if<QString>(&v); return p ? *p : QString(); }
    double toDouble() const { auto* p = std::get_if<double>(&v); return p ? *p : 0; }
    bool operator==(const QVariant& o) const;
};
struct QVariantList : std::vector<QVariant> { void append(const QVariantMap& m); bool isEmpty() const { return empty(); } };
struct QVariantMap : std::map<QString, QVariant> {
    void insert(const QString& k, const QVariant& v) { this->insert_or_assign(k, v); }
    QVariant value(const QString& k) const { auto i = find(k); return i == end() ? QVariant() : i->second; }
    QVariant operator[](const QString& k) const { return value(k); }
};
inline QVariant::QVariant(const QVariantMap& m) : v(std::make_shared<QVariantMap>(m)) {}
inline QVariantMap QVariant::toMap() const { auto* p = std::get_if<std::shared_ptr<QVariantMap>>(&v); return p ? **p : QVariantMap(); }
inline bool QVariant::operator==(const QVariant& o) const {
    if (v.index() != o.v.index()) return false;
    if (v.index() != 5) return v == o.v;
    QVariantMap a = toMap(), b = o.toMap();
    return static_cast<const std::map<QString, QVariant>&>(a) == static_cast<const std::map<QString, QVariant>&>(b);
}
inline bool operator!=(const QVariantList& a, const QVariantList& b) { return !(static_cast<const std::vector<QVariant>&>(a) == static_cast<const std::vector<QVariant>&>(b)); }
inline void QVariantList::append(const QVariantMap& m) { push_back(QVariant(m)); }
struct Loop {
    std::mutex m; std::condition_variable cv; std::deque<std::pair<std::weak_ptr<int>, std::function<void()>>> q;
    static Loop& get() { static Loop l; return l; }
};
struct QObject { std::shared_ptr<int> alive = std::make_shared<int>(0); QObject(QObject* = nullptr) {} virtual ~QObject() {} };
namespace Qt { enum ConnectionType { QueuedConnection }; }
struct QMetaObject {
    template <class F> static void invokeMethod(QObject* o, F f, Qt::ConnectionType) { Loop& l = Loop::get(); { std::lock_guard<std::mutex> g(l.m); l.q.emplace_back(o->alive, f); } l.cv.notify_all(); }
};
#define Q_OBJECT
#define Q_PROPERTY(...)
#define Q_INVOKABLE
#define signals public
#define slots
#define emit
