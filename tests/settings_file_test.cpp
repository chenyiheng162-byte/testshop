// Run from the repository root. Only the temporary directory holds settings.
// c++ -std=c++17 -Iexternal/json/single_include tests/settings_file_test.cpp -o settings_file_test
#include "../src/core/settings_file.hpp"

#include <csignal>
#include <cstdlib>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
#include <fstream>
#include <iostream>

namespace fs = std::filesystem;
namespace files = neroshop::settings_file;
using nlohmann::json;

static std::string read_file(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), {}};
}

int main() {
    auto pattern = (fs::temp_directory_path() / "settings-XXXXXX").string();
    if (!mkdtemp(pattern.data())) return 1;
    fs::path dir = pattern;
    const auto path = dir / "new" / "settings.json";
    int failures = 0;
    auto check = [&](bool ok, const char* name) {
        if (!ok) ++failures;
        std::cout << (ok ? "ok    " : "FAIL  ") << name << "\n";
    };
    std::string warning;
    check(files::create(path), "first run");
    const auto defaults = json::parse(read_file(path));
    check(defaults.at("data_expiration").at("order") == "2 years", "default order expiration");
    check(defaults.at("data_expiration").at("listing") == "Never"
          && defaults.at("data_expiration").at("message") == "30 days", "default listing and message expiration");
    const std::string old = R"({"preferred_currency":"EUR","custom":"café"})";
    for (const std::string input : {"{}", R"({"data_expiration":{"listing":"2 months","extra":7}})"}) {
        std::ofstream(path) << input;
        auto settings = json::parse(files::load(path, warning));
        auto expiration = defaults.at("data_expiration");
        if (input != "{}") expiration.update(json::parse(input).at("data_expiration"));
        check(settings["data_expiration"] == expiration, "use saved or default expiration");
        check(warning.empty() && read_file(path) == input, "do not rewrite partial settings");
    }

    auto form = defaults;
    form["theme"] = "DefaultLight";
    form["monero"]["daemon"]["last_selected_node"] = "saved.example";
    auto before = form;
    before["saved_marker"] = 42;
    before["monero"]["daemon"]["extra"] = {1, "two", nullptr};
    before["catalog"]["extra"] = false;
    std::ofstream(path) << before.dump();
    const auto original = dir / "original";
    fs::create_hard_link(path, original);
    check(!files::create(path) && json::parse(files::load(path, warning)) == before
          && warning.empty() && fs::equivalent(path, original) && read_file(path) == before.dump(),
          "opening saved settings does not rewrite or replace the file");

    form["monero"]["daemon"]["last_selected_node"] = "new.example";
    auto after = before;
    after["monero"]["daemon"]["last_selected_node"] = "new.example";
    check(files::save(path, form.dump()) && json::parse(read_file(path)) == after,
          "changing one node preserves saved_marker and nested extensions");

    std::ofstream(path) << old;
    auto expected = json::parse(old);
    expected["data_expiration"] = defaults.at("data_expiration");
    check(!files::create(path) && json::parse(files::load(path, warning)) == expected
          && warning.empty() && read_file(path) == old, "keep existing settings");
    const auto previous = dir / "previous";
    fs::create_hard_link(path, previous);
    files::save(path, R"({"language":"English"})");
    check(read_file(previous) == old && json::parse(read_file(path)).at("language") == "English",
          "replace the file without truncating its previous contents");
    auto saved = read_file(path);
    auto edited = json::parse(old);
    edited["language"] = "English";
    check(json::parse(saved) == edited, "a partial save keeps unrelated preferences");
    files::save(path, "{");
    check(read_file(path) == saved, "refuse incomplete new settings");
    // Limit only the child so a real write fails partway through.
    const pid_t child = fork();
    if (child == 0) {
        std::signal(SIGXFSZ, SIG_IGN);
        const rlimit limit{64, 64};
        if (setrlimit(RLIMIT_FSIZE, &limit) != 0) _exit(2);
        _exit(files::save(path, defaults.dump()) ? 1 : 0);
    }
    int status;
    check(child > 0 && waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0
          && read_file(path) == saved, "keep the previous file after a short write");
    auto backup = path.string() + ".bak";
    std::ofstream(backup) << "previous backup";
    int index = 0;
    for (const std::string broken : {"{\r\n", "", "[]", "null"}) {
        std::ofstream(path, std::ios::binary) << broken;
        const auto copy = backup + "." + std::to_string(++index);
        try {
            auto restored = files::load(path, warning);
            check(json::parse(restored) == defaults && json::parse(read_file(path)) == defaults
                  && !warning.empty() && fs::exists(copy) && read_file(copy) == broken, "recover and warn");
            check(files::load(path, warning) == restored && warning.empty(), "next launch");
        } catch (const std::exception& e) {
            check(false, e.what());
        }
    }
    check(read_file(backup) == "previous backup", "keep earlier backups");
    // A name at the filesystem limit leaves no room for a backup suffix.
    const auto long_path = dir / std::string(255, 'x');
    std::ofstream(long_path) << "{";
    check(json::parse(files::load(long_path, warning)) == defaults && !warning.empty()
          && !files::save(long_path, old) && read_file(long_path) == "{", "protect the original after backup failure");
    auto blocked = dir / "blocked";
    fs::create_directory(blocked);
    check(!files::save(blocked, old) && fs::is_directory(blocked), "keep an unreadable target");
    check(!files::replace(blocked, old) && fs::is_directory(blocked), "failed rename");
    bool clean = true;
    for (const auto& entry : fs::directory_iterator(dir))
        if (entry.path().filename().string().find("blocked.") == 0) clean = false;
    check(clean, "no abandoned temporary file");
    const auto dialog = read_file("qml/components/SettingsDialog.qml");
    check(dialog.find("onActivated: settingsDialog.save()") != std::string::npos
          && dialog.find("onCurrentTextChanged: settingsDialog.save()") == std::string::npos, "programmatic combo changes must not save the form");
    fs::remove_all(dir);
    return failures ? 1 : 0;
}
