// A stand-in for Tor: like Tor it puts connections with the same username and password on the same circuit.
// The first circuit never answers. SIMULATED, loopback only.
#include "core/network/socks5_client.hpp"
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdio>
#include <map>
#include <mutex>
#include <thread>
#include <chrono>
std::map<std::string, int> circuits; std::mutex m;
static std::string rd(int c, size_t n) { std::string s(n, 0); size_t k = 0; while(k < n) { ssize_t r = ::recv(c, &s[k], n - k, 0); if(r <= 0) return ""; k += r; } return s; }
static void serve(int c, bool old) {
    std::string h = rd(c, 2), ms = rd(c, (unsigned char)h[1]), who;
    if(!old && ms.find('\x02') != std::string::npos) {
        ::send(c, "\5\2", 2, 0); std::string a = rd(c, 2), u = rd(c, a[1]), l = rd(c, 1), p = rd(c, l[0]); who = u + ":" + p; ::send(c, "\1\0", 2, 0);
    } else ::send(c, "\5\0", 2, 0);
    std::string q = rd(c, 5), host = rd(c, q[4] + 2); int n;
    { std::lock_guard<std::mutex> g(m); n = circuits.emplace(who, circuits.size() + 1).first->second; }
    std::printf("connection on circuit %d\n", n);
    if(n > 1 || old) ::send(c, "\5\0\0\1\0\0\0\0\0\0", 10, 0);
}
int main() {
    int l = ::socket(AF_INET, SOCK_STREAM, 0); sockaddr_in a{}; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); socklen_t s = sizeof a;
    if(::bind(l, (sockaddr*)&a, s) || ::listen(l, 5)) return 2; ::getsockname(l, (sockaddr*)&a, &s);
    bool old = false; std::thread([&] { for(int c; (c = ::accept(l, 0, 0)) >= 0;) std::thread(serve, c, old).detach(); }).detach();
    std::string onion(56, 'a'); onion += ".onion"; int ok = 0;
    for(int i = 0; i < 4; ++i) {
        if(i == 3) old = true; // a proxy without passwords still works
        neroshop::Socks5Client client("127.0.0.1", ntohs(a.sin_port)); auto t = std::chrono::steady_clock::now();
        try { client.connect(onion.c_str(), 50881); ++ok; std::printf("connected"); } catch(const std::exception& e) { std::printf("%s", e.what()); }
        std::printf(" after %.1f s\n", std::chrono::duration<double>(std::chrono::steady_clock::now() - t).count());
    }
    std::printf("%d of 4 connected\n", ok); std::fflush(stdout); ::_exit(ok != 3);
}
