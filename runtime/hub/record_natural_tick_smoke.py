#!/usr/bin/env python3
"""Record the first natural observer tick after the V25 radar closure."""
# LEDGER_READER_MODE: legacy_cold_disabled

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
TASKS = ROOT / "14_ledgers/tasks.jsonl"
LOG = ROOT / "05_logs/cron/hub_cognitive_observer.log"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence/inbox"
SELF_AUDIT = ROOT / "14_ledgers/self_audit_actions.jsonl"
EVIDENCE_INDEX = ROOT / "14_ledgers/evidence_index.jsonl"
AXIS = "strategy_family_radar_sample_expansion_v1"


def tail(path, size):
    with path.open("rb") as fh:
        total = fh.seek(0, 2)
        fh.seek(max(0, total - size))
        data = fh.read()
    if total > size:
        data = data.split(b"\n", 1)[-1]
    return data


def append(path, row):
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main():
    task_ids = set()
    for raw in tail(TASKS, 8 * 1024 * 1024).splitlines():
        if AXIS.encode() not in raw:
            continue
        try:
            task_ids.add(json.loads(raw).get("task_id"))
        except Exception:
            continue
    log_text = tail(LOG, 512 * 1024).decode("utf-8", errors="replace")
    marker = "OBSERVATION WRITTEN: obs-auto-20260628T230001Z"
    segment = log_text[log_text.rfind(marker) :] if marker in log_text else ""
    natural_all_filtered = (
        marker in log_text
        and '"status": "all_filtered"' in segment
        and '"tasks": 0' in segment
    )
    timestamp = datetime.now(timezone.utc).isoformat()
    report = {
        "event": "bnb_exploration_radar_natural_tick_smoke",
        "timestamp": timestamp,
        "observer_tick": "obs-auto-20260628T230001Z",
        "natural_all_filtered": natural_all_filtered,
        "sample_expansion_task_ids": sorted(x for x in task_ids if x),
        "unique_sample_expansion_task_count": len(
            {x for x in task_ids if x}
        ),
        "no_duplicate_task": len({x for x in task_ids if x}) == 1,
        "ok": natural_all_filtered
        and len({x for x in task_ids if x}) == 1,
    }
    report_path = (
        REPORTS / "V5_BNB_EXPLORATION_RADAR_NATURAL_TICK_20260629.json"
    )
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    evidence_path = (
        INBOX
        / "20260628T230100000000Z_cloud-hub-01_bnb_radar_natural_tick.json"
    )
    evidence_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    digest = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
    event_id = "bnb_radar_natural_tick_20260629"
    if event_id not in SELF_AUDIT.read_text(
        encoding="utf-8", errors="ignore"
    )[-8 * 1024 * 1024 :]:
        append(
            SELF_AUDIT,
            {
                **report,
                "event_id": event_id,
                "report_path": str(report_path),
            },
        )
    if evidence_path.name not in EVIDENCE_INDEX.read_text(
        encoding="utf-8", errors="ignore"
    )[-8 * 1024 * 1024 :]:
        append(
            EVIDENCE_INDEX,
            {
                "event": "evidence_upload",
                "event_id": event_id,
                "timestamp": timestamp,
                "node_id": "cloud-hub-01",
                "task_id": "codex-bnb-radar-natural-tick-20260629",
                "evidence_type": "observer_natural_tick_smoke",
                "filename": evidence_path.name,
                "stored_as": evidence_path.name,
                "size_bytes": evidence_path.stat().st_size,
                "content_sha256": digest,
            },
        )
    print(json.dumps({**report, "report_path": str(report_path)}, indent=2))


if __name__ == "__main__":
    main()
