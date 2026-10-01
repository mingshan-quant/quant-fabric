"""Local Builder regression/attack tests; not independent Acceptance.

Run: python3 -B -m unittest discover -s <source>/tests -p test_supply_truth.py -v
External gate/root/topology/guard dependencies are mocked, never contacted.
"""

import importlib.util
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1]


def load_module(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


supply = load_module("research_supply_starvation_detector")


def forbidden_external(*args, **kwargs):
    raise AssertionError("External dependency must be explicitly mocked")


def load_autonomy():
    dependencies = {
        "jsonl_safe_reader": ["iter_jsonl_stream"],
        "active_root_contract": ["load_active_root"],
        "topology_policy": ["active_worker_nodes", "load_topology", "retired_worker_nodes"],
        "worker_dispatch_gate": ["evaluate_worker_dispatch"],
        "binance_rate_limit_guard": ["run_safe_probe_recovery", "safe_probe_recovery_status"],
    }
    modules = {"research_supply_starvation_detector": supply}
    for name, symbols in dependencies.items():
        module = types.ModuleType(name)
        for symbol in symbols:
            setattr(module, symbol, forbidden_external)
        modules[name] = module
    with patch.dict(sys.modules, modules), patch.object(sys, "path", list(sys.path)):
        return load_module("autonomy_sleep_wake")


autonomy = load_autonomy()


class SupplyTruthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.now = datetime(2026, 9, 9, tzinfo=timezone.utc)
        self.old = (self.now - timedelta(hours=72)).isoformat()
        self.controller = {
            "phase": "ORTHOGONAL_SAMPLE_WAIT", "updated_at": self.old,
            "task_id": "research-1",
            "metadata": {"sample_count_basis": {
                "schema_version": supply.COUNT_BASIS_SCHEMA,
                "effective_observed_counts": {"op-1": 20}, "required_count": 30,
            }},
            "orthogonal_frontier": {"remaining_operator_ids": ["op-1"], "ready_operator_ids": []},
        }
        self.tasks = {"active_count": 0, "tasks": []}
        self.info = {"status": "ORTHOGONAL_SAMPLE_WAIT"}
        self.compiler = {"cards": [{"eligible": False, "already_observed": False, "kind": "replication"}]}
        self.candidates = {"candidates": []}
        self.gates = {"local-01": {"decision": "ALLOW", "dispatch_eligible": True}}
        self.micro = {"asset_state": {
            asset: {"streams": {
                metric: {"last_timestamp_ms": int((self.now.timestamp() - 3600) * 1000)}
                for metric in ("basis", "open_interest", "taker_buy_sell")
            }} for asset in ("BNB/USDT:USDT", "BTC/USDT:USDT")
        }}
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        ledger = self.root / "14_ledgers/usdm_microstructure_1h.jsonl"
        ledger.write_text("{}\n", encoding="utf-8")
        os.utime(ledger, (self.now.timestamp(), self.now.timestamp()))
        self.resources = patch.object(supply, "_resource_snapshot", return_value={"headroom_available": True})
        self.resources.start()
        self.addCleanup(self.resources.stop)

    def write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def assess(self):
        self.write("14_ledgers/v81_information_gain_state.json", self.controller)
        return supply.assess_research_supply(
            self.root, self.info, self.tasks, self.gates, self.compiler,
            self.candidates, observed_at=self.now,
        )

    def project(self, gate=None):
        self.assess()
        self.write("04_reports/v81_information_gain_latest.json", self.info)
        self.write("14_ledgers/research_opportunity_compiler_state.json", self.compiler)
        self.write("14_ledgers/strategy_family_candidate_state.json", self.candidates)
        self.write("14_ledgers/durable_worker_autonomy_state.json", {"status": "DURABLE_AUTONOMY_PROVEN"})
        self.write("14_ledgers/level_gate_v2.json", {
            "current_level": "L6", "verified_positive": 0,
            "forward_candidate": 0, "live_small_readiness": "NOT_READY",
        })
        with ExitStack() as stack:
            mocks = {
                "active_worker_nodes": ["local-01"], "retired_worker_nodes": [],
                "load_topology": {"policy_id": "test"}, "root_identity": {"sha256": "test"},
                "evaluate_worker_dispatch": gate or self.gates["local-01"],
                "current_tasks": self.tasks,
            }
            for name, result in mocks.items():
                stack.enter_context(patch.object(autonomy, name, return_value=result))
            return autonomy.evaluate_autonomy_state(self.root, observed_at=self.now)

    def test_stale_active_labels_without_tasks_are_stalled(self):
        for phase in ("ORTHOGONAL_REFORMULATION", "HYPOTHESIS_PENDING"):
            with self.subTest(phase=phase):
                self.controller["phase"] = phase
                result = self.assess()
                self.assertEqual(result["state"], "STALLED")
                self.assertFalse(result["owner_attention_required"])
                self.assertEqual(result["next_action_kind"], "RECHECK_EXISTING_RESEARCH_STATE")

    def test_recent_missing_invalid_phase_time_requires_recheck(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        for timestamp in (self.now.isoformat(), None, "bad-time"):
            with self.subTest(timestamp=timestamp):
                self.controller["updated_at"] = timestamp
                self.assertEqual(self.assess()["state"], "RECHECK_REQUIRED")

    def test_identity_and_active_status_required(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        for row in ({}, {"status": "running"}, {"task_id": "research-1"},
                    {"task_id": "research-1", "status": "completed"},
                    {"task_id": "research-1", "status": "ERROR"},
                    {"task_id": "unrelated", "status": "running", "task_type": "health_probe"}):
            with self.subTest(row=row):
                self.tasks = {"active_count": 1, "tasks": [row]}
                self.assertEqual(self.assess()["state"], "STALLED")

    def test_genuine_tasks_remain_active(self):
        for status in ("pending", "claimed", "running", "RUNNING"):
            with self.subTest(status=status):
                self.tasks = {"active_count": 1, "tasks": [{"task_id": "research-1", "status": status}]}
                self.assertEqual(self.assess()["state"], "ACTIVE_RESEARCH")

    def test_typed_research_task_with_different_identity_is_supported(self):
        self.tasks = {"active_count": 1, "tasks": [{
            "task_id": "new-research", "status": "running", "task_type": "deepseek_harness_blind_hypothesis",
        }]}
        self.assertEqual(self.assess()["state"], "ACTIVE_RESEARCH")

    def test_counts_cannot_fabricate_activity(self):
        for count in (1, -1, "1", True, None):
            with self.subTest(count=count):
                self.tasks = {"active_count": count, "tasks": []}
                self.assertEqual(self.assess()["state"], "RECHECK_REQUIRED")
        self.tasks = {"active_count": 0, "tasks": [{"task_id": "research-1", "status": "running"}]}
        self.assertEqual(self.assess()["state"], "RECHECK_REQUIRED")

    def test_unrelated_task_does_not_become_active_research(self):
        self.tasks = {"active_count": 1, "tasks": [{"task_id": "health", "status": "running"}]}
        self.assertEqual(self.assess()["state"], "HEALTHY_WAIT")

    def test_replication_card_prevents_exhaustion_even_with_empty_frontier(self):
        self.controller["orthogonal_frontier"]["remaining_operator_ids"] = []
        result = self.assess()
        self.assertEqual(result["state"], "HEALTHY_EVIDENCE_WAIT")
        self.assertFalse(result["inputs"]["candidate_supply"]["candidate_space_exhausted"])

    def test_only_literal_observed_true_counts_as_observed(self):
        for observed in (False, None, "false", "true", 1):
            with self.subTest(observed=observed):
                self.compiler["cards"][0]["already_observed"] = observed
                self.assertEqual(self.assess()["inputs"]["candidate_supply"]["unresolved_card_count"], 1)

    def test_absent_or_malformed_cards_do_not_prove_exhaustion(self):
        self.controller["orthogonal_frontier"] = {"remaining_operator_ids": []}
        for cards in ([], None, "bad", [None], [{"already_observed": True}, None]):
            with self.subTest(cards=cards):
                self.compiler["cards"] = cards
                self.assertEqual(self.assess()["state"], "HEALTHY_EVIDENCE_WAIT")

    def test_actual_exhaustion_and_recent_gain(self):
        self.compiler["cards"][0]["already_observed"] = True
        self.assertEqual(self.assess()["state"], "RESEARCH_SUPPLY_STARVATION")
        self.controller["family_trials"] = [{"recorded_at": self.now.isoformat()}]
        self.assertEqual(self.assess()["state"], "HEALTHY_EVIDENCE_WAIT")

    def test_touched_file_and_ready_boolean_cannot_refresh_old_events(self):
        for asset in self.micro["asset_state"].values():
            for stream in asset["streams"].values():
                stream.update(last_timestamp_ms=int((self.now.timestamp() - 86400) * 1000), research_input_ready=True)
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        result = self.assess()
        data = result["inputs"]["data_freshness"]
        self.assertEqual(result["state"], "DATA_FRESHNESS_BLOCKED")
        self.assertEqual(data["status"], "STALE")
        self.assertEqual(data["file_update"]["age_seconds"], 0)

    def test_basis_staleness_is_scoped(self):
        self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] -= 86400000
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        result = self.assess()
        data = result["inputs"]["data_freshness"]
        self.assertEqual(result["state"], "DATA_FRESHNESS_PARTIAL")
        self.assertEqual(data["blocked_scopes"], ["BNB/USDT:USDT|basis"])
        self.assertEqual(len(data["fresh_scopes"]), 5)
        self.assertFalse(data["global_data_failure_inferred"])

    def test_missing_malformed_future_timestamps_do_not_count_fresh(self):
        stream = self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]
        for timestamp in (None, "2026-09-09", True, -1, 0, float("nan"), float("inf"), (self.now.timestamp() + 1) * 1000):
            with self.subTest(timestamp=timestamp):
                stream["last_timestamp_ms"] = timestamp
                self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
                data = self.assess()["inputs"]["data_freshness"]
                self.assertFalse(data["scopes"]["BNB/USDT:USDT|basis"]["fresh"])

    def test_missing_state_never_falls_back_to_mtime(self):
        (self.root / "14_ledgers/usdm_microstructure_1h_state.json").unlink()
        self.assertEqual(self.assess()["inputs"]["data_freshness"]["status"], "UNKNOWN")

    def test_missing_metric_and_malformed_asset_are_unknown(self):
        del self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]
        self.micro["asset_state"]["BTC/USDT:USDT"] = None
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        data = self.assess()["inputs"]["data_freshness"]
        self.assertEqual(len(data["blocked_scopes"]), 4)

    def test_existing_freshness_threshold_unchanged(self):
        self.assertEqual(supply.DATA_FRESHNESS_MAX_AGE_SECONDS, 10800)
        self.assertEqual(supply.STARVATION_HORIZON_HOURS, 72)
        for age, expected in ((10800, True), (10801, False)):
            with self.subTest(age=age):
                self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] = (self.now.timestamp() - age) * 1000
                self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
                self.assertEqual(self.assess()["inputs"]["data_freshness"]["fresh"], expected)

    def test_errors_take_priority_over_stale_labels_and_bad_data(self):
        self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
        (self.root / "14_ledgers/usdm_microstructure_1h_state.json").unlink()
        for source in (self.info, self.compiler):
            for error in ("ERROR", "ERROR_INPUT"):
                with self.subTest(error=error):
                    source["status"] = error
                    self.assertEqual(self.assess()["state"], "ERROR")
            source.pop("status", None)

    def test_gates_and_low_value_wait_are_preserved(self):
        self.assertEqual(self.assess()["state"], "HEALTHY_EVIDENCE_WAIT")
        self.controller["orthogonal_frontier"]["ready_operator_ids"] = ["op-1"]
        self.assertEqual(self.assess()["state"], "TRIAL_ELIGIBLE")
        self.gates["local-01"]["decision"] = "DENY"
        self.assertEqual(self.assess()["state"], "RUNTIME_CAPABILITY_BLOCKED")
        self.gates["local-01"]["decision"] = "ALLOW"
        with patch.object(supply, "_resource_snapshot", return_value={"headroom_available": False}):
            self.assertEqual(self.assess()["state"], "RESOURCE_BOUND")
        self.controller["metadata"] = {}
        self.assertEqual(self.assess()["state"], "COUNT_BASIS_METADATA_PENDING")

    def test_fingerprint_stable_on_age_but_changes_on_scope_transition(self):
        first = self.assess()["material_fingerprint"]
        self.now += timedelta(seconds=1)
        self.assertEqual(first, self.assess()["material_fingerprint"])
        self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] -= 86400000
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        self.assertNotEqual(first, self.assess()["material_fingerprint"])

    def test_assessment_has_no_writes_or_dispatch(self):
        self.assess()
        before = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        result = supply.assess_research_supply(self.root, self.info, self.tasks, self.gates, self.compiler, self.candidates, self.now)
        after = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertTrue(result["projection_only_not_a_canonical_or_task_owner"])
        self.assertEqual(result["automatic_task_generation"], "FORBIDDEN_BY_DETECTOR")

    def test_autonomy_projects_stalled_and_recheck_without_fake_ready(self):
        self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
        self.info["status"] = "WAIT_WORKER_V81_CAPABILITY"
        result = self.project()
        self.assertEqual((result["mode"], result["reason"]), ("LOW_COST_WAIT", "RESEARCH_STALLED"))
        self.assertEqual(result["research_state"]["reason"], "RESEARCH_STALLED")
        self.controller["updated_at"] = self.now.isoformat()
        result = self.project()
        self.assertEqual(result["reason"], "RESEARCH_RECHECK_REQUIRED")

    def test_autonomy_preserves_errors_worker_blockers_and_hard_gates(self):
        self.info["status"] = "ERROR"
        result = self.project()
        self.assertEqual((result["mode"], result["reason"]), ("ENGINEERING_DEGRADED", "RESEARCH_ERROR"))
        result = self.project({"decision": "DENY", "dispatch_eligible": False, "blockers": ["heartbeat_stale"]})
        self.assertEqual(result["mode"], "WAIT_FOR_WORKER_RECOVERY")
        self.assertEqual(result["hard_gates"], {"current_level": "L6", "verified_positive": 0, "forward_candidate": 0, "live_small": "NOT_READY"})
        self.assertFalse(any(result["trading_boundary"].values()))

    def test_stalled_projection_is_not_hidden_by_selected_cards(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        self.compiler["selected_opportunity_ids"] = ["selected-but-no-task"]
        self.assertEqual(self.project()["reason"], "RESEARCH_STALLED")

    def test_stale_labels_still_visible_when_basis_is_locally_stale(self):
        self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
        self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] -= 86400000
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        result = self.project()
        self.assertEqual(result["reason"], "RESEARCH_STALLED")
        self.assertEqual(result["research_supply"]["inputs"]["data_freshness"]["status"], "PARTIALLY_FRESH")

    def test_scoped_stale_transition_changes_fingerprint_even_while_stalled(self):
        self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
        first = self.project()["material_fingerprint"]
        self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] -= 86400000
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)
        second = self.project()
        self.assertEqual(second["reason"], "RESEARCH_STALLED")
        self.assertNotEqual(first, second["material_fingerprint"])

    def test_retired_and_terminal_task_rows_excluded_by_existing_reader(self):
        rows = [
            {"task_id": "old", "status": "running"},
            {"task_id": "old", "status": "completed"},
            {"task_id": "retired", "status": "running", "event": "task_retired"},
            {"task_id": "retired", "status": "running"},
            {"task_id": "retired-node", "status": "running", "target_node": "local-old"},
        ]
        with patch.object(autonomy, "iter_jsonl_stream", return_value=iter(rows)), patch.object(autonomy, "retired_worker_nodes", return_value=["local-old"]):
            tasks = autonomy.current_tasks(self.root)
        self.assertEqual(tasks["active_count"], 0)
        self.assertEqual(tasks["tasks"], [])

    def test_autonomy_low_value_wait_and_real_queue_remain_unchanged(self):
        result = self.project()
        self.assertEqual((result["mode"], result["reason"]), ("LOW_COST_WAIT", "ORTHOGONAL_SAMPLE_WAIT"))
        self.tasks = {"active_count": 1, "tasks": [{"task_id": "research-1", "status": "running"}]}
        self.assertEqual(self.project()["mode"], "ACTIVE_QUEUED")

    def set_running_research(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        self.tasks = {"active_count": 1, "tasks": [{
            "task_id": "research-1", "status": "running",
            "task_type": "deepseek_harness_blind_hypothesis",
        }]}

    def set_partial_freshness(self):
        self.micro["asset_state"]["BNB/USDT:USDT"]["streams"]["basis"]["last_timestamp_ms"] -= 86400000
        self.write("14_ledgers/usdm_microstructure_1h_state.json", self.micro)

    def test_running_research_survives_partial_input_busy_and_resource_pressure(self):
        self.set_running_research()
        self.set_partial_freshness()
        busy = {"decision": "DENY", "dispatch_eligible": False, "blockers": ["worker_busy"]}
        for gate, headroom, valid_basis in itertools.product(
                (self.gates["local-01"], busy), (True, False), (True, False)):
            with self.subTest(gate=gate, headroom=headroom, valid_basis=valid_basis):
                self.controller["metadata"]["sample_count_basis"]["schema_version"] = supply.COUNT_BASIS_SCHEMA if valid_basis else "old"
                with patch.object(supply, "_resource_snapshot", return_value={"headroom_available": headroom}):
                    result = self.project(gate)
                self.assertEqual(result["research_supply"]["state"], "ACTIVE_RESEARCH")
                self.assertEqual(result["mode"], "ACTIVE_QUEUED")
                self.assertEqual(result["research_supply"]["inputs"]["data_freshness"]["status"], "PARTIALLY_FRESH")
                self.assertEqual(result["worker_dispatch"]["local-01"], gate)
                self.assertEqual(result["task_generation_allowed"], gate["decision"] == "ALLOW")
                self.assertEqual(result["task_generation_by_risk_class"]["RESEARCH_EXECUTION"], gate["decision"] == "ALLOW")

    def test_real_gates_remain_closed_with_running_research_and_error(self):
        self.set_running_research()
        self.set_partial_freshness()
        cases = [
            ({"decision": "DEFER_EXTERNAL_BLOCKER", "dispatch_eligible": False, "blockers": ["canonical_runtime_stale"]}, "WAIT_FOR_WORKER_RECOVERY", False),
            ({"decision": "DEFER_EXTERNAL_BLOCKER", "dispatch_eligible": False, "blockers": ["desired_package_hash_mismatch"]}, "ENGINEERING_DEGRADED", False),
            ({"decision": "DEFER_EXTERNAL_BLOCKER", "dispatch_eligible": False, "blockers": ["admin_recovery_required"]}, "BLOCKED_EXTERNAL", True),
        ]
        for (gate, mode, external), error in itertools.product(cases, (False, True)):
            with self.subTest(gate=gate, error=error):
                self.info["status"] = "ERROR" if error else "HYPOTHESIS_PENDING"
                self.write("14_ledgers/worker_upgrade_intervention_state.json", {
                    "nodes": {"local-01": {"status": "ADMIN_RECOVERY_REQUIRED"}} if external else {},
                })
                result = self.project(gate)
                self.assertEqual(result["mode"], mode)
                self.assertFalse(result["task_generation_allowed"])
                self.assertFalse(any(result["task_generation_by_risk_class"].values()))
                self.assertEqual(result["worker_dispatch"]["local-01"], gate)
                self.assertEqual(result["research_supply"]["state"], "ERROR" if error else "RUNTIME_CAPABILITY_BLOCKED")
                if error:
                    self.assertIn("ERROR", autonomy.transition_message(result))

    def test_busy_exception_does_not_cover_other_or_unknown_blockers(self):
        self.set_running_research()
        for decision, blockers in (
            ("DENY", ["worker_busy", "missing_capabilities:test"]),
            ("DENY", []), ("DEFER_EXTERNAL_BLOCKER", ["worker_busy"]),
            ("UNKNOWN", ["worker_busy"]),
        ):
            with self.subTest(decision=decision, blockers=blockers):
                result = self.project({"decision": decision, "dispatch_eligible": False, "blockers": blockers})
                self.assertEqual(result["mode"], "ENGINEERING_DEGRADED")
                self.assertEqual(result["research_supply"]["state"], "RUNTIME_CAPABILITY_BLOCKED")
                self.assertFalse(result["task_generation_allowed"])

    def test_error_overrides_busy_active_and_independent_readiness(self):
        self.set_running_research()
        self.set_partial_freshness()
        self.info["status"] = "ERROR"
        self.candidates["candidates"] = [{"candidate_id": "other", "dispatch_ready": True}]
        busy = {"decision": "DENY", "dispatch_eligible": False, "blockers": ["worker_busy"]}
        result = self.project(busy)
        self.assertEqual((result["mode"], result["reason"]), ("ENGINEERING_DEGRADED", "RESEARCH_ERROR"))
        self.assertEqual(result["research_supply"]["state"], "ERROR")
        self.assertIn("RESEARCH_ERROR", autonomy.transition_message(result))
        self.assertFalse(result["task_generation_allowed"])

    def test_stale_phase_does_not_hide_independent_resume_or_dispatch(self):
        self.set_partial_freshness()
        for recent, kind in itertools.product((False, True), ("resume", "dispatch")):
            with self.subTest(recent=recent, kind=kind):
                self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
                self.controller["updated_at"] = self.now.isoformat() if recent else self.old
                self.candidates["candidates"] = [{"candidate_id": "other-admitted", "dispatch_ready": True}] if kind == "dispatch" else []
                self.write("14_ledgers/profit_evidence_orchestration_state.json", {
                    "schema_version": "profit_evidence_orchestration_v1",
                    "projection_only_not_a_task_owner": True,
                    "counts": {"reopen_ready_count": 1 if kind == "resume" else 0},
                })
                result = self.project()
                self.assertEqual(result["mode"], "ACTIVE_RESEARCH_READY")
                self.assertEqual(result["reason"], "ADMITTED_LINEAGE_RESUME_READY" if kind == "resume" else "EXECUTABLE_RESEARCH_OPPORTUNITY_READY")
                self.assertEqual(result["research_supply"]["state"], "RECHECK_REQUIRED" if recent else "STALLED")
                self.assertEqual(result["task_state"]["active_count"], 0)

    def test_stale_phase_readiness_does_not_bypass_worker_gates(self):
        self.controller["phase"] = "ORTHOGONAL_REFORMULATION"
        self.candidates["candidates"] = [{"candidate_id": "other-admitted", "dispatch_ready": True}]
        self.write("14_ledgers/profit_evidence_orchestration_state.json", {
            "schema_version": "profit_evidence_orchestration_v1",
            "projection_only_not_a_task_owner": True, "counts": {"reopen_ready_count": 1},
        })
        for blockers in (["worker_busy"], ["canonical_runtime_stale"], ["desired_package_hash_mismatch"]):
            with self.subTest(blockers=blockers):
                result = self.project({"decision": "DENY", "dispatch_eligible": False, "blockers": blockers})
                self.assertNotEqual(result["mode"], "ACTIVE_RESEARCH_READY")
                self.assertEqual(result["research_supply"]["state"], "STALLED")
                self.assertFalse(result["task_generation_allowed"])

    def test_resume_requires_valid_projection_and_positive_integer_count(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        for schema, projection, count in (
            ("old", True, 1), ("profit_evidence_orchestration_v1", False, 1),
            *(('profit_evidence_orchestration_v1', True, value) for value in (True, -1, 0, "1", "bad", 1.2, None)),
        ):
            with self.subTest(schema=schema, projection=projection, count=count):
                self.write("14_ledgers/profit_evidence_orchestration_state.json", {
                    "schema_version": schema, "projection_only_not_a_task_owner": projection,
                    "counts": {"reopen_ready_count": count},
                })
                self.assertEqual(self.project()["reason"], "RESEARCH_STALLED")

    def test_dispatch_requires_identity_and_literal_ready_flag(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        for candidate in ({"candidate_id": "other", "dispatch_ready": "false"},
                          {"candidate_id": "other", "dispatch_ready": 1},
                          {"dispatch_ready": True}, {"candidate_id": " ", "dispatch_ready": True}):
            with self.subTest(candidate=candidate):
                self.candidates["candidates"] = [candidate]
                self.assertEqual(self.project()["reason"], "RESEARCH_STALLED")

    def test_upgrade_task_counts_as_queue_identity_not_research_activity(self):
        self.controller["phase"] = "HYPOTHESIS_PENDING"
        self.tasks = {"active_count": 1, "tasks": [{"task_id": "research-1", "status": "need_worker_upgrade"}]}
        result = self.project()
        evidence = result["research_supply"]["inputs"]["task_evidence"]
        self.assertTrue(evidence["count_consistent"])
        self.assertEqual(evidence["verified_active_count"], 1)
        self.assertEqual(evidence["research_tasks"], [])
        self.assertEqual(result["research_supply"]["state"], "RUNTIME_CAPABILITY_BLOCKED")
        self.assertEqual(result["research_supply"]["reason"], "RESEARCH_TASK_AWAITING_WORKER_UPGRADE")
        self.assertEqual(result["mode"], "ACTIVE_QUEUED")

    def test_current_tasks_status_parity_in_mixed_queue(self):
        self.set_running_research()
        self.set_partial_freshness()
        rows = self.tasks["tasks"] + [{"task_id": "other-upgrade", "status": "need_worker_upgrade"}]
        with patch.object(autonomy, "iter_jsonl_stream", return_value=iter(rows)), patch.object(autonomy, "retired_worker_nodes", return_value=[]):
            self.tasks = autonomy.current_tasks(self.root)
        result = self.project()
        evidence = result["research_supply"]["inputs"]["task_evidence"]
        self.assertEqual(evidence["verified_active_count"], self.tasks["active_count"])
        self.assertTrue(evidence["count_consistent"])
        self.assertEqual(len(evidence["research_tasks"]), 1)
        self.assertEqual(result["research_supply"]["state"], "ACTIVE_RESEARCH")
        self.assertEqual(supply.ACTIVE_TASK_STATES, autonomy.ACTIVE_TASK_STATES)


if __name__ == "__main__":
    unittest.main()
