#include "../src/core/market/reservation.hpp"

#include <atomic>
#include <chrono>
#include <cstdio> // std::remove
#include <cstdlib> // std::atoi
#include <iostream>
#include <random>
#include <thread>

#ifndef _WIN32
#include <csignal>
#include <sys/wait.h>
#include <unistd.h>
#endif

using namespace neroshop;

// Not assert(), because assert() does nothing in a release build
static int checks = 0;
static int failures = 0;
#define CHECK(condition) do { checks++; if(!(condition)) { failures++; std::cerr << "FAILED line " << __LINE__ << ": " << #condition << "\n"; } } while(0)

static const std::string FILENAME = "reservation_test.sqlite3";
static std::atomic<int64_t> now { 1000000 };
static int64_t get_now() { return now; }

static void remove_database() {
    for(const char* suffix : { "", "-wal", "-shm" }) std::remove((FILENAME + suffix).c_str());
}

static ReservationStatus status_of(ReservationBook& book, int64_t id) { return book.get(id)->status; }

static void test_two_buyers_one_item() {
    ReservationBook book(FILENAME, {}, get_now);
    CHECK(book.set_listing("lamp", 1) == ReservationError::Ok);
    auto [a_error, a] = book.request("alice", "r1", "lamp", 1, "refund_a");
    auto [b_error, b] = book.request("bob", "r1", "lamp", 1, "refund_b"); // Same request id as alice, but another buyer
    CHECK(a_error == ReservationError::Ok && b_error == ReservationError::Ok);
    CHECK(a.status == ReservationStatus::Held && b.status == ReservationStatus::Queued);
    CHECK(!a.can_pay()); // No address yet
    CHECK(book.quote(b.id, "address_b", 500) == ReservationError::WrongStatus); // No address for the second in line
    CHECK(book.quote(a.id, "address_a", 500) == ReservationError::Ok);
    CHECK(book.quote(a.id, "address_x", 900) == ReservationError::WrongStatus); // The amount is fixed
    CHECK(book.get(a.id)->can_pay() && book.get(a.id)->amount == 500 && !book.get(b.id)->can_pay());
    CHECK(book.get_available("lamp") == 0 && book.get_stock("lamp") == 1);
    // The mempool stops the timer, but bob is only told that it is sold out once it is confirmed
    CHECK(book.update_payment("address_a", 500, 0) == ReservationError::Ok);
    now += 100000;
    CHECK(book.expire() == 0 && status_of(book, a.id) == ReservationStatus::PaymentSeen && status_of(book, b.id) == ReservationStatus::Queued);
    CHECK(book.update_payment("address_a", 500, 500) == ReservationError::Ok);
    CHECK(book.update_payment("address_a", 500, 500) == ReservationError::Ok); // Wallets report the same payment more than once
    CHECK(status_of(book, a.id) == ReservationStatus::Paid && status_of(book, b.id) == ReservationStatus::Declined);
    CHECK(book.get_stock("lamp") == 0 && book.get_refunds_due().empty());
}

static void test_simultaneous_requests() {
    for(int round = 0; round < 50; round++) {
        remove_database();
        // Two connections, like two processes
        ReservationBook first(FILENAME, {}, get_now), second(FILENAME, {}, get_now);
        first.set_listing("lamp", 1);
        std::atomic<bool> go { false };
        std::thread a([&] { while(!go) {} first.request("alice", "r", "lamp", 1, "refund_a"); });
        std::thread b([&] { while(!go) {} second.request("bob", "r", "lamp", 1, "refund_b"); });
        go = true;
        a.join(); b.join();
        auto rows = first.get_requests("lamp");
        CHECK(rows.size() == 2 && rows[0].status == ReservationStatus::Held && rows[1].status == ReservationStatus::Queued);
        CHECK(first.get_unquoted().size() == 1);
    }
}

static void test_timeout_moves_to_next() {
    ReservationBook book(FILENAME, {}, get_now);
    book.set_listing("lamp", 1);
    auto a = book.request("alice", "r", "lamp", 1, "refund_a").second;
    auto b = book.request("bob", "r", "lamp", 1, "refund_b").second;
    now += 100000;
    CHECK(book.expire() == 0); // The timer does not run while the buyer has no address
    book.quote(a.id, "address_a", 500);
    now += 1800 + 600;
    CHECK(book.expire() == 0); // Last second
    now += 1;
    CHECK(book.expire() == 1);
    CHECK(status_of(book, a.id) == ReservationStatus::Expired && status_of(book, b.id) == ReservationStatus::Held);
    auto unquoted = book.get_unquoted();
    CHECK(unquoted.size() == 1 && unquoted[0].id == b.id);
    // Alice pays anyway. Bob keeps the item and alice gets her money back
    book.quote(b.id, "address_b", 700);
    book.update_payment("address_a", 500, 0);
    CHECK(book.get_refunds_due().empty()); // Not confirmed, there is nothing to send back yet
    book.update_payment("address_a", 500, 500);
    CHECK(status_of(book, b.id) == ReservationStatus::Held && book.accept_late(a.id) == ReservationError::OutOfStock);
    auto refunds = book.get_refunds_due();
    CHECK(refunds.size() == 1 && refunds[0].refund_address == "refund_a" && refunds[0].get_refund_due() == 500);
    CHECK(book.add_refund(a.id, 501) == ReservationError::InvalidArgument);
    CHECK(book.add_refund(a.id, 500) == ReservationError::Ok && book.get_refunds_due().empty());
    CHECK(book.add_refund(a.id, 500) == ReservationError::InvalidArgument); // Not twice
    // The lamp is free again, but alice already has her money back, so her old payment cannot buy it
    CHECK(book.cancel("bob", "r") == ReservationError::Ok && book.get_available("lamp") == 1);
    CHECK(book.accept_late(a.id) == ReservationError::WrongStatus && book.get_stock("lamp") == 1);
}

static void test_payment_and_timeout_together() {
    for(bool payment_first : { true, false }) {
        remove_database();
        ReservationBook book(FILENAME, {}, get_now);
        book.set_listing("lamp", 1);
        auto a = book.request("alice", "r", "lamp", 1, "refund_a").second;
        auto b = book.request("bob", "r", "lamp", 1, "refund_b").second;
        book.quote(a.id, "address_a", 500);
        now = book.get(a.id)->expires_at; // Exactly the last second. The payment wins in either order
        if(payment_first) { book.update_payment("address_a", 500, 0); book.expire(); }
        else { book.expire(); book.update_payment("address_a", 500, 0); }
        CHECK(status_of(book, a.id) == ReservationStatus::PaymentSeen && status_of(book, b.id) == ReservationStatus::Queued);
    }
    // Both from different threads, after the deadline. Either is fine, but never both buyers
    int paid = 0, expired = 0;
    for(int round = 0; round < 100; round++) {
        remove_database();
        ReservationBook book(FILENAME, {}, get_now);
        book.set_listing("lamp", 1);
        auto a = book.request("alice", "r", "lamp", 1, "refund_a").second;
        auto b = book.request("bob", "r", "lamp", 1, "refund_b").second;
        book.quote(a.id, "address_a", 500);
        now = book.get(a.id)->expires_at + 1;
        std::atomic<bool> go { false };
        // Give each of them a head start in half of the rounds, or the same thread wins every time
        auto wait = [&](bool behind) { while(!go) {} if(behind) std::this_thread::sleep_for(std::chrono::microseconds(round)); };
        std::thread payment([&] { wait(round % 2 == 0); book.update_payment("address_a", 500, 500); });
        std::thread timer([&] { wait(round % 2 == 1); book.expire(); });
        go = true;
        payment.join(); timer.join();
        bool a_won = (status_of(book, a.id) == ReservationStatus::Paid && status_of(book, b.id) == ReservationStatus::Declined && book.get_refunds_due().empty());
        bool b_won = (status_of(book, a.id) == ReservationStatus::Expired && status_of(book, b.id) == ReservationStatus::Held && book.get_refunds_due().size() == 1);
        CHECK(a_won != b_won);
        a_won ? paid++ : expired++;
    }
    CHECK(paid > 0 && expired > 0); // Otherwise only one order was tested
    std::cout << "payment and timeout together: payment first " << paid << ", timeout first " << expired << "\n";
}

static void test_restart() {
    std::vector<int64_t> ids;
    {
        ReservationBook book(FILENAME, {}, get_now);
        book.set_listing("lamp", 1);
        for(const char* buyer : { "zoe", "alice", "mia", "bob" }) ids.push_back(book.request(buyer, "r", "lamp", 1, "refund").second.id);
        book.quote(ids[0], "address_z", 5000000000000); // 5 XMR does not fit in an int
    }
    now -= 5000; // The clock was set back while the seller was offline
    {
        ReservationBook book(FILENAME, {}, get_now);
        auto rows = book.get_requests("lamp");
        CHECK(rows.size() == 4 && rows[0].buyer_id == "zoe" && rows[1].buyer_id == "alice" && rows[2].buyer_id == "mia" && rows[3].buyer_id == "bob");
        CHECK(rows[0].amount == 5000000000000 && rows[0].pay_address == "address_z" && rows[0].can_pay());
        CHECK(book.request("eve", "r", "lamp", 1, "refund").second.id > ids[3]); // Still behind the others
        // Zoe paid while the seller was offline for a day. The payment is reported before expire()
        now += 86400;
        book.update_payment("address_z", 5000000000000, 0);
        CHECK(book.expire() == 0 && status_of(book, ids[0]) == ReservationStatus::PaymentSeen);
    }
}

static void test_repeated_requests() {
    ReservationBook book(FILENAME, {}, get_now);
    book.set_listing("lamp", 5);
    auto first = book.request("alice", "r", "lamp", 2, "refund_a").second;
    auto again = book.request("alice", "r", "lamp", 2, "refund_a").second;
    CHECK(first.id == again.id && book.get_available("lamp") == 3 && book.get_requests("lamp").size() == 1);
    CHECK(book.request("alice", "r", "lamp", 3, "refund_a").first == ReservationError::Conflict);
    CHECK(book.request("alice", "r", "lamp", 2, "refund_x").first == ReservationError::Conflict);
    // An old message that is sent again after the hold is over does not start a new one
    CHECK(book.cancel("bob", "r") == ReservationError::NotFound); // Not bob's request
    CHECK(book.cancel("alice", "r") == ReservationError::Ok && book.cancel("alice", "r") == ReservationError::Ok);
    CHECK(book.request("alice", "r", "lamp", 2, "refund_a").second.status == ReservationStatus::Cancelled && book.get_available("lamp") == 5);
}

static void test_quantity() {
    ReservationBook book(FILENAME, {}, get_now);
    book.set_listing("lamp", 5);
    auto a = book.request("alice", "r", "lamp", 3, "refund").second;
    auto b = book.request("bob", "r", "lamp", 3, "refund").second;
    auto c = book.request("carol", "r", "lamp", 1, "refund").second;
    CHECK(a.status == ReservationStatus::Held && b.status == ReservationStatus::Queued);
    CHECK(c.status == ReservationStatus::Queued && book.get_available("lamp") == 2); // Carol would fit, but bob was first
    CHECK(book.request("dave", "r", "lamp", 6, "refund").first == ReservationError::OutOfStock);
    book.quote(a.id, "address_a", 900);
    book.update_payment("address_a", 900, 900);
    CHECK(status_of(book, b.id) == ReservationStatus::Declined); // Only 2 left, bob wanted 3
    CHECK(status_of(book, c.id) == ReservationStatus::Held && book.get_stock("lamp") == 2 && book.get_available("lamp") == 1);
}

static void test_stock_change() {
    ReservationBook book(FILENAME, {}, get_now);
    book.set_listing("lamp", 2);
    auto a = book.request("alice", "r", "lamp", 2, "refund").second;
    auto b = book.request("bob", "r", "lamp", 1, "refund").second;
    CHECK(book.set_listing("lamp", 1) == ReservationError::WrongStatus && book.get_stock("lamp") == 2); // Alice may be paying
    CHECK(book.set_listing("lamp", 3) == ReservationError::Ok && status_of(book, b.id) == ReservationStatus::Held);
    CHECK(book.decline(a.id) == ReservationError::Ok && book.set_listing("lamp", 1) == ReservationError::Ok);
    CHECK(book.get_available("lamp") == 0);
    auto c = book.request("carol", "r", "lamp", 1, "refund").second;
    CHECK(book.decline(b.id) == ReservationError::Ok && status_of(book, c.id) == ReservationStatus::Held);
    CHECK(book.request("dave", "r", "chair", 1, "refund").first == ReservationError::NotFound);
}

static void test_payments() {
    ReservationBook book(FILENAME, {}, get_now);
    book.set_listing("lamp", 3);
    auto a = book.request("alice", "r", "lamp", 1, "refund").second;
    book.quote(a.id, "address_a", 500);
    // Too little does not stop the timer, the rest does
    book.update_payment("address_a", 499, 499);
    CHECK(status_of(book, a.id) == ReservationStatus::Held);
    book.update_payment("address_a", 500, 499);
    CHECK(status_of(book, a.id) == ReservationStatus::PaymentSeen && book.cancel("alice", "r") == ReservationError::WrongStatus && book.decline(a.id) == ReservationError::WrongStatus);
    // Second transaction is dropped from the mempool
    book.update_payment("address_a", 499, 499);
    CHECK(status_of(book, a.id) == ReservationStatus::Held);
    now = book.get(a.id)->expires_at + 1;
    CHECK(book.expire() == 1 && book.get_refunds_due().size() == 1 && book.get_refunds_due()[0].get_refund_due() == 499);
    // It arrives after all, and there are still lamps
    CHECK(book.accept_late(a.id) == ReservationError::WrongStatus);
    book.update_payment("address_a", 520, 520);
    CHECK(book.accept_late(a.id) == ReservationError::Ok && status_of(book, a.id) == ReservationStatus::Paid && book.get_stock("lamp") == 2);
    CHECK(book.get_refunds_due()[0].get_refund_due() == 20); // Paid too much
    CHECK(book.update_payment("unknown", 1, 1) == ReservationError::NotFound);
    auto b = book.request("bob", "r", "lamp", 1, "refund").second;
    CHECK(book.quote(b.id, "address_a", 500) == ReservationError::Conflict); // One address per hold
}

static void test_limits_and_approval() {
    ReservationConfig config;
    config.manual_approval = true;
    config.max_waiting = 3;
    ReservationBook book(FILENAME, config, get_now);
    book.set_listing("lamp", 2, 2);
    auto a = book.request("alice", "r1", "lamp", 2, "refund").second;
    auto b = book.request("bob", "r1", "lamp", 1, "refund").second;
    CHECK(a.status == ReservationStatus::AwaitingApproval && book.get_available("lamp") == 2); // Free accounts cannot hold anything on their own
    CHECK(book.request("alice", "r2", "lamp", 1, "refund").first == ReservationError::BuyerLimit);
    CHECK(book.request("carol", "r1", "lamp", 1, "refund").first == ReservationError::Ok);
    CHECK(book.request("dave", "r1", "lamp", 1, "refund").first == ReservationError::QueueFull);
    CHECK(book.approve(b.id) == ReservationError::Ok && status_of(book, b.id) == ReservationStatus::Held);
    CHECK(book.approve(b.id) == ReservationError::WrongStatus && book.approve(12345) == ReservationError::NotFound);
    CHECK(book.approve(a.id) == ReservationError::Ok && status_of(book, a.id) == ReservationStatus::Queued);
}

static void test_unsent() {
    int64_t id = 0;
    {
        ReservationBook book(FILENAME, {}, get_now);
        book.set_listing("lamp", 1);
        id = book.request("alice", "r", "lamp", 1, "refund").second.id;
        CHECK(book.get_unsent().empty()); // Nothing to say without an address
        book.quote(id, "address_a", 500);
    } // Seller closes the program before the reply is sent
    ReservationBook book(FILENAME, {}, get_now);
    auto unsent = book.get_unsent();
    CHECK(unsent.size() == 1 && unsent[0].id == id && unsent[0].can_pay());
    book.cancel("alice", "r");
    book.mark_sent(unsent[0]); // Too late, the status is not Held anymore
    CHECK(book.get_unsent().size() == 1);
    book.mark_sent(book.get_unsent()[0]);
    CHECK(book.get_unsent().empty());
    book.request("alice", "r", "lamp", 1, "refund"); // Alice did not get the reply and asks again
    CHECK(book.get_unsent().size() == 1);
}

// Adds up the rows itself instead of trusting get_available()
static bool is_consistent(ReservationBook& book, int stock) {
    int held = 0, sold = 0;
    bool waiting_seen = false, in_order = true;
    for(const auto& row : book.get_requests("lamp")) {
        if(row.status == ReservationStatus::Held || row.status == ReservationStatus::PaymentSeen) held += row.quantity;
        if(row.status == ReservationStatus::Paid) sold += row.quantity;
        // The first in line only waits if there is not enough for it
        if(row.status == ReservationStatus::Queued && !waiting_seen) {
            waiting_seen = true;
            in_order = (row.quantity > book.get_available("lamp"));
        }
    }
    return in_order && held + sold <= stock && book.get_stock("lamp") == stock - sold && book.get_available("lamp") == stock - sold - held;
}

static void random_operation(ReservationBook& book, std::mt19937& random) {
    auto pick = [&](int count) { return static_cast<int>(random() % count); };
    std::string buyer = "buyer" + std::to_string(pick(6));
    std::string request_id = std::to_string(pick(30));
    auto rows = book.get_requests("lamp");
    const Reservation row = rows.empty() ? Reservation() : rows[pick(rows.size())];
    switch(pick(8)) {
        case 0: case 1: case 2: book.request(buyer, request_id, "lamp", 1 + pick(3), "refund"); break;
        case 3: book.cancel(row.buyer_id, row.request_id); break;
        case 4: for(const auto& held : book.get_unquoted()) book.quote(held.id, "address" + std::to_string(held.id), 100); break;
        case 5: book.update_payment(row.pay_address, 100, 0); break;
        case 6: book.update_payment(row.pay_address, 100, pick(2) == 0 ? 100 : 0); break;
        case 7: now += 100; book.expire(); if(pick(4) == 0) book.accept_late(row.id); break;
    }
}

static void test_random_operations(int seeds) {
    const int THREADS = 8, STEPS = 125; // 1000 operations per seed
    int requests = 0, sold = 0, expired = 0;
    for(int seed = 0; seed < seeds; seed++) {
        remove_database();
        // Half of the threads use a second connection
        ReservationBook books[2] = { ReservationBook(FILENAME, {}, get_now), ReservationBook(FILENAME, {}, get_now) };
        const int stock = 20;
        books[0].set_listing("lamp", stock);
        std::atomic<bool> done { false };
        std::atomic<int> oversold { 0 };
        std::thread observer([&] {
            while(!done) {
                int held_or_sold = 0; // From one SELECT, so this is what a buyer could see at that moment
                for(const auto& row : books[1].get_requests("lamp")) {
                    if(row.status == ReservationStatus::Held || row.status == ReservationStatus::PaymentSeen || row.status == ReservationStatus::Paid) held_or_sold += row.quantity;
                }
                if(held_or_sold > stock) oversold++;
            }
        });
        std::vector<std::thread> threads;
        for(int thread = 0; thread < THREADS; thread++) {
            threads.emplace_back([&, thread] {
                std::mt19937 random(seed * 100 + thread);
                for(int step = 0; step < STEPS; step++) random_operation(books[thread % 2], random);
            });
        }
        for(auto& thread : threads) thread.join();
        done = true;
        observer.join();
        CHECK(oversold == 0);
        CHECK(is_consistent(books[0], stock));
        for(const auto& row : books[0].get_requests("lamp")) {
            requests++;
            if(row.status == ReservationStatus::Paid) sold += row.quantity;
            if(row.status == ReservationStatus::Expired) expired++;
        }
    }
    std::cout << "random operations: " << seeds << " x " << THREADS * STEPS << ", " << requests << " requests, " << sold << " of " << seeds * 20 << " units sold, " << expired << " expired\n";
    CHECK(sold > 0 && expired > 0); // Otherwise this test proves nothing
}

#ifndef _WIN32
struct Told { int64_t id; bool paid; }; // What the seller's client was told had been saved

// The seller's program is killed in the middle of its work. Nothing that it was told may be lost or half done
static void test_killed_process() {
    const int ROUNDS = 40, STOCK = 1000;
    std::mt19937 random(1);
    int quotes = 0, sales = 0;
    for(int round = 0; round < ROUNDS; round++) {
        remove_database();
        int channel[2];
        if(pipe(channel) != 0) { CHECK(false); return; }
        pid_t child = fork(); // No connection is open at this point, SQLite does not allow that
        if(child == 0) {
            close(channel[0]);
            ReservationBook book(FILENAME, {}, get_now);
            book.set_listing("lamp", STOCK);
            for(int i = 0; i < STOCK; i++) {
                auto row = book.request("buyer" + std::to_string(i), "r", "lamp", 1, "refund").second;
                if(book.quote(row.id, "address" + std::to_string(row.id), 100) != ReservationError::Ok) break;
                Told told { row.id, false };
                if(write(channel[1], &told, sizeof(told)) != sizeof(told)) break;
                if(i % 2 == 0) continue;
                if(book.update_payment("address" + std::to_string(row.id), 100, 100) != ReservationError::Ok) break;
                told.paid = true;
                if(write(channel[1], &told, sizeof(told)) != sizeof(told)) break;
            }
            for(;;) pause();
        }
        close(channel[1]);
        std::vector<Told> messages;
        Told told;
        const size_t wanted = 1 + random() % 60;
        while(messages.size() < wanted && read(channel[0], &told, sizeof(told)) == sizeof(told)) messages.push_back(told);
        std::this_thread::sleep_for(std::chrono::microseconds(random() % 5000)); // Lands somewhere inside a later call
        kill(child, SIGKILL);
        waitpid(child, nullptr, 0);
        while(read(channel[0], &told, sizeof(told)) == sizeof(told)) messages.push_back(told);
        close(channel[0]);
        CHECK(messages.size() >= wanted);

        ReservationBook book(FILENAME, {}, get_now);
        for(const auto& message : messages) {
            auto row = book.get(message.id);
            CHECK(row && row->pay_address == "address" + std::to_string(message.id) && row->amount == 100);
            if(message.paid) CHECK(row && row->status == ReservationStatus::Paid);
            message.paid ? sales++ : quotes++;
        }
        CHECK(is_consistent(book, STOCK)); // A sale is saved together with the new stock, or not at all
    }
    std::cout << "killed process: " << ROUNDS << " times, " << quotes << " quotes and " << sales << " sales checked afterwards\n";
}
#endif

// Usage: reservation_test [number of random rounds]
int main(int argc, char** argv) {
    auto run = [](void (*test)()) { remove_database(); test(); };
    run(test_two_buyers_one_item);
    run(test_simultaneous_requests);
    run(test_timeout_moves_to_next);
    run(test_payment_and_timeout_together);
    run(test_restart);
    run(test_repeated_requests);
    run(test_quantity);
    run(test_stock_change);
    run(test_payments);
    run(test_limits_and_approval);
    run(test_unsent);
#ifndef _WIN32
    run(test_killed_process);
#endif
    test_random_operations(argc > 1 ? std::atoi(argv[1]) : 5);
    remove_database();
    std::cout << checks << " checks, " << failures << " failed\n";
    return failures == 0 ? 0 : 1;
}
