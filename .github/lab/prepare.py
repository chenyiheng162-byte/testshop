"""Change only the two disposable archives used by build.sh."""
from pathlib import Path
import re
import sys

from bench import hostname, ports


def replace(path, old, new):
    value = path.read_text()
    if value.count(old) != 1:
        raise RuntimeError(f'{path}: expected exactly one {old!r}')
    path.write_text(value.replace(old, new))


def prepare(root):
    if (root / '.git').exists() or not (root / 'LAB_REVISION').is_file():
        raise RuntimeError('expected a lab archive, not a working tree')
    src = root / 'src'
    config = src / 'neroshop_config.hpp'
    seed, = re.findall(r'\{ "[a-z2-7]{56}\.onion", NEROSHOP_P2P_DEFAULT_PORT \}', config.read_text())
    replace(config, seed, f'{{ "{hostname(0)}", {ports(0)[1]} }}')
    replace(config, '#include <cstdint>', '#include <cstdint>\n#include <cstdlib>')
    replace(config, '"/home/" + neroshop::device::get_user() + "/.config/neroshop"',
            'std::string(std::getenv("HOME")) + "/.config/neroshop"')
    replace(src / 'daemon/main.cpp', 'Server server("127.0.0.1", NEROSHOP_IPC_DEFAULT_PORT);',
            'Server server(std::getenv("LAB_IP"), std::stoi(std::getenv("LAB_IPC")));')
    replace(src / 'core/protocol/p2p/node.cpp',
            'listen_addr.sin_addr.s_addr = inet_addr("127.0.0.1");',
            'listen_addr.sin_addr.s_addr = inet_addr(std::getenv("LAB_IP"));')
    network = src / 'core/network'
    replace(network / 'socks5_client.cpp',
            '// Save assigned port\n    this->port_ = reserve_available_port(TOR_HIDDEN_SERVICE_PORT);',
            'this->port_ = std::stoi(std::getenv("LAB_DHT"));')
    # Preserve TorManager's external-proxy test and hostname loading. Remove
    # the entire path which could otherwise launch a real Tor executable.
    tor = network / 'tor_manager.cpp'
    text = tor.read_text()
    start = text.index('    std::string tor_path = base_dir + "/tor";')
    end = text.index('\n}', start)
    replace(tor, text[start:end],
            '    throw std::runtime_error("lab SOCKS proxy unavailable");')
    if 'subprocess_create(' in tor.read_text() or config.read_text().count('.onion') != 1:
        raise RuntimeError('unexpected overlay configuration')


if __name__ == '__main__':
    prepare(Path(sys.argv[1]))
