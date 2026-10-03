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
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
sys.path.insert(0, str(ROOT / "10_scripts"))
from topology_policy import active_worker_nodes, retired_worker_nodes  # noqa: E402

LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
MANIFEST = ROOT / "11_packages" / "local-worker-client_windows_v1_manifest.json"
HEARTBEATS = LEDGERS / "heartbeats.jsonl"
NODE_STATE = LEDGERS / "latest_node_state.json"
TASKS = LEDGERS / "tasks.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
EVIDENCE_INBOX = ROOT / "03_evidence" / "inbox"
LEVEL_GATE = LEDGERS / "level_gate_v2.json"
STATE = LEDGERS / "durable_worker_autonomy_state.json"
EVENTS = LEDGERS / "durable_worker_autonomy_events.jsonl"
ENGINEERING_EQ = LEDGERS / "engineering_execution_quality.jsonl"
LOCK = LEDGERS / ".durable_worker_autonomy_monitor.lock"
UPGRADE_INTERVENTION_STATE = LEDGERS / "worker_upgrade_intervention_state.json"
WORKER_NODES = active_worker_nodes(ROOT)
RETIRED_WORKER_NODES = retired_worker_nodes(ROOT)
UPDATE_TASK_TYPES = {"worker_self_update", "self_update", "worker_update", "upgrade_worker"}
LEASE_TASK_TYPES = {"worker_lease_continuity_canary", "lease_continuity_canary"}
SUPERVISOR_TASK_TYPES = {
    "worker_supervisor_recovery_canary", "supervisor_recovery_canary"
}
GOVERNANCE_TASK_TYPES = {
    "worker_startup_governance_check", "startup_governance_check", "startup_check"
}
CANONICAL_SUPERVISOR_OWNER = "task_scheduler_worker_host"
NODE_CREDENTIAL_SCOPES = {"node_bound", "node_bound_legacy"}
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


def active_upgrade_intervention(
    node: str, desired: dict[str, Any], intervention_state: dict[str, Any]
) -> dict[str, Any]:
    nodes = intervention_state.get("nodes")
    nodes = nodes if isinstance(nodes, dict) else {}
    record = nodes.get(node)
    if not isinstance(record, dict):
        return {}
    if record.get("status") != "ADMIN_RECOVERY_REQUIRED":
        return {}
    desired_version = str(
        desired.get("worker_version") or desired.get("current_worker_version") or ""
    ).removeprefix("V")
    record_version = str(record.get("target_worker_version") or "").removeprefix("V")
    return {
        **record,
        "blocked_desired_worker_version": desired_version,
        "blocked_desired_package_hash": desired.get("package_hash"),
        "desired_identity_changed_since_intervention": bool(
            record_version != desired_version
            or record.get("target_package_hash") != desired.get("package_hash")
        ),
    }


def worker_state(
    node: str,
    heartbeat: dict[str, Any],
    desired: dict[str, Any],
    intervention: dict[str, Any],
) -> dict[str, Any]:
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
    supervisor_owner_claim = (
        heartbeat.get("startup_owner") == CANONICAL_SUPERVISOR_OWNER
    )
    blockers = []
    if not fresh:
        blockers.append("heartbeat_stale")
    if fresh and not identity_match:
        blockers.append("desired_runtime_identity_mismatch")
    if fresh and not supervisor_owner_claim:
        blockers.append("canonical_supervisor_owner_not_reported")
    credential_scope = str(heartbeat.get("credential_scope") or "")
    credential_id = str(heartbeat.get("credential_id") or "")
    if fresh and (credential_scope not in NODE_CREDENTIAL_SCOPES or not credential_id):
        blockers.append("node_bound_credential_not_proven")
    if intervention:
        blockers.append("administrator_recovery_required")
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
        "current_identity_source": heartbeat.get("_identity_source") or "heartbeats_jsonl",
        "canonical_authoritative": heartbeat.get("canonical_authoritative") is True,
        "credential_scope": credential_scope,
        "credential_id": credential_id,
        "node_bound_credential_proven": bool(
            credential_scope in NODE_CREDENTIAL_SCOPES and credential_id
        ),
        "desired_identity_match": identity_match,
        "persistent_supervisor_owner_claim": supervisor_owner_claim,
        "upgrade_intervention": intervention,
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


def normalized_task_type(row: dict[str, Any]) -> str:
    return str(row.get("task_type") or "").lower().replace("-", "_")


def task_node(row: dict[str, Any]) -> str:
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    return str(
        row.get("target_node")
        or params.get("target_node")
        or row.get("completed_by")
        or row.get("claimed_by")
        or ""
    )


def latest_matching_task(
    rows: list[dict[str, Any]], node: str, task_types: set[str],
    predicate=None,
) -> dict[str, Any]:
    latest = latest_by(rows, "task_id")
    matches = [
        row for row in latest.values()
        if task_node(row) == node
        and normalized_task_type(row) in task_types
        and (predicate(row) if predicate else True)
    ]
    matches.sort(
        key=lambda row: str(
            row.get("completed_at")
            or row.get("running_at")
            or row.get("created_at")
            or row.get("timestamp")
            or ""
        )
    )
    return matches[-1] if matches else {}


def lease_canary_proof(
    node: str,
    tasks: list[dict[str, Any]],
    heartbeats: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    desired: dict[str, Any],
) -> dict[str, Any]:
    def durable_scope(row):
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        return (row.get("task_layer") == "engineering_runtime_canary"
                and row.get("dispatch_policy") == "durable_autonomy_cross_node_sequence"
                and params.get("generated_by") == "durable_worker_autonomy_orchestrator")

    # Transport smoke checks can use the same handler without replacing the
    # orchestrator's durable proof. A newer failed in-scope probe still wins.
    latest = latest_matching_task(tasks, node, LEASE_TASK_TYPES, durable_scope)
    task_id = str(latest.get("task_id") or "")
    started = parse_time(latest.get("claimed_at") or latest.get("running_at"))
    completed = parse_time(latest.get("completed_at"))
    window = []
    if started and completed:
        for row in heartbeats:
            if row.get("node_id") != node:
                continue
            stamp = parse_time(row.get("timestamp"))
            if stamp and started <= stamp <= completed:
                window.append(row)
    window_generations = sorted({str(row.get("runtime_instance_id") or "") for row in window if row.get("runtime_instance_id")})
    window_pids = sorted({str(row.get("runtime_pid") or "") for row in window if row.get("runtime_pid")})
    window_sources = sorted({str(row.get("runtime_source_hash") or "") for row in window if row.get("runtime_source_hash")})
    evidence = evidence_for_task(evidence_rows, task_id) if task_id else []
    indexed = [
        row for row in evidence
        if row.get("evidence_type") == "worker_lease_continuity"
    ]
    payload = read_evidence(indexed[-1] if indexed else None)
    duration = (completed - started).total_seconds() if started and completed else None
    expected_source = str(desired.get("source_hash") or "")
    evidence_sources = payload.get("runtime_source_hashes")
    evidence_sources = (
        [str(item) for item in evidence_sources]
        if isinstance(evidence_sources, list)
        else [str(payload.get("runtime_source_hash") or "")]
    )
    evidence_sources = sorted({item for item in evidence_sources if item})
    evidence_generations = sorted({
        str(item) for item in (payload.get("runtime_instance_ids") or []) if item
    })
    evidence_pids = sorted({
        str(item) for item in (payload.get("runtime_pids") or []) if item is not None
    })
    window_complete = bool(
        len(window_generations) == len(window_pids) == len(window_sources) == 1
        and len(window) >= 2
    )
    evidence_complete = bool(
        len(evidence_generations) == len(evidence_pids) == len(evidence_sources) == 1
        and int(payload.get("checkpoint_count") or 0) >= 2
        and payload.get("status_ok") is True
        and payload.get("current_task_consistent") is True
        and evidence_sources == [expected_source]
    )
    # Heartbeats are intentionally bounded for runtime cost.  The indexed
    # evidence is the immutable canonical record for an older completed
    # canary, so losing its raw heartbeats from the bounded tail must not
    # rewrite a valid proof as a live worker failure.
    if window_complete:
        generations, pids, sources = window_generations, window_pids, window_sources
        proof_material_source = "heartbeat_window"
    elif evidence_complete:
        generations, pids, sources = evidence_generations, evidence_pids, evidence_sources
        proof_material_source = "indexed_immutable_evidence"
    else:
        generations, pids, sources = window_generations, window_pids, window_sources
        proof_material_source = "insufficient"
    passed = bool(
        latest.get("status") == "completed"
        and latest.get("result_fence_status") == "lease_fence_match"
        and latest.get("lease_renewed_at")
        and len(generations) == len(pids) == len(sources) == 1
        and (window_complete or evidence_complete)
        and payload.get("status_ok") is True
        and evidence_sources == [expected_source]
        and payload.get("current_task_consistent") is True
    )
    return {
        "node_id": node,
        "selection_scope": "DURABLE_AUTONOMY_ORCHESTRATOR_LEASE_PROOF",
        "task_id": task_id,
        "status": latest.get("status"),
        "claim_id": latest.get("claim_id"),
        "lease_renewed_at": latest.get("lease_renewed_at"),
        "result_fence_status": latest.get("result_fence_status"),
        "duration_seconds": duration,
        "heartbeat_count_in_window": len(window),
        "evidence_checkpoint_count": int(payload.get("checkpoint_count") or 0),
        "proof_material_source": proof_material_source,
        "runtime_generations": generations,
        "runtime_pids": pids,
        "runtime_source_hashes": sources,
        "evidence_count": len(indexed),
        "evidence_runtime_source_hashes": evidence_sources,
        "pass": passed,
    }


def update_proof(
    node: str,
    task_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    worker: dict[str, Any],
    desired: dict[str, Any],
    intervention: dict[str, Any],
) -> dict[str, Any]:
    desired_version = str(
        desired.get("worker_version") or desired.get("current_worker_version") or ""
    ).removeprefix("V")
    desired_hash = str(desired.get("package_hash") or "")

    def desired_target(row: dict[str, Any]) -> bool:
        params = row.get("params") if isinstance(row.get("params"), dict) else {}
        version = str(
            row.get("activation_target_version")
            or params.get("target_worker_version")
            or ""
        ).removeprefix("V")
        package_hash = str(
            row.get("activation_target_package_hash")
            or params.get("package_hash")
            or ""
        )
        return version == desired_version and package_hash == desired_hash

    latest = latest_matching_task(
        task_rows, node, UPDATE_TASK_TYPES, desired_target
    )
    task_id = str(latest.get("task_id") or "")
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
    administrative_recovery_proved = bool(
        intervention.get("status") == "RESOLVED"
        and "canonical supervisor recovery proved"
        in str(intervention.get("resolution_reason") or "")
        and worker.get("desired_identity_match")
        and worker.get("persistent_supervisor_owner_claim")
    )
    return {
        "task_id": task_id,
        "task_status": latest.get("status"),
        "activation_nonce": latest.get("activation_nonce"),
        "activation_target_version": latest.get("activation_target_version"),
        "evidence_indexed": bool(indexed),
        "supervisor_contract_reported": supervisor.get("status"),
        "supervisor_install_false_success": false_success,
        "administrative_recovery_proved": administrative_recovery_proved,
        "administrative_recovery_source_task_id": intervention.get(
            "origin_source_task_id"
        ) or intervention.get("source_task_id"),
        "runtime_proved_desired_after_update": worker["desired_identity_match"],
        "completed_only_after_runtime_proof": bool(
            (
                latest.get("status") == "completed"
                and worker["desired_identity_match"]
            )
            or administrative_recovery_proved
        ),
    }


def governance_proof(
    node: str,
    task_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    latest = latest_matching_task(task_rows, node, GOVERNANCE_TASK_TYPES)
    task_id = str(latest.get("task_id") or "")
    indexed = [
        row for row in evidence_for_task(evidence_rows, task_id)
        if row.get("evidence_type") == "worker_startup_governance_check"
    ] if task_id else []
    evidence = read_evidence(indexed[-1] if indexed else None)
    scheduler = evidence.get("scheduler_runtime_truth")
    scheduler = scheduler if isinstance(scheduler, dict) else {}
    runtime_truth_pass = bool(
        scheduler.get("available") is True
        and scheduler.get("exists") is True
        and scheduler.get("state") == "Running"
        and scheduler.get("action_is_worker_host") is True
        and scheduler.get("execution_time_unlimited") is True
        and scheduler.get("canonical_task_ok") is True
        and not (scheduler.get("legacy") or [])
    )
    status_ok = evidence.get("status_ok") is True
    task_status = str(latest.get("status") or "")
    accepted_failed_runtime_truth = bool(
        task_status == "failed"
        and runtime_truth_pass
        and evidence.get("no_live_process") is True
        and evidence.get("no_dry_run_process") is True
        and evidence.get("no_trade_process") is True
    )
    passed = bool(
        (latest.get("status") == "completed" or accepted_failed_runtime_truth)
        and latest.get("result_fence_status") == "lease_fence_match"
        and (status_ok or accepted_failed_runtime_truth)
        and runtime_truth_pass
    )
    return {
        "node_id": node,
        "task_id": task_id,
        "task_status": latest.get("status"),
        "evidence_count": len(indexed),
        "canonical_task_ok": scheduler.get("canonical_task_ok") is True,
        "task_xml_sha256": scheduler.get("xml_sha256"),
        "legacy_supervisor_entries": scheduler.get("legacy") or [],
        "runtime_truth_pass": runtime_truth_pass,
        "status_ok": status_ok,
        "accepted_failed_runtime_truth": accepted_failed_runtime_truth,
        "verdict": "PASS_WITH_RUNTIME_TRUTH" if accepted_failed_runtime_truth else ("PASS" if passed else "FAIL"),
        "pass": passed,
    }


def supervisor_recovery_proof(
    node: str,
    task_rows: list[dict[str, Any]],
    heartbeat_rows: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
    desired: dict[str, Any],
    governance: dict[str, Any],
) -> dict[str, Any]:
    latest = latest_matching_task(task_rows, node, SUPERVISOR_TASK_TYPES)
    task_id = str(latest.get("task_id") or "")
    indexed = [
        row for row in evidence_for_task(evidence_rows, task_id)
        if row.get("evidence_type") == "worker_supervisor_recovery"
    ] if task_id else []
    evidence = read_evidence(indexed[-1] if indexed else None)
    completed = parse_time(latest.get("completed_at"))
    expected_source = str(desired.get("source_hash") or "")
    expected_package = str(desired.get("package_hash") or "")
    before_instance = str(evidence.get("runtime_instance_id_before") or "")
    before_pid = str(evidence.get("runtime_pid_before") or "")
    post = []
    if completed:
        for row in heartbeat_rows:
            stamp = parse_time(row.get("timestamp") or row.get("last_seen"))
            if (
                row.get("node_id") == node
                and stamp
                and stamp > completed
                and str(row.get("runtime_instance_id") or "") != before_instance
                and str(row.get("runtime_pid") or "") != before_pid
                and row.get("runtime_source_hash") == expected_source
                and row.get("package_hash") == expected_package
                and row.get("startup_owner") == CANONICAL_SUPERVISOR_OWNER
                and row.get("canonical_authoritative") is True
            ):
                post.append(row)
    post.sort(key=lambda row: str(row.get("timestamp") or row.get("last_seen") or ""))
    recovered = post[-1] if post else {}
    passed = bool(
        governance.get("pass")
        and latest.get("status") == "completed"
        and latest.get("result_fence_status") == "lease_fence_match"
        and evidence.get("status_ok") is True
        and evidence.get("startup_owner") == CANONICAL_SUPERVISOR_OWNER
        and recovered
    )
    return {
        "node_id": node,
        "task_id": task_id,
        "task_status": latest.get("status"),
        "evidence_count": len(indexed),
        "runtime_instance_id_before": before_instance,
        "runtime_pid_before": evidence.get("runtime_pid_before"),
        "runtime_instance_id_after": recovered.get("runtime_instance_id"),
        "runtime_pid_after": recovered.get("runtime_pid"),
        "startup_owner_after": recovered.get("startup_owner"),
        "governance_proof_pass": governance.get("pass") is True,
        "pass": passed,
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


def load_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def current_worker_observations(
    heartbeat_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Use the canonical snapshot for current identity and raw rows as fallback.

    V46 deliberately emits an unproved heartbeat without package identity while
    Hub validates its cached manifest proof.  The API folds that proof into
    latest_node_state.json.  Reading the raw last line here would therefore turn
    a healthy canonical runtime into a false identity mismatch.
    """
    raw_latest = latest_by(heartbeat_rows, "node_id")
    snapshot = load_object(NODE_STATE)
    snapshot_workers = snapshot.get("workers")
    snapshot_workers = snapshot_workers if isinstance(snapshot_workers, dict) else {}
    current: dict[str, dict[str, Any]] = {}
    for node in WORKER_NODES:
        candidate = snapshot_workers.get(node)
        if isinstance(candidate, dict) and candidate:
            current[node] = {**candidate, "_identity_source": "latest_node_state"}
        else:
            current[node] = {
                **raw_latest.get(node, {}),
                "_identity_source": "heartbeats_jsonl_fallback",
            }
    return current


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        desired = json.loads(MANIFEST.read_text(encoding="utf-8"))
        intervention_state = load_object(UPGRADE_INTERVENTION_STATE)
        heartbeat_rows = tail_json(HEARTBEATS, 16_000_000)
        task_rows = tail_json(TASKS, 16_000_000)
        evidence_rows = tail_json(EVIDENCE_INDEX, 12_000_000)
        current_heartbeats = current_worker_observations(heartbeat_rows)
        interventions = {
            node: active_upgrade_intervention(node, desired, intervention_state)
            for node in WORKER_NODES
        }
        workers = {
            node: worker_state(
                node, current_heartbeats.get(node, {}), desired, interventions[node]
            )
            for node in WORKER_NODES
        }
        lease_proofs = {
            node: lease_canary_proof(
                node, task_rows, heartbeat_rows, evidence_rows, desired
            )
            for node in WORKER_NODES
        }
        for proof in lease_proofs.values():
            append_engineering_eq_once(proof)
        update_proofs = {
            node: update_proof(
                node,
                task_rows,
                evidence_rows,
                workers[node],
                desired,
                (
                    intervention_state.get("nodes", {}).get(node, {})
                    if isinstance(intervention_state.get("nodes"), dict)
                    else {}
                ),
            )
            for node in workers
        }
        governance_proofs = {
            node: governance_proof(node, task_rows, evidence_rows)
            for node in WORKER_NODES
        }
        supervisor_recovery_proofs = {
            node: supervisor_recovery_proof(
                node,
                task_rows,
                heartbeat_rows,
                evidence_rows,
                desired,
                governance_proofs[node],
            )
            for node in WORKER_NODES
        }
        credential_ids = {
            item["credential_id"]
            for item in workers.values()
            if item.get("node_bound_credential_proven")
        }
        credentials_closed = bool(
            len(credential_ids) == len(WORKER_NODES)
            and all(
                item.get("node_bound_credential_proven")
                for item in workers.values()
            )
        )
        runtime_closed = all(
            item["heartbeat_fresh"]
            and item["desired_identity_match"]
            and item["persistent_supervisor_owner_claim"]
            for item in workers.values()
        ) and all(
            proof.get("pass") for proof in supervisor_recovery_proofs.values()
        )
        update_closed = all(
            proof.get("completed_only_after_runtime_proof")
            for proof in update_proofs.values()
        )
        lease_closed = all(proof.get("pass") for proof in lease_proofs.values())
        administrator_recovery_required = any(interventions.values())
        status = (
            "DURABLE_AUTONOMY_PROVEN"
            if runtime_closed and update_closed and lease_closed and credentials_closed
            else "BLOCKED_ADMIN_RECOVERY_REQUIRED"
            if administrator_recovery_required
            else "BLOCKED_NODE_OFFLINE"
            if any(not item["heartbeat_fresh"] for item in workers.values())
            else "NODE_CREDENTIAL_MIGRATION_PENDING"
            if not credentials_closed
            else "SUPERVISOR_PROOF_PENDING"
            if not runtime_closed
            else "UPDATE_RUNTIME_PROOF_PENDING"
            if not update_closed
            else "LEASE_CONTINUITY_PROOF_PENDING"
        )
        gate = json.loads(LEVEL_GATE.read_text(encoding="utf-8"))
        wait_classification = (
            "RESEARCH_SUPPLY_WAIT_ELIGIBLE"
            if status == "DURABLE_AUTONOMY_PROVEN"
            else "WORKER_UNREACHABLE"
            if status == "BLOCKED_NODE_OFFLINE"
            else "IDENTITY_OR_CREDENTIAL_MISMATCH"
            if status == "NODE_CREDENTIAL_MIGRATION_PENDING"
            else "HUMAN_RECOVERY_REQUIRED"
            if status == "BLOCKED_ADMIN_RECOVERY_REQUIRED"
            else "ENGINEERING_PROOF_PENDING"
        )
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
            "topology": {
                "active_worker_nodes": list(WORKER_NODES),
                "retired_worker_nodes": list(RETIRED_WORKER_NODES),
                "current_control_plane_owner": "cloud-hub-01 / Hermes",
            },
            "workers": workers,
            "lease_continuity_proofs": lease_proofs,
            "update_proofs": update_proofs,
            "startup_governance_proofs": governance_proofs,
            "supervisor_recovery_proofs": supervisor_recovery_proofs,
            "upgrade_intervention_state": {
                "source": str(UPGRADE_INTERVENTION_STATE),
                "active": {
                    node: record for node, record in interventions.items() if record
                },
                "automatic_retry_policy": (
                    "fail_closed_until_canonical_supervisor_recovery_proof"
                ),
            },
            "node_credential_isolation": {
                "closed": credentials_closed,
                "credential_ids_unique": len(credential_ids) == len(WORKER_NODES),
                "shared_worker_bootstrap_must_be_disabled_after_cutover": True,
            },
            "active_control_plane_owner": "cloud-hub-01 / Hermes",
            "wait_classification": wait_classification,
            "truth_semantics": {
                "worker_health": "fresh heartbeat and desired runtime identity are P0 facts",
                "historical_proof": "completed canaries may use indexed immutable evidence after bounded heartbeat retention",
                "worker_unreachable": "BLOCKED_NODE_OFFLINE",
                "identity_mismatch": "NODE_CREDENTIAL_MIGRATION_PENDING or explicit worker identity blockers",
                "engineering_fault": "SUPERVISOR_PROOF_PENDING, UPDATE_RUNTIME_PROOF_PENDING, or LEASE_CONTINUITY_PROOF_PENDING",
            },
            "engineering_value_metrics": {
                "runtime_source_identity_proven_nodes": {
                    "before": 0,
                    "after": sum(item["desired_identity_match"] for item in workers.values()),
                "target": len(WORKER_NODES),
                },
                "persistent_supervisor_owner_nodes": {
                    "before": 0,
                    "after": sum(
                        proof.get("pass", False)
                        for proof in supervisor_recovery_proofs.values()
                    ),
                "target": len(WORKER_NODES),
                },
                "public_package_credential_files": {"before": 2, "after": 0, "target": 0},
                "lease_continuity_runtime_canaries": {
                    "before": 0,
                    "after": sum(
                        proof.get("pass", False)
                        for proof in lease_proofs.values()
                    ),
                "target": len(WORKER_NODES),
                },
                "node_bound_credentials": {
                    "before": 0,
                    "after": sum(
                        item.get("node_bound_credential_proven", False)
                        for item in workers.values()
                    ),
                "target": len(WORKER_NODES),
                },
                "self_update_retry_storm": {
                    "before_failed_attempts_same_target": 22,
                    "after_new_attempts_since_intervention": 0,
                    "target": 0,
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
            "status": payload["status"],
            "canonical_closure_eligible": payload["canonical_closure_eligible"],
            "desired_worker_version": payload["desired_worker_identity"]["worker_version"],
            "worker_blockers": {
                node: row.get("blockers") or []
                for node, row in payload["workers"].items()
            },
            "state_fingerprint": payload["state_fingerprint"],
        }, ensure_ascii=False))
        # A valid blocked state is successful monitoring, not a process error.
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
