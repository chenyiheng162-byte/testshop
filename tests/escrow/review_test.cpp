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

static EscrowMessage offer_of(const EscrowTerms& terms) {
    EscrowMessage offer;
    offer.order_id = terms.order_id; offer.type = "offer"; offer.terms_hash = escrow_negotiation_hash(terms);
    offer.payload = escrow_terms_to_json(terms).dump();
    return offer;
}

static EscrowTerms terms_of(const std::string& order_id, const std::string& buyer, EscrowMode mode) {
    EscrowTerms terms;
    terms.order_id = order_id; terms.mode = mode; terms.amount = AMOUNT; terms.created_at = 1;
    terms.buyer_id = buyer; terms.seller_id = "seller"; terms.buyer_refund = "payout-" + buyer;
    if(mode == EscrowMode::TwoOfThree) { terms.arbiter_id = "arbiter"; terms.arbiter_fee_address = "payout-arbiter"; terms.arbiter_fee = FEE; }
    return terms;
}

// Terms that the session would refuse are refused before anybody agrees to them
static void bad_terms() {
    context = "bad terms";
    World world;
    EscrowController& buyer = *world.buyer().escrow;
    const EscrowArbiter market = world.buyer().trusted, greedy { market.id, market.fee_address, 51 };
    check(!buyer.offer("small", 5000000000, EscrowMode::TwoOfTwo, "seller", market, 1).empty(), "less than a network fee");
    check(!buyer.offer("greedy", AMOUNT, EscrowMode::TwoOfThree, "seller", greedy, 1).empty(), "a fee above 0.5%");
    check(buyer.offer("fair", AMOUNT, EscrowMode::TwoOfThree, "seller", market, 1).empty(), "a fee of 0.5%");
    check(buyer.list().size() == 1, "nothing else was stored");

    const auto offered = [&](const std::string& id, const std::function<void(EscrowTerms&)>& change) {
        EscrowTerms terms = terms_of(id, "buyer", EscrowMode::TwoOfThree);
        change(terms);
        world.dht.orders[id] = { { terms.buyer_id, terms.seller_id, terms.amount } };
        deliver(world.dht, *world.buyer().identity, *world.seller().identity, offer_of(terms));
        world.seller().escrow->poll();
        return world.seller().record(id).stage == "offered";
    };
    check(offered("t1", [](EscrowTerms&) {}), "good terms arrive");
    check(!offered("t2", [](EscrowTerms& t) { t.arbiter_fee = t.amount / 100; }), "a fee of 1%");
    check(!offered("t3", [](EscrowTerms& t) { t.amount = 5000000000; t.arbiter_fee = 0; }), "a tiny amount");
    check(!offered("t4", [](EscrowTerms& t) { t.buyer_refund = std::string(106, '4'); }), "an integrated address");
    check(!offered("t5", [](EscrowTerms& t) { t.buyer_refund = t.arbiter_fee_address; }), "one address for two parties");
    check(!offered("t6", [](EscrowTerms& t) { t.arbiter_id = t.seller_id; }), "the seller as arbiter");
    check(!offered("t7", [](EscrowTerms& t) { t.created_at = 0; }), "no date");

    // An accept that the session would refuse does not reach the buyer's terms
    EscrowTerms bad = world.buyer().record("fair").terms;
    bad.seller_payout = bad.buyer_refund;
    EscrowMessage accept;
    accept.order_id = "fair"; accept.type = "accept"; accept.terms_hash = escrow_negotiation_hash(bad);
    accept.payload = json{ {"terms", escrow_terms_to_json(bad)}, {"offer", json::parse(column(world.buyer(), "SELECT offer FROM escrow_session;"))} }.dump();
    deliver(world.dht, *world.seller().identity, *world.buyer().identity, accept);
    buyer.poll();
    check(world.buyer().record("fair").stage == "offered", "a payout address that is the buyer's own");
}

int main() {
    std::cout << std::unitbuf;
    second_accept();
    bad_terms();
    std::cout << checks << " checks, " << failures << " failed\n";
    return failures ? 1 : 0;
}
