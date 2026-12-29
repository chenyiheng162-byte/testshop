#!/bin/sh
# Offline check of Socks5Client::reserve_available_port(), loopback only.
# usage: test_port_probe.sh path/to/src/core/network/socks5_client.cpp
set -e
src=$1
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
cat > "$d/t.cpp" <<'CPP'
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdint>
#include <cerrno>
#include <cstdio>
#include <stdexcept>
struct Socks5Client { static uint16_t reserve_available_port(uint16_t start_port); };
#include "fn.inc"

static sockaddr_in at(uint32_t ip, uint16_t port) {
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(port);
    a.sin_addr.s_addr = htonl(ip);
    return a;
}
// the same way Node::run_tor() in node.cpp listens
static int listener(uint32_t ip, uint16_t port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0), opt = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
    sockaddr_in a = at(ip, port);
    if (bind(fd, (sockaddr*)&a, sizeof(a)) || listen(fd, 8)) { perror("listener"); _exit(2); }
    return fd;
}
static int failed = 0;
static void expect(const char* what, uint16_t got, uint16_t want) {
    printf("%s %s: got %u, want %u\n", got == want ? "PASS" : "FAIL", what, got, want);
    if (got != want) failed = 1;
}
int main() {
    uint16_t p = 41000 + (getpid() % 2000) * 10;

    expect("free port", Socks5Client::reserve_available_port(p), p);

    int l = listener(INADDR_LOOPBACK, p);
    expect("another node listens on 127.0.0.1", Socks5Client::reserve_available_port(p), p + 1);
    close(l);

    // close the server side first, so that the port is left in TIME_WAIT
    uint16_t q = p + 20;
    l = listener(INADDR_LOOPBACK, q);
    int c = socket(AF_INET, SOCK_STREAM, 0);
    sockaddr_in a = at(INADDR_LOOPBACK, q);
    if (connect(c, (sockaddr*)&a, sizeof(a))) { perror("connect"); return 2; }
    int s = accept(l, nullptr, nullptr);
    if (s < 0) { perror("accept"); return 2; }
    close(s);
    usleep(200000);
    close(c);
    close(l);
    usleep(200000);
    int plain = socket(AF_INET, SOCK_STREAM, 0);
    if (bind(plain, (sockaddr*)&a, sizeof(a)) == 0 || errno != EADDRINUSE) { puts("setup: no TIME_WAIT"); return 2; }
    close(plain);
    expect("restart, port in TIME_WAIT", Socks5Client::reserve_available_port(q), q);

    return failed;
}
CPP
awk '/^uint16_t Socks5Client::reserve_available_port\(/{p=1} p{print} p&&/^}/{exit}' "$src" > "$d/fn.inc"
test -s "$d/fn.inc"
"${CXX:-c++}" -std=c++17 -o "$d/t" "$d/t.cpp"
"$d/t"
