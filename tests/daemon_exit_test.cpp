// c++ -std=c++17 -pthread tests/daemon_exit_test.cpp -o daemon_exit_test
// Use a pipe instead of listening on a network port.
#include "../src/daemon/shutdown.hpp"

#include <chrono>
#include <ctime>
#include <iostream>
#include <thread>
#include <sys/wait.h>
#include <unistd.h>

using namespace std::chrono_literals;
namespace stop = neroshop::daemon_shutdown;

static int exercise(int signal) {
    alarm(4);
    // A launcher may have disabled zombies. Our child must remain waitable
    // until we reap it, otherwise its PID could be reused before shutdown.
    std::signal(SIGCHLD, SIG_IGN);
    stop::install();
    const auto child = fork();
    if (child < 0) return 1;
    if (!child) _exit(0);
    if (waitpid(child, nullptr, 0) != child) return 1;

    int fds[2];
    if (pipe(fds) < 0) return 1;
    if (write(fds[1], "x", 1) != 1 || !stop::wait_for_input(fds[0])) return 1;
    char byte;
    if (read(fds[0], &byte, 1) != 1) return 1;

    const auto before = std::clock();
    const auto start = std::chrono::steady_clock::now();
    std::thread sender([signal] {
        std::this_thread::sleep_for(350ms);
        // IPC raises SIGINT from another thread. SIGTERM usually comes from outside.
        if (signal == SIGINT) std::raise(SIGINT);
        else kill(getpid(), SIGTERM);
    });
    const bool input = stop::wait_for_input(fds[0]);
    const auto elapsed = std::chrono::steady_clock::now() - start;
    const auto cpu = double(std::clock() - before) / CLOCKS_PER_SEC;
    sender.join();
    close(fds[0]);
    close(fds[1]);
    std::cout << "signal " << signal << ", wait " << std::chrono::duration_cast<std::chrono::milliseconds>(elapsed).count()
              << " ms, CPU " << cpu << " s" << std::endl;
    return input || !stop::requested || elapsed < 300ms || elapsed > 2s || cpu > 0.15;
}

int main() {
    int failures = 0;
    for (int signal : {SIGINT, SIGTERM}) {
        const pid_t child = fork();
        if (child < 0) return 1;
        if (child == 0) _exit(exercise(signal));
        int status;
        bool ok = waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
        std::cout << (ok ? "ok    " : "FAIL  ") << signal << std::endl;
        if (!ok) ++failures;
    }
    return failures ? 1 : 0;
}
