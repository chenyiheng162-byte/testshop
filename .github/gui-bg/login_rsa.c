// Test-only LD_PRELOAD for the GUI. Measure the original call, including time descheduled.
#define _GNU_SOURCE
#define OPENSSL_SUPPRESS_DEPRECATED
#include <dlfcn.h>
#include <errno.h>
#include <openssl/rsa.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static long long now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

int RSA_generate_key_ex(RSA *rsa, int bits, BIGNUM *e, BN_GENCB *cb) {
    int saved = errno;
    int (*generate)(RSA *, int, BIGNUM *, BN_GENCB *) = dlsym(RTLD_NEXT, "RSA_generate_key_ex");
    if (!generate) {
        fprintf(stderr, "Cannot resolve RSA_generate_key_ex: %s\n", dlerror());
        _Exit(127);
    }
    long long start = now_ns();
    errno = saved;
    int ok = generate(rsa, bits, e, cb);
    saved = errno;
    long long end = now_ns();
    fprintf(stderr, "BENCH rsa bits=%d start_ns=%lld end_ns=%lld ok=%d\n", bits, start, end, ok);
    errno = saved;
    return ok;
}
