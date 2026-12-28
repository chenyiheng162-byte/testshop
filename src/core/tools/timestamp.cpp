#include "timestamp.hpp"

#include <chrono>
#include <regex>
#include <iomanip>
#include <sstream>
#include <boost/date_time.hpp> // only 'cause monero uses boost

namespace neroshop {

namespace timestamp {

std::string get_utc_timestamp_after_duration(int duration, const std::string& time_unit) {
    // Get the current UTC time
    boost::posix_time::ptime now = boost::posix_time::second_clock::universal_time();

    // Define the time units and their respective durations
    std::unordered_map<std::string, boost::posix_time::time_duration> time_units = {
        {"seconds", boost::posix_time::seconds(duration)},
        {"minutes", boost::posix_time::minutes(duration)},
        {"hours", boost::posix_time::hours(duration)},
        {"days", boost::posix_time::hours(duration * 24)},
        {"months", boost::posix_time::not_a_date_time},  // Placeholder for months
        {"years", boost::posix_time::not_a_date_time}    // Placeholder for years
    };

    if (time_units.find(time_unit) == time_units.end()) {
        throw std::invalid_argument("Invalid time unit.");
    }

    if (time_unit == "months" || time_unit == "years") {
        // Extract the date and time components
        boost::gregorian::date now_date = now.date();
        boost::posix_time::time_duration now_time = now.time_of_day();

        if (time_unit == "months") {
            // Calculate the target time using Boost Date Time's months_duration
            boost::gregorian::date later_date = now_date + boost::gregorian::months(duration);
            boost::posix_time::ptime later(later_date, now_time);
            return boost::posix_time::to_iso_extended_string(later) + "Z";
        } else if (time_unit == "years") {
            // Calculate the target time using Boost Date Time's years_duration
            boost::gregorian::date later_date = now_date + boost::gregorian::years(duration);
            boost::posix_time::ptime later(later_date, now_time);
            return boost::posix_time::to_iso_extended_string(later) + "Z";
        }
    }

    // Calculate the target time using the specified duration
    boost::posix_time::ptime later = now + time_units[time_unit];

    // Format the time
    std::ostringstream oss;
    oss << boost::posix_time::to_iso_extended_string(later) << "Z";

    return oss.str();
}

std::string get_current_utc_timestamp() {
    auto now = std::chrono::system_clock::now();
    auto in_time_t = std::chrono::system_clock::to_time_t(now); // current time
    std::stringstream datetime;
    datetime << std::put_time(std::gmtime(&in_time_t), "%Y-%m-%dT%H:%M:%SZ");
    std::string utc_timestamp = datetime.str();
    return utc_timestamp;
}

bool is_expired(const std::string& expiration_date) {
    // Only the exact UTC format written by set_expiration is evidence of expiry.
    // Round-trip through UTC to reject dates that timegm would silently normalize.
    if (expiration_date.size() != 20) return false;
    constexpr auto format = "%Y-%m-%dT%H:%M:%SZ";
    std::tm utc{};
    std::istringstream input(expiration_date);
    if (!(input >> std::get_time(&utc, format))) return false;
#if defined(_WIN32)
    const auto expiration = _mkgmtime(&utc);
#else
    const auto expiration = timegm(&utc);
#endif
    char canonical[21];
    if (expiration == -1 || !std::strftime(canonical, sizeof(canonical), format, &utc) ||
        expiration_date != canonical) return false;
    return expiration <= std::time(nullptr);
}

std::string get_most_recent_timestamp(const std::string& timestamp1, const std::string& timestamp2) {
    std::tm tm1{};
    std::istringstream ss1(timestamp1);
    ss1 >> std::get_time(&tm1, "%Y-%m-%dT%H:%M:%SZ");
    std::time_t time1 = std::mktime(&tm1);

    std::tm tm2{};
    std::istringstream ss2(timestamp2);
    ss2 >> std::get_time(&tm2, "%Y-%m-%dT%H:%M:%SZ");
    std::time_t time2 = std::mktime(&tm2);

    if (time1 > time2) {
        return timestamp1;
    } else {
        return timestamp2;
    }
}

std::string get_duration_from_now(const std::string& timestamp) { // WARNING: not accurate!!
    // Parse the ISO 8601 timestamp
    std::tm tm = {};
    std::istringstream ss(timestamp);
    ss >> std::get_time(&tm, "%Y-%m-%dT%H:%M:%SZ");
    if (ss.fail()) {
        std::cerr << "Failed to parse time" << std::endl;
        return "";
    }
    auto time_point = std::chrono::system_clock::from_time_t(std::mktime(&tm));
    
    // Calculate the duration from now to the given timestamp
    auto now = std::chrono::system_clock::now();
    auto duration = time_point - now;

    // Define custom duration types for days and weeks
    using days = std::chrono::duration<int, std::ratio<86400>>;
    using weeks = std::chrono::duration<int, std::ratio<604800>>;

    // Convert the duration to different units
    auto minutes = std::chrono::duration_cast<std::chrono::minutes>(duration).count();
    auto hours = std::chrono::duration_cast<std::chrono::hours>(duration).count();
    auto total_days = std::chrono::duration_cast<days>(duration).count();
    auto total_weeks = std::chrono::duration_cast<weeks>(duration).count();
    
    // Calculate months and years manually
    auto now_time_t = std::chrono::system_clock::to_time_t(now);
    std::tm now_tm = *std::gmtime(&now_time_t);
    int years = tm.tm_year - now_tm.tm_year;
    int months = tm.tm_mon - now_tm.tm_mon;

    if (months < 0) {
        months += 12;
        years -= 1;
    }

    // Return the duration
    if(years > 0) { return ((std::to_string(years) + " years, ") + (std::to_string(months) + " months")); }
    if(total_weeks > 0) { return (std::to_string(total_weeks) + " weeks"); } // and maybe a few days or so?
    if(total_days > 0) { return (std::to_string(total_days) + " days"); }
    if(hours > 0) { return (std::to_string(hours) + " hours"); }
    if(minutes > 0) { return (std::to_string(minutes) + " minutes"); }
    return "";
}

// Convert Unix timestamp to UTC time
std::tm unix_timestamp_to_utc(time_t unix_timestamp) {
    std::tm utc_time;
#if defined(_WIN32)
    gmtime_s(&utc_time, &unix_timestamp);
#else
    gmtime_r(&unix_timestamp, &utc_time);
#endif
    return utc_time;
}

// Convert UTC time to Unix timestamp
time_t utc_to_unix_timestamp(const std::string& utc_time_str) {
    static const std::regex format(
        R"(^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|([+-])([01][0-9]|2[0-3]):?([0-5][0-9]))?$)");
    std::smatch match;
    if(!std::regex_match(utc_time_str, match, format)) return -1;
    std::tm utc_time = {};
    std::istringstream ss(utc_time_str);
    ss >> std::get_time(&utc_time, "%Y-%m-%dT%H:%M:%S");
    if(ss.fail()) return -1;
    const auto original = utc_time;
#if defined(_WIN32)
    const auto seconds = _mkgmtime(&utc_time);
#else
    const auto seconds = timegm(&utc_time);
#endif
    if(seconds == -1 || original.tm_mon != utc_time.tm_mon || original.tm_mday != utc_time.tm_mday) return -1;
    if(!match[1].matched) return seconds;
    const auto offset = std::stoi(match[2].str()) * 3600 + std::stoi(match[3].str()) * 60;
    return match[1] == "+" ? seconds - offset : seconds + offset;
}

int age_in_days(const std::string& created_at) {
    const auto created = utc_to_unix_timestamp(created_at);
    if(created == -1) return -1;
    const auto elapsed = std::difftime(std::time(nullptr), created);
    return elapsed > 0 ? static_cast<int>(elapsed / 86400) : 0;
}

}

}
