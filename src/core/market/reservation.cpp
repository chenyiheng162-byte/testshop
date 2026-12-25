#include "reservation.hpp"

#include <algorithm>
#include <chrono>
#include <stdexcept>

namespace neroshop {

//-----------------------------------------------------------------------------

static std::string to_text(ReservationStatus status) { return std::to_string(static_cast<int>(status)); }

static const std::string WAITING = "(" + to_text(ReservationStatus::AwaitingApproval) + "," + to_text(ReservationStatus::Queued) + ")";
static const std::string UNPAID = "(" + to_text(ReservationStatus::AwaitingApproval) + "," + to_text(ReservationStatus::Queued) + "," + to_text(ReservationStatus::Held) + ")";
static const std::string RESERVED = "(" + to_text(ReservationStatus::Held) + "," + to_text(ReservationStatus::PaymentSeen) + ")";

//-----------------------------------------------------------------------------

int64_t Reservation::get_refund_due() const {
    switch(status) {
        case ReservationStatus::Paid: return std::max<int64_t>(0, confirmed - amount - refunded);
        case ReservationStatus::Expired:
        case ReservationStatus::Cancelled:
        case ReservationStatus::Declined: return std::max<int64_t>(0, confirmed - refunded);
        default: return 0; // Not decided yet
    }
}

//-----------------------------------------------------------------------------

// BEGIN IMMEDIATE takes the write lock before anything is read, so a second process cannot decide on old numbers
class ReservationBook::Transaction {
public:
    explicit Transaction(ReservationBook& book) : book(book) { book.execute("BEGIN IMMEDIATE;"); }
    ~Transaction() { if(!committed) book.database.execute("ROLLBACK;"); }
    void commit() { book.execute("COMMIT;"); committed = true; }
private:
    ReservationBook& book;
    bool committed = false;
};

//-----------------------------------------------------------------------------

ReservationBook::ReservationBook(const std::string& filename, const ReservationConfig& config, Clock clock)
    : database(filename), config(config), clock(clock)
{
    if(!this->clock) {
        this->clock = [] {
            return static_cast<int64_t>(std::chrono::duration_cast<std::chrono::seconds>(std::chrono::system_clock::now().time_since_epoch()).count());
        };
    }
    // With WAL and synchronous = NORMAL, a power failure can undo the last commits. A buyer may already have been told to pay by then
    execute("PRAGMA synchronous = FULL;");
    execute("CREATE TABLE IF NOT EXISTS reservation_listings("
        "listing_key TEXT PRIMARY KEY, stock INTEGER NOT NULL, max_per_buyer INTEGER NOT NULL);");
    // AUTOINCREMENT never gives out an id again, so the id is the order of arrival even if the clock is changed
    execute("CREATE TABLE IF NOT EXISTS reservations("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, buyer_id TEXT NOT NULL, request_id TEXT NOT NULL, "
        "listing_key TEXT NOT NULL REFERENCES reservation_listings(listing_key), quantity INTEGER NOT NULL, "
        "refund_address TEXT NOT NULL, status INTEGER NOT NULL, pay_address TEXT UNIQUE, "
        "amount INTEGER NOT NULL DEFAULT 0, pay_by INTEGER NOT NULL DEFAULT 0, expires_at INTEGER NOT NULL DEFAULT 0, "
        "seen INTEGER NOT NULL DEFAULT 0, confirmed INTEGER NOT NULL DEFAULT 0, refunded INTEGER NOT NULL DEFAULT 0, "
        "sent INTEGER NOT NULL DEFAULT 0, UNIQUE(buyer_id, request_id));");
    execute("CREATE INDEX IF NOT EXISTS reservations_by_listing ON reservations(listing_key, status);");
}

//-----------------------------------------------------------------------------

void ReservationBook::execute(const std::string& command, const std::vector<std::string>& args) {
    int result = args.empty() ? database.execute(command) : database.execute_params(command, args);
    if(result != SQLITE_OK) throw std::runtime_error("ReservationBook: " + database.get_error().second);
}

//-----------------------------------------------------------------------------

// The getters in db::Sqlite3 return an int, which is too small for piconero, and they do not report errors
std::vector<Reservation> ReservationBook::select(const std::string& condition, const std::vector<std::string>& args) {
    std::string command = "SELECT id, buyer_id, request_id, listing_key, quantity, refund_address, status, pay_address, "
        "amount, pay_by, expires_at, seen, confirmed, refunded FROM reservations WHERE " + condition + " ORDER BY id;";
    sqlite3_stmt * stmt = nullptr;
    if(sqlite3_prepare_v2(database.get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database.get_handle())));
    }
    for(size_t i = 0; i < args.size(); i++) {
        sqlite3_bind_text(stmt, i + 1, args[i].c_str(), args[i].length(), SQLITE_STATIC);
    }
    auto text = [&](int column) {
        auto value = reinterpret_cast<const char *>(sqlite3_column_text(stmt, column));
        return std::string(value ? value : "");
    };
    std::vector<Reservation> rows;
    int result = SQLITE_OK;
    while((result = sqlite3_step(stmt)) == SQLITE_ROW) {
        Reservation row;
        row.id = sqlite3_column_int64(stmt, 0);
        row.buyer_id = text(1);
        row.request_id = text(2);
        row.listing_key = text(3);
        row.quantity = sqlite3_column_int(stmt, 4);
        row.refund_address = text(5);
        row.status = static_cast<ReservationStatus>(sqlite3_column_int(stmt, 6));
        row.pay_address = text(7);
        row.amount = sqlite3_column_int64(stmt, 8);
        row.pay_by = sqlite3_column_int64(stmt, 9);
        row.expires_at = sqlite3_column_int64(stmt, 10);
        row.seen = sqlite3_column_int64(stmt, 11);
        row.confirmed = sqlite3_column_int64(stmt, 12);
        row.refunded = sqlite3_column_int64(stmt, 13);
        rows.push_back(row);
    }
    sqlite3_finalize(stmt);
    if(result != SQLITE_DONE) throw std::runtime_error("sqlite3_step: " + std::string(sqlite3_errmsg(database.get_handle())));
    return rows;
}

//-----------------------------------------------------------------------------

std::optional<Reservation> ReservationBook::find(int64_t id) {
    auto rows = select("id = ?1", { std::to_string(id) });
    if(rows.empty()) return std::nullopt;
    return rows.front();
}

//-----------------------------------------------------------------------------

// Returns -1 if there is no row
int64_t ReservationBook::get_number(const std::string& command, const std::vector<std::string>& args) {
    sqlite3_stmt * stmt = nullptr;
    if(sqlite3_prepare_v2(database.get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
        throw std::runtime_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database.get_handle())));
    }
    for(size_t i = 0; i < args.size(); i++) {
        sqlite3_bind_text(stmt, i + 1, args[i].c_str(), args[i].length(), SQLITE_STATIC);
    }
    int result = sqlite3_step(stmt);
    int64_t number = (result == SQLITE_ROW) ? sqlite3_column_int64(stmt, 0) : -1;
    sqlite3_finalize(stmt);
    if(result != SQLITE_ROW && result != SQLITE_DONE) throw std::runtime_error("sqlite3_step: " + std::string(sqlite3_errmsg(database.get_handle())));
    return number;
}

//-----------------------------------------------------------------------------

int ReservationBook::get_reserved(const std::string& listing_key) {
    return get_number("SELECT COALESCE(SUM(quantity), 0) FROM reservations WHERE listing_key = ?1 AND status IN " + RESERVED + ";", { listing_key });
}

//-----------------------------------------------------------------------------

void ReservationBook::set_status(int64_t id, ReservationStatus status) {
    execute("UPDATE reservations SET status = ?1, sent = 0 WHERE id = ?2;", { to_text(status), std::to_string(id) });
}

//-----------------------------------------------------------------------------

void ReservationBook::finish_sale(const Reservation& reservation) {
    set_status(reservation.id, ReservationStatus::Paid);
    execute("UPDATE reservation_listings SET stock = stock - ?1 WHERE listing_key = ?2;", { std::to_string(reservation.quantity), reservation.listing_key });
}

//-----------------------------------------------------------------------------

void ReservationBook::promote(const std::string& listing_key) {
    int stock = get_number("SELECT stock FROM reservation_listings WHERE listing_key = ?1;", { listing_key });
    int available = stock - get_reserved(listing_key);
    bool blocked = false;
    for(const auto& row : select("listing_key = ?1 AND status IN " + WAITING, { listing_key })) {
        if(row.quantity > stock) {
            set_status(row.id, ReservationStatus::Declined); // Sold out, waiting longer will not help
        } else if(row.status == ReservationStatus::Queued && !blocked) {
            if(row.quantity <= available) {
                available -= row.quantity;
                set_status(row.id, ReservationStatus::Held);
            } else {
                blocked = true; // A smaller request must not overtake a larger one that came first
            }
        }
    }
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::set_listing(const std::string& listing_key, int stock, int max_per_buyer) {
    if(listing_key.empty() || stock < 0 || max_per_buyer < 0) return ReservationError::InvalidArgument;
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    if(stock < get_reserved(listing_key)) return ReservationError::WrongStatus; // Those buyers may be paying right now. Decline them first
    execute("INSERT INTO reservation_listings (listing_key, stock, max_per_buyer) VALUES (?1, ?2, ?3) "
        "ON CONFLICT(listing_key) DO UPDATE SET stock = excluded.stock, max_per_buyer = excluded.max_per_buyer;",
        { listing_key, std::to_string(stock), std::to_string(max_per_buyer) });
    promote(listing_key);
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

int ReservationBook::get_stock(const std::string& listing_key) {
    std::lock_guard<std::mutex> lock(mutex);
    return std::max<int64_t>(0, get_number("SELECT stock FROM reservation_listings WHERE listing_key = ?1;", { listing_key }));
}

//-----------------------------------------------------------------------------

int ReservationBook::get_available(const std::string& listing_key) {
    std::lock_guard<std::mutex> lock(mutex);
    // One statement, so that both numbers are from the same moment
    return std::max<int64_t>(0, get_number("SELECT stock - (SELECT COALESCE(SUM(quantity), 0) FROM reservations WHERE listing_key = ?1 AND status IN " + RESERVED + ") "
        "FROM reservation_listings WHERE listing_key = ?1;", { listing_key }));
}

//-----------------------------------------------------------------------------

std::pair<ReservationError, Reservation> ReservationBook::request(const std::string& buyer_id, const std::string& request_id,
    const std::string& listing_key, int quantity, const std::string& refund_address)
{
    if(buyer_id.empty() || request_id.empty() || refund_address.empty() || quantity < 1) return { ReservationError::InvalidArgument, {} };
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    // The same message can arrive more than once. Answer with what was decided the first time
    auto known = select("buyer_id = ?1 AND request_id = ?2", { buyer_id, request_id });
    if(!known.empty()) {
        const auto& row = known.front();
        bool same = (row.listing_key == listing_key && row.quantity == quantity && row.refund_address == refund_address);
        if(!same) return { ReservationError::Conflict, {} };
        execute("UPDATE reservations SET sent = 0 WHERE id = ?1;", { std::to_string(row.id) }); // Buyer is asking again, so the last answer may be lost
        transaction.commit();
        return { ReservationError::Ok, row };
    }

    int64_t stock = get_number("SELECT stock FROM reservation_listings WHERE listing_key = ?1;", { listing_key });
    if(stock < 0) return { ReservationError::NotFound, {} };
    if(quantity > stock) return { ReservationError::OutOfStock, {} };
    int64_t max_per_buyer = get_number("SELECT max_per_buyer FROM reservation_listings WHERE listing_key = ?1;", { listing_key });
    int64_t asked = get_number("SELECT COALESCE(SUM(quantity), 0) FROM reservations WHERE listing_key = ?1 AND buyer_id = ?2 AND status IN " + UNPAID + ";", { listing_key, buyer_id });
    if(max_per_buyer > 0 && asked + quantity > max_per_buyer) return { ReservationError::BuyerLimit, {} };
    int64_t waiting = get_number("SELECT COUNT(*) FROM reservations WHERE listing_key = ?1 AND status IN " + WAITING + ";", { listing_key });
    if(waiting >= config.max_waiting) return { ReservationError::QueueFull, {} };

    auto status = config.manual_approval ? ReservationStatus::AwaitingApproval : ReservationStatus::Queued;
    execute("INSERT INTO reservations (buyer_id, request_id, listing_key, quantity, refund_address, status) VALUES (?1, ?2, ?3, ?4, ?5, ?6);",
        { buyer_id, request_id, listing_key, std::to_string(quantity), refund_address, to_text(status) });
    int64_t id = sqlite3_last_insert_rowid(database.get_handle());
    promote(listing_key);
    auto row = find(id);
    transaction.commit();
    return { ReservationError::Ok, *row };
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::cancel(const std::string& buyer_id, const std::string& request_id) {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto rows = select("buyer_id = ?1 AND request_id = ?2", { buyer_id, request_id });
    if(rows.empty()) return ReservationError::NotFound;
    const auto& row = rows.front();
    if(row.status == ReservationStatus::Cancelled) return ReservationError::Ok;
    if(row.status > ReservationStatus::Held) return ReservationError::WrongStatus;
    set_status(row.id, ReservationStatus::Cancelled);
    promote(row.listing_key);
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::approve(int64_t id) {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto row = find(id);
    if(!row) return ReservationError::NotFound;
    if(row->status != ReservationStatus::AwaitingApproval) return ReservationError::WrongStatus;
    set_status(id, ReservationStatus::Queued);
    promote(row->listing_key);
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::decline(int64_t id) {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto row = find(id);
    if(!row) return ReservationError::NotFound;
    if(row->status > ReservationStatus::Held) return ReservationError::WrongStatus;
    set_status(id, ReservationStatus::Declined);
    promote(row->listing_key);
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::quote(int64_t id, const std::string& pay_address, int64_t amount) {
    if(pay_address.empty() || amount < 1) return ReservationError::InvalidArgument;
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto row = find(id);
    if(!row) return ReservationError::NotFound;
    if(row->status != ReservationStatus::Held || !row->pay_address.empty()) return ReservationError::WrongStatus;
    if(!select("pay_address = ?1", { pay_address }).empty()) return ReservationError::Conflict;
    int64_t pay_by = clock() + config.hold_seconds;
    execute("UPDATE reservations SET pay_address = ?1, amount = ?2, pay_by = ?3, expires_at = ?4, sent = 0 WHERE id = ?5;",
        { pay_address, std::to_string(amount), std::to_string(pay_by), std::to_string(pay_by + config.grace_seconds), std::to_string(id) });
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::update_payment(const std::string& pay_address, int64_t seen, int64_t confirmed) {
    if(pay_address.empty() || seen < 0 || confirmed < 0) return ReservationError::InvalidArgument;
    seen = std::max(seen, confirmed);
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto rows = select("pay_address = ?1", { pay_address });
    if(rows.empty()) return ReservationError::NotFound;
    const auto& row = rows.front();
    execute("UPDATE reservations SET seen = ?1, confirmed = ?2 WHERE id = ?3;", { std::to_string(seen), std::to_string(confirmed), std::to_string(row.id) });
    if(row.status == ReservationStatus::Held || row.status == ReservationStatus::PaymentSeen) {
        if(confirmed >= row.amount) {
            finish_sale(row);
            promote(row.listing_key); // Tells the others if it is sold out now
        } else if(seen >= row.amount && row.status == ReservationStatus::Held) {
            set_status(row.id, ReservationStatus::PaymentSeen);
        } else if(seen < row.amount && row.status == ReservationStatus::PaymentSeen) {
            set_status(row.id, ReservationStatus::Held); // Dropped from the mempool. The old expires_at counts again
        }
    }
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

int ReservationBook::expire() {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto rows = select("status = " + to_text(ReservationStatus::Held) + " AND expires_at > 0 AND expires_at < CAST(?1 AS INTEGER)", { std::to_string(clock()) });
    for(const auto& row : rows) set_status(row.id, ReservationStatus::Expired);
    for(const auto& row : rows) promote(row.listing_key);
    transaction.commit();
    return rows.size();
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::accept_late(int64_t id) {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto row = find(id);
    if(!row) return ReservationError::NotFound;
    if(row->status != ReservationStatus::Expired || row->seen < row->amount || row->refunded > 0) return ReservationError::WrongStatus;
    int64_t stock = get_number("SELECT stock FROM reservation_listings WHERE listing_key = ?1;", { row->listing_key });
    if(row->quantity > stock - get_reserved(row->listing_key)) return ReservationError::OutOfStock;
    if(row->confirmed >= row->amount) {
        finish_sale(*row);
    } else {
        set_status(id, ReservationStatus::PaymentSeen);
    }
    promote(row->listing_key);
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

ReservationError ReservationBook::add_refund(int64_t id, int64_t amount) {
    std::lock_guard<std::mutex> lock(mutex);
    Transaction transaction(*this);
    auto row = find(id);
    if(!row) return ReservationError::NotFound;
    if(amount < 1 || amount > row->get_refund_due()) return ReservationError::InvalidArgument;
    execute("UPDATE reservations SET refunded = refunded + ?1 WHERE id = ?2;", { std::to_string(amount), std::to_string(id) });
    transaction.commit();
    return ReservationError::Ok;
}

//-----------------------------------------------------------------------------

std::optional<Reservation> ReservationBook::get(int64_t id) {
    std::lock_guard<std::mutex> lock(mutex);
    return find(id);
}

//-----------------------------------------------------------------------------

std::vector<Reservation> ReservationBook::get_requests(const std::string& listing_key) {
    std::lock_guard<std::mutex> lock(mutex);
    return select("listing_key = ?1", { listing_key });
}

//-----------------------------------------------------------------------------

std::vector<Reservation> ReservationBook::get_unquoted() {
    std::lock_guard<std::mutex> lock(mutex);
    return select("status = " + to_text(ReservationStatus::Held) + " AND pay_address IS NULL", {});
}

//-----------------------------------------------------------------------------

std::vector<Reservation> ReservationBook::get_unsent() {
    std::lock_guard<std::mutex> lock(mutex);
    // There is nothing useful to say about a hold until there is an address to pay to
    return select("sent = 0 AND NOT (status = " + to_text(ReservationStatus::Held) + " AND pay_address IS NULL)", {});
}

//-----------------------------------------------------------------------------

void ReservationBook::mark_sent(const Reservation& reservation) {
    std::lock_guard<std::mutex> lock(mutex);
    execute("UPDATE reservations SET sent = 1 WHERE id = ?1 AND status = ?2;", { std::to_string(reservation.id), to_text(reservation.status) });
}

//-----------------------------------------------------------------------------

std::vector<Reservation> ReservationBook::get_refunds_due() {
    std::lock_guard<std::mutex> lock(mutex);
    auto rows = select("confirmed > refunded", {});
    rows.erase(std::remove_if(rows.begin(), rows.end(), [](const Reservation& row) { return row.get_refund_due() == 0; }), rows.end());
    return rows;
}

//-----------------------------------------------------------------------------

std::string get_reservation_status_as_string(ReservationStatus status) {
    switch(status) {
        case ReservationStatus::AwaitingApproval: return "Awaiting Approval";
        case ReservationStatus::Queued: return "Queued";
        case ReservationStatus::Held: return "Held";
        case ReservationStatus::PaymentSeen: return "Payment Seen";
        case ReservationStatus::Paid: return "Paid";
        case ReservationStatus::Expired: return "Expired";
        case ReservationStatus::Cancelled: return "Cancelled";
        case ReservationStatus::Declined: return "Declined";
        default: return "";
    }
}

//-----------------------------------------------------------------------------

}
