"""PBO by CSCV (#1240): a noise family is flagged, a real edge is not, bad input is refused."""
import random
import sys
import unittest
from pathlib import Path

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "backtest_overfitting.py").is_file())
sys.path.insert(0, str(_ROOT / "tools"))
import backtest_overfitting as B  # noqa: E402


def family(n, t, seed, edge=None):
    rng = random.Random(seed)
    cols = [[rng.gauss(0, 0.01) for _ in range(t)] for _ in range(n)]
    if edge is not None:
        cols[edge] = [v + 0.004 for v in cols[edge]]
    return cols


class Behaviour(unittest.TestCase):
    def test_noise_family_is_flagged(self):
        runs = [B.pbo(family(20, 400, seed), blocks=8) for seed in (1, 3, 5, 8)]
        self.assertEqual((runs[0]["splits"], runs[0]["rows_used"], runs[0]["rows_dropped"]), (70, 400, 0))
        # Complementary halves of pure noise pull apart, so the mean sits at or above one half.
        self.assertGreater(sum(r["pbo"] for r in runs) / len(runs), 0.45)

    def test_a_real_edge_is_not_overfit(self):
        out = B.pbo(family(20, 400, 1, edge=3), blocks=8)
        self.assertLess(out["pbo"], 0.05)
        self.assertGreater(out["winner_sharpe_out_of_sample_median"], 0)

    def test_dropped_rows_and_ties(self):
        cols = [[0.01, -0.01] * 6 + [0.5], [0.01, -0.01] * 6 + [0.5]]
        out = B.pbo(cols, blocks=2)
        self.assertEqual((out["rows_used"], out["rows_dropped"]), (12, 1))
        self.assertEqual(out["pbo"], 1.0)  # tied out of sample: rank 1.5 of 2, exactly the median

    def test_rank_averages_ties(self):
        self.assertEqual(B._ranks([3, 1, 3, 2]), [3.5, 1.0, 3.5, 2.0])

    def test_bad_input_is_refused(self):
        good = family(3, 40, 3)
        for cols, blocks in ((good, 3), (good, 0), (good[:1], 4), ([good[0], good[1][:-1]], 4),
                             ([good[0], [float("nan")] * 40], 4), (family(3, 6, 4), 4), (good, 30)):
            with self.assertRaises(ValueError):
                B.pbo(cols, blocks)


if __name__ == "__main__":
    unittest.main()
