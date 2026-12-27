#include "plugin_manager.hpp"

#include <lua.hpp>
#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string_view>

namespace neroshop {

struct PluginManager::Plugin {
    std::string name;
    size_t used = 0;
    int line = 1;
    std::chrono::steady_clock::time_point deadline;
    lua_State* state = lua_newstate(allocate, this);

    explicit Plugin(const std::string& file) : name("@" + file) {}
    ~Plugin() { if (state) lua_close(state); }

    static void* allocate(void* data, void* ptr, size_t oldSize, size_t size) {
        auto& used = static_cast<Plugin*>(data)->used;
        if (!ptr) oldSize = 0; // Lua passes a type tag for new objects.
        if (!size) {
            used -= oldSize;
            std::free(ptr);
            return nullptr;
        }
        if (size > 1024 * 1024 - (used - oldSize)) return nullptr;
        void* block = std::realloc(ptr, size);
        if (block) used = used - oldSize + size;
        return block;
    }

    static Plugin& fromState(lua_State* L) {
        void* data;
        lua_getallocf(L, &data);
        return *static_cast<Plugin*>(data);
    }

    static void checkTime(lua_State* L) {
        if (std::chrono::steady_clock::now() > fromState(L).deadline)
            luaL_error(L, "time limit exceeded");
    }

    static void check(lua_State* L, lua_Debug* info) {
        if (info->event == LUA_HOOKCOUNT) luaL_error(L, "instruction limit exceeded");
        fromState(L).line = info->currentline;
        checkTime(L);
    }

    static int load(lua_State* L) {
        // Expose a small subset of the base library in a fresh global table.
        luaopen_base(L);
        lua_newtable(L);
        for (auto key : {"assert", "error", "ipairs", "next", "pairs", "select", "tonumber", "tostring", "type"}) {
            lua_getfield(L, -2, key);
            lua_setfield(L, -2, key);
        }
        lua_rawseti(L, LUA_REGISTRYINDEX, LUA_RIDX_GLOBALS);
        luaL_requiref(L, LUA_STRLIBNAME, luaopen_string, 1);
        // Pattern matching and bulk table moves can run long between Lua instructions.
        for (auto key : {"find", "match", "gmatch", "gsub", "dump"}) {
            lua_pushnil(L);
            lua_setfield(L, -2, key);
        }
        // Even an empty string takes one native iteration per repetition.
        lua_getfield(L, -1, "rep");
        lua_pushcclosure(L, [](lua_State* L) {
            if (luaL_checkinteger(L, 2) > 65536) return luaL_error(L, "too many repetitions");
            lua_pushvalue(L, lua_upvalueindex(1));
            lua_insert(L, 1);
            lua_call(L, lua_gettop(L) - 1, 1);
            return 1;
        }, 1);
        lua_setfield(L, -2, "rep");
        luaL_requiref(L, LUA_TABLIBNAME, luaopen_table, 1);
        lua_pushnil(L);
        lua_setfield(L, -2, "move");
        luaL_requiref(L, LUA_MATHLIBNAME, luaopen_math, 1);
        luaL_requiref(L, LUA_UTF8LIBNAME, luaopen_utf8, 1);
        lua_getfield(L, -1, "len");
        lua_setfield(L, LUA_REGISTRYINDEX, "utf8.len");
        const auto& source = *static_cast<std::string*>(lua_touserdata(L, 1));
        const char* name = fromState(L).name.c_str();
        if (luaL_loadbufferx(L, source.data(), source.size(), name, "t") != LUA_OK)
            return lua_error(L);
        lua_call(L, 0, 0);
        checkTime(L);
        return 0;
    }

    struct Toast {
        const char* hook;
        const std::vector<std::string>& args;
        std::string& text;
    };

    static int invoke(lua_State* L) {
        auto& toast = *static_cast<Toast*>(lua_touserdata(L, 1));
        if (lua_getglobal(L, toast.hook) == LUA_TNIL) return 0;
        if (!lua_isfunction(L, -1)) return luaL_error(L, "expected a function for %s", toast.hook);
        for (const auto& arg : toast.args) lua_pushlstring(L, arg.data(), arg.size());
        lua_pushlstring(L, toast.text.data(), toast.text.size());
        lua_call(L, static_cast<int>(toast.args.size()) + 1, 1);
        checkTime(L);
        // Silent events let scripts update local state without creating a toast.
        if (toast.text.empty() || lua_isnil(L, -1)) return 0;
        if (lua_type(L, -1) != LUA_TSTRING) return luaL_error(L, "expected a string or nil");
        size_t size;
        const char* result = lua_tolstring(L, -1, &size);
        std::string_view text(result, size);
        if (size > 512 || text.find('\0') != text.npos || text.find_first_not_of(" \t\r\n\f\v") == text.npos)
            return luaL_error(L, "expected non-blank text up to 512 bytes");
        lua_getfield(L, LUA_REGISTRYINDEX, "utf8.len");
        lua_pushvalue(L, -2);
        lua_call(L, 1, 1);
        if (lua_isnil(L, -1)) return luaL_error(L, "invalid UTF-8");
        toast.text.assign(result, size);
        return 0;
    }

    // Keep argument allocation as well as script execution inside the protected call.
    bool run(lua_CFunction fn, void* argument) {
        const char* file = name.c_str() + 1; // Lua's @ prefix marks a filename.
        if (!state) {
            std::cerr << file << ":1: cannot create Lua state\n";
            return false;
        }
        line = 1;
        deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(25);
        lua_sethook(state, check, LUA_MASKCOUNT | LUA_MASKLINE, 50000);
        lua_pushcfunction(state, fn);
        lua_pushlightuserdata(state, argument);
        if (lua_pcall(state, 1, 0, 0) == LUA_OK) return true;
        const char* message = lua_type(state, -1) == LUA_TSTRING ? lua_tostring(state, -1) : "Lua error";
        if (std::string_view(message).find(std::string(file) + ":") != 0)
            std::cerr << file << ':' << line << ": ";
        std::cerr << message << '\n';
        lua_pop(state, 1);
        return false;
    }
};

PluginManager::PluginManager(const std::filesystem::path& directory) {
    namespace fs = std::filesystem;
    if (directory.empty()) return;
    std::error_code ec;
    std::vector<fs::path> files;
    for (fs::directory_iterator it(directory, ec), end; !ec && it != end; it.increment(ec)) {
        if (it->path().extension() == ".lua" && fs::is_regular_file(it->symlink_status(ec)))
            files.push_back(it->path());
    }
    if (ec && ec != std::errc::no_such_file_or_directory)
        std::cerr << directory << ": " << ec.message() << '\n';
    std::sort(files.begin(), files.end());
    for (const auto& file : files) {
        const auto bytes = file.filename().u8string();
        const std::string name(bytes.begin(), bytes.end());
        std::ifstream stream(file, std::ios::binary);
        std::string source(64 * 1024 + 1, '\0');
        stream.read(source.data(), source.size());
        if (!stream.eof() || stream.bad()) {
            std::cerr << name << ":1: unreadable or larger than 64 KiB\n";
            continue;
        }
        source.resize(stream.gcount());
        auto plugin = std::make_unique<Plugin>(name);
        if (plugin->run(Plugin::load, &source)) plugins.push_back(std::move(plugin));
    }
}

PluginManager::~PluginManager() = default;

std::string PluginManager::formatToast(const std::string& hook, const std::vector<std::string>& args, std::string text) {
    std::lock_guard<std::mutex> lock(mutex);
    Plugin::Toast toast{hook.c_str(), args, text};
    for (auto& plugin : plugins) plugin->run(Plugin::invoke, &toast);
    return text;
}

} // namespace neroshop
