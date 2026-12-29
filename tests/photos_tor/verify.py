"""Reject missing, incomplete and failed lab results even if the process exited normally."""
import json
from pathlib import Path
import sys


def check(mode, r):
    def need(ok):
        if not ok:
            raise ValueError(f"incomplete or failed {mode} result")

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
    check(sys.argv[1], json.loads(Path(sys.argv[2]).read_text()))
