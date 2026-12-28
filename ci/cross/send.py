"""Submit once through the packaged wallet. A dialog is never proof of payment."""
from decimal import Decimal
import re

from results import check
from window import wait


def atomic(value):
    check(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,12})?", value), "Invalid wallet amount")
    return int(Decimal(value) * 10**12)


def wallet(w):
    state = w.ask("wallet")
    check(re.fullmatch("5[1-9A-HJ-NP-Za-km-z]{94}", state["address"]), "Invalid stagenet wallet address")
    state["unlocked"] = atomic(state["unlocked"]) if state["unlocked"] else -1
    for tx in state["transfers"]:
        check(re.fullmatch("[a-f0-9]{64}", tx["txid"]), "Missing wallet transaction ID")
        tx["amount"] = atomic(tx["amount"])
        tx["fee"] = atomic(tx["fee"]) if tx["fee"] else None
    return state


def select(w, label, *queries, optional=False):
    """Use names or labels, never coordinates or a recipient's ordinal position."""
    def locate():
        for query in queries:
            items = w.find(**query)
            check(len(items) <= 1, "Ambiguous payment control: " + label)
            if items:
                return query if items[0]["enabled"] else None
    if optional:
        return locate()
    return wait(locate, "missing or disabled payment control: " + label, 20)


def button(text):
    return dict(type="Button", text=text)


def open_send(w, destination, amount, escrow):
    if escrow:
        w.click(**select(w, "Back up to see the address", button("Back up to see the address")))
        wait(lambda: any(x["filled"] for x in w.find(id="backupText")), "empty escrow backupText", 60)
        w.click(**select(w, "I saved it", button("I saved it")))
        wait(lambda: not w.find(id="backupText"), "escrow backup dialog did not close", 10)

    # Compare the rendered payment instructions with the agreed order first.
    address = select(w, "paymentAddress", dict(id="paymentAddress"), dict(text=destination))
    w.control(**address)
    check(w.find(**dict(address, text=destination)), "Wrong paymentAddress on order")
    total = select(w, "orderAmount", dict(id="orderAmount"), dict(text=amount + " XMR"))
    w.control(**total)
    check(w.find(**dict(total, text=amount + " XMR")), "Wrong orderAmount on order")

    shortcut = select(w, "Open Send", dict(id="paymentSendButton"), dict(id="openSendButton"),
                      dict(id="sendPaymentButton"), dict(id="openWalletSendButton"),
                      button("Open in wallet"), button("Go to Send"), button("Open in Send"),
                      button("Open Send"), button("Send payment"), button("Send"), optional=True)
    if shortcut:
        w.click(**shortcut)
    else:
        w.click(**select(w, "walletButton / Funds", dict(id="walletButton"), button("Funds")))
        w.click(**select(w, "Send tab", dict(id="sendTabButton"), button("Send")))
    return bool(shortcut)


def payment_result(w):
    # The normal Window helper deliberately rejects all modal dialogs.
    # Only interact with the fixed password prompt and payment result.
    prompt = "Please enter your wallet password"
    result = {"Payment sent.": "sent", "The payment may have been sent.": "unknown"}

    def message():
        dialog = w.ask("dialog")
        return dialog["reason"] if dialog["visible"] else None

    def modal(op, label, **query):
        items = w.ask("find", **query)["found"]
        check(len(items) == 1 and items[0]["enabled"] and items[0]["whole"],
              "Missing or ambiguous payment dialog control: " + label)
        if op == "type":
            w.ask(op, value=w.password, **query)
        else:
            w.ask(op, **query)

    reason = wait(message, "Transfer password prompt or payment result", 90)
    if reason == prompt:
        modal("type", "wallet password", password=True)
        modal("click", "OK", **button("OK"))

        def submitted():
            current = message()
            return current if current != prompt else None
        reason = wait(submitted, "payment result after password confirmation", 180)
    check(reason in result, "Transfer rejected or unexpected dialog: " + reason)
    modal("click", "Close", **button("Close"))
    wait(lambda: not message(), "closing payment result", 10)
    return result[reason]


def pay(w, destination, atomic, escrow):
    check(re.fullmatch("5[1-9A-HJ-NP-Za-km-z]{94}", destination)
          and type(atomic) is int and atomic == 10**10, "Unexpected payment destination or amount")
    amount = f"{Decimal(atomic) / 10**12:.12f}".rstrip("0").rstrip(".")
    prefilled = open_send(w, destination, amount, escrow)
    address = select(w, "addressField / Receiver address", dict(id="addressField"),
                     dict(placeholder="Receiver address"))
    value = select(w, "amountField / Amount", dict(id="amountField"), dict(placeholder="Amount"))
    check(not w.find(id="removeRecipientButton"), "Multiple payment recipients")
    if not prefilled:
        for query, data in ((address, destination), (value, amount)):
            check(not w.find(**query)[0]["filled"], "Unexpected existing payment draft")
            w.ask("type", value=data, **w.control(**query))

    submit = select(w, "sendButton / Transfer", dict(id="sendButton"), button("Transfer"))
    state = wallet(w)
    check(state["connected"] and state["synced"] and state["daemon_synced"]
          and state["unlocked"] > atomic and state["address"] != destination, "Wallet not ready for payment")
    check(not state["pending"] and all(tx["incoming"] for tx in state["transfers"]),
          "Buyer already has a pending or outgoing payment")
    check(len(w.find(**address, text=destination)) == 1 and len(w.find(**value, xmr=amount)) == 1,
          "Send page address or amount differs from order")
    w.click(**submit)
    return payment_result(w)
