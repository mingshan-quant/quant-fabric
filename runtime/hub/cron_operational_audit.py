#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Classify Hermes cron errors against the current BNB-only production path."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
JOBS = ROOT / "09_configs/hermes/cron/jobs.json"
REPORT = ROOT / "04_reports/cron_operational_audit_latest.json"

POLICY = {
    "sprint-scheduler-auto-driver": {
        "owner": "Hub engineering",
        "affects_hot_lane": False,
        "risk_level": "low",
        "next_owner": "Codex",
        "desired": "cold_archived",
        "reason": "broad sprint scheduler is superseded by the BNB-only daemon and can reintroduce non-HOT paths",
    },
    "sprint-forward-gate-preparer": {
        "owner": "Hub engineering",
        "affects_hot_lane": False,
        "risk_level": "low",
        "next_owner": "Codex",
        "desired": "cold_archived",
        "reason": "legacy broad ranking scan is superseded by canonical BNB factory hard gates",
    },
    "live-small-readiness-organ": {
        "owner": "Hub evidence gate",
        "affects_hot_lane": True,
        "risk_level": "medium",
        "next_owner": "Codex",
        "desired": "fixed",
        "reason": "read-only readiness evidence is relevant but must tolerate null ranking fields",
    },
    "ledger-compactor-weekly": {
        "owner": "Hub storage",
        "affects_hot_lane": False,
        "risk_level": "medium",
        "next_owner": "Codex",
        "desired": "check_only",
        "reason": "safe audit is needed; mutation remains blocked until reader and rollback audit pass",
    },
    "sprint-injector-noagent": {
        "owner": "COLD audit",
        "affects_hot_lane": False,
        "risk_level": "none",
        "next_owner": "none",
        "desired": "cold_archived",
        "reason": "already paused and superseded",
    },
}


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def effective_status(name: str, job: dict) -> tuple[str, str]:
    expected = ROOT / "09_configs/hermes/scripts" / str(job.get("script") or "")
    desired = POLICY[name]["desired"]
    if desired == "cold_archived":
        if not job.get("enabled"):
            return "cold_archived", "paused"
        if expected.exists() and "COLD_ARCHIVED_NOOP" in expected.read_text(
            encoding="utf-8", errors="ignore"
        ):
            return "cold_archived", "safe no-op shim installed; scheduler pause remains optional"
        return "still_open", "legacy job remains enabled without a safe no-op"
    if name == "ledger-compactor-weekly":
        guard = load_json(ROOT / "04_reports/ledger_compactor_guard_latest.json", {})
        if expected.exists() and guard.get("mode") == "check_only":
            return "check_only", "script resolver fixed; destructive apply remains blocked"
        return "still_open", "script resolver or check-only evidence missing"
    if name == "live-small-readiness-organ":
        smoke = load_json(ROOT / "04_reports/live_small_readiness_probe_smoke_latest.json", {})
        if smoke.get("returncode") == 0:
            return "fixed", "null-safe BNB-only smoke passed"
        return "still_open", "null-safe smoke has not passed"
    return job.get("last_status") or "unknown", job.get("last_error") or ""


def main() -> int:
    raw = load_json(JOBS, {})
    jobs = raw.get("jobs", []) if isinstance(raw, dict) else raw
    by_name = {row.get("name"): row for row in jobs if isinstance(row, dict)}
    rows = []
    for name, policy in POLICY.items():
        job = by_name.get(name, {})
        status, note = effective_status(name, job)
        rows.append(
            {
                "name": name,
                "enabled": bool(job.get("enabled")),
                "recorded_last_status": job.get("last_status") or "never",
                "last_error_time": job.get("last_run_at"),
                "last_error": job.get("last_error"),
                "owner": policy["owner"],
                "affects_hot_lane": policy["affects_hot_lane"],
                "risk_level": policy["risk_level"],
                "next_owner": policy["next_owner"],
                "status": status,
                "classification_reason": policy["reason"],
                "effective_note": note,
            }
        )
    report = {
        "event": "cron_operational_audit",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": str(JOBS),
        "error_count_recorded": sum(
            1 for row in rows if row["recorded_last_status"] == "error"
        ),
        "still_open_count": sum(1 for row in rows if row["status"] == "still_open"),
        "jobs": rows,
    }
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
