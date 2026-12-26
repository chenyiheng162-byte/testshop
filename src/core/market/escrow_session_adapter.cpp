#include "escrow_session_adapter.hpp"

namespace neroshop {

namespace {

class SessionAdapter : public EscrowSessionPort {
public:
    std::unique_ptr<MultisigWallet> wallet; // must outlive the session
    std::unique_ptr<EscrowSession> inner;
    std::function<void(MultisigWallet&)> refresh;

    std::vector<EscrowMessage> start() override { return inner->start(); }
    std::vector<EscrowMessage> resend() override { return inner->resend(); }
    std::vector<EscrowMessage> on_message(const EscrowMessage& m, const std::string& sender) override { return inner->on_message(m, sender); }
    std::vector<EscrowMessage> approve_release() override { return inner->approve_release(); }
    std::vector<EscrowMessage> request_refund() override { return inner->request_refund(); }
    std::vector<EscrowMessage> open_dispute() override { return inner->open_dispute(); }
    std::vector<EscrowMessage> rule_dispute(EscrowRole winner) override { return inner->rule_dispute(winner); }
    std::vector<EscrowMessage> confirm_ruling() override { return inner->confirm_ruling(); }
    std::vector<EscrowMessage> cancel_attempt() override { return inner->cancel_attempt(); }
    std::string serialize() const override { return inner->serialize(); }

    std::vector<EscrowMessage> poll() override {
        if(refresh) refresh(*wallet);
        return inner->poll();
    }

    EscrowSessionStatus status() const override {
        const EscrowStatus s = inner->status();
        EscrowSessionStatus out;
        out.state = s.text;
        out.address = s.deposit_address;
        if(s.phase == EscrowPhase::Halted) out.alarm = s.text;
        const auto add = [&out](const std::string& note) { if(!note.empty()) out.notice += (out.notice.empty() ? "" : "; ") + note; };
        add(s.warning);
        for(const auto& alert : s.alerts) add(alert.code + " (" + alert.from + ")");
        if(!s.last_error.empty()) add("retrying: " + s.last_error);
        out.needs_confirmation = s.needs_confirmation;
        out.finished = s.finished;
        return out;
    }
};

}

EscrowSessionFactory make_escrow_session_factory(EscrowWalletSource wallets, EscrowPolicy policy, EscrowSession::Clock clock) {
    return [wallets, policy, clock](const EscrowTerms& terms, EscrowRole role, const std::string& saved, EscrowPersist persist) {
        validate_escrow_terms(terms, saved.empty() ? policy : EscrowPolicy{ 10000, false, policy.max_network_fee }); // before a wallet file is made
        auto adapter = std::make_unique<SessionAdapter>();
        adapter->wallet = wallets.open(terms, role, saved.empty());
        if(!adapter->wallet) return std::unique_ptr<EscrowSessionPort>();
        adapter->refresh = wallets.refresh;
        adapter->inner = saved.empty()
            ? std::make_unique<EscrowSession>(terms, role, *adapter->wallet, std::move(persist), policy, clock)
            : EscrowSession::restore(saved, terms, role, *adapter->wallet, std::move(persist), policy, clock); // with the rules stored in `saved`
        return std::unique_ptr<EscrowSessionPort>(std::move(adapter));
    };
}

}
