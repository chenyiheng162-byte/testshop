#pragma once

#ifndef RESERVATION_HPP_NEROSHOP
#define RESERVATION_HPP_NEROSHOP

#include <cstdint>
#include <functional>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

#include "../database/sqlite3/sqlite3.hpp"

namespace neroshop {

enum class ReservationStatus {
    AwaitingApproval, // Seller has to approve the request by hand first
    Queued, // Someone is ahead of this buyer
    Held, // Units are set aside for this buyer. The buyer may pay once there is a pay_address
    PaymentSeen, // Full amount is in the mempool, so the hold no longer expires
    Paid, // Full amount is confirmed and the units have left the stock
    Expired, // Buyer did not pay in time
    Cancelled, // Cancelled by the buyer
    Declined, // Declined by the seller, or sold out
};

enum class ReservationError {
    Ok,
    NotFound,
    InvalidArgument,
    OutOfStock, // More units than the seller has
    BuyerLimit, // Buyer already asked for as many units as the listing allows
    QueueFull,
    Conflict, // Same request id but different content, or an address that is already in use
    WrongStatus, // Not possible in the current status
};

struct ReservationConfig {
    int64_t hold_seconds = 1800; // Time that the buyer is told
    int64_t grace_seconds = 600; // Extra time for a payment that is still on its way
    int max_waiting = 100; // Requests that can wait per listing
    bool manual_approval = false;
};

struct Reservation {
    int64_t id = 0; // Order of arrival at the seller. This alone decides who is first
    std::string buyer_id;
    std::string request_id; // Chosen by the buyer, unique per buyer
    std::string listing_key;
    int quantity = 0;
    std::string refund_address;
    ReservationStatus status = ReservationStatus::Queued;
    std::string pay_address; // Empty until quote() is called
    int64_t amount = 0; // piconero, never changes after quote()
    int64_t pay_by = 0; // Unix time that the buyer is told
    int64_t expires_at = 0; // pay_by + grace_seconds
    int64_t seen = 0; // piconero received, including the mempool
    int64_t confirmed = 0; // piconero received and confirmed
    int64_t refunded = 0; // piconero that the seller has sent back

    bool can_pay() const { return status == ReservationStatus::Held && !pay_address.empty(); }
    int64_t get_refund_due() const; // Confirmed piconero that does not belong to the seller
};

// Decides on the seller's side who gets an item. It does not touch the wallet or the network.
// Everything is in the database, so a restart does not change anything. Use one file per seller account.
class ReservationBook {
public:
    using Clock = std::function<int64_t()>; // Unix time in seconds

    explicit ReservationBook(const std::string& filename, const ReservationConfig& config = {}, Clock clock = nullptr);

    // stock = units the seller has, including the ones that are held. Fails if that is less than what is held
    ReservationError set_listing(const std::string& listing_key, int stock, int max_per_buyer = 0); // 0 = no limit
    int get_stock(const std::string& listing_key);
    int get_available(const std::string& listing_key); // stock - held, the quantity to show in the listing

    // Buyer's messages. The caller has to verify the signature first and pass the signer as buyer_id
    std::pair<ReservationError, Reservation> request(const std::string& buyer_id, const std::string& request_id,
        const std::string& listing_key, int quantity, const std::string& refund_address);
    ReservationError cancel(const std::string& buyer_id, const std::string& request_id);

    // Seller
    ReservationError approve(int64_t id);
    ReservationError decline(int64_t id);
    ReservationError quote(int64_t id, const std::string& pay_address, int64_t amount); // Allowed once. Starts the timer
    ReservationError accept_late(int64_t id); // Paid too late, but there are still units left
    ReservationError add_refund(int64_t id, int64_t amount);

    // Totals received at an address. After a restart, call this for the payments that came in meanwhile before calling expire()
    ReservationError update_payment(const std::string& pay_address, int64_t seen, int64_t confirmed);
    int expire(); // Call this periodically. Returns the number of expired holds

    std::optional<Reservation> get(int64_t id);
    std::vector<Reservation> get_requests(const std::string& listing_key); // In order of arrival
    std::vector<Reservation> get_unquoted(); // Held, but quote() has not been called yet
    std::vector<Reservation> get_unsent(); // Buyer has not been told about the current status yet
    void mark_sent(const Reservation& reservation); // Ignored if the status has changed since
    std::vector<Reservation> get_refunds_due();
private:
    class Transaction;

    db::Sqlite3 database;
    ReservationConfig config;
    Clock clock;
    std::mutex mutex;

    void execute(const std::string& command, const std::vector<std::string>& args = {});
    std::vector<Reservation> select(const std::string& condition, const std::vector<std::string>& args);
    std::optional<Reservation> find(int64_t id);
    int64_t get_number(const std::string& command, const std::vector<std::string>& args);
    int get_reserved(const std::string& listing_key);
    void set_status(int64_t id, ReservationStatus status);
    void finish_sale(const Reservation& reservation);
    void promote(const std::string& listing_key); // Gives free units to the next in line
};

std::string get_reservation_status_as_string(ReservationStatus status);

}
#endif
