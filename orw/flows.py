"""Run one isolated scenario. Money values in RPC requests are integer piconero."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import sqlite3
import json
import re
import signal
import subprocess as sp
import time
import traceback

from delivery import Delivery
from lab import (MODE, OUT, R, A, B, Person, people, prepare, cleanup, say, save, need,
                 until, photo, mine, level, wallet_tool, make_miner, wallet, jrpc)

XMR = 10**12
PRICE = XMR // 2
ESCROW = MODE in ('B', 'C-refund', 'C-dispute', 'S-escrow')
RELEASE = 'Approve release'


def fact(k, v):
    R['facts'][k] = v
    say('FACT', k, v)
    save()


def step(name, fn, *args):
    start = time.monotonic()
    result = R['results'][name] = {'status': 'running'}
    say('STEP', name)
    save()
    try:
        value = fn(*args)
        for p in people:
            if not p.offline:
                need(p.daemon.poll() is None and p.app.poll() is None, p.name + ' exited')
                if MODE == 'S-escrow':
                    need(not p.find(**button(RECEIVE)), 'unexpected separate receipt')
            need(p.shot(name), 'sensitive dialog still open')
        result['status'] = 'ok'
        return value
    except BaseException as failure:
        result.update(status='FAIL', error=traceback.format_exc())
        save()
        if isinstance(failure, ScenarioTimeout):
            raise
        for p in people:
            try:
                # X capture must still work when the Qt event loop has stopped.
                p.grab(OUT / 'shots' / f'FAIL-{name}-{p.name}.png')
                if p.sock and p.app and p.app.poll() is None:
                    timeout = p.sock.gettimeout()
                    p.sock.settimeout(1)
                    try:
                        if not p.find(id='backupText') and not p.find(id='seedInput'):
                            say(p.name, [t[:180] for t in p.texts() if not re.match(r'\d+\.   ', t)][:45])
                    finally:
                        p.sock.settimeout(timeout)
            except Exception as err:
                say('diagnostics', err)
        raise
    finally:
        result['seconds'] = round(time.monotonic() - start, 2)
        save()


def register(name, display, config):
    p = Person(name, display, config)
    p.start_daemon()
    p.open()
    p.register()
    p.shot('registered')
    return p


def setup():
    global buyer, seller, arbiter, seed
    prepare()
    A.start()
    B.start()
    wallet_tool()
    make_miner()
    seed = Person('seed')
    seed.start_daemon()
    config = {'experimental_escrow': ESCROW}
    if ESCROW:
        arbiter = register('arbiter', ':113', config)
        config['escrow_arbiter'] = dict(id=arbiter.address, fee_address=arbiter.address)
        (arbiter.cfg / 'settings.json').write_text(json.dumps(config))
    seller = register('seller', ':111', config)
    buyer = register('buyer', ':112', config)
    need(len({p.address for p in people}) == len(people), 'wallet collision')
    for p in people:
        p.reopen()
        need(p.ev('User.isEscrowEnabled()') == ESCROW, 'settings not applied')
    fact('accounts', {p.name: p.address for p in people})


def visible(p, **q):
    return [f for f in p.find(**q) if f['shown'] and f['whole']]


def one(p, **q):
    found = visible(p, **q)
    need(len(found) == 1, f'{p.name}: expected one visible {q}: {found}')
    return found[0]


def button(label):
    return dict(text=label, type='Button')


def poll(p, condition, message, seconds=420):
    def check():
        value = condition()
        if value:
            return value
        p.click(obj='refreshButton')
    return until(check, seconds, p.name + ': ' + message, 6)


def buy(vendor, customer, product):
    vendor.option = 'Escrow' if ESCROW else 'Finalize'
    vendor.sell(product, [photo((60, 120, 60), product)])
    vendor.shot('listed-' + product)
    vendor.orders()
    customer.reopen()
    customer.type(product, id='searchField')
    customer.click(id='searchButton')
    until(lambda: any('(Results: 1)' in t for t in customer.texts())
          and any(product in t for t in customer.texts()), 180, 'no unique search result')
    time.sleep(2)
    customer.shot('search-' + product)
    if not customer.ask('click', id='productImage', nth=0).get('ok'):
        customer.click(text=product)
    customer.wait(text='Add to cart')
    time.sleep(1)
    customer.click(text='Add to cart')
    customer.wait(id='cartButtonText', text='1')
    customer.click(id='cartButton', text='')
    customer.click(text='checkout')
    if ESCROW:
        method = dict(type='RadioButton', text='Escrow with an arbiter')
        customer.click(**method)
        need(one(customer, **method)['checked'], 'wrong escrow method')
    else:
        customer.click(id='riskAccepted', text='I trust this seller and accept the risk')
        need(one(customer, id='riskAccepted')['checked'], 'risk not accepted')
    customer.shot('checkout-' + product)
    customer.click(**button('Place order'))
    customer.wait(120, text='Order placed.')
    customer.shot('placed-' + product)
    customer.orders()
    def placed():
        return [r for r in customer.rows() if r['role'] == 'buyer' and r['seller_id'] == vendor.address]
    rows = poll(customer, placed, 'order missing')
    need(len(rows) == 1, 'duplicate order')
    r = rows[0]
    need(r['signed'] and not r.get('unconfirmed') and r['payment_option'] == vendor.option
         and Decimal(r['total']) == Decimal('0.5') and r['customer_id'] == customer.address, str(r))
    fact(product + '.id', r['id'])
    return r['id']


def transfer(address, amount):
    wallet('miner')
    tx = jrpc(18090, 'transfer', {'destinations': [{'address': address, 'amount': amount}]})
    need(tx['amount'] == amount and tx['tx_hash'], 'invalid transfer')
    say('transfer', amount, tx['tx_hash'])
    mine(12)
    level()
    return tx['tx_hash']


def payments(who, direction='in'):
    wallet(who.name, who.words, 1)
    need(jrpc(18090, 'get_address')['address'] == who.address, 'wallet RPC identity mismatch')
    return jrpc(18090, 'get_transfers', {direction: True, 'account_index': 0}).get(direction, [])


def payment_panel(p, amount, label):
    addr = one(p, obj='paymentAddress')
    qr = one(p, obj='paymentQr', card=addr['card'])
    address = addr['text']
    need(qr['status'] == 1 and qr['source'] == 'image://wallet_qr/' + address, str(qr))
    need(one(p, obj='orderAmount', card=addr['card'])['text'] == '0.5 XMR', 'wrong total')
    shot = p.shot(label + '-qr')
    decoded = sp.check_output(['zbarimg', '--quiet', '--raw', shot], text=True, timeout=10).strip()
    need(decoded == address, 'QR mismatch: ' + decoded)
    p.click(card=addr['card'], **button('Copy address'))
    need(p.ask('clip')['text'] == address, 'wrong address on clipboard')
    p.click(card=addr['card'], **button('Copy amount'))
    copied = p.ask('clip')['text']
    need(Decimal(copied) * XMR == amount, 'wrong payment amount: ' + copied)
    one(p, card=addr['card'], has='Send exactly ' + str(Decimal(copied).normalize()) + ' XMR once.')
    fact(label, dict(address=address, qr=decoded, amount=copied))
    return address


def direct_state(oid, status, received, label, address=None):
    messages = {
        'ready': ('Payment address ready. Check with the seller before you pay.', 'No payment received.'),
        'partial': ('Received 0.25 XMR. 0.25 XMR left.', 'Partial payment received.'),
        'paid': ('Paid in full.', 'Paid in full and unlocked.'),
    }
    for p, role, headline, badge in zip((buyer, seller), ('buyer', 'seller'), messages[status],
                                       {'ready': ('Action needed', 'In progress'),
                                        'partial': ('Action needed', 'In progress'),
                                        'paid': ('Paid', 'Ready to ship')}[status]):
        def check():
            rows = p.rows()
            if len(rows) != 1 or rows[0]['direct'] != ('unpaid' if p is seller and status == 'ready' else status):
                return
            if visible(p, obj='orderHeadline', text=headline):
                return rows[0]
        row = poll(p, check, label, 600)
        need(row['id'] == oid and row['role'] == role and row['signed'], str(row))
        ref = oid if p is buyer else oid + '@' + buyer.address
        key = role + ':' + ref + ':' + row['content_id']
        one(p, card=key, id='badgeLabel', text=badge)
        one(p, card=key, obj='orderHeadline', text=headline)
        if key.startswith('seller:'):
            need(Decimal(row['received']) * XMR == received and not row.get('extra'), str(row))
            if status == 'paid':
                need(not row.get('locked'), str(row))
        elif status != 'paid':
            current = payment_panel(p, PRICE - received, label)
            need(re.fullmatch(r'8[A-Za-z0-9]{94}', current) and current == row['pay_address']
                 and address in (None, current) and Decimal(row['pay_amount']) * XMR == PRICE - received, str(row))
            address = current
        else:
            need(row.get('payment_address') == address and not row.get('pay_address') and not row.get('pay_amount')
                 and not p.find(obj='paymentQr') and not p.find(obj='paymentAddress')
                 and not one(p, obj='orderCard')['showPayment'], 'payment not retired')
    fact(label + '.state', [oid, status, received])
    return address


def direct():
    oid = step('order', buy, seller, buyer, 'Twobox')
    address = step('unpaid', direct_state, oid, 'ready', 0, 'unpaid')
    step('name-new', purchase_title, buyer, 'Twobox')
    txs = []

    def pay_half(label, state):
        txs.append(transfer(address, PRICE // 2))
        direct_state(oid, state, len(txs)*PRICE//2, label, address)
        got = payments(seller)
        need(len(got) == len(txs) and sorted(x['txid'] for x in got) == sorted(txs)
             and all(x['amount'] == PRICE//2 and x['address'] == address for x in got), 'wrong receipts')
        fact(label + '.receipts', list(txs))
    step('half', pay_half, 'half', 'partial')
    step('full', pay_half, 'full', 'paid')
    def restart():
        for p in (buyer, seller):
            old = (p.app.pid, p.daemon.pid)
            p.reopen(daemon=True)
            need(p.app.pid != old[0] and p.daemon.pid != old[1], 'process not replaced')
            fact(p.name + '.restart', [old, [p.app.pid, p.daemon.pid]])
        direct_state(oid, 'paid', PRICE, 'restart', address)
    step('restart', restart)
    step('name-restart', purchase_title, buyer, 'Twobox')


def decision(p, label, question, shot):
    poll(p, lambda: any(x['enabled'] for x in p.find(**button(label))), label)
    p.click(**button(label))
    p.wait(**button('Yes, do it'))
    one(p, id='confirmText', has=question)
    p.shot(shot + '-confirm')
    p.click(**button('Yes, do it'))
    until(lambda: not p.find(**button('Yes, do it')), 10, 'decision dialog stayed open')


def record(p):
    rows = p.escrows()
    need(len(rows) <= 1, 'unexpected escrow')
    return rows[0] if rows else {}


def shared(oid):
    def ready():
        for p in people:
            e = record(p)
            if not e.get('address') or e['phase'] != 'awaiting_deposit':
                for peer in people:
                    peer.click(obj='refreshButton')
                return False
        return True
    until(ready, 900, 'no shared wallet', 6)
    address = record(buyer)['address']
    for p in people:
        e = record(p)
        need(e['mode'] == '2-of-3' and e['stage'] == 'active' and e['role'] == p.name
             and e['address'] == address and e['order_id'].split('@')[0] == oid
             and e['buyer_id'] == buyer.address and e['arbiter_id'] == arbiter.address
             and Decimal(e['amount']) * XMR == PRICE, str(e))
        one(p, text='Escrow · 2-of-3')
    need(not buyer.find(obj='paymentAddress'), 'address visible before backup')
    one(buyer, **button('Back up to see the address'))
    arbiter_card()
    return address


def arbiter_card():
    card = one(arbiter, obj='orderCard')['card']
    need(card.startswith('arbiter:'), card)
    one(arbiter, card=card, obj='orderSubline', text='Buyer …' + buyer.address[-6:])
    need(one(arbiter, card=card, **button('Back up'))['enabled'], 'arbiter backup disabled')
    fact('arbiter.' + record(arbiter)['phase'], {'buyer': buyer.address, 'backup': True})


def backup(p):
    p.click(**button('Back up to see the address' if p is buyer else 'Back up'))
    p.wait(90, **button('I saved it'))
    need(any(len(f['text']) > 60 for f in p.find(id='backupText')), 'empty backup')
    p.click(**button('I saved it'))
    until(lambda: not p.find(id='backupText'), 15, 'backup still open')


def deposit(address):
    buyer.wait(obj='paymentAddress')
    need(payment_panel(buyer, PRICE, 'deposit') == address, 'different shared address')
    transfer(buyer.address, 3 * XMR)
    buyer.reopen()
    until(lambda: buyer.ev('Wallet.balanceUnlocked') >= 0.5, 120, 'buyer funds locked')
    buyer.click(id='walletButton')
    buyer.click(**button('Send'))
    buyer.type(address, id='addressField')
    buyer.type('0.5', id='amountField')
    buyer.shot('transfer')
    buyer.click(id='sendButton', text='Transfer')
    time.sleep(2)
    if any('enter your wallet password' in t for t in buyer.texts()):
        # In-memory seed restore, as in the old window run.
        buyer.click(**button('OK'))
    until(lambda: rpc_pool_size() == 1, 180, 'no deposit in mempool', 2)
    until(lambda: any('Payment sent.' in t for t in buyer.texts()), 60, 'no payment confirmation')
    buyer.shot('payment-sent')
    buyer.click(**button('Close'))
    mine(12)
    level()
    buyer.orders()
    sent = payments(buyer, 'out')
    need(len(sent) == 1 and sent[0]['amount'] == PRICE, 'wrong or repeated deposit')
    fact('deposit.txid', sent[0]['txid'])


def rpc_pool_size():
    return jrpc(18081, 'get_info')['tx_pool_size']


def funded():
    poll(seller, lambda: visible(seller, obj='orderHeadline',
                                 text='Payment is in escrow. You can ship the order.'), 'not shippable', 600)
    poll(buyer, lambda: visible(buyer, **button(RELEASE)), 'cannot release', 600)
    for p in (seller, buyer):
        e = record(p)
        need(e['phase'] == 'funded' and not e['finished'] and not e['error'], str(e))
        need(not p.find(obj='paymentAddress'), 'duplicate deposit possible')
    one(seller, id='badgeLabel', text='Ready to ship')
    one(buyer, id='badgeLabel', text='In escrow')
    one(buyer, obj='orderHeadline', text='Release payment only after your order arrives.')
    need(one(buyer, obj='orderCard')['statusTone'] == 'neutral', 'wrong tone')
    subtitle = one(buyer, obj='ordersSubtitle')['text']
    counts = buyer.ev('ordersPage.filterCounts.action', obj='ordersList')
    need(counts == 0 and '1 order' in subtitle and 'attention' not in subtitle, subtitle)
    fact('funded', dict(subtitle=subtitle, attention=counts))


class Regression(AssertionError):
    pass


def must_reject(name, check):
    try:
        check()
    except Regression as exc:
        fact(name + '.rejected', str(exc))
        return
    raise AssertionError(name + ' negative control escaped detection')


def release_style():
    q = button(RELEASE)
    b = one(buyer, **q)
    need(b['enabled'] and b['card'].startswith('buyer:'), 'wrong release control')
    alpha = buyer.ev('background.color.a', **q)
    need(isinstance(alpha, (float, int)), 'no background color')
    if b['highlighted'] or alpha != 0:
        raise Regression(f"primary release: highlighted={b['highlighted']} alpha={alpha}")


def style_control():
    buyer.ask('park')
    time.sleep(0.5)
    release_style()
    q = button(RELEASE)
    # Mutate only this live Button, never the order, the worker or the test predicate.
    buyer.ev('highlighted = true', **q)
    need(one(buyer, **q)['highlighted'] and buyer.ev('background.color.a', **q) == 1, 'mutation failed')
    buyer.shot('bad-primary')
    must_reject('B.primary', release_style)
    buyer.ev('highlighted = false', **q)
    release_style()


def dispute():
    decision(buyer, 'Open dispute', 'Open a dispute?', 'dispute')
    poll(arbiter, lambda: visible(arbiter, **button('Rule for seller')), 'no ruling available', 600)
    arbiter_card()
    one(arbiter, id='badgeLabel', text='Dispute')
    need(record(arbiter)['phase'] == 'disputed', 'dispute not received')
    arbiter.click(obj='detailsButton')
    arbiter.reveal(text='Buyer ' + buyer.address)
    one(arbiter, text='Buyer ' + buyer.address)
    arbiter.shot('full-buyer-id')
    arbiter.click(obj='detailsButton')


def settled():
    def done():
        if all(record(p).get('finished') for p in (buyer, seller)):
            return True
        mine(2)
        level()
        for p in people:
            if visible(p, **button('Confirm')):
                decision(p, 'Confirm', 'You can’t undo this.', 'extra')
            else:
                p.click(obj='refreshButton')
    until(done, 600, 'payout not settled', 7)
    mine(12)
    level()
    outcome = {'B': 'Release to the seller', 'S-escrow': 'Release to the seller',
               'C-refund': 'Refund to the buyer', 'C-dispute': 'Ruling for the seller'}[MODE]
    refunded = MODE == 'C-refund'
    for p in (buyer, seller):
        e = record(p)
        need(e['finished'] and e['phase'] == 'settled' and outcome in e['state'], str(e))
        need(e['refunded'] == refunded, 'wrong escrow refund flag')
        one(p, id='badgeLabel', text='Refunded' if refunded else 'Completed')
        one(p, obj='orderHeadline', has=outcome)
        if refunded:
            one(p, obj='filterTab_cancelled', text='Closed (1)')
        else:
            one(p, obj='filterTab_completed', text='Completed (1)')
        need(not p.find(**button(RELEASE)) and not p.find(**button('Refund buyer')), 'repeat payout')


def payout():
    # Ignore the initial 3 XMR top-up. A refund may return to a subaddress.
    credits = {p.name: [(t['amount'], t['txid']) for t in payments(p) if t['amount'] != 3 * XMR]
               for p in people}
    fact('credits', credits)
    winner, loser = ('buyer', 'seller') if MODE == 'C-refund' else ('seller', 'buyer')
    need(not credits[loser] and len(credits[winner]) == len(credits['arbiter']) == 1, str(credits))
    amount, txid = credits[winner][0]
    need(PRICE * 9 // 10 < amount < PRICE - PRICE // 200 and
         credits['arbiter'][0] == (PRICE // 200, txid), 'wrong payout or fee')
    need(len(payments(buyer, 'out')) == 1, 'duplicate deposit')


def escrow():
    oid = step('order', buy, seller, buyer, 'Twobox')
    step('open', decision, buyer, 'Open escrow (experimental)', 'Open escrow for 0.5 XMR?', 'open')
    for p in (seller, arbiter):
        step('accept-' + p.name, decision, p, 'Accept', 'Accept escrow for 0.5 XMR?', 'accept')
    address = step('shared', shared, oid)
    for p in (seller, buyer):
        step('backup-' + p.name, backup, p)
    step('deposit', deposit, address)
    step('funded', funded)
    d = None
    if MODE in ('B', 'S-escrow'):
        if MODE == 'S-escrow':
            d = step('bind', Delivery, buyer, seller, oid, address, PRICE, R['facts']['deposit.txid'], True)
            step('baseline', checkpoint, d, 'baseline', 0)
            send_update(d, 1, 'shipped')
        else:
            step('style', style_control)
        step('release', decision, buyer, RELEASE, 'to the seller, minus the network fee?', 'release')
    elif MODE == 'C-refund':
        step('refund', decision, seller, 'Refund buyer', 'Refund the buyer?', 'refund')
    else:
        step('dispute', dispute)
        step('rule', decision, arbiter, 'Rule for seller', 'Rule for the seller?', 'rule')
    step('settled', settled)
    step('payout', payout)
    if d is not None:
        step('completed', checkpoint, d, 'completed', 1, True)


def tabs(p, sale_attention):
    for role, text, count in [('buyer', 'Purchases (1)', 1), ('seller', 'Sales (1)', sale_attention)]:
        obj = 'roleTab_' + role
        tab = one(p, obj=obj, text=text)
        marks = visible(p, tab=obj, text='!')
        need(tab['attention'] == count and len(marks) == count, f'{text}: {tab}, marks={marks}')


def choose(p, role):
    p.click(obj='roleTab_' + role)
    until(lambda: any(f['card'].startswith(role + ':') for f in visible(p, obj='orderCard')),
          10, 'role switch failed')


def title(p, product):
    # readOrderNames looks only in the local listing cache. Check on the publishing side.
    poll(p, lambda: visible(p, obj='orderTitle', text=product), 'wrong product title', 90)
    t = one(p, obj='orderTitle', text=product)
    need(not t.get('truncated') and t['card'].startswith('seller:'), str(t))
    card_extras(p, t['card'], next(r for r in p.rows() if r['role'] == 'seller')['customer_id'])
    p.click(obj='detailsButton')
    p.reveal(text='Items')
    until(lambda: len(visible(p, text=product, card=t['card'])) >= 2, 10, 'wrong item name in details')
    p.shot(product + '-details')
    p.click(obj='detailsButton')


def card_extras(p, card, peer):
    """The photo, the name of the other side and the Monero sign, as in the mockup"""
    name = next(q.name for q in people if q.address == peer)
    line = until(lambda: [f for f in visible(p, obj='orderSubline', card=card) if name + ' …' + peer[-6:] in f['text']],
                 60, f'{p.name}: name of {name} missing: ' + str(p.find(obj='orderSubline', card=card)))[0]
    icon = one(p, obj='moneroIcon', card=card)
    amount = one(p, obj='orderAmount', card=card)
    need(icon['w'] > 5 and icon['x'] < amount['x'], 'Monero sign: ' + str(icon))
    # Photos stay on the seller's computer until PR 412. The buyer has to see the empty frame.
    img = lambda: [f for f in p.find(id='img', card=card) if 'Image' in f['type'] and f['status'] == 1 and f['shown'] and f['sw'] > 0]
    if card.startswith('seller:'):
        found = until(img, 30, f'{p.name}: photo not shown')[0]
        fact(f'{p.name}.photo.{card[:20]}', dict(source=found['source'], line=line['text']))
    else:
        until(lambda: visible(p, text='No photo', card=card), 30, f'{p.name}: no empty frame')
        need(not img(), 'photo on the wrong computer')
        fact(f'{p.name}.photo.{card[:20]}', dict(source='No photo', line=line['text']))


def purchase_title(p, product):
    # Incoming remote listings can be held only in memory by the DHT.
    row, = [r for r in p.rows() if r['role'] == 'buyer']
    item, = row['items']
    key = item['key']
    with sqlite3.connect((p.cfg / 'datastore/data.sqlite3').as_uri() + '?mode=ro', uri=True) as db:
        cached = db.execute('SELECT value FROM hash_table WHERE key=?', (key,)).fetchone()
    if cached:
        listing = json.loads(cached[0])
        need(listing['seller_id'] == row['seller_id'] and listing['product']['name'] == product,
             'wrong cached listing')
    fact(p.name + '.listing_on_disk', bool(cached))
    expected = product  # the name is kept with the order, cached or not
    poll(p, lambda: visible(p, obj='orderTitle', text=expected), 'wrong purchase title', 60)
    fact(p.name + '.purchase_title', expected)
    card_extras(p, one(p, obj='orderTitle', text=expected)['card'], row['seller_id'])


def focus_state():
    b = one(buyer, obj='detailsButton', text='Hide details')
    l = one(buyer, obj='ordersList')
    d = buyer.find(obj='detailsDrawer', card=b['card'])
    need(len(d) == 1 and d[0]['shown'] and b['checked'] and
         buyer.find(obj='orderCard', card=b['card'])[0]['expanded'], 'details collapsed')
    return dict(card=b['card'], button=b['instance'], drawer=d[0]['instance'],
                scroll=l['contentY'] - l['originY'], y=b['y'], focus=b['activeFocus'],
                losses=buyer.ask('losses')['losses'])


def focus_check(state):
    if not state['focus'] or state['losses'] != 0:
        raise Regression('details button lost keyboard focus: ' + str(state))


def auto_refresh(address, oid):
    need(buyer.ask('resize', w=1100, h=625, min=800).get('ok'), 'resize failed')
    time.sleep(1)
    buyer.reveal(obj='detailsButton')
    buyer.ev('forceActiveFocus(Qt.TabFocusReason)', obj='detailsButton')
    # Prove the focused button actually consumes keyboard input (Qt::Key_Space).
    need(not buyer.find(obj='detailsDrawer'), 'expected collapsed purchase')
    need(buyer.ask('key', obj='detailsButton', key=32).get('ok'), 'Space failed')
    time.sleep(1)
    need(buyer.find(obj='detailsDrawer'), 'Space did not open details')
    buyer.reveal(obj='detailsButton')
    # Expansion normally scrolls to the end. Force a real nonzero position if necessary.
    l = one(buyer, obj='ordersList')
    if l['contentY'] - l['originY'] < 5:
        buyer.ask('wheel', obj='ordersList', x=l['x'], y=l['y'], delta=-240)
        time.sleep(1)
    need(buyer.ask('watch', obj='detailsButton').get('losses') == 0, 'no initial focus')
    before = focus_state()
    need(before['scroll'] > 4 and before['card'].startswith('buyer:' + oid + ':'), str(before))
    focus_check(before)
    tabs(buyer, 0)
    fact('D.before', before)
    buyer.shot('before-auto')
    # While this window is untouched, pay the OTHER order. The seller badge must
    # appear as a result of a real worker snapshot, even if the worker skips idle polls.
    start = time.monotonic()
    samples = []
    with ThreadPoolExecutor(max_workers=1) as pool, (OUT / 'focus.jsonl').open('w', buffering=1) as trace:
        payment = pool.submit(transfer, address, PRICE)
        while True:
            elapsed = round(time.monotonic() - start, 2)
            state = focus_state()
            count = one(buyer, obj='roleTab_seller')['attention']
            print(json.dumps(dict(seconds=elapsed, sales=count, **state)), file=trace)
            focus_check(state)
            need(state == before, f'view changed: {before} -> {state}')
            samples.append(count)
            if len(samples) == 12:
                buyer.shot('during-auto')
            if payment.done():
                tx = payment.result()
                if elapsed >= 45 and count == 1 and len(samples) >= 15:
                    break
            need(elapsed < 300, 'no automatic update of the Sales badge')
            time.sleep(1)
    tabs(buyer, 1)
    fact('D.after', dict(state=state, seconds=elapsed, samples=len(samples), tx=tx))
    buyer.shot('after-auto')
    # Exercise the same predicate against real focus loss. Do not click Refresh.
    buyer.ev('forceActiveFocus(Qt.TabFocusReason)', obj='refreshButton')
    need(one(buyer, obj='refreshButton')['activeFocus'], 'focus mutation failed')
    bad = focus_state()
    need(not bad['focus'] and bad['losses'] > 0, 'focus watcher failed')
    buyer.shot('bad-focus')
    must_reject('D.focus', lambda: focus_check(bad))


def mixed():
    first = step('purchase', buy, seller, buyer, 'Twobox')
    step('first-title', title, seller, 'Twobox')
    second = step('sale', buy, buyer, seller, 'Sunlamp')
    need(second != first, 'order id collision')

    def both():
        for p in (buyer, seller):
            poll(p, lambda: len(p.rows()) == 2 and
                 {(x['role'], x['direct']) for x in p.rows()} == {('buyer', 'ready'), ('seller', 'unpaid')},
                 'missing role')
            tabs(p, 0)
            choose(p, 'buyer')
            one(p, obj='paymentAddress')
            purchase_title(p, 'Twobox' if p is buyer else 'Sunlamp')
        addresses = [one(p, obj='paymentAddress')['text'] for p in (buyer, seller)]
        need(len(set(addresses)) == 2, 'same payment address')
        choose(buyer, 'seller')
        title(buyer, 'Sunlamp')
        choose(buyer, 'buyer')
        return addresses[1]
    address = step('tabs-titles', both)
    step('automatic', auto_refresh, address, first)

    def after():
        choose(buyer, 'seller')
        one(buyer, obj='orderTitle', text='Sunlamp')
        one(buyer, id='badgeLabel', text='Ready to ship')
        one(buyer, obj='orderHeadline', text='Paid in full and unlocked.')
        need(any(r['id'] == second and r['role'] == 'seller' and r['direct'] == 'paid'
                 for r in buyer.rows()), 'wrong sale updated')
        tabs(buyer, 1)
    step('updated-sale', after)


TRACKING = ('', 'parcel 735281\nparcel 735282', 'parcel 940116\nparcel 940117')
MARK, EDIT, RECEIVE = 'Mark as shipped', 'Edit tracking', 'I received it'
SEND = 'Send update'
TAB, RETURN = 0x01000001, 0x01000004


class ReturnIgnored(AssertionError):
    """Continue collecting diagnostics, but never allow a pass."""


def press(p, key, query):
    need(one(p, **query)['activeFocus'], f'no keyboard focus on {query}')
    response = p.ask('key', key=key, **query)
    need(response.get('ok'), f'key {key} on {query}: {response}')


def send_return():
    press(seller, RETURN, button(SEND))
    for _ in range(30):
        if not seller.find(obj='trackingEditor'):
            return
        time.sleep(0.1)
    raise ReturnIgnored('Return did not submit Send update')


def tracking_dialog(key, seq):
    label = MARK if seq == 1 else EDIT
    seller.click(card=key, **button(label))
    editor = dict(obj='trackingEditor')
    seller.wait(**editor)
    one(seller, id='confirmText', text='Tracking (optional). Only the buyer can read this update.')
    field = one(seller, **editor)
    need(field['activeFocus'] and field['text'] == TRACKING[seq - 1], 'wrong focus or previous tracking')
    seller.shot(f'editor-{seq}')
    seller.type(TRACKING[seq], **editor)
    field = one(seller, **editor)
    need(field['text'] == TRACKING[seq] and field['activeFocus'] and field['valid']
         and one(seller, **button(SEND))['enabled'], 'typing did not produce the exact two lines')
    seller.shot(f'typed-{seq}')
    if MODE == 'S' and seq == 1:
        press(seller, TAB, editor)
        back = button('Go back')
        need(one(seller, **back)['activeFocus'], 'first Tab missed Go back')
        seller.shot('tab-back')
        press(seller, TAB, back)
        need(one(seller, **button(SEND))['activeFocus'] and one(seller, **editor)['text'] == TRACKING[seq],
             'second Tab missed Send update or changed the text')
        fact('focus', ['trackingEditor', 'Go back', SEND])
    else:
        seller.click(**button(SEND))
        until(lambda: not seller.find(**editor), 10, 'editor still open')


def quiet_purchase(key, label):
    subtitle = one(buyer, obj='ordersSubtitle')['text']
    count = buyer.ev('ordersPage.filterCounts.action', obj='ordersList')
    attention = buyer.ev('ordersPage.roleCounts.buyer.attention', obj='ordersList')
    marks = buyer.find(tab='roleTab_buyer', text='!')
    need(count == attention == 0 and 'attention' not in subtitle.lower() and '1 order' in subtitle
         and not marks, f'{subtitle}, counts {count}/{attention}, marks {marks}')
    if MODE == 'S':
        tab = one(buyer, obj='roleTab_buyer', text='Purchases (1)')
        need(tab['checked'] and tab['attention'] == 0, str(tab))
    action = button(RELEASE if ESCROW else RECEIVE)
    need(buyer.ask('park').get('ok'), 'cannot park pointer')
    time.sleep(0.35)
    control = one(buyer, card=key, **action)
    alpha = buyer.ev('background.color.a', card=key, **action)
    need(control['enabled'] and not control['highlighted'] and alpha == 0, 'primary or disabled: ' + str(control))
    fact(label + '.buyer', dict(subtitle=subtitle, action=count, attention=attention, marks=len(marks),
                                tab_visible=MODE == 'S', highlighted=control['highlighted'], alpha=alpha))


def check_tracking(p, key, text, completed, label):
    if completed:
        p.click(obj='detailsButton', card=key, text='Details')
        p.reveal(obj='orderTracking', card=key)
    area = one(p, obj='orderTracking', card=key)
    need(area['text'] == text and area['readOnly'] and area['fullyVisible']
         and area['contentHeight'] <= area['h'] + 1, f'{p.name} tracking clipped or stale: {area}')
    if completed:
        p.shot(label + '-details')
        p.click(obj='detailsButton', card=key, text='Hide details')


def shipping_card(d, p, seq, completed, label):
    # Wait for the real visible delegate first. In particular do not use poll(),
    # Refresh, a navigation event, or a worker getter to make the buyer update.
    badge = ('Completed' if completed else 'Shipped' if seq else
             'Ready to ship' if p is seller else 'In escrow' if d.escrow else 'Paid')
    ref = d.oid if p is buyer else d.oid + '@' + buyer.address
    prefix = p.name + ':' + ref + ':'
    started = time.monotonic()

    def updated():
        matches = [b for b in visible(p, id='badgeLabel', text=badge) if b['card'].startswith(prefix)]
        if len(matches) != 1:
            return
        key = matches[0]['card']
        if seq and not completed and not visible(p, card=key, obj='orderTracking', text=TRACKING[seq]):
            return
        if not completed and p is seller and not visible(p, card=key, **button(EDIT if seq else MARK)):
            return
        if not completed and seq and p is buyer and not visible(p, card=key, **button(RELEASE if d.escrow else RECEIVE)):
            return
        return key

    key = until(updated, 300, f'{p.name}: automatic {badge} revision {seq}', 1)
    def current():
        rows = [o for o in p.rows() if o['id'] == d.oid and o['role'] == p.name]
        if len(rows) == 1 and (d.escrow or rows[0]['direct'] == 'paid'):
            return rows[0]
    row = until(current, 150, p.name + ': payment after restart')
    status = 'completed' if completed else 'shipped' if seq else ''
    need(row['signed'] and key == prefix + row['content_id'] and row['seller_id'] == seller.address
         and row['customer_id'] == buyer.address and row['shippingStatus'] == status
         and row['tracking'] == TRACKING[seq] and not row['shippingError'] and not row['shippingBusy']
         and row['canReceive'] == (p is buyer and not d.escrow and status == 'shipped')
         and row['canShip'] == (p is seller and not completed), str(row))
    card = one(p, obj='orderCard', card=key)
    need(not card['showPayment'] and not p.find(obj='paymentAddress', card=key), 'payment panel returned')
    if d.escrow:
        e = record(p)
        need(e['phase'] == ('settled' if completed else 'funded') and e['finished'] == completed
             and e['mode'] == '2-of-3' and not e['error'], 'escrow changed unexpectedly')
    else:
        need(row['direct'] == 'paid' and not row.get('locked'), 'payment not unlocked')
    if p is seller or d.escrow or completed or not seq:
        need(not p.find(card=key, **button(RECEIVE)), 'unexpected separate receipt')
    if p is buyer or seq:
        need(not p.find(card=key, **button(MARK)), 'unexpected ship action')
    if p is buyer or not seq or completed:
        need(not p.find(card=key, **button(EDIT)), 'unexpected edit action')
    if completed:
        one(p, obj='filterTab_completed', text='Completed (1)')
        if not d.escrow:
            one(p, card=key, obj='orderHeadline',
                text='You confirmed delivery.' if p is buyer else 'The buyer confirmed delivery.')
    elif seq:
        need(card['statusTone'] == 'neutral', 'shipped card not neutral')
        if d.escrow:
            headline = ('Release payment only after your order arrives.' if p is buyer
                        else 'Waiting for the buyer to release payment.')
        else:
            headline = ('Confirm once your order arrives.' if p is buyer
                        else 'Waiting for the buyer to confirm delivery.')
        one(p, obj='orderHeadline', card=key, text=headline)
        if p is buyer:
            quiet_purchase(key, label)
    if seq:
        check_tracking(p, key, TRACKING[seq], completed, label)
    else:
        need(not p.find(obj='orderTracking', card=key), 'tracking before shipment')
    fact(label + '.' + p.name + '.card', dict(key=key, badge=badge, tracking=row['tracking'],
                                            seconds=round(time.monotonic() - started, 2)))
    return key


def checkpoint(d, label, seq, completed=False):
    for p in (buyer, seller):
        if not p.offline:
            shipping_card(d, p, seq, completed, label)
        fact(label + '.' + p.name + '.db', d.stored(p, seq, TRACKING[seq], completed))
    if not (d.escrow and completed):
        fact(label + '.funds', d.funds())


def send_update(d, seq, label):
    key = step(label + '-before', shipping_card, d, seller, seq - 1, False, label + '-before')
    observer = None if buyer.offline else (buyer.app.pid, buyer.daemon.pid)
    step(label + '-dialog', tracking_dialog, key, seq)
    if MODE == 'S' and seq == 1:
        try:
            step('return', send_return)
        except ReturnIgnored:
            # Preserve the failing step and nonzero exit. Collect the remaining
            # evidence separately, only if focus is still on the same button.
            fact('return_failed', True)
            step('diagnostic-space', press, seller, 32, button(SEND))
    def local_update():
        shipping_card(d, seller, seq, False, label + '-local')
        fact(label + '.local.db', d.stored(seller, seq, TRACKING[seq], False))
    step(label + '-seller', local_update)
    if buyer.offline:
        def offline_ship():
            fact('offline.buyer.db', d.stored(buyer, 0, '', False))
            fact('offline.seller.db', d.stored(seller, seq, TRACKING[seq], False))
            fact('offline.ship.funds', d.funds())
        step('offline-ship', offline_ship)
        step('buyer-online', buyer.resume)
    step(label, checkpoint, d, label, seq)
    if observer:
        need(observer == (buyer.app.pid, buyer.daemon.pid), 'buyer restarted during automatic update')
        fact(label + '.observer_pids', observer)


def receive(d, seq):
    key = shipping_card(d, buyer, seq, False, 'before-receipt')
    buyer.click(card=key, **button(RECEIVE))
    buyer.wait(**button('Confirm receipt'))
    one(buyer, id='confirmText', text='Did your order arrive? Payment is complete. This only tells the seller you received it.')
    need(not buyer.find(obj='trackingEditor'), 'tracking editor on receipt')
    fact('unconfirmed.db', d.stored(buyer, seq, TRACKING[seq], False))
    buyer.shot('confirm-receipt')
    buyer.click(**button('Confirm receipt'))
    until(lambda: not buyer.find(**button('Confirm receipt')), 10, 'receipt dialog stayed open')
    shipping_card(d, buyer, seq, True, 'received')
    if seller.offline:
        fact('offline.received.db', d.stored(buyer, seq, TRACKING[seq], True))
        fact('offline.waiting.db', d.stored(seller, seq, TRACKING[seq], False))
        fact('offline.receipt.funds', d.funds())


def show_roles():
    # A single-role window hides the tab bar. One unpaid reverse order
    # exposes the actual Purchases tab without changing either balance.
    for p in (buyer, seller):
        until(lambda: visible(p, obj='roleTab_' + p.name), 240, p.name + ': second role not available')
        if not p.ev('active', obj='roleTab_' + p.name):
            choose(p, p.name)


def restart_pair(d, label, completed):
    for p in (buyer, seller):
        p.shutdown()
        p.shot(label + '-offline')
    checkpoint(d, label + '-on-disk', 2, completed)
    for p in (buyer, seller):
        p.resume()
    show_roles()
    checkpoint(d, label, 2, completed)


def shipping():
    oid = step('order', buy, seller, buyer, 'Twobox')
    address = step('unpaid', direct_state, oid, 'ready', 0, 'unpaid')
    tx = step('transfer', transfer, address, PRICE)
    step('unlocked', direct_state, oid, 'paid', PRICE, 'unlocked', address)
    d = step('bind', Delivery, buyer, seller, oid, address, PRICE, tx, False)
    step('paid', checkpoint, d, 'paid', 0)
    if MODE == 'S':
        reverse = step('tab-control', buy, buyer, seller, 'Sunlamp')
        need(reverse != oid, 'duplicate reverse order')
        step('roles', show_roles)
        step('ready', checkpoint, d, 'ready', 0)
    else:
        step('buyer-offline', buyer.shutdown)
    send_update(d, 1, 'shipped')
    seq = 1
    if MODE == 'S':
        seq = 2
        send_update(d, seq, 'edited')
        step('restart-shipped', restart_pair, d, 'restart-shipped', False)
    else:
        step('seller-offline', seller.shutdown)
    step('receive', receive, d, seq)
    if seller.offline:
        step('seller-online', seller.resume)
    step('completed', checkpoint, d, 'completed', seq, True)
    if MODE == 'S':
        step('restart-completed', restart_pair, d, 'restart-completed', True)
    need(not R['facts'].get('return_failed'), 'Return failed; subsequent steps are diagnostic only')


class ScenarioTimeout(BaseException):
    """Never swallowed by an RPC retry or a transient socket error handler."""


def interrupted(signum, frame):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise ScenarioTimeout('run interrupted or timed out')


def run():
    step('setup', setup)
    {'S': shipping, 'S-offline': shipping, 'S-escrow': escrow,
     'A': direct, 'B': escrow, 'C-refund': escrow, 'C-dispute': escrow, 'D': mixed}[MODE]()


def main():
    signal.signal(signal.SIGTERM, interrupted)
    try:
        try:
            run()
        finally:
            cleanup()
        R['status'] = 'ok'
    except BaseException:
        R.update(status='FAIL', error=traceback.format_exc())
        raise
    finally:
        for path in list(OUT.glob('*.log')) + list(OUT.glob('*.out')):
            data = path.read_bytes()
            for p in people:
                if p.words:
                    data = data.replace(p.words.encode(), b'[seed]')
            path.write_bytes(data)
        save()


if __name__ == '__main__':
    main()
