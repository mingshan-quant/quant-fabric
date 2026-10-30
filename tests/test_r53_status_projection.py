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
    return {"schema": "qf.r53.status.v2", "as_of": "2026-10-29T14:48:39Z",
            "source_at": "2026-10-29T14:43:14Z", "revision": "synthetic-test",
            "window": "NOT_STARTED", "accepted": 0, "original_acceptance": "UNKNOWN",
            "business_loop": "NOT_VERIFIED", "model": "UNKNOWN", "raw_effort": "UNKNOWN",
            "narrative": {"decision": "UNKNOWN", "research": "UNKNOWN", "export": "UNKNOWN"}, "current_cards": copy.deepcopy(rows),
            "simulation_slots": 1, "simulation_occupant": None, "simulation_source": "UNKNOWN",
            "before_after": copy.deepcopy(rows), "research_capacity": copy.deepcopy(rows),
            "hub_business": copy.deepcopy(rows), "knowledge": copy.deepcopy(rows),
            "first_breakpoint": "UNKNOWN history", "next_action": "read original records",
            "breakpoint_started_at": "2026-10-29T14:10:07Z",
            "capacity": {"results": None, "transports": None, "bytes": None}, "cloud_state": "UNKNOWN",
            "inbox": "five unchanged deliveries", "sources": ["original not obtained"]}


class ProjectionTest(unittest.TestCase):
    def test_cloud_views_use_evidence_state_instead_of_legacy_display_claim(self):
        for state, claim in (("NOT_VERIFIED", "VERIFIED"), ("UNKNOWN", "VERIFIED"),
                             ("VERIFIED", "NOT_VERIFIED")):
            with self.subTest(state=state, claim=claim):
                s = snapshot()
                s["cloud_state"] = claim
                s["cloud_evidence"] = {"state": state, "source": "synthetic environment check"}
                before = copy.deepcopy(s)
                row = "|云切片|" + state + "|synthetic environment check|"
                self.assertIn(row, render_current(s))
                self.assertIn(row, render_report(s))
                self.assertEqual(render_board(s)["cloud_evidence"], s["cloud_evidence"])
                self.assertEqual(s, before)
        # Older v2 inputs remain accepted; an unsupported display claim is not evidence.
        s = snapshot()
        s["cloud_state"] = "VERIFIED"
        row = "|云切片|UNKNOWN|UNKNOWN|"
        self.assertIn(row, render_current(s))
        self.assertIn(row, render_report(s))
        self.assertEqual(render_board(s)["cloud_evidence"], {"state": "UNKNOWN", "source": "UNKNOWN"})

    def test_unresolved_card_survives_refresh_in_all_three_views(self):
        s = snapshot()
        s["current_cards"] = [["SYNTHETIC_UNRESOLVED_FAULT", "RED",
                               "synthetic:no recovery; source=" + s["source_at"]]]
        for as_of in (s["as_of"], "2026-10-30T14:48:39Z"):
            s["as_of"] = as_of
            before = copy.deepcopy(s)
            for view in (render_current(s), render_report(s), json.dumps(render_board(s))):
                self.assertIn("SYNTHETIC_UNRESOLVED_FAULT", view)
                self.assertIn("RED", view)
                self.assertIn(s["source_at"], view)
            self.assertEqual(render_board(s)["current_cards"], s["current_cards"])
            self.assertEqual(render_board(s)["source_at"], "2026-10-29T14:43:14Z")
            self.assertEqual(s, before)
        self.assertIn("陈旧待核；不覆盖未解除故障", render_report(s))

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
        self.assertEqual(render_board(s)["hub_business"][0][1], "3363/4096（82.1%） 告警≥80%")
        self.assertIn("synthetic-test", render_current(s))

    def test_oversize_refuses_instead_of_trimming_breakpoint_or_unknown(self):
        s = snapshot()
        s["inbox"] = "x" * 3000
        with self.assertRaisesRegex(ValueError, "exceeds_3000"):
            render_current(s)
        for detail in ("a" * 64, "a" * 40, "A" * 50, "aB12" * 8, "/Users/synthetic/private", "/opt/private", "/var/lib/private", "/root/private", "PID=123", "received/private.json", "47.239.19.85", "root@host:443"):
            s = snapshot()
            s["inbox"] = detail
            with self.assertRaises(ValueError):
                render_current(s)

    def test_hashes_in_evidence_urls_do_not_leak_into_current_prose(self):
        s = snapshot()
        s["inbox"] = "[原证](https://example.invalid/evidence/" + "AB12" * 16 + ")"
        self.assertIn("[原证]", render_current(s))
        s["inbox"] = "short id " + "aB12" * 7
        self.assertIn("short id", render_current(s))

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
            s["narrative"] = {"decision": "missing two lines"}
            source = root / "input.json"
            source.write_text(json.dumps(s))
            output = root / "out"
            result = subprocess.run([sys.executable, "-m", "tools.r53_status_projection",
                str(source), str(output)], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1])
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("three_narrative_lines_required", result.stderr)
            self.assertFalse(output.exists())

    def test_capacity_alert_overflow_and_stale_source_are_explicit(self):
        s = snapshot()
        s["capacity"]["results"] = 5000
        s["source_at"] = "2026-09-29T00:00:00Z"
        for view in (render_current(s), render_report(s), json.dumps(render_board(s), ensure_ascii=False)):
            self.assertIn("告警", view)
            self.assertIn("陈旧待核", view)
            self.assertIn("占用者UNKNOWN", view)
            self.assertIn("超限", view)
        s["plain_lines"] = ["silently overridden"] * 6
        with self.assertRaisesRegex(ValueError, "three_narrative"):
            validate(s)
    def test_verified_gate_status_changes_only_with_sourced_snapshot(self):
        s = snapshot()
        s["capacity"] = {"results": 10, "transports": 10, "bytes": 1000}
        s["capacity_7d"] = {"state": "VERIFIED", "source": "synthetic adoption proof"}
        s["cloud_evidence"] = {"state": "VERIFIED", "source": "synthetic environment proof"}
        for view in (render_current(s), render_report(s), json.dumps(render_board(s), ensure_ascii=False)):
            self.assertIn("门槛已验", view)
            self.assertNotIn("七天容量未验", view)
        s["capacity_7d"]["source"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "sourced_gate_fact_required"):
            render_current(s)
    def test_large_report_or_board_fails_without_truncation(self):
        s = snapshot();s["before_after"] = [["large", "x" * 50001, "UNKNOWN"]]
        with self.assertRaisesRegex(ValueError, "report_exceeds"):
            render_report(s)
        with self.assertRaisesRegex(ValueError, "board_exceeds"):
            render_board(s)

    def test_full_capacity_never_displays_a_pass_even_with_verified_claim(self):
        for key, cap in (("results", 4096), ("transports", 8192), ("bytes", 8_000_000)):
            s = snapshot()
            s["capacity"] = {"results": 10, "transports": 10, "bytes": 1000}
            s["capacity"][key] = cap
            s["capacity_7d"] = {"state": "VERIFIED", "source": "synthetic contradictory claim"}
            for view in (render_current(s), render_report(s), json.dumps(render_board(s), ensure_ascii=False)):
                self.assertIn("容量已满", view)
                self.assertIn("禁止新上传和生产并发", view)
                self.assertNotIn("门槛已验", view)
            s["capacity"][key] += 1
            self.assertIn("容量超限", render_current(s))

    def test_every_capacity_dimension_alerts_in_short_view(self):
        for key, at_eighty in (("results", 3277), ("transports", 6554), ("bytes", 6_400_000)):
            s = snapshot()
            s["capacity"][key] = at_eighty
            for view in (render_current(s), render_report(s), json.dumps(render_board(s), ensure_ascii=False)):
                self.assertIn("全局计数≥80%告警", view)
                self.assertIn("门槛未通过", view)
            s["capacity"][key] = at_eighty - 1
            self.assertNotIn("全局计数≥80%告警", render_current(s))


if __name__ == "__main__":
    unittest.main()
