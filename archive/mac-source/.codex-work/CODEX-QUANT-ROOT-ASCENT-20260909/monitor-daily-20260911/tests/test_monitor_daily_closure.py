import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
STAGE = BASE / "stage"
sys.path.insert(0, str(STAGE))
import operating_report as report
import reporting_snapshot as snapshot


def terminal_row(**changes):
    value = {
        "ledger": "tasks.jsonl",
        "task_id": snapshot.CONTROL_ATTEMPT_TASKS[0],
        "timestamp": "2026-09-10T16:35:11+00:00",
        "committed_at": "2026-09-10T16:35:26+00:00",
        "payload_sha256": "a" * 64,
        "commit_seq": 2865,
        "status": "expired",
        "claim_id": "claim-1",
        "target_node": "local-01",
        "research_program_id": "carry-v10",
        "result_status": "no_result_received",
        "engine_execution_proven": 0,
        "charged_attempts": 1,
        "automatic_retry_authorized": 0,
        "closure_reason": "lease expired with no result",
    }
    value.update(changes)
    return value


class ReportClosureTests(unittest.TestCase):
    def test_expired_claim_without_result_is_control_attempt_not_failure(self):
        events, active, gaps = snapshot.project_events([terminal_row()])
        self.assertEqual(active, [])
        self.assertEqual(gaps, [])
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["kind"], "control_attempt_without_result")
        self.assertEqual(event["classification"], "CONTROL_TRANSPORT_FAILURE_SUPPORTED")
        self.assertEqual(event["execution_state"], "UNKNOWN")
        self.assertFalse(event["economic_outcome"])

        end = snapshot.stamp("2026-09-10T22:00:00Z")
        data = {
            "schema_version": snapshot.SCHEMA,
            "report_id": snapshot.report_id(end),
            "window": snapshot.window_for(end),
            "source_observed_at": snapshot.iso(end + timedelta(hours=1)),
            "source_identity": "b" * 64,
            "source_watermarks": {},
            "coverage_complete": True,
            "events": events,
            "current_state": {"observed_at": snapshot.iso(end), "programs": [], "active_tasks": [],
                              "programs_source_at": "UNKNOWN"},
            "identities": {"root": {"version": "V9"}, "report_schema": snapshot.SCHEMA},
            "gaps": [],
        }
        projected = report.project_report(data, as_of=end, generated_at=end + timedelta(hours=1))
        self.assertEqual(projected["metrics"]["economic_runs"]["value"], 0)
        self.assertEqual(projected["metrics"]["engineering_failures"]["value"], 0)
        self.assertEqual(projected["metrics"]["control_attempts_without_result"]["value"], 1)
        text = report.render_markdown(projected)
        self.assertIn("执行状态 UNKNOWN", text)
        self.assertIn("不计经济执行", text)

    def test_result_presence_suppresses_no_result_projection(self):
        result = {"ledger": "results.jsonl", "task_id": snapshot.CONTROL_ATTEMPT_TASKS[0]}
        events, _, _ = snapshot.project_events([terminal_row(), result])
        self.assertFalse(any(event["kind"] == "control_attempt_without_result" for event in events))

    def test_terminal_control_projection_is_deterministic(self):
        first = snapshot.project_events([terminal_row()])[0]
        second = snapshot.project_events([copy.deepcopy(terminal_row())])[0]
        self.assertEqual(first, second)


class SentinelContractTests(unittest.TestCase):
    def test_sentinel_emits_dispatch_truth(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            state = root / "state.json"
            gate = root / "gate.py"
            state.write_text(json.dumps({
                "generated_at": "2026-09-11T01:20:02+00:00",
                "mode": "LOW_COST_WAIT", "reason": "NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY",
                "runtime_condition": "DURABLE_PROOF_PENDING",
                "research_supply": {"state": "HEALTHY_WAIT", "owner_attention_required": False,
                                    "next_action_kind": "CONTINUE_LOW_COST_OBSERVATION"},
                "worker_dispatch": {"local-01": {"dispatch_eligible": True, "decision": "ALLOW", "blockers": []}},
                "wake_contract": {},
            }))
            gate.write_text("#!/usr/bin/env python3\nimport sys\nprint(sys.argv[sys.argv.index('--text')+1])\n")
            gate.chmod(0o755)
            source = (STAGE / "worker_sleep_sentinel.sh").read_text()
            source = source.replace("STATE=/opt/quant-fabric/14_ledgers/autonomy_sleep_wake_state.json", f"STATE={state}")
            source = source.replace("GATE=/opt/quant-fabric/10_scripts/owner_attention_gate.py", f"GATE={gate}")
            source = source.replace("PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11", f"PY={sys.executable}")
            script = root / "sentinel.sh"
            script.write_text(source)
            script.chmod(0o755)
            output = subprocess.run([str(script)], text=True, capture_output=True, check=True).stdout
            self.assertIn("worker_dispatch_allowed=true", output)
            self.assertIn("worker_dispatch_decision=ALLOW", output)
            self.assertIn("worker_dispatch_blocker_count=0", output)


if __name__ == "__main__":
    unittest.main()
