#!/usr/bin/env python3
"""Finalize the futures data-continuity gate with reversible evidence."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/codex_data_continuity_gate_20260715T070700Z"
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
EVIDENCE = ROOT / "03_evidence/inbox"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
TASK_ID = "codex-data-continuity-gate-20260715"
SEMIVARIANCE_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260715-070014"
MANIFEST = REPORTS / "codex_data_continuity_gate_manifest_20260715.json"
REPORT = REPORTS / "codex_data_continuity_gate_report_20260715.md"
EVIDENCE_NAME = "2026-07-15T07-25-00_cloud-hub-01_codex_data_continuity_gate.json"
SCRIPT_NAMES = (
    "strategy_family_candidate_engine.py",
    "evidence_index_bnb_min_backtest_absorber.py",
    "daily_report_v6.py",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(value)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def atomic_json(path: Path, value) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def append_once(path: Path, key: str, value: str, record: dict) -> bool:
    lock_path = path.with_name(path.name + ".codex-data-continuity.lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if path.exists():
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    try:
                        if str(json.loads(line).get(key) or "") == value:
                            return False
                    except json.JSONDecodeError:
                        continue
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


def latest_jsonl(path: Path, task_id: str) -> dict:
    found = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(row.get("task_id") or row.get("source_task_id") or "") == task_id:
                found = row
    return found


def service_state(name: str) -> str:
    return subprocess.run(
        ["systemctl", "is-active", name], text=True, capture_output=True, check=False
    ).stdout.strip() or "unknown"


def main() -> int:
    generated_at = now_iso()
    smoke_dir = BACKUP / "smoke"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    restore_dir = BACKUP / "restore_drill"
    restore_dir.mkdir(parents=True, exist_ok=True)

    changed_files = []
    compile_rows = []
    restore_rows = []
    for name in SCRIPT_NAMES:
        target = ROOT / "10_scripts" / name
        preimage = BACKUP / "preimage" / name
        py_compile.compile(str(target), doraise=True)
        changed_files.append({
            "path": str(target),
            "preimage": str(preimage),
            "pre_sha256": sha256(preimage),
            "post_sha256": sha256(target),
            "post_size_bytes": target.stat().st_size,
        })
        compile_rows.append({"path": str(target), "status": "PASS"})
        restored = restore_dir / name
        shutil.copy2(preimage, restored)
        py_compile.compile(str(restored), doraise=True)
        restore_rows.append({
            "path": str(restored),
            "sha256": sha256(restored),
            "expected_sha256": sha256(preimage),
            "status": "PASS" if sha256(restored) == sha256(preimage) else "FAIL",
        })
    atomic_json(smoke_dir / "py_compile.json", compile_rows)
    atomic_json(smoke_dir / "restore_drill.json", restore_rows)

    idempotency_run = subprocess.run(
        [str(PYTHON), str(ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py")],
        text=True,
        capture_output=True,
        check=True,
    )
    idempotency = json.loads(idempotency_run.stdout)
    atomic_json(smoke_dir / "production_absorber_idempotency.json", idempotency)

    candidate_run = subprocess.run(
        [str(PYTHON), str(ROOT / "10_scripts/strategy_family_candidate_engine.py"), "--dry-run"],
        text=True,
        capture_output=True,
        check=True,
    )
    candidate_dry_run = json.loads(candidate_run.stdout)
    atomic_json(smoke_dir / "candidate_engine_dry_run.json", candidate_dry_run)

    structured = latest_jsonl(LEDGERS / "structured_backtest_results.jsonl", SEMIVARIANCE_TASK)
    eq = latest_jsonl(LEDGERS / "execution_quality_ledger.jsonl", SEMIVARIANCE_TASK)
    candidate = read_json(LEDGERS / "strategy_family_candidate_state.json")
    active = candidate.get("active_candidate") if isinstance(candidate.get("active_candidate"), dict) else {}
    factory = read_json(LEDGERS / "bnb_factory_state.json")
    root_pointer = read_json(ROOT / "00_root_seed/current_root_package.json")
    root_path = Path(root_pointer["path"])
    hard_gates = {
        "verified_positive": int(factory.get("verified_positive") or 0),
        "forward_candidate": int(factory.get("forward_candidate") or 0),
        "live_small_readiness": factory.get("live_small_readiness") or "NOT_READY",
    }
    conditions = {
        "correction_is_latest_structured_record": structured.get("verdict") == "INCONCLUSIVE_DATA_CONTINUITY",
        "structured_data_continuity_failed": structured.get("data_continuity_gate_passed") is False,
        "execution_quality_data_continuity_failed": eq.get("data_continuity_gate_passed") is False,
        "correction_supersedes_positive_record": bool(structured.get("supersedes_bnb_min_backtest_absorption_key")),
        "candidate_frozen_before_oos": active.get("stage") == "DISCOVERY_DATA_CONTINUITY_REPAIR",
        "candidate_focus_is_latest_semivariance": active.get("candidate_id") == "bnb_semivariance_shock_reversal_v1",
        "candidate_not_dispatchable": not bool(active.get("dispatch_ready")),
        "absorber_idempotent": idempotency.get("absorbed_count") == 0,
        "restore_drill_pass": all(row["status"] == "PASS" for row in restore_rows),
        "active_root_hash_unchanged": sha256(root_path) == root_pointer.get("sha256"),
        "trading_hard_gates_unchanged": hard_gates == {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        },
    }
    if not all(conditions.values()):
        raise SystemExit("DATA_CONTINUITY_FINALIZATION_CONDITION_FAILED:" + json.dumps(conditions, sort_keys=True))

    services = {
        name: service_state(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        )
    }
    manifest = {
        "schema_version": "codex_data_continuity_gate_manifest_v1",
        "generated_at": generated_at,
        "task_id": TASK_ID,
        "status": "APPLIED_AND_SMOKED",
        "changed_files": changed_files,
        "preimage_complete": all(Path(row["preimage"]).exists() for row in changed_files),
        "active_root": {
            "path": str(root_path),
            "version": root_pointer.get("version"),
            "revision": root_pointer.get("review_revision"),
            "sha256": root_pointer.get("sha256"),
            "changed": False,
        },
        "semantic_change": {
            "before": "positive discovery could remain promotion-eligible despite worker-reported candle fill and absent funding/mark history",
            "after": "append-only correction marks evidence inconclusive and freezes OOS until OHLCV/funding/mark continuity is proven",
            "version": "futures_data_continuity_gate_v1",
        },
        "semivariance_evidence": {
            "task_id": SEMIVARIANCE_TASK,
            "candidate_id": structured.get("candidate_id"),
            "net_after_fee": structured.get("net_after_fee"),
            "profit_factor": structured.get("profit_factor"),
            "slippage_stress_net": structured.get("slippage_stress_net"),
            "total_trades": structured.get("total_trades") or structured.get("closed_trades"),
            "verdict": structured.get("verdict"),
            "data_continuity_gate": structured.get("data_continuity_gate"),
        },
        "conditions": conditions,
        "services": services,
        "smoke": {
            "isolated_fixture": str(smoke_dir / "isolated_correction.json"),
            "production_idempotency": str(smoke_dir / "production_absorber_idempotency.json"),
            "candidate_dry_run": str(smoke_dir / "candidate_engine_dry_run.json"),
            "py_compile": str(smoke_dir / "py_compile.json"),
            "restore_drill": str(smoke_dir / "restore_drill.json"),
            "daily_report": str(REPORTS / "daily_report_20260715.md"),
        },
        "rollback": str(BACKUP / "rollback_data_continuity_gate.py"),
        "rollback_semantics": "restore three production scripts; append-only correction evidence remains auditable",
        "not_touched": [
            "local-01 Windows filesystem",
            "local-02 Windows filesystem",
            "worker package",
            "strategy artifact",
            "authorization_scope",
            "forward dry-run",
            "live_small",
            "funds",
            "API keys",
        ],
        "next_action": "add worker-package OHLCV/funding/mark continuity proof, then rerun the same hash-pinned semivariance discovery before any OOS",
    }
    atomic_json(MANIFEST, manifest)
    shutil.copy2(MANIFEST, BACKUP / "manifest.json")

    rollback = BACKUP / "rollback_data_continuity_gate.py"
    rollback_result = json.loads(subprocess.run(
        [str(PYTHON), str(rollback)], text=True, capture_output=True, check=True
    ).stdout)
    atomic_json(smoke_dir / "rollback_dry_run.json", rollback_result)

    timestamp = generated_at
    failure_id = "positive_discovery_blocked_by_futures_data_discontinuity"
    failure_written = append_once(LEDGERS / "failure_patterns.jsonl", "pattern_id", failure_id, {
        "event": "failure_pattern_observed",
        "timestamp": timestamp,
        "pattern_id": failure_id,
        "engineering_status": "GATED_PENDING_WORKER_CAPABILITY",
        "description": "A fee-after positive discovery filled 10.05% missing 1h candles and lacked funding/mark history.",
        "immunity_rule": "No discovery can enter OOS until requested-window candle continuity plus derivatives-history availability is explicit.",
        "source_task_id": SEMIVARIANCE_TASK,
        "live_forbidden": True,
    })
    rule_id = "R_DATA_CONTINUITY_BEFORE_CANDIDATE_PROMOTION_V1"
    rule_written = append_once(LEDGERS / "rule_self_audit.jsonl", "rule_id", rule_id, {
        "event": "rule_self_audit",
        "timestamp": timestamp,
        "rule_id": rule_id,
        "status": "active",
        "rule": "Fail promotion closed when OHLCV continuity, funding history, or mark history is missing; retain economic output as inconclusive research evidence.",
        "source": TASK_ID,
    })
    self_audit_written = append_once(LEDGERS / "self_audit_actions.jsonl", "action_id", TASK_ID, {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "action_id": TASK_ID,
        "action_type": "futures_data_continuity_gate",
        "status": "APPLIED_AND_SMOKED",
        "source_task_id": SEMIVARIANCE_TASK,
        "candidate_stage": active.get("stage"),
        "hard_gates": hard_gates,
        "rollback": str(rollback),
        "live_forbidden": True,
    })
    backlog_id = "worker_futures_data_continuity_capability_20260715"
    backlog_written = append_once(LEDGERS / "codex_followup_backlog.jsonl", "candidate_id", backlog_id, {
        "event": "codex_followup_candidate",
        "timestamp": timestamp,
        "candidate_id": backlog_id,
        "priority": "P0_RESEARCH_INTEGRITY",
        "status": "READY_FOR_WORKER_PACKAGE",
        "reason": "Same-artifact discovery rerun requires exact requested-window OHLCV continuity and explicit funding/mark history proof.",
        "target": "local-02",
        "research_only": True,
        "live_forbidden": True,
    })

    report_text = f"""# Codex Futures Data Continuity Gate - 2026-07-15

## Verdict

- APPLIED: the absorber, candidate controller, and daily report now share one data-continuity semantic.
- CORRECTED: `{SEMIVARIANCE_TASK}` is append-only corrected from POSITIVE to INCONCLUSIVE_DATA_CONTINUITY.
- PRESERVED: economic output remains visible: 67 trades, net +8.54124875 USDT, PF 1.181906, stress net +1.84124875.
- BLOCKED: missing-fill 10.05%, funding history absent, mark history absent; OOS dispatch is frozen.
- HARD GATES: verified_positive=0, forward_candidate=0, live_small=NOT_READY.

## Why This Is A Simplification

One derived `data_continuity_gate` is consumed by structured evidence, EQ, candidate state, factory state, and the daily report. No parallel promotion owner or new task source was added.

## Recovery

- Preimage: `{BACKUP / 'preimage'}`
- Manifest: `{MANIFEST}`
- Rollback: `{rollback}`
- Restore drill: `{smoke_dir / 'restore_drill.json'}`
- Production idempotency: `{smoke_dir / 'production_absorber_idempotency.json'}`

## Next Action

Create one research-only worker-package capability that validates exact-window OHLCV continuity and funding/mark history, then rerun the same hash-pinned `BNBSemivarianceShockReversalV1` discovery. Do not generate a replacement mechanism and do not open OOS first.
"""
    atomic_text(REPORT, report_text)

    evidence_path = EVIDENCE / EVIDENCE_NAME
    evidence_payload = {
        "event": "codex_engineering_evidence",
        "timestamp": timestamp,
        "task_id": TASK_ID,
        "evidence_type": "futures_data_continuity_gate",
        "status": "APPLIED_AND_SMOKED",
        "source_task_id": SEMIVARIANCE_TASK,
        "manifest": str(MANIFEST),
        "manifest_sha256": sha256(MANIFEST),
        "report": str(REPORT),
        "report_sha256": sha256(REPORT),
        "rollback": str(rollback),
        "conditions": conditions,
        "hard_gates": hard_gates,
        "live_forbidden": True,
    }
    atomic_json(evidence_path, evidence_payload)
    evidence_index_written = append_once(LEDGERS / "evidence_index.jsonl", "task_id", TASK_ID, {
        "event": "evidence_upload",
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "task_id": TASK_ID,
        "evidence_type": evidence_payload["evidence_type"],
        "filename": EVIDENCE_NAME,
        "stored_as": EVIDENCE_NAME,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "source": "OpenAI Codex",
    })

    before = [f"{row['pre_sha256']}  {row['preimage']}" for row in changed_files]
    after = [f"{row['post_sha256']}  {row['path']}" for row in changed_files]
    for path in (MANIFEST, REPORT, evidence_path, rollback):
        after.append(f"{sha256(path)}  {path}")
    atomic_text(BACKUP / "SHA256SUMS.before", "\n".join(sorted(before)) + "\n")
    atomic_text(BACKUP / "SHA256SUMS.after", "\n".join(sorted(after)) + "\n")

    summary = {
        "status": "APPLIED_AND_SMOKED",
        "conditions": conditions,
        "manifest": str(MANIFEST),
        "report": str(REPORT),
        "evidence": str(evidence_path),
        "rollback": str(rollback),
        "rollback_status": rollback_result.get("status"),
        "failure_written": failure_written,
        "rule_written": rule_written,
        "self_audit_written": self_audit_written,
        "backlog_written": backlog_written,
        "evidence_index_written": evidence_index_written,
        "hard_gates": hard_gates,
    }
    atomic_json(BACKUP / "finalization_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
