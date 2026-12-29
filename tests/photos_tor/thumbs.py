"""One cold buyer per job. All UI actions go through lab.Person."""
from io import BytesIO
import re
import sqlite3
import struct
import time

from PIL import Image

VIEWS = {'thumbs-home': 'homePage', 'thumbs-grid': 'gridView',
         'thumbs-list': 'listView', 'thumbs-profile': 'listingsGrid',
         'thumbs-missing': 'homePage', 'thumbs-disabled': 'gridView',
         'thumbs-old-seller': 'gridView', 'thumbs-old-buyer': 'gridView'}
MODES = set(VIEWS)
BASE = '2a65702ddab2849e12056e4b356dba47a028c328'
NAME = 'Postcard sample'


def tagged_photo(png):
    # Big-endian TIFF. IFD0 points to a GPS IFD with two ASCII refs and
    # two triples of rational degrees/minutes/seconds. Offsets start at MM.
    tiff = b'MM\0*' + struct.pack('>IHHHIII', 8, 1, 0x8825, 4, 1, 26, 0)
    tiff += struct.pack('>H', 4)
    for tag, ref, offset in ((1, b'N', 80), (3, b'E', 104)):
        tiff += struct.pack('>HHI4s', tag, 2, 2, ref)
        tiff += struct.pack('>HHII', tag + 1, 5, 3, offset)
    tiff += struct.pack('>I', 0)
    for value in (12, 34, 56, 98, 7, 6):
        tiff += struct.pack('>II', value, 1)
    out = BytesIO()
    Image.open(BytesIO(png)).save(out, 'JPEG', quality=96, exif=b'Exif\0\0' + tiff)
    data = out.getvalue()
    gps = Image.open(BytesIO(data)).getexif().get_ifd(0x8825)
    if gps[1] != 'N' or gps[3] != 'E' or tuple(gps[2]) != (12, 34, 56) or tuple(gps[4]) != (98, 7, 6):
        raise ValueError('bad GPS fixture')
    return data


def clean_jpeg(data):
    with Image.open(BytesIO(data)) as image:
        image.load()
        if (image.format != 'JPEG' or 0x8825 in image.getexif() or
                any(tag == 'APP1' for tag, _ in image.applist) or b'Exif\0\0' in data):
            raise ValueError('expected JPEG without EXIF/GPS or XMP')
        return image.size


def mapped(buyer, key):
    with sqlite3.connect(f'file:{buyer.cfg}/datastore/data.sqlite3?mode=ro', uri=True) as db:
        return db.execute("SELECT 1 FROM mappings WHERE content='listing' AND key=? LIMIT 1", (key,)).fetchone()


def publication(lab, seller, buyer, result):
    photo = tagged_photo(lab.png(1536, 1152, (170, 50, 80), 'postcard'))
    lab.need(1024 * 1024 < len(photo) <= 2 * 1024 * 1024, 'bad input size')
    seller.sell(NAME, [photo])
    key, product = lab.until(lambda: seller.listings(products=True).get(NAME), 60, 'seller record')
    lab.need(re.fullmatch('[0-9a-f]{64}', key), 'listing key')
    folder = seller.cfg / 'datastore/listings' / key
    original, = product['images']
    preview = product.get('thumbnail_image')
    old = seller.dir().name == 'old'
    lab.need(('thumbnail_image' in product) != old, 'wrong publication format')
    files, keys = {}, {}
    for kind, record in [('original', original)] + ([] if old else [('thumb', preview)]):
        lab.need(re.fullmatch(r'[0-9a-f]{64}\.jpg', record['name']), 'unsafe image name')
        file = folder / record['name']
        lab.until(file.is_file, 30, kind + ' not saved')
        data = file.read_bytes()
        w, h = clean_jpeg(data)
        step = record['piece_size']
        lab.need(record['name'] == lab.sha3(data) + '.jpg' and record['id'] == 0 and
                 len(data) == record['size'] and step > 0 and
                 record['pieces'] == [lab.sha3(data[i:i+step]) for i in range(0, len(data), step)],
                 'stored bytes differ from ' + kind + ' manifest')
        if kind == 'thumb':
            lab.need(len(data) <= step == 32768 and (w, h) == (256, 192), 'bad preview size')
        else:
            lab.need(len(data) > 1024 * 1024 and (w, h) == (1536, 1152), 'original too small')
        manifest = lab.key_of(key, record).split(':', 2)[2]
        keys[kind] = 'image:' + key + ':' + ('thumb:' if kind == 'thumb' else '') + manifest
        files[kind] = file
        (lab.OUT / (kind + '.jpg')).write_bytes(data)
        result[kind] = dict(bytes=len(data), width=w, height=h, gps=False, digest=lab.sha3(data))
        # Also compare with the actual input so a blank or unrelated
        # publisher-generated file cannot become its own reference.
        reference = lab.OUT / ('input-' + kind + '.png')
        Image.open(BytesIO(photo)).resize((w, h)).save(reference)
        result[kind]['input_rmse'] = lab.rmse(reference, file)
        lab.need(result[kind]['input_rmse'] < .1, kind + ' differs from input')
    result['input_gps'] = True
    lab.until(lambda: mapped(buyer, key), 240, 'listing never announced to buyer')
    lab.need(not (buyer.cfg / 'datastore/listings' / key).exists(), 'buyer has local photos')
    return files, keys


def traces(folder):
    streams = []
    for name in ('neroshop', 'neroshopd'):
        lines = (folder / (name + '.trace')).read_text().splitlines()
        if not lines or lines[0] != 'active':
            raise ValueError(name + ' observer saw no protobuf queries')
        streams.append(lines[1:])
    return streams


def requests(folder, mark, keys):
    # Reject every unknown request in the interval, including other listings.
    by_key = {value: kind for kind, value in keys.items()}
    result = {'local': [], 'remote': [], 'tor': []}
    for index, lines in enumerate(traces(folder)):
        if lines[:len(mark[index])] != mark[index]:
            raise ValueError('truncated trace')
        for line in lines[len(mark[index]):]:
            op, key = line.split()
            if key not in by_key:
                raise ValueError('unexpected image key ' + key[:90])
            if index:
                result['tor'].append([by_key[key], int(op)])
            elif op in ('local', 'remote'):
                result[op].append(by_key[key])
            else:
                raise ValueError('invalid IPC trace')
    return result


def click_time(p, **control):
    p.wait(enabled=True, **control)
    start = time.monotonic()
    if not p.ask('click', **control).get('ok'):
        raise RuntimeError('click failed: ' + str(control))
    return start


def toggle(lab, buyer, enabled):
    buyer.click(id='settingsButton')
    buyer.click(id='generalSettingsButton')
    for _ in range(50):
        switch = buyer.wait(id='thumbnailSwitch')[0]
        if switch['unclipped']:
            break
        # Inside the settings ScrollView, away from combo boxes.
        buyer.ask('wheel', id='thumbnailSwitch', x=300, y=switch['window_h'] / 2 + 50, delta=-120)
        time.sleep(.25)
    lab.need(switch['unclipped'] and switch['checked'] != enabled, 'unexpected automatic loading setting')
    buyer.click(id='thumbnailSwitch')
    lab.need(buyer.find(id='thumbnailSwitch')[0]['checked'] == enabled, 'switch did not toggle')
    buyer.shot('auto-on' if enabled else 'auto-off')
    buyer.click(id='closeButton', type='Button')
    lab.until(lambda: not buyer.find(id='thumbnailSwitch'), 10, 'settings still open')


def scroll(lab, buyer, query, away):
    # The home repeater stays instantiated. Require the binding to clear
    # the source, not just a wheel event or an obscured window.
    def moved():
        f = buyer.wait(**query)[0]
        if away:
            return not f['inRange'] and not f['shown'] and not f['source'] and f['status'] == 0
        return f['unclipped'] and f['inRange']

    if moved():
        return
    for _ in range(60):
        lab.need(buyer.ask('wheel', x=400, y=370, delta=120 if away else -120, **query).get('ok'), 'wheel')
        time.sleep(.2)
        if moved():
            time.sleep(.35)
            if moved():
                return
    raise RuntimeError('home card failed to scroll ' + ('out of range' if away else 'into view'))


def wait_image(lab, buyer, query, url, error=False):
    last = []
    def ready():
        last[:] = buyer.find(**query)
        for f in last:
            if not f['unclipped'] or f['source'] != url:
                continue
            if f['status'] == 3 and query.get('card') and not error:
                raise RuntimeError('card failed to load')
            if query.get('card') and not (f['inRange'] and f['settled'] and
                                          f['automatic'] == (not url.endswith('/local')) and
                                          f['placeholder'] == error):
                continue
            if f['status'] == (3 if error else 1):
                return f
    try:
        return lab.until(ready, 360, 'expected image in ' + str(query), .1)
    except RuntimeError:
        lab.say('image state', query, last)
        raise


def capture(lab, buyer, query, url, file, label, start, error=False):
    item = wait_image(lab, buyer, query, url, error)
    elapsed = round(time.monotonic() - start, 3)
    # The StackView transition or a second seller listing can still
    # move the delegate after it becomes Ready. Crop only a stable shot.
    for _ in range(3):
        shot = buyer.shot(label)
        now = wait_image(lab, buyer, query, url, error)
        if all(now[k] == item[k] for k in ('sx', 'sy', 'w', 'h')):
            break
        item = now
    else:
        raise RuntimeError('image moved during screenshot')
    if error:
        # Composite the real transparent placeholder on this tile's background.
        with Image.open(shot) as screen:
            bg = screen.convert('RGB').getpixel((item['sx'] + 1, item['sy'] + 1))
        icon = Image.open(lab.HERE.parents[1] / 'assets/images/image_gallery.png').convert('RGBA')
        flat = Image.new('RGB', icon.size, bg)
        flat.paste(icon, mask=icon.getchannel('A'))
        file = lab.OUT / 'placeholder.png'
        flat.save(file)
        item['pw'] = item['ph'] = min(item['w'], item['h'])
    minimum = 350 if label == 'page' else 110
    lab.need(min(item['pw'], item['ph']) >= minimum, 'image too small on screen')
    painted = lab.on_screen(buyer, item, file, label, screen=shot)
    lab.need(painted['rmse'] < .1, f'{label} painted wrong: {painted}')
    return dict(seconds=elapsed, shot=shot.name, status=item['status'],
                placeholder=item.get('placeholder', False), **painted)


def run(lab):
    from verify import verify_thumbs
    mode = lab.MODE
    seller, buyer = lab.people
    r = lab.R['thumbs'] = {'view': VIEWS[mode]}
    for p in (buyer, seller):
        r[p.name] = p.dir().name
        r[p.name + '_sha'] = (p.dir() / 'revision').read_text().strip()
        p.up(login=False)
        p.register()
    missing = mode == 'thumbs-missing'
    disabled = mode == 'thumbs-disabled'
    old_buyer = mode == 'thumbs-old-buyer'
    lab.need(buyer.ask('resize', w=1100, h=600 if missing else 1500).get('ok'), 'resize')
    # Park on an unrelated search before publishing. The initial Home model
    # retries empty queries even while covered. No card may warm the cache.
    buyer.type('Vacant', id='searchField')
    buyer.click(id='searchButton')
    buyer.wait(id='pageResultsDisplay')
    if disabled:
        toggle(lab, buyer, False)
    if mode == 'thumbs-list':
        buyer.click(text='List view', type='Button')
        lab.need(buyer.find(text='List view', type='Button')[0]['checked'], 'list toggle')
    if mode == 'thumbs-profile':
        # ProductPage is the route to ProfilePage. Finish this separate
        # product before the target even exists, including its grid preview.
        seller.sell('Gateway sample', [lab.photo(120000, (40, 150, 60), 'gateway')])
        buyer.type('Gateway', id='searchField')
        buyer.click(id='searchButton')
        lab.until(lambda: any(f['status'] == 1 for f in buyer.find(card=True, inside='gridView')),
                  180, 'gateway card')
        buyer.open_card()
        lab.until(lambda: any(f['status'] == 1 for f in buyer.pictures()[0]), 240, 'gateway photo')
        buyer.shot('gateway')
    mark = traces(lab.LOOP)
    r['trace_start'] = [len(stream) for stream in mark]
    files, keys = publication(lab, seller, buyer, r)
    kind = 'thumb' if 'thumb' in keys else 'original'
    query = dict(card=True, inside=r['view'])
    def url(k, purpose):
        _, listing, manifest = keys[k].split(':', 2)
        return f'image://listing/{listing}/{files[k].name}/{manifest}/{purpose}'

    def snapshot(label):
        r[label] = requests(lab.LOOP, mark, keys)
        lab.save()

    if missing:
        hidden = files['thumb'].with_suffix('.missing')
        files['thumb'].rename(hidden)
    try:
        if r['view'] == 'homePage':
            control = dict(id='neroshopLogoImageButton')
        elif mode == 'thumbs-profile':
            control = dict(id='sellerNameText')
        else:
            buyer.type('Postcard', id='searchField')
            control = dict(id='searchButton')
        snapshot('before')
        start = click_time(buyer, **control)
        if not old_buyer:
            if r['view'] == 'homePage':
                scroll(lab, buyer, query, False)
            source = url(kind, 'local' if disabled else 'card')
            r['card'] = capture(lab, buyer, query, source, files[kind], 'card', start, missing or disabled)
            time.sleep(5 if disabled else 2)
            snapshot('card_requests')
        if missing:
            scroll(lab, buyer, query, True)
            r['away'] = buyer.shot('out-of-range').name
            start = time.monotonic()
            scroll(lab, buyer, query, False)
            r['returned'] = capture(lab, buyer, query, source, None, 'returned', start, True)
            time.sleep(5)
            snapshot('after_scroll')
        if disabled:
            # A positive control in the same window rules out a dead observer
            # or an unavailable listing giving us a false zero.
            start = time.monotonic()
            toggle(lab, buyer, True)
            r['enabled'] = capture(lab, buyer, query, url(kind, 'card'), files[kind], 'enabled', start)
            snapshot('enabled_requests')
        if missing or old_buyer:
            if missing:
                lab.need(buyer.ask('resize', w=1100, h=1150).get('ok'), 'resize')
                scroll(lab, buyer, query, False)
                target = query
            else:
                target = dict(id='productImage', inside='gridView')
                buyer.wait(180, **target)
                buyer.shot('old-grid')
            snapshot('before_page')
            mark = traces(lab.LOOP)
            start = click_time(buyer, **target)
            buyer.wait(120, text='Add to cart')
            r['page'] = capture(lab, buyer, dict(id='productImage', inside='productPage'),
                                url('original', 'cover'), files['original'], 'page', start)
            snapshot('page_requests')
    finally:
        if missing:
            hidden.rename(files['thumb'])
    verify_thumbs(mode, r)
    return r
