#!/usr/bin/env python3
"""Tor must not outlive a neroshopd that is killed (Linux, needs a real tor in PATH).

Starts tor with the command line that TorManager::start_tor() builds, kills the parent and looks for tor."""
import os, pathlib, re, shutil, signal, subprocess, sys, tempfile, time

source = (pathlib.Path(__file__).resolve().parents[1] / 'src/core/network/tor_manager.cpp').read_text()
# the lines that build the command line on Linux (there may be a Windows branch next to them)
body = source[source.index('void TorManager::start_tor()'):]
block = ''.join(re.findall(r'^.*owner_pid = std::to_string\(getpid\(\)\);\n', body, re.M)[:1]
                + re.findall(r'^.*const char\* command\[\] = .*torrc_path\.c_str\(\).*\n', body, re.M)[:1])

HARNESS = r'''
#include <unistd.h>
#include <cstdio>
#include <string>
int main(int, char** argv) {
    const std::string tor_binary = argv[1], torrc_path = argv[2];
@BLOCK@
    const pid_t child = fork();
    if (child == 0) { execv(command[0], const_cast<char* const*>(command)); _exit(127); }
    printf("%d\n", (int)child); fflush(stdout);
    pause();
}
'''

tor = shutil.which('tor') or sys.exit('no tor in PATH')
with tempfile.TemporaryDirectory() as tmp:
    tmp = pathlib.Path(tmp)
    (tmp / 'h.cpp').write_text(HARNESS.replace('@BLOCK@', block))
    subprocess.run(['c++', '-std=c++17', str(tmp / 'h.cpp'), '-o', str(tmp / 'h')], check=True)
    (tmp / 'torrc').write_text(f'DataDirectory {tmp}/data\nSocksPort 127.0.0.1:19152\nDisableNetwork 1\nLog notice file {tmp}/tor.log\n')
    parent = subprocess.Popen([str(tmp / 'h'), tor, str(tmp / 'torrc')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    child = int(parent.stdout.readline())
    alive = lambda: pathlib.Path(f'/proc/{child}/status').exists() and 'State:\tZ' not in pathlib.Path(f'/proc/{child}/status').read_text()
    time.sleep(5)
    assert alive(), 'tor did not start: ' + (tmp / 'tor.log').read_text()[-800:]
    parent.send_signal(signal.SIGKILL); parent.wait()
    for seconds in range(40): # tor looks at its owner every 15 seconds
        if not alive():
            print(f'ok, tor exited {seconds} s after its parent was killed'); sys.exit(0)
        time.sleep(1)
    os.kill(child, signal.SIGKILL)
    print('tor is still running 40 s after its parent was killed'); sys.exit(1)
