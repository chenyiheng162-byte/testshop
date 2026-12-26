#include "escrow_session_adapter.hpp"

#include "../wallet/monero/multisig_wallet.hpp"
#include "escrow_envelope.hpp"

namespace neroshop {

EscrowSessionFactory default_escrow_session_factory(const monero::monero_wallet_full& main_wallet,
    const std::string& directory, bool regtest) {
    EscrowWalletSource source;
    source.open = [&main_wallet, directory, regtest](const EscrowTerms& terms, EscrowRole, bool is_new) -> std::unique_ptr<MultisigWallet> {
        // Order ids come from the network and may repeat. This name is unique for these terms and this user.
        const std::string name = escrow_hash("escrow wallet:" + escrow_negotiation_hash(terms) + ":" + main_wallet.get_primary_address());
        if(!is_new && !MoneroMultisigWallet::exists(directory + "/" + name + ".escrow")) throw EscrowError("escrow_wallet_file_missing");
        return open_escrow_wallet(main_wallet, directory, name, true, regtest);
    };
    source.refresh = [&main_wallet](MultisigWallet& wallet) { // the user may have picked another node
        static_cast<MoneroMultisigWallet&>(wallet).set_daemon(main_wallet.get_daemon_connection());
    };
    return make_escrow_session_factory(std::move(source));
}

}
