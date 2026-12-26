// Test stand-in for the protoc output: the same messages and the real proto3 wire format, without libprotobuf
#pragma once
#include <cstdint>
#include <cstring>
#include <map>
#include <string>
#include <variant>
#include <vector>
namespace neroshop {
namespace wire {
inline void varint(std::string& o, uint64_t v) { while (v > 127) { o += char(v | 128); v >>= 7; } o += char(v); }
inline void bytes(std::string& o, int f, const std::string& s) { varint(o, f << 3 | 2); varint(o, s.size()); o += s; }
inline void str(std::string& o, int f, const std::string& s) { if (!s.empty()) bytes(o, f, s); }
inline void num(std::string& o, int f, int64_t v) { if (v) { varint(o, f << 3); varint(o, v); } }
struct Reader {
    const char *p, *e; int field = 0; bool ok = true; uint64_t n = 0; std::string s;
    explicit Reader(const std::string& in) : p(in.data()), e(p + in.size()) {}
    uint64_t v() { uint64_t r = 0; for (int i = 0; i < 64; i += 7) { if (p >= e) { ok = false; return 0; } uint8_t b = *p++; r |= uint64_t(b & 127) << i; if (b < 128) return r; } ok = false; return 0; }
    bool next() {
        if (!ok || p >= e) return false;
        uint64_t t = v(); field = t >> 3; if (!field) ok = false;
        if (ok && (t & 7) == 0) n = v();
        else if (ok && (t & 7) == 2) { uint64_t l = v(); if (!ok || l > uint64_t(e - p)) return ok = false; s.assign(p, l); p += l; }
        else ok = false;
        return ok;
    }
};
using Map = std::map<std::string, std::string>;
inline void map(std::string& o, int f, const Map& m) { for (auto& [k, v] : m) { std::string x; str(x, 1, k); str(x, 2, v); bytes(o, f, x); } }
inline bool entry(const std::string& in, Map& m) { Reader r(in); std::string k, v; while (r.next()) (r.field == 1 ? k : v) = r.s; if (r.ok) m[k] = v; return r.ok; }
}
#define FIELD(T, name) T name##_{}; const T& name() const { return name##_; } template <class V> void set_##name(V&& v) { name##_ = T(std::forward<V>(v)); }
struct Query {
    FIELD(std::string, version) FIELD(std::string, query) FIELD(std::string, tid) wire::Map args_;
    const wire::Map& args() const { return args_; } wire::Map* mutable_args() { return &args_; }
    std::string out() const { std::string o; wire::str(o, 1, version_); wire::str(o, 2, query_); wire::map(o, 3, args_); wire::str(o, 4, tid_); return o; }
    bool in(const std::string& i) { wire::Reader r(i); while (r.next()) { if (r.field == 1) version_ = r.s; if (r.field == 2) query_ = r.s; if (r.field == 3 && !wire::entry(r.s, args_)) return false; if (r.field == 4) tid_ = r.s; } return r.ok; }
    std::string DebugString() const { return query_; }
};
struct NodeInfo {
    FIELD(std::string, address) FIELD(uint32_t, port) FIELD(std::string, id) FIELD(int32_t, status) FIELD(int32_t, distance)
    std::string out() const { std::string o; wire::str(o, 1, address_); wire::num(o, 2, port_); wire::str(o, 3, id_); wire::num(o, 4, status_); wire::num(o, 5, distance_); return o; }
    bool in(const std::string& i) { wire::Reader r(i); while (r.next()) { if (r.field == 1) address_ = r.s; if (r.field == 2) port_ = r.n; if (r.field == 3) id_ = r.s; if (r.field == 4) status_ = r.n; if (r.field == 5) distance_ = r.n; } return r.ok; }
};
struct ResponsePayload {
    wire::Map data_; std::vector<NodeInfo> nodes_;
    const wire::Map& data() const { return data_; } wire::Map* mutable_data() { return &data_; }
    const std::vector<NodeInfo>& nodes() const { return nodes_; } NodeInfo* add_nodes() { nodes_.emplace_back(); return &nodes_.back(); }
    std::string out() const { std::string o; wire::map(o, 1, data_); for (auto& n : nodes_) wire::bytes(o, 2, n.out()); return o; }
    bool in(const std::string& i) { wire::Reader r(i); while (r.next()) { if (r.field == 1 && !wire::entry(r.s, data_)) return false; if (r.field == 2) { nodes_.emplace_back(); if (!nodes_.back().in(r.s)) return false; } } return r.ok; }
};
struct Response {
    FIELD(std::string, version) FIELD(std::string, tid) ResponsePayload response_;
    const ResponsePayload& response() const { return response_; } ResponsePayload* mutable_response() { return &response_; }
    std::string out() const { std::string o; wire::str(o, 1, version_); wire::bytes(o, 2, response_.out()); wire::str(o, 3, tid_); return o; }
    bool in(const std::string& i) { wire::Reader r(i); while (r.next()) { if (r.field == 1) version_ = r.s; if (r.field == 2 && !response_.in(r.s)) return false; if (r.field == 3) tid_ = r.s; } return r.ok; }
    std::string DebugString() const { return "response"; }
};
struct Error {
    FIELD(int32_t, code) FIELD(std::string, message) FIELD(std::string, data) FIELD(std::string, tid)
    std::string out() const { std::string o; wire::num(o, 1, code_); wire::str(o, 2, message_); wire::str(o, 3, data_); wire::str(o, 4, tid_); return o; }
    bool in(const std::string& i) { wire::Reader r(i); while (r.next()) { if (r.field == 1) code_ = r.n; if (r.field == 2) message_ = r.s; if (r.field == 3) data_ = r.s; if (r.field == 4) tid_ = r.s; } return r.ok; }
    std::string DebugString() const { return message_; }
};
struct DhtMessage {
    std::variant<std::monostate, Query, Response, Error> m; // oneof: setting one clears the others
    template <class T> T* mut() { if (!std::holds_alternative<T>(m)) m = T(); return &std::get<T>(m); }
    template <class T> const T& get() const { static const T none; return std::holds_alternative<T>(m) ? std::get<T>(m) : none; }
    bool has_query() const { return m.index() == 1; } bool has_response() const { return m.index() == 2; } bool has_error() const { return m.index() == 3; }
    const Query& query() const { return get<Query>(); } const Response& response() const { return get<Response>(); } const Error& error() const { return get<Error>(); }
    Query* mutable_query() { return mut<Query>(); } Response* mutable_response() { return mut<Response>(); } Error* mutable_error() { return mut<Error>(); }
    std::string out() const { std::string o; if (has_query()) wire::bytes(o, 1, query().out()); if (has_response()) wire::bytes(o, 2, response().out()); if (has_error()) wire::bytes(o, 3, error().out()); return o; }
    size_t ByteSizeLong() const { return out().size(); }
    bool SerializeToArray(void* p, int n) const { std::string o = out(); if (int(o.size()) > n) return false; memcpy(p, o.data(), o.size()); return true; }
    bool ParseFromArray(const void* p, int n) { m = {}; std::string i((const char*)p, n); wire::Reader r(i); while (r.next()) { bool ok = r.field == 1 ? mutable_query()->in(r.s) : r.field == 2 ? mutable_response()->in(r.s) : r.field == 3 ? mutable_error()->in(r.s) : true; if (!ok) return false; } return r.ok; }
};
#undef FIELD
}
