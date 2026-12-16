"""Walk-forward time-series Ridge sweep. Synthetic series are engineering inputs, never alpha evidence."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import ts_ridge_sweep as S  # noqa: E402

H = S.HOUR
FAST = dict(refit_hours=24 * 30, min_train_hours=24 * 60)


def cell(res, tf, hold, alpha, k):
    return next(c for c in res["cells"] if (c["tf_hours"], c["hold_bars"], c["alpha"], c["k"]) == (tf, hold, alpha, k))


class Sweep(unittest.TestCase):
    def test_planted_linear_signal_is_found_with_the_right_sign(self):
        for phi in (0.3, -0.3):
            ms, opn, close, funding, known = S.synthetic(T=24 * 150, N=3, seed=1, phi=phi)
            res = S.sweep(ms, opn, close, funding, known, **FAST)
            self.assertEqual((res["scope"], res["qualification"]), ("COARSE_RESEARCH_ONLY", "NOT_GRANTED"))
            best = res["max_net_complete_cell"]
            self.assertEqual((best["cell"]["tf_hours"], best["cell"]["hold_bars"]), (1, 1))
            self.assertGreater(best["cell"]["net_usdt"], 0)
            self.assertGreater(best["cell"]["t_stat"], 3)
            for coin in best["per_coin"].values():
                lag1 = coin["last_coef"]["ret_1"]
                self.assertEqual(np.sign(lag1), np.sign(phi))
                self.assertGreater(abs(lag1), max(abs(v) for k, v in coin["last_coef"].items() if k != "ret_1"))

    def test_pure_noise_has_small_t_in_most_cells(self):
        ms, opn, close, funding, known = S.synthetic(T=24 * 240, N=4, seed=7, phi=0.0)
        funding = [(ev, np.zeros_like(r), m) for ev, r, m in funding]
        res = S.sweep(ms, opn, close, funding, known, fee_bps=0.0, **FAST)
        ts = [abs(c["t_stat"]) for c in res["cells"] if c["status"] == "COMPLETE"]
        self.assertEqual(len(ts), res["cells_searched"])
        self.assertLess(float(np.median(ts)), 2.0)

    def test_training_targets_end_strictly_before_the_refit_bar(self):
        ms, opn, close, *_ = S.synthetic(T=24 * 100, N=1, seed=3, phi=0.2)
        X, Hb, refit, min_train = S.features(close)[:, 0], 6, 24 * 10, 24 * 30
        y = S.target(opn, Hb)[:, 0]
        base, _, fits = S.fit_predict(X, y, Hb, refit, min_train)
        self.assertGreater(fits, 3)
        for f in range(refit, X.shape[0], refit):
            blk = slice(f, f + refit)
            # every target ending at or after f (s + H >= f) replaced: predictions in [f, f + refit) unchanged
            y2 = y.copy()
            y2[f - Hb:] = 1e3
            got, *_ = S.fit_predict(X, y2, Hb, refit, min_train)
            for a in S.ALPHAS:
                np.testing.assert_array_equal(got[a][blk], base[a][blk])
            # the boundary is tight: the last admitted sample s = f - H - 1 does move the fit
            y3 = y.copy()
            y3[f - Hb - 1] += 1.0
            moved, *_ = S.fit_predict(X, y3, Hb, refit, min_train)
            if np.isfinite(base[1.0][blk]).any():
                self.assertFalse(np.allclose(moved[1.0][blk], base[1.0][blk]))
        # prices from bar r on (every target ending at or after r, and features after r) never reach a
        # prediction at or before r
        r = 24 * 70
        o2, c2 = opn.copy(), close.copy()
        o2[r:] *= 1.7
        c2[r:] *= 0.4
        X2, y4 = S.features(c2)[:, 0], S.target(o2, Hb)[:, 0]
        got, *_ = S.fit_predict(X2, y4, Hb, refit, min_train)
        for a in S.ALPHAS:
            np.testing.assert_array_equal(got[a][:r + 1], base[a][:r + 1])

    def test_feature_at_r_uses_closes_before_r_only(self):
        _, _, close, *_ = S.synthetic(T=400, N=1, seed=4)
        X = S.features(close)
        c2 = close.copy()
        c2[200:] *= 3.0
        np.testing.assert_array_equal(S.features(c2)[:201], X[:201])
        self.assertFalse(np.allclose(S.features(c2)[202], X[202]))

    def test_held_trade_across_unproven_funding_is_incomplete(self):
        ms, opn, close, funding, known = S.synthetic(T=24 * 120, N=2, seed=2, phi=0.3)
        full = S.sweep(ms, opn, close, funding, known, **FAST)
        hole = known.copy()
        hole[ms.size - 200, 0] = False
        res = S.sweep(ms, opn, close, funding, hole, **FAST)
        for c0, c in zip(full["cells"], res["cells"]):
            if c["k"] == 0:
                self.assertEqual(c0["status"], "COMPLETE")
                self.assertEqual(c["status"], "INCOMPLETE")
                self.assertIsNone(c["net_usdt"])
                self.assertGreaterEqual(c["unknown_trades"], 1)
        # an exit open that is missing is UNKNOWN too, never an earlier fill
        o2 = opn.copy()
        o2[ms.size - 100, 1] = np.nan
        c = cell(S.sweep(ms, o2, close, funding, known, **FAST), 1, 1, 1.0, 0)
        self.assertEqual((c["status"], c["net_usdt"]), ("INCOMPLETE", None))

    def test_four_hour_aggregation_with_a_missing_hour(self):
        T = 14
        ms = (S.HOUR * 4 * 1000 + 2 * S.HOUR) + np.arange(T, dtype=np.int64) * S.HOUR   # starts at 02:00 mod 4h
        opn = 100 + np.arange(T, dtype=float)[:, None] + np.array([[0.0, 0.5]])
        close = opn + 0.25
        close[7, 1] = np.nan                                    # hour 7 is in the second 4h bar
        mb, ob, cb, first = S.aggregate(ms, opn, close, 4)
        np.testing.assert_array_equal(first, [2, 6, 10])
        self.assertTrue((mb % (4 * S.HOUR) == 0).all())
        np.testing.assert_array_equal(ob[:, 0], opn[[2, 6, 10], 0])
        np.testing.assert_array_equal(cb[:, 0], close[[5, 9, 13], 0])
        # open is known at the bar start: a later missing close removes only the aggregated close
        self.assertTrue(ob[1, 1] == opn[6, 1] and np.isnan(cb[1, 1]))
        self.assertEqual((ob[0, 1], cb[2, 1]), (opn[2, 1], close[13, 1]))
        m1, o1, c1, f1 = S.aggregate(ms, opn, close, 1)
        np.testing.assert_array_equal(f1, np.arange(T))
        self.assertTrue(np.isnan(c1[7, 1]) and np.isfinite(o1[7, 1]))

    def test_main_counterexamples_open_and_close_keep_own_availability(self):
        # Main 7251538811 on #880: 00:00 open 100 with signal +.02, 04:00 exit open 104 (4h bars, H=1)
        T = 12
        ms = (S.HOUR * 4 * 1000) + np.arange(T, dtype=np.int64) * S.HOUR       # 00:00 mod 4h
        opn = np.full((T, 1), 101.0)
        opn[0], opn[4] = 100.0, 104.0
        close = opn + 0.0
        pred = np.array([0.02, np.nan, np.nan])
        fpu = S._cum_fpu([(np.zeros(0, np.int64), np.zeros(0), np.zeros(0))])[0]
        ref = None
        for drop in (None, ("opn_close", 1), ("close", 6)):
            o, c = opn.copy(), close.copy()
            if drop and drop[0] == "opn_close":
                o[drop[1]] = c[drop[1]] = np.nan               # delete the 01:00 hour after the decision
            elif drop:
                c[drop[1]] = np.nan                            # delete only the 06:00 close
            mb, ob, cb, first = S.aggregate(ms, o, c, 4)
            t, u = S.trades(mb, first, ob[:, 0], pred, 1, 0.0, 0.0, 100.0, fpu, None)
            self.assertEqual((u, t["net"].size), (0, 1))
            ref = t["net"][0] if ref is None else ref
            self.assertEqual(t["net"][0], ref)                 # same trade, same net
        o = opn.copy()
        o[4] = np.nan                                          # a truly missing 04:00 open stays UNKNOWN
        mb, ob, cb, first = S.aggregate(ms, o, close, 4)
        self.assertEqual(S.trades(mb, first, ob[:, 0], pred, 1, 0.0, 0.0, 100.0, fpu, None)[1], 1)

    def test_trailing_unclosed_block_has_open_and_no_close(self):
        T = 10                                                 # bars at 0, 4 full; 8 holds hours 8-9 only
        ms = (S.HOUR * 4 * 1000) + np.arange(T, dtype=np.int64) * S.HOUR
        opn = 100 + np.arange(T, dtype=float)[:, None]
        mb, ob, cb, first = S.aggregate(ms, opn, opn + 0.5, 4)
        np.testing.assert_array_equal(first, [0, 4, 8])
        self.assertTrue(ob[2, 0] == opn[8, 0] and np.isnan(cb[2, 0]))

    def test_charged_fee_change_keeps_the_entry_gate_and_trades(self):
        data = S.synthetic(T=24 * 200, N=2, seed=3, phi=0.1)
        kw = dict(holds=(1,), tfs=(1,), alphas=(1.0,), ks=(1,), refit_hours=24 * 20, min_train_hours=24 * 40)
        a = S.sweep(*data, fee_bps=5.0, **kw)["cells"][0]
        b = S.sweep(*data, fee_bps=15.0, entry_fee_bps=5.0, **kw)["cells"][0]
        c = S.sweep(*data, fee_bps=15.0, **kw)["cells"][0]
        self.assertEqual((a["trades"], a["entry_threshold_log_return"]), (b["trades"], b["entry_threshold_log_return"]))
        self.assertEqual((b["entry_fee_bps"], b["charged_fee_bps"]), (5.0, 15.0))
        self.assertLess(b["net_usdt"], a["net_usdt"])         # same trades, higher charge
        self.assertGreater(c["entry_threshold_log_return"], b["entry_threshold_log_return"])

    def test_trade_accounting_matches_a_hand_count(self):
        ms = np.arange(6, dtype=np.int64) * S.HOUR
        opn = np.array([[100.0], [101], [102], [104], [103], [105]])
        pred = np.array([0.01, np.nan, -0.02, np.nan, 0.0, np.nan])
        fpu = S._cum_fpu([(np.array([ms[1], ms[2] + 5, ms[3]]), np.array([1e-4, 2e-4, 3e-4]),
                           np.array([101.0, 102, 104]))])[0]
        t, u = S.trades(ms, np.arange(6), opn[:, 0], pred, 2, 0.0, 5e-4, 100.0, fpu, None)
        self.assertEqual(u, 0)
        np.testing.assert_array_equal(t["side"], [1, -1])       # decisions at bars 0 and 2 only (step H)
        q0, q1 = 1.0, 100 / 102
        np.testing.assert_allclose(t["gross"], [q0 * 2, -q1 * 1])
        np.testing.assert_allclose(t["fees"], [5e-4 * q0 * 202, 5e-4 * q1 * 205])
        # long (ms0, ms2]: settlements at ms1 only (ms2+5 is after ms2); short (ms2, ms4]: ms2+5 and ms3
        np.testing.assert_allclose(t["funding"], [1e-4 * 101, -q1 * (2e-4 * 102 + 3e-4 * 104)])

    def test_bench_scale_runs_in_seconds(self):
        import time
        data = S.synthetic(T=24 * 730, N=4, seed=0, phi=0.1)
        t0 = time.perf_counter()
        res = S.sweep(*data)
        self.assertLess(time.perf_counter() - t0, 60)
        self.assertEqual(res["cells_searched"], 2 * 6 * 2 * 3)


class Cli(unittest.TestCase):
    def setUp(self):
        from qf.research import pit_history as P
        from test_panel_from_pit import Fixture
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve() / "inputs"
        src = Fixture()
        P.initialize(self.root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        P.discover(self.root, requests=100, read=src.read)
        P.collect(self.root, files=1000, read=src.read)

    def declared_runtime(self, windows=None):
        from unittest import mock
        import continuing_plan as C
        for name, value in (("node_research", {"declared": "fixture"}), ("research_reserved_windows", windows or {})):
            patcher = mock.patch.object(C, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return str(self.root.parent)

    def test_cli_smoke_on_a_pit_root(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            S.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--fee-bps", "4",
                    "--refit-hours", "8", "--min-train-hours", "16"])
        res = json.loads(out.getvalue())
        self.assertEqual((res["scope"], res["qualification"], res["ranking"]),
                         ("COARSE_RESEARCH_ONLY", "NOT_GRANTED", "NONE"))
        self.assertEqual(res["load"]["discovered"], 3)
        self.assertTrue(res["load"]["reserved_checked"])
        sw = res["sweep"]
        self.assertEqual(sw["cells_searched"], 72)
        self.assertTrue({c["status"] for c in sw["cells"]} <= {"COMPLETE", "INCOMPLETE", "NO_TRADES"})
        self.assertTrue(any(c["trades"] + c["unknown_trades"] > 0 for c in sw["cells"]))
        for c in sw["cells"]:
            self.assertEqual(c["net_usdt"] is None, c["status"] != "COMPLETE")

    def test_cli_explicit_pool_with_a_missing_coin_waits_with_its_denominator(self):
        out = io.StringIO()
        kept = None
        with contextlib.redirect_stdout(out):
            S.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--refit-hours", "8",
                    "--min-train-hours", "16"])
        kept = json.loads(out.getvalue())["load"]["kept"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            S.main(["--root", str(self.root), "--runtime", self.declared_runtime(), "--refit-hours", "8",
                    "--min-train-hours", "16", "--symbols", *kept, "NOSUCHUSDT"])
        res = json.loads(out.getvalue())
        self.assertEqual((res["status"], res["missing"], res["sweep"]), ("WAIT_SYMBOLS", ["NOSUCHUSDT"], None))
        self.assertEqual(len(res["requested"]), len(kept) + 1)

    def test_cli_refuses_runtime_without_research_configuration_and_reserved_overlap(self):
        from datetime import datetime, timezone
        with self.assertRaisesRegex(SystemExit, "panel_runtime_without_research_configuration"):
            S.main(["--root", str(self.root), "--runtime", str(self.root.parent / "absent")])
        hold = {"x": (datetime(2025, 1, 2, tzinfo=timezone.utc), datetime(2025, 1, 3, tzinfo=timezone.utc))}
        with self.assertRaisesRegex(ValueError, "panel_reserved_window"):
            S.main(["--root", str(self.root), "--runtime", self.declared_runtime(hold)])


if __name__ == "__main__":
    unittest.main()


def test_family_null_separates_planted_signal_from_noise():
    import ts_ridge_sweep as S
    kw = dict(fee_bps=0.0, null_draws=19, holds=(1, 2), ks=(0,), alphas=(1.0,))
    sig = S.sweep(*S.synthetic(phi=0.2, T=24 * 300), **kw)
    assert sig["family_null"]["p"] <= 0.05
    noise = S.sweep(*S.synthetic(phi=0.0, T=24 * 300, seed=3), **kw)
    assert noise["family_null"]["p"] > 0.05
