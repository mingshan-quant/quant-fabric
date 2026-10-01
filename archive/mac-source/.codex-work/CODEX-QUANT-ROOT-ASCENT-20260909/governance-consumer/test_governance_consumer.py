import copy
import contextlib
import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import research_governance_consumer as g
import hermes_review_once as h
import native_cron_candidate as cron

HERE = Path(__file__).resolve().parent
WORK = HERE / ".test-work"


def snapshot():
    return {"program_id": "development-one", "program_sha256": "a" * 64,
            "status": "BUDGET_COMPLETE", "sample_class": g.SAMPLE,
            "tasks": [{"task_id": "task-one", "claim_id": "worker-claim", "status": "completed"}],
            "trials": [{"trial_id": "carry"}],
            "outcomes": {"carry": {"cashflow_sha256": "b" * 64,
                                    "totals": {"price_pnl": -5, "funding_pnl": 1, "fees": 2,
                                               "slippage_cost": 1}, "count": {"emitted": 2}}}}


def review(decision="WAIT"):
    return {"decision": decision, "rationale": "Price loss dominates positive funding; net after costs is negative.",
            "evidence_citations": ["b" * 64], "reopen_after_seconds": 43200,
            "reopen_condition": "Reconsider price-risk neutralization using development data or request an input repair.",
            "next_development_proposals": []}


def proposal():
    return {"experiment_kind": "MECHANISM_IMPROVEMENT", "hypothesis": "Neutralize directional price risk.",
            "falsifier": "Funding net of hedging costs remains negative.", "parent_trial_ids": ["carry"],
            "fresh_reason": "Observed price-risk domination, not a parameter rename.",
            "required_development_inputs": ["development_funding", "development_ohlcv"],
            "typed_mechanism_dag": {"signals": [{"operator": "lagged_funding"}],
                                    "relation": {"operator": "price_risk_neutralization"},
                                    "direction": "hedged", "response": "carry", "regime": "liquid",
                                    "exit": "funding_reversal"}}


class ConsumerTests(unittest.TestCase):
    def setUp(self):
        WORK.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=WORK)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = datetime(2026, 9, 9, 0, 0, tzinfo=timezone.utc)
        self.doc = snapshot()
        self.reply = review()
        self.calls = []
        g.atomic(self.root / g.POLICY, {"schema_version": g.SCHEMA, "enabled": True,
                                      "controller_sha256": "a" * 64, "typed_compiler_sha256": "c" * 64})

    def run_model(self, root, request, directory, fd):
        self.calls.append(copy.deepcopy(request))
        self.assertTrue((directory / "claim.json").exists())
        self.assertEqual(len(g.read_json(root / g.STATE)["reservations"]), len(self.calls))
        return {"status": "MODEL_RETURNED", "final_response": json.dumps(self.reply),
                "usage": {"estimated_cost_usd": .012, "api_calls": 1,
                          "input_tokens": 1200, "output_tokens": 200, "source": "Hermes_native_run_result"}}

    def tick(self, **kwargs):
        return g.tick(self.root, clock=lambda: self.now, loader=lambda *args: copy.deepcopy(self.doc),
                      runner=kwargs.get("runner", self.run_model), normalizer=lambda p: p["typed_mechanism_dag"])

    def consume(self):
        return g.consume_latest(self.root, program_sha256=self.doc["program_sha256"], input_digest=g.digest(self.doc))

    def test_delivery_policy_cannot_enable_without_final_program_controller_pins(self):
        candidate = g.read_json(HERE / "consumer_policy_candidate.json")
        self.assertFalse(candidate["enabled"])
        self.assertEqual(candidate["program_bindings"], [])
        candidate["enabled"] = True
        g.atomic(self.root / g.POLICY, candidate)
        with self.assertRaisesRegex(ValueError, "unpinned"):
            g.policy_for(self.root)

    def test_actual_receive_claim_review_receipt_consume_wait(self):
        result = self.tick()
        self.assertEqual(result["status"], "REVIEWED")
        receipt = self.consume()
        self.assertEqual(receipt["review"]["decision"], "WAIT")
        self.assertFalse(receipt["economic_promotion"])
        self.assertEqual(receipt["usage"]["estimated_cost_usd"], .012)
        self.assertIsNone(receipt["usage"]["actual_cost_usd"])
        self.assertEqual(g.stamp(receipt["reopen_at"]), self.now + timedelta(hours=12))

    def test_abstain_is_actual_review_not_failure_alias(self):
        self.reply["decision"] = "HONEST_ABSTAIN"
        self.tick()
        self.assertEqual(self.consume()["review"]["decision"], "HONEST_ABSTAIN")

    def engineering_fixture(self):
        self.doc["outcomes"] = {}
        self.doc["status"] = "WAIT_RESULT_CUSTODY_OR_REPAIR"
        self.doc["engineering_events"] = [{"task_id": "failed-predecessor", "trial_id": "carry",
            "evidence_sha256": "e" * 64, "engine_executed": False, "economic_observation": False,
            "review_required": True, "repair_state": "UNRESOLVED_REQUIRES_REVIEW",
            "classification": "VERIFIED_PRE_EXECUTION_TRANSPORT_REPAIR"}]
        self.reply["rationale"] = "Input download failed before engine execution. Existing frozen recovery owns repair."
        self.reply["evidence_citations"] = ["e" * 64]

    def test_engineering_failure_gets_actual_repair_review_without_economic_result(self):
        self.engineering_fixture()
        self.assertEqual(self.tick()["status"], "REVIEWED")
        receipt = self.consume()
        self.assertEqual(receipt["review_scope"], "ENGINEERING_REPAIR_NOT_ECONOMIC_REVIEW")
        self.assertEqual(receipt["review"]["decision"], "WAIT")
        self.assertEqual(self.tick()["status"], "UNCHANGED")
        self.assertEqual(len(self.calls), 1)
        claim = g.read_json(self.root / g.REPORTS / receipt["attempt_id"] / "claim.json")
        self.assertIn("failed-predecessor", claim["task_ids"])

    def test_engineering_failure_cannot_be_economic_abstain(self):
        self.engineering_fixture()
        self.reply["decision"] = "HONEST_ABSTAIN"
        self.assertEqual(self.tick()["status"], "INVALID_REVIEW_OUTPUT")
        self.assertIsNone(self.consume()["review"])

    def test_resolved_predecessor_waits_for_genuine_outcome_without_model_call(self):
        self.engineering_fixture()
        self.doc["status"] = "READY"
        self.doc["engineering_events"][0].update(
            review_required=False, repair_state="RESOLVED_BY_VERIFIED_FROZEN_SUCCESSOR")
        self.assertEqual(self.tick()["status"], "NO_REVIEWABLE_INPUT")
        self.assertEqual(self.calls, [])
        self.doc["outcomes"] = snapshot()["outcomes"]
        self.reply["evidence_citations"] = ["b" * 64]
        self.assertEqual(self.tick()["status"], "REVIEWED")
        self.assertEqual(len(self.calls), 1)

    def test_automatic_transport_recovery_does_not_spend_review_budget(self):
        self.engineering_fixture()
        self.doc["engineering_events"][0].update(
            review_required=False, repair_state="EXISTING_AUTOMATIC_RECOVERY_ACTIVE")
        for status in ("READY", "WAIT_IN_FLIGHT", "WAIT_TRANSPORT_RETRY_COOLDOWN"):
            self.doc["status"] = status
            self.assertEqual(self.tick()["status"], "NO_REVIEWABLE_INPUT")
        self.assertEqual(self.calls, [])

    def test_six_attempts_are_not_six_economic_trials(self):
        program = {"trials": [{"trial_id": "a"}, {"trial_id": "b"},
            {"trial_id": "c", "when": {"trial_id": "a", "class": "PRICE_RISK_DOMINATES"}},
            {"trial_id": "d", "when": {"trial_id": "a", "class": "COST_OR_CARRY_DOMINATES"}}],
            "budget": {"max_executions": 6}, "transport_retry_policy": {
                "schema_version": "pre_execution_transport_retry_v1", "max_retries_per_trial": 1}}
        self.assertEqual(g.development_budget(program)["max_economic_trials"], 3)
        program["transport_retry_policy"]["max_retries_per_trial"] = 2
        with self.assertRaisesRegex(ValueError, "attempt_vs_economic"):
            g.development_budget(program)
        program["transport_retry_policy"]["max_retries_per_trial"] = 1
        program["trials"].append({"trial_id": "unconditional_fourth"})
        with self.assertRaisesRegex(ValueError, "attempt_vs_economic"):
            g.development_budget(program)

    def test_duplicate_restart_no_call_or_state_write(self):
        self.tick()
        before = (self.root / g.STATE).read_bytes()
        self.now += timedelta(minutes=10)
        self.assertEqual(self.tick()["status"], "UNCHANGED")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(before, (self.root / g.STATE).read_bytes())

    def test_wait_deadline_automatically_reopens_once(self):
        self.tick()
        self.now += timedelta(hours=12)
        self.tick()
        self.assertEqual(self.calls[-1]["trigger"], "REOPEN_DEADLINE_REACHED")
        self.assertEqual(self.tick()["status"], "UNCHANGED")
        self.assertEqual(len(self.calls), 2)

    def test_semantic_change_triggers(self):
        self.tick()
        self.doc["status"] = "WAIT_RESULT_CUSTODY_OR_REPAIR"
        self.now += timedelta(minutes=10)
        self.tick()
        self.assertEqual(self.calls[-1]["trigger"], "SEMANTIC_STATE_CHANGE")

    def test_two_calls_daily_and_rolling_cap(self):
        self.tick()
        self.doc["status"] = "PROGRAM_COMPLETE"
        self.now += timedelta(minutes=10)
        self.tick()
        self.doc["status"] = "BUDGET_COMPLETE"
        self.assertEqual(self.tick()["status"], "BUDGET_WAIT")
        self.now += timedelta(days=1)
        self.assertTrue(self.tick()["model_called"])

    def test_no_program_or_inflight_no_calls(self):
        self.doc["outcomes"] = {}
        for status in ("WAIT_IN_FLIGHT", "READY"):
            self.doc["status"] = status
            self.assertFalse(self.tick()["model_called"])
        self.doc = None
        self.assertFalse(self.tick()["model_called"])

    def test_disabled_does_not_create_state(self):
        policy = g.read_json(self.root / g.POLICY)
        policy["enabled"] = False
        g.atomic(self.root / g.POLICY, policy)
        self.assertEqual(self.tick()["status"], "DISABLED")
        self.assertFalse((self.root / g.STATE).exists())

    def test_unpinned_controller_fails_before_call(self):
        policy = g.read_json(self.root / g.POLICY)
        policy["controller_sha256"] = "NOT_PINNED"
        g.atomic(self.root / g.POLICY, policy)
        with self.assertRaisesRegex(ValueError, "unpinned"):
            self.tick()
        self.assertFalse(self.calls)

    def test_timeout_budget_stays_spent_and_unknown_cost(self):
        self.tick(runner=lambda *args: {"status": "TIMEOUT", "usage": g.unknown_usage()})
        receipt = self.consume()
        self.assertEqual(receipt["status"], "TIMEOUT")
        self.assertIsNone(receipt["review"])
        self.assertIsNone(receipt["usage"]["estimated_cost_usd"])
        self.assertEqual(self.tick()["status"], "UNCHANGED")
        self.assertEqual(len(g.read_json(self.root / g.STATE)["reservations"]), 1)

    def test_runner_error_never_persists_exception_secret(self):
        def broken(*args):
            raise RuntimeError("SECRET_CREDENTIAL_SENTINEL")
        self.tick(runner=broken)
        self.assertNotIn("SECRET_CREDENTIAL_SENTINEL", json.dumps(self.consume()))

    def test_crash_after_model_response_recovers_without_new_call(self):
        def crash(root, request, directory, fd):
            packet = {"status": "MODEL_RETURNED", "final_response": json.dumps(self.reply),
                      "usage": {"source": "Hermes_native_run_result", "api_calls": 1, "input_tokens": 20, "output_tokens": 30}}
            g.atomic(directory / "model_result.json", packet, immutable=True)
            raise SystemExit("simulated power loss")
        with self.assertRaises(SystemExit):
            self.tick(runner=crash)
        self.assertEqual(self.tick()["status"], "RECOVERED")
        self.assertEqual(self.consume()["status"], "REVIEWED")
        self.assertFalse(self.calls)

    def test_crash_before_response_lease_then_unknown_not_retry(self):
        with self.assertRaises(SystemExit):
            self.tick(runner=lambda *args: (_ for _ in ()).throw(SystemExit()))
        self.assertEqual(self.tick()["status"], "RECOVERY_LEASE_WAIT")
        self.now += timedelta(seconds=331)
        self.assertEqual(self.tick()["status"], "RECOVERED")
        self.assertEqual(self.consume()["status"], "INTERRUPTED_OUTCOME_UNKNOWN")
        self.assertEqual(self.tick()["status"], "UNCHANGED")

    def test_crash_between_reservation_and_claim_reconstructs(self):
        original = g.atomic
        def crash(path, value, **kwargs):
            if path.name == "request.json":
                raise SystemExit()
            original(path, value, **kwargs)
        with patch.object(g, "atomic", crash), self.assertRaises(SystemExit):
            self.tick()
        self.now += timedelta(seconds=331)
        self.assertEqual(self.tick()["status"], "RECOVERED")
        self.assertEqual(self.consume()["status"], "INTERRUPTED_OUTCOME_UNKNOWN")

    def test_missing_or_corrupt_state_fails_closed(self):
        self.tick()
        (self.root / g.STATE).unlink()
        with self.assertRaisesRegex(ValueError, "state_missing"):
            self.tick()

    def test_concurrent_lock_prevents_second_call(self):
        path = (self.root / g.STATE).with_suffix(".lock")
        path.parent.mkdir(exist_ok=True)
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.tick()["status"], "BUSY")
        self.assertFalse(self.calls)

    def test_output_mutation_stale_revision_and_notification_not_accepted(self):
        self.tick()
        with self.assertRaisesRegex(ValueError, "current_hash"):
            g.consume_latest(self.root, program_sha256="c" * 64, input_digest=g.digest(self.doc))
        state = g.read_json(self.root / g.STATE)
        path = self.root / g.REPORTS / state["latest"]["attempt_id"] / "model_result.json"
        packet = g.read_json(path)
        packet["final_response"] = "delivery notification d786d873fc34 ACK"
        g.atomic(path, packet)
        with self.assertRaisesRegex(ValueError, "chain_invalid"):
            self.consume()

    def test_promotion_rejected(self):
        for decision in ("ACCEPTED", "PROMOTE", "LIVE_READY"):
            bad = review(decision)
            with self.assertRaisesRegex(ValueError, "promotion"):
                g.validate_review(bad, self.doc, lambda p: p)

    def test_invalid_review_persists_failed_not_wait(self):
        self.reply["evidence_citations"] = ["f" * 64]
        self.tick()
        self.assertEqual(self.consume()["status"], "INVALID_REVIEW_OUTPUT")
        self.assertIsNone(self.consume()["review"])

    def test_permanent_wait_and_fabricated_citation_rejected(self):
        for seconds in (None, 0, 100, 86401, True):
            bad = review()
            bad["reopen_after_seconds"] = seconds
            with self.assertRaises(ValueError):
                g.validate_review(bad, self.doc, lambda p: p)

    def test_proposal_reader_supplies_typed_development_only(self):
        self.reply["decision"] = "PROPOSE_DEVELOPMENT"
        self.reply["next_development_proposals"] = [proposal()]
        self.tick()
        output = g.proposals_for_existing_owner(self.root, program_sha256=self.doc["program_sha256"],
                                                 input_digest=g.digest(self.doc))
        self.assertEqual(output[0]["proposal_status"], "PROPOSED")
        self.assertFalse(output[0]["independent_mechanism_increment"])
        self.assertFalse((self.root / "14_ledgers/tasks.jsonl").exists())
        self.assertFalse((self.root / "14_ledgers/strategy_family_proposals.jsonl").exists())

    def test_no_executable_or_protected_proposal(self):
        for mutation in (lambda p: p.update(code="print(1)"),
                         lambda p: p["typed_mechanism_dag"]["signals"].append({"shell": "touch file"}),
                         lambda p: p.update(required_development_inputs=["sealed_oos"]),
                         lambda p: p.update(parent_trial_ids=["unknown"])):
            item = proposal()
            mutation(item)
            bad = review("PROPOSE_DEVELOPMENT")
            bad["next_development_proposals"] = [item]
            with self.assertRaises(ValueError):
                g.validate_review(bad, self.doc, lambda p: p["typed_mechanism_dag"])

    def test_duplicate_proposals_not_novelty(self):
        bad = review("PROPOSE_DEVELOPMENT")
        bad["next_development_proposals"] = [proposal(), proposal()]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            g.validate_review(bad, self.doc, lambda p: p["typed_mechanism_dag"])

    def test_oversized_context_no_reservation(self):
        self.doc["unexpected_large"] = "x" * g.MAX_INPUT
        with self.assertRaisesRegex(ValueError, "context_budget"):
            self.tick()
        self.assertFalse(self.calls)

    def test_nonfinite_and_actual_cost_never_invented(self):
        usage = g.safe_usage({"estimated_cost_usd": float("nan"), "actual_cost_usd": 55,
                              "api_calls": -1, "source": "claims_it_is_billed"})
        self.assertIsNone(usage["estimated_cost_usd"])
        self.assertIsNone(usage["actual_cost_usd"])
        self.assertIsNone(usage["api_calls"])

    def test_immutable_conflict(self):
        p = self.root / "sample.json"
        g.atomic(p, {"one": 1}, immutable=True)
        with self.assertRaises(ValueError):
            g.atomic(p, {"one": 2}, immutable=True)

    def test_real_subprocess_timeout_kills_process_group(self):
        runtime = self.root / "06_services/hermes/hermes-agent"
        runtime.mkdir(parents=True)
        directory = self.root / "attempt"
        directory.mkdir()
        real_popen = subprocess.Popen
        processes = []
        def spawn(command, **kwargs):
            process = real_popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
            processes.append(process)
            return process
        with (directory / "lock").open("a") as lock, patch.object(g.subprocess, "Popen", spawn), patch.object(g, "TIMEOUT", .1):
            result = g.hermes_runner(self.root, {}, directory, lock.fileno())
        self.assertEqual(result["status"], "TIMEOUT")
        self.assertEqual(processes[0].poll(), -9)

    def test_invalid_state_pointer_cannot_read_outside_reports(self):
        self.tick()
        state = g.read_json(self.root / g.STATE)
        state["latest"]["attempt_id"] = "../../protected"
        g.atomic(self.root / g.STATE, state)
        with self.assertRaisesRegex(ValueError, "pointer_identity"):
            self.consume()

    def test_first_actual_outcome_reviewed_before_program_finishes(self):
        self.doc["status"] = "READY"
        self.assertEqual(self.tick()["status"], "REVIEWED")

    def test_missing_native_usage_cannot_claim_reviewed(self):
        self.tick(runner=lambda *args: {"status": "MODEL_RETURNED", "final_response": json.dumps(self.reply), "usage": {}})
        self.assertEqual(self.consume()["status"], "NATIVE_USAGE_MISSING")


class NativeTests(unittest.TestCase):
    def test_api_adapter_bounds_no_tools_fresh_context_and_actual_usage(self):
        observed = {}
        class Agent:
            def __init__(self, **kwargs):
                observed.update(kwargs)
                self.tools = []
            def run_conversation(self, prompt):
                observed["prompt"] = prompt
                self.assertions()
                return {"completed": True, "final_response": json.dumps(review()),
                        "input_tokens": 20, "output_tokens": 30, "api_calls": 1}
            def assertions(self):
                assert self._persist_disabled and self._skip_mcp_refresh
                assert not self.compression_enabled
            def close(self):
                observed["closed"] = True
        choice = types.SimpleNamespace(provider="configured", model="configured", base_url=None, api_key=None)
        modules = {"hermes_cli.config": types.SimpleNamespace(load_config=lambda: {}),
                   "hermes_cli.oneshot": types.SimpleNamespace(_resolve_model_and_provider=lambda *a: choice),
                   "hermes_cli.runtime_provider": types.SimpleNamespace(resolve_runtime_provider=lambda **k: {}),
                   "run_agent": types.SimpleNamespace(AIAgent=Agent)}
        with patch.dict(sys.modules, modules):
            result = h.run_native({"snapshot": snapshot()})
        self.assertEqual(observed["max_iterations"], 8)
        self.assertEqual(observed["enabled_toolsets"], [])
        self.assertTrue(observed["skip_memory"] and observed["skip_context_files"] and observed["skip_background_review"])
        self.assertIsNone(observed["session_db"])
        self.assertIsNone(observed["fallback_model"])
        self.assertEqual(observed["run_budget_seconds"], 285)
        self.assertEqual(result["status"], "MODEL_RETURNED")
        self.assertEqual(result["usage"]["input_tokens"], 20)
        self.assertTrue(observed["closed"])

    def test_native_tool_leak_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "tool_isolation"):
            h.isolate(types.SimpleNamespace(tools=[{"name": "terminal"}]))

    def test_native_fallback_leak_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "fallback_isolation"):
            h.isolate(types.SimpleNamespace(tools=[], _fallback_chain=[{"provider": "unexpected"}]))

    def test_cron_plan_stays_paused_and_deduplicates(self):
        calls = []
        def create_job(*, paused, **kwargs):
            calls.append(kwargs)
            return {"id": "new", "enabled": False}
        jobs = types.SimpleNamespace(list_jobs=lambda **k: [], create_job=create_job)
        self.assertEqual(cron.register_paused(jobs)["status"], "CREATED_PAUSED")
        self.assertTrue(calls[0]["no_agent"])
        jobs.list_jobs = lambda **k: [{"id": "new", "name": cron.NAME,
                                      "script": cron.SCRIPT, "no_agent": True}]
        self.assertEqual(cron.register_paused(jobs)["status"], "EXISTS_UNCHANGED")
        self.assertEqual(len(calls), 1)

    def test_cron_refuses_unsafe_create_or_conflicting_existing_job(self):
        jobs = types.SimpleNamespace(list_jobs=lambda **k: [], create_job=lambda **kwargs: None)
        with self.assertRaisesRegex(ValueError, "paused_atomically"):
            cron.register_paused(jobs)
        jobs.list_jobs = lambda **k: [{"name": cron.NAME, "script": "old_direct_writer.py"}]
        with self.assertRaisesRegex(ValueError, "conflict"):
            cron.register_paused(jobs)


class MainControllerIntegrationTests(unittest.TestCase):
    # Exercise real Main's reader and real SQLite outbox with development-only fixtures.
    def setUp(self):
        ConsumerTests.setUp(self)
        source = HERE.parent / "candidate/research_program_controller.py"
        destination = self.root / "10_scripts/research_program_controller.py"
        destination.parent.mkdir()
        shutil.copy2(source, destination)
        self.dependency_pins = {}
        for filename in ("development_economic_interpretation.py", "research_program_recovery.py"):
            dependency = source.with_name(filename)
            if dependency.exists():
                shutil.copy2(dependency, destination.with_name(filename))
                self.dependency_pins[filename] = g.sha(dependency)
        self.controller = g.load_controller(self.root, {
            "controller_sha256": g.sha(destination), "controller_dependencies": self.dependency_pins})

    run_model = ConsumerTests.run_model
    tick = ConsumerTests.tick
    consume = ConsumerTests.consume

    def install_fixture(self):
        c = self.controller
        contract = {"fee_rate_per_leg": "0.001", "slippage": {"open_rate": "0.001", "close_rate": "0.001"},
                    "preregistered_stress": {"open_slippage_rate": "0.002", "close_slippage_rate": "0.002",
                                             "additional_fee_rate": "0.001", "adverse_funding_rate_once": "0.002"}}
        params = {"candidate_stage": "discovery", "research_only": True, "live_forbidden": True,
                  "dry_run_forbidden": True, "strategy_class": "Carry", "timerange": "20260401-20260701",
                  "require_trade_cashflows": True, "fee": .001, "slippage_assumption": .001,
                  "require_cashflow_worker_identity": {"version": "1.1.23.103", "package_hash": "p",
                       "source_hash": "s", "manifest_identity_hash": "m"},
                  "research_input_artifact": {"research_identity": "dev", "artifact_id": "dev", "artifact_version": "1",
                                              "bundle_sha256": "bundle", "manifest_sha256": "manifest"},
                  "execution_contract_sha256": "execution", "cashflow_evidence_contract": contract}
        payload = self.root / "04_reports/task.json"
        g.atomic(payload, {"task_id": "t1", "task_type": "freqtrade_min_backtest", "target_node": "local-01", "params": params})
        program = {"schema_version": c.SCHEMA, "program_id": "dev", "owner_contract": "mission",
                   "expires_at": "2099-01-01T00:00:00Z", "sample_class": g.SAMPLE,
                   "research_only": True, "no_real_funds": True, "no_automatic_promotion": True,
                   "budget": {"max_executions": 1, "max_task_seconds": 300},
                   "cost_model": {"fee_per_side": .001, "slippage_per_side": .001},
                   "review_consumer": "research_governance_consumer.consume_latest",
                   "trials": [{"trial_id": "carry", "experiment_kind": "BASELINE",
                               "independent_mechanism_increment": False,
                               "task_payload_path": "04_reports/task.json", "task_payload_sha256": g.sha(payload),
                               "research_identity": {"mechanism": "carry", "information_source": "funding",
                                  "intervention": "baseline", "window": "development", "cost_model": "cost"}}]}
        p = self.root / "04_reports/program.json"
        g.atomic(p, program)
        g.atomic(self.root / "09_configs/research_programs_v1.json", {
            "schema_version": "governed_research_program_registry_v1",
            "programs": [{"enabled": True, "path": "04_reports/program.json", "sha256": g.sha(p)}]})
        params.update(research_program_id="dev", research_program_trial_id="carry", research_program_sha256=c.digest(program))
        cash = {"schema": "cashflow_evidence_v1", "status": "VALID", "valid": True, "complete": True,
                "strategy": "Carry", "contract_sha256": c.digest(params["cashflow_evidence_contract"]),
                "contract": contract, "evidence_class": "development", "independent_acceptance": False,
                "oos_promotion_eligible": False, "live_trading_authorized": False,
                "native_profit_abs_tolerance": "0.0000001", "native_profit_total_abs": "-5",
                "trades": [{"fixture_trade": i} for i in range(2)],
                "transactions": [{"fixture_transaction": i} for i in range(10)],
                "errors": [], "reconciliation": {"all_trades_agree": True, "aggregate_agrees": True},
                "totals": {"price_pnl": "-5", "funding_pnl": "1", "fees": "1", "slippage_cost": "1",
                           "native_profit_abs": "-5", "net_after_slippage": "-6", "stress_net": "-9",
                           "open_notional": "500", "close_notional": "500", "stress_slippage_open": "1",
                           "stress_slippage_close": "1", "stress_additional_fee": "1", "stress_adverse_funding": "1"},
                "count": {"observed": 2, "declared": 2, "emitted": 2, "transactions": 10}}
        cash["canonical_sha256"] = c.digest(cash)
        evidence = {"task_id": "t1", "node_id": "local-01", "status_ok": True,
                    "structured_backtest_result": {"trade_cashflow_evidence": cash, "total_trades": 2, "profit_total_abs": -5},
                    "research_input_artifact": dict(params["research_input_artifact"], ok=True),
                    "deterministic_validator_metadata": {"runtime_audit_valid": True, "execution_contract_sha256": "execution"},
                    "timerange": params["timerange"], "external_fetch_allowed": False}
        ep = self.root / "03_evidence/inbox/development.json"
        g.atomic(ep, evidence)
        row = {"task_id": "t1", "evidence_type": "freqtrade_min_backtest", "stored_as": ep.name,
               "content_sha256": g.sha(ep), "producer_attestation": {
                   "attestation_status": "VERIFIED", "runtime_identity_match": True, "authenticated_scope": "node_bound",
                   "lineage": {"task_id": "t1", "claim_id": "c1"},
                   "runtime_identity": {"worker_version": "V1.1.23.103", "package_hash": "p", "source_hash": "s",
                                        "manifest_identity_hash": "m"}}}
        database = self.root / "14_ledgers/v8_canonical_core.sqlite3"
        database.parent.mkdir(exist_ok=True)
        with contextlib.closing(sqlite3.connect(database)) as db:
            db.execute("CREATE TABLE outbox (payload_json TEXT, ledger_path TEXT, commit_seq INTEGER, ordinal INTEGER)")
            for seq, status in ((1, "claimed"), (2, "completed")):
                task = {"task_id": "t1", "claim_id": "c1", "status": status, "params": params, "_v8_commit_seq": seq}
                db.execute("INSERT INTO outbox VALUES (?,?,?,0)", (json.dumps(task), str(self.root / "14_ledgers/tasks.jsonl"), seq))
            db.execute("INSERT INTO outbox VALUES (?,?,3,0)", (json.dumps(row), str(self.root / "14_ledgers/evidence_index.jsonl")))
            db.commit()
        policy = g.read_json(self.root / g.POLICY)
        policy["controller_sha256"] = g.sha(self.root / "10_scripts/research_program_controller.py")
        policy["controller_dependencies"] = self.dependency_pins
        policy["program_bindings"] = [{"program_id": program["program_id"], "program_sha256": g.sha(p)}]
        g.atomic(self.root / g.POLICY, policy)
        return policy

    def test_live_code_snapshot_actual_claim_and_cashflow_then_semantic_review(self):
        policy = self.install_fixture()
        self.doc = g.development_snapshot(self.root, policy)
        self.assertEqual(self.doc["status"], "BUDGET_COMPLETE")
        self.reply["evidence_citations"] = [self.doc["outcomes"]["carry"]["cashflow_sha256"]]
        self.tick()
        self.assertEqual(self.consume()["status"], "REVIEWED")

    def test_projection_timestamp_changes_do_not_trigger_model(self):
        policy = self.install_fixture()
        first = g.development_snapshot(self.root, policy)
        g.atomic(self.root / "14_ledgers/research_program_state.json", {"generated_at": "2099-01-01", "status": "FORGED"})
        second = g.development_snapshot(self.root, policy)
        self.assertEqual(g.digest(first), g.digest(second))

    def test_tampered_evidence_rejected_before_model(self):
        policy = self.install_fixture()
        g.atomic(self.root / "03_evidence/inbox/development.json", {"status_ok": True})
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            g.development_snapshot(self.root, policy)

    def test_protected_registry_rejected_before_any_evidence_read(self):
        policy = self.install_fixture()
        path = self.root / "04_reports/program.json"
        program = g.read_json(path)
        program["sample_class"] = "PROTECTED_OOS"
        g.atomic(path, program)
        registry = g.read_json(self.root / "09_configs/research_programs_v1.json")
        registry["programs"][0]["sha256"] = g.sha(path)
        g.atomic(self.root / "09_configs/research_programs_v1.json", registry)
        policy["program_bindings"][0]["program_sha256"] = g.sha(path)
        with self.assertRaisesRegex(ValueError, "development_boundary"):
            g.development_snapshot(self.root, policy)

    def test_external_consumer_binding_preserves_frozen_v4_spec(self):
        policy = self.install_fixture()
        before = (self.root / "04_reports/program.json").read_bytes()
        g.development_snapshot(self.root, policy)
        self.assertEqual(before, (self.root / "04_reports/program.json").read_bytes())
        policy["program_bindings"] = []
        with self.assertRaisesRegex(ValueError, "not_bound"):
            g.development_snapshot(self.root, policy)


if __name__ == "__main__":
    unittest.main(verbosity=2)
