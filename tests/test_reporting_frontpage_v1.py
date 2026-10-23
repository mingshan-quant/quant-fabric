"""Pure six-line view of synthetic original daily JSON. No clocks or senders."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor.reporting_intake_v1 import (collect_research_operating_v1,
    frontpage_research_operating_v1, project_research_operating_v1,
    render_research_operating_v1)

START = "2026-10-21T22:00:00Z"
END = "2026-10-22T22:00:00Z"
NOW = "2026-10-22T22:05:00Z"


def seal(view):
    view.pop("projection_sha256", None)
    view["projection_sha256"] = hashlib.sha256(json.dumps(view, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return view


class FrontpageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.view = collect_research_operating_v1(Path(self.tmp.name).resolve(),
            window_start=START, window_end=END, observed_at=NOW)

    def report(self, view=None):
        return {"report_id": "SYNTHETIC-ORIGINAL-DAILY", "research_operating_v1":
                self.view if view is None else view}

    def test_six_labels_and_missing_evidence_never_zero(self):
        result = frontpage_research_operating_v1(self.report())
        self.assertEqual([x.split("：", 1)[0] for x in result["lines"]],
            ["工蜂", "研究", "今日有效产出", "首阻塞", "下一事件与时间", "负责者"])
        self.assertTrue(all(result["metrics"][k] is None for k in (
            "round_completion", "floor_completion", "automatic_new_research_24h",
            "simulated_round_trips", "real_round_trips", "owner_interventions",
            "blocker_dwell_seconds")))
        self.assertIn("本轮交付UNKNOWN/5，一楼UNKNOWN/5", result["lines"][0])
        self.assertIn("有效产出：UNKNOWNB", result["lines"][2])
        self.assertIn("Owner介入UNKNOWN次", result["lines"][5])

    def test_source_is_exact_immutable_json_and_not_new_observation(self):
        before = copy.deepcopy(self.view)
        result = frontpage_research_operating_v1(self.report())
        self.assertEqual(self.view, before)
        self.assertEqual(result["source_projection_sha256"], before["projection_sha256"])
        self.assertEqual(result["observed_at"], NOW)
        self.assertIn(NOW, result["lines"][5])

    def test_modified_or_unhashed_source_rejected(self):
        for key in ("first_blocker", "projection_sha256"):
            changed = copy.deepcopy(self.view)
            changed[key] = "altered"
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "RI_FRONT_SOURCE_HASH"):
                frontpage_research_operating_v1(self.report(changed))

    def test_counts_orders_and_status_floor_cannot_be_promoted(self):
        self.view["counts"].update(research_count=23, effective_bytes=731)
        self.view["simulation"].update(window_order_count=2, round_trips=2, qualification="PASS")
        self.view["live"].update(window_order_count=2, round_trips=2, status="PASS")
        self.view["floor"]["items"] = [
            {"item": i, "name": "test", "passed": True, "receipt": "unqualified-claim"}
            for i in range(1, 6)]
        self.view["status_v1_source"] = {"status": "SOURCE_REPORTED", "floor": [True]*5}
        result = frontpage_research_operating_v1(self.report(seal(self.view)))
        self.assertIn("731B（签收摘要", result["lines"][2])
        self.assertIn("24h自动新研究UNKNOWN", result["lines"][1])
        self.assertIsNone(result["metrics"]["floor_completion"])
        self.assertIsNone(result["metrics"]["simulated_round_trips"])
        self.assertIsNone(result["metrics"]["real_round_trips"])

    def test_transition_duration_is_only_observed_and_not_fault_onset(self):
        activity = self.view["research_activity"]
        activity["transition_started_at"] = "2026-10-22T22:03:00Z"
        result = frontpage_research_operating_v1(self.report(seal(self.view)))
        self.assertEqual(result["metrics"]["blocker_observed_dwell_seconds"], 120)
        self.assertIsNone(result["metrics"]["blocker_dwell_seconds"])
        self.assertIn("停留UNKNOWN秒；状态已观测120秒", result["lines"][3])

    def test_other_blocker_transition_cannot_prove_dwell(self):
        self.view["first_blocker"] = "DIFFERENT-BLOCKER"
        result = frontpage_research_operating_v1(self.report(seal(self.view)))
        self.assertIsNone(result["metrics"]["blocker_observed_dwell_seconds"])

    def test_future_observation_transition_and_window_rejected(self):
        cases = (
            ("transition", "2026-10-22T22:06:00Z"),
            ("window", "2026-10-23T22:00:00Z"),
        )
        for kind, value in cases:
            changed = copy.deepcopy(self.view)
            if kind == "transition":
                changed["research_activity"]["transition_started_at"] = value
            else:
                changed["window"]["end"] = value
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                frontpage_research_operating_v1(self.report(seal(changed)))

    def test_retry_time_only_for_valid_wait(self):
        self.view["research_activity"].update(retry_at="2026-10-22T22:15:00Z",
            waiting_valid=True, state="pending")
        self.assertIn("时间UNKNOWN", frontpage_research_operating_v1(
            self.report(seal(self.view)))["lines"][4])
        self.view["research_activity"]["state"] = "waiting"
        self.assertIn("时间2026-10-22T22:15:00Z", frontpage_research_operating_v1(
            self.report(seal(self.view)))["lines"][4])

    def test_counters_do_not_accept_bool_or_negative(self):
        for value in (True, -1):
            changed = copy.deepcopy(self.view)
            changed["counts"]["effective_bytes"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                frontpage_research_operating_v1(self.report(seal(changed)))

    def test_newlines_controls_and_oversized_text_stay_six_bounded_lines(self):
        self.view["first_blocker"] = "x\n\r\x00\u2028" * 1000
        result = frontpage_research_operating_v1(self.report(seal(self.view)))
        text = "\n".join(result["lines"]) + "\n"
        self.assertEqual(len(text.splitlines()), 6)
        self.assertNotIn("\x00", text)
        self.assertLessEqual(len(text.encode()), 8192)

    def test_original_renderer_opt_in_and_same_source_footer(self):
        default = render_research_operating_v1(self.report(), test_draft=True)
        self.assertTrue(default.startswith("尚无已验策略包闭环"))
        adopted = render_research_operating_v1(self.report(), test_draft=True, frontpage=True)
        self.assertTrue(adopted.startswith("工蜂："))
        for line in frontpage_research_operating_v1(self.report())["lines"]:
            self.assertIn(line, adopted)
        self.assertIn(self.view["projection_sha256"], adopted)

    def test_same_sealed_unknown_cutoff_remains_unknown(self):
        revised = project_research_operating_v1(self.view, as_of=END)
        result = frontpage_research_operating_v1(self.report(revised))
        self.assertEqual(result["window_knowledge_cutoff"], END)
        self.assertIn("UNKNOWNB", result["lines"][2])


if __name__ == "__main__":
    unittest.main()
