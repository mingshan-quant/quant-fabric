#!/usr/bin/env python3
"""Move dead cron definitions out of the live Hermes scheduler registry."""

import argparse
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
JOBS = ROOT / "09_configs/hermes/cron/jobs.json"
BACKUP = ROOT / "08_backups/cron_registry_purification_20260628/jobs.json.before"
COLD = ROOT / "13_cold_archives/cron_jobs_cold_20260628.json"
REPORT = ROOT / "04_reports/cron_registry_purification_20260628.json"

COLD_NAMES = {
    "sprint-scheduler-auto-driver",
    "sprint-forward-gate-preparer",
    "sprint-injector-noagent",
}


def now():
    return datetime.now(timezone.utc)


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
    except Exception:
        text = str(value)
        try:
            base = text[:19]
            parsed = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
            if text.endswith("+08:00"):
                parsed = parsed.replace(tzinfo=timezone.utc) - timedelta(hours=8)
            else:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except Exception:
            return None


def classify(job):
    name = str(job.get("name") or "")
    if name in COLD_NAMES:
        return "superseded_by_bnb_only_daemon"
    if not job.get("enabled"):
        return "disabled_or_completed"
    schedule = job.get("schedule") or {}
    if schedule.get("kind") == "once":
        run_at = parse_time(schedule.get("run_at"))
        if run_at and run_at < now():
            return "expired_once_job"
    return ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    doc = json.loads(JOBS.read_text(encoding="utf-8"))
    jobs = list(doc.get("jobs") or [])
    active = []
    cold = []
    fixed = []
    for job in jobs:
        reason = classify(job)
        if reason:
            item = dict(job)
            item["cold_reason"] = reason
            item["cold_archived_at"] = now().isoformat()
            cold.append(item)
            continue
        item = dict(job)
        if item.get("name") == "model-routing-value-audit-hourly":
            item["script"] = "model_routing_value_audit.py"
            item["prompt"] = ""
            item["no_agent"] = True
            fixed.append(item["name"])
        active.append(item)

    report = {
        "event": "cron_registry_purification",
        "timestamp": now().isoformat(),
        "apply": args.apply,
        "before_count": len(jobs),
        "active_count": len(active),
        "cold_count": len(cold),
        "fixed": fixed,
        "cold_jobs": [
            {"name": item.get("name"), "reason": item.get("cold_reason")}
            for item in cold
        ],
    }
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if args.apply:
        BACKUP.parent.mkdir(parents=True, exist_ok=True)
        COLD.parent.mkdir(parents=True, exist_ok=True)
        if not BACKUP.exists():
            shutil.copy2(JOBS, BACKUP)
        previous_cold = []
        if COLD.exists():
            try:
                previous_cold = json.loads(
                    COLD.read_text(encoding="utf-8")
                ).get("jobs") or []
            except Exception:
                previous_cold = []
        merged = {}
        for item in previous_cold + cold:
            merged[str(item.get("id") or item.get("name"))] = item
        COLD.write_text(
            json.dumps(
                {
                    "event": "cron_jobs_cold_archive",
                    "timestamp": now().isoformat(),
                    "source": str(JOBS),
                    "jobs": list(merged.values()),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        updated = dict(doc)
        updated["jobs"] = active
        updated["updated_at"] = now().isoformat()
        temp = JOBS.with_name(JOBS.name + ".tmp")
        temp.write_text(
            json.dumps(updated, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        json.loads(temp.read_text(encoding="utf-8"))
        os.replace(temp, JOBS)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
