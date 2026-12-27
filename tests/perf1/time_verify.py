#!/usr/bin/env python3
"""Measurement builds only: every call of Node::verify appends "total_ms lock_wait_ms" to /home/root/verify-ms.txt."""
import pathlib, re
p = pathlib.Path('src/core/protocol/p2p/node.cpp'); s = p.read_text()
timer = '''namespace {
struct VerifyTimer {
    std::chrono::steady_clock::time_point began = std::chrono::steady_clock::now(); double wait = 0;
    double ms() const { return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - began).count(); }
    ~VerifyTimer() { if(FILE* f = std::fopen("/home/root/verify-ms.txt", "a")) { std::fprintf(f, "%.3f %.3f\\n", ms(), wait); std::fclose(f); } }
};
}

'''
s, n = re.subn(r'^bool Node::verify\(const std::string& value\) const (try )?\{\n', lambda m: timer + m[0] + '    VerifyTimer verify_timer;\n', s, flags=re.M)
assert n == 1
lock = '    std::lock_guard<std::mutex> lock(verifier->mutex);\n'
if lock in s: s = s.replace(lock, '    const double before_lock = verify_timer.ms();\n' + lock + '    verify_timer.wait = verify_timer.ms() - before_lock;\n')
p.write_text('#include <chrono>\n#include <cstdio>\n' + s)
