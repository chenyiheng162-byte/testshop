"""Exercise registration and both login paths after the wallet has opened."""
import os
from pathlib import Path
import subprocess
import tempfile
from offline import common

root = Path(__file__).resolve().parents[2]
console = (root / "src/console/main.cpp").read_text()
cli = console[console.index('            std::string public_key_filename'):console.index('        /*else if(command == "")', console.index('            std::string public_key_filename'))]
source = (root / 'src/gui/backend.cpp').read_text()

def body(method, start, end):
    a = source.index(start, source.index('Backend::' + method + '('))
    return source[a:source.index(end, a)]

# Skip Qt form validation, avatar conversion and the wallet worker.
register = body("registerUser", "// Generate RSA", "// Display registration message")
register = register[:register.index("if(!avatarMap")] + register[register.index("// Store login credentials"):]
logins = [body(method, "bool user_found", "// Display message")
          for method in ("loginWithWalletFile", "loginWithMnemonic")]
helper = source[source.index("static std::string read_account_key("):source.index("QVariantList neroshop::Backend::registerUser(")]
common = common.replace('return {"new","rating"};', 'return {"new","{}"};')
if (root / "src/core/database/write_status.hpp").exists():
    common += '#include "database/write_status.hpp"\n'
program = common + r'''
#include <openssl/pem.h>
#include <climits>
#include <filesystem>
#include <fstream>
#include <memory>
#include <sstream>
''' + helper + r'''
#define emit
namespace neroshop {
struct QString {
    std::string text;
    std::string toStdString() const { return text; }
    QString& remove(const char*) { return *this; }
};
struct QUuid {
    static QUuid createUuid() { return {}; }
    QString toString() const { return {"cart"}; }
};
struct Cart {
    std::string id;
    void set_id(std::string s) { id = s; }
    std::string get_id() const { return id; }
};
struct User {
    Cart cart;
    void renew_account(const std::string&) {}
    std::string key;
    Cart* get_cart() { return &cart; }
    std::string get_id() const { return "alice"; }
    void set_name(std::string) {}
    void set_private_key(std::string s) { key = s; }
    void set_public_key(std::string) {}
};
enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
struct SigningWallet {
    bool open = true;
    std::string sign_message(std::string, monero_message_signature_type) { return "signature"; }
    operator bool() const { return open; }
};
namespace order_seal {
template<class Sign> bool sign_user_record(nlohmann::json& record, Sign sign) {
    record["signature"] = sign(record.dump());
    return !record["signature"].empty();
}
}
struct Seller { static User* on_login(const SigningWallet&) { return new User; } };
struct UserManager {
    std::unique_ptr<User> _user;
    int signals_sent = 0;
    User* getUser() { return _user.get(); }
    bool isUserLogged() { return !!_user; }
    void stopEscrow() {}
    void userChanged() { ++signals_sent; }
    void userLogged() { ++signals_sent; }
};
struct WalletManager {
    SigningWallet wallet;
    SigningWallet* getWallet() { return &wallet; }
    void close() { wallet.open = false; }
};
struct EnumWrapper { enum class LoginError { Ok, UserNotFound, UserIsNullPointer, MissingPrivateKey }; };
struct Database {
    bool writable = true;
    bool get_integer_params(std::string, std::vector<std::string>) { return true; }
    std::string get_text_params(std::string, std::vector<std::string>) { return "alice"; }
    int execute_params(std::string, std::vector<std::string>) { return writable ? SQLITE_OK : SQLITE_READONLY; }
} database;
struct EVP_PKEY {};
int live_keys;
void EVP_PKEY_free(EVP_PKEY* key) { --live_keys; delete key; }
namespace crypto {
std::string sha3_256(const std::string&) { return "new"; }
bool concurrent_save = false;
EVP_PKEY* rsa_generate_keys_get() {
    if(concurrent_save) std::ofstream("alice.pub") << "concurrent";
    ++live_keys;
    return new EVP_PKEY;
}
std::string rsa_get_public_key(EVP_PKEY*) { return "public"; }
std::string rsa_get_private_key(EVP_PKEY*) { return "private"; }
bool save = true;
bool rsa_save_keys(EVP_PKEY*, std::string, std::string) { return save; }
}
std::string get_default_keys_path() { return "."; }
namespace neroshop_filesystem { bool is_file(const std::string& s) { return std::filesystem::is_regular_file(s); } }
struct Result { bool ok; std::string message; };
std::string primary_address = "alice";
QString display_name;
Result signup(UserManager* user_manager, WalletManager* wallet_manager, Database* database) {
    ''' + register + r'''
    return {true, key};
}
using Login = int(*)(UserManager*, WalletManager*, Database*);
Login logins[] = {
''' + ','.join('[](UserManager* user_manager, WalletManager* wallet_manager, Database* database) {\n' +
               block + 'return 0;\n}' for block in logins) + r'''
};
}
int main() {
    using namespace neroshop;
    using neroshop::EVP_PKEY;
    using neroshop::EVP_PKEY_free;
    int failures = 0;
    auto check = [&](bool ok, const char* label) {
        if(!ok) { ++failures; std::cerr << "FAIL " << label << '\n'; }
    };
    for(auto login : logins) {
        for(bool present : {false,true}) {
            UserManager user;
            WalletManager wallet;
            if(present) std::ofstream("alice.key") << "old key";
            try {
                int code = login(&user, &wallet, &database);
                check(present ? code == 0 && user._user && user._user->key == "old key" && user.signals_sent == 2
                              : code != 0 && !wallet.wallet && !user._user && !user.signals_sent, "login state");
            } catch(...) { check(false, "missing key threw"); }
            std::filesystem::remove("alice.key");
        }
    }
    auto* client = Client::get_main_client();
    for(int result : {0, int(DhtResultCode::StorePartial), int(DhtResultCode::StoreToSelf),
                      int(DhtResultCode::StoreFailed), 255, -1}) {
        for(bool writable : {true,false}) {
            UserManager user;
            WalletManager wallet;
            client->reply = result < 0 ? std::vector<uint8_t>{} : std::vector<uint8_t>{uint8_t(result)};
            database.writable = writable;
            bool ok = signup(&user,&wallet,&database).ok;
            bool saved = writable && (result == 0 || result == int(DhtResultCode::StorePartial) ||
                                      result == int(DhtResultCode::StoreToSelf));
            check(ok == saved && user.isUserLogged() == saved && user.signals_sent == (saved ? 2 : 0), "registration state");
            check(live_keys == 0, "RSA key ownership");
            std::filesystem::remove("alice.key");
            std::filesystem::remove("alice.pub");
        }
    }
    std::ofstream("alice.key") << "existing";
    UserManager retry;
    WalletManager wallet;
    database.writable = true;
    client->reply = {0};
    check(!signup(&retry,&wallet,&database).ok && !retry._user, "incomplete key pair");
    check(read_account_key("alice.key") == "existing" && !std::filesystem::exists("alice.pub"), "keep lone key");
    std::filesystem::remove("alice.key");
    crypto::concurrent_save = true;
    check(!signup(&retry,&wallet,&database).ok && read_account_key("alice.pub") == "concurrent",
          "never replace a key created during generation");
    crypto::concurrent_save = false;
    const auto pub = read_account_key("first.pub");
    const auto priv = read_account_key("first.key");
    auto reject = [&](const std::string& public_key, const std::string& private_key, const char* label) {
        std::ofstream("alice.pub") << public_key;
        std::ofstream("alice.key") << private_key;
        UserManager user;
        const auto writes = client->writes;
        auto result = signup(&user, &wallet, &database);
        check(!result.ok && result.message.find("Restore") != std::string::npos &&
              !user._user && !user.signals_sent && client->writes == writes &&
              read_account_key("alice.pub") == public_key && read_account_key("alice.key") == private_key, label);
    };
    reject(pub, "", "empty private key");
    reject(pub, "broken", "invalid private key");
    reject("broken", priv, "invalid public key");
    reject(pub, read_account_key("second.key"), "mismatched RSA keys");
    std::ofstream("alice.pub") << pub;
    std::ofstream("alice.key") << priv;
    UserManager restored;
    check(signup(&restored,&wallet,&database).ok && restored._user && restored._user->key == priv &&
          read_account_key("alice.pub") == pub && read_account_key("alice.key") == priv, "reuse saved keys");
    check(!signup(&restored,&wallet,&database).ok && restored.signals_sent == 2, "duplicate registration");
    for(bool success : {true,false}) {
        crypto::save = success;
        User user;
        std::string user_id = "alice";
        for(int i = 0; i < 1; ++i) {
''' + cli + r'''
        check(live_keys == 0, "console key ownership");
    }
    return failures != 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    for name in ("first", "second"):
        subprocess.run(["openssl", "genrsa", "-out", name + ".key", "2048"],
                       cwd=temp, check=True, timeout=20)
    subprocess.run(["openssl", "pkey", "-in", "first.key", "-pubout", "-out", "first.pub"],
                   cwd=temp, check=True, timeout=10)
    binary = Path(temp) / "session"
    subprocess.run([os.environ.get("CXX","c++"), "-std=c++17", "-Isrc/core", "-Iexternal/json/single_include",
                    "-x", "c++", "-", "-lcrypto", "-o", str(binary)], input=program, text=True, cwd=root, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
