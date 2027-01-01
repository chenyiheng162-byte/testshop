"""TEST BUILD ONLY, never packaged for release: talk to a private regtest chain (mainnet prefixes)."""
from pathlib import Path
import re

# Check every anchor before writing the first file, including under python -O.
changes = {}


def edit(path, old, new, count=1, *, regex=False):
    p = Path(path)
    source = changes[p] if p in changes else p.read_text()
    result, n = re.subn(old if regex else re.escape(old), new, source)
    if n != count:
        raise RuntimeError(f'{path}: expected {count} matches, got {n} for {old!r}')
    changes[p] = result


wallet = 'src/core/wallet/wallet.cpp'
edit(wallet, 'Wallet::network_type(WalletNetworkType::Stagenet);', 'Wallet::network_type(WalletNetworkType::Mainnet);')
network = 'wallet_config_obj.m_network_type = static_cast<monero::monero_network_type>(Wallet::network_type);'
edit(wallet, 'config.m_network_type = full.get_network_type();',
     'config.m_network_type = full.get_network_type(); config.m_regtest = true;')
edit(wallet, network, network + '\n    wallet_config_obj.m_regtest = true;', 5)
node = 'src/core/protocol/p2p/node.cpp'
edit(node, 'wallet_config_obj.m_network_type = monero_network_type::STAGENET;',
     'wallet_config_obj.m_network_type = monero_network_type::MAINNET; wallet_config_obj.m_regtest = true;')
edit(node, 'monero_network_type::STAGENET', 'monero_network_type::MAINNET', 2)
factory = 'default_escrow_session_factory(*wallet->get_monero_wallet(), neroshop::get_default_config_path() + "/escrow"'
edit('src/gui/user_manager.cpp', factory + ');', factory + ', true);')

# Fixed test-only placeholder. The seed's hostname is provisioned before launch.
config = 'src/neroshop_config.hpp'
edit(config, 'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion', 'a' * 56 + '.onion')
edit(config, '3vbkdilt6n5qdrublqint4rbfxhgxuayhid6z6lmc3cp5icgiyta.b32.i2p', 'localhost')
edit('src/core/settings.cpp', r'(?s)(?<=lua_string = R"\()monero = \{.*?\nwownero = \{.*?\n\}(?=\)";)',
     '''monero = {
    nodes = {
        mainnet = { "127.0.0.1:18081" }, stagenet = {}, testnet = {}
    }
}
wownero = { nodes = { mainnet = {} } }''', regex=True)

# Both processes are launched in their own home, with only our stand-in there.
for file, expected in [('src/core/network/tor_manager.cpp', 4), ('src/gui/proxy_manager.cpp', 8)]:
    edit(file, r'/usr/(?:local/)?bin/(?:\./)?tor"', './tor"', expected, regex=True)
provider = 'src/gui/wallet_node_provider.cpp'
edit(provider, 'fetchBannedNodes(); // once at startup', 'fetchNodes(); // Use only local nodes in the private lab.')
edit(provider, 'm_networkManager.get(QNetworkRequest(url));',
     'processNodesData(QByteArray()); setLoadingNodes(false); emit nodesUpdated();')
for path, content in changes.items():
    path.write_text(content)
print('regtest patch OK')
