"""Exercise the UTC conversion and the actual User::get_account_age calculation."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
user = (root / "src/core/market/user.cpp").read_text()
time = (root / "src/core/tools/timestamp.cpp").read_text()
start = user.index('    iso8601 = value_obj["created_at"]')
age = user[start:user.index('\n}', start)]
program = r'''
#include <chrono>
#include <ctime>
#include <iomanip>
#include <iostream>
#include <regex>
#include <sstream>
#include <nlohmann/json.hpp>
namespace timestamp {
''' + time[time.index('time_t utc_to_unix_timestamp'):time.rindex('\n}\n\n}')] + r'''
}
int age_days(const std::string& created) {
    nlohmann::json value_obj = {{"created_at",created}};
    std::string iso8601;
''' + age + r'''
}
int main() {
    int failures = 0;
    auto check = [&](bool ok, const char* label) {
        if(!ok) { ++failures; std::cerr << "FAIL " << label << '\n'; }
    };
    for(const char* zone : {"UTC0", "PST8"}) {
        setenv("TZ",zone,1);
        tzset();
        for(int days : {1,30,365,401}) {
            auto when = std::time(nullptr) - 86400 * days - 60;
            std::ostringstream text;
            text << std::put_time(std::gmtime(&when), "%Y-%m-%dT%H:%M:%SZ");
            check(age_days(text.str()) == days, zone);
        }
    }
    try { check(age_days("bad") == -1, "invalid date"); }
    catch(...) { check(false, "invalid date threw"); }
    check(timestamp::utc_to_unix_timestamp("2024-01-01T02:00:00+02:00") ==
          timestamp::utc_to_unix_timestamp("2024-01-01T00:00:00.000Z"), "old timestamp offset");
    check(age_days("2024-02-31T00:00:00Z") == -1, "invalid day");
    return failures != 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    binary = Path(temp) / "account"
    subprocess.run([os.environ.get("CXX","c++"), "-std=c++17", "-Isrc/core", "-Iexternal/json/single_include",
                    "-x", "c++", "-", "-o", str(binary)], input=program, text=True, cwd=root, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
