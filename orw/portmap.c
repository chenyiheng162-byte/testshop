// Test only, LD_PRELOAD. Several "machines" on one host: each person's local ports are shifted by $PORT_OFF,
// and nothing can connect anywhere but loopback.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>

static int shifted(int p) { return p == 9050 || p == 9051 || p == 9052 || p == 50880 || p == 50881 || p == 50882; }

static const struct sockaddr *map(const struct sockaddr *a, struct sockaddr_storage *copy, socklen_t len) {
    const char *off = getenv("PORT_OFF");
    if (!a || !off || len > sizeof(*copy)) return a;
    memcpy(copy, a, len);
    in_port_t *port = a->sa_family == AF_INET ? &((struct sockaddr_in *)copy)->sin_port
                    : a->sa_family == AF_INET6 ? &((struct sockaddr_in6 *)copy)->sin6_port : 0;
    const char *chain = getenv("CHAIN_OFF");
    if (port && chain && ntohs(*port) == 18081) *port = htons(18081 + atoi(chain));
    if (port && shifted(ntohs(*port))) *port = htons(ntohs(*port) + atoi(off));
    return (struct sockaddr *)copy;
}

int bind(int fd, const struct sockaddr *a, socklen_t len) {
    static int (*real)(int, const struct sockaddr *, socklen_t);
    if (!real) real = dlsym(RTLD_NEXT, "bind");
    struct sockaddr_storage copy;
    const struct sockaddr *to = map(a, &copy, len);
    int yes = 1;
    if (to != a) setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes)); // only skips TIME_WAIT, two listeners still clash
    return real(fd, to, len);
}

int connect(int fd, const struct sockaddr *a, socklen_t len) {
    static int (*real)(int, const struct sockaddr *, socklen_t);
    if (!real) real = dlsym(RTLD_NEXT, "connect");
    if (a && a->sa_family == AF_INET && (ntohl(((const struct sockaddr_in *)a)->sin_addr.s_addr) >> 24) != 127) { errno = ENETUNREACH; return -1; }
    if (a && a->sa_family == AF_INET6) {
        const struct in6_addr *ip = &((const struct sockaddr_in6 *)a)->sin6_addr;
        if (!IN6_IS_ADDR_LOOPBACK(ip) && !(IN6_IS_ADDR_V4MAPPED(ip) && ip->s6_addr[12] == 127)) { errno = ENETUNREACH; return -1; }
    }
    struct sockaddr_storage copy;
    return real(fd, map(a, &copy, len), len);
}

int getsockname(int fd, struct sockaddr *a, socklen_t *len) { // a program must not learn its shifted port
    static int (*real)(int, struct sockaddr *, socklen_t *);
    if (!real) real = dlsym(RTLD_NEXT, "getsockname");
    int r = real(fd, a, len);
    const char *off = getenv("PORT_OFF");
    if (r || !off) return r;
    in_port_t *port = a->sa_family == AF_INET ? &((struct sockaddr_in *)a)->sin_port
                    : a->sa_family == AF_INET6 ? &((struct sockaddr_in6 *)a)->sin6_port : 0;
    if (port && shifted(ntohs(*port) - atoi(off))) *port = htons(ntohs(*port) - atoi(off));
    return r;
}

// Avoid resolving public names in the test clients, even if a proxy is disabled.
#include <netdb.h>
int getaddrinfo(const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **out) {
    static int (*real)(const char *, const char *, const struct addrinfo *, struct addrinfo **);
    if (!real) real = dlsym(RTLD_NEXT, "getaddrinfo");
    if (node && strcmp(node, "localhost") && strcmp(node, "::1") && strcmp(node, "127.0.0.1")
        && strcmp(node, "::") && strcmp(node, "0.0.0.0")) return EAI_NONAME;
    return real(node, service, hints, out);
}
