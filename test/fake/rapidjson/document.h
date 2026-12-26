#pragma once
// Fake rapidjson: a flat object of strings and ints, enough for the fee and hash lookup.
#include <map>
#include <string>
namespace rapidjson {
struct Allocator {};
struct Value {
    std::map<std::string, std::string> strings; std::map<std::string, int> ints;
    template <class W> void Accept(W&) const;
};
inline Value& last() { static thread_local Value v; return v; }
struct StringBuffer { const char* GetString() const { return ""; } };
template <class B> struct Writer { Writer(B&) {} };
template <class W> void Value::Accept(W&) const { last() = *this; }
struct Member { bool isInt; int i; std::string s; bool IsInt() const { return isInt; } bool IsString() const { return !isInt; } int GetInt() const { return i; } const char* GetString() const { return s.c_str(); } };
struct Document {
    Value value; Allocator a;
    void SetObject() {} Allocator& GetAllocator() { return a; }
    void Parse(const char*) { value = last(); }
    bool HasMember(const char* k) const { return value.ints.count(k) || value.strings.count(k); }
    Member operator[](const char* k) const { auto i = value.ints.find(k); if (i != value.ints.end()) return {true, i->second, ""}; return {false, 0, value.strings.at(k)}; }
};
}
