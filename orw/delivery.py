"""Independent on-disk and wallet evidence. Never drive an order through SQL."""
from contextlib import closing
import hashlib
import json
import sqlite3

from lab import jrpc, need, wallet


def database(person, filename):
    path = person.cfg / 'datastore' / filename
    return closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=8))


def order_hash(buyer, seller, oid, price):
    # As in order_seal::signed_text, omit only the signature. These fixtures
    # have exact prices (0.5 and zero), no locale-dependent rendering.
    with database(buyer, 'client.sqlite3') as db:
        (value,), = db.execute('SELECT value FROM my_order WHERE order_id=? AND user_id=?',
                               (oid, buyer.address))
    order = json.loads(value)
    need(order.pop('signature') and order['id'] == oid and order['customer_id'] == buyer.address
         and order['total_piconero'] == price and order['items']
         and all(item['seller_id'] == seller.address for item in order['items']), 'wrong stored purchase')
    canonical = json.dumps(order, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(('neroshop:order:1\n' + canonical).encode()).hexdigest()


class Delivery:
    def __init__(self, buyer, seller, oid, address, price, tx, escrow):
        self.buyer, self.seller, self.oid = buyer, seller, oid
        self.address, self.price, self.tx, self.escrow = address, price, tx, escrow
        self.digest = order_hash(buyer, seller, oid, price)
        self.baseline = None

    def stored(self, p, seq, text, completed):
        user, buyer = p.address, self.buyer.address
        evidence = dict(hash=self.digest, order=self.oid, user=user)
        with database(p, 'escrow.db') as db:
            db.execute('BEGIN')
            rows = db.execute('SELECT seq,tracking,completed FROM order_shipping WHERE user_id=? AND hash=?',
                              (user, self.digest)).fetchall()
            # A direct seller already has the buyer key at revision zero.
            expected = [(seq, text, int(completed and not self.escrow))]
            if not seq and (p is self.buyer or self.escrow):
                expected = []
            need(rows == expected, f'{p.name}: shipment {rows} != {expected}')
            evidence['shipment'] = rows
            if self.escrow:
                (phase, done, summary), = db.execute(
                    'SELECT phase,done,state FROM escrow_session WHERE order_id=? AND buyer_id=? AND user_id=?',
                    (self.oid, buyer, user))
                need((phase, done) == ('settled' if completed else 'funded', int(completed))
                     and (not completed or 'Release to the seller' in summary), f'{phase} {done} {summary}')
                evidence.update(phase=phase, done=done, state=summary)
            else:
                if p is self.buyer:
                    (digest, address), = db.execute(
                        'SELECT hash,address FROM direct_purchase WHERE id=? AND buyer=? AND conflict=0',
                        (self.oid, buyer))
                else:
                    (digest, address), = db.execute(
                        'SELECT hash,address FROM direct_sale WHERE id=? AND buyer=? AND seller=?',
                        (self.oid, buyer, user))
                need((digest, address) == (self.digest, self.address), 'wrong direct payment binding')
                (received, locked), = db.execute(
                    'SELECT received,locked FROM direct_receipt WHERE user_id=? AND hash=? AND address=?',
                    (user, digest, address))
                need((int(received), int(locked)) == (self.price, 0), 'payment changed')
                evidence.update(received=received, locked=locked, address=address)
        return evidence

    def funds(self):
        # No mining or payments between the baseline and the final checkpoint.
        # Read both wallets through independent RPC copies even with a GUI offline.
        snapshot = {}
        for p in (self.buyer, self.seller):
            wallet(p.name, p.words, 1)
            need(jrpc(18090, 'get_address')['address'] == p.address, 'wrong RPC wallet')
            b = jrpc(18090, 'get_balance', {'all_accounts': True})
            txs = jrpc(18090, 'get_transfers', {'in': True, 'out': True, 'pending': True,
                                                 'pool': True, 'failed': True, 'all_accounts': True})
            need(not any(txs.get(k) for k in ('pending', 'pool', 'failed')), 'unexpected transaction')
            history = sorted((k, t['txid'], t['amount']) for k in ('in', 'out') for t in txs.get(k, []))
            amount = b['balance']
            need(b['unlocked_balance'] == amount, p.name + ': locked funds')
            if self.escrow and p is self.buyer:
                need(len(history) == 2 and history[0][0] == 'in' and history[0][2] == 6 * self.price
                     and history[1] == ('out', self.tx, self.price) and 4 * self.price < amount < 5 * self.price,
                     'wrong deposit or change')
            elif not self.escrow and p is self.seller:
                need(amount == self.price and history == [('in', self.tx, self.price)]
                     and txs['in'][0]['address'] == self.address, 'wrong direct credit')
            else:
                need(amount == 0 and not history, p.name + ': unexpected funds')
            snapshot[p.name] = dict(balance=amount, unlocked=b['unlocked_balance'], transfers=history)
        info = jrpc(18081, 'get_info')
        need(info['tx_pool_size'] == 0, 'transaction in pool during shipping')
        snapshot.update(height=info['height'], tip=info['top_block_hash'])
        if self.baseline is None:
            self.baseline = snapshot
        need(snapshot == self.baseline, f'funds or chain changed: {snapshot}')
        return snapshot
