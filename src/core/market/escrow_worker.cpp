#include "escrow_worker.hpp"

#include <algorithm>
#include <stdexcept>

namespace neroshop {

EscrowWorker::EscrowWorker(Build build, std::function<void()> changed, const EscrowSchedule& schedule)
    : build(std::move(build)), changed(std::move(changed)), schedule(schedule), thread([this] { run(); }) {}

void EscrowWorker::stop() {
    {
        std::lock_guard<std::mutex> lock(mutex);
        stopping = true;
    }
    wake.notify_all();
    if(thread.joinable()) thread.join();
}

bool EscrowWorker::submit(const std::string& order_id, Action action) {
    {
        std::lock_guard<std::mutex> lock(mutex);
        if(stopping || !current.pending.insert(order_id).second) return false;
        current.errors.erase(order_id);
        actions.emplace_back(order_id, std::move(action));
    }
    wake.notify_all();
    changed();
    return true;
}

EscrowSnapshot EscrowWorker::snapshot() const {
    std::lock_guard<std::mutex> lock(mutex);
    return current;
}

void EscrowWorker::publish(EscrowController& controller) {
    std::vector<EscrowRecord> records = controller.list();
    std::string print;
    for(const auto& r : records) {
        for(const std::string& field : { r.ref, r.stage, r.status.state, r.status.address, r.status.alarm,
            r.status.notice, r.status.phase, r.error }) print += std::to_string(field.size()) + ":" + field;
        print += r.status.needs_confirmation ? '1' : '0';
        print += r.finished ? '1' : '0';
    }
    bool differs = false;
    {
        std::lock_guard<std::mutex> lock(mutex);
        differs = print != fingerprint;
        fingerprint = print;
        current.records = std::move(records);
    }
    if(differs) changed(); // do not rebuild the page for nothing
}

void EscrowWorker::run() {
    std::shared_ptr<EscrowController> controller;
    auto retry = schedule.retry;
    auto next_poll = std::chrono::steady_clock::now();
    const auto interrupted = [this] {
        if(stopping) return true;
        std::lock_guard<std::mutex> lock(mutex);
        return !actions.empty();
    };
    for(;;) {
        std::pair<std::string, Action> action;
        {
            std::unique_lock<std::mutex> lock(mutex);
            wake.wait_until(lock, next_poll, [this] { return stopping || !actions.empty(); });
            if(!actions.empty()) { // also when stopping: the user was told that these are being processed
                action = std::move(actions.front());
                actions.pop_front();
            } else if(stopping) break;
        }
        bool ok = false;
        std::string error;
        try {
            if(!controller) {
                controller = build();
                if(controller) {
                    controller->set_interrupt([this] { return stopping.load(); });
                    publish(*controller);
                }
            }
            if(!controller) throw std::runtime_error("escrow is not ready");
            if(action.second) {
                error = action.second(*controller);
                next_poll = std::chrono::steady_clock::now();
                ok = true;
            } else {
                ok = controller->poll(interrupted);
                auto wait = controller->has_ongoing() ? schedule.active : schedule.idle;
                if(interrupted()) wait = std::chrono::milliseconds(0); // cut short by a click
                if(ok) retry = schedule.retry;
                else {
                    wait = retry;
                    retry = std::min(retry * 2, schedule.retry_max);
                }
                next_poll = std::chrono::steady_clock::now() + wait;
            }
        } catch(const std::exception& e) {
            error = e.what();
            next_poll = std::chrono::steady_clock::now() + retry;
            retry = std::min(retry * 2, schedule.retry_max);
        }
        try {
            if(controller) publish(*controller);
        } catch(const std::exception&) {}
        if(action.second) {
            {
                std::lock_guard<std::mutex> lock(mutex);
                current.pending.erase(action.first);
                if(!error.empty()) current.errors[action.first] = error;
            }
            changed();
        }
    }
    controller.reset(); // wallets and database close on this thread
}

}
