import sys, json, time, hashlib, importlib
import numpy as np
root = sys.argv[1]; sys.path[:0] = [root + '/tools', root, root + '/tests']
V = importlib.import_module('vec_panel_screen'); E = importlib.import_module('expression_panel')
D = importlib.import_module('diagnostic_expression_panel_recursion')
B0 = V.book
REL = 1e-9
def B1(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size >= max(min_n, 2):
        v = sig_r[idx]
        if (v.max() - v.min()) <= REL * max(np.abs(v).max(), 1e-300):
            return None
    return B0(sig_r, ok_r, q, min_n)
def B2(sig_r, ok_r, q, min_n):
    s = np.array(sig_r, dtype=float); fin = np.isfinite(s) & ok_r
    if fin.any():
        scale = max(np.abs(s[fin]).max(), 1e-300) * REL
        s = np.where(fin, np.round(s / scale) * scale, s)
    return B0(s, ok_r, q, min_n)
def B1i(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    v = sig_r[idx]
    hi, lo = v.max(), v.min()
    if hi - lo <= REL * max(abs(hi), abs(lo)):   # relative tie (exact tie included)
        return None
    k = max(1, int(np.floor(idx.size * q)))
    if 2 * k > idx.size:
        return None
    order = np.lexsort((idx, -v))
    longs = idx[order[:k]]
    rest = order[k:]
    shorts = idx[rest[np.lexsort((idx[rest], v[rest]))][:k]]
    return longs, shorts
arms = {'B0': B0, 'B1': B1, 'B2': B2, 'B1i': B1i}
out = {'rel_tol': REL, 'arms': {}}
def same(a, b):
    if a is None or b is None: return a is None and b is None
    return list(a[0]) == list(b[0]) and list(a[1]) == list(b[1])
rng = np.random.default_rng(7)
# B: distinct random panels at several scales
Bpanels = []
for scale in (1e-6, 1e-3, 1, 1e3, 1e6):
    for _ in range(400):
        x = rng.normal(0, scale, 30) + rng.normal(0, scale) ; ok = rng.random(30) > 0.1
        Bpanels.append((x, ok))
# C: near-tie panels: base value + relative perturbation s
Cpanels = []
for s in np.logspace(-15, -6, 19):
    for _ in range(50):
        base = rng.uniform(-5, 5); x = base + base * s * rng.uniform(-1, 1, 30); x[0] = base * (1 + s); x[1] = base * (1 - s)
        Cpanels.append((float(s), x, np.ones(30, bool)))
for name, fn in arms.items():
    V.book = fn
    rec = D.reproduce(E)
    ch = [f for f in rec['findings'] if f['kind'] == 'challenge']; co = [f for f in rec['findings'] if f['kind'] == 'control']
    A = {'challenge_equal': sum(f['decision_equal'] for f in ch), 'challenge_n': len(ch),
         'challenge_status': [(f['full']['status'], f['truncated']['status']) for f in ch],
         'control_status': [(f['expression'], f['full']['status'], f['full']['long'], f['full']['short']) for f in co]}
    Bsame = sum(same(fn(x, ok, .2, 6), B0(x, ok, .2, 6)) for x, ok in Bpanels)
    Cres = {}
    for s, x, ok in Cpanels:
        spread = (x.max() - x.min()) / np.abs(x).max()
        r = fn(x, ok, .2, 6); key = f'{s:.0e}'
        c = Cres.setdefault(key, {'rows': 0, 'no_book': 0, 'rel_spread_max': 0.0}); c['rows'] += 1; c['no_book'] += r is None; c['rel_spread_max'] = max(c['rel_spread_max'], float(spread))
    S = rng.normal(size=(1368 * 64, 30)); ok = np.ones(30, bool)
    t = time.perf_counter()
    for row in S: fn(row, ok, .2, 6)
    dt = time.perf_counter() - t
    out['arms'][name] = {'A': A, 'B_same_as_B0': f'{Bsame}/{len(Bpanels)}', 'C': Cres, 'D_seconds_87552_rows': round(dt, 3)}
V.book = B0
out['source_sha256'] = {p: hashlib.sha256(open(root + '/' + p, 'rb').read()).hexdigest() for p in ('tools/vec_panel_screen.py', 'tools/expression_panel.py', 'tools/alpha_factory.py', 'tests/diagnostic_expression_panel_recursion.py')}
print(json.dumps(out, indent=1, ensure_ascii=False))
