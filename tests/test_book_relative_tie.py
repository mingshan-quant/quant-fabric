"""Float noise on an exact cross-sectional tie must not become a long/short book.

Reproduces the #1075 recursion counterexample shape: every coin has the same
true score, but prefix-sum rounding leaves spreads of 1e-16..1e-13.  The old
exact-equality check booked that noise; distinct scores must be unchanged.
"""
import unittest
import numpy as np

from tools import vec_panel_screen as V
from tools import alpha_factory as A


def _exact_book(sig_r, ok_r, q, min_n):
    idx = np.flatnonzero(ok_r & np.isfinite(sig_r))
    if idx.size < max(min_n, 2):
        return None
    v = sig_r[idx]
    if v.max() == v.min():
        return None
    k = max(1, int(np.floor(idx.size * q)))
    if 2 * k > idx.size:
        return None
    order = np.lexsort((idx, -v))
    longs = idx[order[:k]]
    rest = order[k:]
    return longs, idx[rest[np.lexsort((idx[rest], v[rest]))][:k]]


class RelativeTieBook(unittest.TestCase):
    def test_noise_tie_is_no_book(self):
        rng = np.random.default_rng(1)
        ok = np.ones(13, bool)
        for spread in (3.7e-16, 1e-14, 1.3e-13, 1e-10):
            base = rng.uniform(-3, 3)
            x = base + base * spread * rng.uniform(-1, 1, 13)
            self.assertIsNone(V.book(x, ok, .2, 6), spread)

    def test_distinct_scores_unchanged(self):
        rng = np.random.default_rng(2)
        for scale in (1e-6, 1e-3, 1.0, 1e3, 1e6):
            for _ in range(200):
                x = rng.normal(0, scale, 30) + rng.normal(0, scale)
                ok = rng.random(30) > .1
                new, old = V.book(x, ok, .2, 6), _exact_book(x, ok, .2, 6)
                self.assertEqual(new is None, old is None)
                if new is not None:
                    self.assertEqual((list(new[0]), list(new[1])), (list(old[0]), list(old[1])))

    def test_vectorized_layout_agrees(self):
        rng = np.random.default_rng(3)
        base = rng.uniform(-3, 3, (40, 1))
        noise = base + base * 1e-14 * rng.uniform(-1, 1, (40, 13))
        real = rng.normal(size=(40, 13))
        S = np.vstack([noise, real])
        valid = np.ones_like(S, bool)
        _, _, booked = A._book_layout(S, valid, .2, 6)
        self.assertFalse(booked[:40].any())
        self.assertTrue(booked[40:].all())
        for r in range(S.shape[0]):
            self.assertEqual(booked[r], V.book(S[r], valid[r], .2, 6) is not None)


if __name__ == '__main__':
    unittest.main()
