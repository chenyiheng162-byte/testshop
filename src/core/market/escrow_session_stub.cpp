// Placeholder: replace with the EscrowSession + monero-cpp wallet factory.
// With no factory the escrow controller refuses every action.

#include "escrow_session_port.hpp"

namespace neroshop {

EscrowSessionFactory default_escrow_session_factory() { return {}; }

}
