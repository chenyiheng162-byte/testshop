// Tests only use a new directory under the working directory.
#include "core/crypto/rsa.hpp"
#include <cassert>
#include <filesystem>
#include <fstream>

int main() {
    using namespace neroshop::crypto;
    namespace fs = std::filesystem;
    const fs::path dir = "registration-fixture";
    if (!fs::create_directory(dir)) return 1;
    const auto pub = (dir / "sample.pub").string();
    const auto priv = (dir / "sample.key").string();
    bool generationFailed = true;
    const auto first = rsa_load_or_create_keys(pub, priv, &generationFailed);
    assert(!generationFailed);
    assert(!first.first.empty() && !first.second.empty());
    assert(rsa_load_or_create_keys(pub, priv) == first);

    // Never replace an existing key when the pair is incomplete or unreadable.
    fs::remove(pub);
    assert(rsa_load_or_create_keys(pub, priv).first.empty());
    assert(!fs::exists(pub));
    std::ofstream(pub) << "incomplete";
    assert(rsa_load_or_create_keys(pub, priv).first.empty());
    assert(fs::file_size(pub) == 10);
    fs::remove(priv);
    assert(rsa_load_or_create_keys(pub, priv).first.empty());
    assert(!fs::exists(priv));
    std::ofstream(priv) << "incomplete";
    assert(rsa_load_or_create_keys(pub, priv).first.empty());
    assert(fs::file_size(priv) == 10);
    fs::remove(pub);
    fs::remove(priv);

    const auto unavailable = (dir / "missing" / "sample.key").string();
    // A failure to persist the private file must keep the save error, not
    // the generation error. Two-argument callers above remain supported.
    generationFailed = true;
    assert(rsa_load_or_create_keys(pub, unavailable, &generationFailed).first.empty());
    assert(!generationFailed);
    assert(!fs::exists(pub));
    fs::remove(dir);
}
