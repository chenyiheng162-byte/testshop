"""One isolated order attempt. Only observers and barriers may use the shared folder."""
from contextlib import closing
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import time

from results import check, put
from send import select
from window import Window, wait, photo


def read(cfg, database, sql, args=()):
    files = list(cfg.rglob(database))
    check(len(files) == 1, "Missing or ambiguous " + database)
    with closing(sqlite3.connect(files[0].as_uri() + "?mode=ro", uri=True, timeout=4)) as db:
        return db.execute(sql, args).fetchall()


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


def order_snapshot(cards, role, method="Multisig"):
    check(len(cards) == 1, "Missing or duplicate order card")
    o = cards[0]
    check(o["role"] == role and o["signed"] is True and o["status"] == "New"
          and o["payment_option"] == method and Decimal(o["total"]) == Decimal("0.01"),
          "Unexpected role, signature, state, method or price")
    check(role != "seller" or o["shipping"] is True, "Seller could not read shipping address")
    if method == "Finalize":
        check(not o["escrow"] and (role == "seller" or o["directMatch"] is True),
              "Direct payment address or amount mismatch")
    return {"order": fingerprint(o["id"]), "total_atomic": 10**10,
            "method": o["payment_option"], "status": o["status"]}


def escrow_snapshot(card, mode="2-of-2"):
    check(card["escrow"] and card["mode"] == mode and card["stage"] == "active"
          and card["phase"] == "awaiting_deposit" and Decimal(card["amount"]) == Decimal("0.01")
          and not any(card[k] for k in ("finished", "pending", "error", "alarm")),
          "No stable unfunded escrow")
    return {k: card[k] for k in ("stage", "mode", "phase", "amount")}


class Rendezvous:
    def __init__(self, folder, side, prefix=""):
        self.prefix = prefix
        self.folder, self.side = folder, side
        self.other = "windows" if side == "linux" else "linux"

    def exchange(self, name, value=True, seconds=210):
        name = self.prefix + name
        path = self.folder / (name + "-" + self.side + ".json")
        check(not path.exists(), "Reused barrier")
        put(path, value)
        other = self.folder / (name + "-" + self.other + ".json")

        def ready():
            check(not (self.folder / ("abort-" + self.other)).exists(), "Other side aborted")
            return other.is_file()
        wait(ready, "other endpoint at " + name, seconds)
        check(other.stat().st_size < 4096, "Oversized barrier")
        return json.loads(other.read_text(encoding="utf8"))

    def agree(self, name, value):
        check(value == self.exchange(name, value), "Endpoint disagreement at " + name)


class Trade:
    title = "CobaltNotebook"
    note = "ConfirmCobaltDelivery"

    def __init__(self, w, peer, barrier, buyer, flow=""):
        self.w, self.ev, self.peer, self.sync = w, w.ev, peer, barrier
        self.buyer = w.side == buyer
        self.role = "buyer" if self.buyer else "seller"
        self.order = self.escrow = None
        self.flow = flow
        self.title += flow.capitalize()
        self.note += flow.capitalize()
        self.method = {"arbitration": "Escrow", "direct": "Finalize"}.get(flow, "Multisig")
        self.mode = "2-of-3" if self.method == "Escrow" else "2-of-2"
        self.arbiter = None

    def step(self, name, capture=None):
        return self.ev.step(self.sync.prefix + name, capture or self.w.shot)

    def configure_arbiter(self, stack):
        # A second packaged GUI on Linux has a distinct wallet and RSA identity.
        # Only its public stagenet address goes through the private barrier.
        w = self.w
        address = None
        if w.side == "linux":
            arb = self.arbiter = Window("linux", self.ev)
            arb.binary, arb.daemon, arb.cfg = w.binary, w.daemon, w.cfg
            arb.name = "BetaArbiter"
            arb.wallet = w.wallet.parent / (arb.name + ".keys")
            arb.log = Path("arbiter.raw").absolute()
            stack.callback(arb.cleanup)
            with self.step("arbiter-account", arb.shot):
                before = set((w.cfg / "keys").glob("*.pub"))
                arb.open()
                arb.register(extra=True)
                added = set((w.cfg / "keys").glob("*.pub")) - before
                check(len(added) == 1, "Missing distinct arbiter account")
                address = added.pop().stem
        with self.step("arbiter-config", w.shot):
            remote = self.sync.exchange("arbiter", address)
            if w.side == "windows":
                address = remote
            check(isinstance(address, str) and re.fullmatch("5[1-9A-HJ-NP-Za-km-z]{94}", address),
                  "Missing stagenet arbiter address")
            self.arbiter_id = address
            w.close()
            if self.arbiter:
                self.arbiter.close()
            settings = w.cfg / "settings.json"
            shutil.copyfile(settings, w.cfg / "before-arbiter.json")
            config = json.loads(settings.read_text(encoding="utf8"))
            config.update(experimental_escrow=True, escrow_arbiter={"id": address, "fee_address": address})
            put(settings, config)
            check(json.loads(settings.read_text(encoding="utf8")) == config, "Arbiter configuration lost")
            w.open()
            w.login()
            if self.arbiter:
                self.arbiter.open()
                self.arbiter.login()
            self.sync.exchange("configured")

    def link(self, recovering=False):
        # One failed lookup makes a node inactive until the 300-second heartbeat.
        # The published packages may also need that heartbeat right after joining.
        wait(self.peer.probe, "peer DHT lookup", 345, 4)
        metrics = self.peer.stats()
        check(metrics["received"] and metrics["sent"] and metrics["roundtrips"]
              and not metrics["error"], "No genuine peer round trip")
        return metrics

    def offer(self):
        w = self.w
        w.click("shopButton")
        w.click(text="Inventory", type="Button")
        w.click("addProductButton")
        w.fill("productNameField", self.title)
        w.click("currencyBox")
        time.sleep(.5)
        choices = w.find(text="XMR")
        check(choices, "XMR option missing")
        w.click(text="XMR", nth=len(choices) - 1)
        w.fill("productPriceField", "0.01")
        w.fill("productQuantityField", "5")
        w.fill("productDescriptionEdit", "Disposable acceptance fixture")
        picture = Path("sample.png").absolute()
        picture.write_bytes(photo())
        w.click("chooseFileButton")
        w.file(picture)
        time.sleep(2)
        w.control("chooseFileButton")
        for option in ("Multisig", "Finalize", "Escrow", "Monero", "Shipping", "Standard"):
            query = dict(type="CheckBox", text=option)
            w.control(**query)
            if not w.find(**query)[0]["checked"]:
                w.click(**query)
            check(w.find(**query)[0]["checked"], "Listing option not selected")
        w.click("listProductButton")
        wait(lambda: not w.find(id="productNameField"), "listing submission", 85)

    def local_key(self, kind):
        rows = read(self.w.cfg, "data.sqlite3", "SELECT key,value FROM hash_table")
        matches = []
        for k, v in rows:
            try:
                record = json.loads(v)
            except (ValueError, TypeError):
                continue
            if isinstance(record, dict) and record.get("metadata") == kind:
                if kind == "listing" and record["product"]["name"] != self.title:
                    continue
                if kind == "message" and ("escrow" in record or
                        (self.flow and record.get("recipient_id") != self.seller_id)):
                    continue
                matches.append(fingerprint(k))
        check(len(matches) == 1, "Missing or duplicate local " + kind)
        return matches[0]

    def mapped(self, kind, digest):
        rows = read(self.w.cfg, "data.sqlite3",
                    "SELECT DISTINCT key FROM mappings WHERE content=?", (kind,))
        return digest in {fingerprint(k) for k, in rows}

    def listing(self):
        w = self.w
        if not self.buyer:
            self.offer()
        local = None if self.buyer else self.local_key("listing")
        other = self.sync.exchange("listing", local)
        self.listing_key = other if self.buyer else local
        if not self.buyer:
            return
        wait(lambda: self.mapped("listing", self.listing_key), "remote listing mapping")
        w.fill("searchField", self.title)
        w.click("searchButton")
        w.click("productImage", seconds=90)
        w.control(id="productTitleText", text=self.title)
        w.click(text="Add to cart")
        wait(self.cart, "matching cart item")

    def cart(self):
        rows = read(self.w.cfg, "client.sqlite3", "SELECT listing_key,quantity FROM cart_item")
        return len(rows) == 1 and fingerprint(rows[0][0]) == self.listing_key and rows[0][1] == 1

    def inbox(self):
        w = self.w
        w.click("neroshopLogoImageButton")
        w.click("messagesButton")
        w.control(id="contentText", text=self.note)
        check(len(w.find(id="contentText", text=self.note)) == 1, "Duplicate conversation entry")

    def message(self):
        w = self.w
        if self.buyer:
            w.click("productSellerLink")
            w.click(text="Message", type="Button")
            w.fill("messageTextArea", self.note)
            w.click(text="Send", type="Button")
            wait(lambda: not w.find(id="messageTextArea"), "message send")
            self.message_key = self.local_key("message")
            self.sync.exchange("message", self.message_key)
        else:
            self.message_key = self.sync.exchange("message", None)
            wait(lambda: self.mapped("message", self.message_key), "message mapping")
            self.inbox()

    def checkout(self, live):
        w = self.w
        w.click("cartButton")
        w.click(text="Proceed to Checkout", seconds=90)
        for i, value in enumerate(["Test Buyer", "1 Sample Road", "", "Testville", "", "00000", "Test"]):
            if value:
                w.fill("editor", value, nth=i)
        w.control(text="Order total")
        if live:
            choice, title = {
                "Escrow": ("payment0", "Escrow with an arbiter"),
                "Multisig": ("payment1", "Escrow without an arbiter"),
                "Finalize": ("payment2", "Pay the seller directly"),
            }[self.method]
            # Only the read-only choice may be refreshed. Submit the order once.
            for attempt in range(6):
                option = select(w, title, dict(id=choice), dict(type="RadioButton", text=title), optional=True)
                if option:
                    break
                if attempt < 5:
                    time.sleep(3)
                    w.click("cartButton")
                    w.click(text="Proceed to Checkout")
            check(option, "Missing or disabled payment choice " + choice + " / " + title)
            w.click(**option)
            if self.method != "Escrow":
                w.click("riskAccepted")
                check(w.find(id="riskAccepted")[0]["checked"], "Required risk acknowledgement missing")
            check(w.find(**option)[0]["checked"], "Unexpected checkout selection")
            self.place = select(w, "placeOrder / Place order", dict(id="placeOrder"),
                                dict(type="Button", text="Place order"))
            return True
        wait(lambda: w.find(has="Connect your wallet to a node first")
             or w.find(has="Wait for your wallet to finish syncing"), "wallet readiness explanation")
        check(not any(x["enabled"] for x in w.find(id="placeOrder")), "Unsafe unready checkout")
        return False

    def cards(self):
        return self.w.ask("orders")["cards"]

    def inspect_order(self, name):
        w = self.w
        w.click("ordersButton")
        w.click(text="Refresh")

        def fetch():
            if any(c["signed"] for c in self.cards()):
                return True
            w.click(text="Refresh")
        wait(fetch, "order card", 90, 4)
        cards = self.cards()
        current = order_snapshot(cards, self.role, self.method)
        check(cards[0]["seller_id"] == self.seller_id and cards[0]["customer_id"] == self.buyer_id,
              "Order parties differ from registered wallets")
        if self.buyer:
            rows = read(w.cfg, "client.sqlite3", "SELECT order_id FROM my_order WHERE user_id=?",
                        (self.buyer_id,))
            check(rows == [(cards[0]["id"],)], "Purchase not uniquely persisted")
        if self.order:
            check(current == self.order, "Order changed across recovery")
        self.sync.agree(name, current)
        self.order_id = cards[0]["id"]
        self.order = current
        return current

    def inspect_escrow(self, name, initial=False):
        w = self.w
        if initial:
            w.click(text="Open escrow (experimental)" if self.buyer else "Accept", type="Button", seconds=120)
            w.click(text="Yes, do it")
            if self.arbiter:
                arb = self.arbiter
                with self.step("arbiter-accept", arb.shot):
                    arb.click("ordersButton")
                    arb.click(text="Accept", seconds=105)
                    arb.click(text="Yes, do it")
                    wait(lambda: not arb.find(text="Yes, do it"), "arbiter decision")
                    wait(lambda: any(card["stage"] == "active" for card in arb.ask("orders")["cards"]),
                         "arbiter acceptance", 100)

        def stable():
            cards = self.cards()
            return (len(cards) == 1 and cards[0]["phase"] == "awaiting_deposit"
                    and cards[0]["address"] and not cards[0]["pending"])
        wait(stable, "unfunded shared wallet", 105, 2)
        cards = self.cards()
        check(order_snapshot(cards, self.role, self.method) == self.order, "Escrow bound to wrong order")
        current = escrow_snapshot(cards[0], self.mode)
        if self.arbiter:
            def arbiter_ready():
                seen = self.arbiter.ask("orders")["cards"]
                if (len(seen) == 1 and seen[0]["phase"] == "awaiting_deposit" and seen[0]["address"]
                        and not seen[0]["pending"]):
                    return seen[0]
            other = wait(arbiter_ready, "arbiter shared wallet", 90)
            check(other["role"] == "arbiter" and other["id"] == cards[0]["id"]
                  and other["address"] == cards[0]["address"] and
                  escrow_snapshot(other, self.mode) == current, "Arbiter disagreement")
            self.arbiter.shot(self.sync.prefix + name + "-arbiter")
        rows = read(w.cfg, "escrow.db",
                    "SELECT order_id,stage,phase,address FROM escrow_session "
                    "WHERE done=0 AND order_id=? AND buyer_id=?", (self.order_id, self.buyer_id))
        check(len(rows) == (2 if self.arbiter else 1) and len(set(rows)) == 1 and
              rows[0][:3] == (cards[0]["id"], current["stage"], current["phase"])
              and rows[0][3], "Missing persisted escrow address or phase")
        self.destination = rows[0][3]
        check(cards[0]["address"] == self.destination,
              "Wallet and persisted escrow address disagree")
        current["address_digest"] = fingerprint(self.destination)
        if self.escrow:
            check(self.escrow == current, "Escrow changed across recovery")
        self.sync.agree(name, current)
        self.escrow = current
        return current

    def outage(self):
        """Needs no funds: cut the market link once and check what was made survives."""
        with self.step("outage.action") as row:
            self.sync.exchange("outage-start")
            self.peer.offline(True)
            try:
                self.sync.exchange("outage-blocked")
                check(self.peer.probe(False), "No observed dropped peer request")
                self.sync.exchange("outage-lost")
            finally:
                self.peer.offline(False)
            self.sync.exchange("outage-recover")
            row["traffic"] = self.link(recovering=True)
            self.sync.exchange("outage-online", seconds=365)
        with self.step("outage.records") as row:
            if self.buyer:
                check(self.mapped("listing", self.listing_key) and self.mapped("message", self.message_key),
                      "Lost listing or sent message")
            else:
                check(self.local_key("listing") == self.listing_key and self.mapped("message", self.message_key),
                      "Lost listing or received message")
                self.inbox()
            self.sync.agree("outage-records", [self.listing_key, self.message_key])
            if self.order:
                row.update(self.inspect_order("outage-order"))

    def fault(self, fault):
        w = self.w
        with self.step(fault + ".action", w.shot) as row:
            self.sync.exchange(fault + "-start")
            if fault == "partition":
                self.peer.offline(True)
                link = self.wallet_link
                link.blocked.set()
                try:
                    self.sync.exchange("blocked")
                    check(self.peer.probe(False), "No observed dropped peer request")
                    check(link.dropped.wait(35), "No actual wallet traffic during partition")
                    row["wallet_rpc_dropped"] = True
                    w.shot("offline")
                    self.sync.exchange("lost")
                finally:
                    link.blocked.clear()
                    self.peer.offline(False)
                check(link.recovered.wait(100), "Wallet RPC did not resume")
                check(not link.broadcast_blocked.is_set(), "Unexpected broadcast during partition")
                row["wallet_rpc_recovered"] = True
                w.recover_wallet()
            elif fault == "restart" or fault == "kill-" + self.role:
                row["exit"] = w.close(force=fault != "restart")
                w.open()
                w.login()
            self.sync.exchange(fault + "-recover")
            row["traffic"] = self.link(recovering=True)
            self.sync.exchange(fault + "-online", seconds=365)
        with self.step(fault + ".records", w.shot) as row:
            if self.buyer:
                check(self.mapped("listing", self.listing_key) and self.mapped("message", self.message_key),
                      "Lost listing or sent message")
            else:
                check(self.local_key("listing") == self.listing_key and self.mapped("message", self.message_key),
                      "Lost listing or received message")
                self.inbox()
            self.sync.agree(fault + "-records", [self.listing_key, self.message_key])
            self.inspect_order(fault + "-order")
            self.check_recovery(fault, row)

    def market(self, live):
        w = self.w
        with self.step("listing"):
            self.listing()
            self.sync.exchange("cart")
        with self.step("message"):
            self.message()
            self.sync.exchange("mail")
        if self.buyer:
            with self.step("checkout") as row:
                row["buyer_ready"] = ready = self.checkout(live)
                check(ready == live, "Unexpected checkout readiness")
            self.sync.exchange("checkout", ready)
        else:
            ready = self.sync.exchange("checkout", None)
            check(ready == live, "Buyer checkout readiness mismatch")
        if ready:
            with self.step("order") as row:
                if self.buyer:
                    w.click(**self.place)
                    w.control(text="View orders", seconds=105)
                row.update(self.inspect_order("order"))
            if self.method != "Finalize":
                with self.step("escrow") as row:
                    row.update(self.inspect_escrow("escrow", initial=True))
            else:
                self.destination = self.seller_id
