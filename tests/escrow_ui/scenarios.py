"""Escrow states shown on the orders page. The state/notice strings follow the
ones produced by EscrowSession::status()."""

ORDER_ID = "6f1c2a9e-3b7d-4c55-9a1e-8d2f4b6c7e90"
ARBITER = "888tNkZrPN6JsEgekjMnABU4TBzc2Dt29EPAvkRxbANsAnjyPbb3iQ1YBRk1UXcdRsiKc9dhwMVgN5S9cQUiyoogDavup3H"
ADDRESS = "5B8s3obCY2ETeQB3GNAGPK2zRGen5UeW1WzegSizVsmf6z5NvM2GLoN6zzk1vHyzGAAfA8pGhuYAeCFZjHAp59jRVQkunGS"
WARNING_22 = ("2-of-2: buyer and seller must both sign. If either side disappears or refuses, "
              "the money stays locked in the escrow address for good.")


def order(role="buyer", option="Escrow", order_id=ORDER_ID, total=1.25):
    return {"id": order_id, "role": role, "status": "New", "created_at": "2026-12-26 16:00:00",
            "total": total, "payment_option": option}


def escrow(role="buyer", mode="2-of-3", stage="active", state="", **extra):
    record = {"order_id": ORDER_ID, "role": role, "mode": mode, "amount": 1.25,
              "arbiter_id": ARBITER if mode == "2-of-3" else "",
              "arbiter_fee": 0.00625 if mode == "2-of-3" else 0.0,
              "stage": stage, "state": state, "address": "", "alarm": "", "error": "",
              "notice": "", "needs_confirmation": False}
    record.update(extra)
    return record


def funded(role, state, **extra):
    extra.setdefault("address", ADDRESS)
    return escrow(role=role, state=state, **extra)


def one(record):
    return {"orders": [order(record["role"] if record["role"] != "arbiter" else "seller")],
            "escrows": [record]}


SCENARIOS = {
    "01_no_escrow_yet": {"orders": [order()], "escrows": []},
    "02_buyer_waits_for_seller": one(escrow(stage="offered")),
    "03_seller_has_offer": one(escrow(role="seller", stage="offered")),
    "04_waiting_for_arbiter": one(escrow(stage="waiting")),
    "05_setup_do_not_pay": one(escrow(state="Creating the shared wallet, waiting for seller, arbiter. Do not pay yet.")),
    "06_ready_to_pay": one(funded("buyer", "Waiting for the deposit")),
    "07_deposit_too_small": one(funded("buyer", "The deposit is too small so far")),
    "08_paid_buyer_can_release": one(funded("buyer", "Paid into escrow. Release the money after the order arrives.")),
    "09_paid_seller": one(funded("seller", "Paid into escrow. Send the order, the buyer releases the money.")),
    "10_releasing": one(funded("seller", "Releasing the money to the seller, waiting for buyer")),
    "11_refunding": one(funded("buyer", "Refunding the buyer, waiting for seller")),
    "12_dispute_buyer": one(funded("buyer", "Dispute open, waiting for the arbiter")),
    "13_dispute_arbiter": one(funded("arbiter", "Dispute open, your decision is needed")),
    "14_ruling_needs_confirm": one(funded("seller", "Releasing the money as the arbiter ruled, but no dispute "
                                          "was opened here. Confirm to accept the arbiter fee.", needs_confirmation=True)),
    "15_broadcasting": one(funded("buyer", "The payout is fully signed and is being sent to the network")),
    "16_settled": one(funded("buyer", "Settled")),
    "17_setup_stopped": one(escrow(state="Stopped during setup. Do not pay. Start a new order.",
                                   alarm="Stopped during setup. Do not pay. Start a new order.",
                                   notice="address_mismatch (seller)")),
    "18_errors": {"orders": [order()], "failure": "unlocked_balance: wallet is not synchronized yet",
                  "escrows": [funded("buyer", "Paid into escrow. Release the money after the order arrives.",
                                     error="cannot open the escrow wallet",
                                     notice="retrying: unlocked_balance")]},
    "19_two_of_two_warning": {"orders": [order(option="Multisig")],
                              "escrows": [funded("buyer", "Waiting for the deposit", mode="2-of-2", notice=WARNING_22)]},
    "20_two_of_two_stalled": {"orders": [order(option="Multisig")],
                              "escrows": [funded("buyer", "Paid into escrow. Release the money after the order arrives. "
                                                 "No progress for a long time. Without the other side the money cannot be moved.",
                                                 mode="2-of-2", notice=WARNING_22 + "; no progress for a while")]},
    "21_long_text": {"orders": [order(total=184467.440737095516), order("seller", order_id=ORDER_ID[::-1])],
                     "escrows": [funded("seller", "Paid into escrow. Send the order, the buyer releases the money.",
                                        notice="; ".join(["conflicting_message (arbiter)"] * 6),
                                        error="std::runtime_error: " + "x" * 300)]},
    "22_empty": {"orders": [], "escrows": []},
}

# EscrowSessionStatus.phase belonging to each state above
PHASES = {
    "05": "key_exchange", "06": "awaiting_deposit", "07": "partly_funded", "08": "funded", "09": "funded",
    "10": "releasing", "11": "refunding", "12": "disputed", "13": "disputed", "14": "ruling",
    "15": "broadcasting", "16": "settled", "17": "halted", "18": "funded", "19": "awaiting_deposit",
    "20": "funded", "21": "funded",
}
for _name, _scenario in SCENARIOS.items():
    for _record in _scenario["escrows"]:
        _record["phase"] = PHASES.get(_name[:2], "")

# A session that reports no phase: only the agreed address can be used
SCENARIOS["23_no_phase_in_setup"] = one(escrow(state="Comparing the escrow address. Do not pay yet."))

# Money buttons that must be clickable; every other button of these names is disabled
MONEY_BUTTONS = ("Approve release", "Request refund", "Open dispute", "Rule for buyer", "Rule for seller",
                 "Cancel pending payout")
ENABLED = {
    "05": [], "06": [], "07": ["Open dispute"],
    "08": ["Approve release", "Open dispute"], "09": ["Request refund", "Open dispute"],
    "10": ["Request refund", "Open dispute", "Cancel pending payout"],
    "11": ["Approve release", "Open dispute", "Cancel pending payout"],
    "12": ["Approve release"], "13": ["Rule for buyer", "Rule for seller"],
    "14": ["Request refund", "Cancel pending payout"], "15": [], "16": [],
    "19": [], "23": [],
}
