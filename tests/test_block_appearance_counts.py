"""Exercise the native block writer, replacing the market-data evaluation only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_research_block as R


def grid_output(verdict, rows, *, p=None):
    return dict(schema=R.TOOL_SCHEMA["xs_grid"],
                families=[dict(rows=rows, status="SCREENED", verdict=verdict, p=p, p_exact=p is not None)],
                counts=dict(coordinates=len(rows), batch_window_clusters=0), net_new_ids=[])


def grid_row(kind, status, net, identity):
    return dict(kind=kind, status=status, net_usdt=net, question_id=f"{identity:064x}")


def replay(state):
    spec = dict(generator="xs_grid", window=["2025-01-01T00:00:00Z", "2025-04-01T00:00:00Z"],
                pool=["A", "B"], fee_bps=5, capital=600, min_n=2, warmup_hours=24,
                draws=dict(draws=9, confirm=199), schemas=dict(tool=R.TOOL_SCHEMA["xs_grid"]))
    block = dict(block_id=R._sha(spec), spec=spec)
    (state / "receipts").mkdir(parents=True)
    wait = grid_output("UNKNOWN", [grid_row("mom", "INCOMPLETE", None, 1)])
    first = grid_output("BEATS", [grid_row("mom", "COMPLETE", -1, 1)], p=0.01)
    last = grid_output("NOT", [grid_row("mom", "COMPLETE", 1, 1),
                               grid_row("carry", "NO_REBALANCE", 0, 2)], p=0.8)
    lines = []
    with patch.object(R, "inputs_of", side_effect=[("a"*64, None, {}), ("b"*64, None, {}), ("b"*64, None, {})]), \
         patch.object(R.B, "batch", side_effect=[wait, first, RuntimeError("confirm stopped"), first, last]):
        for _ in range(3):
            attempt = R.run_block(state, spec, {}, {})
            line, _ = R.commit(state, block, attempt, 1.0, lines, cpu_seconds=0.5)
            lines.append(line)
    return lines


class TestAppearanceCounts(unittest.TestCase):
    def test_native_retry_preserves_stage_counts_beyond_receipt_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            lines = replay(state)
            self.assertEqual(lines, R.read_jsonl(state / "blocks.jsonl"))
            self.assertEqual([x["status"] for x in lines], ["WAIT", "ERROR", "DONE"])
            wait, error, done = [x["coordinate_appearances"] for x in lines]
            self.assertEqual(wait["by_family"], {"mom": {"INCOMPLETE": 1}})
            self.assertEqual(wait["unscored_by_family"], {"mom": 1})
            self.assertNotIn("first_stage_coverage", wait)
            self.assertEqual(error["coverage"], "UNKNOWN")
            self.assertEqual(error["by_family"], {})
            self.assertEqual(error["first_stage_coverage"], "COMPLETE")
            self.assertEqual(done["by_family"], {"mom": {"COMPLETE": 1}, "carry": {"NO_REBALANCE": 1}})
            self.assertEqual(done["scored_negative_by_family"], {})
            for row in lines[1:]:
                self.assertEqual(row["first_stage_coordinate_appearances"]["scored_negative_by_family"], {"mom": 1})
            latest, = list((state / "receipts").iterdir())
            self.assertEqual(R.P.digest(latest.read_bytes()), lines[-1]["receipt_sha256"])
            self.assertNotIn(lines[-1]["receipt_sha256"], [x["receipt_sha256"] for x in lines[:2]])
            self.assertEqual(json.loads(latest.read_bytes())["first_stage"],
                             dict(draws=9, seed=R.SEED, verdict="BEATS", p=0.01))
            self.assertEqual(R.current_handoff(state)["m"], 1)

    def test_templates_and_grammar_count_each_emitted_row_in_its_own_economic_family(self):
        row = dict(family="volatility", status="COMPLETE", net_usdt=-4, redundancy="REDUNDANT")
        out = dict(schema=R.TOOL_SCHEMA["alpha"], counts=dict(coordinates=3),
                   rows=[row, row, dict(family="funding", status="INCOMPLETE", net_usdt=None)])
        summary = R.coordinate_appearances(out)
        self.assertEqual(summary["coverage"], "COMPLETE")
        self.assertEqual(summary["by_family"], {"volatility": {"COMPLETE": 2}, "funding": {"INCOMPLETE": 1}})
        self.assertEqual(summary["scored_negative_by_family"], {"volatility": 2})
        self.assertEqual(summary["redundant_by_family"], {"volatility": 2})
        self.assertEqual(summary["unscored_by_family"], {"funding": 1})

    def test_unknown_partial_and_proven_empty(self):
        for raw in (dict(status="ERROR"), dict(schema=R.TOOL_SCHEMA["alpha"], counts=dict(coordinates=0)),
                    dict(schema=R.TOOL_SCHEMA["xs_grid"], families=[dict(status="WAIT")])):
            self.assertEqual(R.coordinate_appearances(raw)["coverage"], "UNKNOWN")
        self.assertEqual(R.coordinate_appearances(grid_output("UNKNOWN", []))["coverage"], "COMPLETE")
        partial = grid_output("UNKNOWN", [grid_row("mom", "INCOMPLETE", None, 1)])
        partial["counts"]["coordinates"] = 3
        partial["families"].append({})
        self.assertEqual(R.coordinate_appearances(partial)["coverage"], "PARTIAL")
        self.assertEqual(R.coordinate_appearances(partial)["by_family"], {"mom": {"INCOMPLETE": 1}})


if __name__ == "__main__":
    unittest.main()
