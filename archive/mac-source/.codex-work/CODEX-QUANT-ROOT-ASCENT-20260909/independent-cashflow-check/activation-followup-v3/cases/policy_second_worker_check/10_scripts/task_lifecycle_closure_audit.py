#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Current task lifecycle audit using latest state and bounded truth tails."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORT = ROOT / "04_reports/task_lifecycle_closure_audit_latest.json"
sys.path.insert(0, str(ROOT / "10_scripts"))
from topology_policy import retired_worker_nodes  # noqa: E402
TERMINAL = {
    "completed",
    "accepted",
    "failed",
    "partial",
    "superseded",
    "stale",
    "stale_claim",
    "archived",
}
ACTIVE = {"pending", "claimed", "running", "need_worker_upgrade"}
RETIREMENT_EVENTS = {
    "task_retired_l02_decommissioned",
    "task_retired",
    "task_retired_decommissioned",
}


def parse_ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
    except Exception:
        return None


def tail_jsonl(path: Path, lines: int, max_bytes: int = 16 * 1024 * 1024):
    rows = []
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            start = max(0, size - max_bytes)
            handle.seek(start)
            raw = handle.read()
    except OSError:
        return rows
    if start:
        raw = raw.split(b"\n", 1)[-1]
    for line in raw.splitlines()[-lines:]:
        try:
            row = json.loads(line.decode("utf-8", "replace"))
        except Exception:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


states = {}
retired_task_ids = set()
retired_nodes = set(retired_worker_nodes(ROOT))
for row in tail_jsonl(LEDGERS / "tasks.jsonl", 20000):
    task_id = row.get("task_id")
    if task_id:
        task_id = str(task_id)
        if str(row.get("event") or "") in RETIREMENT_EVENTS:
            retired_task_ids.add(task_id)
            continue
        states[str(task_id)] = row
result_ids = {
    str(row.get("task_id"))
    for row in tail_jsonl(LEDGERS / "results.jsonl", 20000)
    if row.get("task_id")
}
evidence_ids = {
    str(row.get("task_id"))
    for row in tail_jsonl(LEDGERS / "evidence_index.jsonl", 20000)
    if row.get("task_id")
}
now = datetime.now(timezone.utc)
stale_active = []
truth_backed_gaps = []
for task_id, row in states.items():
    status = str(row.get("status") or "").lower()
    if status not in {"claimed", "running"}:
        continue
    if task_id in retired_task_ids or str(row.get("target_node") or "") in retired_nodes:
        continue
    stamp = parse_ts(
        row.get("running_at")
        or row.get("claimed_at")
        or row.get("created_at")
        or row.get("timestamp")
    )
    age_minutes = (
        round((now - stamp).total_seconds() / 60.0, 2) if stamp else None
    )
    if age_minutes is None or age_minutes <= 120:
        continue
    item = {
        "task_id": task_id,
        "status": status,
        "target_node": row.get("target_node"),
        "task_type": row.get("task_type"),
        "age_minutes": age_minutes,
        "has_result_tail": task_id in result_ids,
        "has_evidence_tail": task_id in evidence_ids,
    }
    if item["has_result_tail"] or item["has_evidence_tail"]:
        item["classification"] = "truth_backed_missing_terminal_lifecycle"
        truth_backed_gaps.append(item)
    else:
        item["classification"] = "stale_active_without_truth"
        stale_active.append(item)

report = {
    "event": "task_lifecycle_closure_audit",
    "timestamp": now.isoformat(),
    "current_task_state_count": len(states),
    "current_active_count": sum(
        str(row.get("status") or "").lower() in ACTIVE
        and task_id not in retired_task_ids
        and str(row.get("target_node") or "") not in retired_nodes
        for task_id, row in states.items()
    ),
    "retired_task_identity_count": len(retired_task_ids),
    "retired_worker_nodes_excluded": sorted(retired_nodes),
    "current_stale_active_count": len(stale_active),
    "truth_backed_closure_gap_count": len(truth_backed_gaps),
    "stale_active": stale_active,
    "truth_backed_closure_gaps": truth_backed_gaps,
    "historical_failure_pattern_is_not_current_task_count": True,
    "result_lookup": "bounded_tail_20000",
    "evidence_lookup": "bounded_tail_20000",
    "recommended_action": (
        "none"
        if not stale_active and not truth_backed_gaps
        else "let API results-first reconciler append terminal lifecycle; reset only without result/evidence"
    ),
}
REPORT.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False))

# changed
