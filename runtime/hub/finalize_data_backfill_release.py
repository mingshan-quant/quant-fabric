#!/usr/bin/env python3
"""Write the auditable Hub-side closure for V1.1.23.26."""
# LEDGER_READER_MODE: legacy_cold_disabled

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
PATCH_ID = "bnb_data_backfill_historical_v1123_26"
REPORT = REPORTS / "bnb_data_backfill_historical_v112326_20260629.md"
MANIFEST = REPORTS / "bnb_data_backfill_historical_v112326_manifest.json"
ROLLBACK = (
    ROOT
    / "08_backups/bnb_data_backfill_historical_20260629/rollback_v112326.sh"
)
CHANGED = [
    ROOT / "10_scripts/observer_candidate_bridge.py",
    ROOT / "10_scripts/hub_cognitive_observer.py",
    ROOT / "10_scripts/data_backfill_absorber.py",
    ROOT / "10_scripts/evidence_index_parameter_matrix_absorber.py",
    ROOT / "10_scripts/bnb_factory_state_v2.py",
    ROOT / "10_scripts/daily_control_plane.py",
    ROOT / "10_scripts/worker_capability_reconciler.py",
    ROOT / "10_scripts/finalize_data_backfill_release.py",
    ROOT / "15_schemas/bnb_data_backfill_historical_task_v1.schema.json",
    ROOT / "15_schemas/bnb_exploration_radar_task_v1.schema.json",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ROLLBACK,
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recent(path, limit_bytes=32 * 1024 * 1024):
    if not path.exists():
        return []
    with path.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - limit_bytes))
        raw = fh.read()
    if size > limit_bytes:
        raw = raw.split(b"\n", 1)[-1]
    rows = []
    for line in raw.splitlines():
        try:
            rows.append(json.loads(line.decode("utf-8")))
        except Exception:
            continue
    return rows


def append_once(path, key, value, row):
    if any(existing.get(key) == value for existing in recent(path)):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return True


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def main():
    tasks = recent(LEDGERS / "tasks.jsonl", 16 * 1024 * 1024)
    results = recent(LEDGERS / "results.jsonl")
    evidence = recent(LEDGERS / "evidence_index.jsonl", 16 * 1024 * 1024)
    coverage = {}
    coverage_path = LEDGERS / "bnb_data_coverage_state.json"
    if coverage_path.exists():
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    backfill_tasks = [
        row for row in tasks
        if row.get("source_metric") == "data_backfill_historical"
    ]
    task_id = (
        str(backfill_tasks[-1].get("task_id") or "")
        if backfill_tasks else ""
    )
    if not task_id:
        task_id = str(coverage.get("task_id") or "")
    backfill_result = next(
        (row for row in reversed(results) if row.get("task_id") == task_id),
        {},
    )
    backfill_evidence = next(
        (
            row for row in reversed(evidence)
            if row.get("task_id") == task_id
            and row.get("evidence_type")
            == "freqtrade_download_sample_data"
        ),
        {},
    )
    worker_state = json.loads(
        (LEDGERS / "latest_node_state.json").read_text(encoding="utf-8")
    )
    workers = worker_state.get("workers", {})
    rerun_tasks = [
        row for row in tasks
        if (row.get("params") or {}).get("radar_stage")
        == "full_coverage_recheck"
    ]
    rerun_task_id = (
        str(rerun_tasks[-1].get("task_id") or "") if rerun_tasks else ""
    )
    rerun_result = next(
        (
            row for row in reversed(results)
            if row.get("task_id") == rerun_task_id
        ),
        {},
    )
    oos_tasks = [
        row for row in tasks
        if (row.get("params") or {}).get("radar_stage")
        == "oos_validation"
        and (row.get("params") or {}).get("evidence_gate", {}).get(
            "source_task_id"
        )
        == rerun_task_id
    ]
    oos_task_id = (
        str(oos_tasks[-1].get("task_id") or "") if oos_tasks else ""
    )
    oos_result = next(
        (
            row for row in reversed(results)
            if row.get("task_id") == oos_task_id
        ),
        {},
    )
    rerun_radar = (rerun_result.get("details") or {}).get(
        "radar_effectiveness"
    ) or {}
    oos_radar = (oos_result.get("details") or {}).get(
        "radar_effectiveness"
    ) or {}
    file_manifest = [
        {
            "path": str(path),
            "exists": path.exists(),
            "size_bytes": path.stat().st_size if path.exists() else 0,
            "sha256": sha(path) if path.exists() else "",
        }
        for path in CHANGED
    ]
    manifest_id = (
        PATCH_ID + "_closure_"
        + str(coverage.get("coverage_fingerprint") or "pending")[:12]
        + "_v2"
    )
    manifest = {
        "event": "engineering_manifest",
        "manifest_id": manifest_id,
        "supersedes_manifest_id": (
            PATCH_ID + "_closure_"
            + str(coverage.get("coverage_fingerprint") or "pending")[:12]
        ),
        "patch_id": PATCH_ID,
        "timestamp": now_iso(),
        "scope": "cloud-hub-01 engineering and standard worker package only",
        "worker_version": "V1.1.23.26",
        "package_hash": (
            json.loads(
                (
                    ROOT
                    / "11_packages/local-worker-client_windows_v1_manifest.json"
                ).read_text(encoding="utf-8")
            ).get("package_hash")
        ),
        "files": file_manifest,
        "rollback_path": str(ROLLBACK),
        "task_id": task_id,
        "task_status": (
            backfill_tasks[-1].get("status")
            if backfill_tasks
            else coverage.get("result_status") or "completed_by_coverage_state"
        ),
        "result_status": backfill_result.get("status"),
        "evidence_ref": backfill_evidence.get("stored_as"),
        "coverage_gate_passed": coverage.get("coverage_gate_passed"),
        "coverage_fingerprint": coverage.get("coverage_fingerprint"),
        "rerun_task_id": rerun_task_id,
        "rerun_result_status": rerun_result.get("status"),
        "oos_task_id": oos_task_id,
        "oos_result_status": oos_result.get("status"),
        "full_coverage_radar": rerun_radar,
        "oos_radar": oos_radar,
        "direct_windows_access": False,
        "live_changed": False,
        "authorization_changed": False,
    }
    atomic_json(MANIFEST, manifest)
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        "manifest_id",
        manifest_id,
        manifest,
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        "pattern_id",
        "data_coverage_precheck_dedup_blocks_historical_backfill",
        {
            "event": "failure_pattern",
            "pattern_id": (
                "data_coverage_precheck_dedup_blocks_historical_backfill"
            ),
            "timestamp": manifest["timestamp"],
            "status": "resolved",
            "root_cause": (
                "recent-window data_coverage_precheck shared a daily dedup "
                "axis and the V25 downloader had no explicit historical range"
            ),
            "immunity": (
                "dedicated data_backfill_historical axis, stable range "
                "fingerprint, V26 multi-timeframe historical handler and "
                "coverage-state gate"
            ),
            "patch_id": PATCH_ID,
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        "rule_id",
        "R_DATA_BACKFILL_HISTORICAL_V1",
        {
            "event": "rule_self_audit",
            "rule_id": "R_DATA_BACKFILL_HISTORICAL_V1",
            "timestamp": manifest["timestamp"],
            "status": "active",
            "rule": (
                "Historical coverage gaps use a range-fingerprinted axis and "
                "must not be deduplicated as a recent coverage precheck."
            ),
            "safety": (
                "BNB futures only; research/live/deploy/dry-run forbidden; "
                "one fixed parent rerun after verified coverage"
            ),
            "patch_id": PATCH_ID,
        },
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        "action_id",
        manifest_id,
        {
            "event": "self_audit_action",
            "action_id": manifest_id,
            "timestamp": manifest["timestamp"],
            "status": (
                "completed"
                if coverage.get("coverage_gate_passed")
                else "applied_waiting_worker_evidence"
            ),
            "task_id": task_id,
            "evidence_ref": backfill_evidence.get("stored_as"),
            "coverage_gate_passed": coverage.get("coverage_gate_passed"),
            "patch_id": PATCH_ID,
        },
    )
    details = backfill_result.get("details") or {}
    report_text = f"""# BNB Historical Data Backfill V1.1.23.26

## APPLIED

- Dedicated `data_backfill_historical` observer axis.
- Explicit BNB/USDT:USDT futures ranges: 1h 2025-06-01..2025-12-22; 4h 2025-05-15..2026-04-21.
- Worker V1.1.23.26 multi-timeframe Binance Vision download, JSON conversion and coverage fingerprint.
- Idempotent Hub absorber to data coverage ledger, execution quality, factory state and daily control plane.
- One fixed full-coverage parent rerun after the coverage gate passes.

## SMOKED

- worker local-01: {workers.get("local-01", {}).get("worker_version")} / {workers.get("local-01", {}).get("package_hash")}
- worker local-02: {workers.get("local-02", {}).get("worker_version")} / {workers.get("local-02", {}).get("package_hash")}
- natural backfill task: {task_id or "not-yet-generated"}
- task status: {(backfill_tasks[-1].get("status") if backfill_tasks else coverage.get("result_status") or "completed_by_coverage_state")}
- result status: {backfill_result.get("status") or "waiting"}
- evidence: {backfill_evidence.get("stored_as") or "waiting"}
- expected/available files: {details.get("expected_files")} / {details.get("available_files")}
- coverage: {details.get("coverage_pct")}
- backfill complete: {details.get("backfill_complete")}
- coverage gate: {coverage.get("coverage_gate_passed")}
- fixed parent rerun: {rerun_task_id or "waiting next observer cycle"} / {rerun_result.get("status") or "waiting"}
- fixed parent radar: {json.dumps(rerun_radar, ensure_ascii=False)}
- independent OOS: {oos_task_id or "not-generated"} / {oos_result.get("status") or "waiting"}
- OOS radar: {json.dumps(oos_radar, ensure_ascii=False)}

## SAFETY

- No direct Windows access.
- No live, deployment, dry-run, API key or authorization change.
- HOT remains BNB/USDT:USDT futures; no generic pair scanner was added.
- `verified_positive=0`, `forward_candidate=0`, `live_small=NOT_READY` remain unchanged.

## ROLLBACK

`{ROLLBACK}`

Rollback refuses to run while a historical backfill task is active.
"""
    REPORT.write_text(report_text, encoding="utf-8")
    engineering_evidence = {
        "event": "engineering_evidence",
        "evidence_type": PATCH_ID,
        "node_id": "cloud-hub-01",
        "task_id": task_id or PATCH_ID,
        "timestamp": manifest["timestamp"],
        "manifest_path": str(MANIFEST),
        "report_path": str(REPORT),
        "manifest_sha256": sha(MANIFEST),
        "coverage_gate_passed": coverage.get("coverage_gate_passed"),
        "backfill_evidence_ref": backfill_evidence.get("stored_as"),
        "rollback_path": str(ROLLBACK),
    }
    evidence_path = INBOX / (
        "cloud-hub-01_bnb_data_backfill_historical_v112326.json"
    )
    atomic_json(evidence_path, engineering_evidence)
    append_once(
        LEDGERS / "evidence_index.jsonl",
        "content_sha256",
        sha(evidence_path),
        {
            "event": "evidence_upload",
            "node_id": "cloud-hub-01",
            "task_id": task_id or PATCH_ID,
            "evidence_type": PATCH_ID,
            "filename": evidence_path.name,
            "stored_as": evidence_path.name,
            "size_bytes": evidence_path.stat().st_size,
            "content_sha256": sha(evidence_path),
            "timestamp": manifest["timestamp"],
        },
    )
    print(
        json.dumps(
            {
                "report": str(REPORT),
                "manifest": str(MANIFEST),
                "evidence": str(evidence_path),
                "coverage_gate_passed": coverage.get(
                    "coverage_gate_passed"
                ),
                "task_id": task_id,
                "rerun_task_id": rerun_task_id,
                "oos_task_id": oos_task_id,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
