"""Replay the fallback walk without starting Xvfb or a network namespace."""
import ast
import json
import re
from pathlib import Path
from unittest.mock import Mock

here = Path(__file__).resolve().parent
catalog = (here.parents[2] / 'qml/pages/CatalogPage.qml').read_text()
catalog_ids = set(re.findall(r'^\s*id: (\w+)', catalog, re.M))
assert 'catalogStack' in catalog_ids and 'property var currentItem: this.itemAt(this.currentIndex)' in catalog
assert catalog.index('NeroshopComponents.CatalogGrid {') < catalog.index('NeroshopComponents.CatalogList {')

# Load just the walk and assertions. Importing lab.py configures the CI host.
tree = ast.parse((here / 'lab.py').read_text())
tree.body = [item for item in tree.body if getattr(item, 'name', '') in
             ('fallback', 'expect', 'need', 'Regression')]
exec(compile(tree, 'lab.py', 'exec'))
time = Mock()
until = lambda probe, *_: probe()
check = lambda name, person, action, **kwargs: action()
pages = ['product', 'profile', 'home', 'grid', 'list', 'inventory']
thumbnail = 'image://listing?id=item&image_id=thumbnail.jpg'


def replay(bad_page=None, status=1):
    global account
    p = Mock()
    p.find.return_value = [{'status': 1, 'source': 'full.jpg'}]
    in_catalog = False
    view = None
    visited = []

    def search(word, count):
        nonlocal in_catalog
        assert (word, count) == ('Legacy', 1)
        in_catalog = True

    def click(*, text=None, **kwargs):
        nonlocal view, in_catalog
        if text in ('Grid view', 'List view'):
            view = text.split()[0].lower()
        elif kwargs.get('id') == 'shopButton':
            in_catalog = False

    def evaluate(expr, *, id):
        # The driver sees CatalogPage's ids, not internal component root ids.
        if in_catalog and id not in catalog_ids:
            raise RuntimeError(id + ' not found')
        if expr == 'JSON.stringify(productPage.model)':
            return json.dumps({'key': 'item', 'product_images': [{'name': 'full.jpg'}]})
        if id == 'catalogStack' and expr == 'currentIndex':
            return ['grid', 'list'].index(view)
        target, data = expr.split(' = ')
        if id == 'catalogStack':
            assert target == 'currentItem.model'
            page = view
        else:
            page = {'productNameText': 'product', 'profilePage': 'profile',
                    'homePage': 'home', 'ciInventoryList': 'inventory'}[id]
        visited.append(page)
        row = {'key': 'item'}
        if page == 'list':
            row['product_images'] = []
        assert json.loads(data) == (row if page == 'product' else [row])
        p.wait.return_value = [{'status': status if page == bad_page else 1,
                                'source': 'full.jpg' if page == bad_page and status == 1 else thumbnail}]

    p.search.side_effect = search
    p.click.side_effect = click
    p.ev.side_effect = evaluate
    account = lambda: p
    fallback()
    assert visited == pages


replay()
for page in pages:
    for status in (1, 3):
        try:
            replay(page, status)
        except Regression:
            continue
        raise AssertionError(f'{page} accepted a wrong URL or failed image')
print('PASS fallback navigation, metadata and six thumbnail URL/status checks')
