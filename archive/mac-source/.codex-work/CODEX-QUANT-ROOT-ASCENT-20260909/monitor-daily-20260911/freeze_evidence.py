"""Freeze the monitor/report correction evidence without changing canonical state."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

ROOT = Path("/opt/quant-fabric")
MISSION = ROOT / "04_reports/CODEX-QUANT-ROOT-ASCENT-20260909"
HERE = MISSION / "monitor-daily-20260911"
REPORT = ROOT / "04_reports/operating_daily/qf-daily-20260911-bj0600"
ALERTS = ROOT / "09_configs/hermes/cron/output/563b243b25f1"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_once(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != raw:
            raise RuntimeError("FROZEN_CONFLICT:" + str(path))
        return
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()


def selected_worker():
    data = json.loads((ROOT / "14_ledgers/latest_node_state.json").read_bytes())
    worker = (data.get("workers") or data).get("local-01") or {}
    state = json.loads((ROOT / "14_ledgers/autonomy_sleep_wake_state.json").read_bytes())
    gate = (state.get("worker_dispatch") or {}).get("local-01") or {}
    return {
        "observed_at": state.get("generated_at"), "heartbeat_at": worker.get("timestamp"),
        "worker_version": worker.get("worker_version"), "generation": worker.get("worker_generation"),
        "startup_owner": worker.get("startup_owner"), "current_task": worker.get("current_task"),
        "dispatch_decision": gate.get("decision"), "dispatch_eligible": gate.get("dispatch_eligible"),
        "dispatch_blockers": gate.get("blockers"), "durable_autonomy_status": gate.get("durable_autonomy_status"),
        "risk_policy": gate.get("risk_policy"), "runtime_condition": state.get("runtime_condition"),
        "mode": state.get("mode"), "reason": state.get("reason"),
    }


def task_timeline():
    connection = sqlite3.connect(ROOT / "14_ledgers/v8_canonical_core.sqlite3")
    task_id = "root-ascent-20260909-v10-calendar-control-001"
    query = """SELECT o.commit_seq,c.created_at,json_extract(o.payload_json,'$.status'),
        json_extract(o.payload_json,'$.claimed_at'),json_extract(o.payload_json,'$.running_at'),
        json_extract(o.payload_json,'$.stale_at'),json_extract(o.payload_json,'$.result_status'),
        json_extract(o.payload_json,'$.engine_execution_proven'),json_extract(o.payload_json,'$.claim_id'),
        o.payload_sha256 FROM outbox o JOIN commits c USING(commit_seq)
        WHERE json_extract(o.payload_json,'$.task_id')=? ORDER BY o.commit_seq,o.ordinal"""
    rows = []
    for row in connection.execute(query, (task_id,)):
        rows.append(dict(zip(["commit_seq", "committed_at", "status", "claimed_at", "running_at", "stale_at",
                              "result_status", "engine_execution_proven", "claim_id", "payload_sha256"], row)))
    connection.close()
    return rows


def main():
    generated = datetime.now(timezone.utc).isoformat()
    transition = sorted(HERE.glob("transition-*/receipt.json"))[-1]
    alert_names = ["2026-09-11_01-13-08.md", "2026-09-11_01-44-22.md", "2026-09-11_02-15-34.md",
                   "2026-09-11_02-46-45.md", "2026-09-11_03-46-48.md", "2026-09-11_04-16-57.md",
                   "2026-09-11_04-47-59.md"]
    alerts = [{"path": str(ALERTS / name), "sha256": sha(ALERTS / name)} for name in alert_names]
    ledger_rows = []
    for line in (ROOT / "14_ledgers/owner_attention_delivery.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row.get("job_id") == "worker-sleep-sentinel" and "2026-09-10T17:00" <= row.get("timestamp", "") <= "2026-09-11T01:40":
            ledger_rows.append({key: row.get(key) for key in ["timestamp", "severity", "action", "reason",
                                  "normalized_fingerprint", "runtime_condition", "worker_dispatch_allowed",
                                  "worker_dispatch_decision", "worker_dispatch_blocker_count", "receiver",
                                  "owner_action_required"]})
    alert_evidence = {
        "schema_version": "monitor_event_reconstruction_v1", "generated_at": generated,
        "worker": selected_worker(), "source_alerts": alerts, "decision_rows": ledger_rows,
        "finding": {
            "old_fault_recurrence_proven": False,
            "first_alert": "DURABLE_PROOF_PENDING was treated as owner attention although dispatch was allowed",
            "second_alert": "a brief disconnect returned to the same nonblocking proof-pending state and was emitted as a changed attention state",
            "current_classification": "NORMAL_WAIT_WITH_INTERNAL_DURABLE_PROOF_DEBT",
            "receiver": "existing owner_attention_gate and worker heartbeat/dispatch monitors",
            "actual_handling": "nonblocking proof debt suppressed; true disconnect retains two-observation confirmation; errors remain visible",
        },
        "monitor_cadence": {
            "autonomy_projection": "10 minutes", "owner_sentinel": "30 minutes",
            "worker_package_defaults_only_not_proven_effective_config": {"heartbeat_seconds": 60, "task_poll_seconds": 30},
            "disconnect_confirmation": "two fresh sentinel observations or 35 minutes",
            "inflight": "lease/attempt/generation/fence, not idle heartbeat cadence",
        },
    }
    write_once(HERE / "alert-reconstruction.json", alert_evidence)

    report_v1 = json.loads((REPORT / "revisions/0001.json").read_bytes())
    report_v2 = json.loads((REPORT / "revisions/0002.json").read_bytes())
    correction = json.loads((HERE / "correction_delivery_receipt.json").read_bytes())
    daily = {
        "schema_version": "daily_report_reconciliation_v1", "generated_at": generated,
        "window": report_v2["window"], "report_id": report_v2["report_id"],
        "revision_1": {"json_sha256": sha(REPORT / "revisions/0001.json"),
                       "markdown_sha256": sha(REPORT / "revisions/0001.md"),
                       "source_identity": report_v1["source_identity"], "preserved": True},
        "revision_2": {"json_sha256": sha(REPORT / "revisions/0002.json"),
                       "markdown_sha256": sha(REPORT / "revisions/0002.md"),
                       "source_identity": report_v2["source_identity"], "current_pointer_sha256": sha(REPORT / "current.json")},
        "metrics": report_v2["metrics"],
        "control_attempts": [row for row in report_v2["changes"] if row["kind"] == "control_attempt_without_result"],
        "task_timeline": task_timeline(),
        "original_delivery": {"sha256": sha(REPORT / "delivery.json"), "status": json.loads((REPORT / "delivery.json").read_bytes()).get("status")},
        "correction_delivery": correction,
        "interpretation": "economic_runs=0 and engineering_failures=0 remain correct under actual-termination semantics; one claimed/expired/no-result control attempt is now separately visible with execution UNKNOWN",
    }
    write_once(HERE / "first-daily-report-reconciliation.json", daily)

    files = {}
    for relative in ["10_scripts/worker_sleep_sentinel.sh", "10_scripts/owner_attention_gate.py",
                     "10_scripts/reporting_snapshot.py", "10_scripts/operating_report.py"]:
        files[relative] = {"sha256": sha(ROOT / relative)}
    delivery = {
        "schema_version": "quant_root_ascent_monitor_daily_builder_delivery_v1",
        "task_id": "CODEX-QUANT-ROOT-ASCENT-20260909", "continuation": "monitor-daily-20260911",
        "generated_at": generated, "status": "DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE",
        "builder": "OpenAI Codex", "independent_acceptor": "cloud-hub-01/Hermes",
        "contract_receipt": {"drive_file_id": "1hnKRuAHw6iUbkkVzaw3Q_YLPILd6VXWs",
                             "content_sha256": "ac8a9c4ba106a66513c805b07e94552ff067d4f8f83504c736e04d4a35df2c00",
                             "utf8_bytes": 7236, "modified_at": "2026-09-11T01:11:04.777Z"},
        "fresh_worker": selected_worker(), "alert_evidence": {"path": "alert-reconstruction.json", "sha256": sha(HERE / "alert-reconstruction.json")},
        "daily_reconciliation": {"path": "first-daily-report-reconciliation.json", "sha256": sha(HERE / "first-daily-report-reconciliation.json")},
        "changes": files, "deployment_receipt": {"path": str(transition), "sha256": sha(transition)},
        "builder_tests": {"passed": 107, "failed": 0, "path": "evidence/TEST_OUTPUT.txt", "sha256": sha(HERE / "evidence/TEST_OUTPUT.txt")},
        "rollback": {"isolated_restore": "PASS", "preimage": str(transition.parent / "preimage"), "service_restart": False},
        "economic": {"new_economic_runs": 0, "new_economic_evidence": 0, "verified_positive": 0,
                     "forward_candidate": 0, "live_small": "NOT_READY", "research_rerun": False},
        "boundaries": {"root_changed": False, "scheduler_changed": False, "canonical_writer_changed": False,
                       "new_budget_or_task": False, "builder_self_accepted": False},
        "acceptance": {"status": "REQUIRED_NOT_RUN", "reason": "native approval session remains stopped pending explicit Owner Mac availability confirmation"},
    }
    write_once(HERE / "builder_delivery.json", delivery)
    acceptance = {
        "schema_version": "quant_root_ascent_monitor_daily_independent_acceptance_package_v1",
        "task_id": delivery["task_id"], "delivery_path": str(HERE / "builder_delivery.json"),
        "delivery_sha256": sha(HERE / "builder_delivery.json"), "builder": "OpenAI Codex",
        "acceptor": "cloud-hub-01/Hermes", "acceptance_status": "NOT_RUN",
        "entrypoint_status": "STOPPED_DO_NOT_RESTART_UNTIL_OWNER_CONFIRMS_MAC_AVAILABILITY",
        "required_checks": [
            "recompute live and preimage hashes and bind exact revision",
            "replay proof-pending allowed, blocked, disconnect-confirmation, recovery and true-error cases",
            "verify revision 1 is preserved and revision 2 reports one control attempt without changing economic or engineering-termination totals",
            "verify one correction transport receipt without treating transport acceptance as end-delivery proof",
            "verify Worker remains dispatch-eligible and no economic task was created or rerun",
            "exercise isolated rollback and current report readback",
        ],
        "frozen_inputs": {"alert": delivery["alert_evidence"], "daily": delivery["daily_reconciliation"],
                          "deployment": delivery["deployment_receipt"], "tests": delivery["builder_tests"]},
        "forbidden": ["builder self-accept", "economic promotion", "restart stopped approval without Owner Mac availability"],
    }
    write_once(HERE / "independent_acceptance_package.json", acceptance)
    source_record = {
        "schema_version": "knowledge_source_record_v1", "recorded_at": generated,
        "builder_delivery": {"path": str(HERE / "builder_delivery.json"), "sha256": sha(HERE / "builder_delivery.json")},
        "daily_report": {"path": str(REPORT / "revisions/0002.json"), "sha256": sha(REPORT / "revisions/0002.json")},
        "alert_reconstruction": {"path": str(HERE / "alert-reconstruction.json"), "sha256": sha(HERE / "alert-reconstruction.json")},
        "economic_delta": 0, "canonical": False,
    }
    knowledge_dir = MISSION / "knowledge-closure-20260911-monitor-daily"
    write_once(knowledge_dir / "source-reference.json", source_record)
    coordination = {
        "schema_version": "knowledge_coordination_record_v1", "recorded_at": generated,
        "actual_next_receiver": "cloud-hub-01/Hermes native independent acceptance",
        "receiver_status": "STOPPED_PENDING_OWNER_MAC_AVAILABILITY_CONFIRMATION",
        "owner_action": "confirm Mac availability once for the existing native approval prompt",
        "economic_task_or_budget_created": False, "current_worker_dispatch_eligible": delivery["fresh_worker"]["dispatch_eligible"],
    }
    write_once(knowledge_dir / "coordination.json", coordination)

    manifest_items = []
    for path in sorted([HERE / "builder_delivery.json", HERE / "independent_acceptance_package.json",
                        HERE / "alert-reconstruction.json", HERE / "first-daily-report-reconciliation.json",
                        HERE / "deployment-plan.json", HERE / "evidence/TEST_OUTPUT.txt",
                        HERE / "correction_delivery_intent.json", HERE / "correction_delivery_receipt.json",
                        knowledge_dir / "source-reference.json", knowledge_dir / "coordination.json"]):
        manifest_items.append({"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size})
    write_once(HERE / "manifest.json", {"schema_version": "monitor_daily_manifest_v1", "generated_at": generated,
                                        "items": manifest_items, "canonical": False, "independent_acceptance": False})
    print(json.dumps({"builder_delivery_sha256": sha(HERE / "builder_delivery.json"),
                      "acceptance_package_sha256": sha(HERE / "independent_acceptance_package.json"),
                      "manifest_sha256": sha(HERE / "manifest.json"),
                      "source_record_sha256": sha(knowledge_dir / "source-reference.json"),
                      "coordination_sha256": sha(knowledge_dir / "coordination.json")}))


if __name__ == "__main__":
    main()
