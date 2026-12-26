// What a co-signer checks before it signs a payout that somebody else proposed.
//
// sign_multisig_tx_hex() signs whatever it is given. Nothing in the wallet knows what the
// parties agreed on, so this comparison is the only thing between a changed address and a
// valid signature. Every number is in piconero.
#pragma once

#include <cstdint>
#include <map>
#include <string>

#include "wallet/monero_wallet_model.h"

namespace escrow_regtest {

struct payout_terms {
    uint64_t amount = 0;           // the agreed deposit; the escrow wallet may hold more
    std::string escrow;            // the only place where change may go
    std::string payee;             // seller on release, buyer on refund
    std::string arbiter;           // empty: no arbiter output (2-of-2)
    uint64_t arbiter_fee = 0;      // fixed when the order was agreed
    uint64_t max_network_fee = 0;  // the payee pays the network fee, up to this
};

// 0.5 %, rounded down. Divides first so a large amount cannot overflow.
inline uint64_t arbiter_fee_for(uint64_t amount) {
    return amount / 1000 * 5 + amount % 1000 * 5 / 1000;
}

// Returns an empty string if the described transaction is exactly the agreed payout,
// otherwise the reason to refuse it.
inline std::string check_payout(const monero::monero_tx_set& set, const payout_terms& terms) {
    if (set.m_txs.size() != 1 || !set.m_txs[0]) return "expected exactly one transaction";
    const monero::monero_tx_wallet& tx = *set.m_txs[0];
    if (!tx.m_input_sum || !tx.m_output_sum || !tx.m_outgoing_transfer) return "incomplete description";
    if (*tx.m_output_sum > *tx.m_input_sum) return "outputs exceed inputs";
    if (tx.m_unlock_time && *tx.m_unlock_time != 0) return "outputs are time-locked";
    if (tx.m_payment_id && tx.m_payment_id->find_first_not_of('0') != std::string::npos) return "unexpected payment id";

    // Anybody who knows the escrow address can send a little extra to it, and the wallet may
    // then spend that output too. Refusing all change would let such a deposit block every
    // payout, so change is fine if it stays in escrow and the agreed amounts are untouched.
    const uint64_t change = tx.m_change_amount ? *tx.m_change_amount : 0;
    if (change != 0 && (terms.escrow.empty() || !tx.m_change_address || *tx.m_change_address != terms.escrow)) return "change does not return to the escrow";

    const uint64_t network_fee = *tx.m_input_sum - *tx.m_output_sum;
    if (network_fee == 0 || network_fee > terms.max_network_fee) return "network fee outside the agreed limit";
    const bool with_arbiter = !terms.arbiter.empty();
    if (with_arbiter && terms.arbiter == terms.payee) return "bad terms: arbiter is the payee";
    const uint64_t arbiter_fee = with_arbiter ? terms.arbiter_fee : 0;
    if (terms.amount <= arbiter_fee || terms.amount - arbiter_fee <= network_fee) return "fees exceed the agreed amount";

    std::map<std::string, uint64_t> expected;
    expected[terms.payee] = terms.amount - arbiter_fee - network_fee;
    if (with_arbiter) expected[terms.arbiter] = arbiter_fee;

    std::map<std::string, uint64_t> actual;
    for (const auto& destination : tx.m_outgoing_transfer->m_destinations) {
        if (!destination || !destination->m_address || !destination->m_amount) return "incomplete destination";
        if (!actual.emplace(*destination->m_address, *destination->m_amount).second) return "duplicate destination";
    }
    for (const auto& entry : actual) {
        const auto match = expected.find(entry.first);
        if (match == expected.end()) return "pays an address that was not agreed";
        if (match->second != entry.second) return "pays a different amount than agreed";
    }
    if (actual.size() != expected.size()) return "an agreed output is missing";
    if (*tx.m_input_sum - terms.amount != change) return "inputs do not match the agreed amount plus change";
    return "";
}

} // namespace escrow_regtest
