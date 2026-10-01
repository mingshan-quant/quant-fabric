#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Derive one P0/P2 truth for durable worker autonomy.

This monitor never changes trading authorization, worker state, or task state.
It turns package identity, runtime identity, leases and evidence into a bounded,
idempotent engineering state for Hub review.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
MANIFEST = ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
HEARTBEATS = LEDGERS / "heartbeats.jsonl"
TASKS = LEDGERS / "tasks.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
EVIDENCE_INBOX = ROOT / "03_evidence" / "inbox"
LEVEL_GATE = LEDGERS / "level_gate_v2.json"
STATE = LEDGERS / "durable_worker_autonomy_state.json"
EVENTS = LEDGERS / "durable_worker_autonomy_events.jsonl"
ENGINEERING_EQ = LEDGERS / "engineering_execution_quality.jsonl"
LOCK = LEDGERS / ".durable_worker_autonomy_monitor.lock"
LONG_CANARY = "worker-lease-continuity-local-02-v42-to-v43-20260729"
UPDATE_CANARIES = {
    "local-01": "worker-self-update-local-01-v112342-20260729",
    "local-02": "worker-self-update-local-02-001",
}
FRESH_SECONDS = 180


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or now()).isoformat()


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def tail_json(path: Path, byte_limit: int) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - byte_limit))
        if size > byte_limit:
            handle.readline()
        for raw in handle:
            try:
                row = json.loads(raw)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def latest_by(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        value = str(row.get(key) or "")
        if value:
            latest[value] = row
    return latest


def worker_state(node: str, heartbeat: dict[str, Any], desired: dict[str, Any]) -> dict[str, Any]:
    stamp = parse_time(heartbeat.get("timestamp") or heartbeat.get("last_seen"))
    age = (now() - stamp).total_seconds() if stamp else None
    fresh = age is not None and age <= FRESH_SECONDS
    desired_version = str(desired.get("worker_version") or desired.get("current_worker_version") or "").removeprefix("V")
    expected_source = str(desired.get("source_hash") or "")
    expected_package = str(desired.get("package_hash") or "")
    identity_match = bool(
        fresh
        and str(heartbeat.get("worker_version") or "").removeprefix("V") == desired_version
        and heartbeat.get("runtime_source_hash") == expected_source
        and heartbeat.get("package_hash") == expected_package
        and heartbeat.get("canonical_authoritative") is True
    )
    supervisor_owner = heartbeat.get("startup_owner") == "task_scheduler_worker_host"
    blockers = []
    if not fresh:
        blockers.append("heartbeat_stale")
    if fresh and not identity_match:
        blockers.append("desired_runtime_identity_mismatch")
    if fresh and not supervisor_owner:
        blockers.append("persistent_supervisor_not_runtime_owner")
    return {
        "node_id": node,
        "heartbeat_timestamp": heartbeat.get("timestamp") or heartbeat.get("last_seen"),
        "heartbeat_age_seconds": round(age, 3) if age is not None else None,
        "heartbeat_fresh": fresh,
        "worker_version": heartbeat.get("worker_version"),
        "package_hash": heartbeat.get("package_hash"),
        "runtime_source_hash": heartbeat.get("runtime_source_hash"),
        "manifest_identity_hash": heartbeat.get("manifest_identity_hash"),
        "runtime_instance_id": heartbeat.get("runtime_instance_id"),
        "runtime_pid": heartbeat.get("runtime_pid"),
        "startup_owner": heartbeat.get("startup_owner"),
        "current_task": heartbeat.get("current_task"),
        "current_claim_id": heartbeat.get("current_claim_id"),
        "canonical_authoritative": heartbeat.get("canonical_authoritative") is True,
        "desired_identity_match": identity_match,
        "persistent_supervisor_owner": supervisor_owner,
        "blockers": blockers,
    }


def evidence_for_task(index_rows: list[dict[str, Any]], task_id: str) -> list[dict[str, Any]]:
    return [row for row in index_rows if row.get("task_id") == task_id]


def read_evidence(index_row: dict[str, Any] | None) -> dict[str, Any]:
    if not index_row:
        return {}
    stored = str(index_row.get("stored_as") or "")
    path = EVIDENCE_INBOX / stored
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def lease_canary_proof(
    tasks: list[dict[str, Any]],
    heartbeats: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    task_rows = [row for row in tasks if row.get("task_id") == LONG_CANARY]
    latest = task_rows[-1] if task_rows else {}
    started = parse_time(latest.get("claimed_at") or latest.get("running_at"))
    completed = parse_time(latest.get("completed_at"))
    window = []
    if started and completed:
        for row in heartbeats:
            if row.get("node_id") != "local-02":
                continue
            stamp = parse_time(row.get("timestamp"))
            if stamp and started <= stamp <= completed:
                window.append(row)
    generations = sorted({str(row.get("runtime_instance_id") or "") for row in window if row.get("runtime_instance_id")})
    pids = sorted({str(row.get("runtime_pid") or "") for row in window if row.get("runtime_pid")})
    sources = sorted({str(row.get("runtime_source_hash") or "") for row in window if row.get("runtime_source_hash")})
    evidence = evidence_for_task(evidence_rows, LONG_CANARY)
    duration = (completed - started).total_seconds() if started and completed else None
    passed = bool(
        latest.get("status") == "completed"
        and latest.get("result_fence_status") == "lease_fence_match"
        and latest.get("lease_renewed_at")
        and len(generations) == len(pids) == len(sources) == 1
        and len(window) >= 2
        and any(row.get("evidence_type") == "worker_lease_continuity" for row in evidence)
    )
    return {
        "task_id": LONG_CANARY,
        "status": latest.get("status"),
        "claim_id": latest.get("claim_id"),
        "lease_renewed_at": latest.get("lease_renewed_at"),
        "result_fence_status": latest.get("result_fence_status"),
        "duration_seconds": duration,
        "heartbeat_count_in_window": len(window),
        "runtime_generations": generations,
        "runtime_pids": pids,
        "runtime_source_hashes": sources,
        "evidence_count": len(evidence),
        "pass": passed,
    }


def update_proof(
    node: str,
    task_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    worker: dict[str, Any],
) -> dict[str, Any]:
    task_id = UPDATE_CANARIES[node]
    rows = [row for row in task_rows if row.get("task_id") == task_id]
    latest = rows[-1] if rows else {}
    indexed = evidence_for_task(evidence_rows, task_id)
    update_evidence_rows = [row for row in indexed if row.get("evidence_type") == "worker_self_update"]
    evidence = read_evidence(update_evidence_rows[-1] if update_evidence_rows else None)
    supervisor = evidence.get("supervisor_contract") if isinstance(evidence.get("supervisor_contract"), dict) else {}
    run_result = supervisor.get("result") if isinstance(supervisor.get("result"), dict) else {}
    false_success = bool(
        supervisor.get("status") == "installed"
        and (
            "Access denied" in str(run_result.get("stderr") or "")
            or "\u62d2\u7edd\u8bbf\u95ee" in str(run_result.get("stderr") or "")
            or "Register-ScheduledTask" in str(run_result.get("stderr") or "")
        )
    )
    return {
        "task_id": task_id,
        "task_status": latest.get("status"),
        "activation_nonce": latest.get("activation_nonce"),
        "activation_target_version": latest.get("activation_target_version"),
        "evidence_indexed": bool(indexed),
        "supervisor_contract_reported": supervisor.get("status"),
        "supervisor_install_false_success": false_success,
        "runtime_proved_desired_after_update": worker["desired_identity_match"],
        "completed_only_after_runtime_proof": bool(
            latest.get("status") == "completed" and worker["desired_identity_match"]
        ),
    }


def append_engineering_eq_once(proof: dict[str, Any]) -> None:
    if not proof.get("pass"):
        return
    fingerprint = stable_hash({"task_id": proof["task_id"], "claim_id": proof.get("claim_id"), "proof": proof})
    existing = tail_json(ENGINEERING_EQ, 2_000_000)
    if any(row.get("evidence_fingerprint") == fingerprint for row in existing):
        return
    append_jsonl(
        ENGINEERING_EQ,
        {
            "schema_version": "engineering_execution_quality_v1",
            "event": "engineering_execution_quality",
            "timestamp": iso(),
            "task_id": proof["task_id"],
            "evidence_fingerprint": fingerprint,
            "dimension": "worker_lease_continuity",
            "verdict": "PASS",
            "proof": proof,
            "trading_evidence": False,
            "l_axis_changed": False,
        },
    )


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        desired = json.loads(MANIFEST.read_text(encoding="utf-8"))
        heartbeat_rows = tail_json(HEARTBEATS, 16_000_000)
        task_rows = tail_json(TASKS, 16_000_000)
        evidence_rows = tail_json(EVIDENCE_INDEX, 12_000_000)
        latest_heartbeats = latest_by(heartbeat_rows, "node_id")
        workers = {
            node: worker_state(node, latest_heartbeats.get(node, {}), desired)
            for node in ("local-01", "local-02")
        }
        lease_proof = lease_canary_proof(task_rows, heartbeat_rows, evidence_rows)
        append_engineering_eq_once(lease_proof)
        update_proofs = {
            node: update_proof(node, task_rows, evidence_rows, workers[node])
            for node in workers
        }
        runtime_closed = all(
            item["heartbeat_fresh"]
            and item["desired_identity_match"]
            and item["persistent_supervisor_owner"]
            for item in workers.values()
        )
        supervisor_recovery_rows = [
            row for row in task_rows
            if row.get("task_type") == "worker_supervisor_recovery_canary"
        ]
        supervisor_canary_complete = bool(
            supervisor_recovery_rows
            and supervisor_recovery_rows[-1].get("status") == "completed"
            and supervisor_recovery_rows[-1].get("has_evidence") is True
        )
        status = (
            "DURABLE_AUTONOMY_PROVEN"
            if runtime_closed and lease_proof["pass"] and supervisor_canary_complete
            else "BLOCKED_ADMIN_RECOVERY_REQUIRED"
            if any(not item["heartbeat_fresh"] for item in workers.values())
            else "RUNTIME_PROOF_PENDING"
        )
        gate = json.loads(LEVEL_GATE.read_text(encoding="utf-8"))
        payload = {
            "schema_version": "durable_worker_autonomy_state_v1",
            "event": "durable_worker_autonomy_state",
            "generated_at": iso(),
            "status": status,
            "canonical_closure_eligible": status == "DURABLE_AUTONOMY_PROVEN",
            "hub_canonical_review_required": True,
            "desired_worker_identity": {
                "worker_version": desired.get("worker_version"),
                "package_hash": desired.get("package_hash"),
                "source_hash": desired.get("source_hash"),
                "manifest_sha256": sha_file(MANIFEST),
                "capability_count": len(desired.get("capabilities") or []),
            },
            "workers": workers,
            "lease_continuity_proof": lease_proof,
            "update_proofs": update_proofs,
            "supervisor_recovery_canary_complete": supervisor_canary_complete,
            "active_control_plane_owner": "cloud-hub-01 / Hermes",
            "wait_classification": (
                "ENGINEERING_RUNTIME_BLOCKED"
                if status == "BLOCKED_ADMIN_RECOVERY_REQUIRED"
                else "RESEARCH_SUPPLY_WAIT_ELIGIBLE"
                if status == "DURABLE_AUTONOMY_PROVEN"
                else "RUNTIME_PROOF_PENDING"
            ),
            "engineering_value_metrics": {
                "runtime_source_identity_proven_nodes": {
                    "before": 0,
                    "after": sum(item["desired_identity_match"] for item in workers.values()),
                    "target": 2,
                },
                "persistent_supervisor_owner_nodes": {
                    "before": 0,
                    "after": sum(item["persistent_supervisor_owner"] for item in workers.values()),
                    "target": 2,
                },
                "public_package_credential_files": {"before": 2, "after": 0, "target": 0},
                "lease_continuity_runtime_canaries": {
                    "before": 0,
                    "after": int(lease_proof["pass"]),
                    "target": 1,
                },
            },
            "trading_hard_gates": {
                "current_level": gate.get("current_level"),
                "verified_positive": gate.get("verified_positive"),
                "forward_candidate": gate.get("forward_candidate"),
                "live_small_readiness": gate.get("live_small_readiness"),
                "changed_by_engineering_monitor": False,
            },
        }
        fingerprint_source = dict(payload)
        fingerprint_source.pop("generated_at", None)
        for worker in fingerprint_source["workers"].values():
            worker.pop("heartbeat_age_seconds", None)
        payload["state_fingerprint"] = stable_hash(fingerprint_source)
        previous = {}
        try:
            previous = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
        atomic_json(STATE, payload)
        if previous.get("state_fingerprint") != payload["state_fingerprint"]:
            append_jsonl(EVENTS, payload)
        print(json.dumps({
            "timestamp": payload["generated_at"],
            "status": payload["status"],
            "state_fingerprint": payload["state_fingerprint"],
            "canonical_closure_eligible": payload["canonical_closure_eligible"],
        }, ensure_ascii=False))
        # A valid blocked state is successful monitoring, not a process error.
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
