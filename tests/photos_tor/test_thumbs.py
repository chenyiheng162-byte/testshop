"""Offline controls for the cloud evidence. No applications, wallets or sockets."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

import thumbs
import verify


def example(mode):
    empty = dict(local=[], remote=[], tor=[])
    preview = dict(local=['thumb'], remote=['thumb'], tor=[['thumb', 0]])
    full = dict(local=['original'], remote=['original'],
                tor=[['original', i * 98304] for i in range(14)])
    photo = dict(file='1536x1152', seconds=1.5, shot='photo.png', rmse=.02, placeholder=False, status=1)
    error = dict(photo, placeholder=True, status=3)
    t = dict(view=thumbs.VIEWS[mode], before=empty, input_gps=True,
             original=dict(bytes=1300000, input_rmse=0, gps=False, digest='a' * 64))
    for role in ('buyer', 'seller'):
        old = mode == 'thumbs-old-' + role
        t[role] = 'old' if old else 'new'
        t[role + '_sha'] = thumbs.BASE if old else 'f' * 40
    if mode != 'thumbs-old-seller':
        t['thumb'] = dict(bytes=10000, input_rmse=.02, width=256, height=192, gps=False, digest='b' * 64)
    if mode == 'thumbs-old-buyer':
        t.update(before_page=empty, page=photo, page_requests=full)
    elif mode == 'thumbs-disabled':
        t.update(card=error, card_requests=deepcopy(empty), enabled=photo, enabled_requests=preview)
    elif mode == 'thumbs-missing':
        t.update(card=error, card_requests=preview, away='away.png', returned=error,
                 after_scroll=deepcopy(preview), before_page=preview, page=photo, page_requests=full)
    else:
        t.update(card=photo, card_requests=full if mode == 'thumbs-old-seller' else preview)
    return dict(mode=mode, tor='real', passed=['thumbs'], thumbs=t)


class Evidence(unittest.TestCase):
    def test_modes(self):
        for mode in thumbs.MODES:
            with self.subTest(mode=mode):
                result = example(mode)
                verify.check(mode, result)
                with self.assertRaises(ValueError):
                    verify.check(mode, dict(result, tor='SIMULATED'))

    def test_reject(self):
        for suffix, field, name, value in [
            ('home', 'card_requests', 'tor', []),
            ('grid', 'card_requests', 'remote', ['thumb', 'original']),
            ('list', 'card_requests', 'tor', [['thumb', 1]]),
            ('profile', 'card', 'rmse', .1),
            ('home', 'card', 'seconds', 0),
            ('grid', 'thumb', 'gps', True),
            ('disabled', 'card_requests', 'remote', ['thumb']),
            ('missing', 'after_scroll', 'tor', [['thumb', 0]] * 2),
            ('missing', 'returned', 'placeholder', False),
            ('missing', 'page_requests', 'tor', [['original', 0]]),
            ('old-seller', 'card_requests', 'remote', ['thumb']),
            ('old-buyer', 'page', 'status', 3),
        ]:
            result = example('thumbs-' + suffix)
            result['thumbs'][field][name] = value
            with self.subTest(suffix=suffix, field=field, name=name), self.assertRaises(ValueError):
                verify.check(result['mode'], result)

    def test_trace(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            gui, daemon = root / 'neroshop.trace', root / 'neroshopd.trace'
            gui.write_text('active\n')
            daemon.write_text('')
            with self.assertRaises(ValueError):
                thumbs.traces(root)
            daemon.write_text('active\n')
            mark = thumbs.traces(root)
            key = 'image:' + 'a' * 64 + ':thumb:4096:32768:' + 'b' * 64
            gui.write_text(f'active\nlocal {key}\nremote {key}\n')
            daemon.write_text(f'active\n0 {key}\n')
            self.assertEqual(thumbs.requests(root, mark, {'thumb': key}),
                             example('thumbs-grid')['thumbs']['card_requests'])
            with self.assertRaises(ValueError):
                thumbs.requests(root, mark, {'thumb': key[:-1] + 'c'})

    def test_gps(self):
        png = BytesIO()
        Image.new('RGB', (8, 6)).save(png, 'PNG')
        tagged = thumbs.tagged_photo(png.getvalue())
        with self.assertRaises(ValueError):
            thumbs.clean_jpeg(tagged)
        clean = BytesIO()
        Image.open(BytesIO(tagged)).save(clean, 'JPEG')
        self.assertEqual(thumbs.clean_jpeg(clean.getvalue()), (8, 6))


if __name__ == '__main__':
    unittest.main()
