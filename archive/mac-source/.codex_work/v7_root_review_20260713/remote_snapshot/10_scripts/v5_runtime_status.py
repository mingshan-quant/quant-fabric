#!/usr/bin/env python3
"""V5 runtime status snapshot for cloud-hub-01.

This is a Hub-only read/summary organ.  It does not dispatch tasks, touch live
authorization, or operate L01/L02 directly.
"""
# LEDGER_READER_MODE: bounded_tail
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"

FILES = {
    "current_root": ROOT / "00_root_seed/current_root_package.json",
    "dashboard": REPORTS / "dashboard_public_snapshot.json",
    "current_status": REPORTS / "current_status.md",
    "next_actions": REPORTS / "next_actions.md",
    "daily_report": REPORTS / f"daily_report_{datetime.now(timezone.utc).strftime('%Y%m%d')}.md",
    "safe_task_ingestion": ROOT / "10_scripts/safe_task_ingestion.py",
    "asset_hot_lane_control": ROOT / "10_scripts/asset_hot_lane_control.py",
    "asset_hot_lane_state": LEDGERS / "asset_hot_lane_state.json",
    "pool_health": ROOT / "10_scripts/pool_health_clean.py",
    "observer_bridge": ROOT / "10_scripts/observer_candidate_bridge.py",
    "daemon": ROOT / "10_scripts/self_operating_daemon.py",
    "api_main": ROOT / "06_services/cloud-hub-api/main.py",
    "baseline_registry": LEDGERS / "single_coin_baseline_registry.jsonl",
    "bnb_baseline": LEDGERS / "bnb_usdt_usdt_historical_baseline.json",
    "incremental_scheduler": LEDGERS / "incremental_update_scheduler.json",
    "incremental_guard": ROOT / "10_scripts/v5_incremental_guard.py",
    "affected_slice_rescan": ROOT / "10_scripts/affected_slice_rescan.py",
    "ranking_post_gate": ROOT / "10_scripts/ranking_post_gate.py",
    "execution_quality": LEDGERS / "execution_quality_ledger.jsonl",
    "futures_risk": LEDGERS / "futures_risk_ledger.jsonl",
    "tasks": LEDGERS / "tasks.jsonl",
    "legacy_tasks": ROOT / "02_tasks/tasks.jsonl",
    "results": LEDGERS / "results.jsonl",
    "evidence_index": LEDGERS / "evidence_index.jsonl",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def iter_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024):
    if not path.exists():
        return
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open("rb") as fh:
        fh.seek(start)
        if start:
            fh.readline()
        data = fh.read()
    for line_no, raw in enumerate(data.splitlines(), 1):
        try:
            yield line_no, json.loads(raw)
        except Exception:
            continue


def tail_matching(path: Path, predicate, limit: int = 20):
    rows = []
    for line_no, rec in iter_jsonl(path) or []:
        if predicate(rec):
            rows.append((line_no, rec))
            if len(rows) > limit:
                rows = rows[-limit:]
    return rows


def file_status() -> dict:
    out = {}
    for key, path in FILES.items():
        out[key] = {
            "path": str(path),
            "exists": path.exists(),
            "size": path.stat().st_size if path.exists() else 0,
        }
    return out


def code_signals() -> dict:
    def has(path: Path, text: str) -> bool:
        try:
            return text in path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return False

    return {
        "observer_throttle": has(FILES["observer_bridge"], "paused_by_asset_hot_lane"),
        "daemon_routine_throttle": has(FILES["daemon"], "asset_hot_lane_active"),
        "pool_health_hot_protection": has(FILES["pool_health"], "is_protected_hot"),
        "priority_first_claim": has(FILES["api_main"], "claim_sort_key")
        and has(FILES["api_main"], "task_protected_hot"),
        "safe_task_ingestion": FILES["safe_task_ingestion"].exists(),
        "affected_slice_rescan": FILES["affected_slice_rescan"].exists(),
        "no_full_rescan_guard": has(FILES["incremental_guard"], "no_full_rescan_guard"),
    }


def bnb_task_status() -> dict:
    task_ids = [
        "codex-p1-bnb-futures-freqai-risk-1x-20260621",
        "codex-p1-bnb-futures-freqai-risk-2x-20260621",
        "codex-p1-bnb-futures-freqai-risk-3x-20260621",
        "codex-v5-bnb-futures-freqai-risk-5x-20260621",
        "codex-v5-bnb-futures-risk-ledger-validation-20260621",
        "codex-v5-bnb-light-config-doctor-20260621",
        "codex-v5-bnb-light-list-strategies-20260621",
        "codex-v5-bnb-light-dryrun-evidence-20260621",
    ]
    out = {}
    for task_id in task_ids:
        rows = tail_matching(FILES["tasks"], lambda r, tid=task_id: r.get("task_id") == tid, limit=12)
        out[task_id] = [
            {
                "line": line_no,
                "status": rec.get("status"),
                "priority": rec.get("priority") or (rec.get("params") or {}).get("priority"),
                "protected": rec.get("protected") or (rec.get("params") or {}).get("protected"),
                "target": rec.get("target_node") or rec.get("target") or (rec.get("params") or {}).get("target"),
                "claimed_by": rec.get("claimed_by"),
                "timestamp": rec.get("timestamp") or rec.get("updated_at") or rec.get("created_at"),
            }
            for line_no, rec in rows
        ]
    return out


def node_status() -> dict:
    d = load_json(LEDGERS / "latest_node_state.json", {})
    workers = d.get("workers", {}) if isinstance(d, dict) else {}
    return {
        "updated_at": d.get("updated_at") if isinstance(d, dict) else None,
        "workers": {
            node: {
                "hostname": rec.get("hostname"),
                "worker_version": rec.get("worker_version"),
                "package_hash": rec.get("package_hash"),
                "last_seen": rec.get("last_seen"),
                "status": rec.get("status"),
                "current_task": rec.get("current_task"),
                "supported_task_types": rec.get("supported_task_types", [])[:80],
            }
            for node, rec in workers.items()
            if isinstance(rec, dict) and node != "all"
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="write report/evidence")
    args = parser.parse_args()
    root = load_json(FILES["current_root"], {})
    hot_lane = load_json(FILES["asset_hot_lane_state"], {})
    snapshot = {
        "event": "v5_runtime_status",
        "generated_at": now_iso(),
        "root_version": root.get("current_root_package_version") or root.get("version"),
        "primary_asset": root.get("primary_asset") or "BNB/USDT:USDT",
        "file_status": file_status(),
        "code_signals": code_signals(),
        "hot_lane": hot_lane,
        "node_status": node_status(),
        "bnb_task_status": bnb_task_status(),
        "live_forbidden": True,
    }
    if args.write:
        REPORTS.mkdir(parents=True, exist_ok=True)
        INBOX.mkdir(parents=True, exist_ok=True)
        report = REPORTS / "v5_runtime_status_latest.json"
        evidence = INBOX / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            + "_cloud-hub-01_v5_runtime_status.json"
        )
        text = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True)
        report.write_text(text + "\n", encoding="utf-8")
        evidence.write_text(text + "\n", encoding="utf-8")
        snapshot["report_path"] = str(report)
        snapshot["evidence_path"] = str(evidence)
    print(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
