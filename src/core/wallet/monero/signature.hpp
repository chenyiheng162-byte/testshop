#pragma once

#ifndef MONERO_SIGNATURE_HPP_NEROSHOP
#define MONERO_SIGNATURE_HPP_NEROSHOP

#include <type_traits>

namespace neroshop {

// True if the owner of the spend key signed. wallet2 also calls a signature good that was made with
// the view key, which auditors and watch-only wallets have, and the old format that does not say which
// key was used. `Result` is monero::monero_message_signature_result.
template<typename Result> bool is_spend_key_signature(const Result& result) {
    using Type = std::decay_t<decltype(result.m_signature_type)>;
    return result.m_is_good && !result.m_is_old && result.m_version == 2 && result.m_signature_type == Type::SIGN_WITH_SPEND_KEY;
}

}
#endif
