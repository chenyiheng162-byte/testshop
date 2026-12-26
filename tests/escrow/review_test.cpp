// What a cheating seller, a stranger or bad luck must not be able to do to an order.
// The parties, wallets and chain are those of flow_test.cpp, with the real EscrowSession.
// SIMULATED: wallets, chain, DHT, signatures and time. No Monero, no network, no real funds.

#define main flow_test_main
#include "flow_test.cpp"
#undef main

static const uint64_t FEE = AMOUNT / 200;

// Signs with `from`'s key and puts the message into `to`'s mailbox
static void deliver(Dht& dht, EscrowIdentity& from, EscrowIdentity& to, const EscrowMessage& message, const std::string& sender_key = "-") {
    EscrowEnvelope e;
    e.message = message;
    e.message.sender_id = from.id();
    e.recipient_id = to.id();
    e.sender_key = sender_key == "-" ? from.public_key() : sender_key;
    e.signature = from.sign(escrow_signing_text(e));
    for(const auto& value : escrow_split(escrow_seal(to.public_key(), to.id(), escrow_envelope_to_json(e).dump()), escrow_mailbox(to.id()), "t", "x")) dht.store(value);
}

static std::string column(Party& party, const std::string& sql) {
    sqlite3_stmt * statement = nullptr;
    if(sqlite3_prepare_v2(party.database, sql.c_str(), -1, &statement, nullptr) != SQLITE_OK) throw std::runtime_error(sqlite3_errmsg(party.database));
    std::string text;
    if(sqlite3_step(statement) == SQLITE_ROW && sqlite3_column_text(statement, 0)) text = reinterpret_cast<const char *>(sqlite3_column_text(statement, 0));
    sqlite3_finalize(statement);
    return text;
}
static int number(Party& party, const std::string& sql) { return std::stoi(column(party, sql)); }

static void rounds(World& world, int count = 6) {
    for(int i = 0; i < count; ++i) { for(auto& party : world.parties) party->escrow->poll(); now += 61; }
}

// Up to the point where the money is in escrow
static Order funded(World& world, EscrowMode mode) {
    Order order = world.order("order-1", mode, Goal::Release);
    world.dht.orders[order.id] = { { "buyer", "seller", AMOUNT } };
    check(world.buyer().escrow->offer(order.id, AMOUNT, mode, "seller", world.buyer().trusted, 1).empty(), "offered");
    rounds(world, 2);
    check(world.seller().escrow->accept(order.id).empty(), "accepted");
    rounds(world, 2);
    if(mode == EscrowMode::TwoOfThree) check(world.arbiter().escrow->accept(order.id).empty(), "the arbiter joined");
    rounds(world);
    order.address = world.buyer().record(order.id).status.address;
    check(!order.address.empty(), "all agree on the address");
    order.deposit(order.address, AMOUNT);
    rounds(world, 3);
    check(contains(world.buyer().record(order.id).status.state, "Paid into escrow"), "paid");
    return order;
}

// The seller signs a second accept with another payout address once the money is in escrow
static void second_accept() {
    for(const Case& test : cases) {
        context = std::string("second accept, ") + test.name;
        World world;
        Order order = funded(world, test.mode);
        order.goal = test.goal;
        const EscrowTerms agreed = world.buyer().record(order.id).terms;
        EscrowTerms other = agreed;
        other.seller_payout = "payout-other";
        EscrowMessage accept;
        accept.order_id = order.id; accept.type = "accept"; accept.terms_hash = escrow_negotiation_hash(other);
        accept.payload = json{ {"terms", escrow_terms_to_json(other)}, {"offer", json::parse(column(world.seller(), "SELECT offer FROM escrow_session;"))} }.dump();
        deliver(world.dht, *world.seller().identity, *world.buyer().identity, accept);
        rounds(world, 2);
        const EscrowRecord r = world.buyer().record(order.id);
        check(r.status.alarm.empty() && !r.finished, "a paid escrow is not stopped");
        check(contains(r.status.notice, "different terms"), "the buyer is told");
        check(escrow_negotiation_hash(r.terms) == escrow_negotiation_hash(agreed), "the terms stay as agreed");
        const std::string problem = world.play(order); // release, refund and dispute all go on
        check(problem.empty(), problem);
        if(problem.empty()) world.check_money(test.goal);
    }
}

int main() {
    std::cout << std::unitbuf;
    second_accept();
    std::cout << checks << " checks, " << failures << " failed\n";
    return failures ? 1 : 0;
}
