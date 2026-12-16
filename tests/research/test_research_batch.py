"""Batch coarse research: counts, net-new ids, BH and denominators. Synthetic inputs, never alpha evidence."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
from qf.research import pit_history as P  # noqa: E402
import research_batch as B  # noqa: E402
from test_panel_from_pit import Fixture  # noqa: E402

GRID = [("mom", 2, 0, 4, 1 / 3), ("rev", 2, 0, 4, 1 / 3)]
POOL = ["AAAUSDT", "BBBUSDT", "LATEUSDT"]
KW = dict(grid=GRID, warmup=24, draws=9, fee_bps=5.0, min_n=3)
W1 = (P.clock("2025-01-02T00:00:00Z"), P.clock("2025-01-02T20:00:00Z"))
W2 = (P.clock("2025-01-02T20:00:00Z"), P.clock("2025-01-03T12:00:00Z"))
# A and B are fully observed over W2 and its 24h warmup; LATE lists inside that warmup, which the
# observation check cannot tell from a gap, so the full-axis cases use the two-coin pool.
POOL2, KW2 = ["AAAUSDT", "BBBUSDT"], dict(KW, min_n=2)


class Batch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve() / "inputs"
        src = Fixture()
        P.initialize(self.root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
        P.discover(self.root, requests=100, read=src.read)
        P.collect(self.root, files=1000, read=src.read)

    def test_counts_effective_tests_and_net_new_against_seen(self):
        out = B.batch(self.root, windows=[W1, W2], pools=[POOL], **KW)
        c = out["counts"]
        self.assertEqual((c["families"], c["screened"], c["coordinates"]), (2, 2, 4))
        self.assertEqual(c["effective_tests"], c["net_new_effective"])
        self.assertGreater(c["effective_tests"], 0)
        ids = out["net_new_ids"]
        self.assertEqual(len(set(ids)), len(ids))
        again = B.batch(self.root, windows=[W1, W2], pools=[POOL], seen=ids, **KW)
        self.assertEqual(again["counts"]["net_new_effective"], 0)             # same questions are not new
        self.assertEqual(again["counts"]["effective_tests"], c["effective_tests"])
        self.assertEqual([r["question_id"] for f in again["families"] for r in f["rows"]],
                         [r["question_id"] for f in out["families"] for r in f["rows"]])

    def test_workers_do_not_change_ids_or_counts(self):
        one = B.batch(self.root, windows=[W1, W2], pools=[POOL], **KW)
        two = B.batch(self.root, windows=[W1, W2], pools=[POOL], workers=2, **KW)
        self.assertEqual(one["counts"], two["counts"])
        self.assertEqual(one["net_new_ids"], two["net_new_ids"])

    def test_single_job_keeps_same_output_without_starting_workers(self):
        one = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        with mock.patch("concurrent.futures.ProcessPoolExecutor", side_effect=AssertionError("unexpected pool")):
            two = B.batch(self.root, windows=[W2], pools=[POOL2], workers=2, **KW2)
        self.assertEqual((two["cost"]["workers"], two["cost"]["workers_used"]), (2, 1))
        for result in (one, two):
            del result["cost"]
        self.assertEqual(one, two)

    def test_real_batch_declares_full_axis_only_when_every_hour_is_observed(self):
        # Main 6105711582 on #917, through batch -> run_family -> screen -> clusters.
        full = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        self.assertIs(full["families"][0]["window_fully_observed"], True)
        self.assertEqual(full["counts"]["cluster_week_axis"],
                         {"FULL_WINDOW_EMPTY_WEEKS_ZERO": 1, "OBSERVATION_INCOMPLETE_UNDECIDABLE": 0})
        real = B.L.load

        def gap(*a, **k):
            ms, opn, close, qvol, funding, cost_known, report = real(*a, **k)
            hole = ms >= W2[1] - 2 * 3_600_000                     # last two hours of the window, one coin
            opn, close, qvol = opn.copy(), close.copy(), qvol.copy()
            opn[hole, 0] = close[hole, 0] = qvol[hole, 0] = float("nan")
            return ms, opn, close, qvol, funding, cost_known, report

        with mock.patch.object(B.L, "load", gap):
            holed = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        fam = holed["families"][0]
        self.assertEqual(fam["status"], "SCREENED")
        self.assertTrue(any(r["status"] == "COMPLETE" for r in fam["rows"]))   # the gap does not fail the row
        self.assertIs(fam["window_fully_observed"], False)
        c = holed["counts"]
        self.assertEqual(c["cluster_week_axis"],
                         {"FULL_WINDOW_EMPTY_WEEKS_ZERO": 0, "OBSERVATION_INCOMPLETE_UNDECIDABLE": 1})
        self.assertEqual(c["cluster_windows_undecidable"], 1)
        self.assertEqual(c["batch_window_clusters"], len({r["cluster"] for r in fam["rows"] if "cluster" in r}))
        # coordinates, ids and attempts are unchanged by the observation flag
        self.assertEqual([r["question_id"] for r in fam["rows"]],
                         [r["question_id"] for r in full["families"][0]["rows"]])
        self.assertEqual((c["coordinates"], c["effective_tests"]),
                         (full["counts"]["coordinates"], full["counts"]["effective_tests"]))

    def test_real_batch_funding_gap_in_the_lookback_is_not_full(self):
        # Main 6105751555 on #917: window candles complete, funding unknown before the window start drops a
        # carry decision; the window must not be declared full. ids and counts are kept.
        full = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        self.assertIs(full["families"][0]["window_fully_observed"], True)
        latelisted = B.batch(self.root, windows=[W2], pools=[POOL], **KW)
        self.assertIs(latelisted["families"][0]["window_fully_observed"], False)   # listing inside warmup
        real = B.L.load

        def lookback_gap(*a, **k):
            ms, opn, close, qvol, funding, cost_known, report = real(*a, **k)
            cost_known = cost_known.copy()
            cost_known[ms < W2[0], 0] = False                   # only the warmup, never the window itself
            return ms, opn, close, qvol, funding, cost_known, report

        with mock.patch.object(B.L, "load", lookback_gap):
            out = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        fam = out["families"][0]
        self.assertIs(fam["window_fully_observed"], False)
        self.assertEqual(out["counts"]["cluster_week_axis"],
                         {"FULL_WINDOW_EMPTY_WEEKS_ZERO": 0, "OBSERVATION_INCOMPLETE_UNDECIDABLE": 1})
        self.assertEqual([r["question_id"] for r in fam["rows"]],
                         [r["question_id"] for r in full["families"][0]["rows"]])
        self.assertEqual(out["counts"]["coordinates"], full["counts"]["coordinates"])

    def test_real_batch_warmup_shorter_than_grid_lookback_is_not_full(self):
        # Main 6105779941 on #917: 744 h warmup vs 745 h for mom/720/24; arrays are all finite.
        self.assertEqual(B.L.full_grid_geometry(B.V.default_grid(), 744)[0], 745)
        grid = [("mom", 30, 0, 4, 1 / 3)]                      # needs 31 h of lookback
        ok = B.batch(self.root, windows=[W2], pools=[POOL2], **dict(KW2, grid=grid, warmup=31))
        short = B.batch(self.root, windows=[W2], pools=[POOL2], **dict(KW2, grid=grid, warmup=30))
        self.assertEqual((ok["families"][0]["warmup_covers_grid"], short["families"][0]["warmup_covers_grid"]),
                         (True, False))
        self.assertIs(short["families"][0]["window_fully_observed"], False)
        self.assertEqual(short["counts"]["cluster_week_axis"]["FULL_WINDOW_EMPTY_WEEKS_ZERO"], 0)
        self.assertEqual(ok["counts"]["cluster_week_axis"]["FULL_WINDOW_EMPTY_WEEKS_ZERO"], 1)
        self.assertEqual(short["counts"]["batch_window_clusters"], 0)
        self.assertEqual(short["counts"]["effective_tests"], 0)

    def test_unspecified_warmup_covers_longest_lookback_before_loading_data(self):
        for grid, hours in ((None, 745), ([("mom", 900, 24, 4, 1 / 3)], 925)):
            with self.subTest(grid=grid), mock.patch.object(B, "run_family", wraps=B.run_family) as run:
                B.batch(self.root, windows=[W2], pools=[POOL2], grid=grid, draws=9, min_n=2)
                self.assertEqual(run.call_args.kwargs["warmup"], hours)

    def test_short_warmup_does_not_consume_effective_record_identity(self):
        # Same frozen question: an incomplete read is still an attempt, but it must not occupy the
        # effective counter before the first complete read. Exercise real PIT -> screen -> file commit.
        grid = [("mom", 30, 0, 4, 1 / 3)]
        record = self.root.parent / "effective.txt"
        counts, committed, identities = [], [], []
        for warmup in (30, 31, 31):
            seen = record.read_text().split() if record.exists() else ()
            out = B.batch(self.root, windows=[W2], pools=[POOL2], seen=seen,
                          **dict(KW2, grid=grid, warmup=warmup))
            fam = out["families"][0]
            self.assertEqual(fam["status"], "SCREENED")
            self.assertEqual(fam["rows"][0]["status"], "COMPLETE")
            self.assertEqual(out["counts"]["coordinates"], 1)
            self.assertLessEqual(out["counts"]["batch_window_clusters"], out["counts"]["effective_tests"])
            identities.append(fam["rows"][0]["question_id"])
            counts.append(out["counts"]["net_new_effective"])
            committed.append(len(B.commit_new(str(record), out["net_new_ids"])))
        self.assertEqual(len(set(identities)), 1)
        self.assertEqual(counts, [0, 1, 0])
        self.assertEqual(committed, [0, 1, 0])
        self.assertEqual(record.read_text().split(), identities[:1])

    def test_short_warmup_does_not_suppress_valid_cells_in_same_family(self):
        grid = [("mom", 2, 0, 4, 1 / 3), ("mom", 30, 0, 4, 1 / 3)]
        short = B.batch(self.root, windows=[W2], pools=[POOL2],
                        **dict(KW2, grid=grid, warmup=30))
        fam = short["families"][0]
        self.assertFalse(fam["warmup_covers_grid"])
        self.assertEqual([r["warmup_covers_coordinate"] for r in fam["rows"]], [True, False])
        self.assertEqual(short["net_new_ids"], [fam["rows"][0]["question_id"]])
        self.assertEqual(short["counts"]["effective_tests"], 1)
        self.assertEqual(short["counts"]["batch_window_clusters"], 1)
        self.assertNotIn("cluster", fam["rows"][1])
        complete = B.batch(self.root, windows=[W2], pools=[POOL2], seen=short["net_new_ids"],
                           **dict(KW2, grid=grid, warmup=31))
        self.assertEqual(complete["counts"]["effective_tests"], 2)
        self.assertEqual(complete["net_new_ids"], [fam["rows"][1]["question_id"]])
        self.assertEqual(complete["counts"]["coordinates"], short["counts"]["coordinates"])

    def test_short_warmup_keeps_biased_winner_out_of_family_test(self):
        # An intentionally stronger, underwarmed cell must remain only a diagnostic row.
        symbols = [f"ASSET{i}" for i in range(8)]
        grid = [("mom", 2, 0, 4, .25), ("mom", 30, 0, 4, .25)]
        start = P.clock("2025-01-01T00:00:00Z")
        closes = np.exp(np.random.default_rng(12).normal(0, .09, (148, 8))) * 100
        opens = np.full_like(closes, 100.)
        for entry in range(34, len(opens) - 4, 4):
            ranks = np.argsort(closes[entry - 1] / closes[entry - 31])
            opens[entry + 4, ranks[:2]] *= .985
            opens[entry + 4, ranks[-2:]] *= 1.015
        hours = start + np.arange(len(opens), dtype=np.int64) * B.HOUR
        volume = np.full_like(opens, 10.)
        known_cost = np.ones_like(opens, dtype=bool)
        empty_funding = [(np.array([], dtype=np.int64), np.array([]), np.array([])) for _ in symbols]
        panel = hours, opens, closes, volume, empty_funding, known_cost, {"kept": symbols}
        params = dict(windows=[(int(hours[30]), int(hours[-1]) + B.HOUR)], pools=[symbols],
                      warmup=30, draws=39, fee_bps=15, min_n=len(symbols))
        with mock.patch.object(B.L, "load", return_value=panel):
            result = B.batch(self.root, grid=grid, **params)
            control = B.batch(self.root, grid=grid[:1], **params)
        family, reference = result["families"][0], control["families"][0]
        supported, truncated = family["rows"]
        self.assertFalse(truncated["warmup_covers_coordinate"])
        self.assertGreater(truncated["net_usdt"], supported["net_usdt"])
        self.assertEqual(family["best"]["question_id"], supported["question_id"])
        for key in ("verdict", "p", "p_exact", "survives_fdr"):
            self.assertEqual(family[key], reference[key])
        self.assertNotIn(truncated["question_id"], result["net_new_ids"])
        self.assertEqual(family["null_coordinates"], 1)

    def test_missing_pool_member_waits_and_is_not_counted(self):
        out = B.batch(self.root, windows=[W1], pools=[POOL + ["NOPEUSDT"]], **KW)
        fam = out["families"][0]
        self.assertEqual((fam["status"], fam["missing"]), ("WAIT_SYMBOLS", ["NOPEUSDT"]))
        self.assertEqual(out["counts"]["effective_tests"], 0)

    def test_question_id_separates_window_pool_and_cost(self):
        base = B.question_id("xs_panel", GRID[0], ["a", "b"], POOL, 5.0, 600.0, 3)
        self.assertEqual(base, B.question_id("xs_panel", GRID[0], ["a", "b"], list(reversed(POOL)), 5.0, 600.0, 3))
        for other in (B.question_id("xs_panel", GRID[0], ["a", "c"], POOL, 5.0, 600.0, 3),
                      B.question_id("xs_panel", GRID[0], ["a", "b"], POOL[:2], 5.0, 600.0, 3),
                      B.question_id("xs_panel", GRID[0], ["a", "b"], POOL, 7.0, 600.0, 3)):
            self.assertNotEqual(base, other)

    def test_bh_controls_across_families(self):
        self.assertEqual(B.bh([0.001, 0.04, 0.03, None, 0.9], 0.05, "bh"), {0})
        self.assertEqual(B.bh([0.01, 0.02, 0.03], 0.05, "bh"), {0, 1, 2})
        self.assertEqual(B.bh([None, None], 0.05), set())
        self.assertEqual(B.bh([], 0.05), set())
        with self.assertRaisesRegex(ValueError, "fdr_dependence_unknown"):
            B.bh([0.01], 0.05, "none")

    def test_default_by_survives_gpt_dependence_counterexample(self):
        # GPT 7255744485: two true nulls, P=.025 each of (.025,1),(1,.025),(.05,.05), else (1,1).
        # Plain BH falsely rejects with prob .075 > alpha; BY must keep FDR <= alpha.
        law = [((0.025, 1.0), 0.025), ((1.0, 0.025), 0.025), ((0.05, 0.05), 0.025), ((1.0, 1.0), 0.925)]
        err = {d: sum(w for ps, w in law if B.bh(list(ps), 0.05, d)) for d in ("bh", "by")}
        self.assertAlmostEqual(err["bh"], 0.075)
        self.assertLessEqual(err["by"], 0.05)

    def test_duplicate_pool_takes_one_slot_and_one_count(self):
        # Main 7255673645: reversed pool order must not double net-new or BH slots
        once = B.batch(self.root, windows=[W1], pools=[POOL], **KW)
        twice = B.batch(self.root, windows=[W1, W1], pools=[POOL, list(reversed(POOL))], **KW)
        self.assertEqual(twice["counts"]["families"], 1)
        self.assertEqual(twice["counts"]["merged_duplicates"], 2)
        self.assertEqual(twice["counts"]["net_new_effective"], once["counts"]["net_new_effective"])
        self.assertEqual(twice["net_new_ids"], once["net_new_ids"])
        with self.assertRaisesRegex(ValueError, "batch_duplicate_symbols_in_pool"):
            B.batch(self.root, windows=[W1], pools=[POOL + POOL[:1]], **KW)

    def test_pool_below_min_n_waits_and_is_never_computed(self):
        # GPT 7255744485: a pool smaller than min_n can never rebalance
        with mock.patch.object(B.L, "load", side_effect=AssertionError("must not load")):
            out = B.batch(self.root, windows=[W1], pools=[POOL], **dict(KW, min_n=4))
        self.assertEqual(out["families"][0]["status"], "WAIT_POOL_BELOW_MIN_N")
        self.assertEqual((out["counts"]["pool_below_min_n"], out["counts"]["effective_tests"]), (1, 0))

    def test_exact_settlement_index_is_passed_and_coverage_reported(self):
        # Main 7255673645: reuse panel_from_pit exact pages; counts carry cost coverage
        approx = B.batch(self.root, windows=[W1], pools=[POOL], **KW)
        self.assertIn(approx["families"][0]["cost_coverage"], ("APPROXIMATE", "COST_UNKNOWN_PRESENT"))
        self.assertEqual(sum(approx["counts"]["effective_by_cost_coverage"].values()),
                         approx["counts"]["effective_tests"])
        real = B.L.load
        seen = {}

        def spy(*a, **k):
            seen.update(k)
            return real(*a, **{x: y for x, y in k.items() if x != "exact_settlements"})
        with mock.patch.object(B.L, "load", side_effect=spy):
            B.batch(self.root, windows=[W1], pools=[POOL], exact_settlements="/pinned/index.json", **KW)
        self.assertEqual(seen.get("exact_settlements"), "/pinned/index.json")

    def test_quarters_clip_to_range(self):
        q = B.quarters(P.clock("2024-02-15T00:00:00Z"), P.clock("2024-08-01T00:00:00Z"))
        self.assertEqual([(B._iso(a), B._iso(b)) for a, b in q],
                         [("2024-02-15T00:00:00Z", "2024-04-01T00:00:00Z"),
                          ("2024-04-01T00:00:00Z", "2024-07-01T00:00:00Z"),
                          ("2024-07-01T00:00:00Z", "2024-08-01T00:00:00Z")])

    def test_cli_records_net_new_ids_once(self):
        import continuing_plan as C
        rec = self.root.parent / "seen.txt"
        argv = ["--root", str(self.root), "--runtime", str(self.root.parent), "--start", "2025-01-02T00:00:00Z",
                "--end", "2025-01-03T12:00:00Z", "--pool", *POOL, "--draws", "9", "--min-n", "3",
                "--warmup-hours", "24", "--seen", str(rec), "--record", str(rec), "--summary-only"]
        with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
                mock.patch.object(C, "research_reserved_windows", return_value={}), \
                mock.patch.object(B.V, "default_grid", return_value=GRID):
            outs = []
            for _ in range(2):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    B.main(argv)
                outs.append(json.loads(buf.getvalue())["counts"])
        self.assertGreater(outs[0]["net_new_effective"], 0)
        self.assertEqual(outs[1]["net_new_effective"], 0)
        self.assertEqual(len(rec.read_text().split()), outs[0]["net_new_effective"])

    def test_cli_first_rank_draw_budget_is_opt_in(self):
        import continuing_plan as C
        argv = ["--root", str(self.root), "--runtime", str(self.root.parent),
                "--start", "2025-01-02T00:00:00Z", "--end", "2025-01-03T12:00:00Z",
                "--draws", "199", "--min-n", "3", "--warmup-hours", "24", "--summary-only"]
        for i in range(10):
            argv.extend(["--pool", "AAAUSDT", "BBBUSDT", f"NOPE{i}USDT"])
        with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
                mock.patch.object(C, "research_reserved_windows", return_value={}):
            for flags, expected in (([], 199), (["--draws-for-power"], 585)):
                with self.subTest(flags=flags):
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        B.main(argv + flags)
                    out = json.loads(buf.getvalue())
                    self.assertEqual(out["draws"], expected)
                    self.assertEqual(out["counts"]["families"], 10)
                    self.assertEqual(out["counts"]["screened"], 0)  # Budget is set before data readiness.

    def test_question_id_folds_in_only_a_non_default_fee_model(self):
        args = ("xs_panel", ("mom", 24, 0, 24, 0.2), ["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"],
                ["BBBUSDT", "AAAUSDT", "CCCUSDT"], 5.0, 600.0, 30)
        golden = "0156904b437fd1cdbaa38f3bf3c3aae1a10fdbdd0b2d9dea02f2d65a39aaf1d3"   # origin/main e5bc694f
        self.assertEqual(B.question_id(*args), golden)
        self.assertEqual(B.question_id(*args, fees="full_rotation"), golden)
        self.assertNotEqual(B.question_id(*args, fees="turnover"), golden)
        with self.assertRaisesRegex(ValueError, "panel_fee_model_unknown"):
            B.question_id(*args, fees="rotation")
        with mock.patch.object(B.L, "load", side_effect=AssertionError("must not load")), \
                self.assertRaisesRegex(ValueError, "panel_fee_model_unknown"):
            B.batch(self.root, windows=[W1], pools=[POOL], fees="rotation", **KW)

    def test_fee_model_reaches_output_ids_observed_run_and_every_null_draw(self):
        plain = B.batch(self.root, windows=[W2], pools=[POOL2], **KW2)
        named = B.batch(self.root, windows=[W2], pools=[POOL2], fees="full_rotation", **KW2)
        real, seen = B.V.run, []

        def spy(*a, **k):
            seen.append((k.get("fees"), k["keys"] is not None))
            return real(*a, **k)

        with mock.patch.object(B.V, "run", spy):
            turn = B.batch(self.root, windows=[W2], pools=[POOL2], fees="turnover", **KW2)
        self.assertEqual((plain["fee_model"], turn["fee_model"]), ("full_rotation", "turnover"))
        self.assertEqual(plain["execution_model"], turn["execution_model"])
        for result in (plain, named):
            del result["cost"]
        self.assertEqual(plain, named)                                   # the default, named or not
        # one fee model for the observed coordinates (no keys) and for the relabelled draws (keys)
        self.assertEqual({model for model, _ in seen}, {"turnover"})
        drawn = sum(null for _, null in seen)
        self.assertEqual(len(seen) - drawn, len(GRID))
        self.assertEqual(drawn, len(GRID) * turn["families"][0]["draws_used"])
        self.assertGreater(drawn, 0)
        old, new = plain["families"][0], turn["families"][0]
        self.assertEqual((old["status"], new["status"]), ("SCREENED", "SCREENED"))
        for cell, before, after in zip(GRID, old["rows"], new["rows"]):
            args = ("xs_panel", cell, old["window"], POOL2, 5.0, 600.0, 2)
            self.assertEqual(before["question_id"], B.question_id(*args))
            self.assertEqual(after["question_id"], B.question_id(*args, fees="turnover"))
            self.assertNotEqual(before["question_id"], after["question_id"])
            self.assertEqual((before["periods"], before["legs"]), (after["periods"], after["legs"]))
        self.assertTrue(plain["net_new_ids"])
        self.assertTrue(set(plain["net_new_ids"]).isdisjoint(turn["net_new_ids"]))
        # a question answered under one fee model is not "seen" under the other
        again = B.batch(self.root, windows=[W2], pools=[POOL2], fees="turnover", seen=plain["net_new_ids"], **KW2)
        self.assertEqual(again["net_new_ids"], turn["net_new_ids"])

    def test_cli_fees_option_reports_the_model_and_records_other_ids(self):
        import continuing_plan as C
        argv = ["--root", str(self.root), "--runtime", str(self.root.parent), "--start", "2025-01-02T00:00:00Z",
                "--end", "2025-01-03T12:00:00Z", "--pool", *POOL, "--draws", "9", "--min-n", "3",
                "--warmup-hours", "24", "--summary-only"]
        outs, records = [], []
        with mock.patch.object(C, "node_research", return_value={"declared": "fixture"}), \
                mock.patch.object(C, "research_reserved_windows", return_value={}), \
                mock.patch.object(B.V, "default_grid", return_value=GRID):
            for name, flags in (("plain", []), ("turnover", ["--fees", "turnover"])):
                record = self.root.parent / (name + ".txt")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    B.main(argv + ["--record", str(record)] + flags)
                outs.append(json.loads(buf.getvalue()))
                records.append(set(record.read_text().split()))
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
                B.main(argv + ["--fees", "rotation"])
        self.assertEqual([o["fee_model"] for o in outs], ["full_rotation", "turnover"])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("--fees", err.getvalue())
        self.assertTrue(records[0] and records[1])
        self.assertTrue(records[0].isdisjoint(records[1]))


if __name__ == "__main__":
    unittest.main()


def _commit(args):
    import research_batch as Bm
    return Bm.commit_new(*args)


class Counting(unittest.TestCase):
    def test_hour_floor_merges_second_offsets(self):
        ws, _, merged = B.canonical_jobs([W1, (W1[0] + 1000, W1[1] + 1000)], [POOL], 3)
        self.assertEqual((ws, merged), ([W1], 1))
        with self.assertRaisesRegex(ValueError, "batch_window_empty_after_hour_floor"):
            B.canonical_jobs([(W1[0], W1[0] + 1000)], [POOL], 3)

    def test_concurrent_commits_count_each_id_once(self):
        from concurrent.futures import ProcessPoolExecutor
        with tempfile.TemporaryDirectory() as t:
            rec = str(Path(t) / "ids.txt")
            ids = ["a" * 64, "b" * 64]
            with ProcessPoolExecutor(max_workers=4) as ex:
                got = list(ex.map(_commit, [(rec, ids)] * 8))
            self.assertEqual(sum(len(g) for g in got), 2)
            self.assertEqual(sorted(Path(rec).read_text().split()), sorted(ids))
            self.assertEqual(B.commit_new(rec, ids), [])

    def test_malformed_record_refuses_without_writing(self):
        a, b = "a" * 64, "b" * 64
        with tempfile.TemporaryDirectory() as tmp:
            for body in (a, a + "\nxyz\n", a + b + "\n"):        # torn tail, bad line, merged line
                rec = Path(tmp) / "ids.txt"
                rec.write_text(body)
                with self.assertRaisesRegex(ValueError, "batch_record_malformed"):
                    B.commit_new(str(rec), [b])
                self.assertEqual(rec.read_text(), body)
            rec.write_text(a + "\n")
            self.assertEqual(B.commit_new(str(rec), [b]), [b])
            self.assertEqual(B.commit_new(str(rec), [a, b]), [])
            self.assertEqual(rec.read_text(), a + "\n" + b + "\n")

    def test_fdr_power_retains_first_rank_draw_budget(self):
        low = B.fdr_power(8, 199, 0.05, "by")
        self.assertFalse(low["first_rank_can_survive"])   # 1/200 > 0.05/(8*H_8)
        self.assertTrue(low["any_can_survive"])
        need = low["min_draws_for_one"]
        self.assertTrue(B.fdr_power(8, need, 0.05, "by")["first_rank_can_survive"])
        self.assertFalse(B.fdr_power(8, need - 1, 0.05, "by")["first_rank_can_survive"])
        self.assertTrue(B.fdr_power(8, 199, 0.05, "bh")["first_rank_can_survive"])
        empty = B.fdr_power(0, 199, 0.05)
        self.assertEqual(empty["m"], 0)
        self.assertFalse(empty["any_can_survive"])
        self.assertFalse(empty["first_rank_can_survive"])
        self.assertIsNone(empty["min_draws_for_one"])

    def test_three_families_can_survive_below_first_rank_resolution(self):
        power = B.fdr_power(10, 199, 0.05, "by")
        self.assertEqual(B.bh([0.005] * 3 + [1.0] * 7, 0.05, "by"), {0, 1, 2})
        self.assertTrue(power["any_can_survive"])
        self.assertFalse(power["first_rank_can_survive"])
        self.assertEqual(power["min_draws_for_one"], 585)
        self.assertEqual(B.bh([0.005] + [1.0] * 9, 0.05, "by"), set())

    def test_fdr_resolution_boundary_matches_step_up(self):
        for dependence, m, draws, any_rank, first_rank in (
                ("by", 2, 28, False, False), ("by", 2, 29, True, False),
                ("by", 2, 59, True, True), ("bh", 4, 19, True, False),
                ("bh", 4, 79, True, True), ("by", 1, 19, True, True)):
            with self.subTest(dependence=dependence, m=m, draws=draws):
                power = B.fdr_power(m, draws, 0.05, dependence)
                self.assertEqual(bool(B.bh([power["min_p"]] * m, 0.05, dependence)), any_rank)
                self.assertEqual(power["any_can_survive"], any_rank)
                self.assertEqual(power["first_rank_can_survive"], first_rank)

    def test_alpha_factory_fallback_matches_batch_resolution(self):
        import alpha_factory as A
        for args in ((0, 199, 0.05, "by"), (10, 199, 0.05, "by"),
                     (10, 585, 0.05, "by"), (2, 29, 0.05, "by"), (4, 19, 0.05, "bh")):
            with self.subTest(args=args):
                self.assertEqual(A._fdr_power_local(*args), B.fdr_power(*args))
                self.assertEqual(A.fdr_power(*args), B.fdr_power(*args))

    def test_fdr_resolution_matches_step_up_float_order(self):
        import alpha_factory as A
        for dependence, m, alpha, any_rank, first_rank in (
                ("bh", 29, 0.01, False, False),
                ("by", 3, 0.05499999999999999, True, True)):
            for diagnostic, screen in ((B.fdr_power, B.bh), (A._fdr_power_local, A._bh_local)):
                with self.subTest(dependence=dependence, m=m, diagnostic=diagnostic.__name__):
                    power = diagnostic(m, 99, alpha, dependence)
                    p = power["min_p"]
                    self.assertEqual(bool(screen([p] * m, alpha, dependence)), any_rank)
                    self.assertEqual(bool(screen([p] + [None] * (m - 1), alpha, dependence)), first_rank)
                    self.assertEqual(power["any_can_survive"], any_rank)
                    self.assertEqual(power["first_rank_can_survive"], first_rank)
                    self.assertEqual(power, B.fdr_power(m, 99, alpha, dependence))

    def test_first_rank_budget_is_minimal_at_float_boundaries(self):
        import alpha_factory as A
        import math
        for dependence, m, alpha, expected in (
                ("bh", 29, 0.01, 2899), ("by", 3, 0.05499999999999999, 99),
                ("bh", 1, math.nextafter(0.05, 0.0), 20),
                ("by", 1, math.nextafter(0.05, 0.0), 20),
                ("bh", 1, 1.0 / 49, 48), ("by", 1, 1.0 / 49, 48),
                ("bh", 1, 1e-30, None)):
            for diagnostic, screen in ((B.fdr_power, B.bh), (A._fdr_power_local, A._bh_local)):
                with self.subTest(dependence=dependence, m=m, alpha=alpha,
                                  diagnostic=diagnostic.__name__):
                    need = diagnostic(m, 0, alpha, dependence)["min_draws_for_one"]
                    if expected is not None:
                        self.assertEqual(need, expected)
                    # None preserves the denominator and prevents a later rank from hiding a miss.
                    self.assertEqual(screen([1.0 / (need + 1)] + [None] * (m - 1), alpha, dependence), {0})
                    self.assertEqual(screen([1.0 / need] + [None] * (m - 1), alpha, dependence), set())


class Clusters(unittest.TestCase):
    M = B.MONDAY + 3_600_000          # one hour after a UTC Monday 00:00

    def wk(self, xs, start=0):
        return [(self.M + (start + k) * B.WEEK, float(x)) for k, x in enumerate(xs)]

    def test_negated_and_scaled_paths_fold_distinct_paths_stay(self):
        base = [1.0, -2.0, 3.0, 0.5, -1.0]
        paths = [(5.0, "a", self.wk(base)), (4.0, "b", self.wk([-x for x in base])),
                 (3.0, "c", self.wk([2 * x for x in base])), (2.0, "d", self.wk([0.3, 0.3, -0.2, 2.0, 1.5]))]
        label, weeks, ok = B.clusters(paths, 0.7)
        self.assertTrue(ok)
        self.assertEqual(weeks, 5)
        self.assertEqual(label[0], label[1])
        self.assertEqual(label[0], label[2])
        self.assertNotEqual(label[0], label[3])
        self.assertEqual(len(set(label)), 2)

    def test_week_starts_monday_utc_and_books_at_exit(self):
        sunday = B.MONDAY + 6 * 86_400_000 + 3_600_000
        monday = B.MONDAY + B.WEEK + 3_600_000
        _, weeks, _ = B.clusters([(0.0, "a", [(sunday, 1.0), (monday, 1.0)])], 0.7)
        self.assertEqual(weeks, 2)                       # Sunday and next Monday are different weeks
        thursday = B.MONDAY + 3 * 86_400_000
        wednesday = thursday - 3_600_000
        _, weeks, _ = B.clusters([(0.0, "a", [(wednesday, 1.0), (thursday, 1.0)])], 0.7)
        self.assertEqual(weeks, 1)                       # the old epoch (Thursday) boundary is gone

    def test_two_weeks_do_not_merge_distinct_paths_but_identical_ones_merge(self):
        paths = [(3.0, "a", self.wk([1, 2])), (2.0, "b", self.wk([-100, 100])),
                 (1.0, "c", self.wk([0, 0])), (1.0, "d", self.wk([0, 0])), (0.5, "e", self.wk([-1, -2]))]
        label, weeks, ok = B.clusters(paths, 0.7)
        self.assertFalse(ok)
        self.assertNotEqual(label[0], label[1])          # |corr| = 1 with two points is not evidence
        self.assertEqual(label[2], label[3])             # identical flat paths are one group
        self.assertEqual(label[0], label[4])             # exact mirror is one group
        self.assertEqual(len(set(label)), 3)

    def test_grouping_is_invariant_to_input_order(self):
        A, Bv = [1, -1, 1, -1], [1, 1, -1, -1]
        C = [x + y for x, y in zip(A, Bv)]
        items = [(0.0, "qa", self.wk(A)), (0.0, "qb", self.wk(Bv)), (0.0, "qc", self.wk(C))]
        counts = set()
        import itertools
        for perm in itertools.permutations(items):
            label, _, _ = B.clusters(list(perm), 0.7)
            groups = {}
            for (_, key, _), c in zip(perm, label):
                groups.setdefault(c, set()).add(key)
            counts.add(frozenset(frozenset(g) for g in groups.values()))
        self.assertEqual(len(counts), 1)

    def test_cluster_threshold_must_be_finite_and_in_unit_interval(self):
        # Main 7262735871 on #906: -1 gave 1 group and NaN gave every path its own group, both exiting 0.
        paths = [(1.0, "a", self.wk([1, 2, 3])), (0.5, "b", self.wk([3, 1, 2]))]
        for bad in (-1, -0.01, 1.01, float("nan"), float("inf"), float("-inf"), "x", None):
            with self.assertRaises(ValueError):
                B.clusters(paths, bad)
            with self.assertRaises(ValueError):
                B.batch("/nonexistent", windows=[W1], pools=[POOL], **dict(KW, cluster_rho=bad))
        base = ["--root", "/nonexistent", "--runtime", "/nonexistent", "--start", "2025-01-02T00:00:00Z",
                "--end", "2025-01-03T12:00:00Z", "--pool", *POOL]
        for bad in ("-1", "nan", "inf", "1.5"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
                B.main(base + ["--cluster-rho", bad])
            self.assertEqual(e.exception.code, 2)        # argparse refuses before runtime checks
            self.assertIn("cluster_rho_", err.getvalue())
        with self.assertRaises(SystemExit) as e:          # a valid value passes parsing, then the runtime check
            B.main(base + ["--cluster-rho", "0.7"])
        self.assertEqual(str(e.exception), "panel_runtime_without_research_configuration")
        for ok in (0, 0.0, 0.7, 1, "0.7"):
            self.assertEqual(B.valid_cluster_rho(ok), float(ok))
        self.assertEqual(B.clusters(paths, 0.7)[0], B.clusters(paths)[0])

    def test_empty_weeks_inside_the_window_count_as_zero(self):
        # GPT 7264334364 on #906: the same realized path must not change group because empty weeks were
        # or were not written down.
        a, b = self.wk([1, 2, 3]), self.wk([3, 2, 1])
        lo, hi = B.MONDAY, B.MONDAY + 6 * B.WEEK
        old, weeks_old, _ = B.clusters([(6.0, "a", a), (6.0, "b", b)], 0.7)
        self.assertEqual((len(set(old)), weeks_old), (1, 3))      # exit weeks only: rho = -1, merged
        label, weeks, ok = B.clusters([(6.0, "a", a), (6.0, "b", b)], 0.7, window=(lo, hi))
        self.assertTrue(ok)
        self.assertEqual((len(set(label)), weeks), (2, 6))        # full window: rho = 0.5, two groups
        zeros = self.wk([0, 0, 0], start=3)
        explicit, weeks2, _ = B.clusters([(6.0, "a", a + zeros), (6.0, "b", b + zeros)], 0.7, window=(lo, hi))
        self.assertEqual((explicit, weeks2), (label, weeks))       # written-down zeros change nothing
        with self.assertRaises(ValueError):
            B.clusters([(1.0, "a", self.wk([1], start=6))], 0.7, window=(lo, hi))
        with self.assertRaises(ValueError):
            B.clusters([], 0.7, window=(hi, lo))
        # a window ending exactly on Monday 00:00 does not open the next week
        self.assertEqual(B.clusters([], 0.7, window=(lo, hi))[1], 6)

    def test_unobserved_window_is_never_declared_full(self):
        # Main 6105711582 on #917: a gap makes run() skip rebalances and the row can still be COMPLETE, so a
        # missing week must not be read as a zero week. Distinct paths never merge without full observation.
        a, b = self.wk([1, 2, 3]), self.wk([3, 2, 1])
        lo, hi = B.MONDAY, B.MONDAY + 6 * B.WEEK
        label, weeks, ok = B.clusters([(6.0, "a", a), (6.0, "b", b)], 0.0, window=(lo, hi), observed=False)
        self.assertFalse(ok)
        self.assertEqual((len(set(label)), weeks), (2, 6))
        mirror, _, _ = B.clusters([(6.0, "a", a), (-6.0, "m", self.wk([-1, -2, -3]))], 0.0, window=(lo, hi),
                                  observed=False)
        self.assertEqual(len(set(mirror)), 1)                       # identical/mirror still one group
        import numpy as np
        ms = np.arange(lo, lo + 4 * 3_600_000, 3_600_000)
        full = np.ones((4, 2))
        self.assertTrue(B.window_fully_observed(ms, full, full, full, lo, lo + 4 * 3_600_000))
        self.assertFalse(B.window_fully_observed(ms, full, full, full, lo, lo + 5 * 3_600_000))  # hour missing
        holed = full.copy()
        holed[2, 1] = np.nan
        for k in range(3):
            arrs = [full, full, full]
            arrs[k] = holed
            self.assertFalse(B.window_fully_observed(ms, *arrs, lo, lo + 4 * 3_600_000))
        known = np.ones((4, 2), dtype=bool)
        self.assertTrue(B.window_fully_observed(ms, full, full, full, lo, lo + 4 * 3_600_000, cost_known=known))
        known[0, 0] = False
        self.assertFalse(B.window_fully_observed(ms, full, full, full, lo, lo + 4 * 3_600_000, cost_known=known))

    def test_batch_reports_clusters_not_above_effective_tests(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve() / "inputs"
            src = Fixture()
            P.initialize(root, "2025-01-01T00:00:00Z", "2025-01-04T00:00:00Z", candle_archive="daily")
            P.discover(root, requests=100, read=src.read)
            P.collect(root, files=1000, read=src.read)
            out = B.batch(root, windows=[W1, W2], pools=[POOL], **KW)
        c = out["counts"]
        self.assertNotIn("independent_clusters", c)
        self.assertGreaterEqual(c["batch_window_clusters"], 1 if c["effective_tests"] else 0)
        self.assertLessEqual(c["batch_window_clusters"], c["effective_tests"])
        self.assertTrue(all("trace" not in r for f in out["families"] for r in f["rows"]))
