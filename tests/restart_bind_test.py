#!/usr/bin/env python3
"""A port must be bindable right after the process that served on it went away, and never twice at once (not on Windows).

Compiles the body of Server::init_socket from server.cpp with plain sockets."""
import pathlib, re, subprocess, sys, tempfile

source = (pathlib.Path(__file__).resolve().parents[1] / 'src/core/protocol/transport/server.cpp').read_text()
body = re.search(r'^void Server::init_socket\(const std::string& address, uint16_t port\) \{\n(.*?)^\}', source, re.M | re.S)[1]

HARNESS = r'''
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <string>
namespace sockets { inline int socket(int a, int b, int c) { return ::socket(a, b, c); } }
enum class SocketType { Socket_TCP, Socket_UDP };
struct Server {
    int sockfd = -1; SocketType socket_type = SocketType::Socket_TCP;
    bool bind(const std::string& address, uint16_t port) {
        sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(port); inet_pton(AF_INET, address.c_str(), &a.sin_addr);
        return ::bind(sockfd, (sockaddr*)&a, sizeof a) == 0;
    }
    void init_socket(const std::string& address, uint16_t port) {
@BODY@
    }
};
static bool starts(Server& s, uint16_t port) {
    try { s.init_socket("127.0.0.1", port); } catch (const std::exception&) { return false; }
    return listen(s.sockfd, 8) == 0;
}
int main() {
    const uint16_t port = 20000 + getpid() % 20000;
    Server first;
    if (!starts(first, port)) { puts("cannot bind a free port"); return 2; }
    Server second;
    if (starts(second, port)) { puts("two servers share one port"); return 1; }
    close(second.sockfd);
    // the server closes an accepted connection first, as when it is killed: that end goes to TIME_WAIT
    int client = ::socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(port); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(client, (sockaddr*)&a, sizeof a)) { puts("cannot connect"); return 2; }
    int accepted = accept(first.sockfd, nullptr, nullptr);
    close(accepted); char c; (void)!read(client, &c, 1); close(client); close(first.sockfd);
    usleep(200000);
    Server again;
    if (!starts(again, port)) { puts("cannot bind the port again at once"); return 1; }
    puts("ok");
}
'''

with tempfile.TemporaryDirectory() as tmp:
    cpp = pathlib.Path(tmp) / 'harness.cpp'
    cpp.write_text(HARNESS.replace('@BODY@', body))
    failed = 0
    for flags in ([], ['-DNEROSHOP_DEBUG']):
        exe = str(pathlib.Path(tmp) / 'harness')
        subprocess.run(['c++', '-std=c++17', '-D__gnu_linux__', '-DNEROSHOP_USE_SYSTEM_SOCKETS', *flags, str(cpp), '-o', exe], check=True)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=30)
        print(flags[0] if flags else 'release', r.stdout.strip())
        failed |= r.returncode
sys.exit(failed)
