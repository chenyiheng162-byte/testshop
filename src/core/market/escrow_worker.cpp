#include "escrow_worker.hpp"
#include "escrow_text.hpp"

#include <algorithm>
#include <stdexcept>

namespace neroshop {

EscrowWorker::EscrowWorker(Build build, std::function<void()> changed, const EscrowSchedule& schedule)
    : build(std::move(build)), changed(std::move(changed)), schedule(schedule), watchdog([this] { watch(); }) {
    try { thread = std::thread([this] { run(); }); }
    catch(...) { stop(); throw; }
}

void EscrowWorker::stop() {
    {
        std::lock_guard<std::mutex> lock(mutex);
        stopping = true;
    }
    wake.notify_all();
    if(watchdog.joinable()) watchdog.join();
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

void EscrowWorker::refresh() {
    {
        std::lock_guard<std::mutex> lock(mutex);
        if(stopping || refresh_requested || std::chrono::steady_clock::now() < refresh_after) return;
        refresh_requested = true;
    }
    wake.notify_all();
}

EscrowSnapshot EscrowWorker::snapshot() const {
    std::lock_guard<std::mutex> lock(mutex);
    return current;
}

// Both the short hint and the longer state can tell the seller to ship.
// Only change the snapshot, never the session or a payout in progress.
static bool hide_instructions(EscrowRecord& record) {
    auto& s = record.status;
    if(record.finished || !s.alarm.empty()) return false;
    // A payout warning can suppress the hint but still carry the adapter's
    // shipping sentence. Keep the warning and any confirmation details.
    const auto ship = s.state.rfind(escrow_text::shipping);
    if(s.hint != "ship" && s.hint != "release" && s.address.empty() && ship == std::string::npos) return false;
    if(s.needs_confirmation || (s.hint.empty() && ship != std::string::npos)) {
        if(ship != std::string::npos) s.state.erase(ship);
        else s.state += " ";
        s.state += escrow_text::waiting_for_sync;
    } else s.state = escrow_text::waiting_for_sync;
    s.hint.clear();
    s.address.clear();
    s.actions.erase(std::remove_if(s.actions.begin(), s.actions.end(),
        [](const std::string& action) { return action != "cancel"; }), s.actions.end());
    return true;
}

// The wallet thread cannot notify an open Orders page while blocked in RPC.
void EscrowWorker::watch() {
    std::unique_lock<std::mutex> lock(mutex);
    while(!stopping) {
        if(deadline == std::chrono::steady_clock::time_point{}) {
            wake.wait(lock);
        } else if(std::chrono::steady_clock::now() < deadline) {
            const auto until = deadline;
            wake.wait_until(lock, until);
        } else {
            deadline = {};
            bool expired = false;
            for(auto& record : current.records) {
                if(!hide_instructions(record)) continue;
                stale.insert(record.ref);
                expired = true;
            }
            if(!expired) continue;
            fingerprint.clear(); // even the same balance must notify the page on recovery
            lock.unlock();
            changed();
            lock.lock();
        }
    }
}

void EscrowWorker::publish(EscrowController& controller) {
    std::vector<EscrowRecord> records = controller.list();
    {
        std::lock_guard<std::mutex> lock(mutex);
        deadline = {};
        // An action or a poll interrupted by a click may skip this wallet.
        for(auto& r : records) if(stale.count(r.ref)) hide_instructions(r);
    }
    std::string print;
    for(const auto& r : records) {
        for(const std::string& field : { r.ref, r.stage, r.status.state, r.status.address, r.status.alarm,
            r.status.notice, r.status.phase, r.status.hint, r.error }) print += std::to_string(field.size()) + ":" + field;
        print += r.status.needs_confirmation ? '1' : '0';
        print += r.finished ? '1' : '0';
        for(const auto& action : r.status.actions) print += std::to_string(action.size()) + ":" + action;
        print += '|';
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

std::chrono::milliseconds EscrowPace::after_failure() {
    const auto wait = retry;
    retry = std::min(retry * 2, schedule.retry_max);
    return wait;
}

std::chrono::milliseconds EscrowPace::after_poll(bool ok, EscrowController& controller) {
    if(controller.activity() != activity) {
        activity = controller.activity();
        quiet = std::chrono::milliseconds(0);
        retry = schedule.retry;
    }
    auto wait = std::min(std::max(quiet / 8, schedule.soon), controller.has_ongoing() ? schedule.active : schedule.idle);
    if(ok) retry = schedule.retry;
    else wait = after_failure();
    quiet += wait;
    return wait;
}

void EscrowWorker::run() {
    std::shared_ptr<EscrowController> controller;
    EscrowPace pace(schedule);
    auto next_poll = std::chrono::steady_clock::now();
    const auto progress = [this](const std::string& ref) {
        std::lock_guard<std::mutex> lock(mutex);
        if(!ref.empty()) stale.erase(ref);
        // Several healthy wallets can take longer than the limit together.
        deadline = std::chrono::steady_clock::now() + schedule.stale_after;
        wake.notify_all();
    };
    const auto interrupted = [this] {
        if(stopping) return true;
        std::lock_guard<std::mutex> lock(mutex);
        return !actions.empty();
    };
    for(;;) {
        std::pair<std::string, Action> action;
        {
            std::unique_lock<std::mutex> lock(mutex);
            wake.wait_until(lock, next_poll, [this] { return stopping || !actions.empty() || refresh_requested; });
            if(!actions.empty()) { // also when stopping: the user was told that these are being processed
                action = std::move(actions.front());
                actions.pop_front();
            } else if(stopping) break;
            else if(refresh_requested) {
                // Consume only when starting a poll. A click during a slow call survives
                // its result, and repeated clicks cannot interrupt or starve that call.
                refresh_requested = false;
                refresh_after = std::chrono::steady_clock::now() + schedule.soon;
            }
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
            if(!controller) throw std::runtime_error("Escrow is still starting, so nothing was sent. Try again in a moment.");
            progress({});
            if(action.second) {
                error = action.second(*controller);
                next_poll = std::chrono::steady_clock::now();
                ok = true;
            } else {
                ok = controller->poll(interrupted, progress);
                auto wait = pace.after_poll(ok, *controller);
                if(interrupted()) wait = std::chrono::milliseconds(0); // cut short by a click
                next_poll = std::chrono::steady_clock::now() + wait;
            }
        } catch(const std::exception& e) {
            error = e.what();
            next_poll = std::chrono::steady_clock::now() + pace.after_failure();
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
