#pragma once

#include <filesystem>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace neroshop {

class PluginManager {
public:
    explicit PluginManager(const std::filesystem::path& directory);
    ~PluginManager();
    bool empty() const { return plugins.empty(); }

    std::string formatToast(const std::string& hook, const std::vector<std::string>& args, std::string text);

private:
    struct Plugin;
    std::vector<std::unique_ptr<Plugin>> plugins;
    std::mutex mutex;
};

} // namespace neroshop
