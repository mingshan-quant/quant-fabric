"""Synthetic local roots only; no real market return, dispatch, key or grant."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
N = HERE.parent
M = N.parent
sys.path[:0] = [str(HERE), str(HERE / "dependencies"), str(N / "source/10_scripts"),
               str(N / "paired"), str(M / "continuation-20260913/publication113/worker-v113")]
import paired_research_contract as gate
import research_program_controller as controller
import qf_paired_calibration as core
import safe_task_ingestion as intake
import worker_dispatch_gate
import paired_program_runtime as recovery
from test_paired_calibration import bundle, pack, artifact


def raw(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


class Fixture:
    def __init__(self, root):
        self.root = root = root.resolve()
        self.now = datetime.now(timezone.utc)
        self.start = (self.now - timedelta(hours=1)).isoformat()
        self.end = (self.now + timedelta(hours=1)).isoformat()
        identity = {"mechanism": "SYNTHETIC_ACCOUNTING_NOT_RESEARCH", "information_source": "synthetic_only",
                    "intervention": "arithmetic_fixture", "window": "synthetic", "cost_model": "fixture_cost"}
        b = bundle()
        spec = json.loads(b["spec"]["content"])
        spec["semantic_identity"] = identity
        spec["semantic_sha256"] = controller.digest(identity)
        b["research"]["semantic_sha256"] = spec["semantic_sha256"]
        b["consumer_node"] = "local-01"
        b["spec"] = artifact(spec)
        self.bundle, pins = pack(b)
        self.write("10_scripts/qf_paired_calibration.py", (N / "paired/qf_paired_calibration.py").read_bytes())
        self.write("11_packages/research_artifacts/qf_research_artifact_synthetic.json", self.bundle)
        self.identity = {"version": "1.1.23.114", "source_hash": "2" * 64,
                         "package_hash": "3" * 64, "manifest_identity_hash": "4" * 64}
        self.task = {"task_type": gate.TASK_TYPE, "task_id": "SYNTHETIC-PAIR-TASK", "target_node": "local-01",
            "require_worker_version": "V1.1.23.114", "required_capabilities": [gate.CAPABILITY],
            "params": {"research_only": True, "live_forbidden": True, "dry_run_forbidden": True,
                "external_fetch_forbidden": True, "candidate_stage": "discovery", "timeout_seconds": 1800,
                "pair": b["market"]["contracts"][0]["pair"], "pairs": [c["pair"] for c in b["market"]["contracts"]],
                "fee": 0.0005, "slippage_assumption": 0.0005,
                "research_semantic_sha256": pins["semantic_sha256"],
                "require_cashflow_worker_identity": self.identity,
                "paired_input": {"url": "https://hub.invalid/api/research-artifact/qf_research_artifact_synthetic.json",
                                 "sha256": gate.sha(self.bundle), "bytes": len(self.bundle), "pins": pins},
                "paired_execution_contract": {"schema": gate.SCHEMA,
                    "engine_sha256": gate.sha((N / "paired/qf_paired_calibration.py").read_bytes()),
                    "allocation_id": "SYNTHETIC-ALLOCATION", "allocation_sha256": "5" * 64,
                    "reopen_sha256": "6" * 64, "max_executions": 1, "max_seconds": 1800,
                    "concurrency": 1, "model_calls": 0, "external_paid": 0, "automatic_retry": False}}}
        trial = {"trial_id": "paired", "experiment_kind": "EVALUATOR_CALIBRATION", "research_identity": identity,
                 "parent_lineage": "SYNTHETIC-OBSERVED-PARENT", "fresh_reason": "synthetic boundary testing only",
                 "independent_mechanism_increment": False, "depends_on": [],
                 "task_payload_path": "11_packages/research_programs/synthetic/task.json", "task_payload_sha256": "0" * 64}
        self.program = {"schema_version": controller.SCHEMA, "execution_task_type": gate.TASK_TYPE,
            "program_id": "SYNTHETIC-PAIRED-PROGRAM", "owner_contract": "SYNTHETIC-TEST-NO-REAL-GRANT",
            "expires_at": self.end, "research_only": True, "no_real_funds": True,
            "no_automatic_promotion": True, "sample_class": gate.SAMPLE,
            "budget": {"max_executions": 1, "max_task_seconds": 1800},
            "cost_model": {"fee_per_side": 0.0005, "slippage_per_side": 0.0005},
            "review_consumer": "SYNTHETIC TEST CONSUMER", "trials": [trial]}
        self.grant = b"SYNTHETIC FIXTURE ONLY. NOT AN ACTUAL OWNER GRANT.\n"
        self.write("04_reports/synthetic/OWNER_GRANT.txt", self.grant)
        self.program["owner_allocation"] = {"source": "04_reports/synthetic/OWNER_GRANT.txt", "sha256": gate.sha(self.grant)}
        self.allocation = {"authority": "OWNER_EXPLICIT_ONE_ATTEMPT_GRANT", "allocation_id": "SYNTHETIC-ALLOCATION",
            "allocation": 1, "execution_intent_sha256": gate.digest(gate.intent(self.task, self.program["program_id"])),
            "task_id": self.task["task_id"], "automatic_retries": 0, "max_task_seconds": 1800,
            "worker_concurrency": 1, "model_calls": 0, "new_external_paid_spend": 0, "real_funds": False,
            "granted_at": self.start, "expires_at": self.end, "owner_grant_sha256": gate.sha(self.grant)}
        self.reopen = {"decision": "REOPEN", "parent_lineage": trial["parent_lineage"], "fresh_reason": trial["fresh_reason"],
            "execution_intent_sha256": self.allocation["execution_intent_sha256"],
            "research_semantic_sha256": controller.digest(identity), "independent_mechanism_increment": False,
            "historical_evidence_preserved": True, "decided_at": self.start, "expires_at": self.end,
            "issued_by": "cloud-hub-01 / Hermes", "source_receipt": self.write("04_reports/synthetic/REOPEN_SOURCE.txt", b"SYNTHETIC REOPEN SOURCE NOT REAL GOVERNANCE\n")}
        self.write("11_packages/local-worker-client_windows_v1_manifest.json", {
            "worker_version": "V1.1.23.114", "source_hash": "2" * 64, "package_hash": "3" * 64})
        (root / "14_ledgers").mkdir(parents=True, exist_ok=True)
        self.refresh_authority()
        self.refresh_program()
        self.db = sqlite3.connect(root / "14_ledgers/v8_canonical_core.sqlite3")
        self.db.execute("CREATE TABLE outbox (commit_seq INTEGER, ordinal INTEGER, ledger_path TEXT, payload_json TEXT)")
        self.db.execute("CREATE TABLE commits (commit_seq INTEGER, created_at TEXT)")
        self.seq = 0

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = value if isinstance(value, bytes) else raw(value)
        path.write_bytes(data)
        return {"path": name, "sha256": gate.sha(data)}

    def refresh_authority(self):
        a = self.write("04_reports/synthetic/allocation.json", self.allocation)
        r = self.write("04_reports/synthetic/reopen.json", self.reopen)
        c = self.task["params"]["paired_execution_contract"]
        c.update(allocation_sha256=a["sha256"], reopen_sha256=r["sha256"])
        self.program["paired_governance"] = {"allocation": a, "reopen": r}

    def refresh_program(self, enabled=True):
        trial = self.program["trials"][0]
        trial["task_payload_sha256"] = self.write(trial["task_payload_path"], self.task)["sha256"]
        ref = self.write("11_packages/research_programs/synthetic/program.json", self.program)
        self.write("09_configs/research_programs_v1.json", {"schema_version": "governed_research_program_registry_v1", "programs": [dict(ref, enabled=enabled)]})

    def selection(self):
        return {"status": "READY", "trial": self.program["trials"][0],
                "research_semantic_sha256": controller.digest(self.program["trials"][0]["research_identity"])}

    def build(self):
        return controller.build_task(self.program, self.selection(), self.root)

    def append(self, ledger, payload):
        self.seq += 1
        self.db.execute("INSERT INTO commits VALUES (?,?)", (self.seq, self.now.isoformat()))
        self.db.execute("INSERT INTO outbox VALUES (?,0,?,?)", (self.seq, str(self.root / "14_ledgers" / ledger), raw(payload).decode()))
        self.db.commit()
        return self.seq

    def history(self, status="completed"):
        task = self.build()
        task.update(status="pending", timestamp=self.start)
        self.append("tasks.jsonl", task)
        claim = copy.deepcopy(task)
        claim.update(status="claimed", claim_id="SYNTHETIC-CLAIM", worker_generation="SYNTHETIC-GEN", timestamp=self.now.isoformat())
        self.append("tasks.jsonl", claim)
        latest = copy.deepcopy(claim)
        latest["status"] = status
        self.append("tasks.jsonl", latest)
        return latest, claim

    def evidence(self, task, claim, status="COMPLETED"):
        p = task["params"]; c = p["paired_execution_contract"]
        report = core.calculate(self.bundle, p["paired_input"]["pins"], deadline_monotonic=time.monotonic()+20) if status == "COMPLETED" else None
        if report:
            report["execution_binding_sha256"] = gate.digest(gate.execution_binding(task, claim))
            report["metering"] = {"scope": "paired_cli_process_only", "started_at": self.start, "ended_at": self.now.isoformat(),
                                 "wall_seconds": "0.2", "cpu_seconds": "0.1", "model_calls": 0,
                                 "market_source_requests": 0, "input_bytes": p["paired_input"]["bytes"]}
        ev = {"schema": "qf_paired_execution_evidence_v1", "task_id": task["task_id"], "node_id": "local-01",
            "status_ok": status == "COMPLETED", "result_status": "success" if report else "failed", "engine_started": True,
            "evidence_authority_class": gate.SAMPLE, "independent_mechanism_increment": False, "automatic_retry": False,
            "external_fetch_allowed": False, "execution_binding": {
                "schema": gate.SCHEMA, "claim": {"task_id": task["task_id"], "claim_id": claim["claim_id"], "worker_generation": claim["worker_generation"]},
                "input": p["paired_input"], "contract": c, "params_sha256": gate.digest(p),
                "runtime_identity": {"worker_version": self.identity["version"], "runtime_source_hash": self.identity["source_hash"],
                                     "package_hash": self.identity["package_hash"], "manifest_identity_hash": self.identity["manifest_identity_hash"]}},
            "paired_result": report, "result_sha256": gate.sha(core.canonical_bytes(report)) if report else None,
            "metering": {"wall_seconds": 1.0, "cpu_seconds": "0.1", "execution_attempts": 1,
                         "model_calls": 0, "external_paid_calls": 0, "market_source_requests": 0, "input_bytes": p["paired_input"]["bytes"]},
            "failure_reason": None if report else "SYNTHETIC_FAILURE"}
        return ev

    def receive(self, ev, task, claim, filename="synthetic-result.json"):
        ref = self.write("03_evidence/inbox/"+filename, ev)
        identity = task["params"]["require_cashflow_worker_identity"]
        row = {"task_id": task["task_id"], "node_id": "local-01", "evidence_type": task["task_type"],
               "stored_as": filename, "content_sha256": ref["sha256"], "evidence_id": "synthetic-evidence",
               "producer_attestation": {"attestation_status": "VERIFIED", "runtime_identity_match": True,
                   "authenticated_scope": "node_bound", "conflicts": [], "lineage": {"task_id": task["task_id"], "claim_id": claim["claim_id"]},
                   "runtime_identity": dict(identity, worker_version=identity["version"])}}
        self.append("evidence_index.jsonl", row)
        return row


class HubPairedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="qf-synthetic-paired-")
        self.f = Fixture(Path(self.tmp.name))

    def tearDown(self):
        self.f.db.close()
        self.tmp.cleanup()

    def assertRejected(self, action, pattern="paired_"):
        with self.assertRaisesRegex((ValueError, KeyError), pattern):
            action()

    def test_build_and_existing_intake_receive_exact_task(self):
        task = self.f.build()
        with patch.object(intake, "ROOT", self.f.root):
            intake.validate_task_semantics(task)
        self.assertEqual(task["task_type"], gate.TASK_TYPE)
        self.assertFalse(task["params"]["independent_mechanism_increment"])
        self.assertEqual(worker_dispatch_gate.classify_task_risk(gate.TASK_TYPE, {}), "RESEARCH_EXECUTION")

    def test_real_observer_selects_registered_task_without_dispatch(self):
        root = self.f.root
        with patch.object(controller, "ROOT", root), patch.object(controller, "REGISTRY", root/"09_configs/research_programs_v1.json"), patch.object(controller, "STATE", root/"14_ledgers/research_program_state.json"), patch.object(controller.resolve, "__defaults__", (root,)), patch.object(controller.build_task, "__defaults__", (root,)), patch.object(controller.program_runtime, "__defaults__", (root,)):
            candidate = controller.observer_candidate()
        self.assertEqual(candidate["planned_task"], self.f.build())
        self.assertEqual(self.f.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 0)

    def test_disabled_program_never_admitted(self):
        self.f.refresh_program(enabled=False)
        self.assertRejected(lambda: controller.validate_registered_task(self.f.build(), self.f.root), "registry_ambiguous")

    def test_no_program_never_admitted(self):
        self.assertRejected(lambda: controller.validate_registered_task(self.f.task, self.f.root), "registered_program_required")

    def test_no_allocation_fails(self):
        (self.f.root / "04_reports/synthetic/allocation.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.f.build()

    def test_no_reopen_fails(self):
        self.f.program.pop("paired_governance")
        self.assertRejected(self.f.build, "governance_receipts_required")

    def test_builder_self_declared_reopen_fails(self):
        self.f.reopen["issued_by"] = "Codex builder self-approval"
        self.f.refresh_authority(); self.f.refresh_program()
        self.assertRejected(self.f.build, "reopen_issuer")

    def test_missing_reopen_source_fails(self):
        self.f.reopen.pop("source_receipt")
        self.f.refresh_authority(); self.f.refresh_program()
        self.assertRejected(self.f.build, "reference_shape")

    def test_mutated_authority_source_fails(self):
        self.f.write("04_reports/synthetic/OWNER_GRANT.txt", b"CHANGED")
        self.assertRejected(self.f.build, "owner_source_binding")

    def test_expired_allocation_fails(self):
        self.f.allocation["expires_at"] = self.f.start
        self.f.refresh_authority(); self.f.refresh_program()
        self.assertRejected(self.f.build, "allocation_not_current")

    def test_reopen_wrong_lineage_fails(self):
        self.f.reopen["parent_lineage"] = "WRONG"
        self.f.refresh_authority(); self.f.refresh_program()
        self.assertRejected(self.f.build, "legal_reopen_scope")

    def test_wrong_hash_and_self_derived_pins_fail(self):
        self.f.task["params"]["paired_input"]["pins"]["semantic_sha256"] = "f"*64
        self.f.refresh_program()
        self.assertRejected(self.f.build, "task_pin_binding")

    def test_mutated_published_input_fails(self):
        self.f.write("11_packages/research_artifacts/qf_research_artifact_synthetic.json", b"{}")
        self.assertRejected(self.f.build, "published_input_hash_or_size")

    def test_mutated_engine_fails(self):
        self.f.write("10_scripts/qf_paired_calibration.py", b"print('wrong')")
        self.assertRejected(self.f.build, "hub_engine_identity")

    def test_missing_worker_hash_fails(self):
        self.f.task["params"]["require_cashflow_worker_identity"].pop("source_hash")
        self.f.refresh_program()
        self.assertRejected(self.f.build, "worker_identity_required")

    def test_model_funding_retry_and_concurrency_cannot_expand(self):
        for key, value in (("model_calls", 1), ("external_paid", 1), ("concurrency", 2), ("automatic_retry", True), ("max_executions", 2)):
            task = copy.deepcopy(self.f.task)
            task["params"]["paired_execution_contract"][key] = value
            self.assertRejected(lambda: gate.contract(task))

    def test_unfrozen_intake_parameter_fails(self):
        task = self.f.build(); task["params"]["secret_extra_override"] = True
        self.assertRejected(lambda: controller.validate_registered_task(task, self.f.root), "unfrozen_program_execution")

    def test_authenticated_result_recomputed_development_only(self):
        task, claim = self.f.history()
        self.f.receive(self.f.evidence(task, claim), task, claim)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "BUDGET_COMPLETE")
        r = refs["paired"]["development_interpretation"]
        self.assertTrue(r["recomputed"])
        self.assertEqual(r["classification"], gate.SAMPLE)
        self.assertFalse(r["formal_acceptance"])

    def test_unclaimed_result_never_recomputed(self):
        task = self.f.build(); task.update(status="completed", timestamp=self.f.start)
        self.f.append("tasks.jsonl", task)
        claim = dict(task, claim_id="FAKE", worker_generation="G")
        self.f.receive(self.f.evidence(task, claim), task, claim)
        with patch.object(core, "verify_report", side_effect=AssertionError("must not recompute")):
            self.assertRejected(lambda: controller.program_runtime(self.f.program, self.f.root), "authenticated_claim_binding")

    def test_wrong_runtime_before_recompute(self):
        task, claim = self.f.history()
        ev = self.f.evidence(task, claim)
        row = self.f.receive(ev, task, claim)
        row["producer_attestation"]["runtime_identity"]["source_hash"] = "f"*64
        self.f.db.execute("DELETE FROM outbox WHERE ledger_path LIKE '%evidence_index.jsonl'")
        self.f.db.commit(); self.f.append("evidence_index.jsonl", row)
        with patch.object(core, "verify_report", side_effect=AssertionError("must not recompute")):
            self.assertRejected(lambda: controller.program_runtime(self.f.program, self.f.root), "worker_identity_mismatch")

    def test_mutated_report_fails_recomputation(self):
        task, claim = self.f.history()
        ev = self.f.evidence(task, claim)
        ev["paired_result"]["result_sha256"] = "f"*64
        ev["result_sha256"] = gate.sha(core.canonical_bytes(ev["paired_result"]))
        self.f.receive(ev, task, claim)
        self.assertRejected(lambda: controller.program_runtime(self.f.program, self.f.root), "report_mismatch")

    def test_duplicate_received_body_single_outcome(self):
        task, claim = self.f.history()
        ev = self.f.evidence(task, claim)
        row = self.f.receive(ev, task, claim)
        first = controller.program_runtime(self.f.program, self.f.root)
        self.f.append("evidence_index.jsonl", row)
        second = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(first, second)
        self.assertEqual(len(second[1]), 1)

    def test_failed_and_timeout_settle_no_retry(self):
        task, claim = self.f.history(status="failed")
        self.f.receive(self.f.evidence(task, claim, "TIMEOUT"), task, claim)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "BUDGET_COMPLETE")
        self.assertFalse(state["automatic_retry"])
        self.assertEqual(refs["paired"]["development_interpretation"]["classification"], "ENGINEERING_FAILURE_NOT_ECONOMIC_REJECT")

    def test_terminal_missing_result_is_spent_not_implicit_retry(self):
        self.f.history(status="expired")
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "RESULT_RECOVERY_READY")
        self.assertFalse(state["automatic_retry"])

    def test_inflight_wait_and_restart_replay_identical(self):
        self.f.history(status="claimed")
        first = controller.program_runtime(self.f.program, self.f.root)
        second = controller.program_runtime(copy.deepcopy(self.f.program), self.f.root)
        self.assertEqual(first, second)
        self.assertEqual(first[0]["status"], "WAIT_IN_FLIGHT")

    def test_allocation_reuse_across_semantic_and_program_change_fails(self):
        task = self.f.build()
        task["params"].update(research_program_id="DIFFERENT", research_semantic_sha256="f"*64)
        task.update(status="completed", timestamp=self.f.start)
        self.f.append("tasks.jsonl", task)
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "ALLOCATION_ALREADY_USED")

    def test_second_claim_fails(self):
        task, claim = self.f.history()
        self.f.append("tasks.jsonl", dict(claim, claim_id="SECOND-CLAIM"))
        self.f.receive(self.f.evidence(task, claim), task, claim)
        self.assertRejected(lambda: controller.program_runtime(self.f.program, self.f.root), "original_claim_unique")

    def test_fake_native_export_does_not_count_as_pair(self):
        task, claim = self.f.history()
        row = self.f.receive(self.f.evidence(task, claim), task, claim)
        self.f.db.execute("DELETE FROM outbox WHERE ledger_path LIKE '%evidence_index.jsonl'")
        self.f.db.commit()
        row["evidence_type"] = "freqtrade_min_backtest"
        self.f.append("evidence_index.jsonl", row)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "RESULT_RECOVERY_READY")
        self.assertFalse(refs)

    def test_same_task_different_frozen_params_fails(self):
        task = self.f.build(); task["params"]["timeout_seconds"] = 1799
        self.assertRejected(lambda: controller.validate_registered_task(task, self.f.root), "parameter_mutation")

    def recovered_fixture(self, *, failed=False, publish=True):
        original, original_claim = self.f.history("expired")
        task = recovery.build_recovery(self.f.program, original, original_claim, self.f.root)
        controller.validate_registered_task(task, self.f.root)
        self.f.append("tasks.jsonl", dict(task, status="pending"))
        claim = dict(task, status="claimed", claim_id="NEW-MAINTENANCE-CLAIM", worker_generation="RESTARTED-GENERATION",
                     timestamp=self.f.now.isoformat())
        self.f.append("tasks.jsonl", claim)
        ev = self.f.evidence(original, original_claim, "TIMEOUT" if failed else "COMPLETED")
        ev.update(schema="qf_paired_result_recovery_evidence_v1", task_id=task["task_id"], task_type=gate.RECOVERY_TYPE,
                  original_task_id=original["task_id"], original_execution_binding=ev["execution_binding"],
                  recovery_claim={key: claim[key] for key in ("task_id", "claim_id", "worker_generation")},
                  economic_execution_performed=False, engine_started=False)
        ev["metering"].update(scope="original_attempt_metering_in_paired_result", wall_seconds=None, execution_attempts=0)
        if publish:
            self.f.receive(ev, task, claim)
        return original, original_claim, task, claim, ev

    def test_new_generation_recovery_consumes_original_once(self):
        original, original_claim, task, claim, ev = self.recovered_fixture()
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "BUDGET_COMPLETE")
        self.assertEqual(state["charged_attempts"], 1)
        self.assertEqual(refs["paired"]["task_id"], original["task_id"])
        self.assertEqual(refs["paired"]["claim_id"], original_claim["claim_id"])
        self.assertEqual(refs["paired"]["receipt_claim_id"], claim["claim_id"])
        self.assertNotEqual(refs["paired"]["claim_id"], refs["paired"]["receipt_claim_id"])
        self.assertEqual(refs["paired"]["development_interpretation"]["execution_budget_conformance"], "UNKNOWN_ORIGINAL_TOTAL_WALL")
        self.f.receive(ev, task, claim, "duplicate-recovery.json")
        self.assertEqual(controller.program_runtime(self.f.program, self.f.root), (state, refs))
        self.assertRejected(lambda: controller.validate_registered_task(task, self.f.root), "not_currently_admissible")

    def test_recovery_no_output_settles_without_economic_retry(self):
        self.recovered_fixture(failed=True)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "RESULT_RECOVERY_EXHAUSTED")
        self.assertEqual(state["charged_attempts"], 1)
        self.assertFalse(state["economic_retry"])
        self.assertFalse(refs)

    def test_recovery_inflight_and_terminal_missing_receipt_never_repeat(self):
        _, _, task, claim, _ = self.recovered_fixture(publish=False)
        self.assertEqual(controller.program_runtime(self.f.program, self.f.root)[0]["status"], "WAIT_RESULT_RECOVERY")
        self.assertRejected(lambda: controller.validate_registered_task(task, self.f.root), "not_currently_admissible")
        self.f.append("tasks.jsonl", dict(claim, status="expired"))
        self.assertEqual(controller.program_runtime(self.f.program, self.f.root)[0]["status"], "RESULT_RECOVERY_EXHAUSTED")

    def test_recovery_wrong_original_or_claim_fails(self):
        for key in ("original_task_id", "original_execution_binding", "execution_binding", "recovery_claim", "economic_execution_performed"):
            with self.subTest(key=key):
                # Exercise exact binding verifier; no fake authentication here.
                original, claim = self.f.history("expired") if key == "original_task_id" else (original, claim)
                maintenance = recovery.build_recovery(self.f.program, original, claim, self.f.root)
                ev = {"schema": "qf_paired_result_recovery_evidence_v1", "original_task_id": original["task_id"],
                      "original_execution_binding": gate.execution_binding(original, claim),
                      "execution_binding": gate.execution_binding(original, claim),
                      "recovery_claim": {k: claim[k] for k in ("task_id", "claim_id", "worker_generation")},
                      "economic_execution_performed": False}
                ev[key] = "WRONG"
                self.assertRejected(lambda: recovery.consume_recovery(ev, maintenance, claim, original, claim,
                    self.f.program, self.f.program["trials"][0], self.f.root, time.monotonic()+10), "recovery_receipt_binding")

    def test_original_claim_authority_after_expiry_but_no_new_execution(self):
        # Freeze a short synthetic grant BEFORE admission; never change its hash.
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=0.2)).isoformat()
        self.f.allocation["expires_at"] = self.f.reopen["expires_at"] = self.f.program["expires_at"] = expiry
        self.f.refresh_authority(); self.f.refresh_program()
        task, claim = self.f.history("expired")
        ev = self.f.evidence(task, claim)
        time.sleep(0.21)
        self.assertRejected(self.f.build, "allocation_not_current")
        self.f.receive(ev, task, claim)
        state, refs = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "BUDGET_COMPLETE")
        self.assertTrue(refs["paired"]["development_interpretation"]["recomputed"])

    def test_expired_program_recovery_intake_uses_original_valid_claim(self):
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=0.2)).isoformat()
        self.f.allocation["expires_at"] = self.f.reopen["expires_at"] = self.f.program["expires_at"] = expiry
        self.f.refresh_authority(); self.f.refresh_program()
        original, claim = self.f.history("expired")
        task = recovery.build_recovery(self.f.program, original, claim, self.f.root)
        time.sleep(0.21)
        controller.validate_registered_task(task, self.f.root)
        self.assertRejected(lambda: controller.validate_registered_task(original, self.f.root), "program_expired")

    def test_unclaimed_terminal_never_offers_recovery(self):
        task = self.f.build()
        self.f.append("tasks.jsonl", dict(task, status="expired"))
        state, _ = controller.program_runtime(self.f.program, self.f.root)
        self.assertEqual(state["status"], "BUDGET_COMPLETE_RESULT_CUSTODY_GAP")

    def test_one_recovery_existing_observer_and_intake_normalization(self):
        original, claim = self.f.history("expired")
        root = self.f.root
        with patch.object(controller, "ROOT", root), patch.object(controller, "REGISTRY", root/"09_configs/research_programs_v1.json"), patch.object(controller, "STATE", root/"14_ledgers/research_program_state.json"), patch.object(controller.resolve, "__defaults__", (root,)), patch.object(controller.canonical_program_rows, "__defaults__", (root,)), patch.object(controller.program_runtime, "__defaults__", (root,)):
            candidate = controller.observer_candidate()
        task = candidate["planned_task"]
        self.assertEqual(task["task_type"], gate.RECOVERY_TYPE)
        self.assertEqual(task["task_id"], recovery.recovery_id(original, claim))
        self.assertNotIn("lease_token", task["params"]["original_task"])
        self.assertNotIn("research_program_id", task["params"])
        with patch.object(intake, "ROOT", root), patch.object(intake, "active_hot_lane", return_value=None), patch.object(intake, "evaluate_worker_dispatch", return_value={"dispatch_eligible": True, "blockers": []}) as dispatch:
            normalized = intake.normalize_task(task, "synthetic-only", False)
            self.assertEqual(normalized["params"], task["params"])
            self.assertTrue(dispatch.call_args_list[0].kwargs["require_idle"])
        self.assertEqual(worker_dispatch_gate.classify_task_risk(gate.RECOVERY_TYPE, {}), "RECOVERY_SAFE")

    def test_recovery_mutated_frozen_params_refused(self):
        original, claim = self.f.history("expired")
        task = recovery.build_recovery(self.f.program, original, claim, self.f.root)
        task["params"]["original_task"]["params"]["paired_input"]["sha256"] = "0" * 64
        self.assertRejected(lambda: controller.validate_registered_task(task, self.f.root), "recovery_contract_mutation")

    def test_duplicate_body_only_one_core_verification_and_deadline(self):
        task, claim = self.f.history()
        ev = self.f.evidence(task, claim)
        self.f.receive(ev, task, claim)
        self.f.receive(ev, task, claim, "duplicate.json")
        with patch.object(core, "verify_report", wraps=core.verify_report) as verify:
            controller.program_runtime(self.f.program, self.f.root, deadline_monotonic=time.monotonic()+5)
            self.assertEqual(verify.call_count, 1)
        self.assertRejected(lambda: controller.program_runtime(self.f.program, self.f.root,
            deadline_monotonic=time.monotonic()-1), "runtime_deadline")


if __name__ == "__main__":
    unittest.main(verbosity=2)
