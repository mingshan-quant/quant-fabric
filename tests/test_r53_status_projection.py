"""Projection gates preserve missing evidence and reject unsafe short views."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.r53_status_projection import render_board, render_current, render_report, render_start, validate


def snapshot():
    rows = [["measured", "UNKNOWN", "not observed"]]
    return {"schema": "qf.r53.status.v1", "as_of": "2026-10-29T14:48:39Z",
            "source_at": "2026-10-29T14:43:14Z", "revision": "synthetic-test",
            "window": "NOT_STARTED", "accepted": 0, "original_acceptance": "UNKNOWN",
            "business_loop": "NOT_VERIFIED", "model": "UNKNOWN", "raw_effort": "UNKNOWN",
            "plain_lines": ["UNKNOWN"] * 6, "current_cards": copy.deepcopy(rows),
            "before_after": copy.deepcopy(rows), "research_capacity": copy.deepcopy(rows),
            "hub_business": copy.deepcopy(rows), "knowledge": copy.deepcopy(rows),
            "first_breakpoint": "UNKNOWN history", "next_action": "read original records",
            "capacity": {"results": None, "transports": None, "bytes": None}, "cloud_state": "UNKNOWN",
            "inbox": "five unchanged deliveries", "sources": ["original not obtained"]}


class ProjectionTest(unittest.TestCase):
    def test_same_snapshot_keeps_unknown_and_original_source_time(self):
        s = snapshot()
        board = render_board(s)
        self.assertEqual(board["source_at"], s["source_at"])
        self.assertEqual(board["revision"], s["revision"])
        self.assertIn("UNKNOWN", render_current(s))
        self.assertIn(s["source_at"], render_report(s))
        self.assertEqual(s, snapshot())
        self.assertLessEqual(len(render_start().encode()), 2000)
        s["accepted"] = 1
        s["capacity"]["results"] = 3363
        self.assertIn("迁移交付1/5", render_current(s))
        self.assertIn("3363/4096", render_current(s))
        self.assertIn("3363/4096", render_report(s))
        self.assertEqual(render_board(s)["hub_business"][0][1], "3363/4096（82.1%）")

    def test_oversize_refuses_instead_of_trimming_breakpoint_or_unknown(self):
        s = snapshot()
        s["inbox"] = "x" * 3000
        with self.assertRaisesRegex(ValueError, "exceeds_3000"):
            render_current(s)
        for detail in ("a" * 64, "/Users/synthetic/private", "/opt/private", "PID=123"):
            s = snapshot()
            s["inbox"] = detail
            with self.assertRaises(ValueError):
                render_current(s)

    def test_impossible_time_or_acceptance_refused(self):
        s = snapshot()
        s["source_at"] = "2026-10-30T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "source_time_after"):
            validate(s)
        for bad in (True, -1, 6):
            s = snapshot()
            s["accepted"] = bad
            with self.assertRaises(ValueError):
                validate(s)

    def test_no_partial_publication_candidates_on_invalid_projection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = snapshot()
            s["plain_lines"] = ["missing five lines"]
            source = root / "input.json"
            source.write_text(json.dumps(s))
            output = root / "out"
            result = subprocess.run([sys.executable, "-m", "tools.r53_status_projection",
                str(source), str(output)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
