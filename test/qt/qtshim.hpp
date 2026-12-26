// Just enough of Qt to compile and run listings_model.cpp without Qt. NOT Qt: only the names and the behaviour that file needs.
#pragma once
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <ctime>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <variant>
#include <vector>
using qint64 = long long;
namespace Qt { enum { UserRole = 256 }; enum CaseSensitivity { CaseInsensitive, CaseSensitive }; enum DateFormat { ISODateWithMs }; }
template <class T> struct QList : std::vector<T> {
    using std::vector<T>::vector; using V = std::vector<T>;
    QList& operator<<(const T& v) { V::push_back(v); return *this; } void append(const T& v) { V::push_back(v); }
    void insert(int i, const T& v) { assert(i >= 0 && i <= size()); V::insert(V::begin() + i, v); } void remove(int i) { assert(i >= 0 && i < size()); V::erase(V::begin() + i); }
    int size() const { return (int) V::size(); } bool isEmpty() const { return V::empty(); }
    T& operator[](int i) { assert(i >= 0 && i < size()); return V::operator[](i); } const T& operator[](int i) const { assert(i >= 0 && i < size()); return V::operator[](i); }
};
template <class T> using QVector = QList<T>;
template <class K, class T> struct QMap : std::map<K, T> {
    using M = std::map<K, T>; using std::map<K, T>::map;
    struct const_iterator : M::const_iterator { const_iterator(typename M::const_iterator i) : M::const_iterator(i) {} const K& key() const { return (*this)->first; } const T& value() const { return (*this)->second; } };
    const_iterator constBegin() const { return M::begin(); } const_iterator constEnd() const { return M::end(); }
    void insert(const K& k, const T& v) { M::insert_or_assign(k, v); } bool contains(const K& k) const { return M::count(k); } bool isEmpty() const { return M::empty(); } int size() const { return (int) M::size(); }
    T value(const K& k) const { auto i = M::find(k); return i == M::end() ? T() : i->second; } QList<T> values() const { QList<T> l; for (auto& p : *this) l << p.second; return l; }
    using M::operator[]; T operator[](const K& k) const { return value(k); }
};
template <class K, class T> using QHash = QMap<K, T>;
struct QByteArray { std::string s; QByteArray(const char* c = "") : s(c) {} QByteArray(std::string x) : s(std::move(x)) {} static QByteArray fromStdString(const std::string& x) { return {x}; } std::string toStdString() const { return s; }
    bool isEmpty() const { return s.empty(); } const char* constData() const { return s.c_str(); } int length() const { return (int) s.size(); }
    QByteArray replace(char c, const char* with) { std::string o; for (char x : s) if (x == c) o += with; else o += x; s = o; return *this; } };
inline QByteArray operator+(const char* a, const QByteArray& b) { return {a + b.s}; } inline QByteArray operator+(const QByteArray& a, const char* b) { return {a.s + b}; }
struct QString { std::string s; QString(const char* c = "") : s(c) {} static QString fromStdString(const std::string& x) { QString q; q.s = x; return q; } static QString fromUtf8(const char* c) { return c; }
    std::string toStdString() const { return s; } QByteArray toUtf8() const { return {s}; } bool isEmpty() const { return s.empty(); } bool operator==(const QString& o) const { return s == o.s; } bool operator!=(const QString& o) const { return s != o.s; } bool operator<(const QString& o) const { return s < o.s; }
    static int compare(const QString& a, const QString& b, Qt::CaseSensitivity c) { return c == Qt::CaseInsensitive ? strcasecmp(a.s.c_str(), b.s.c_str()) : a.s.compare(b.s); } };
struct QStringList : QList<QString> { using QList<QString>::QList; QStringList& operator<<(const QString& v) { push_back(v); return *this; } bool contains(const QString& v, Qt::CaseSensitivity c = Qt::CaseSensitive) const { for (auto& x : *this) if (!QString::compare(x, v, c)) return true; return false; } };
struct QVariant; using QVariantList = QList<QVariant>; using QVariantMap = QMap<QString, QVariant>;
struct QVariant { std::variant<std::monostate, int, double, QString, QStringList, std::shared_ptr<QVariantList>, std::shared_ptr<QVariantMap>> v;
    QVariant() {} QVariant(int i) : v(i) {} QVariant(double d) : v(d) {} QVariant(const QString& s) : v(s) {} QVariant(const QStringList& l) : v(l) {} QVariant(const QVariantList& l) : v(std::make_shared<QVariantList>(l)) {} QVariant(const QVariantMap& m) : v(std::make_shared<QVariantMap>(m)) {}
    QString toString() const { auto* p = std::get_if<QString>(&v); return p ? *p : QString(); } double toDouble() const { if (auto* p = std::get_if<double>(&v)) return *p; auto* i = std::get_if<int>(&v); return i ? *i : 0; }
    QStringList toStringList() const { auto* p = std::get_if<QStringList>(&v); return p ? *p : QStringList(); } QVariantList toList() const { auto* p = std::get_if<std::shared_ptr<QVariantList>>(&v); return p ? **p : QVariantList(); } QVariantMap toMap() const { auto* p = std::get_if<std::shared_ptr<QVariantMap>>(&v); return p ? **p : QVariantMap(); }
    bool operator==(const QVariant& o) const { if (v.index() != o.v.index()) return false; if (v.index() == 5) return toList() == o.toList(); if (v.index() == 6) return toMap() == o.toMap(); return v == o.v; } bool operator!=(const QVariant& o) const { return !(*this == o); } };
// --- event loop of the thread that runs main()
struct Loop { std::mutex m; std::condition_variable cv; std::deque<std::function<void()>> q; std::thread::id id = std::this_thread::get_id(); static Loop& get() { static Loop l; return l; }
    void post(std::function<void()> f) { { std::scoped_lock l(m); q.push_back(std::move(f)); } cv.notify_all(); }
    bool run(std::function<bool()> until, int ms) { auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms); while (!until()) { std::function<void()> f; { std::unique_lock l(m); if (!cv.wait_until(l, end, [&] { return !q.empty(); })) return false; f = std::move(q.front()); q.pop_front(); } f(); } return true; } };
#define Q_OBJECT
#define Q_GADGET
#define Q_ENUM(x)
#define Q_INTERFACES(x)
#define Q_PROPERTY(...)
#define Q_INVOKABLE
#define Q_DECLARE_METATYPE(...)
#define signals public
#define emit
struct QObject {
    std::shared_ptr<std::atomic<bool>> alive = std::make_shared<std::atomic<bool>>(true); std::vector<QObject*> children; std::map<std::string, std::vector<std::function<void(void*)>>> slots_; std::mutex sm;
    explicit QObject(QObject* parent = nullptr) { if (parent) parent->children.push_back(this); } virtual ~QObject() { *alive = false; for (auto* c : children) delete c; }
    template <class M> static std::string id(M m) { std::string s((char*) &m, sizeof m); return s; }
    template <class S, class... A> static void hook(S* s, void (S::*sig)(A...), QObject* ctx, std::function<void(A...)> f) {
        std::scoped_lock l(s->sm); auto alive = ctx->alive;
        s->slots_[id(sig)].push_back([f, alive](void* p) { auto args = *static_cast<std::tuple<std::decay_t<A>...>*>(p); auto call = [=] { if (*alive) std::apply(f, args); }; if (std::this_thread::get_id() == Loop::get().id) call(); else Loop::get().post(call); }); } // AutoConnection
    template <class S, class S2, class... A, class C, class R, class... B> static void connect(S* s, void (S2::*sig)(A...), C* c, R (C::*slot)(B...)) { hook(static_cast<S2*>(s), sig, c, std::function<void(A...)>([c, slot](A... a) { if constexpr (sizeof...(B) == 0) (c->*slot)(); else (c->*slot)(a...); })); }
    template <class S, class S2, class F> static void connect(S* s, void (S2::*sig)(), QObject* ctx, F f) { hook(static_cast<S2*>(s), sig, ctx, std::function<void()>(f)); }
    template <class S, class... A, class... B> static void activate(S* s, void (S::*sig)(A...), B... a) { std::tuple<std::decay_t<A>...> t(a...); std::vector<std::function<void(void*)>> v; { std::scoped_lock l(s->sm); v = s->slots_[id(sig)]; } for (auto& f : v) f(&t); }
};
struct QCoreApplication : QObject { static QCoreApplication*& self() { static QCoreApplication* a; return a; } QCoreApplication(int&, char**) { self() = this; } static QCoreApplication* instance() { return self(); } };
struct QTimer : QObject { using QObject::QObject; bool pending = false; void setSingleShot(bool) {} void setInterval(int) {} void timeout() { activate(this, &QTimer::timeout); }
    void start() { if (pending) return; pending = true; auto a = alive; Loop::get().post([this, a] { if (*a) { pending = false; timeout(); } }); }
    template <class F> static void singleShot(int, QObject* c, F f) { auto a = c->alive; Loop::get().post([a, f] { if (*a) f(); }); } };
struct QDateTime { qint64 t = 0; static QDateTime fromString(const QString& s, Qt::DateFormat) { std::tm m{}; int ms = 0; const char* e = strptime(s.s.c_str(), "%Y-%m-%dT%H:%M:%S", &m); if (!e) return {}; if (*e == '.') ms = atoi(e + 1); return {timegm(&m) * 1000LL + ms}; } qint64 toMSecsSinceEpoch() const { return t; } };
struct QModelIndex { int r = -1; bool isValid() const { return r >= 0; } int row() const { return r; } };
// Keeps a copy of the rows, like a view does, and checks that every change is announced correctly
struct QAbstractListModel : QObject { using QObject::QObject; int seen = 0, op = 0, first = 0, last = 0; std::vector<int> changed; int resets = 0;
    virtual int rowCount(const QModelIndex& = {}) const = 0; virtual QVariant data(const QModelIndex&, int) const = 0; virtual QHash<int, QByteArray> roleNames() const { return {}; } QModelIndex index(int r) const { return {r}; }
    void beginResetModel() { assert(!op); op = 3; } void endResetModel() { assert(op == 3); op = 0; seen = rowCount(); ++resets; }
    void beginInsertRows(QModelIndex, int a, int b) { assert(!op && a <= seen && rowCount() == seen); op = 1; first = a; last = b; } void endInsertRows() { assert(op == 1); op = 0; seen += last - first + 1; assert(seen == rowCount()); }
    void beginRemoveRows(QModelIndex, int a, int b) { assert(!op && b < seen && rowCount() == seen); op = 2; first = a; last = b; } void endRemoveRows() { assert(op == 2); op = 0; seen -= last - first + 1; assert(seen == rowCount()); }
    void dataChanged(QModelIndex a, QModelIndex, std::vector<int>) { changed.push_back(a.r); } };
struct QQmlParserStatus { virtual ~QQmlParserStatus() {} virtual void classBegin() = 0; virtual void componentComplete() = 0; };
