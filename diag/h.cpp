// diag only: start tor.exe the way TorManager does, with different options
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <thread>
#include <atomic>
#include "subprocess.h"
int main(int argc, char** argv) {
    setvbuf(stdout, nullptr, _IONBF, 0);
    bool async = atoi(argv[1]) != 0, inherit = atoi(argv[2]) != 0;
    printf("== async=%d inherit_env=%d\n", async, inherit);
    const char* cmd[] = {"tor/tor.exe", "-f", argv[3], nullptr};
    int opt = subprocess_option_no_window | subprocess_option_combined_stdout_stderr;
    if (async) opt |= subprocess_option_enable_async;
    if (inherit) opt |= subprocess_option_inherit_environment;
    static subprocess_s p;
    if (subprocess_create(cmd, opt, &p) != 0) { printf("create failed %lu\n", GetLastError()); return 1; }
    static std::atomic<int> lines{0}, boot{0};
    std::thread([] {
        FILE* f = subprocess_stdout(&p); char b[2048];
        while (fgets(b, sizeof b, f)) { lines++; if (lines < 15 || strstr(b, "Bootstrapped")) printf("[Tor] %s", b);
            const char* s = strstr(b, "Bootstrapped "); int v; if (s && sscanf(s, "Bootstrapped %d%%", &v) == 1) boot = v; }
        printf("reader ended: eof=%d err=%d errno=%d winerr=%lu\n", feof(f), ferror(f), errno, GetLastError());
    }).detach();
    DWORD r = WaitForSingleObject((HANDLE)p.hProcess, 60000);
    DWORD code = 0; GetExitCodeProcess((HANDLE)p.hProcess, &code);
    printf("after wait: %s exit=0x%08lx lines=%d boot=%d\n", r == WAIT_TIMEOUT ? "alive" : "exited", code, (int)lines, (int)boot);
    if (r == WAIT_TIMEOUT) TerminateProcess((HANDLE)p.hProcess, 99);
    Sleep(1000);
    return 0;
}
