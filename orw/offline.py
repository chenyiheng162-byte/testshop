"""Offline regression tests for the acceptance scripts. No Qt, daemon or network."""
import ast
from contracts import check_patch, check_selectors, check_suite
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
import zlib
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PRICE = 500_000_000_000
ADDRESS = '8' + 'x' * 94
OID = 'sale-1'

# Required step order from the four successful runs on 01789bd. New steps may interleave.
BASELINE = {
    'A': '''setup order unpaid name-new half full restart name-restart''',
    'S': '''setup order unpaid transfer unlocked bind paid tab-control roles ready shipped-before
        shipped-dialog return shipped-seller shipped edited-before edited-dialog
        edited-seller edited restart-shipped receive completed restart-completed''',
    'S-escrow': '''setup order open accept-seller accept-arbiter shared backup-seller backup-buyer deposit
        funded bind baseline shipped-before shipped-dialog shipped-seller shipped release
        settled payout completed''',
    'S-offline': '''setup order unpaid transfer unlocked bind paid buyer-offline shipped-before shipped-dialog
        shipped-seller offline-ship buyer-online shipped seller-offline receive
        seller-online completed''',
}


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
        self.sales, self.products = [], {}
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
        self.page = 'orders'
        self.cart = []
        self.enabled = world.escrow or world.mode == 'M'
        self.cfg = self.home = world.out / name
        self.data = self.cfg / 'datastore'
        self.data.mkdir(parents=True)
        (self.home / "pics").mkdir()
        (self.cfg / 'settings.json').write_text(json.dumps(dict(experimental_escrow=self.enabled)))
        for file, tables in [('client.sqlite3', ['my_order']), ('escrow.db', list(world.schemas)[1:])]:
            with closing(sqlite3.connect(self.data / file)) as db:
                for table in tables:
                    db.execute(world.schemas[table])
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

    def picture(self, name, data):
        from lab import Person
        return Person.picture(self, name, data)

    def sell(self, product, images, price, stock, methods):
        from lab import Person
        Person.sell(self, product, images, price, stock, methods)
        saved = self.w.products[product]
        assert (saved['price'], saved['stock'], saved['methods']) == (price, stock, methods or (self.option,))
        assert saved['digest'] == hashlib.sha3_256(images[0]).hexdigest()

    def publish(self):
        product = self.listing['productNameField']
        price = self.listing['productPriceField']
        stock = int(self.listing['productQuantityField'])
        assert self.listing['productDescriptionEdit'] == 'For testing: ' + product
        assert self.listing['currency'] == 'XMR'
        assert self.choices[-3:] == ['Monero', 'Shipping', 'Standard']
        methods = tuple(self.choices[:-3])
        data = self.listing['image']
        self.w.product = product
        key = hashlib.sha256(product.encode()).hexdigest()
        digest = hashlib.sha3_256(data).hexdigest()
        directory = self.data / 'listings' / key
        directory.mkdir(parents=True)
        (directory / (digest + '.png')).write_bytes(data)
        self.w.products[product] = dict(vendor=self, key=key, digest=digest, size=len(data),
                                        price=price, stock=stock, methods=methods)
        self.inventory = product

    def shutdown(self):
        assert not self.offline
        self.offline = (self.app.pid, self.daemon.pid)
        self.app = None
        self.daemon.poll = lambda: 0
        self.w.history.append((self.name, 'down'))

    def resume(self):
        assert self.offline
        self.offline = None
        self.active = 'buyer'
        self.app, self.daemon = self.w.process(), self.w.process()
        self.w.history.append((self.name, 'up'))
        self.collect()
        self.orders()

    def reopen(self, daemon=False):
        if daemon:
            self.shutdown()
            self.resume()
        else:
            self.app = self.w.process()
            self.enabled = json.loads((self.cfg / 'settings.json').read_text())['experimental_escrow']
            self.orders()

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

    def place(self):
        w = self.w
        assert all(self.fields.values()) and (self.option == 0 or self.consent)
        if any(self.stocks[k] != w.products[k]['stock'] for k in self.cart):
            self.changed = True
            self.stocks = {k: w.products[k]['stock'] for k in self.cart}
            if w.fault == 'hidden':
                with closing(sqlite3.connect(self.data / 'client.sqlite3')) as db:
                    db.execute('INSERT INTO my_order VALUES(?,?,?)', ('premature', self.name, '{}'))
                    db.commit()
            if w.fault != 'early':
                return
        for k in self.cart:
            product = w.products[k]
            assert ('Escrow', 'Multisig', 'Finalize')[self.option] in product['methods']
            oid = 'sale-' + str(len(w.sales) + 1)
            fields = dict(self.fields, apt_number='', state='')
            if w.fault == 'address':
                fields['name'] = 'Jack'
            if w.fault == 'street':
                fields['address'] = '12 Robot Street'
            if w.fault == 'zip':
                fields['zip_code'] = 'wrong'
            w.sales.append((oid, k, self.name, fields))
            order = dict(w.order, id=oid, customer_id=self.name, items=[dict(seller_id=product['vendor'].name)],
                         total_piconero=int(float(product['price']) * 10**12), signature='test')
            with closing(sqlite3.connect(self.data / 'client.sqlite3')) as db:
                db.execute('INSERT INTO my_order VALUES(?,?,?)', (oid, self.name, json.dumps(order)))
                db.commit()
            if k == 'Sunlamp':
                w.reverse = True
        self.placed = len(self.cart)
        self.page = 'placed'
        self.cart = []

    def rows(self):
        w = self.w
        paid = sum(t['amount'] for t in w.transfers)
        finished = self.done or w.phase == 'settled'
        status = 'completed' if finished else 'shipped' if self.seq else ''
        rows = []
        for oid, k, customer, fields in w.sales:
            product = w.products[k]
            vendor = product['vendor'].name
            buyer = self.name == customer
            if not buyer and self.name != vendor:
                continue
            direct = 'paid' if paid == PRICE else 'partial' if paid else 'ready' if buyer else 'unpaid'
            row = dict(id=oid, role='buyer' if buyer else 'seller', content_id='fixture', signed=True, direct=direct,
                       total=product['price'], payment_option='Escrow' if w.escrow else 'Finalize',
                       pay_amount=str((PRICE - paid) / 1e12) if paid < PRICE else '',
                       pay_address=ADDRESS if paid < PRICE else '', payment_address=ADDRESS,
                       received=str(paid / 1e12), seller_id=vendor, customer_id=customer,
                       items=[dict(key=product['key'], quantity=1, name=k)],
                       shippingStatus=status, tracking=self.tracking, shippingError='', shippingBusy=False,
                       canReceive=buyer and status == 'shipped' and not w.escrow, canShip=not buyer and not finished)
            if not buyer:
                row['shipping_address'] = json.dumps(fields)
            if w.fault == 'amount' and k == 'Bluecup':
                row['total'] = '0.5'
            rows.append(row)
        return rows

    def key(self, r):
        return r['role'] + ':' + r['id'] + ('@' + r['customer_id'] if r['role'] == 'seller' else '') + ':fixture'

    def controls(self):
        w, buyer = self.w, self.name == 'buyer'
        items = []
        key = ''
        def add(text='', **kwargs):
            obj = dict(text=text, shown=True, whole=True, fullyVisible=True, enabled=True, card=key,
                       activeFocus=False, type='Label', highlighted=False)
            obj.update(kwargs)
            items.append(obj)
        def button(text, **kwargs):
            add(text, type='Button', activeFocus=self.focus == text, **kwargs)
        def image(k, scope):
            prod = w.products[k]
            d = prod['digest']
            url = f"image://listing/{prod['key']}/{d}.png/{prod['size']}:524288:{d}/cover"
            if w.fault == 'manifest' and scope == 'productGallery':
                url = f"image://listing?id={prod['key']}&image_id={d}.png"
            add(obj=scope)
            if scope == 'orderPhoto' and w.fault == 'empty':
                add('No photo', scope=scope)
            else:
                add(scope=scope, listingImage=True, status=3 if prod['vendor'].offline else 1,
                    sw=320, sh=240, sx=20, sy=50, w=60, h=60, source=url)
        add(str(len(self.cart)), id='cartButtonText')
        if self.page == 'product':
            add(self.term, obj='productTitleText')
            image(self.term, 'productGallery')
            button('Add to cart')
        if self.page == 'cart':
            add(obj='cartList')
            for k in self.cart:
                add(obj='cartItemRow')
                button(k)
            add('1 order' if len(self.cart) == 1 else '2 orders (by seller)')
            button('Proceed to Checkout')
        if self.page == 'checkout':
            multi = len(self.cart) == 2
            add(obj='checkoutScroll')
            for k in self.cart:
                add(k)
            for k, v in self.fields.items():
                add(v, id='editor', obj=k)
            button('Place orders' if multi else 'Place order', obj='placeOrder', enabled=self.option == 0 or self.consent)
            if self.enabled:
                for i, t in enumerate(('Escrow with an arbiter', 'Escrow without an arbiter', 'Pay the seller directly')):
                    if w.fault != 'missing' or i != 1:
                        label = 'Pay the sellers directly' if multi and i == 2 else t
                        add(label, type='RadioButton', obj='payment' + str(i), checked=self.option == i,
                            enabled=w.mode != 'M' or i != 0)
            if w.mode == 'E' and (not self.enabled or w.fault == 'hint') and w.fault != 'nohint':
                add('Escrow is turned off, so you can only pay the seller directly.', obj='escrowOffHint')
            if self.option == 2:
                add('I trust these sellers and accept the risk' if multi else 'I trust this seller and accept the risk',
                    id='riskAccepted', checked=self.consent)
            if self.changed:
                add('Your orders changed. Check the highlighted items, then click Place orders again.', obj='checkoutFeedback')
                add('Stock 3 → 2')
        if self.page == 'placed':
            add('Order placed.' if self.placed == 1 else '2 orders placed.')
        if self.page == 'settings':
            add(obj='escrowSwitch', checked=self.switched)
        if self.page == 'inventory' and hasattr(self, 'inventory'):
            add(str(w.products[self.inventory]['stock']), id='quantityField')
        if self.page == 'listing':
            for field in ('productNameField', 'productPriceField', 'productDescriptionEdit', 'productQuantityField'):
                add(self.listing.get(field, ''), id=field)
            add(id='chooseFileButton', y=300, window_h=1000)
            add(id='listProductButton')
            for label in ('Finalize', 'Multisig', 'Escrow', 'Monero', 'Shipping', 'Standard'):
                add(label, type='CheckBox', checked=label in self.choices)
        if self.page != 'orders':
            return items
        if w.fault == 'leak' and self.name == 'second' and len(w.sales) == 3:
            add(w.sales[-1][3]['city'])
        for r in self.rows():
            key = self.key(r)
            product = r['items'][0]['name']
            add(obj='orderCard', showPayment=r['role'] == 'buyer' and
                (w.phase == 'awaiting_deposit' and self.backed if w.escrow else r['direct'] != 'paid'), statusTone='neutral')
            add(product, obj='orderTitle')
            add(r['total'] + ' XMR', obj='orderAmount', x=20)
            image(product, 'orderPhoto')
            add('Hide details' if self.expanded else 'Details', obj='detailsButton')
            if self.expanded and r['role'] == 'seller':
                a = json.loads(r['shipping_address'])
                if w.fault == 'render':
                    a['city'] = 'bad'
                add(a['name'] + '\n' + a['address'] + '\n' + a['city'] + ', ' + a['zip_code'] + '\n' + a['country'],
                    type='TextEdit', readOnly=True, h=80, contentHeight=72)
        if w.mode in ('M', 'E') or not w.sales:
            return items
        row = self.rows()[0] if self.rows() else w.roles['seller'].rows()[0]
        status = row['shippingStatus']
        key = self.key(row) if self.name != 'arbiter' else 'arbiter:case'
        if self.name == 'arbiter':
            add(obj='orderCard')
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
        add(badge, id='badgeLabel')
        add(headline, obj='orderHeadline')
        add('1 order', obj='ordersSubtitle')
        payment = buyer and (w.phase == 'awaiting_deposit' and self.backed if w.escrow else row['direct'] != 'paid')
        add(obj='moneroIcon', w=10, x=5)
        add('seller …seller', obj='orderSubline')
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
        q.pop('texts', None)
        return [x for x in self.controls() if all((v in x['text'] if k == 'has' else x.get(k) == v)
                                                 for k, v in q.items())]

    def wait(self, *args, enabled=False, **q):
        found = [f for f in self.find(**q) if not enabled or f['enabled']]
        assert found, q
        return found

    def reveal(self, full=False, **q):
        return self.wait(**q)[0]

    def click(self, **q):
        t, i, o = q.get('text'), q.get('id'), q.get('obj', '')
        if i == 'addProductButton':
            assert self.page == 'inventory'
            self.page = 'listing'
            self.listing = {'productQuantityField': '1'}
            self.choices = []
            return
        if self.page == 'listing':
            if i == 'currencyBox':
                self.listing['currency'] = ''
            elif t == 'XMR':
                assert self.listing['currency'] == ''
                self.listing['currency'] = t
            elif q.get('type') == 'CheckBox':
                assert self.find(**q)
                self.choices.append(t)
            else:
                assert i == 'listProductButton'
                self.publish()
                self.page = 'inventory'
            return
        if i == 'searchButton':
            assert self.term in self.w.products
            self.page = 'results'
            return
        if i == 'productImage':
            assert self.page == 'results'
            self.page = 'product'
            return
        if t == 'Add to cart':
            assert self.page == 'product'
            self.cart.append(self.term)
            return
        if i == 'cartButton':
            self.page = 'cart'
            return
        if t == 'Proceed to Checkout':
            assert self.page == 'cart'
            self.page = 'checkout'
            self.fields = dict.fromkeys(('name', 'address', 'city', 'zip_code', 'country'), '')
            self.stocks = {k: self.w.products[k]['stock'] for k in self.cart}
            self.changed = self.consent = False
            self.option = 1 if self.w.mode == 'M' else 0 if self.enabled else 2
            return
        if i == 'riskAccepted':
            assert self.find(**q)
            self.consent = not self.consent
            return
        if o.startswith('payment'):
            assert self.find(**q)
            self.option = int(o[-1])
            self.consent = False
            return
        if o == 'placeOrder':
            assert self.wait(enabled=True, **q)
            self.place()
            return
        if i == 'settingsButton':
            self.page = 'tabs'
            return
        if t == 'Escrow':
            assert self.page == 'tabs'
            self.page = 'settings'
            self.switched = False
            return
        if o == 'escrowSwitch':
            self.switched = True
            (self.cfg / 'settings.json').write_text('{"experimental_escrow": true}')
            return
        if i == 'shopButton' or o == 'refreshButton':
            return
        if t == 'Inventory':
            self.page = 'inventory'
            return
        if i == 'editIcon':
            self.quantity = None
            return
        if i == 'saveQuantityButton':
            self.w.products[self.inventory]['stock'] = self.quantity
            return
        if o.startswith('roleTab_'):
            self.active = o[8:]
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
        return [self.term, '(Results: 1)'] if self.page == 'results' else [x['text'] for x in self.controls()]

    def orders(self):
        self.page = 'orders'
        if self.w.pool:
            self.w.pool = 0
            self.w.settle('funded')

    def type(self, value, **q):
        if self.page == 'listing':
            assert self.find(**q)
            self.listing[q['id']] = value
        elif q.get('id') == 'searchField':
            self.term = value
        elif q.get('id') == 'quantityField':
            self.quantity = int(value)
        elif q.get('id') == 'editor':
            assert self.page == 'checkout' and q['obj'] in self.fields
            self.fields[q['obj']] = value
        elif q.get('obj') == 'trackingEditor':
            assert self.focus == 'editor' and value.count('\n') == 1
            self.editor = value

    def ask(self, op, **q):
        if op == 'click':
            assert self.page == 'listing' and q == dict(id='chooseFileButton', nth=0)
            self.listing['picker'] = True
            return {'ok': True}
        if op == 'file':
            assert self.listing.pop('picker') and Path(q['value']).parent == self.home / 'pics'
            self.listing['image'] = Path(q['value']).read_bytes()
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
            assert op in ('park', 'ping')
            if op == 'ping' and self.w.fault == 'crash':
                raise RuntimeError('buyer crashed')
        return {'ok': True}

    def ev(self, expr, **q):
        if expr == 'active':
            return q['obj'] == 'roleTab_' + self.active
        if expr == 'listingKey':
            return self.w.products[self.term]['key']
        if expr == 'page.option':
            return self.option
        if expr == 'page.summary.issue':
            return ''
        if expr == 'page.summary.total':
            return sum(float(self.w.products[k]['price']) for k in self.cart)
        if expr == 'JSON.stringify(page.summary.reviewed)':
            return json.dumps([dict(key=self.w.products[k]['key'], stock=self.stocks[k]) for k in self.cart])
        if expr.startswith('JSON.stringify(ordersPage.cards'):
            keys = [self.key(r) for r in self.rows()]
            if self.w.fault == 'extracard' and self.name == 'second':
                keys.append('third')
            return json.dumps(keys)
        return {'User.isEscrowEnabled()': self.enabled, 'User.isEscrowActive()': self.enabled, 'ordersPage.filterCounts.action': int(self.w.fault == 'attention'), 'ordersPage.roleCounts.buyer.attention': 0,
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
        for _ in range(12):
            value = fn()
            if value:
                return value
        return f.need(False, what)
    f.Person, f.until = person, check
    f.prepare = f.A.start = f.B.start = f.wallet_tool = f.make_miner = lambda: None
    def pixels(shot, x, y):
        assert (x, y) == (42, 72)
        if fault == 'pixels':
            return bytes(768)
        # Decode the actual fixture's single IDAT. No rendering or interpolation here.
        product = next(v for k, v in w.products.items() if k in shot)
        png = (product['vendor'].data / 'listings' / product['key'] / (product['digest'] + '.png')).read_bytes()
        assert png[37:41] == b'IDAT'
        data = zlib.decompress(png[41:-16])
        assert len(data) == 961 * 240
        return b''.join(data[i:i + 48] for i in (y * 961 + 1 + 152 * 3 for y in range(112, 128)))
    f.pixels = pixels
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
                    'attention': 'counts 1/0', 'db': 'buyer: shipment', 'mark': 'marks [', 'receipt': 'unexpected separate receipt',
                    'manifest': 'photo failures', 'empty': 'photo failures', 'pixels': 'photo failures', 'address': 'leaked address fragment Jack',
                    'street': 'leaked address fragment 12 Robot Street', 'zip': 'wrong decrypted shipping address',
                    'render': 'TextEdit', 'crash': 'photo failures', 'amount': 'Bluecup', 'early': 'checkoutFeedback', 'hidden': 'order during stock warning',
                    'leak': 'leaked address fragment', 'extracard': 'unexpected cards', 'nohint': 'escrowOffHint',
                    'hint': 'wrong enabled methods', 'missing': 'wrong enabled methods'}
        if not fault or expected[fault] not in result['error']:
            raise
        if fault in ('empty', 'pixels', 'manifest'):
            assert result['results']['name-restart']['status'] == 'ok'
            msg = {'empty': 'No photo', 'pixels': 'wrong pixels', 'manifest': 'wrong remote photo'}[fault]
            assert all(msg in result['results'][k]['error'] for k in result['failed_photos'])
        if fault == 'crash':
            assert 'buyer crashed' in result['results']['offline-photo']['error']
            assert result['results']['completed']['status'] == 'ok'
        if fault == 'return':
            assert result['results']['return']['status'] == 'FAIL'
            assert result['results']['restart-completed']['status'] == 'ok'
        print(mode, 'rejected', fault)
        return
    result = json.loads((f.OUT / 'result.json').read_text())
    assert not fault and result['status'] == 'ok'
    assert all(r['status'] == 'ok' for r in result['results'].values())
    if mode in BASELINE:
        required = BASELINE[mode].split()
        assert [k for k in result['results'] if k in required] == required, 'missing or reordered baseline step'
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
    check_suite()
    check_patch(repo)
    check_selectors(repo)
    for path in sorted(HERE.glob('*.py')) + [HERE / 'faketor']:
        print(path.name, check_names(path), 'functions/lambdas checked')
    subprocess.run(['bash', '-n', HERE / 'go.sh'], check=True, timeout=5)
    for mode, faults in [('S', ['', 'return', 'mark', 'primary', 'db', 'money', 'attention', 'stale', 'clip']),
                         ('S-offline', ['', 'crash']), ('S-escrow', ['', 'receipt']),
                         ('A', ['', 'empty', 'pixels', 'manifest', 'address', 'street', 'zip', 'render']),
                         ('M', ['', 'early', 'hidden', 'amount', 'leak', 'extracard']),
                         ('E', ['', 'nohint', 'hint', 'missing'])]:
        for fault in faults:
            r = subprocess.run([sys.executable, '-B', __file__, repo, mode, fault],
                               text=True, stdout=subprocess.PIPE, timeout=20)
            if r.returncode:
                print(r.stdout[-1500:])
                raise SystemExit(r.returncode)
            print(r.stdout.splitlines()[-1])


if __name__ == '__main__':
    main()
