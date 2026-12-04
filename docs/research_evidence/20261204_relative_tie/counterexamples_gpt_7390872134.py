"""GPT #1076 review 7390872134 counterexamples, as a runnable file.

Usage: python3 -I counterexamples_gpt_7390872134.py <repo_root> <label>
Runs vec_panel_screen.book from the given checkout (main vs this branch) on the
three counterexamples (30 coins, q=.2, min_n=6) and prints JSON.
"""
import sys, json, importlib
import numpy as np
root, label = sys.argv[1], sys.argv[2]
sys.path[:0] = [root + '/tools', root]
V = importlib.import_module('vec_panel_screen')
ok = np.ones(30, bool)
def b(x):
    r = V.book(np.asarray(x, float), ok, .2, 6)
    return None if r is None else {'long': sorted(int(i) for i in r[0]), 'short': sorted(int(i) for i in r[1])}
s = np.arange(30.0)
c3 = s.copy(); c3[23] = 24 - 1e-13; c3[24] = 24 + 1e-13
c3s = c3.copy(); c3s[[23, 24]] = c3s[[24, 23]]
out = {'label': label,
       'shift_identity': {'arange': b(s), 'arange_plus_1e11': b(s + 1e11)},
       'near_zero': {'linspace_pm_1e-14': b(np.linspace(-1e-14, 1e-14, 30)), 'plus_1': b(np.linspace(-1e-14, 1e-14, 30) + 1)},
       'local_boundary': {'as_is': b(c3), 'swapped_23_24': b(c3s)}}
print(json.dumps(out, sort_keys=True))
