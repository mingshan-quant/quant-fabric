"""Batch coarse research: counts, net-new ids, BH and denominators. Synthetic inputs, never alpha evidence."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
from producer import pit_history as P  # noqa: E402
import research_batch as B  # noqa: E402
from test_panel_from_pit import Fixture  # noqa: E402

GRID = [("mom", 2, 0, 4, 1 / 3), ("rev", 2, 0, 4, 1 / 3)]
POOL = ["AAAUSDT", "BBBUSDT", "LATEUSDT"]
KW = dict(grid=GRID, warmup=24, draws=9, fee_bps=5.0, min_n=3)
W1 = (P.clock("2025-01-02T00:00:00Z"), P.clock("2025-01-02T20:00:00Z"))
W2 = (P.clock("2025-01-02T20:00:00Z"), P.clock("2025-01-03T12:00:00Z"))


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
        self.assertEqual(B.bh([0.001, 0.04, 0.03, None, 0.9], 0.05), {0})
        self.assertEqual(B.bh([0.01, 0.02, 0.03], 0.05), {0, 1, 2})
        self.assertEqual(B.bh([None, None], 0.05), set())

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


if __name__ == "__main__":
    unittest.main()
