"""Exercise the production escrow network gates with no Qt, wallet files or RPC."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess

root = Path(__file__).resolve().parents[1]


def extract(file, start, end="\n}"):
    text = (root / "src" / file).read_text()
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


program = r'''
#include <cassert>
#include <memory>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

namespace monero {
enum class monero_network_type { MAINNET, TESTNET, STAGENET };
}
using Net = monero::monero_network_type;
struct MultisigFileError : std::runtime_error { using std::runtime_error::runtime_error; };
struct MultisigError : std::runtime_error { using std::runtime_error::runtime_error; };
struct MultisigFile { explicit MultisigFile(const std::string&) {} };
struct MultisigWalletConfig {
    std::string password = "fake", path = "fake";
    Net network = Net::STAGENET;
    bool regtest = false, accept_experimental_multisig = true;
};
''' + extract("core/wallet/monero/multisig_wallet.cpp", "static std::unique_ptr<MultisigFile> lock_file(") + r'''
}

const std::string primary(95, '5'), sub(95, '7'), mainnet(95, '4'), invalid = "5" + std::string(94, '0');
struct monero_utils {
    static bool is_valid_address(const std::string& address, Net network) {
        assert(network == Net::STAGENET);
        return address == primary || address == sub;
    }
};
struct Wallet {
    static constexpr auto network_type = Net::STAGENET;
    static bool is_valid_monero_address(const std::string&);
};
''' + extract("core/wallet/wallet.cpp", "bool Wallet::is_valid_monero_address(") + r'''
}
struct EscrowArbiter { std::string id, fee_address; };
nlohmann::json config;
auto settings() { return config; }
''' + extract("gui/escrow_dht.cpp", "EscrowArbiter configured_escrow_arbiter()") + r'''
}
bool accepted(const std::string& id, const std::string& fee) {
    config = {{"escrow_arbiter", {{"id", id}, {"fee_address", fee}}}};
    auto arbiter = configured_escrow_arbiter();
    if (arbiter.id.empty()) { assert(arbiter.fee_address.empty()); return false; }
    return arbiter.id == id && arbiter.fee_address == fee;
}

struct Map {
    std::string address;
    void insert(std::string key, std::string value) {
        if (key == "pay_address") address = value;
    }
};
struct QString { static std::string fromStdString(std::string s) { return s; } };
namespace order_seal { enum class Status { Signed, Unsigned }; }
std::string direct(std::string role, std::string seller_id, order_seal::Status signature) {
    Map object;
    auto add = [&] {
        std::string payment_option = "Finalize", total = "1";
''' + extract("gui/user_manager.cpp", 'if(payment_option == "Finalize"', 'object.insert("seller_id"') + r'''
    };
    add();
    return object.address;
}
int main() {
    assert(configured_escrow_arbiter().id.empty());
    assert(accepted(primary, primary) && accepted(primary, sub));
    assert(!accepted(sub, primary));
    for (auto bad : {mainnet, invalid, primary + "12345678901", std::string()}) {
        assert(!accepted(bad, primary) && !accepted(primary, bad));
        assert(direct("buyer", bad, order_seal::Status::Signed).empty());
    }
    assert(direct("buyer", primary, order_seal::Status::Signed) == primary);
    assert(direct("seller", primary, order_seal::Status::Signed).empty());
    assert(direct("buyer", primary, order_seal::Status::Unsigned).empty());
    for (auto network : {Net::STAGENET, Net::MAINNET, Net::TESTNET}) {
        for (bool regtest : {false, true}) {
            MultisigWalletConfig c;
            c.network = network;
            c.regtest = regtest;
            const bool allowed = regtest ? network == Net::MAINNET : network == Net::STAGENET;
            try { auto file = lock_file(c); assert(file && allowed); }
            catch (const MultisigError& e) { assert(!allowed && std::string(e.what()) == "wrong_network"); }
        }
    }
}
'''
with TemporaryDirectory() as tmp:
    binary = Path(tmp) / "escrow_network"
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-I", root / "external/json/single_include",
                    "-x", "c++", "-", "-o", binary], input=program, text=True, check=True, timeout=90)
    subprocess.run([binary], cwd=tmp, check=True, timeout=5)
print("Arbiter settings, direct payment destinations and multisig network checks passed")
