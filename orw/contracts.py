"""Static contracts for the Qt 5 window harness. No app imports or network access."""
import ast
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAIN = 'pages/MainPage'
CHECK = 'pages/OrderCheckoutPage'
ORDERS = 'pages/subpages/OrdersPage'
CARD = 'components/OrderCard'
WALLET = 'pages/subpages/WalletPage'
PRODUCT = 'components/ProductDialog'
IDS = {
    MAIN: '''newUserButton walletNameField walletPasswordField walletPasswordConfirmField generateKeysButton
             walletPageNextButton optNameField registerButton restoreFromSeedButton seedInput
             walletRestoreHeightField loginButton''',
    'components/NavigationalBar': 'walletButton shopButton ordersButton cartButton cartButtonText',
    'pages/subpages/StorePage': 'addProductButton',
    PRODUCT: 'productNameField productPriceField productQuantityField currencyBox productDescriptionEdit chooseFileButton listProductButton',
    'components/InventoryTable': 'editIcon quantityField saveQuantityButton',
    'components/SearchBar': 'searchField searchButton',
    'components/CatalogGrid': 'productImage',
    'components/CatalogList': 'productImage',
    'main': 'settingsButton',
    CHECK: 'editor riskAccepted',
    CARD: 'badgeLabel',
    ORDERS: 'backupText confirmText',
    WALLET: 'addressField amountField sendButton',
}
OBJECTS = {
    'pages/ProductPage': 'productTitleText productGallery',
    'pages/CartPage': 'cartList',
    'components/CartItemRow': 'cartItemRow',
    CHECK: 'checkoutScroll placeOrder checkoutFeedback escrowOffHint',
    'components/SettingsDialog': 'escrowSwitch',
    CARD: '''orderCard orderPhoto orderTitle orderHeadline orderAmount orderSubline orderTracking
             moneroIcon detailsButton detailsDrawer''',
    ORDERS: 'ordersList ordersSubtitle refreshButton trackingEditor',
    'components/EscrowPayment': 'paymentAddress paymentQr',
}
# Runtime strings from models, formatted quantities and nested controls.
BINDINGS = {
    MAIN: ['(index + 1) + ".   " + modelData'],
    'components/NavigationalBar': ['text: !User.logged ? "0" : User.cartQuantity'],
    'pages/subpages/StorePage': ['"Inventory"'],
    'components/TabBar': ['delegate: Button {', 'text: modelData'],
    PRODUCT: ['"XMR"', '"Finalize"', '"Escrow"', '"Multisig"', '"Monero"', '"Shipping"', '"Standard"',
              'text: modelData.name', 'CheckBox {', 'Backend.saveProductImages'],
    'components/InventoryTable': ['"Save"', 'User.setStockQuantity(modelData.key, quantityField.text)'],
    'pages/CatalogPage': ['(Results: %3)'],
    'components/RadioButton': ['RadioButton {', 'checked: true'],
    'components/NoticeBanner': ['root.text'],
    'components/ActionButton': ['Button {', 'text: root.text'],
    'pages/ProductPage': ['"Add to cart"', 'text: productPage.productName', 'listing: productPage.listing',
                          'listingKey: productPage.listingKey', 'productPage.handleAddToCart()'],
    'components/ProductGallery': ['ListingThumbnail {', 'listing: root.listing'],
    'components/ListingThumbnail': ['"No photo"', 'id: photo', 'id: img', 'source: root.useListing', 'root.emptyText'],
    'components/ListingImage': ['"image://listing/"', 'record.manifest', '"/cover"', 'source: imageSource('],
    'components/CartItemRow': ['text: root.titleText', 'root.r.itemKey'],
    'components/CartSummary': ['"Proceed to Checkout"', '"1 order"', '"%1 orders (by seller)"', 'root.summary.canCheckout'],
    'pages/CartPage': ['CartItemRow {', 'CartSummary {', 'OrderCheckoutPage.qml'],
    CHECK: ['objectName: modelData[0]', 'TextField {', 'objectName: "payment" + index', 'C.RadioButton {',
            '"Escrow with an arbiter"', '"Escrow without an arbiter"', '"Pay the seller directly"', '"Pay the sellers directly"',
            'Escrow is turned off, so you can only pay the seller directly.', 'page.option === 2',
            'I trust this seller and accept the risk', 'I trust these sellers and accept the risk',
            '"Place order"', '"Place orders"', '"Order placed."', '"%1 orders placed."',
            'Your orders changed. Check the highlighted items, then click Place orders again.',
            'Stock %1 → %2', 'page.summary.total', 'page.summary.issue', 'summary.reviewed',
            'id: page', 'checked: page.option === index', 'visible: page.option === 1 || page.option === 2',
            'page.submit()', 'User.checkout(note, paymentOption, reviewed)'],
    'components/CheckoutSummary': ['text: line.item.title', 'text: line.item.note'],
    'components/SectionCard': ['text: root.title'],
    'components/SettingsDialog': ['TabButton {', 'text: qsTr("Escrow")', 'changes.experimental_escrow = checked'],
    WALLET: ['"Send"', '"Transfer"', 'Please enter your wallet password', '"OK"'],
    CARD: ['TextEdit {', 'text: root.shippingAddress', 'root.autoShowShipping || root.expanded',
           'text: model.text', '"Items"', '"Details"', '"Hide details"', 'imageName: item ? item.image'],
    'components/EscrowPayment': ['"Copy address"', '"Copy amount"', 'image://wallet_qr/'],
    ORDERS: ['objectName: (role ? "roleTab_" : "filterTab_") + modelData.key',
             'key: "buyer"', 'key: "seller"', 'key: "completed"', 'key: "cancelled"',
             'order.id + "@" + order.customer_id', 'order.content_id', 'ordersPage.shippingText(order.shipping_address)',
             'filterCounts.action', 'roleCounts', 'id: ordersPage', 'id: trackingEditor', 'model: cardsModel',
             'id: goBack', 'ordersPage.amount(escrow ? escrow.amount : order.total) + " XMR"', 'cardKey: model.cardKey', 'text: "!"',
             'Send exactly %1 XMR once.', 'Payment address ready. Check with the seller before you pay.',
             'No payment received.', 'Received %1 XMR. %2 XMR left.', 'Partial payment received.',
             'Paid in full.', 'Paid in full and unlocked.', 'Action needed', 'In progress', '"Paid"',
             'Ready to ship', 'Buyer %1', 'In escrow', 'Payment is in escrow. You can ship the order.',
             'Release payment only after your order arrives.', 'Escrow · %1', '"2-of-3"', 'Dispute',
             'Open escrow (experimental)', 'Open escrow for %1 XMR?', '"Accept"', 'Accept escrow for %1 XMR?',
             'Back up to see the address', '"Back up"', 'I saved it', 'Approve release',
             'to the seller, minus the network fee?', 'Refund buyer', 'Refund the buyer?', 'Open dispute',
             'Open a dispute?', 'Rule for seller', 'Rule for the seller?', 'You can’t undo this.', '"Confirm"',
             'Yes, do it', 'Mark as shipped', 'Edit tracking', 'I received it', 'Go back', 'Send update',
             'Tracking (optional). Only the buyer can read this update.', 'Confirm receipt',
             'Did your order arrive? Payment is complete. This only tells the seller you received it.',
             'Shipped', 'Completed', 'Refunded', 'You confirmed delivery.', 'The buyer confirmed delivery.',
             'Confirm once your order arrives.', 'Waiting for the buyer to confirm delivery.',
             'Waiting for the buyer to release payment.', '1 order', '1 needs attention',
             'Purchases', 'Sales', 'Closed', '%1 (%2)'],
}


def check_selectors(repo):
    qrc = (repo / 'qml.qrc').read_text()
    sources = {}
    for file in IDS.keys() | OBJECTS.keys() | BINDINGS.keys():
        path = 'qml/' + file + '.qml'
        assert '>' + path + '</file>' in qrc, path
        code = (repo / path).read_text()
        sources[file] = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
                               lambda m: m[0] if m[0].startswith('"') else "", code, flags=re.S | re.M)
    for kind, groups in [('id', IDS), ('obj', OBJECTS)]:
        for file, names in groups.items():
            for name in names.split():
                pattern = r'\bid:\s*' + name + r'\b' if kind == 'id' else r'objectName:\s*"' + name + '"'
                assert re.search(pattern, sources[file]), (file, name)
    generated = {'roleTab_buyer', 'roleTab_seller', 'filterTab_completed', 'filterTab_cancelled'}
    selectors = {'id': set(' '.join(IDS.values()).split()), 'obj': set(' '.join(OBJECTS.values()).split()) | generated}
    selectors.update(tab=generated, scope={'productGallery', 'orderPhoto'})
    literals = set()
    for name in ('flows.py', 'lab.py'):
        for node in ast.walk(ast.parse((HERE / name).read_text())):
            if isinstance(node, ast.keyword) and node.arg in selectors and isinstance(node.value, ast.Constant):
                assert node.value.value in selectors[node.arg], (name, node.lineno, node.value.value)
            if isinstance(node, ast.keyword) and node.arg in ('text', 'has', 'hint', 'type'):
                args = [node.value]
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'button':
                args = node.args
            else:
                continue
            for arg in args:
                for part in (arg.body, arg.orelse) if isinstance(arg, ast.IfExp) else (arg,):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str) and part.value:
                        literals.add(part.value)
    templates = {'2 orders (by seller)': '%1 orders (by seller)', '2 orders placed.': '%1 orders placed.',
                 'Stock 3 → 2': 'Stock %1 → %2', 'Escrow · 2-of-3': 'Escrow · %1',
                 'Completed (1)': 'Completed', 'Closed (1)': 'Closed', 'Purchases (1)': 'Purchases'}
    for value in literals - {'Sunlamp', '0', '2', '3'}:  # fixture data, counts and inventory
        assert any(templates.get(value, value) in code for code in sources.values()), value
    for file, bindings in BINDINGS.items():
        for binding in bindings:
            assert binding in sources[file], (file, binding)
    fields = re.findall(r'\["(\w+)", qsTr\("[^"]+"\)(, true)?\]', sources[CHECK])
    assert [name for name, optional in fields if not optional] == ['name', 'address', 'city', 'zip_code', 'country']
    for filename, members in [('wallet_manager', 'getPrimaryAddress nodeConnect isSynced balanceUnlocked'),
                              ('user_manager', 'getOrders getEscrows isEscrowActive isEscrowEnabled checkout cartQuantity')]:
        header = (repo / 'src/gui' / (filename + '.hpp')).read_text()
        for member in members.split():
            assert re.search(r'Q_(INVOKABLE|PROPERTY).*?\b' + member + r'\b', header), member
    print('QML:', len(sources), 'files,', len(selectors['id']), 'ids,', len(selectors['obj']),
          'object names including tabs, 5 required editors, 3 radio delegates,',
          sum(map(len, BINDINGS.values())), 'binding/text checks,', len(literals), 'literal selectors')


def check_patch(repo):
    script = (HERE / 'go.sh').read_text()
    assert 'https://github.com/chenyiheng162-byte/testshop.git refs/heads/check/s416' in script
    if (repo / '.git').exists():
        ids = subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^', 'HEAD:external/monero-cpp'],
                                      cwd=repo, text=True).splitlines()
        assert len(ids) == 3 and ('REV=' + ids[0] + '\n') in script
        assert all('== ' + sha + ' ]]' in script for sha in ids[1:]), ids
        print('Revision, parent and monero-cpp gitlink OK')
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        dest = Path(tmp)
        files = re.search(r'local patched=\(([^)]+)\)', script)[1].split()
        assert len(files) == 8
        for path in files:
            (dest / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / path, dest / path)
        cmd = [sys.executable, '-B', HERE / 'regtest.py']
        subprocess.run(cmd, cwd=dest, check=True)
        after = {path: (dest / path).read_text() for path in files}
        assert all(after[p] != (repo / p).read_text() for p in files)
        assert after['src/core/wallet/wallet.cpp'].count('.m_regtest = true;') == 6
        assert 'monero_network_type::STAGENET' not in after['src/core/protocol/p2p/node.cpp']
        assert 'fetchNodes(); // Use only local' in after['src/gui/wallet_node_provider.cpp']
        # Force a stale final anchor with all the earlier anchors still valid.
        for path in files:
            shutil.copyfile(repo / path, dest / path)
        last = dest / files[-1]
        last.write_text(last.read_text().replace('m_networkManager.get(QNetworkRequest(url));', '/* missing */'))
        before = [(dest / p).read_bytes() for p in files]
        r = subprocess.run(cmd, cwd=dest, capture_output=True)
        assert r.returncode and b'expected 1 matches, got 0' in r.stderr
        assert before == [(dest / p).read_bytes() for p in files]
        print('Patch: 8 files and stale-anchor rejection OK')


def check_suite():
    # Run the actual stage/suite/dispatch code. Never start a lab, touch /proc or install packages.
    script = (HERE / 'go.sh').read_text()
    body = script[script.index('stage() ('):]
    body = re.sub(r'    echo [^\n]+/proc/[^\n]+', '    :', body)
    assert '/proc/' not in body
    cases = 'S S-offline S-escrow A M E'.split()
    limits = [int(v) for v in re.findall(r'\) limit=(\d+)m', script)]
    assert len(limits) == len(cases) and sum(limits) * 60 + 45 * len(cases) < 169 * 60
    assert 'timeout --kill-after=45s 169m' in script
    stub = r'''
set -euo pipefail
O=$PWD
scenario() {
    echo "$1" >> "$O/order"
    echo "$1"
    if [[ $1 == S && $FAIL == yes ]]; then return 7; fi
    mkdir -p "$O/$1/shots"
    if [[ $1 == M && $FAIL == yes ]]; then
        echo '{"mode":"M","results":{"stock":{"status":"running"}}}' > "$O/M/result.json"
        return 124
    fi
    printf '{"mode":"%s","status":"ok"}\n' "$1" > "$O/$1/result.json"
}
'''
    import json
    for fail in ('yes', 'no'):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as out:
            r = subprocess.run(['bash', '-c', stub + '\nFAIL=' + fail + '\n' + body, 'go.sh', 'test'],
                               cwd=out, capture_output=True, text=True, timeout=15)
            root = Path(out)
            assert r.returncode == (124 if fail == 'yes' else 0), (r.stdout, r.stderr)
            assert (root / 'order').read_text().split() == cases
            assert (root / 'PASS').exists() == (fail == 'no')
            for case in cases:
                assert (root / (case + '.log')).read_text().strip() == case
                assert (root / case / 'shots').is_dir()
                result = json.loads((root / case / 'result.json').read_text())
                bad = fail == 'yes' and case in ('S', 'M')
                assert result['mode'] == case and result['status'] == ('FAIL' if bad else 'ok')
                if bad and case == 'M':
                    assert result['results']['stock']['status'] == 'FAIL'
    print('Shell: six stages, early failure, interrupted checkpoint, continued execution and exit codes OK')
