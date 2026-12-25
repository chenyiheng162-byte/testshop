// Two buyers and one seller, one lamp left. No network and no wallet: messages are printed, addresses are made up and the clock is simulated
// Usage: reservation_demo [pay|late]
#include "../src/core/market/reservation.hpp"

#include <cstdio> // std::remove
#include <iostream>

using namespace neroshop;

static const std::string FILENAME = "reservation_demo.sqlite3";
static int64_t now = 0;

static void say(const std::string& who, const std::string& text) {
    std::cout << "[" << now / 60 << " min] " << who << ": " << text << "\n";
}

// What the seller's client would do every few seconds
static void run_seller(ReservationBook& book) {
    book.expire();
    for(const auto& row : book.get_unquoted()) book.quote(row.id, "subaddress-" + std::to_string(row.id), 250000000000);
    for(const auto& row : book.get_unsent()) {
        std::string text = get_reservation_status_as_string(row.status);
        if(row.status == ReservationStatus::Queued) text += ", someone is ahead of you, please don't pay yet";
        if(row.can_pay()) text += ", pay " + std::to_string(row.amount) + " piconero to " + row.pay_address + " before minute " + std::to_string(row.pay_by / 60);
        say("seller -> " + row.buyer_id, text);
        book.mark_sent(row);
    }
    for(const auto& row : book.get_refunds_due()) {
        say("seller", "has to send " + std::to_string(row.get_refund_due()) + " piconero back to " + row.refund_address);
        book.add_refund(row.id, row.get_refund_due());
    }
}

int main(int argc, char** argv) {
    bool late = (argc > 1 && std::string(argv[1]) == "late");
    for(const char* suffix : { "", "-wal", "-shm" }) std::remove((FILENAME + suffix).c_str());
    {
        ReservationBook book(FILENAME, {}, [] { return now; });
        book.set_listing("lamp", 1);
        say("alice", "I want the lamp"); book.request("alice", "1", "lamp", 1, "alice-refund-address");
        say("bob", "I want the lamp"); book.request("bob", "1", "lamp", 1, "bob-refund-address");
        run_seller(book);
        now += 5 * 60;
        say("bob", "I want the lamp (sent again)"); book.request("bob", "1", "lamp", 1, "bob-refund-address");
        run_seller(book);
        say("seller", "closes the program");
    }
    now += 5 * 60;
    ReservationBook book(FILENAME, {}, [] { return now; });
    say("seller", "is back, the listing shows " + std::to_string(book.get_available("lamp")) + " available");
    if(late) {
        now += 35 * 60;
        run_seller(book);
        say("alice", "pays too late");
    } else {
        say("alice", "pays");
    }
    book.update_payment("subaddress-1", 250000000000, 0);
    run_seller(book);
    now += 20 * 60;
    say("network", "alice's payment is confirmed");
    book.update_payment("subaddress-1", 250000000000, 250000000000);
    run_seller(book);
    if(late) {
        say("bob", "pays");
        book.update_payment("subaddress-2", 250000000000, 250000000000);
        run_seller(book);
    }
    say("seller", std::to_string(book.get_stock("lamp")) + " lamps left");
    return 0;
}
