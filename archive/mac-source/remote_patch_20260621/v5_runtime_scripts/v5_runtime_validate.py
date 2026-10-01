#!/usr/bin/env python3
"""V5 runtime validation wrapper.

Runs the status organ, checks the P0-P2 runtime gates, and writes a validation
report/evidence.  It remains Hub-only and live-forbidden.
"""
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"
STATUS_SCRIPT = ROOT / "10_scripts/v5_runtime_status.py"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run_status() -> dict:
    proc = subprocess.run(
        ["python3", str(STATUS_SCRIPT), "--write"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=60,
    )
    if proc.returncode != 0:
        return {"status_error": proc.stderr[-2000:], "returncode": proc.returncode}
    return json.loads(proc.stdout)


def main() -> int:
    status = run_status()
    files = status.get("file_status", {})
    signals = status.get("code_signals", {})
    required_files = [
        "current_root",
        "dashboard",
        "safe_task_ingestion",
        "asset_hot_lane_control",
        "asset_hot_lane_state",
        "pool_health",
        "observer_bridge",
        "api_main",
        "baseline_registry",
        "bnb_baseline",
        "incremental_scheduler",
        "incremental_guard",
        "affected_slice_rescan",
        "ranking_post_gate",
        "execution_quality",
        "futures_risk",
        "tasks",
        "evidence_index",
    ]
    gates = {
        "root_v5": status.get("root_version") == "V5.0",
        "files_exist": all(files.get(k, {}).get("exists") for k in required_files),
        "observer_throttle": bool(signals.get("observer_throttle")),
        "daemon_routine_throttle": bool(signals.get("daemon_routine_throttle")),
        "pool_health_hot_protection": bool(signals.get("pool_health_hot_protection")),
        "priority_first_claim": bool(signals.get("priority_first_claim")),
        "safe_task_ingestion": bool(signals.get("safe_task_ingestion")),
        "affected_slice_rescan": bool(signals.get("affected_slice_rescan")),
        "no_full_rescan_guard": bool(signals.get("no_full_rescan_guard")),
    }
    result = {
        "event": "v5_runtime_validation",
        "timestamp": now_iso(),
        "root_version": status.get("root_version"),
        "primary_asset": status.get("primary_asset"),
        "gates": gates,
        "status": "pass" if all(gates.values()) else "partial",
        "status_snapshot": status,
        "live_forbidden": True,
        "deploy_forbidden": True,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    report = REPORTS / "v5_runtime_validation_20260621.json"
    evidence = INBOX / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        + "_cloud-hub-01_v5_runtime_validation.json"
    )
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
    report.write_text(text + "\n", encoding="utf-8")
    evidence.write_text(text + "\n", encoding="utf-8")
    append_jsonl(
        LEDGERS / "engineering_manifest.jsonl",
        {
            "event": "v5_runtime_validation",
            "timestamp": result["timestamp"],
            "status": result["status"],
            "report_path": str(report),
            "evidence_path": str(evidence),
            "live_forbidden": True,
        },
    )
    result["report_path"] = str(report)
    result["evidence_path"] = str(evidence)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
