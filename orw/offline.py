"""Offline regression tests for the acceptance scripts. No Qt, daemon or network."""
import ast
import builtins
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import symtable
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PRICE = 500_000_000_000
ADDRESS = '8' + 'x' * 94
OID = 'sale-1'


def check_names(path):
    source = path.read_text()
    compile(source, str(path), 'exec')
    root = symtable.symtable(source, str(path), 'exec')
    tables = [root]
    for table in tables:
        tables.extend(table.get_children())
    defined = set(dir(builtins)) | {'__file__', '__name__'}
    for table in tables:
        for symbol in table.get_symbols():
            if symbol.is_global() and (symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()):
                defined.add(symbol.get_name())
    for table in tables:
        for symbol in table.get_symbols():
            if symbol.is_global() and symbol.is_referenced() and symbol.get_name() not in defined:
                raise NameError(f'{path}:{table.get_lineno()} {table.get_name()}: {symbol.get_name()}')
    return sum(isinstance(n, (ast.FunctionDef, ast.Lambda)) for n in ast.walk(ast.parse(source)))


def check_selectors(repo):
    qml = '\n'.join(path.read_text() for path in (repo / 'qml').rglob('*.qml'))
    selectors = {'id': set(), 'obj': set(), 'text': set()}
    for name in ('flows.py', 'lab.py'):
        for node in ast.walk(ast.parse((HERE / name).read_text())):
            if isinstance(node, ast.keyword) and node.arg in selectors and isinstance(node.value, ast.Constant):
                if isinstance(node.value.value, str):
                    selectors[node.arg].add(node.value.value)
    for name in selectors['id']:
        assert re.search(r'\bid:\s*' + re.escape(name) + r'\b', qml), name
    orders = (repo / 'qml/pages/subpages/OrdersPage.qml').read_text()
    for name in selectors['obj']:
        if name.startswith(('roleTab_', 'filterTab_')):
            assert 'objectName: (role ? "roleTab_" : "filterTab_") + modelData.key' in orders
            assert 'key: "' + name.split('_')[1] + '"' in orders, name
        else:
            assert re.search(r'objectName:\s*"' + re.escape(name) + '"', qml), name
    generated = {'', '1', 'Sunlamp', 'Closed (1)', 'Completed (1)', 'Purchases (1)', 'Escrow · 2-of-3'}
    for text in selectors['text'] - generated:
        assert text in qml, text
    for text in ('Mark as shipped', 'Edit tracking', 'I received it', 'Go back', 'Send update',
                 'Confirm receipt', 'Shipped', 'Completed', 'You confirmed delivery.',
                 'The buyer confirmed delivery.', 'Confirm once your order arrives.',
                 'Waiting for the buyer to confirm delivery.', 'Waiting for the buyer to release payment.',
                 'Approve release', '1 needs attention', 'Purchases', 'Sales', 'Closed', '%1 (%2)', 'Escrow · %1'):
        assert text in orders, text
    print('QML selectors', {key: len(vals) for key, vals in selectors.items()})


def schema(repo, table):
    for name in ('order_store.hpp', 'direct_payment.cpp', 'escrow_controller.cpp'):
        source = (repo / 'src/core/market' / name).read_text()
        sql = re.search(r'CREATE TABLE IF NOT EXISTS ' + table + r'\(.*?\);', source, re.S)
        if sql:
            return re.sub(r'"\s*"', '', sql[0])
    raise ValueError(table)


class World:
    def __init__(self, repo, out, mode, fault):
        self.out, self.mode, self.fault = out, mode, fault
        self.escrow = mode == 'S-escrow'
        self.roles = {}
        self.transfers = []
        self.phase = 'awaiting_deposit'
        self.reverse = False
        self.product = ''
        self.pool = 0
        self.history = []
        self.pid = 100
        self.schemas = {t: schema(repo, t) for t in
                        ('my_order', 'order_shipping', 'direct_purchase', 'direct_sale', 'direct_receipt', 'escrow_session')}
        self.order = dict(id=OID, customer_id='buyer', items=[dict(seller_id='seller')], total_piconero=PRICE,
                          total=0.5, shipping_cost=0.0)
        data = json.dumps(self.order, sort_keys=True, separators=(',', ':'))
        self.digest = hashlib.sha256(b'neroshop:order:1\n' + data.encode()).hexdigest()

    def process(self):
        self.pid += 1
        return SimpleNamespace(pid=self.pid, poll=lambda: None)

    def wallet(self, name, *args):
        self.active = name

    def rpc(self, port, method, params=None):
        if method == 'get_info':
            return dict(height=142, tx_pool_size=self.pool, top_block_hash='fixed')
        if method == 'transfer':
            amount = params['destinations'][0]['amount']
            t = dict(txid='tx' + str(len(self.transfers)), address=ADDRESS, amount=amount)
            self.transfers.append(t)
            if not self.escrow:
                for p in self.roles.values():
                    p.persist()
            return dict(amount=amount, tx_hash=t['txid'])
        if method == 'get_address':
            return dict(address=self.active)
        deposit = dict(txid='deposit', amount=PRICE)
        credit = dict(txid='release', amount=PRICE // 200 if self.active == 'arbiter' else PRICE - PRICE // 180)
        incoming, outgoing = [], []
        if self.escrow:
            if self.active == 'buyer':
                incoming, outgoing = self.transfers, [deposit]
            elif self.phase == 'settled':
                incoming = [credit]
        elif self.active == 'seller':
            incoming = self.transfers
        if method == 'get_transfers':
            return {'in': incoming, 'out': outgoing}
        if method == 'get_balance':
            amount = sum(t['amount'] for t in incoming) - sum(t['amount'] + 100 for t in outgoing)
            if self.fault == 'money' and self.roles['seller'].seq:
                amount += 1
            return dict(balance=amount, unlocked_balance=amount)
        raise AssertionError((port, method))

    def settle(self, phase):
        self.phase = phase
        for p in self.roles.values():
            p.persist()


class Window:
    def __init__(self, world, name):
        self.w = world
        world.roles[name] = self
        self.name = self.address = self.words = name
        self.app, self.daemon = world.process(), world.process()
        self.sock = self.offline = self.mail = None
        self.seq, self.tracking, self.done = 0, '', False
        self.dialog = self.focus = self.editor = ''
        self.active = 'buyer'
        self.expanded = self.backed = False
        self.cfg = world.out / name
        self.data = self.cfg / 'datastore'
        self.data.mkdir(parents=True)
        for file, tables in [('client.sqlite3', ['my_order']), ('escrow.db', list(world.schemas)[1:])]:
            with closing(sqlite3.connect(self.data / file)) as db:
                for table in tables:
                    db.execute(world.schemas[table])
                if file == 'client.sqlite3':
                    db.execute('INSERT INTO my_order VALUES(?,?,?)',
                               (OID, name, json.dumps(dict(world.order, signature='test'))))
                db.commit()
        with closing(sqlite3.connect(self.data / 'data.sqlite3')) as db:
            db.execute('CREATE TABLE hash_table(key TEXT, value TEXT)')

    def persist(self):
        w = self.w
        with closing(sqlite3.connect(self.data / 'escrow.db')) as db:
            if w.escrow:
                db.execute('INSERT OR REPLACE INTO escrow_session VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (OID, 'buyer', self.name, 0, 'active', '', '', '', '', 'Release to the seller',
                            ADDRESS, '', '', '', 0, int(w.phase == 'settled'), '', w.phase))
            else:
                if self.name == 'seller':
                    db.execute('INSERT OR REPLACE INTO direct_sale(seller,buyer,id,hash,address) VALUES(?,?,?,?,?)',
                               ('seller', 'buyer', OID, w.digest, ADDRESS))
                else:
                    db.execute('INSERT OR REPLACE INTO direct_purchase(buyer,id,hash,address) VALUES(?,?,?,?)',
                               ('buyer', OID, w.digest, ADDRESS))
                db.execute('INSERT OR REPLACE INTO direct_receipt VALUES(?,?,?,?,?,?)',
                           (self.name, w.digest, ADDRESS, 1, sum(t['amount'] for t in w.transfers), 0))
            if self.seq or (self.name == 'seller' and not w.escrow):
                text = 'wrong' if w.fault == 'db' and self.seq and self.name == 'buyer' else self.tracking
                db.execute('INSERT OR REPLACE INTO order_shipping(user_id,hash,seq,tracking,completed) VALUES(?,?,?,?,?)',
                           (self.name, w.digest, self.seq, text, int(self.done)))
            db.commit()

    def deliver(self, seq, tracking, done):
        for name in ('buyer', 'seller'):
            p = self.w.roles[name]
            if self.w.fault == 'stale' and name == 'buyer' and seq == 2:
                continue
            p.mail = seq, tracking, done
            if p is self:
                self.collect()

    def collect(self):
        if self.mail and not self.offline:
            self.seq, self.tracking, self.done = self.mail
            self.mail = None
            self.persist()

    def start_daemon(self):
        self.w.history.append((self.name, 'daemon'))

    def open(self):
        self.w.history.append((self.name, 'open'))

    def register(self):
        self.w.history.append((self.name, 'register'))

    def sell(self, product, images):
        assert len(images) == 1
        self.w.product = product

    def shutdown(self):
        assert not self.offline
        self.offline = (self.app.pid, self.daemon.pid)
        self.w.history.append((self.name, 'down'))

    def resume(self):
        assert self.offline
        self.offline = None
        self.active = 'buyer'
        self.app, self.daemon = self.w.process(), self.w.process()
        self.w.history.append((self.name, 'up'))
        self.collect()

    def reopen(self, daemon=False):
        if daemon:
            self.shutdown()
            self.resume()

    def shot(self, what):
        self.w.history.append((self.name, what))
        return what

    def grab(self, path):
        self.shot(path.name)

    def escrows(self):
        w = self.w
        return [dict(mode='2-of-3', role=self.name, phase=w.phase, address=ADDRESS, stage='active',
                     order_id=OID, amount='0.5', buyer_id='buyer', arbiter_id='arbiter',
                     finished=w.phase == 'settled', state='Release to the seller', error='', refunded=False)]

    def rows(self):
        w = self.w
        buyer = self.name == 'buyer'
        paid = sum(t['amount'] for t in w.transfers)
        finished = self.done or w.phase == 'settled'
        direct = 'paid' if paid == PRICE else 'partial' if paid else 'ready' if buyer else 'unpaid'
        status = 'completed' if finished else 'shipped' if self.seq else ''
        rows = [dict(id=OID, role=self.name, content_id='fixture', signed=True, direct=direct,
                     total='0.5', payment_option='Escrow' if w.escrow else 'Finalize',
                     pay_amount=str((PRICE - paid) / 1e12) if paid < PRICE else '',
                     pay_address=ADDRESS if paid < PRICE else '', payment_address=ADDRESS,
                     received=str(paid / 1e12), seller_id='seller', customer_id='buyer', items=[{'key': 'test'}],
                     shippingStatus=status, tracking=self.tracking, shippingError='', shippingBusy=False,
                     canReceive=buyer and status == 'shipped' and not w.escrow,
                     canShip=not buyer and not finished)]

        if w.reverse:
            rows.append(dict(id='control', role='buyer' if self.name == 'seller' else 'seller',
                             signed=True, total='0.5', payment_option='Finalize', seller_id='buyer',
                             customer_id='seller', direct='ready' if self.name == 'seller' else 'unpaid'))
        return rows

    def controls(self):
        w, buyer = self.w, self.name == 'buyer'
        row = self.rows()[0]
        status = row['shippingStatus']
        key = self.name + ':' + OID + ('' if buyer else '@buyer') + ':fixture'
        items = []
        def add(text='', **kwargs):
            obj = dict(text=text, shown=True, whole=True, fullyVisible=True, enabled=True, card=key,
                       activeFocus=False, type='Label', highlighted=False)
            obj.update(kwargs)
            items.append(obj)
        def button(text, **kwargs):
            add(text, type='Button', activeFocus=self.focus == text, **kwargs)
        add('Escrow with an arbiter', type='RadioButton', checked=True)
        add('I trust this seller and accept the risk', id='riskAccepted', checked=True)
        add('1', id='cartButtonText')
        add('Add to cart')
        add('Order placed.')
        if w.reverse:
            add('Purchases (1)', obj='roleTab_buyer', checked=True, attention=0)
            add('Sales (1)', obj='roleTab_seller', checked=True, attention=0)
            if w.fault == 'mark' and self.seq:
                add('!', tab='roleTab_buyer')
        if w.escrow:
            add('Escrow · 2-of-3')
            add('Buyer …buyer', obj='orderSubline')
            for t in ('Open escrow (experimental)', 'Accept', 'Back up to see the address' if buyer else 'Back up'):
                button(t)
        badge, headline = {
            'ready': ('Action needed', 'Payment address ready. Check with the seller before you pay.'),
            'unpaid': ('In progress', 'No payment received.'),
            'partial': ('Action needed' if buyer else 'In progress',
                        'Received 0.25 XMR. 0.25 XMR left.' if buyer else 'Partial payment received.'),
            'paid': ('Paid' if buyer else 'Ready to ship', 'Paid in full.' if buyer else 'Paid in full and unlocked.')
        }[row['direct']]
        if w.escrow:
            badge = 'In escrow' if buyer else 'Ready to ship'
            headline = 'Release payment only after your order arrives.' if buyer else 'Payment is in escrow. You can ship the order.'
            if buyer and w.phase == 'funded':
                button('Approve release')
        if status == 'completed':
            badge = 'Completed'
            headline = 'Release to the seller' if w.escrow else ('You confirmed delivery.' if buyer else 'The buyer confirmed delivery.')
            add('Completed (1)', obj='filterTab_completed')
        elif self.seq:
            badge = 'Shipped'
            if w.escrow:
                if not buyer:
                    headline = 'Waiting for the buyer to release payment.'
            else:
                headline = 'Confirm once your order arrives.' if buyer else 'Waiting for the buyer to confirm delivery.'
            if buyer and (not w.escrow or w.fault == 'receipt'):
                button('I received it', highlighted=w.fault == 'primary')
            if not buyer:
                button('Edit tracking')
        elif not buyer:
            button('Mark as shipped')
        if self.seq and (status == 'shipped' or self.expanded):
            add(self.tracking, obj='orderTracking', h=60, contentHeight=40, readOnly=True, fullyVisible=w.fault != 'clip')
        add('Hide details' if self.expanded else 'Details', obj='detailsButton')
        add(badge, id='badgeLabel')
        add(headline, obj='orderHeadline')
        add('1 order', obj='ordersSubtitle')
        payment = buyer and (w.phase == 'awaiting_deposit' and self.backed if w.escrow else row['direct'] != 'paid')
        add(obj='orderCard', showPayment=payment, statusTone='neutral')
        add('Twobox', obj='orderTitle')
        add('0.5 XMR', obj='orderAmount', x=20)
        add(obj='moneroIcon', w=10, x=5)
        add('seller …seller', obj='orderSubline')
        add('No photo')
        if payment:
            add(ADDRESS, obj='paymentAddress')
            add(obj='paymentQr', status=1, source='image://wallet_qr/' + ADDRESS)
            add('Send exactly ' + ('0.5' if w.escrow else row['pay_amount']) + ' XMR once.')
            button('Copy address')
            button('Copy amount')
        if self.dialog == 'ship':
            add('Tracking (optional). Only the buyer can read this update.', id='confirmText')
            add(self.editor, obj='trackingEditor', activeFocus=self.focus == 'editor', valid=True)
            button('Go back')
            button('Send update')
        elif self.dialog == 'receive':
            add('Did your order arrive? Payment is complete. This only tells the seller you received it.', id='confirmText')
            button('Confirm receipt')
        elif self.dialog == 'backup':
            add('x' * 100, id='backupText')
            button('I saved it')
        elif self.dialog:
            add(self.dialog, id='confirmText')
            button('Yes, do it')
        return items

    def find(self, **q):
        assert not self.offline
        self.collect()
        return [x for x in self.controls() if all((v in x['text'] if k == 'has' else x.get(k) == v)
                                                 for k, v in q.items())]

    def wait(self, *args, **q):
        assert self.find(**q), q

    reveal = wait

    def click(self, **q):
        t = q.get('text')
        if q.get('id') in ('searchButton', 'cartButton', 'riskAccepted') or t in (
                'Add to cart', 'checkout', 'Escrow with an arbiter'):
            return
        if t == 'Place order':
            self.w.reverse = self.w.product == 'Sunlamp'
            return
        if q.get('obj') == 'roleTab_seller':
            self.active = 'seller'
            return
        if t == 'Transfer':
            self.w.pool = 1
            return
        if q.get('id') == 'walletButton' or t == 'Send':
            return
        assert self.find(**q), q
        if t in ('Mark as shipped', 'Edit tracking'):
            self.dialog, self.focus, self.editor = 'ship', 'editor', self.tracking
        elif t == 'Send update':
            self.dialog = ''
            self.deliver(self.seq + 1, self.editor, False)
        elif t == 'I received it':
            self.dialog = 'receive'
        elif t == 'Confirm receipt':
            self.dialog = ''
            self.deliver(self.seq, self.tracking, True)
        elif q.get('obj') == 'detailsButton':
            self.expanded = not self.expanded
        elif t == 'Copy address':
            self.clip = ADDRESS
        elif t == 'Copy amount':
            self.clip = '0.5' if self.w.escrow else self.rows()[0]['pay_amount']
        elif t in ('Back up', 'Back up to see the address'):
            self.dialog = 'backup'
        elif t == 'I saved it':
            self.dialog, self.backed = '', True
        elif t == 'Yes, do it':
            if 'seller, minus' in self.dialog:
                self.w.settle('settled')
            self.dialog = ''
        else:
            self.dialog = {'Open escrow (experimental)': 'Open escrow for 0.5 XMR?',
                           'Accept': 'Accept escrow for 0.5 XMR?',
                           'Approve release': 'to the seller, minus the network fee?'}[t]

    def texts(self):
        return [self.w.product, '(Results: 1)']

    def orders(self):
        if self.w.pool:
            self.w.pool = 0
            self.w.settle('funded')

    def type(self, value, **q):
        if q.get('obj') == 'trackingEditor':
            assert self.focus == 'editor' and value.count('\n') == 1
            self.editor = value

    def ask(self, op, **q):
        if op == 'click':
            assert q['id'] == 'productImage'
            return {'ok': True}
        if op == 'clip':
            return {'text': self.clip}
        if op == 'key':
            assert self.find(**{k: v for k, v in q.items() if k != 'key'})[0]['activeFocus']
            if q['key'] == 0x01000001:
                self.focus = {'editor': 'Go back', 'Go back': 'Send update'}[self.focus]
            else:
                assert q['key'] in (32, 0x01000004) and self.focus == 'Send update'
                if q['key'] == 32 or self.w.fault != 'return':
                    self.click(text='Send update')
        else:
            assert op == 'park'
        return {'ok': True}

    def ev(self, expr, **q):
        if expr == 'active':
            return q['obj'] == 'roleTab_' + self.active
        return {'User.isEscrowEnabled()': self.w.escrow, 'ordersPage.filterCounts.action': int(self.w.fault == 'attention'), 'ordersPage.roleCounts.buyer.attention': 0,
                'background.color.a': 0, 'Wallet.balanceUnlocked': 3}[expr]


def replay(repo, tmp, mode, fault):
    original = tempfile.mkdtemp
    with patch.object(sys, 'argv', ['flows.py', mode, str(tmp), str(tmp / 'out')]), \
         patch.object(tempfile, 'mkdtemp', lambda **kw: original(dir=tmp)):
        import flows as f
        import delivery
    w = World(repo, tmp, mode, fault)
    def person(name, screen=None, settings=None):
        if not screen:
            return SimpleNamespace(start_daemon=lambda: None)
        p = Window(w, name)
        f.people.append(p)
        return p
    def check(fn, seconds, what, *args):
        return f.need(fn(), what)
    f.Person, f.until = person, check
    f.prepare = f.A.start = f.B.start = f.wallet_tool = f.make_miner = lambda: None
    f.photo = lambda color, title: b'fixture'
    f.cleanup = f.level = lambda: None
    f.mine = f.time.sleep = lambda n: None
    f.jrpc = delivery.jrpc = w.rpc
    f.wallet = delivery.wallet = w.wallet
    f.sp.check_output = lambda *a, **kw: ADDRESS
    try:
        f.main()
    except Exception:
        result = json.loads((f.OUT / 'result.json').read_text())
        assert result['status'] == 'FAIL'
        expected = {'return': 'Return failed', 'money': 'unexpected funds', 'primary': 'primary or disabled',
                    'stale': 'buyer: automatic Shipped revision 2', 'clip': 'tracking clipped',
                    'attention': 'counts 1/0', 'db': 'buyer: shipment', 'mark': 'marks [', 'receipt': 'unexpected separate receipt'}
        if not fault or expected[fault] not in result['error']:
            raise
        if fault == 'return':
            assert result['results']['return']['status'] == 'FAIL'
            assert result['results']['restart-completed']['status'] == 'ok'
        print(mode, 'rejected', fault)
        return
    result = json.loads((f.OUT / 'result.json').read_text())
    assert not fault and result['status'] == 'ok'
    assert all(r['status'] == 'ok' for r in result['results'].values())
    if mode.startswith('S'):
        assert all(p.done or w.phase == 'settled' for p in f.people)
        assert f.buyer.seq == f.seller.seq == (2 if mode == 'S' else 1)
    print(mode, len(result['results']), 'steps, simulated OK')


def main():
    if not __debug__:
        raise RuntimeError('Run with assertions enabled')
    repo = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 4:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            replay(repo, Path(tmp), *sys.argv[2:])
        return
    check_selectors(repo)
    for path in sorted(HERE.glob('*.py')) + [HERE / 'faketor']:
        print(path.name, check_names(path), 'functions/lambdas checked')
    subprocess.run(['bash', '-n', HERE / 'go.sh'], check=True, timeout=5)
    for mode, faults in [('S', ['', 'return', 'mark', 'primary', 'db', 'money', 'attention', 'stale', 'clip']),
                         ('S-offline', ['']), ('S-escrow', ['', 'receipt']), ('A', [''])]:
        for fault in faults:
            r = subprocess.run([sys.executable, '-B', __file__, repo, mode, fault],
                               text=True, stdout=subprocess.PIPE, timeout=20)
            if r.returncode:
                print(r.stdout[-1500:])
                raise SystemExit(r.returncode)
            print(r.stdout.splitlines()[-1])


if __name__ == '__main__':
    main()
