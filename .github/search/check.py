import re, sys
def load(n): return dict(re.findall(r'^BENCH search \[(.*)\] -> (.*)$', open(f'/tmp/search-out/{n}/gui.log', errors='replace').read(), re.M))
R, B, M, I, J, T, S = "Red Running Shoes", "Blue Shoes", "Wireless Mouse", "iPhone 15 Pro Case", "Joyner's album", "T-Shirt black", "Salt & Pepper Set"
j = lambda *a: ' | '.join(sorted(a, key=lambda s: [ord(c) for c in s]))
want = {'shoes': j(R, B), 'red shoes': R, 'shoes red': R, 'mouse wireless': M, 'red sho': R, '15" case': I, '"red shoes"': R, 'salt & pepper': S, "Joyner's": J, 't-shirt': T, 'red mouse': '', 'wirel': M, '&': '', '': j(R, B, M, I, J, T, S)}
a, b = load('after'), load('before'); bad = 0
for t, w in want.items():
    ok = a.get(t) == w; bad += not ok
    print('ok  ' if ok else 'FAIL', repr(t), '| before:', b.get(t), '| after:', a.get(t))
if b.get('red shoes') == R: bad += 1; print('FAIL the old build already finds "red shoes"')
sys.exit(bad > 0)
