"""Four independent GUI accounts per platform, three overlapping confirmation rounds."""
import base64
import json
import re
import socket
import time

import rpc
from funding import distribute, PRICE, OUTPUT, FEE_LIMIT, MISSING, SHORT
from results import BUYERS, FAULTS, check
from send import wallet, pay, atomic
from trade import Trade, Rendezvous, fingerprint, read
from window import Window, wait

ARBITER_FEE = PRICE // 200
DEPTH = 10
ROUND = 45 * 60


def ready(w):
    state = wallet(w)
    if state["synced"] and state["connected"] and state["daemon_synced"] and not state["pending"]:
        return state


def confirmed(txid, deadline):
    def probe():
        try:
            count = rpc.confirmations(txid)
        except rpc.Unavailable:
            # A transient read failure is never a reason to resubmit money.
            return None
        return count if count >= DEPTH else None
    return wait(probe, "ten stagenet confirmations", deadline - time.monotonic(), 20)


def outgoing(state):
    sent = [tx for tx in state["transfers"] if not tx["incoming"]]
    if sent:
        check(len(sent) == 1 and sent[0]["amount"] == PRICE, "Duplicate or incorrect outgoing payment")
        return sent[0]["txid"]


def credit(state, txid, amount):
    return any(t["incoming"] and t["txid"] == txid and t["amount"] == amount
               for t in state["transfers"])


def session_state(blob):
    # The controller stores a base64 JSON envelope around the serialized state.
    # Keep private fields and multisig messages out of all evidence.
    envelope = json.loads(base64.b64decode(blob, validate=True))
    return json.loads(envelope["state"])


class Purchase(Trade):
    def identify(self, stack, first):
        w = self.w
        if self.flow == "arbitration":
            self.configure_arbiter(stack)
        with self.step("identity") as row:
            if not first:
                w.open()
                w.register(extra=True)
            seen = row["wallet_state"] = {}
            def synced():
                state = wallet(w)
                seen.update({k: state[k] for k in ("synced", "connected", "daemon_synced", "pending")})
                return ready(w)
            initial = wait(synced, "new wallet sync before funding", 1500, 4)
            check(initial["unlocked"] == 0 and not initial["transfers"], "Expected an empty fresh wallet")
            self.local = initial["address"]
            remote = self.sync.exchange("address", self.local, seconds=1800)
            check(re.fullmatch("5[1-9A-HJ-NP-Za-km-z]{94}", remote) and remote != self.local,
                  "Missing or repeated counterparty address")
            self.buyer_id, self.seller_id = ((self.local, remote) if self.buyer else (remote, self.local))
            row.update(role=self.role, wallet_digest=fingerprint(self.local))
            if self.arbiter:
                check(wallet(self.arbiter)["address"] == self.arbiter_id, "Unexpected arbitrator")
        self.pause()

    def pause(self):
        for w in (self.arbiter, self.w):
            if w:
                w.close()

    def resume(self, phase, orders=True):
        for w in (self.w, self.arbiter):
            if not w:
                continue
            w.open()
            w.login()
            state = wait(lambda: ready(w), "stagenet wallet sync after login", 480, 4)
            check(state["address"] == (self.local if w is self.w else self.arbiter_id),
                  "Account changed after login")
            if orders and w is self.arbiter:
                w.click("ordersButton")
        self.sync.exchange(phase + "-synced", seconds=1050)
        if orders:
            self.inspect_order(phase + "-order")

    def persisted(self, funded=False, final=False):
        rows = read(self.w.cfg, "escrow.db",
                    "SELECT user_id,terms,session,phase,done FROM escrow_session "
                    "WHERE order_id=? AND buyer_id=? AND stage='active' AND alarm='' AND error=''",
                    (self.order_id, self.buyer_id))
        expected = {self.local}
        if self.arbiter:
            expected.add(self.arbiter_id)
        check({r[0] for r in rows} == expected and len(rows) == len(expected), "Missing escrow session")
        terms = json.loads(rows[0][1])
        arbitration = self.flow == "arbitration"
        check(terms["order_id"] == self.order_id and terms["amount"] == PRICE
              and terms["buyer_id"] == self.buyer_id and terms["seller_id"] == self.seller_id
              and terms["mode"] == ("2of3" if arbitration else "2of2")
              and terms["arbiter_fee"] == (ARBITER_FEE if arbitration else 0)
              and terms["arbiter_id"] == terms["arbiter_fee_address"] == getattr(self, "arbiter_id", ""),
              "Persisted payment terms disagree")
        field = "buyer_refund" if self.buyer else "seller_payout"
        payout = read(self.w.cfg, "escrow.db",
                      "SELECT address FROM escrow_payout WHERE order_id=? AND buyer_id=? AND user_id=?",
                      (self.order_id, self.buyer_id, self.local))
        check(payout == [(terms[field],)] and re.fullmatch("7[1-9A-HJ-NP-Za-km-z]{94}", terms[field]),
              "Payout differs from participant subaddress")
        for user, raw, blob, phase, done in rows:
            state = session_state(blob)
            check(json.loads(raw) == terms and state["address"] == self.destination and not state["halted"],
                  "Changed escrow address or terms")
            if funded:
                check(state["balance"] == PRICE and state["funded"] and phase == "funded",
                      "Escrow did not unlock the exact deposit")
            if final:
                check(phase == "settled" and done and
                      (state["txids"] == [self.receipt] or
                       (arbitration and user == self.buyer_id and not state["txids"])),
                      "Payout hash missing or inconsistent with participant state")
        digest = fingerprint(json.dumps(terms, sort_keys=True))
        check(digest == getattr(self, "terms", digest), "Escrow terms changed across restart")
        return digest

    def status(self, w, role, phase, finished=False):
        cards = w.ask("orders")["cards"]
        if not cards:
            return None
        check(len(cards) == 1 and cards[0]["id"] == self.order_id and cards[0]["role"] == role,
              "Unexpected order in participant history")
        c = cards[0]
        check(not c["alarm"] and not c["needs_confirmation"], "Escrow alarm or unexpected signing request")
        if c["pending"] or c["phase"] != phase or c["finished"] != finished or c["error"]:
            return None
        check(c["stage"] == "active" and c["mode"] == self.mode and atomic(c["amount"]) == PRICE,
              "Incorrect escrow stage, mode or amount")
        if finished:
            check(c["outcome"] == self.outcome, "Incorrect settlement outcome")
        return c

    def participants(self, phase, finished=False):
        for w, role in ((self.w, self.role), (self.arbiter, "arbiter")):
            if w:
                wait(lambda: self.status(w, role, phase, finished), role + " escrow " + phase, 240, 3)

    def buyer_tx(self):
        def observed():
            state = ready(self.w)
            if state:
                check(state["address"] == self.buyer_id, "Buyer wallet changed")
                return outgoing(state)
        return wait(observed, "single outgoing wallet transfer", 300, 3)

    def submit(self, funding):
        with self.step("payment") as row:
            self.resume("pay")
            if self.escrow:
                self.inspect_escrow("reopened")
                self.terms = self.persisted()
                self.sync.agree("terms", self.terms)
                row["terms_digest"] = self.terms
            # Windows owns the only external socket. Establish its baseline
            # before Linux can submit, even when the Windows side is the seller.
            if self.w.side == "windows":
                self.broadcasts = self.ev.rows["stagenet"]["broadcasts"][BUYERS[self.flow]]
                self.baseline = len(self.broadcasts)
            self.sync.exchange("before-transfer")
            txid = None
            if self.buyer:
                state = wallet(self.w)
                check(state["unlocked"] == OUTPUT and credit(state, funding, OUTPUT)
                      and not outgoing(state), "Fresh buyer missing its unlocked distribution output")
                row["dialog"] = pay(self.w, self.destination, PRICE, bool(self.escrow))
                txid = self.buyer_tx()
            remote = self.sync.exchange("payment", txid, seconds=720)
            self.txid = txid if self.buyer else remote
            check(re.fullmatch("[0-9a-f]{64}", self.txid) and self.txid != funding, "Invalid payment hash")
            row.update(txid=self.txid, amount_atomic=PRICE, destination_digest=fingerprint(self.destination),
                       source="buyer history" if self.buyer else "buyer report, awaiting confirmation")
            self.check_broadcast(row)
            self.sync.agree("submitted", [self.txid, row["destination_digest"], self.order])
        if self.flow == "release":
            for fault in FAULTS:
                self.fault(fault)
        self.pause()

    def check_broadcast(self, row):
        if self.w.side == "windows":
            attempts = self.broadcasts[self.baseline:]
            check(len(attempts) == 1, "Expected exactly one buyer broadcast across recovery")
            row.update(broadcast_digest=attempts[0], broadcast_count=len(attempts))

    def check_recovery(self, fault, row):
        if self.buyer:
            check(self.buyer_tx() == self.txid, "Payment changed after " + fault)
        # The address intentionally disappears from the UI as money arrives.
        # Compare the durable session address and converge across a block boundary.
        for attempt in range(5):
            def observe():
                c = self.cards()[0]
                if c["phase"] in ("awaiting_deposit", "funded") and not any(
                        c[k] for k in ("error", "alarm", "pending", "finished", "needs_confirmation")):
                    return c["phase"]
            phase = wait(observe, "post-payment escrow refresh", 180, 3)
            current = [self.persisted(), phase, self.txid]
            if self.sync.exchange(fault + "-phase-" + str(attempt), current, seconds=500) == current:
                self.check_broadcast(row)
                row.update(phase=phase, payment=self.txid, order=self.order["order"])
                return
            time.sleep(8)
        check(False, "Participant disagreement after " + fault)

    @staticmethod
    def decide(w, text):
        w.click(text=text, type="Button", seconds=150)
        w.click(text="Yes, do it", type="Button")
        wait(lambda: not w.find(text="Yes, do it"), "closing " + text)

    def confirm(self, deadline):
        with self.step("confirmation") as row:
            row.update(txid=self.txid, confirmations=confirmed(self.txid, deadline))
            self.resume("confirm")
            self.fee = rpc.fee(self.txid)
            check(0 < self.fee <= FEE_LIMIT, "Unexpected buyer fee")
            if self.buyer:
                check(self.buyer_tx() == self.txid, "Confirmed payment differs from original")
            if self.escrow:
                self.participants("funded")
                self.persisted(funded=True)
            row.update(amount_atomic=PRICE, fee_atomic=self.fee)
            self.sync.agree("confirmed", [self.txid, self.fee, self.order])

        self.outcome = "ruling:seller" if self.flow == "arbitration" else self.flow
        if not self.escrow:
            self.receipt = self.txid
            return
        if self.flow == "arbitration":
            with self.step("dispute"):
                if self.buyer:
                    self.decide(self.w, "Open dispute")
                self.participants("disputed")
                self.sync.exchange("disputed")
        with self.step("decision") as row:
            if self.arbiter:
                self.decide(self.arbiter, "Rule for seller")
            elif self.flow == "release" and self.buyer:
                self.decide(self.w, "Approve release")
            elif self.flow == "refund" and not self.buyer:
                self.decide(self.w, "Request refund")
            # The winner automatically co-signs. Only the winner broadcasts.
            winner = self.buyer == (self.flow == "refund")
            def payout():
                data = read(self.w.cfg, "escrow.db",
                            "SELECT session FROM escrow_session WHERE order_id=? AND buyer_id=? AND user_id=?",
                            (self.order_id, self.buyer_id, self.local))
                state = session_state(data[0][0])
                if state["outcome"] == self.outcome and state["txids"]:
                    check(len(state["txids"]) == 1 and re.fullmatch("[0-9a-f]{64}", state["txids"][0]),
                          "Missing or multiple settlement transactions")
                    return state["txids"][0]
            local = wait(payout, "winner broadcast", 480, 4) if winner else None
            remote = self.sync.exchange("payout", local, seconds=720)
            self.receipt = local if winner else remote
            check(self.receipt != self.txid, "Payout cannot be the deposit")
            row.update(txid=self.receipt, outcome=self.outcome)
            self.sync.agree("ruling", [self.receipt, self.outcome])
        self.pause()

    def finish(self, funding, deadline):
        with self.step("settlement") as row:
            depth = confirmed(self.receipt, deadline)
            if self.escrow:
                self.resume("settle")
                self.participants("settled", True)
                self.persisted(final=True)
            fee = rpc.fee(self.receipt) if self.escrow else 0
            check(not self.escrow or 0 < fee <= FEE_LIMIT, "Invalid payout fee")
            arb_fee = ARBITER_FEE if self.flow == "arbitration" else 0
            received = PRICE - fee - arb_fee
            winner = self.buyer == (self.flow == "refund")
            if winner:
                self.verify_receipt(self.w, received, OUTPUT - PRICE - self.fee if self.buyer else 0)
            if self.arbiter:
                self.verify_receipt(self.arbiter, arb_fee, 0)
                self.arbiter.shot("arbitration.finished")
            row.update(txid=self.receipt, confirmations=depth, outcome=self.outcome, fee_atomic=fee,
                       recipient="buyer" if self.flow == "refund" else "seller",
                       received_atomic=received, arbiter_atomic=arb_fee)
        with self.step("no-duplicate") as row:
            state = ready(self.w)
            check(state and state["address"] == self.local, "Wrong or unsynchronized wallet")
            if self.buyer:
                check(outgoing(state) == self.txid and credit(state, funding, OUTPUT),
                      "Payment disappeared or changed")
            else:
                check(not outgoing(state), "Unexpected seller transfer")
            expected = (OUTPUT - PRICE - self.fee if self.buyer else 0) + (received if winner else 0)
            check(state["unlocked"] == expected and len(state["transfers"]) ==
                  (2 if self.buyer else 0) + int(winner), "Unexpected final wallet balance or history")
            row.update(payment=self.txid, outgoing_count=int(self.buyer), unlocked_atomic=expected)
        with self.step("agreement") as row:
            check(self.mapped("message", self.message_key), "Original message lost")
            if not self.buyer:
                self.inbox()
            self.inspect_order("final")
            state = dict(order=self.order["order"], message=self.message_key, payment=self.txid,
                         payout=self.receipt, outcome=self.outcome, received_atomic=received,
                         terms=getattr(self, "terms", None))
            self.sync.agree("final-state", state)
            row.update(state)
        self.pause()

    def verify_receipt(self, w, amount, change):
        def received():
            state = ready(w)
            return state and credit(state, self.receipt, amount) and state["unlocked"] == amount + change
        wait(received, "exact unlocked recipient credit with matching transaction ID", 240, 4)


def native(w, bridge, sync, stack, seed, wallet_link):
    ev = w.ev
    # The daemon exits two seconds after the last IPC disconnect. Hold one
    # idle connection while rotating GUI identities, well below its 16 slots.
    stack.enter_context(socket.create_connection(("127.0.0.1", 50880), timeout=5))
    trials = []
    for flow, buyer in BUYERS.items():
        account = w
        if trials:
            account = Window(w.side, ev)
            account.binary, account.daemon, account.cfg = w.binary, w.daemon, w.cfg
            account.name += flow.capitalize()
            account.wallet = w.wallet.with_name(account.name + ".keys")
            account.log = w.log.with_name(flow + ".raw")
            stack.callback(account.cleanup)
        trial = Purchase(account, bridge, Rendezvous(sync.folder, w.side, flow + "."), buyer, flow)
        trial.wallet_link = wallet_link
        trial.identify(stack, not trials)
        trials.append(trial)

    with ev.step("funding") as row:
        addresses = [t.buyer_id for t in trials]
        sync.agree("buyers", addresses)
        local = distribute(seed, addresses) if w.side == "linux" else None
        remote = sync.exchange("distribution", local, seconds=1050)
        batch = local or remote
        if "skip" in batch:
            check(batch["skip"] in (MISSING, SHORT), "Invalid funding skip")
            row["skip"] = batch["skip"]
        else:
            check(re.fullmatch("[0-9a-f]{64}", batch["txid"]) and batch["outputs"] == 4
                  and batch["each_atomic"] == OUTPUT and 0 < batch["fee_atomic"] <= FEE_LIMIT,
                  "Invalid funding result")
            row.update(batch)
    if "skip" in batch:
        for name, record in ev.rows.items():
            if name == "unlock" or name == "unique" or name.endswith((
                    ".payment", ".confirmation", ".dispute", ".decision", ".settlement",
                    ".no-duplicate", ".agreement", ".action", ".records")):
                record["reason"] = batch["skip"]
        ev.save()
    del seed
    deadline = time.monotonic() + ROUND
    for trial in trials:
        trial.resume("market", orders=False)
        trial.market(True)
        if trial.flow == "release":
            trial.outage()
        trial.pause()
    if "skip" in batch:
        return
    funding = batch["txid"]
    with ev.step("unlock") as row:
        row.update(txid=funding, confirmations=confirmed(funding, deadline))
    for trial in trials:
        trial.submit(funding)
    deadline = time.monotonic() + ROUND
    for trial in trials:
        trial.confirm(deadline)
        if not trial.escrow:
            trial.finish(funding, deadline)
    deadline = time.monotonic() + ROUND
    for trial in trials:
        if trial.escrow:
            trial.finish(funding, deadline)
    with ev.step("unique") as row:
        ids = [funding] + [t.txid for t in trials] + [t.receipt for t in trials if t.escrow]
        check(len(set(ids)) == 8 and len({t.order_id for t in trials}) == 4,
              "Expected one distribution, four orders, four payments and three payouts")
        if w.side == "windows":
            # One Linux distribution, two payments per side, and three
            # payouts broadcast by the winners (all on Windows).
            logs = ev.rows["stagenet"]["broadcasts"]
            counts = {side: len(set(log)) for side, log in logs.items()}
            check(counts == {"linux": 3, "windows": 5} and len(set(logs["linux"] + logs["windows"])) == 8,
                  "Unexpected number or origin of distinct raw transactions")
            row["distinct_broadcasts"] = counts
        sync.agree("transactions", ids)
        row["transactions"] = ids
