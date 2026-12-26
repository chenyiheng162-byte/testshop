#pragma once
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <vector>
#include <chrono>
#include <cstdio>
#include <thread>
using Clock = std::chrono::steady_clock;
inline double since(Clock::time_point t) { return std::chrono::duration<double>(Clock::now() - t).count(); }
inline std::vector<std::string> read_keys(const char* f) { std::ifstream in(f); std::vector<std::string> v; std::string l; while (std::getline(in, l)) v.push_back(l.substr(0, l.find(' '))); return v; }
