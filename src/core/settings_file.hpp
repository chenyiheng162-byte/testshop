#pragma once

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <nlohmann/json.hpp>
#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif

namespace neroshop::settings_file {
namespace fs = std::filesystem;

inline nlohmann::json expiration_defaults() {
    nlohmann::json expiration;
    expiration["listing"] = "Never"; // can be modified
    expiration["product_rating"] = "Never";
    expiration["seller_rating"] = "Never";
    expiration["order"] = "2 years"; // until order is completed or fails
    expiration["message"] = "30 days"; // can be modified
    return expiration;
}

inline std::string defaults() {
    nlohmann::json settings_json;
    settings_json["preferred_currency"] = "USD";
    settings_json["price_source"] = "Automatic";
    settings_json["dark_theme"] = true;
    settings_json["theme"] = "PurpleDust";
    settings_json["language"] = "English";
    settings_json["hide_homepage_button"] = false;
    settings_json["hide_price_display"] = false;
    settings_json["hide_wallet_sync_bar_on_full"] = true;
    settings_json["wallet_directory"] = ""; // leave blank to use default
    settings_json["last_opened_wallet"] = "";
    settings_json["remember_wallet"] = false;
    settings_json["catalog"]["price_display"] = "All prices";
    settings_json["catalog"]["hide_product_details"] = false;
    settings_json["catalog"]["catalog_view"] = "Grid view";
    settings_json["catalog"]["grid_details_align_center"] = false;
    settings_json["catalog"]["hide_illegal_products"] = true;

    settings_json["monero"]["daemon"]["confirm_external_bind"] = false;
    settings_json["monero"]["daemon"]["restricted_rpc"] = true;
    settings_json["monero"]["daemon"]["data_dir"] = ""; // leave blank to use default
    settings_json["monero"]["daemon"]["auto_sync"] = true;
    settings_json["monero"]["daemon"]["node_type"] = 0;
    settings_json["monero"]["daemon"]["executable"] = "";
    settings_json["monero"]["daemon"]["last_selected_node"] = "";
    settings_json["monero"]["wallet"]["balance_display"] = "All balances";
    settings_json["monero"]["wallet"]["balance_amount_precision"] = 12;
    settings_json["monero"]["wallet"]["show_currency_sign"] = false;
    settings_json["monero"]["wallet"]["block_explorer"] = "xmrchain.net";
    settings_json["monero"]["wallet"]["seed_language"] = "English";

    settings_json["data_expiration"] = expiration_defaults();
    return settings_json.dump(4);
}

// Keep the original until all bytes have reached a file in the same directory.
inline bool replace(const fs::path& path, const std::string& bytes) {
    std::error_code error;
#ifdef _WIN32
    const auto base = path.wstring() + L".tmp";
    auto temp = base;
    FILE* out;
    for (unsigned i = 1; !(out = _wfopen(temp.c_str(), L"wbx")); ++i) {
        if (errno != EEXIST) return false;
        temp = base + std::to_wstring(i);
    }
#else
    auto temp = path.string() + ".XXXXXX";
    int fd = mkstemp(temp.data());
    if (fd == -1) return false;
    FILE* out = fdopen(fd, "wb");
    if (!out) {
        close(fd);
        fs::remove(temp, error);
        return false;
    }
#endif
    bool ok = std::fwrite(bytes.data(), 1, bytes.size(), out) == bytes.size()
              && std::fflush(out) == 0;
#ifdef _WIN32
    if (ok) ok = _commit(_fileno(out)) == 0;
#else
    if (ok) ok = fsync(fd) == 0;
#endif
    if (std::fclose(out) != 0) ok = false;
    if (ok) fs::rename(temp, path, error);
    if (ok && !error) return true;
    fs::remove(temp, error);
    return false;
}

inline bool create(const fs::path& path) {
    std::error_code error;
    if (fs::exists(path, error) || error) return false;
    fs::create_directories(path.parent_path(), error);
    return !error && replace(path, defaults());
}

// Distinguish a read error from a successfully read but malformed document.
inline bool read(const fs::path& path, nlohmann::json& object) {
    std::ifstream input(path, std::ios::binary);
    if (!input) return false;
    std::string bytes;
    char buffer[4096];
    while (input.read(buffer, sizeof buffer)) bytes.append(buffer, sizeof buffer);
    if (!input.eof() || input.bad()) return false;
    bytes.append(buffer, input.gcount());
    object = nlohmann::json::parse(bytes, nullptr, false);
    return true;
}

inline std::string load(const fs::path& path, std::string& warning) {
    warning.clear();
    nlohmann::json object;
    if (!read(path, object)) {
        warning = "Could not read settings.json. Using defaults.";
        return defaults();
    }
    if (object.is_object()) {
        // Older files can omit expiration settings. Fill gaps without saving the form.
        auto& expiration = object["data_expiration"];
        if (expiration.is_null() || expiration.is_object()) {
            const auto defaults = expiration_defaults();
            for (const auto& [key, value] : defaults.items()) expiration.emplace(key, value);
        }
        return object.dump(4);
    }

    const auto base = path.u8string() + ".bak";
    auto backup = fs::u8path(base);
    std::error_code error;
    for (unsigned i = 1; !fs::copy_file(path, backup, error); ++i) {
        if (error != std::errc::file_exists) {
            warning = "Could not back up settings.json. The original was left in place. Using defaults.";
            return defaults();
        }
        backup = fs::u8path(base + "." + std::to_string(i));
    }
    warning = "Invalid settings.json. Using defaults. Backup: " + backup.u8string();
    auto contents = defaults();
    if (!replace(path, contents)) warning += " Could not write the defaults.";
    return contents;
}

// The form only supplies the fields it owns, including inside nested groups.
inline void merge_settings(nlohmann::json& saved, const nlohmann::json& changes) {
    for (const auto& [key, value] : changes.items()) {
        auto& current = saved[key];
        if (current.is_object() && value.is_object()) merge_settings(current, value);
        else current = value;
    }
}

inline bool save(const fs::path& path, const std::string& contents) {
    const auto object = nlohmann::json::parse(contents, nullptr, false);
    if (!object.is_object()) return false;
    // A failed read or backup at startup must not let the next edit erase the file.
    auto previous = nlohmann::json::object();
    std::error_code error;
    if (fs::exists(path, error) && (!read(path, previous) || !previous.is_object())) return false;
    if (error) return false;
    merge_settings(previous, object);
    return replace(path, previous.dump(4));
}

}
