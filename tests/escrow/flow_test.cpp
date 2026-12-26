// Whole orders, from the offer to the payout, between three complete clients (see lab.hpp).
// SIMULATED: wallets and chain (fake_multisig_wallet.hpp). No Monero, no network, no real funds.
//   escrow_flow_test [quick | <part>/<parts>]

#include "lab.hpp"
#include "../fake_multisig_wallet.hpp"

using namespace lab;

static int checks = 0, failures = 0;
static std::string context, files = "escrow-flow-";
static void check(bool ok, const std::string& what) {
    ++checks;
    if(ok) return;
    ++failures;
    std::cout << "FAIL " << context << ": " << what << "\n";
}

static const uint64_t AMOUNT = 1234567890123;

// Like MoneroMultisigWallet: create_payout() and sign() save before they return
class Wallet : public FakeMultisigWallet {
    FakeChain& chain; Power& power; sqlite3 *& database; bool& stored_first;
public:
    Wallet(FakeChain& chain, const std::string& id, Power& power, sqlite3 *& database, bool& stored_first)
        : FakeMultisigWallet(chain, id), chain(chain), power(power), database(database), stored_first(stored_first) {}
    void save() override {
        if(!sqlite3_get_autocommit(database)) stored_first = false; // the state is not on the disk yet
        if(!power.on()) throw std::runtime_error("power cut");
        FakeMultisigWallet::save();
    }
    std::string create_payout(const std::vector<Payout>& payouts, bool subtract) override {
        std::string hex = FakeMultisigWallet::create_payout(payouts, subtract);
        save();
        return hex;
    }
    SignResult sign(const std::string& hex) override {
        SignResult result = FakeMultisigWallet::sign(hex);
        save();
        return result;
    }
    std::vector<std::string> submit(const std::string& hex) override {
        if(!power.on()) throw std::runtime_error("power cut");
        return FakeMultisigWallet::submit(hex);
    }
    PayoutState payout_state(const std::vector<std::string>& txids) override {
        const PayoutState state = FakeMultisigWallet::payout_state(txids);
        return state == PayoutState::Pending ? PayoutState::Final : state; // a minute is a long time here
    }
};

// The controller owns a handle, the wallet itself stays "on the disk"
struct Handle : MultisigWallet {
    Wallet& w; int& open;
    Handle(Wallet& w, int& open) : w(w), open(open) { ++open; }
    ~Handle() override { --open; }
    std::string prepare() override { return w.prepare(); }
    std::string make(const std::vector<std::string>& p, int t) override { return w.make(p, t); }
    std::string exchange(const std::vector<std::string>& p) override { return w.exchange(p); }
    bool ready() const override { return w.ready(); }
    std::string address() const override { return w.address(); }
    std::string export_info() override { return w.export_info(); }
    void import_info(const std::vector<std::string>& p) override { w.import_info(p); }
    uint64_t unlocked_balance() override { return w.unlocked_balance(); }
    uint64_t locked_balance() override { return w.locked_balance(); }
    std::string create_payout(const std::vector<Payout>& p, bool s) override { return w.create_payout(p, s); }
    TxSummary describe(const std::string& h) override { return w.describe(h); }
    SignResult sign(const std::string& h) override { return w.sign(h); }
    std::vector<std::string> submit(const std::string& h) override { return w.submit(h); }
    PayoutState payout_state(const std::vector<std::string>& txids) override { return w.payout_state(txids); }
    void save() override { w.save(); }
};

struct World {
    FakeChain chain;
    Dht dht;
    int open_wallets = 0, opened = 0; // now, and how often
    std::map<std::string, std::unique_ptr<Wallet>> disk; // wallet files
    std::vector<std::unique_ptr<Party>> parties;

    explicit World(const std::vector<std::string>& names = { "buyer", "seller", "arbiter" }) {
        const EscrowArbiter market { "arbiter", "payout-arbiter", 50 };
        for(const std::string& name : names) {
            const size_t index = parties.size();
            EscrowWalletSource source;
            source.open = [this, name, index](const EscrowTerms& terms, EscrowRole, bool is_new) -> std::unique_ptr<MultisigWallet> {
                Party& p = *parties.at(index);
                const std::string file = name + "-" + escrow_negotiation_hash(terms).substr(0, 8);
                auto& wallet = disk[file];
                if(!wallet) {
                    if(!is_new) throw EscrowError("escrow_wallet_file_missing");
                    if(!p.power.on()) throw std::runtime_error("power cut");
                    wallet = std::make_unique<Wallet>(chain, file, p.power, p.database, p.transport.stored_first);
                }
                wallet->reload();
                ++opened;
                return std::make_unique<Handle>(*wallet, open_wallets);
            };
            parties.push_back(std::make_unique<Party>(dht, std::make_unique<Identity>(dht, name), files + name + ".sqlite3",
                make_escrow_session_factory(source, {}, [] { return now; }), market));
        }
    }
    Party& buyer() { return *parties[0]; }
    Party& seller() { return *parties[1]; }
    Party& arbiter() { return *parties[2]; }

    std::string play(Order& order) { return run(order, buyer(), seller(), arbiter(), dht.drop_percent ? 400 : 60); }
    Order order(const std::string& id, EscrowMode mode, Goal goal) {
        return { id, mode, goal, AMOUNT, [this](const std::string& address, uint64_t amount) { chain.deposit(address, amount); } };
    }

    // Everything that was ever sent, as the recipients can read it
    void reveal_all() {
        for(const auto& party : parties) {
            EscrowReassembler parts;
            for(const auto& key : dht.mail[escrow_mailbox(party->identity->id())]) parts.add(key, dht.values[key]);
            for(const auto& [blob, keys] : parts.complete()) {
                const auto text = escrow_open(party->identity->private_key(), party->identity->id(), blob);
                if(!text) continue;
                const EscrowEnvelope e = escrow_envelope_from_json(json::parse(*text));
                if(e.message.type.size() > 3 && e.message.type.substr(e.message.type.size() - 3) == ".tx") chain.reveal(json::parse(e.message.payload)["tx"]);
            }
        }
    }

    void check_money(Goal goal, size_t orders = 1) {
        const uint64_t fee = AMOUNT / 200;
        std::map<std::string, uint64_t> expected;
        if(goal == Goal::Release) expected["payout-seller"] = AMOUNT - chain.fee;
        if(goal == Goal::Refund) expected["payout-buyer"] = AMOUNT - chain.fee;
        if(goal == Goal::RuleForBuyer) expected = { { "payout-buyer", AMOUNT - fee - chain.fee }, { "payout-arbiter", fee } };
        if(goal == Goal::RuleForSeller) expected = { { "payout-seller", AMOUNT - fee - chain.fee }, { "payout-arbiter", fee } };
        check(chain.paid == expected, "exactly the agreed payout");
        check(chain.relayed.size() == orders, "paid once");
        reveal_all();
        check(!chain.nonce_reused(), "no nonce was used for two transactions");
        for(const auto& party : parties) check(party->transport.stored_first, party->file + " stored its state before it changed the wallet or sent anything");
        check(open_wallets == 0, "no escrow wallet stays open after the end");
    }
};

struct Case { const char * name; EscrowMode mode; Goal goal; };
static const Case cases[] = {
    { "2-of-2 release", EscrowMode::TwoOfTwo, Goal::Release },
    { "2-of-2 refund", EscrowMode::TwoOfTwo, Goal::Refund },
    { "2-of-3 release", EscrowMode::TwoOfThree, Goal::Release },
    { "2-of-3 refund", EscrowMode::TwoOfThree, Goal::Refund },
    { "2-of-3 dispute, buyer wins", EscrowMode::TwoOfThree, Goal::RuleForBuyer },
    { "2-of-3 dispute, seller wins", EscrowMode::TwoOfThree, Goal::RuleForSeller },
};

// False if the order ended before the power cut was due
static bool play_once(const Case& test, int party, int cut_at, std::vector<int> * events = nullptr) {
    World world;
    world.dht.orders["order-1"].push_back({ "mallory", "seller", 1 }); // a stranger's record with the same id blocks nothing
    if(party >= 0) world.parties[party]->power.cut_at = world.parties[party]->power.events + cut_at;
    std::vector<int> before;
    for(const auto& p : world.parties) before.push_back(p->power.events);
    Order order = world.order("order-1", test.mode, test.goal);
    const std::string problem = world.play(order);
    check(problem.empty(), problem);
    if(problem.empty()) world.check_money(test.goal);
    if(events) for(size_t i = 0; i < before.size(); ++i) events->push_back(world.parties[i]->power.events - before[i]);
    if(party < 0) std::cout << "  " << test.name << ": " << order.rounds << " rounds, " << world.dht.values.size() << " DHT values\n";
    return party < 0 || world.parties[party]->restarts == 1;
}

int main(int argc, char ** argv) {
    std::cout << std::unitbuf;
    const bool quick = argc > 1 && std::string(argv[1]) == "quick";
    int part = 1, parts = 1, runs = 0;
    if(argc > 1 && !quick && (std::sscanf(argv[1], "%d/%d", &part, &parts) != 2 || parts < 1)) return 2;
    const auto mine = [&] { return ++runs % parts == part % parts; };

    std::cout << "every way an order can end\n";
    std::vector<std::vector<int>> events(std::size(cases));
    for(size_t i = 0; i < std::size(cases); ++i) { context = cases[i].name; play_once(cases[i], -1, 0, &events[i]); }

    std::cout << "power cut before every single database commit, wallet file write, broadcast and DHT put\n";
    int cuts = 0;
    for(size_t i = 0; i < std::size(cases); ++i) for(int party = 0; party < 3; ++party) {
        for(int cut = 1; cut <= events[i][party]; cut += quick ? 7 : 1) {
            if(!mine()) continue;
            ++cuts;
            context = std::string(cases[i].name) + ", party " + std::to_string(party) + ", event " + std::to_string(cut) + "/" + std::to_string(events[i][party]);
            // Keys and nonces are random, so an order takes an event more or less each time. If this one was
            // over too early the same event is tried again, and then the one before it
            bool happened = false;
            for(int attempt = 0; attempt < 12 && !happened; ++attempt) happened = play_once(cases[i], party, attempt < 8 || cut == 1 ? cut : cut - 1);
            check(happened, "the power cut happened");
        }
    }
    std::cout << "  " << cuts << " power cuts\n";

    // One cut is repaired by the message that is read again. The next one can come before the answer is
    // stored, so everybody loses power over and over, mostly after a few steps.
    std::cout << "everybody loses power again and again\n";
    int again = 0;
    for(unsigned seed = 1; seed <= (quick ? 5u : 60u); ++seed) for(const Case& test : cases) {
        if(!mine()) continue;
        context = std::string(test.name) + ", power cuts with seed " + std::to_string(seed);
        World world;
        std::mt19937 random { seed };
        Order order = world.order("order-1", test.mode, test.goal);
        order.after_round = [&] {
            for(auto& p : world.parties) if(!p->power.cut_at) p->power.cut_at = p->power.events + 1 + static_cast<int>(random() % (1 + random() % 60));
        };
        order.after_round();
        const std::string problem = run(order, world.buyer(), world.seller(), world.arbiter(), 900);
        check(problem.empty(), problem);
        if(problem.empty()) world.check_money(test.goal);
        for(auto& p : world.parties) again += p->restarts;
    }
    std::cout << "  " << again << " power cuts\n";

    std::cout << "messages lost, repeated and out of order\n";
    int lost = 0, doubled = 0;
    for(unsigned seed = 1; seed <= (quick ? 3u : 20u); ++seed) for(const Case& test : cases) {
        if(!mine()) continue;
        context = std::string(test.name) + ", seed " + std::to_string(seed);
        World world;
        world.dht.random.seed(seed);
        world.dht.drop_percent = 25;
        Order order = world.order("order-1", test.mode, test.goal);
        const std::string problem = world.play(order);
        check(problem.empty(), problem);
        if(problem.empty()) world.check_money(test.goal);
        lost += world.dht.lost;
        doubled += world.dht.doubled;
    }
    std::cout << "  " << lost << " lost, " << doubled << " repeated\n";

    context = "wallet file";
    {
        World world;
        Order order = world.order("order-1", EscrowMode::TwoOfTwo, Goal::Release);
        order.deposit = [&](const std::string&, uint64_t) {}; // never paid
        run(order, world.buyer(), world.seller(), world.arbiter(), 10);
        check(!order.address.empty(), "the address was shown");
        world.disk.clear();
        world.buyer().restart();
        world.buyer().escrow->poll();
        check(world.buyer().record("order-1").error == "escrow_wallet_file_missing", "a lost wallet file is reported");
        check(world.disk.count("buyer") == 0 && world.open_wallets <= 1, "and not replaced by a new wallet");
    }

    std::cout << checks << " checks, " << failures << " failed\n";
    return failures ? 1 : 0;
}
