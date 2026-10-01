#!/usr/bin/env python3
"""Record a truthful Hub-side boundary when local-02 heartbeat stops."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
EVIDENCE = ROOT / "03_evidence/inbox"
TASK_ID = "codex-local02-heartbeat-runtime-boundary-20260715"
REPORT = REPORTS / "local02_heartbeat_runtime_boundary_20260715.json"
EVIDENCE_NAME = "2026-07-15T08-00-00_cloud-hub-01_local02_heartbeat_runtime_boundary.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def append_once(path: Path, key: str, value: str, record: dict) -> bool:
    lock_path = path.with_name(path.name + ".codex-local02-boundary.lock")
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


def main() -> int:
    timestamp = now_iso()
    state = json.loads((LEDGERS / "latest_node_state.json").read_text(encoding="utf-8"))
    row = (state.get("workers") or {}).get("local-02") or {}
    seen = datetime.fromisoformat(str(row.get("last_seen") or row.get("timestamp")).replace("Z", "+00:00"))
    age = round((datetime.now(timezone.utc) - seen).total_seconds(), 1)
    status = "RECOVERED" if age <= 180 else "BLOCKED_LOCAL02_HEARTBEAT"
    payload = {
        "event": "worker_runtime_boundary",
        "timestamp": timestamp,
        "task_id": TASK_ID,
        "status": status,
        "node_id": "local-02",
        "last_seen": row.get("last_seen"),
        "heartbeat_age_seconds": age,
        "worker_version": row.get("worker_version"),
        "package_hash": row.get("package_hash"),
        "current_task": row.get("current_task") or "",
        "observation": "No new local-02 heartbeat over three natural cycles; local-01 and Hub services remain healthy.",
        "causality": "No direct causal link to the Hub-only patch: worker package and Windows host were not modified.",
        "execution_boundary": "Hub records and waits; local-02 must prove recovery through the standard heartbeat/result/evidence chain.",
        "next_action": "Do not enqueue OOS. After local-02 heartbeat recovers, deliver the research-only data-continuity capability and rerun the same hash-pinned semivariance discovery.",
        "trading_authorization_changed": False,
    }
    atomic_json(REPORT, payload)
    evidence_path = EVIDENCE / EVIDENCE_NAME
    atomic_json(evidence_path, payload)
    evidence_written = append_once(LEDGERS / "evidence_index.jsonl", "task_id", TASK_ID, {
        "event": "evidence_upload",
        "timestamp": timestamp,
        "node_id": "cloud-hub-01",
        "task_id": TASK_ID,
        "evidence_type": "worker_runtime_boundary",
        "filename": EVIDENCE_NAME,
        "stored_as": EVIDENCE_NAME,
        "size_bytes": evidence_path.stat().st_size,
        "content_sha256": sha256(evidence_path),
        "source": "OpenAI Codex",
    })
    failure_id = "local02_heartbeat_stopped_after_research_completion_20260715"
    failure_written = append_once(LEDGERS / "failure_patterns.jsonl", "pattern_id", failure_id, {
        "event": "failure_pattern_observed",
        "timestamp": timestamp,
        "pattern_id": failure_id,
        "engineering_status": status,
        "description": payload["observation"],
        "immunity_rule": "Final acceptance must use fresh canonical heartbeat; do not infer worker health from task completion or package alignment.",
        "evidence_path": str(REPORT),
    })
    backlog_id = "local02_heartbeat_recovery_before_continuity_rerun_20260715"
    backlog_written = append_once(LEDGERS / "codex_followup_backlog.jsonl", "candidate_id", backlog_id, {
        "event": "codex_followup_candidate",
        "timestamp": timestamp,
        "candidate_id": backlog_id,
        "priority": "P0_RUNTIME_BOUNDARY",
        "status": status,
        "reason": "local-02 heartbeat must return before a data-continuity task can be meaningfully claimed.",
        "owner": "local-02 standard runtime recovery; Hub canonical verification",
        "live_forbidden": True,
    })
    print(json.dumps({
        "status": status,
        "report": str(REPORT),
        "evidence": str(evidence_path),
        "evidence_index_written": evidence_written,
        "failure_written": failure_written,
        "backlog_written": backlog_written,
        "heartbeat_age_seconds": age,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
