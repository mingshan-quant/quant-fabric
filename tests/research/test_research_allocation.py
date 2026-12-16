"""Allocation evidence counterexamples and the real candidate CLI consumer."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/producer"))
from research_allocation import rank_pool
from tests.research.test_research_generator import G, catalogue


def pool():
    return {"schema": "research_allocation_pool/v1", "as_of": "2026-11-27T10:00:00Z",
            "criterion_id": "same-frozen-comparison", "work_unit": "frozen-opportunity-block",
            "policy": "cost_thompson", "seed": 17, "observations": [],
            "arms": [{"arm_id": name, "cpu_seconds_per_unit": cost,
                      "cost_evidence_ref": "fixture-complete-cpu-" + name,
                      "source_refs": ["fixture-paper-" + name],
                      "spec": G.example_spec(), "universe": catalogue()}
                     for name, cost in [("A", 20), ("B", 1)]]}


def observation(unit="u1", arm="A", **updates):
    return dict({"unit_id": unit, "arm_id": arm, "criterion_id": "same-frozen-comparison",
                 "state": "COMPLETE", "survived": True, "opportunity_count": 10,
                 "completed_at": "2026-11-27T09:00:00Z", "evidence_ref": "fixture-result-" + unit}, **updates)


def ranked(value, arm="A"):
    return next(row for row in rank_pool(value)["rankings"] if row["arm_id"] == arm)


class AllocationEvidenceTests(unittest.TestCase):
    def test_pending_missing_infrastructure_and_zero_opportunities_are_not_failures(self):
        value = pool()
        value["observations"] = [observation("yes"), observation("no", survived=False)]
        value["observations"] += [observation(state, state=state, survived=False)
                                  for state in ("PENDING", "MISSING", "INFRA_FAILED", "NO_OPPORTUNITY")]
        value["observations"].append(observation("zero", survived=False, opportunity_count=0))
        actual = ranked(value)
        self.assertEqual((actual["successes"], actual["failures"]), (1, 1))
        self.assertEqual(actual["excluded_observations"]["NO_OPPORTUNITY"], 2)
        self.assertEqual(sum(actual["excluded_observations"].values()), 5)

    def test_delayed_missing_evidence_and_time_labels_do_not_become_failures(self):
        value = pool()
        value["observations"] = [observation("future", completed_at="2026-11-28T10:00:00Z"),
                                 observation("time", completed_at=None),
                                 observation("evidence", evidence_ref=None),
                                 observation("opportunities", opportunity_count=None)]
        self.assertEqual(ranked(value)["mature_observations"], 0)
        self.assertEqual(sum(ranked(value)["excluded_observations"].values()), 4)
        value["as_of"] = "2026-11-29T10:00:00Z"
        self.assertEqual(ranked(value)["successes"], 1)

    def test_duplicate_units_do_not_count_again_and_conflicts_are_refused(self):
        value = pool()
        row = observation()
        value["observations"] = [row, deepcopy(row)]
        self.assertEqual(ranked(value)["successes"], 1)
        self.assertEqual(rank_pool(value)["duplicate_observations_ignored"], 1)
        value["observations"][1]["arm_id"] = "B"
        with self.assertRaisesRegex(ValueError, "cross-arm"):
            rank_pool(value)

    def test_mixed_criteria_and_fractional_rewards_are_refused(self):
        value = pool()
        value["observations"] = [observation(criterion_id="easier-gate")]
        with self.assertRaisesRegex(ValueError, "criterion_id"):
            rank_pool(value)
        value["observations"] = [observation(survived=0.9)]
        with self.assertRaisesRegex(ValueError, "boolean"):
            rank_pool(value)

    def test_missing_cost_is_explicit_and_does_not_block_another_measured_arm(self):
        value = pool()
        value["arms"][0]["cpu_seconds_per_unit"] = None
        report = rank_pool(value)
        self.assertEqual([row["arm_id"] for row in report["rankings"]], ["B"])
        self.assertEqual(report["blocked_arms"][0]["reason"], "COMPLETE_UNIT_CPU_COST_UNKNOWN")
        value["arms"][1]["cost_evidence_ref"] = None
        self.assertEqual(rank_pool(value)["status"], "WAIT_EVIDENCE")
        self.assertEqual(rank_pool(value)["rankings"], [])

    def test_explicit_pilot_can_explore_unknown_cost_without_fabricating_it(self):
        value = pool()
        value.update(policy="pilot", pilot_budget={"max_candidates": 2, "max_scanned": 5})
        value["arms"][0]["cpu_seconds_per_unit"] = None
        value["observations"] = [observation(arm="B")]
        report = rank_pool(value)
        self.assertEqual([row["arm_id"] for row in report["rankings"]], ["A"])
        selected = report["rankings"][0]
        self.assertIsNone(selected["cpu_seconds_per_unit"])
        self.assertIsNone(selected["sampled_survival_probability"])
        self.assertEqual(selected["cpu_cost_status"], "UNKNOWN")
        self.assertEqual(report["metric"], "bounded_pilot_page_choice_cpu_share_unknown")
        value["pilot_budget"]["max_candidates"] = 0
        with self.assertRaisesRegex(ValueError, "positive"):
            rank_pool(value)

    def test_source_labels_do_not_double_update_or_change_sampling(self):
        value = pool()
        value["observations"] = [observation()]
        before = ranked(value)
        value["arms"][0]["source_refs"] += ["same-result-another-url", "same-result-another-url"]
        after = ranked(value)
        for key in ("score", "sampled_survival_probability", "successes", "failures"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(rank_pool(value)["source_posterior"],
                         "NOT_ESTIMATED_SOURCE_LABELS_ARE_PROVENANCE")

    def test_frozen_replay_is_immutable_and_arm_order_independent(self):
        value = pool()
        before = deepcopy(value)
        report = rank_pool(value)
        self.assertEqual(rank_pool(value), report)
        self.assertEqual(value, before)
        value["arms"].reverse()
        self.assertEqual(rank_pool(value)["rankings"], report["rankings"])

    def test_cost_comparator_uses_the_same_beta_draw(self):
        value = pool()
        cost_rows = {row["arm_id"]: row for row in rank_pool(value)["rankings"]}
        value["policy"] = "raw_thompson"
        raw_rows = {row["arm_id"]: row for row in rank_pool(value)["rankings"]}
        for arm_id, cost in [("A", 20), ("B", 1)]:
            self.assertEqual(cost_rows[arm_id]["sampled_survival_probability"],
                             raw_rows[arm_id]["sampled_survival_probability"])
            self.assertAlmostEqual(cost_rows[arm_id]["score"] * cost, raw_rows[arm_id]["score"])

    def test_equal_cpu_uses_expected_cpu_not_equal_task_count(self):
        value = pool()
        value["policy"] = "equal_cpu"
        draws = {"A": 0, "B": 0}
        for seed in range(2000):
            value["seed"] = seed
            draws[rank_pool(value)["rankings"][0]["arm_id"]] += 1
        expected_cpu_a = draws["A"] * 20
        expected_cpu_b = draws["B"]
        self.assertLess(abs(expected_cpu_a - expected_cpu_b) / 2000, 0.25)
        self.assertGreater(draws["B"], 15 * draws["A"])


class AllocationConsumerTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "tools/generate_research_candidates.py"),
                               *map(str, args)], capture_output=True, text=True, timeout=15)

    def run_pool(self, directory, value, *args):
        path = Path(directory) / "pool.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return self.cli("--allocation-pool", path, *args)

    def test_module_and_script_entry_points_emit_identical_outputs(self):
        module = subprocess.run([sys.executable, "-B", "-m", "tools.generate_research_candidates",
                                 "--example-spec"], cwd=ROOT, capture_output=True, text=True, timeout=15)
        script = self.cli("--example-spec")
        self.assertEqual(module.returncode, 0, module.stderr)
        self.assertEqual(module.stdout, script.stdout)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pool.json"
            path.write_text(json.dumps(pool()))
            module = subprocess.run([sys.executable, "-B", "-m", "tools.generate_research_candidates",
                                     "--allocation-pool", str(path), "--limit", "2"],
                                    cwd=ROOT, capture_output=True, text=True, timeout=15)
            script = self.cli("--allocation-pool", path, "--limit", 2)
            self.assertEqual(module.returncode, 0, module.stderr)
            self.assertEqual(module.stdout, script.stdout)

    def test_cli_emits_the_exact_existing_manifest_plus_selection_receipt(self):
        value = pool()
        value["arms"] = [value["arms"][0]]
        expected = G.generate_page(value["arms"][0]["spec"], catalogue(), [], limit=2)
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value, "--limit", 2)
            self.assertEqual(result.returncode, 0, result.stderr)
            actual = json.loads(result.stdout)
            receipt = actual.pop("allocation")
            self.assertEqual(receipt["selected_arm_id"], "A")
            self.assertEqual(actual, expected)
            value["arms"][0]["cursor"] = actual
            second = self.run_pool(directory, value, "--limit", 2)
            self.assertEqual(second.returncode, 0, second.stderr)
            ids = {row["trial_id"] for row in actual["candidates"]}
            self.assertTrue(ids.isdisjoint(row["trial_id"] for row in json.loads(second.stdout)["candidates"]))

    def test_waiting_and_exhausted_first_arms_do_not_block_ready_arm(self):
        value = pool()
        value["arms"][0]["cpu_seconds_per_unit"] = 0.000001
        value["arms"][0]["universe"]["coverage"] = "incomplete"
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["selected_arm_id"], "B")
            self.assertEqual(receipt["skipped_pages"][0]["reason"], "DATA_PENDING")
            value["arms"][0]["cursor"] = {"next_cursor": None}
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["allocation"]["skipped_pages"][0]["reason"], "SPACE_EXHAUSTED")

    def test_invalid_first_arm_is_reported_without_blocking_valid_next_arm(self):
        value = pool()
        value["arms"][0]["cpu_seconds_per_unit"] = 0.000001
        value["arms"][0]["spec"]["grammar_version"] = "unsupported-fixture"
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["selected_arm_id"], "B")
            self.assertEqual(receipt["skipped_pages"][0]["reason"], "ARM_INPUT_ERROR")
            self.assertIn("unsupported", receipt["skipped_pages"][0]["detail"])

    def test_pilot_scan_budget_bounds_whole_pool_and_labels_unattempted(self):
        value = pool()
        value.update(policy="pilot", pilot_budget={"max_candidates": 1, "max_scanned": 1})
        for arm in value["arms"]:
            arm["universe"]["coverage"] = "incomplete"
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["scan_budget"], {"limit": 1, "scanned": 1, "remaining": 0})
            self.assertEqual(len(receipt["skipped_pages"]), 1)
            self.assertEqual(receipt["skipped_pages"][0]["reason"], "DATA_PENDING")
            self.assertEqual(len(receipt["unattempted_arms"]), 1)
            self.assertEqual(receipt["unattempted_arms"][0]["reason"], "SCAN_BUDGET_EXHAUSTED")
            value["pilot_budget"]["max_scanned"] = 2
            result = self.run_pool(directory, value)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["scan_budget"]["scanned"], 2)
            self.assertEqual(len(receipt["skipped_pages"]), 2)
            self.assertEqual(receipt["unattempted_arms"], [])

    def test_normal_policy_scan_budget_also_spans_fallback_pages(self):
        value = pool()
        value["arms"][0]["cpu_seconds_per_unit"] = 0.000001
        value["arms"][0]["universe"]["coverage"] = "incomplete"
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value, "--limit", 1, "--scan-limit", 1)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["scan_budget"]["scanned"], 1)
            self.assertEqual(receipt["status"], "NO_CONSUMABLE_PAGE")
            self.assertEqual(receipt["unattempted_arms"], [{"arm_id": "B", "reason": "SCAN_BUDGET_EXHAUSTED"}])
            result = self.run_pool(directory, value, "--limit", 1, "--scan-limit", 2)
            receipt = json.loads(result.stdout)["allocation"]
            self.assertEqual(receipt["selected_arm_id"], "B")
            self.assertEqual(receipt["scan_budget"]["scanned"], 2)

    def test_one_scan_budget_carries_unattempted_arm_without_advancing_waiting_cursor(self):
        value = pool()
        value["arms"][0]["cpu_seconds_per_unit"] = 0.000001
        value["arms"][0]["universe"]["coverage"] = "incomplete"
        before = deepcopy(value)
        with tempfile.TemporaryDirectory() as directory:
            previous = Path(directory) / "waiting.json"
            first = self.run_pool(directory, value, "--limit", 1, "--scan-limit", 1, "--output", previous)
            self.assertEqual(first.returncode, 0, first.stderr)
            receipt = json.loads(previous.read_text())["allocation"]
            self.assertIsNone(receipt["selected_arm_id"])
            self.assertEqual(receipt["diagnostic_arm_id"], "A")
            self.assertEqual(receipt["unattempted_arms"], [{"arm_id": "B", "reason": "SCAN_BUDGET_EXHAUSTED"}])
            original = previous.read_bytes()
            second = self.run_pool(directory, value, "--limit", 1, "--scan-limit", 1, "--allocation-previous", previous)
            self.assertEqual(second.returncode, 0, second.stderr)
            page = json.loads(second.stdout)
            self.assertEqual(page["allocation"]["selected_arm_id"], "B")
            self.assertEqual(page["allocation"]["scan_budget"]["scanned"], 1)
            self.assertEqual(page["allocation"]["attempt_order"], ["B", "A"])
            self.assertEqual(previous.read_bytes(), original)
            self.assertEqual(value, before)
            # A may become ready; this is not a permanent exclusion.
            value["arms"][0]["universe"]["coverage"] = "complete"
            next_manifest = Path(directory) / "ready-b.json"
            next_manifest.write_text(second.stdout)
            third = self.run_pool(directory, value, "--limit", 1, "--scan-limit", 1, "--allocation-previous", next_manifest)
            self.assertEqual(third.returncode, 0, third.stderr)
            self.assertEqual(json.loads(third.stdout)["allocation"]["selected_arm_id"], "A")
            self.assertEqual(json.loads(third.stdout)["candidates"][0]["status"], "PROPOSED")

    def test_unknown_cost_cannot_emit_a_fake_selected_manifest(self):
        value = pool()
        for arm in value["arms"]:
            arm["cpu_seconds_per_unit"] = None
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("COMPLETE_UNIT_CPU_COST_UNKNOWN", result.stderr)

    def test_unknown_cost_pilot_is_consumed_with_frozen_page_bounds(self):
        value = pool()
        value["arms"] = [value["arms"][0]]
        value["arms"][0]["cpu_seconds_per_unit"] = None
        value.update(policy="pilot", pilot_budget={"max_candidates": 1, "max_scanned": 2})
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value, "--limit", 100, "--scan-limit", 1000)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = json.loads(result.stdout)
            self.assertEqual(len(page["candidates"]), 1)
            self.assertIsNotNone(page["next_cursor"])
            self.assertEqual(page["allocation"]["rankings"][0]["cpu_cost_status"], "UNKNOWN")
            expected = G.generate_page(value["arms"][0]["spec"], catalogue(), [], limit=1, scan_limit=2)
            page.pop("allocation")
            self.assertEqual(page, expected)

    def test_all_waiting_remains_a_normal_explicit_pending_manifest(self):
        value = pool()
        value["arms"] = [value["arms"][0]]
        value["arms"][0]["universe"]["coverage"] = "incomplete"
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_pool(directory, value)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = json.loads(result.stdout)
            self.assertEqual(page["allocation"]["status"], "NO_CONSUMABLE_PAGE")
            self.assertTrue(all(row["status"] == "DATA_PENDING" for row in page["candidates"]))

    def test_history_remains_readonly_and_empty_bounded_scan_keeps_next_cursor(self):
        value = pool()
        value["arms"] = [value["arms"][0]]
        arm = value["arms"][0]
        first = G.generate_page(arm["spec"], arm["universe"], [], limit=1, scan_limit=1)
        trial_id = first["candidates"][0]["trial_id"]
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history.jsonl"
            history.write_text(json.dumps({"trial_id": trial_id, "status": "FAILED"}) + "\n")
            before = history.read_bytes()
            result = self.run_pool(directory, value, "--history", history, "--scan-limit", 1)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = json.loads(result.stdout)
            self.assertEqual(page["candidates"], [])
            self.assertIsNotNone(page["next_cursor"])
            self.assertEqual(page["allocation"]["status"], "NO_CONSUMABLE_PAGE")
            self.assertEqual(history.read_bytes(), before)

    def test_pool_is_immutable_and_conflicting_cli_paths_are_refused(self):
        value = pool()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pool.json"
            path.write_text(json.dumps(value))
            before = path.read_bytes()
            result = self.cli("--allocation-pool", path, "--output", path)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(path.read_bytes(), before)
            result = self.cli("--allocation-pool", path, "--spec", path)
            self.assertEqual(result.returncode, 2)
            self.assertIn("cannot be combined", result.stderr)


if __name__ == "__main__":
    unittest.main()
