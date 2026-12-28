#pragma once

#ifndef PROTOBUF_HPP_NEROSHOP
#define PROTOBUF_HPP_NEROSHOP

#include <cstdint>
#include <cstring>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#if defined(__APPLE__)
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace neroshop {

class Node;

namespace proto_wire {
inline void put_u32(std::vector<uint8_t>& out, uint32_t v) {
    for (int i = 0; i < 4; ++i) out.push_back(static_cast<uint8_t>((v >> (i * 8)) & 0xFF));
}
inline bool get_u32(const uint8_t* p, size_t n, size_t& off, uint32_t& v) {
    if (off + 4 > n) return false;
    v = 0;
    for (int i = 0; i < 4; ++i) v |= static_cast<uint32_t>(p[off++]) << (i * 8);
    return true;
}
inline void put_str(std::vector<uint8_t>& out, const std::string& s) {
    put_u32(out, static_cast<uint32_t>(s.size()));
    out.insert(out.end(), s.begin(), s.end());
}
inline bool get_str(const uint8_t* p, size_t n, size_t& off, std::string& s) {
    uint32_t len = 0;
    if (!get_u32(p, n, off, len) || off + len > n) return false;
    s.assign(reinterpret_cast<const char*>(p + off), len);
    off += len;
    return true;
}
} // namespace proto_wire

class NodeInfo {
public:
    const std::string& address() const { return address_; }
    void set_address(const std::string& v) { address_ = v; }
    uint32_t port() const { return port_; }
    void set_port(uint32_t v) { port_ = v; }
    const std::string& id() const { return id_; }
    void set_id(const std::string& v) { id_ = v; }
    int32_t status() const { return status_; }
    void set_status(int32_t v) { status_ = v; }
    int32_t distance() const { return distance_; }
    void set_distance(int32_t v) { distance_ = v; }

private:
    std::string address_;
    uint32_t port_ = 0;
    std::string id_;
    int32_t status_ = 0;
    int32_t distance_ = 0;
};

class ResponsePayload {
public:
    const std::map<std::string, std::string>& data() const { return data_; }
    std::map<std::string, std::string>* mutable_data() { return &data_; }
    const std::vector<NodeInfo>& nodes() const { return nodes_; }
    NodeInfo* add_nodes() { nodes_.emplace_back(); return &nodes_.back(); }

private:
    std::map<std::string, std::string> data_;
    std::vector<NodeInfo> nodes_;
};

class Query {
public:
    const std::string& version() const { return version_; }
    void set_version(const std::string& v) { version_ = v; }
    const std::string& query() const { return query_; }
    void set_query(const std::string& v) { query_ = v; }
    const std::map<std::string, std::string>& args() const { return args_; }
    std::map<std::string, std::string>* mutable_args() { return &args_; }
    const std::string& tid() const { return tid_; }
    void set_tid(const std::string& v) { tid_ = v; }
    std::string DebugString() const { return "query: " + query_; }

private:
    std::string version_;
    std::string query_;
    std::map<std::string, std::string> args_;
    std::string tid_;
};

class Response {
public:
    const std::string& version() const { return version_; }
    void set_version(const std::string& v) { version_ = v; }
    const ResponsePayload& response() const { return payload_; }
    ResponsePayload* mutable_response() { return &payload_; }
    const std::string& tid() const { return tid_; }
    void set_tid(const std::string& v) { tid_ = v; }
    std::string DebugString() const { return "response(tid=" + tid_ + ")"; }

private:
    std::string version_;
    ResponsePayload payload_;
    std::string tid_;
};

class Error {
public:
    int32_t code() const { return code_; }
    void set_code(int32_t v) { code_ = v; }
    const std::string& message() const { return message_; }
    void set_message(const std::string& v) { message_ = v; }
    const std::string& data() const { return data_; }
    void set_data(const std::string& v) { data_ = v; }
    std::string DebugString() const {
        return "code: " + std::to_string(code_) + " message: \"" + message_ + "\"";
    }

private:
    int32_t code_ = 0;
    std::string message_;
    std::string data_;
};

// Faithfully implements Protobuf oneof semantics: switching the active member clears the others.
class DhtMessage {
public:
    enum class Which : uint8_t { None = 0, Query = 1, Response = 2, Error = 3 };

    bool has_query() const { return which_ == Which::Query; }
    bool has_response() const { return which_ == Which::Response; }
    bool has_error() const { return which_ == Which::Error; }

    const Query& query() const { return query_; }
    Query* mutable_query() {
        if (which_ != Which::Query) { query_ = Query{}; response_ = Response{}; error_ = Error{}; which_ = Which::Query; }
        return &query_;
    }

    const Response& response() const { return response_; }
    Response* mutable_response() {
        if (which_ != Which::Response) { query_ = Query{}; response_ = Response{}; error_ = Error{}; which_ = Which::Response; }
        return &response_;
    }

    const Error& error() const { return error_; }
    Error* mutable_error() {
        if (which_ != Which::Error) { query_ = Query{}; response_ = Response{}; error_ = Error{}; which_ = Which::Error; }
        return &error_;
    }

    std::vector<uint8_t> encode() const {
        std::vector<uint8_t> out;
        out.push_back(static_cast<uint8_t>(which_));
        if (which_ == Which::Query) {
            proto_wire::put_str(out, query_.version());
            proto_wire::put_str(out, query_.query());
            proto_wire::put_str(out, query_.tid());
            proto_wire::put_u32(out, static_cast<uint32_t>(query_.args().size()));
            for (const auto& [k, v] : query_.args()) {
                proto_wire::put_str(out, k);
                proto_wire::put_str(out, v);
            }
        } else if (which_ == Which::Response) {
            proto_wire::put_str(out, response_.version());
            proto_wire::put_str(out, response_.tid());
            proto_wire::put_u32(out, static_cast<uint32_t>(response_.response().data().size()));
            for (const auto& [k, v] : response_.response().data()) {
                proto_wire::put_str(out, k);
                proto_wire::put_str(out, v);
            }
            proto_wire::put_u32(out, static_cast<uint32_t>(response_.response().nodes().size()));
            for (const auto& n : response_.response().nodes()) {
                proto_wire::put_str(out, n.address());
                proto_wire::put_u32(out, n.port());
                proto_wire::put_str(out, n.id());
                proto_wire::put_u32(out, static_cast<uint32_t>(n.status()));
                proto_wire::put_u32(out, static_cast<uint32_t>(n.distance()));
            }
        } else if (which_ == Which::Error) {
            proto_wire::put_u32(out, static_cast<uint32_t>(error_.code()));
            proto_wire::put_str(out, error_.message());
            proto_wire::put_str(out, error_.data());
        }
        return out;
    }

    size_t ByteSizeLong() const { return encode().size(); }

    bool SerializeToArray(void* data, int size) const {
        auto bytes = encode();
        if (static_cast<size_t>(size) < bytes.size()) return false;
        if (!bytes.empty()) std::memcpy(data, bytes.data(), bytes.size());
        return true;
    }

    bool ParseFromArray(const void* data, int size) {
        if (!data || size <= 0) return false;
        const auto* p = static_cast<const uint8_t*>(data);
        size_t n = static_cast<size_t>(size);
        size_t off = 0;
        uint8_t tag = p[off++];
        *this = DhtMessage{};
        if (tag == static_cast<uint8_t>(Which::None)) return true;
        if (tag == static_cast<uint8_t>(Which::Query)) {
            auto* q = mutable_query();
            std::string v, m, t;
            uint32_t cnt = 0;
            if (!proto_wire::get_str(p, n, off, v) || !proto_wire::get_str(p, n, off, m) ||
                !proto_wire::get_str(p, n, off, t) || !proto_wire::get_u32(p, n, off, cnt)) return false;
            q->set_version(v); q->set_query(m); q->set_tid(t);
            for (uint32_t i = 0; i < cnt; ++i) {
                std::string k, val;
                if (!proto_wire::get_str(p, n, off, k) || !proto_wire::get_str(p, n, off, val)) return false;
                (*q->mutable_args())[k] = val;
            }
            return off == n;
        }
        if (tag == static_cast<uint8_t>(Which::Response)) {
            auto* r = mutable_response();
            std::string v, t;
            uint32_t cnt = 0;
            if (!proto_wire::get_str(p, n, off, v) || !proto_wire::get_str(p, n, off, t) ||
                !proto_wire::get_u32(p, n, off, cnt)) return false;
            r->set_version(v); r->set_tid(t);
            for (uint32_t i = 0; i < cnt; ++i) {
                std::string k, val;
                if (!proto_wire::get_str(p, n, off, k) || !proto_wire::get_str(p, n, off, val)) return false;
                (*r->mutable_response()->mutable_data())[k] = val;
            }
            uint32_t ncnt = 0;
            if (!proto_wire::get_u32(p, n, off, ncnt)) return false;
            for (uint32_t i = 0; i < ncnt; ++i) {
                auto* ni = r->mutable_response()->add_nodes();
                std::string addr, id;
                uint32_t port = 0, st = 0, dist = 0;
                if (!proto_wire::get_str(p, n, off, addr) || !proto_wire::get_u32(p, n, off, port) ||
                    !proto_wire::get_str(p, n, off, id) || !proto_wire::get_u32(p, n, off, st) ||
                    !proto_wire::get_u32(p, n, off, dist)) return false;
                ni->set_address(addr); ni->set_port(port); ni->set_id(id);
                ni->set_status(static_cast<int32_t>(st)); ni->set_distance(static_cast<int32_t>(dist));
            }
            return off == n;
        }
        if (tag == static_cast<uint8_t>(Which::Error)) {
            auto* e = mutable_error();
            uint32_t code = 0;
            std::string msg, dat;
            if (!proto_wire::get_u32(p, n, off, code) || !proto_wire::get_str(p, n, off, msg) ||
                !proto_wire::get_str(p, n, off, dat)) return false;
            e->set_code(static_cast<int32_t>(code)); e->set_message(msg); e->set_data(dat);
            return off == n;
        }
        return false;
    }

private:
    Which which_ = Which::None;
    Query query_;
    Response response_;
    Error error_;
};

namespace rpc {
    std::vector<uint8_t> protobuf_process(const std::vector<uint8_t>& request, Node& node, bool ipc_mode = false);
}

} // namespace neroshop

#endif // PROTOBUF_HPP_NEROSHOP
