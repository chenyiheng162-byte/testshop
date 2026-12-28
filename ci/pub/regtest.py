"""Build-time changes for the test binaries only: talk to a private regtest chain (mainnet prefixes) and log escrow syncs."""
import pathlib, re
def edit(path, old, new, count=None):
    p = pathlib.Path(path); s = p.read_text(); n = s.count(old)
    assert n and (count is None or n == count), (path, old, n)
    p.write_text(s.replace(old, new))
W = 'src/core/wallet/wallet.cpp'
edit(W, 'Wallet::network_type(WalletNetworkType::Stagenet)', 'Wallet::network_type(WalletNetworkType::Mainnet)', 1)
p = pathlib.Path(W); s, n = re.subn(r'\n( *)(wallet_config_obj\.m_network_type = [^\n]*;)', r'\n\1\2\n\1wallet_config_obj.m_regtest = true;', p.read_text()); assert n >= 5; p.write_text(s)
N = 'src/core/protocol/p2p/node.cpp'
edit(N, 'wallet_config_obj.m_network_type = monero_network_type::STAGENET;', 'wallet_config_obj.m_network_type = monero_network_type::MAINNET; wallet_config_obj.m_regtest = true;', 1)
edit(N, 'monero_network_type::STAGENET', 'monero_network_type::MAINNET')
edit('src/gui/user_manager.cpp', 'neroshop::get_default_config_path() + "/escrow")', 'neroshop::get_default_config_path() + "/escrow", true)', 1)
M = 'src/core/wallet/monero/multisig_wallet.cpp'
edit(M, 'void MoneroMultisigWallet::sync() {\n', '''void MoneroMultisigWallet::sync() {
    struct Trace { std::chrono::steady_clock::time_point t0 = std::chrono::steady_clock::now(); bool ok = false;
        ~Trace() { std::fprintf(stderr, "[sync] %lld %lld %s\\n", (long long)std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count(),
            (long long)std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0).count(), ok ? "ok" : "fail"); } } trace;
''', 1)
s = pathlib.Path(M).read_text()
a = s.index('void MoneroMultisigWallet::sync() {'); b = s.index('throw MultisigError("daemon_not_synced");', a)
body, n = re.subn(r'\breturn;', '{ trace.ok = true; return; }', s[a:b]); assert n == 1
pathlib.Path(M).write_text(s[:a] + body + s[b:])
edit(M, '        wallet->set_daemon_connection(connection);\n        config.daemon = connection;', '''        std::fprintf(stderr, "[rebind] %lld\\n", (long long)std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count());
        wallet->set_daemon_connection(connection);
        config.daemon = connection;''', 1)
p = pathlib.Path(M); s = p.read_text(); i = s.index('#include'); p.write_text(s[:i] + '#include <chrono>\n#include <cstdio>\n' + s[i:])
print('patched')
