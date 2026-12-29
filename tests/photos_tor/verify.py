"""Reject missing, incomplete and failed lab results even if the process exited normally."""
import json
import re
import math
from pathlib import Path
import sys


def verify_thumbs(mode, t):
    from thumbs import BASE, VIEWS

    def require(ok, what):
        if not ok:
            raise ValueError(f'{mode}: {what}')

    def painted(field, placeholder=False):
        image = t[field]
        require(image['status'] == (3 if placeholder else 1) and image['placeholder'] is placeholder,
                field + ' unexpected state')
        require(0 <= image['rmse'] < .1 and image['shot'] and
                math.isfinite(image['seconds']) and image['seconds'] > 0, field + ' screenshot or timing')

    def only(field, kind):
        log = t[field]
        require(log['local'] and log['remote'] and log['tor'], field + ' missing IPC or Tor proof')
        require(set(log['local'] + log['remote']) == {kind} and
                all(k == kind for k, _ in log['tor']), field + ' unexpected image request')
        offsets = {offset for _, offset in log['tor']}
        require(offsets == set(range(0, t[kind]['bytes'], 96 * 1024)), field + ' wrong block offsets')
        if kind == 'thumb':
            require(len(log['remote']) == 1, field + ' repeated download')

    empty = {'local': [], 'remote': [], 'tor': []}
    require(t['view'] == VIEWS[mode] and t['before'] == empty, 'wrong view or prefetch')
    for role in ('seller', 'buyer'):
        old = mode == 'thumbs-old-' + role
        sha = t[role + '_sha']
        require(t[role] == ('old' if old else 'new') and re.fullmatch('[0-9a-f]{40}', sha)
                and (sha == BASE) == old, role + ' build')
    original = t['original']
    require(t['input_gps'] is True and original['gps'] is False and
            0 <= original['input_rmse'] < .1 and
            1024 * 1024 < original['bytes'] <= 2 * 1024 * 1024, 'large GPS sample')
    if mode == 'thumbs-old-seller':
        require('thumb' not in t, 'old listing gained preview')
    else:
        thumb = t['thumb']
        require(0 < thumb['bytes'] <= 32768 and max(thumb['width'], thumb['height']) == 256
                and 0 <= thumb['input_rmse'] < .1 and thumb['gps'] is False and thumb['digest'] != original['digest'], 'preview or GPS')

    if mode == 'thumbs-old-buyer':
        require(t['before_page'] == empty, 'unexpected old card download')
    elif mode == 'thumbs-disabled':
        painted('card', True)
        require(t['card_requests'] == empty, 'image request while disabled')
        painted('enabled')
        only('enabled_requests', 'thumb')
    else:
        painted('card', mode == 'thumbs-missing')
        only('card_requests', 'original' if mode == 'thumbs-old-seller' else 'thumb')
        if mode == 'thumbs-missing':
            painted('returned', True)
            require(t['away'] and t['before_page'] == t['after_scroll'] == t['card_requests'],
                    'retry or fallback on scroll')
    if mode in ('thumbs-old-buyer', 'thumbs-missing'):
        painted('page')
        require(t['page']['file'] == '1536x1152', 'product page did not decode full original')
        only('page_requests', 'original')


def check(mode, r):
    def need(ok):
        if not ok:
            raise ValueError(f"incomplete or failed {mode} result")

    if mode.startswith('thumbs-'):
        need(r['mode'] == mode and r['tor'] == 'real' and r['passed'] == ['thumbs']
             and not r.get('failed') and not r.get('error'))
        verify_thumbs(mode, r['thumbs'])
        return
    need(mode in ('tor', 'slow') and r['mode'] == mode and not r.get('failed') and not r.get('error'))
    page = r['three_large_first_open']
    need(page['final'] == [1] * 4 and not page['error_s'])
    need(len(page['painted']) == 3 and all(p['rmse'] < 0.1 for p in page['painted']))
    if mode == 'tor':
        need(r['tor'] == 'real')
        need(len(r['png_jpeg']) == 4 and all(item['ok'] for item in r['png_jpeg']))
        need(len(r['six_at_once']) == 4 and all(item['ok'] == 6 for item in r['six_at_once']))
        need(r['after_restart'][-1]['ok'])
    else:
        need(r['tor'] == 'SIMULATED')
        need(page['blocks_received'] == page['blocks_of_three_photos'] > 0)
        left = r['leave_and_return']
        need(left['blocks_70_s_later'] == left['blocks_10_s_later'] <= left['blocks_at_leave'] + 2)
        need(left['return']['final'] == [1] * 4 and not left['return']['error_s'])


if __name__ == '__main__':
    path = Path(sys.argv[2])
    result = json.loads(path.read_text())
    check(sys.argv[1], result)
    shots = {step['shot'] for step in result['steps']}
    if 'thumbs' in result:
        t = result['thumbs']
        for field in ('card', 'returned', 'enabled', 'page'):
            if field in t:
                shots.add(t[field]['shot'])
        if 'away' in t:
            shots.add(t['away'])
    for name in shots:
        shot = path.parent / 'shots' / name
        if not shot.is_file() or not shot.stat().st_size:
            raise ValueError('missing screenshot: ' + name)
