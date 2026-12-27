"""Check the lab's observations without running its Linux setup or opening sockets."""
import ast
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import unittest


def handlers():
    path = Path(__file__).with_name('lab.py')
    program = ast.parse(path.read_text(), filename=str(path))
    program.body = [f for f in program.body if isinstance(f, (ast.FunctionDef, ast.ClassDef))
                    and f.name in ('Person', 'until', 'need', 'node_view')]
    env = dict(re=re, time=time, sqlite3=sqlite3, say=lambda *args: None)
    exec(compile(program, str(path), 'exec'), env)
    return env['Person'], env['node_view']


Person, node_view = handlers()


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.buyer = object.__new__(Person)
        self.buyer.name = 'buyer'
        self.buyer.type = lambda *args, **kwargs: None
        self.buyer.ask = lambda *args, **kwargs: {'ok': True}
        self.buyer.pictures = lambda: ([], [])
        self.buyer.texts = lambda: ['Trio', 'Page nan of undefined (Results: 0)']

    def test_missing_listing(self):
        with self.assertRaises(RuntimeError) as failure:
            self.buyer.search('Trio', 1, 0)
        self.assertIn('expected 1', str(failure.exception))
        self.assertIn('Results: 0', str(failure.exception))
        self.assertIn('cards=0', str(failure.exception))

    def test_reports_the_last_observation(self):
        labels = iter(['Results: 0', 'Results: 2'])
        self.buyer.texts = lambda: [next(labels)]
        self.buyer.pictures = lambda: ([{}], [])
        with self.assertRaisesRegex(RuntimeError, 'Results: 2'):
            self.buyer.search('Trio', 1, 0)

    def test_rejected_click(self):
        self.buyer.ask = lambda *args, **kwargs: {'error': 'disabled'}
        with self.assertRaisesRegex(RuntimeError, 'disabled'):
            self.buyer.search('Trio', 1, 0)

    def test_requires_both_card_and_exact_count(self):
        self.buyer.texts = lambda: ['Results: 1']
        with self.assertRaises(RuntimeError):
            self.buyer.search('Trio', 1, 0)
        self.buyer.pictures = lambda: ([{}], [])
        self.buyer.texts = lambda: ['Results: 10']
        with self.assertRaises(RuntimeError):
            self.buyer.search('Trio', 1, 0)
        for label in ['Results: 1', 'Page nan of undefined (Results: 1)']:
            self.buyer.texts = lambda: [label]
            self.buyer.search('Trio', 1, 0)

    def test_index_is_not_a_record(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            self.buyer.home = Path(tmp)
            self.buyer.call = lambda *args, **kwargs: {'found': False}
            db = sqlite3.connect(self.buyer.home / 'data.sqlite3')
            db.execute('CREATE TABLE mappings (key, content)')
            db.executemany('INSERT INTO mappings VALUES (?, ?)', [('a', 'listing')] * 4
                           + [('b', 'listing'), ('c', 'user')])
            db.commit()
            db.close()
            view = node_view(self.buyer, {'Trio': ('a', []), 'Missing': ('d', [])})
            self.assertEqual(view['index_rows'], 5)
            self.assertEqual(view['index_keys'], 2)
            self.assertEqual(view['indexed'], {'Trio': True, 'Missing': False})
            self.assertFalse(view['records']['Trio'])


if __name__ == '__main__':
    unittest.main()
