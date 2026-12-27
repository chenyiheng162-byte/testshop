// Run from the source root. CTest applies a timeout to the infinite-loop cases.
#include "../src/gui/plugin_manager.hpp"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <random>
#include <sstream>

namespace fs = std::filesystem;
using neroshop::PluginManager;

int main() {
    const auto temp = fs::temp_directory_path() / ("neroshop-" + std::to_string(std::random_device{}()));
    if (!fs::create_directory(temp)) return 1;
    const auto dir = temp / "plugins";
    int failures = 0;
    auto check = [&](bool ok, const char* name) {
        if (!ok) {
            std::cout << "FAIL: " << name << '\n';
            ++failures;
        }
    };
    auto received = [](PluginManager& plugins) {
        return plugins.formatToast("onOutputReceived", {"1.200000000000", "confirmed"}, "Received");
    };
    std::ostringstream log;
    auto* saved = std::cerr.rdbuf(log.rdbuf());
    PluginManager missing(dir);
    check(received(missing) == "Received" && !fs::exists(dir) && log.str().empty(), "missing directory");
    fs::create_directory(dir);
    std::ofstream(dir / "z.lua") << R"(
        function onOutputReceived(amount, status, text)
            if leaked or io or os or package or debug or require or loadfile then return "unexpected" end
            return table.concat({text, string.upper("xmr"), math.floor(2.5)}, " ")
        end
    )";
    std::ofstream(dir / "a.lua") << "leaked = true; function onOutputReceived(a, s, t) return t .. ' ' .. a end";
    std::ofstream(dir / "d.lua") << "function onOutputReceived() error('keep the earlier edit') end";
    std::ofstream(dir / "c.txt") << "function onOutputReceived() return 'wrong' end";
    PluginManager before(dir);
    check(received(before) == "Received 1.200000000000 XMR 2", "ordered, isolated plugins");
    check(log.str().find("d.lua:1: keep the earlier edit") != std::string::npos, "error between plugins");
    check(before.formatToast("onNewBlock", {"1"}, "").empty(), "missing callback");
    std::ofstream(dir / "a.lua") << "function onOutputReceived() return 'new' end";
    PluginManager after(dir);
    check(received(before) == "Received 1.200000000000 XMR 2" && received(after) == "new XMR 2", "restart");

    fs::remove_all(dir);
    fs::create_directory(dir);
    for (const char* source : {
        "function onOutputReceived(",
        "function onOutputReceived() return missing() end",
        "while true do end",
        "function onOutputReceived() while true do end end",
        "function onOutputReceived() return '' end",
        "function onOutputReceived() return '  ' end",
        "function onOutputReceived() return 42 end",
        "function onOutputReceived() return 'a\\0b' end",
        "function onOutputReceived() return string.char(255) end",
        "function onOutputReceived() return string.rep('x', 513) end",
        "function onOutputReceived() local s='a' for i=1,21 do s=s..s end return 'too much' end",
        "function onOutputReceived() return string.rep('', 100000) .. 'too many' end"
    }) {
        std::ofstream(dir / "broken.lua") << "-- plugin\n" << source;
        log.str("");
        PluginManager broken(dir);
        check(received(broken) == "Received" && log.str().find("broken.lua:2:") != std::string::npos, source);
    }
    std::ofstream(dir / "broken.lua") << "function onOutputReceived() return 'large' end" << std::string(65536, ' ');
    PluginManager oversized(dir);
    check(received(oversized) == "Received", "64 KiB file limit");

    std::ofstream(dir / "broken.lua") << R"(
        local block, progress, spent
        function onSyncProgress(h, start, stop, percent, msg, text)
            progress = h .. start .. stop .. percent .. msg .. text
        end
        function onNewBlock(height)
            if not block then block = height; while true do end end
            block = height
        end
        function onOutputSpent(amount) spent = block .. ':' .. amount; return 'ignored' end
        function onBalanceChanged(balance, unlocked, text) return text .. unlocked .. '/' .. balance .. ' ' .. progress .. ' ' .. spent end
        function onOutputReceived() return string.rep('x', 512) end
    )";
    PluginManager wallet(dir);
    check(wallet.formatToast("onSyncProgress", {"3", "1", "5", "0.5", "sync"}, "").empty(), "progress");
    check(wallet.formatToast("onNewBlock", {"6"}, "").empty(), "silent timeout");
    check(wallet.formatToast("onNewBlock", {"7"}, "").empty(), "silent block");
    check(wallet.formatToast("onOutputSpent", {"2"}, "").empty(), "state between callbacks");
    check(wallet.formatToast("onBalanceChanged", {"3", "2"}, "Balance ") == "Balance 2/3 3150.5sync 7:2", "balance");
    check(received(wallet) == std::string(512, 'x'), "512-byte message");
    std::cerr.rdbuf(saved);
    fs::remove_all(temp);

    PluginManager examples("examples/plugins");
    check(received(examples) == "Payment received: 1.200000000000 XMR", "payment example");
    check(examples.formatToast("onOutputReceived", {"2", "incoming"}, "Pending") == "Pending", "unconfirmed");
    return failures ? 1 : 0;
}
