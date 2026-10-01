import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


MODULE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(MODULE_DIR))
import profit_evidence_orchestrator as orchestrator


NOW = datetime.now(timezone.utc).isoformat()
CANDIDATE_ID = "cross_asset_funding_oi_price_divergence_reversal_v1"
ARTIFACT = "a" * 64
CONTRACT = "b" * 64


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def append_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        ledger = root / "14_ledgers"
        reports = root / "04_reports"
        for path in (ledger, reports):
            path.mkdir(parents=True, exist_ok=True)
        orchestrator.ROOT = root
        orchestrator.LEDGER = ledger
        orchestrator.REPORTS = reports
        orchestrator.TASKS = ledger / "tasks.jsonl"
        orchestrator.RESULTS = ledger / "results.jsonl"
        orchestrator.CONTINUITY = ledger / "futures_data_continuity_state.json"
        orchestrator.CONTINUITY_LEDGER = ledger / "futures_data_continuity_ledger.jsonl"
        orchestrator.CANDIDATE_STATE = ledger / "strategy_family_candidate_state.json"
        orchestrator.NODE_STATE = ledger / "latest_node_state.json"
        orchestrator.AUDIT = ledger / "self_audit_actions.jsonl"
        orchestrator.STATE = ledger / "profit_evidence_orchestration_state.json"
        orchestrator.REPORT = reports / "profit_evidence_orchestration_latest.json"

    def tearDown(self):
        self.temp.cleanup()

    def candidate(self, *, gate=False, dispatch=False, stage="DISCOVERY_DATA_CONTINUITY_ENGINEERING_REPAIR"):
        return {
            "candidate_id": CANDIDATE_ID,
            "candidate_stage": "data_continuity_repair",
            "stage": stage,
            "dispatch_ready": dispatch,
            "artifact_sha256": ARTIFACT,
            "contract_sha256_actual": CONTRACT,
            "artifact_sha256_actual": ARTIFACT,
            "artifact_path": "/candidate.py",
            "contract_path": "/candidate.contract.json",
            "timerange": "20250601-20260829",
            "windows": {"discovery": "20250601-20260829"},
            "state_fingerprint": "state-a",
            "wait_reason": "futures_data_continuity_incomplete:ohlcv,mark,funding",
            "continuity_proof": {
                "source_task_id": "repair-1",
                "continuity_fingerprint": "fp-a",
                "continuity_gate_passed": gate,
                "component_pass": {"ohlcv": gate, "mark": gate, "funding": gate},
            },
            "data_requirements": {"data_pairs": ["BNB/USDT:USDT"], "informative_pairs": []},
            "required_worker_capabilities": [],
        }

    def write_fixture(self, *, candidate=True, continuity=None, task_status="partial", failure="futures_data_continuity_incomplete:ohlcv"):
        rows = [self.candidate()] if candidate else []
        write_json(orchestrator.CANDIDATE_STATE, {"candidates": rows})
        continuity = continuity or {
            "candidate_id": CANDIDATE_ID,
            "task_id": "repair-1",
            "strategy_artifact_sha256": ARTIFACT,
            "strategy_contract_sha256": CONTRACT,
            "timerange": "20250601-20260829",
            "continuity_fingerprint": "fp-a",
            "evidence_sha256": "ev-a",
            "continuity_gate_passed": False,
            "evidence_file_verified": True,
            "failure_reason": failure,
            "component_pass": {"ohlcv": False, "mark": False, "funding": False},
            "components": {
                "ohlcv": {"actual": 1, "expected": 2, "missing": 1, "target_sha256": "data-a"},
            },
        }
        write_json(orchestrator.CONTINUITY, continuity)
        append_jsonl(orchestrator.CONTINUITY_LEDGER, [continuity])
        task = {
            "event": "task_created",
            "task_id": "repair-1",
            "status": task_status,
            "timestamp": NOW,
            "created_at": NOW,
            "failure_reason": failure,
            "params": {
                "candidate_id": CANDIDATE_ID,
                "candidate_stage": "data_continuity_repair",
                "strategy_artifact_sha256": ARTIFACT,
                "strategy_contract_sha256": CONTRACT,
                "timerange": "20250601-20260829",
                "continuity_fingerprint": "fp-a",
            },
        }
        append_jsonl(orchestrator.TASKS, [task])
        append_jsonl(orchestrator.RESULTS, [{"task_id": "repair-1", "status": task_status, "failure_reason": failure, "timestamp": NOW}])
        write_json(orchestrator.NODE_STATE, {"workers": {"local-01": {"updated_at": NOW, "identity_conflict": False}}})

    def test_unchanged_blocker_does_not_reopen(self):
        self.write_fixture()
        state = orchestrator.reconcile(write=False)
        self.assertEqual(state["resume_requests"], [])
        self.assertEqual(state["lineages"][0]["decision"], "WAIT_NO_CHANGE")

    def test_readiness_change_emits_one_deterministic_request(self):
        self.write_fixture()
        changed = json.loads(orchestrator.CONTINUITY.read_text())
        changed.update({"continuity_fingerprint": "fp-b", "evidence_sha256": "ev-b"})
        write_json(orchestrator.CONTINUITY, changed)
        state = orchestrator.reconcile(write=False)
        self.assertEqual(len(state["resume_requests"]), 1)
        request = state["resume_requests"][0]
        self.assertEqual(request["candidate"], "bnb_strategy_family_data_continuity")
        self.assertEqual(request["reopen_of_task_id"], "repair-1")
        self.assertEqual(request["orchestration_readiness_fingerprint"], state["lineages"][0]["current_readiness_fingerprint"])
        task = {
            "task_id": request["task_id"],
            "status": "pending",
            "timestamp": NOW,
            "params": {
                "candidate_id": CANDIDATE_ID,
                "candidate_stage": "data_continuity_repair",
                "orchestration_readiness_fingerprint": request["orchestration_readiness_fingerprint"],
            },
        }
        append_jsonl(orchestrator.TASKS, [task])
        second = orchestrator.reconcile(write=False)
        self.assertEqual(second["resume_requests"], [])

    def test_active_task_suppresses_reopen(self):
        self.write_fixture()
        changed = json.loads(orchestrator.CONTINUITY.read_text())
        changed["continuity_fingerprint"] = "fp-b"
        write_json(orchestrator.CONTINUITY, changed)
        append_jsonl(orchestrator.TASKS, [{
            "task_id": "repair-active",
            "status": "running",
            "timestamp": NOW,
            "params": {
                "candidate_id": CANDIDATE_ID,
                "candidate_stage": "data_continuity_repair",
                "strategy_artifact_sha256": ARTIFACT,
                "strategy_contract_sha256": CONTRACT,
                "timerange": "20250601-20260829",
            },
        }])
        state = orchestrator.reconcile(write=False)
        self.assertEqual(state["resume_requests"], [])
        self.assertEqual(state["lineages"][0]["decision"], "ACTIVE")

    def test_candidate_zero_preserves_historical_lineage(self):
        self.write_fixture(candidate=False)
        state = orchestrator.reconcile(write=False)
        self.assertEqual(state["counts"]["lineage_count"], 1)
        self.assertEqual(state["lineages"][0]["decision"], "WAIT_NO_CONTRACT")

    def test_economic_terminal_is_not_reopened(self):
        self.write_fixture()
        current = json.loads(orchestrator.CANDIDATE_STATE.read_text())
        current["candidates"][0]["stage"] = "COLD_ARCHIVE_DISCOVERY_REJECT"
        current["candidates"][0]["wait_reason"] = "negative_net_pnl"
        write_json(orchestrator.CANDIDATE_STATE, current)
        state = orchestrator.reconcile(write=False)
        self.assertEqual(state["resume_requests"], [])
        self.assertEqual(state["lineages"][0]["decision"], "TERMINAL")

    def test_recovered_continuity_delegates_to_normal_engine(self):
        self.write_fixture()
        current = json.loads(orchestrator.CANDIDATE_STATE.read_text())
        current["candidates"][0]["dispatch_ready"] = False
        write_json(orchestrator.CANDIDATE_STATE, current)
        changed = json.loads(orchestrator.CONTINUITY.read_text())
        changed.update({
            "continuity_fingerprint": "fp-b",
            "continuity_gate_passed": True,
            "failure_reason": "",
            "component_pass": {"ohlcv": True, "mark": True, "funding": True},
        })
        write_json(orchestrator.CONTINUITY, changed)
        state = orchestrator.reconcile(write=False)
        self.assertEqual(state["resume_requests"], [])
        self.assertEqual(state["lineages"][0]["decision"], "NORMAL_CANDIDATE_ENGINE")

    def test_worker_recovery_is_a_real_trigger(self):
        self.write_fixture(failure="worker_lost")
        write_json(orchestrator.STATE, {"worker": {"healthy": False}, "lineages": []})
        state = orchestrator.reconcile(write=False)
        self.assertEqual(len(state["resume_requests"]), 1)
        self.assertEqual(state["resume_requests"][0]["recovery_trigger"], "worker_recovered_after_environmental_failure")

    def test_static_worker_health_does_not_repeat_recovery(self):
        self.write_fixture(failure="worker_lost")
        write_json(orchestrator.STATE, {"worker": {"healthy": False}, "lineages": []})
        first = orchestrator.reconcile(write=True)
        second = orchestrator.reconcile(write=False)
        self.assertEqual(len(first["resume_requests"]), 1)
        self.assertEqual(second["resume_requests"], [])

    def test_artifact_revision_reuses_admitted_logical_lineage(self):
        self.write_fixture()
        current = json.loads(orchestrator.CANDIDATE_STATE.read_text())
        current["candidates"][0].update({
            "artifact_sha256": "c" * 64,
            "artifact_sha256_actual": "c" * 64,
            "contract_sha256_actual": "d" * 64,
        })
        write_json(orchestrator.CANDIDATE_STATE, current)
        state = orchestrator.reconcile(write=False)
        self.assertEqual(len(state["resume_requests"]), 1)
        request = state["resume_requests"][0]
        self.assertEqual(request["artifact_sha256_actual"], "c" * 64)
        self.assertEqual(request["contract_sha256_actual"], "d" * 64)
        self.assertEqual(request["reopen_of_task_id"], "repair-1")
        current_lineage = next(
            row for row in state["lineages"]
            if row["lineage_key"] == orchestrator._lineage_from_candidate(current["candidates"][0])[0]
        )
        self.assertEqual(current_lineage["decision"], "REOPEN_AND_ENQUEUE")
        self.assertTrue(current_lineage["predecessor_lineage_key"])

    def test_watchdog_audit_is_idempotent(self):
        self.write_fixture()
        future = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=2)
        first = orchestrator.reconcile(write=True, now=future)
        second = orchestrator.reconcile(write=True, now=future)
        self.assertEqual(first["counts"]["watchdog_due_count"], 1)
        self.assertEqual(second["counts"]["watchdog_due_count"], 1)
        audit_rows = [
            json.loads(line)
            for line in orchestrator.AUDIT.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        watchdog_rows = [
            row for row in audit_rows
            if row.get("action_type") == "PROFIT_EVIDENCE_PRODUCTION_ROOT_AUDIT"
        ]
        self.assertEqual(len(watchdog_rows), 1)

    def test_heartbeat_age_does_not_change_readiness_projection(self):
        self.write_fixture()
        first = orchestrator.reconcile(
            write=False,
            now=datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc),
        )
        second = orchestrator.reconcile(
            write=False,
            now=datetime(2026, 9, 1, 0, 0, 1, tzinfo=timezone.utc),
        )
        self.assertEqual(first["state_fingerprint"], second["state_fingerprint"])


if __name__ == "__main__":
    unittest.main()
