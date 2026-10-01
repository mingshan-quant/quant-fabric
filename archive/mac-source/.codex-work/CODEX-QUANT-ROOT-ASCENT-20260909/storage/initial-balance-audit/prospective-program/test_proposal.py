"""Synthetic falsifiers using pinned controller functions and actual baseline source.

No full controller import, runtime/ledger query, real outcome, or strategy edit.
The only writes are test_results.json and owned temporary fixture files.
"""
import ast
import copy
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
INPUTS = json.loads((HERE / "frozen_inputs.json").read_text())
DESIGN = json.loads((HERE / "PROPOSAL.json").read_text())
OLD = INPUTS["program"]
NOW = datetime(2026, 9, 9, 12, 30, tzinfo=timezone.utc)
SOURCE = HERE / "source/candidate/research_program_controller.py"
NAMES = {"digest", "timestamp", "validate_program", "select_trial", "compatibility_parent",
         "validate_registered_task", "load"}
nodes = [n for n in ast.parse(SOURCE.read_text()).body
         if isinstance(n, ast.FunctionDef) and n.name in NAMES]
NS = {"json": json, "hashlib": hashlib, "datetime": datetime, "timezone": timezone,
      "ROOT": HERE / "NEVER_A_LIVE_ROOT", "SCHEMA": "governed_research_program_v1",
      "KINDS": {"MECHANISM", "MECHANISM_IMPROVEMENT", "EVALUATOR_CALIBRATION", "REPLICATION", "BASELINE"},
      "TERMINAL": {"completed", "success", "failed", "partial", "rejected", "cancelled", "expired", "superseded", "archived"},
      "V6": OLD["program_id"]}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), NS)
digest, select, validate = NS["digest"], NS["select_trial"], NS["validate_program"]
STRATEGY = HERE / "source/frozen/QFCarryDevelopmentBaseline.py"
cls = next(n for n in ast.parse(STRATEGY.read_text()).body if isinstance(n, ast.ClassDef))
SNS = {"IStrategy": object, "pd": pd}
exec(compile(ast.Module(body=[cls], type_ignores=[]), str(STRATEGY), "exec"), SNS)
Baseline = SNS[cls.name]


def proposal():
    p = copy.deepcopy(OLD)
    p["program_id"] = DESIGN["recommendation"]["programme_name_proposal"]
    p["budget"] = copy.deepcopy(DESIGN["recommendation"]["budget"])
    p["trials"] = [copy.deepcopy(next(t for t in OLD["trials"] if t["trial_id"] == "baseline"))]
    p["trials"][0]["depends_on"] = []
    p["trials"][0].pop("when", None)
    for key in ("transport_retry_policy", "strategy_compatibility_policy", "engineering_predecessors",
                "supersedes_unexecuted_spec", "supersedes_engineering_program", "supersede_reason"):
        p.pop(key, None)
    # These fixtures test pure schema/selection only. No valid deployment paths.
    p["trials"][0].update(task_payload_path="SYNTHETIC-NOT-FROZEN",
        task_payload_sha256="NOT-A-HASH", strategy_contract_path="SYNTHETIC-NOT-FROZEN",
        strategy_contract_sha256="NOT-A-HASH")
    return p


def row(p, t, number=0, status="completed"):
    return {"task_id": "SYNTHETIC-" + p["program_id"] + "-" + str(number), "status": status,
            "params": {"research_program_id": p["program_id"],
                "research_program_trial_id": t["trial_id"],
                "research_program_sha256": digest(p),
                "research_semantic_sha256": digest(t["research_identity"])}}


def budget_fixture(cap):
    p = proposal()
    p["budget"]["max_executions"] = cap
    original = p["trials"][0]
    p["trials"] = []
    for i in range(6):
        trial = copy.deepcopy(original)
        trial["trial_id"] = "synthetic_budget_trial_" + str(i)
        trial["research_identity"]["intervention"]["holding_hours"] = 168 + i
        p["trials"].append(trial)
    old_rows = [row(OLD, OLD["trials"][0], i) for i in range(3)]
    new_rows = [row(p, p["trials"][i], i) for i in range(3)]
    outcomes = {t["trial_id"]: {"count": {"emitted": 1}} for t in p["trials"][:3]}
    return p, old_rows + new_rows, outcomes


def market_frame(rate=0.000001):
    dates = pd.date_range("2026-04-01", "2026-07-01", freq="1h", inclusive="left", tz="UTC")
    return pd.DataFrame({"date": dates, "volume": 1.0, "carry_rate": rate,
        "carry_budget": abs(rate) * 21, "trend_168h": 0.0})


class ProposalTests(unittest.TestCase):
    def test_design_file_cannot_be_registered_as_program(self):
        with self.assertRaisesRegex(ValueError, "program_schema"):
            validate(DESIGN, NOW)

    def test_minimal_root_baseline_schema(self):
        p = proposal()
        self.assertIs(validate(p, NOW), p)
        self.assertEqual(p["trials"][0]["experiment_kind"], "BASELINE")

    def test_old_three_attempts_not_dependencies(self):
        p = proposal()
        history = [row(OLD, OLD["trials"][0], i, "failed") for i in range(3)]
        self.assertEqual(select(p, history, {}, NOW)["status"], "READY")

    def test_external_old_carry_dependency_is_not_schema_supported(self):
        p = proposal()
        p["trials"][0]["depends_on"] = ["carry"]
        with self.assertRaisesRegex(ValueError, "dependency_not_earlier_trial"):
            validate(p, NOW)

    def test_economic_identity_preserved_no_dedup_salt(self):
        old = next(t for t in OLD["trials"] if t["trial_id"] == "baseline")
        self.assertEqual(digest(proposal()["trials"][0]["research_identity"]), digest(old["research_identity"]))

    def test_prior_same_semantic_baseline_blocks_new_name(self):
        p = proposal()
        old = next(t for t in OLD["trials"] if t["trial_id"] == "baseline")
        self.assertEqual(select(p, [row(OLD, old)], {}, NOW)["status"], "OBSERVED_IDENTITY_REQUIRES_SUCCESSOR")

    def test_one_success_stops_v7(self):
        p = proposal()
        self.assertEqual(select(p, [row(p, p["trials"][0])], {"baseline": {}}, NOW)["status"], "BUDGET_COMPLETE")

    def test_failure_not_automatically_retried(self):
        p = proposal()
        self.assertEqual(select(p, [row(p, p["trials"][0], status="failed")], {}, NOW)["status"], "WAIT_RESULT_CUSTODY_OR_REPAIR")

    def test_inflight_held(self):
        p = proposal()
        self.assertEqual(select(p, [row(p, p["trials"][0], status="running")], {}, NOW)["status"], "WAIT_IN_FLIGHT")

    def test_new_six_cap_can_allow_lineage_seventh_attempt(self):
        p, rows, outcomes = budget_fixture(6)
        self.assertEqual(len(rows), 6)
        self.assertEqual(select(p, rows, outcomes, NOW)["status"], "READY")

    def test_new_three_cap_stops_after_three_new_attempts(self):
        p, rows, outcomes = budget_fixture(3)
        self.assertEqual(select(p, rows, outcomes, NOW)["status"], "BUDGET_COMPLETE")

    def test_informational_lineage_field_is_not_an_enforcement_gate(self):
        p, _, outcomes = budget_fixture(6)
        p["lineage_budget"] = {"max_executions": 6, "already_consumed": 3}
        rows = [row(OLD, OLD["trials"][0], i) for i in range(3)]
        rows += [row(p, p["trials"][i], i) for i in range(3)]
        self.assertEqual(select(p, rows, outcomes, NOW)["status"], "READY")

    def test_append_followup_after_execution_is_mutation(self):
        p = proposal()
        first = row(p, p["trials"][0])
        trial = copy.deepcopy(p["trials"][0])
        trial["trial_id"] = "later"
        trial["research_identity"]["intervention"]["holding_hours"] = 336
        p["trials"].append(trial)
        with self.assertRaisesRegex(ValueError, "program_mutation_after_execution"):
            select(p, [first], {"baseline": {}}, NOW)

    def test_v6_compatibility_policy_rejects_v7(self):
        p = proposal()
        p["strategy_compatibility_policy"] = OLD["strategy_compatibility_policy"]
        with self.assertRaisesRegex(ValueError, "strategy_compatibility_policy_not_proven"):
            NS["compatibility_parent"](p)

    def test_two_enabled_programs_are_not_admissible(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="synthetic-registry-") as tmp:
            root = Path(tmp)
            config = root / "09_configs"
            config.mkdir()
            (config / "research_programs_v1.json").write_text(json.dumps({"programs": [{"enabled": True}, {"enabled": True}]}))
            with self.assertRaisesRegex(ValueError, "program_admission_registry_ambiguous"):
                NS["validate_registered_task"]({"params": {"research_program_id": "synthetic-v7"}}, root)

    def test_exact_unchanged_cost_values(self):
        p = INPUTS["baseline"]["params"]
        c = DESIGN["economic_constants"]
        for key in ("initial_balance", "stake_amount", "leverage", "max_open_trades", "timerange"):
            self.assertEqual(p[key], c[key])
        self.assertEqual(p["fee"], c["fee_per_side"])
        self.assertEqual(p["slippage_assumption"], c["slippage_per_side"])
        self.assertEqual(p["stress_slippage_assumption"], c["stress_slippage_per_side"])
        self.assertEqual(Baseline.COST_PER_ROUND_TRIP, c["strategy_roundtrip_carry_hurdle"])

    def test_frozen_baseline_code_identity(self):
        self.assertEqual(hashlib.sha256(STRATEGY.read_bytes()).hexdigest(), DESIGN["recommendation"]["strategy_source_sha256_preserve"])
        self.assertEqual(Baseline.MODE, "baseline")
        self.assertEqual(Baseline.HOLD_HOURS, 168)
        self.assertEqual(Baseline.stoploss, -0.1)

    def test_baseline_emits_thirteen_signals_below_carry_hurdle(self):
        result = Baseline().populate_entry_trend(market_frame(), {})
        self.assertEqual(int(result["enter_short"].eq(1).sum()), 13)
        self.assertNotIn("enter_long", result)

    def test_carry_and_trend_guard_cannot_create_below_hurdle_entries(self):
        for mode in ("carry", "trend_guard"):
            strategy = Baseline()
            strategy.MODE = mode
            result = strategy.populate_entry_trend(market_frame(), {})
            self.assertEqual(int(result["enter_short"].eq(1).sum()), 0)
            self.assertEqual(int(result["enter_long"].eq(1).sum()), 0)

    def test_wallet_is_not_an_entry_predicate(self):
        results = []
        for balance in (1000, 10000):
            strategy = Baseline()
            strategy.MODE = "carry"
            strategy.config = {"dry_run_wallet": balance}
            results.append(strategy.populate_entry_trend(market_frame(), {}))
        pd.testing.assert_frame_equal(*results)

    def test_zero_or_missing_funding_not_a_baseline_entry_filter(self):
        for rate in (0.0, float("nan")):
            result = Baseline().populate_entry_trend(market_frame(rate), {})
            self.assertEqual(int(result["enter_short"].eq(1).sum()), 13)

    def test_longer_hold_does_not_guarantee_any_entry(self):
        strategy = Baseline()
        strategy.MODE, strategy.HOLD_HOURS = "carry", 336
        frame = market_frame()
        frame["carry_budget"] *= 2
        result = strategy.populate_entry_trend(frame, {})
        self.assertEqual(int(result["enter_short"].eq(1).sum()), 0)

    def test_unchanged_gate_uses_actual_not_profit_lowering(self):
        strategy = Baseline()
        strategy.MODE = "carry"
        frame = market_frame()
        frame["carry_budget"] = strategy.COST_PER_ROUND_TRIP
        result = strategy.populate_entry_trend(frame, {})
        self.assertEqual(int(result["enter_short"].eq(1).sum()), 13)


if __name__ == "__main__":
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ProposalTests))
    print(stream.getvalue())
    report = {"status": "PASS" if result.wasSuccessful() else "FAIL", "tests_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors), "pandas_version": pd.__version__,
        "controller_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "fixture_scope": "synthetic inputs/rows, AST-isolated actual source; no full runtime, engine, outcomes, admission or dispatch",
        "output": stream.getvalue()}
    (HERE / "test_results.json").write_text(json.dumps(report, indent=2) + "\n")
    raise SystemExit(0 if result.wasSuccessful() else 1)
