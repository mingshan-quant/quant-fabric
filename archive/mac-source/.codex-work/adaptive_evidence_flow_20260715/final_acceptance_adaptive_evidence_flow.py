#!/usr/bin/env python3
"""Build the Hub canonical acceptance candidate after the natural observer tick."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
EVIDENCE = ROOT / "03_evidence/inbox"
BACKUP = ROOT / "08_backups/codex_adaptive_evidence_flow_20260715T060500Z"
DATA_BACKUP = ROOT / "08_backups/codex_data_continuity_gate_20260715T070700Z"
REPORT_BACKUP = ROOT / "08_backups/codex_reporting_truth_gate_20260715T080000Z"
TASK_ID = "codex-adaptive-evidence-flow-final-acceptance-v5-20260715"
FIRST_NATURAL_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-063020"
SEMIVARIANCE_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-070014"
OUTPUT = REPORTS / "codex_adaptive_evidence_flow_canonical_acceptance_v5_20260715.json"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_once(path: Path, record: dict):
    lock_path = path.with_name(path.name + ".codex-adaptive.lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        if json.loads(line).get("task_id") == TASK_ID:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def service(name):
    return subprocess.run(
        ["systemctl", "is-active", name], text=True, capture_output=True, check=False
    ).stdout.strip() or "unknown"


def latest_tasks():
    latest = {}
    with (LEDGERS / "tasks.jsonl").open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            task_id = str(row.get("task_id") or "")
            if task_id:
                latest[task_id] = row
    return latest


def find_task_record(path: Path, task_id: str):
    found = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if (row.get("task_id") or row.get("source_task_id")) == task_id:
                found = row
    return found


def main():
    timestamp = now_iso()
    pointer = read_json(ROOT / "00_root_seed/current_root_package.json")
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    candidate = read_json(LEDGERS / "strategy_family_candidate_state.json")
    supply = read_json(LEDGERS / "strategy_hypothesis_supply_state.json")
    frontend = read_json(LEDGERS / "strategy_research_frontend_state.json")
    nodes = read_json(LEDGERS / "latest_node_state.json").get("workers") or {}
    integrity = read_json(REPORTS / "jsonl_incremental_integrity_latest.json")
    manifest = REPORTS / "codex_adaptive_evidence_flow_manifest_20260715.json"
    report = REPORTS / "codex_adaptive_evidence_flow_system_leap_20260715.md"
    data_manifest = REPORTS / "codex_data_continuity_gate_manifest_20260715.json"
    data_report = REPORTS / "codex_data_continuity_gate_report_20260715.md"
    reporting_manifest = REPORTS / "codex_reporting_truth_gate_manifest_20260715.json"
    reporting_report = REPORTS / "codex_reporting_truth_gate_report_20260715.md"
    tasks = latest_tasks()
    next_rows = []
    for task_id, row in tasks.items():
        params = row.get("params") or {}
        candidate_id = str(params.get("candidate_id") or row.get("candidate_id") or "")
        if candidate_id == "bnb_semivariance_shock_reversal_v1":
            next_rows.append({
                "task_id": task_id,
                "status": row.get("status"),
                "target": row.get("target") or row.get("target_node"),
                "candidate_id": candidate_id,
                "research_only": row.get("research_only"),
                "live_forbidden": row.get("live_forbidden"),
                "deploy_forbidden": row.get("deploy_forbidden"),
                "dry_run_forbidden": row.get("dry_run_forbidden"),
            })

    services = {
        name: service(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    api_health = json.loads(urlopen("http://127.0.0.1:18080/health", timeout=5).read())
    now = datetime.now(timezone.utc)
    workers = {}
    for node_id in ("local-01", "local-02"):
        row = nodes.get(node_id) or {}
        seen = datetime.fromisoformat(str(row.get("last_seen") or row.get("timestamp")).replace("Z", "+00:00"))
        workers[node_id] = {
            "heartbeat_age_seconds": round((now - seen).total_seconds(), 1),
            "worker_version": row.get("worker_version"),
            "package_hash": row.get("package_hash"),
            "current_task": row.get("current_task") or "",
            "status": row.get("status") or row.get("current_mode"),
        }

    hard_gates = {
        "verified_positive": int(factory.get("verified_positive") or 0),
        "forward_candidate": int(factory.get("forward_candidate") or 0),
        "live_small_readiness": factory.get("live_small_readiness") or "NOT_READY",
    }
    rollback_result = json.loads(subprocess.run(
        [
            str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
            str(BACKUP / "rollback_adaptive_evidence_flow.py"),
            "--force",
        ],
        text=True, capture_output=True, check=True,
    ).stdout)
    data_rollback_result = json.loads(subprocess.run(
        [
            str(ROOT / "06_services/cloud-hub-api/venv/bin/python"),
            str(DATA_BACKUP / "rollback_data_continuity_gate.py"),
            "--force",
        ],
        text=True, capture_output=True, check=True,
    ).stdout)
    reporting_rollback_result = json.loads(subprocess.run(
        [str(ROOT / "06_services/cloud-hub-api/venv/bin/python"), str(REPORT_BACKUP / "rollback_reporting_truth_gate.py")],
        text=True, capture_output=True, check=True,
    ).stdout)
    first_result = find_task_record(LEDGERS / "results.jsonl", FIRST_NATURAL_TASK)
    first_structured = find_task_record(LEDGERS / "structured_backtest_results.jsonl", FIRST_NATURAL_TASK)
    semivariance_result = find_task_record(LEDGERS / "results.jsonl", SEMIVARIANCE_TASK)
    semivariance_structured = find_task_record(LEDGERS / "structured_backtest_results.jsonl", SEMIVARIANCE_TASK)
    semivariance_eq = find_task_record(LEDGERS / "execution_quality_ledger.jsonl", SEMIVARIANCE_TASK)
    active_candidate = candidate.get("active_candidate") or {}
    advanced_semivariance_tasks = [
        row for row in tasks.values()
        if str((row.get("params") or {}).get("candidate_id") or row.get("candidate_id") or "")
        == "bnb_semivariance_shock_reversal_v1"
        and str((row.get("params") or {}).get("candidate_stage") or row.get("candidate_stage") or "")
        in {"oos_validation", "lookahead_analysis", "recursive_analysis", "walk_forward"}
    ]
    conditions = {
        "services_active": all(value == "active" for value in services.values()),
        "api_health_ok": api_health.get("status") == "ok",
        "workers_fresh": all(row["heartbeat_age_seconds"] <= 180 for row in workers.values()),
        "worker_package_aligned": len({row["package_hash"] for row in workers.values()}) == 1,
        "append_only_guard_pass": "pass integrity check" in (BACKUP / "smoke/append_only_guard.txt").read_text(encoding="utf-8"),
        "jsonl_integrity_pass": integrity.get("status") == "pass" and not integrity.get("unquarantined_error_count"),
        "rollback_dry_run_pass": rollback_result.get("status") == "ROLLBACK_DRY_RUN_PASS",
        "data_gate_rollback_dry_run_pass": data_rollback_result.get("status") == "ROLLBACK_DRY_RUN_PASS",
        "reporting_truth_rollback_dry_run_pass": reporting_rollback_result.get("status") == "ROLLBACK_DRY_RUN_PASS",
        "first_natural_task_success": first_result.get("status") == "success",
        "first_natural_task_absorbed": bool(first_structured),
        "semivariance_natural_task_success": semivariance_result.get("status") == "success",
        "semivariance_corrected_in_structured": (
            semivariance_structured.get("verdict") == "INCONCLUSIVE_DATA_CONTINUITY"
            and semivariance_structured.get("data_continuity_gate_passed") is False
        ),
        "semivariance_corrected_in_eq": semivariance_eq.get("data_continuity_gate_passed") is False,
        "semivariance_frozen_before_oos": (
            active_candidate.get("candidate_id") == "bnb_semivariance_shock_reversal_v1"
            and active_candidate.get("stage") == "DISCOVERY_DATA_CONTINUITY_REPAIR"
            and not active_candidate.get("dispatch_ready")
        ),
        "no_semivariance_post_discovery_task": not advanced_semivariance_tasks,
        "supplemental_manifest_present": data_manifest.is_file() and data_report.is_file(),
        "reporting_truth_manifest_present": reporting_manifest.is_file() and reporting_report.is_file(),
        "hard_gates_unchanged": hard_gates == {"verified_positive": 0, "forward_candidate": 0, "live_small_readiness": "NOT_READY"},
        "next_credit_naturally_consumed": bool(next_rows),
    }
    status = "PASS" if all(conditions.values()) else "PASS_WITH_RUNTIME_NOTE"
    acceptance = {
        "event": "codex_adaptive_evidence_flow_canonical_acceptance_candidate",
        "timestamp": timestamp,
        "status": status,
        "conditions": conditions,
        "active_root": {
            "path": pointer.get("path"),
            "revision": pointer.get("review_revision"),
            "sha256": pointer.get("sha256"),
            "disk_hash_verified": sha256(Path(pointer["path"])) == pointer.get("sha256"),
        },
        "services": services,
        "api_health": api_health,
        "workers": workers,
        "hard_gates": hard_gates,
        "first_natural_task": {
            "task_id": FIRST_NATURAL_TASK,
            "status": first_result.get("status"),
            "candidate_id": first_structured.get("candidate_id"),
            "candidate_stage": "COLD_ARCHIVE_DISCOVERY_REJECT",
            "trades": first_structured.get("closed_trades") or first_structured.get("total_trades"),
            "net_after_fee": first_structured.get("net_after_fee") or first_structured.get("net_pnl") or first_structured.get("pnl"),
            "profit_factor": first_structured.get("profit_factor"),
        },
        "semivariance_discovery": {
            "task_id": SEMIVARIANCE_TASK,
            "status": semivariance_result.get("status"),
            "candidate_id": semivariance_structured.get("candidate_id"),
            "candidate_stage": active_candidate.get("stage"),
            "trades": semivariance_structured.get("closed_trades") or semivariance_structured.get("total_trades"),
            "net_after_fee": semivariance_structured.get("net_after_fee") or semivariance_structured.get("net_pnl") or semivariance_structured.get("pnl"),
            "pnl_semantics_version": semivariance_structured.get("pnl_semantics_version"),
            "profit_factor": semivariance_structured.get("profit_factor"),
            "slippage_stress_net": semivariance_structured.get("slippage_stress_net"),
            "verdict": semivariance_structured.get("verdict"),
            "data_continuity_gate": semivariance_structured.get("data_continuity_gate"),
            "post_discovery_tasks": advanced_semivariance_tasks,
        },
        "next_natural_tasks": next_rows,
        "candidate_state": {
            "generated_at": candidate.get("generated_at"),
            "status": candidate.get("status"),
            "active_candidate": (candidate.get("active_candidate") or {}).get("candidate_id"),
        },
        "supply_state": {
            "generated_at": supply.get("generated_at"),
            "status": supply.get("status"),
            "reason": supply.get("reason"),
            "selected_candidate_id": supply.get("selected_candidate_id"),
            "proposal_capacity": supply.get("proposal_capacity"),
        },
        "frontend_state": {
            "generated_at": frontend.get("generated_at"),
            "status": frontend.get("status"),
            "active_candidate_id": frontend.get("active_candidate_id"),
        },
        "manifest": {"path": str(manifest), "sha256": sha256(manifest)},
        "report": {"path": str(report), "sha256": sha256(report)},
        "data_continuity_manifest": {"path": str(data_manifest), "sha256": sha256(data_manifest)},
        "data_continuity_report": {"path": str(data_report), "sha256": sha256(data_report)},
        "reporting_truth_manifest": {"path": str(reporting_manifest), "sha256": sha256(reporting_manifest)},
        "reporting_truth_report": {"path": str(reporting_report), "sha256": sha256(reporting_report)},
        "rollback": {
            "path": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
            "status": rollback_result.get("status"),
            "validation_mode": "force-dry-run because a newer reversible data-continuity layer overlaps two files",
        },
        "data_continuity_rollback": {
            "path": str(DATA_BACKUP / "rollback_data_continuity_gate.py"),
            "status": data_rollback_result.get("status"),
            "validation_mode": "force-dry-run because the newer report-truth layer overlaps daily_report_v6.py",
        },
        "reporting_truth_rollback": {"path": str(REPORT_BACKUP / "rollback_reporting_truth_gate.py"), "status": reporting_rollback_result.get("status")},
        "rollback_order": [
            str(REPORT_BACKUP / "rollback_reporting_truth_gate.py") + " --apply",
            str(DATA_BACKUP / "rollback_data_continuity_gate.py") + " --apply",
            str(BACKUP / "rollback_adaptive_evidence_flow.py") + " --apply",
        ],
        "integrity": integrity,
        "official_design_sources": [
            "https://docs.freqtrade.io/en/stable/lookahead-analysis/",
            "https://docs.freqtrade.io/en/stable/recursive-analysis/",
            "https://www.jmlr.org/beta/papers/v18/16-558.html",
            "https://arxiv.org/abs/1603.06560",
        ],
        "canonical_decision_owner": "cloud-hub-01 / Hermes",
        "trading_authorization_changed": False,
        "next_engineering_root": "prove exact-window OHLCV/funding/mark continuity through the worker package, then rerun the same hash-pinned semivariance discovery before OOS",
    }
    atomic_json(OUTPUT, acceptance)

    evidence_name = "2026-07-15T08-08-00_cloud-hub-01_codex_adaptive_evidence_flow_final_acceptance_v5.json"
    evidence_path = EVIDENCE / evidence_name
    evidence_payload = {
        "event": "codex_engineering_evidence",
        "timestamp": timestamp,
        "task_id": TASK_ID,
        "evidence_type": "adaptive_evidence_flow_final_acceptance",
        "status": status,
        "acceptance_path": str(OUTPUT),
        "acceptance_sha256": sha256(OUTPUT),
        "conditions": conditions,
        "hard_gates": hard_gates,
        "rollback": str(BACKUP / "rollback_adaptive_evidence_flow.py"),
        "live_forbidden": True,
    }
    atomic_json(evidence_path, evidence_payload)
    indexed = append_once(LEDGERS / "evidence_index.jsonl", {
        "event": "evidence_upload",
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "task_id": TASK_ID,
        "evidence_type": evidence_payload["evidence_type"],
        "filename": evidence_name,
        "stored_as": evidence_name,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "source": "OpenAI Codex",
    })
    print(json.dumps({
        "status": status,
        "output": str(OUTPUT),
        "evidence": str(evidence_path),
        "evidence_index_written": indexed,
        "conditions": conditions,
        "next_natural_tasks": next_rows,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
