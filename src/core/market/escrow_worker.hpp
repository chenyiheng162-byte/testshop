#pragma once

// Runs an EscrowController on its own thread, so that DHT and wallet calls never block the
// caller. The thread builds and owns the controller; everybody else only reads snapshots.

#include "escrow_controller.hpp"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <set>
#include <thread>

namespace neroshop {

struct EscrowSnapshot {
    std::vector<EscrowRecord> records;
    std::set<std::string> pending;             // orders with a click that is not done yet
    std::map<std::string, std::string> errors; // order -> why the last click failed
};

struct EscrowSchedule {
    std::chrono::milliseconds active{20000}, idle{120000}, retry{1000}, retry_max{300000};
};

class EscrowWorker {
public:
    // Both run on the worker thread
    using Build = std::function<std::shared_ptr<EscrowController>()>;
    using Action = std::function<std::string(EscrowController&)>;

    EscrowWorker(Build build, std::function<void()> changed, const EscrowSchedule& schedule = {});
    ~EscrowWorker() { stop(); }
    void stop(); // finishes the call in progress and the clicks that wait, without sending anything more, then joins

    bool submit(const std::string& order_id, Action action); // returns at once; false: already busy
    EscrowSnapshot snapshot() const;
private:
    void run();
    void publish(EscrowController& controller);

    Build build;
    std::function<void()> changed;
    EscrowSchedule schedule;
    mutable std::mutex mutex;
    std::condition_variable wake;
    std::deque<std::pair<std::string, Action>> actions;
    EscrowSnapshot current;
    std::string fingerprint;
    std::atomic<bool> stopping{false};
    std::thread thread; // last member: starts when everything else exists
};

}
