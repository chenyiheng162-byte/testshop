from pathlib import Path
import re
def patch(path, pairs):
 p=Path(path); s=p.read_text()
 for old,new in pairs:
  assert old in s,old
  s=s.replace(old,new)
 p.write_text(s)
p=Path('src/neroshop_config.hpp')
p.write_text(re.sub('[a-z2-7]{52}\\.b32\\.i2p','localhost',re.sub('[a-z2-7]{56}\\.onion','a'*56+'.onion',p.read_text())))
patch('src/core/wallet/wallet.cpp',[
 ('Wallet::network_type(WalletNetworkType::Stagenet)','Wallet::network_type(WalletNetworkType::Mainnet)'),
 ('monero::monero_wallet_config wallet_config_obj;', 'monero::monero_wallet_config wallet_config_obj; wallet_config_obj.m_regtest = true;'),
 ('(Wallet::network_type)));','(Wallet::network_type), true));'),
 ('return monero_wallet_obj->is_connected_to_daemon();','return monero_wallet_obj->is_connected_to_daemon();')])
# Regtest uses mainnet address encoding. Keep the real DHT signature validation
# and configure its address parser and verifier for the same network as the GUI.
patch('src/core/protocol/p2p/node.cpp',[
 ('monero_network_type::STAGENET','monero_network_type::MAINNET'),
 ('wallet_config_obj.m_network_type = monero_network_type::MAINNET;',
  'wallet_config_obj.m_network_type = monero_network_type::MAINNET; wallet_config_obj.m_regtest = true;')])
patch('src/gui/wallet_node_provider.cpp',[
 ('url.host() == "raw.githubusercontent.com"', 'url.path() == "/ban"'),
 ('url.host() == "monero.fail"', 'url.path() == "/health"'),
 ('https://raw.githubusercontent.com/Boog900/monero-ban-list/refs/heads/main/ban_list.txt','http://127.0.0.1:19001/ban'),
 ('https://monero.fail/health.json','http://127.0.0.1:19001/health')])
trace='fprintf(stderr, "\\nLAB401 %%s %%llu\\n", "%s", (unsigned long long)(%s)); fflush(stderr);'
def log(tag,x): return trace%(tag,x)
patch('src/gui/wallet_manager.cpp',[
 ('auto jobs = WalletSession::create(next);',log('initial','next->get_monero_wallet()->get_height()')+' auto jobs = WalletSession::create(next);'),
 ('local = isLocal;',log('request','isLocal')+' local = isLocal;')])
patch('src/gui/wallet_session.hpp',[
 ('try { online = endpoint(*wallet); } catch (...) { online = false; }',
  'try { online = endpoint(*wallet); } catch (...) { online = false; } '+log('probe','online')),
 ('rpc->sync();','{ '+log('before','rpc->get_height()')+' try { rpc->sync(); } catch (...) { '+log('failed','rpc->get_height()')+' throw; } '+log('after','rpc->get_height()')+' }'),
 ('wallet->height = height;',log('block','height')+' wallet->height = height;')])
