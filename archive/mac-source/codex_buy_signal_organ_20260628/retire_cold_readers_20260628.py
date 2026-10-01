#!/usr/bin/env python3
"""Remove obsolete one-shot/COLD readers from the Hub production surface."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
CRON = ROOT / "09_configs/hermes/cron/jobs.json"
COLD_CRON = ROOT / "13_cold_archives/cron_jobs_cold_20260628.json"
REPORT = ROOT / "04_reports/retired_cold_readers_20260628.json"

RETIRE = [
    "freqai_evidence_tier.py",
    "five_dimension_mvp_phase1.py",
    "strategy_money_loop_engine.py",
    "bnb_exit_reason_parser_repair_20260627.py",
    "ledger_density_recovery_20260602.py",
    "exit_reason_parser_audit.py",
    "data_gap_backfill_organ.py",
    "external_scout_rolling.py",
]

ABSOLUTE_RETIRE = [
    ROOT / "09_configs/hermes/scripts/data_gap_backfill_organ.py",
    ROOT / "09_configs/hermes/scripts/ledger_snapshot.sh",
    ROOT / "10_scripts/ledger_snapshot.sh",
    ROOT / "10_scripts/create_hub_critical_recovery.py",
    ROOT / "10_scripts/runtime_control_plane_audit.py",
    ROOT / "10_scripts/stage5_hub_purification.py",
    ROOT / "10_scripts/hub_deep_slim_cleanup.py",
]


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(
        prefix=path.name + ".", dir=str(path.parent), delete=False, mode="w",
        encoding="utf-8"
    ) as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temporary = handle.name
    os.replace(temporary, str(path))


def main():
    doc = json.loads(CRON.read_text(encoding="utf-8"))
    jobs = doc.get("jobs", doc if isinstance(doc, list) else [])
    kept = []
    retired_jobs = []
    for job in jobs:
        if job.get("script") == "data_gap_backfill_organ.py":
            job = dict(job)
            job["enabled"] = False
            job["state"] = "retired_cold"
            job["paused_reason"] = "BNB-only first-principles purge; old FreqAI/spot backfill removed from HOT production"
            retired_jobs.append(job)
        else:
            kept.append(job)
    if isinstance(doc, dict):
        doc["jobs"] = kept
    else:
        doc = kept
    write_atomic(CRON, doc)

    cold = json.loads(COLD_CRON.read_text(encoding="utf-8"))
    if isinstance(cold, dict):
        cold_jobs = cold.setdefault("jobs", [])
    else:
        cold_jobs = cold
    existing_ids = {job.get("id") for job in cold_jobs}
    for job in retired_jobs:
        if job.get("id") not in existing_ids:
            cold_jobs.append(job)
    write_atomic(COLD_CRON, cold)

    crontab = subprocess.run(
        ["crontab", "-l"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True
    ).stdout.splitlines()
    filtered = [
        line for line in crontab if "external_scout_rolling.py" not in line
    ]
    if filtered != crontab:
        subprocess.run(
            ["crontab", "-"],
            input="\n".join(filtered) + "\n",
            text=True,
            check=True,
        )

    retired_files = []
    for name in RETIRE:
        path = SCRIPTS / name
        if not path.exists():
            continue
        retired_files.append({
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": digest(path),
            "reason": "one-shot repair, old bootstrap, or non-BNB COLD reader removed from production surface",
        })
        path.unlink()
    for path in ABSOLUTE_RETIRE:
        if not path.exists():
            continue
        retired_files.append({
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": digest(path),
            "reason": "completed one-shot, inactive snapshot copier, or duplicate COLD organ removed from production surface",
        })
        path.unlink()

    report = {
        "event": "retired_cold_readers",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "retired_jobs": [job.get("id") for job in retired_jobs],
        "retired_files": retired_files,
        "root_cron_external_scout_removed": filtered != crontab,
        "active_cron_count": len(kept),
        "live_or_authorization_changed": False,
    }
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
