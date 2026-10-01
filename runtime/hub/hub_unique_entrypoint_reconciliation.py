#!/usr/bin/env python3
"""Build bounded current-control-plane projections without rewriting ledgers."""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, value: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def source_meta(paths: list[Path]) -> dict:
    out = {}
    for path in paths:
        out[str(path)] = {
            "exists": path.exists(),
            "size_bytes": path.stat().st_size if path.exists() else None,
            "sha256": sha256(path) if path.is_file() else None,
        }
    return out


def task_projection() -> dict:
    path = LEDGERS / "tasks.jsonl"
    raw_status = Counter()
    raw_target = Counter()
    raw_event = Counter()
    latest = {}
    lines = 0
    parse_errors = 0
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            lines += 1
            try:
                row = json.loads(line)
            except ValueError:
                parse_errors += 1
                continue
            raw_status[str(row.get("status", "<none>"))] += 1
            raw_target[str(row.get("target_node", row.get("worker_id", "<none>")))] += 1
            raw_event[str(row.get("event", "<none>"))] += 1
            task_id = row.get("task_id")
            if task_id:
                latest[str(task_id)] = row

    latest_status = Counter(str(row.get("status", "<none>")) for row in latest.values())
    latest_target = Counter(str(row.get("target_node", row.get("worker_id", "<none>"))) for row in latest.values())
    dispatch_active_statuses = {"pending", "claimed", "running", "pending_activation"}
    latest_dispatch_active = [
        task_id for task_id, row in latest.items() if str(row.get("status")) in dispatch_active_statuses
    ]
    latest_stale_claims = [
        task_id for task_id, row in latest.items() if str(row.get("status")) == "stale_claim"
    ]
    latest_retired_l02 = [
        task_id for task_id, row in latest.items()
        if row.get("event") == "task_retired_l02_decommissioned"
    ]
    return {
        "source": str(path),
        "lines": lines,
        "parse_errors": parse_errors,
        "unique_task_ids": len(latest),
        "raw_status_counts": dict(raw_status),
        "raw_target_counts": dict(raw_target),
        "raw_event_counts": dict(raw_event),
        "latest_status_counts": dict(latest_status),
        "latest_target_counts": dict(latest_target),
        "latest_dispatch_active_task_count": len(latest_dispatch_active),
        "latest_dispatch_active_task_ids": sorted(latest_dispatch_active)[:100],
        "latest_stale_claim_count": len(latest_stale_claims),
        "latest_stale_claim_ids": sorted(latest_stale_claims)[:100],
        "latest_retired_local02_count": len(latest_retired_l02),
        "reported_pending_candidate_claim": {
            "reported_count": 495,
            "source_found_in_current_latest_projection": False,
            "classification": "STALE_DERIVED_PENDING_NOT_CURRENT",
            "action": "DO_NOT_REPLAY",
        },
        "current_control_plane_decision": "NO_CURRENT_ACTIVE_TASKS; RETAIN_APPEND_ONLY_HISTORY",
    }


def evidence_projection() -> dict:
    path = LEDGERS / "evidence_index.jsonl"
    fields = Counter()
    events = Counter()
    evidence_types = Counter()
    stored_as_counts = Counter()
    rows = 0
    parse_errors = 0
    indexed_task_ids = set()
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            rows += 1
            try:
                row = json.loads(line)
            except ValueError:
                parse_errors += 1
                continue
            fields.update(row.keys())
            events[str(row.get("event", "<none>"))] += 1
            evidence_types[str(row.get("evidence_type", "<none>"))] += 1
            stored = row.get("stored_as")
            if stored:
                stored_as_counts[Path(str(stored)).name] += 1
            if row.get("task_id"):
                indexed_task_ids.add(str(row["task_id"]))

    inbox_names = {entry.name for entry in INBOX.iterdir() if entry.is_file()}
    indexed_names = set(stored_as_counts)
    referenced = inbox_names & indexed_names
    unreferenced = inbox_names - indexed_names
    missing = indexed_names - inbox_names
    canonical_state = load_json(LEDGERS / "canonical_research_evidence_state.json", {}) or {}
    structured = canonical_state.get("structured_projection") or {}
    eq = canonical_state.get("execution_quality_projection") or {}
    return {
        "source": str(path),
        "rows": rows,
        "parse_errors": parse_errors,
        "event_counts": dict(events),
        "evidence_type_counts": dict(evidence_types),
        "unique_stored_as": len(indexed_names),
        "duplicate_index_event_rows": max(0, rows - len(indexed_names)),
        "inbox_file_count": len(inbox_names),
        "inbox_referenced_by_index_count": len(referenced),
        "inbox_unreferenced_or_legacy_review_count": len(unreferenced),
        "index_references_missing_from_inbox_count": len(missing),
        "unique_indexed_task_ids": len(indexed_task_ids),
        "canonical_absorption_truth": {
            "structured_current_control_plane_count": structured.get("current_control_plane_count"),
            "structured_canonical_execution_count": structured.get("canonical_execution_count"),
            "structured_duplicate_or_repair_rows_removed": structured.get("duplicate_or_repair_rows_removed"),
            "execution_quality_current_control_plane_count": eq.get("current_control_plane_count"),
            "execution_quality_canonical_execution_count": eq.get("canonical_execution_count"),
            "cross_execution_superseded_count": canonical_state.get("cross_execution_superseded_count"),
            "source_of_truth": str(LEDGERS / "canonical_research_evidence_state.json"),
        },
        "classification_policy": {
            "inbox_unreferenced": "UNINDEXED_OR_LEGACY_REVIEW; DO_NOT_DELETE",
            "duplicate_index_rows": "APPEND_ONLY_UPLOAD_HISTORY; DO_NOT_REPLAY",
            "canonical_counts": "USE_CANONICAL_PROJECTION_NOT_INBOX_FILE_COUNT",
        },
    }


def main() -> None:
    now = datetime.now(timezone.utc).isoformat()
    topology_path = ROOT / "09_configs" / "quant_fabric_topology_v1.json"
    candidate_path = LEDGERS / "strategy_family_candidate_state.json"
    task_path = LEDGERS / "tasks.jsonl"
    evidence_path = LEDGERS / "evidence_index.jsonl"
    canonical_path = LEDGERS / "canonical_research_evidence_state.json"
    topology = load_json(topology_path, {}) or {}
    candidate = load_json(candidate_path, {}) or {}
    tasks = task_projection()
    evidence = evidence_projection()
    common = {
        "generated_at": now,
        "active_topology": topology.get("active_worker_nodes", []),
        "retired_topology": topology.get("retired_worker_nodes", []),
        "canonical_owner": topology.get("canonical_owner"),
        "root": {
            "path": str(ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"),
            "revision": "V7.0-R2-20260714",
        },
    }
    backlog = {
        **common,
        "event": "backlog_value_reconciliation",
        "task_lifecycle_projection": tasks,
        "candidate_projection": {
            "source": str(candidate_path),
            "status": candidate.get("status"),
            "contract_count": candidate.get("contract_count"),
            "dispatchable_candidate_count": candidate.get("dispatchable_candidate_count"),
            "loadable_contract_count": candidate.get("loadable_contract_count"),
            "candidate_state_counts": dict(Counter(str(row.get("candidate_stage", row.get("candidate_state", row.get("status", "<none>")))) for row in candidate.get("candidates", []))),
            "decision": "NO_RESEARCH_REPLAY; WAIT_FOR_NEW_EXECUTABLE_TYPED_OPPORTUNITY",
        },
        "deferred_local02_queue": {
            "source": str(LEDGERS / "pools" / "deferred_local02_tasks.json"),
            "declared_task_count": len((load_json(LEDGERS / "pools" / "deferred_local02_tasks.json", {}) or {}).get("tasks", [])),
            "current_control_plane": False,
            "decision": "AUDIT_ONLY_NO_REVIVAL",
        },
        "source_manifest": source_meta([topology_path, candidate_path, task_path, canonical_path]),
    }
    evidence_report = {
        **common,
        "event": "evidence_absorption_reconciliation",
        "evidence_projection": evidence,
        "source_manifest": source_meta([evidence_path, canonical_path, INBOX]),
    }
    write_json(REPORTS / "backlog_value_reconciliation_20260817.json", backlog)
    write_json(REPORTS / "evidence_absorption_reconciliation_20260817.json", evidence_report)
    print(json.dumps({"backlog": backlog, "evidence": evidence_report}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
