import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "candidate"))
import research_program_controller as c
from cashflow_fixture import cash, cashflow_params, cashflow_structured


def fixture():
    trials = []
    for tid in ("carry", "baseline", "trend", "holding"):
        trial = {"trial_id": tid, "experiment_kind": "BASELINE" if tid == "baseline" else "MECHANISM_IMPROVEMENT",
                 "research_identity": {"mechanism": "carry", "information_source": "funding",
                                       "intervention": tid, "window": "20260401-20260701", "cost_model": "cost-v1"},
                 "parent_lineage": "carry-family", "fresh_reason": "holding cashflow decomposition",
                 "independent_mechanism_increment": False,
                 "depends_on": [] if tid == "carry" else ["carry"] if tid == "baseline" else ["carry", "baseline"]}
        if tid in {"trend", "holding"}:
            trial["when"] = {"trial_id": "carry", "class": "PRICE_RISK_DOMINATES" if tid == "trend" else "COST_OR_CARRY_DOMINATES"}
        trials.append(trial)
    return {"schema_version": c.SCHEMA, "program_id": "test", "owner_contract": "test-contract",
            "expires_at": "2026-09-12T00:00:00Z", "research_only": True, "no_real_funds": True,
            "no_automatic_promotion": True, "sample_class": "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS",
            "budget": {"max_executions": 3, "max_task_seconds": 1800}, "review_consumer": "test-consumer",
            "trials": trials}


def task(program, tid, status="completed"):
    return {"task_id": tid, "status": status, "params": {**cashflow_params(), "research_program_id": "test",
            "research_program_trial_id": tid, "research_program_sha256": c.digest(program)}}


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.p = fixture()
        self.now = datetime(2026, 9, 9, tzinfo=timezone.utc)

    def select(self, tasks=(), outcomes=None):
        return c.select_trial(self.p, tasks, outcomes or {}, self.now)

    def test_first_trial_ready(self):
        self.assertEqual(self.select()["trial"]["trial_id"], "carry")

    def test_claimed_wait_not_duplicate(self):
        self.assertEqual(self.select([task(self.p, "carry", "claimed")])["status"], "WAIT_IN_FLIGHT")

    def test_terminal_without_evidence_does_not_advance(self):
        self.assertEqual(self.select([task(self.p, "carry")])["status"], "WAIT_RESULT_CUSTODY_OR_REPAIR")

    def test_baseline_after_first_custodied_result(self):
        result = self.select([task(self.p, "carry")], {"carry": cash()})
        self.assertEqual(result["trial"]["trial_id"], "baseline")

    def test_precommitted_branch_price_risk(self):
        result = self.select([task(self.p, "carry"), task(self.p, "baseline")], {"carry": cash(), "baseline": cash()})
        self.assertEqual(result["trial"]["trial_id"], "trend")

    def test_precommitted_branch_carry_cost(self):
        result = self.select([task(self.p, "carry"), task(self.p, "baseline")], {"carry": cash(price=0), "baseline": cash()})
        self.assertEqual(result["trial"]["trial_id"], "holding")

    def test_budget_consumed_and_terminal_does_not_reopen(self):
        tasks = [task(self.p, tid) for tid in ("carry", "baseline", "trend")]
        self.assertEqual(self.select(tasks, {tid: cash() for tid in ("carry", "baseline", "trend")})["status"], "BUDGET_COMPLETE")

    def test_budget_does_not_fake_final_result_custody(self):
        tasks = [task(self.p, tid) for tid in ("carry", "baseline", "trend")]
        self.assertEqual(self.select(tasks, {tid: cash() for tid in ("carry", "baseline")})["status"], "WAIT_RESULT_CUSTODY_OR_REPAIR")

    def test_duplicate_lifecycle_rows_do_not_consume_extra_budget(self):
        rows = [task(self.p, "carry", status) for status in ("pending", "claimed", "completed")]
        self.assertEqual(self.select(rows, {"carry": cash()})["trial"]["trial_id"], "baseline")

    def test_restart_replay_stable(self):
        rows = [task(self.p, "carry")]
        first = self.select(rows, {"carry": cash()})
        second = c.select_trial(json.loads(json.dumps(self.p)), json.loads(json.dumps(rows)), {"carry": cash()}, self.now)
        self.assertEqual(first, second)

    def test_mutation_of_program_after_execution_rejected(self):
        row = task(self.p, "carry")
        self.p["trials"][0]["fresh_reason"] = "changed after outcome"
        with self.assertRaisesRegex(ValueError, "mutation_after_execution"):
            self.select([row], {"carry": cash()})

    def test_semantic_duplicate_across_programs(self):
        row = {"task_id": "other", "status": "completed", "params": {
            "research_semantic_sha256": c.digest(self.p["trials"][0]["research_identity"])}}
        self.assertEqual(self.select([row])["status"], "OBSERVED_IDENTITY_REQUIRES_SUCCESSOR")

    def test_expired_authority(self):
        self.p["expires_at"] = "2026-09-08T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "expired"):
            self.select()

    def test_no_implicit_timezone(self):
        self.p["expires_at"] = "2026-09-12T00:00:00"
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.select()

    def test_no_independence_self_promotion(self):
        self.p["trials"][0]["independent_mechanism_increment"] = True
        with self.assertRaisesRegex(ValueError, "independence"):
            self.select()

    def test_no_protected_oos_relabeling(self):
        self.p["sample_class"] = "SEALED_OOS"
        with self.assertRaises(ValueError):
            self.select()

    def test_missing_parent_cannot_silent_reopen(self):
        self.p["trials"][0].pop("parent_lineage")
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.select()

    def test_future_dependency_rejected(self):
        self.p["trials"][0]["depends_on"] = ["baseline"]
        with self.assertRaisesRegex(ValueError, "earlier"):
            self.select()

    def test_cashflow_finite_and_positive_cost(self):
        for key, value in (("price_pnl", "NaN"), ("price_pnl", "Infinity"), ("fees", "-1")):
            report = cash()
            report["totals"][key] = value
            report["canonical_sha256"] = c.digest({k: v for k, v in report.items() if k != "canonical_sha256"})
            with self.assertRaises(ValueError):
                c.branch_class(report)

    def test_raw_summary_not_cashflow(self):
        self.assertIsNone(c.evidence_outcome({"status_ok": True, "profit_total_abs": 10}, cashflow_params()))

    def test_failure_outer_status_cannot_advance(self):
        self.assertIsNone(c.evidence_outcome({"status_ok": False,
            "structured_backtest_result": cashflow_structured()}, cashflow_params()))

    def test_complete_report_hash_is_recomputed(self):
        structured = cashflow_structured()
        report = structured["trade_cashflow_evidence"]
        wrapper = {"status_ok": True, "structured_backtest_result": structured}
        self.assertEqual(c.evidence_outcome(wrapper, cashflow_params()), report)
        report["totals"]["price_pnl"] = 999
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            c.evidence_outcome(wrapper, cashflow_params())

    def test_incomplete_report_never_advances(self):
        structured = cashflow_structured()
        structured["trade_cashflow_evidence"]["complete"] = False
        self.assertIsNone(c.evidence_outcome({"status_ok": True,
            "structured_backtest_result": structured}, cashflow_params()))

    def test_complete_report_without_development_scope_never_advances(self):
        wrapper = {"status_ok": True, "structured_backtest_result": cashflow_structured()}
        self.assertIsNone(c.evidence_outcome(wrapper))

    def test_native_report_totals_and_trade_count_required(self):
        for key in ("total_trades", "profit_total_abs"):
            structured = cashflow_structured()
            del structured[key]
            self.assertIsNone(c.evidence_outcome({"status_ok": True,
                "structured_backtest_result": structured}, cashflow_params()))

    def test_zero_trade_is_not_cost_dominance(self):
        report = cash(count=0)
        result = self.select([task(self.p, "carry"), task(self.p, "baseline")], {"carry": report, "baseline": cash()})
        self.assertEqual(result["status"], "WAIT_ZERO_SIGNAL_REVIEW")

    def test_atomic_batch_cannot_admit_two_program_trials(self):
        with self.assertRaisesRegex(ValueError, "one_program_trial"):
            with c.admission_guard([task(self.p, "carry"), task(self.p, "baseline")]):
                self.fail("unreachable")

    def test_regular_task_does_not_create_program_lock(self):
        with tempfile.TemporaryDirectory() as td:
            with c.admission_guard([{"task_id": "ordinary"}], Path(td)):
                self.assertEqual(list(Path(td).iterdir()), [])

    def test_path_escape_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            root.mkdir()
            outside = Path(td) / "outside"
            outside.write_text("x")
            (root / "link").symlink_to(outside)
            with self.assertRaises(ValueError):
                c.resolve("link", root)


if __name__ == "__main__":
    unittest.main()
