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
    uint64_t funded = 0;           // exact amount held by the escrow wallet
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
    if (*tx.m_input_sum != terms.funded) return "does not spend exactly the funded amount";
    if (*tx.m_output_sum > *tx.m_input_sum) return "outputs exceed inputs";
    if (tx.m_unlock_time && *tx.m_unlock_time != 0) return "outputs are time-locked";
    if (tx.m_payment_id && tx.m_payment_id->find_first_not_of('0') != std::string::npos) return "unexpected payment id";
    if (tx.m_change_amount && *tx.m_change_amount != 0) return "leaves change behind";

    const uint64_t network_fee = *tx.m_input_sum - *tx.m_output_sum;
    if (network_fee == 0 || network_fee > terms.max_network_fee) return "network fee outside the agreed limit";
    const bool with_arbiter = !terms.arbiter.empty();
    if (with_arbiter && terms.arbiter == terms.payee) return "bad terms: arbiter is the payee";
    const uint64_t arbiter_fee = with_arbiter ? terms.arbiter_fee : 0;
    if (terms.funded <= arbiter_fee || terms.funded - arbiter_fee <= network_fee) return "fees exceed the funded amount";

    std::map<std::string, uint64_t> expected;
    expected[terms.payee] = terms.funded - arbiter_fee - network_fee;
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
    return "";
}

} // namespace escrow_regtest
