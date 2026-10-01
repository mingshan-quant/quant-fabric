#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Emit the minimum cross-node canary sequence for durable autonomy proof."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from safe_task_ingestion import ingest_tasks
from topology_policy import active_worker_nodes
from v8_canonical_kernel import submit_command as v8_submit_command


ROOT = Path("/opt/quant-fabric")
MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
NODE_STATE = ROOT / "14_ledgers/latest_node_state.json"
TASKS = ROOT / "14_ledgers/tasks.jsonl"
INTERVENTIONS = ROOT / "14_ledgers/worker_upgrade_intervention_state.json"
SECURITY_STATE = ROOT / "14_ledgers/worker_security_cutover_state.json"
DURABLE_STATE = ROOT / "14_ledgers/durable_worker_autonomy_state.json"
STATE = ROOT / "14_ledgers/durable_worker_autonomy_orchestrator_state.json"
EVENTS = ROOT / "14_ledgers/durable_worker_autonomy_orchestrator_events.jsonl"
LOCK = ROOT / "14_ledgers/.durable_worker_autonomy_orchestrator.lock"
MONITOR = ROOT / "10_scripts/durable_worker_autonomy_monitor.py"
NODES = active_worker_nodes(ROOT)
CANONICAL_OWNER = "task_scheduler_worker_host"
NODE_SCOPES = {"node_bound", "node_bound_legacy"}
TERMINAL_FAILURE = {"failed", "partial", "superseded", "cancelled", "stale_claim"}
FRESH_SECONDS = 180
GOVERNANCE_RECHECK_COOLDOWN_SECONDS = 300
GOVERNANCE_RECHECK_MAX_ATTEMPTS = 3


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_version(value: Any) -> str:
    text = str(value or "").strip()
    return text[1:] if text[:1].lower() == "v" else text


def load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def tail_json(path: Path, byte_limit: int = 20_000_000) -> list[dict[str, Any]]:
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
                value = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                rows.append(value)
    return rows


def latest_tasks() -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in tail_json(TASKS):
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    return latest


def supersede_stale_canaries(
    tasks: dict[str, dict[str, Any]],
    ids: dict[str, str],
    manifest: dict[str, Any],
    generation: str,
) -> list[str]:
    """Retire active canaries from older runtime generations through V8.

    Old task rows remain append-only history. Only pending/claimed/running
    durable-autonomy canaries that no longer match the current generation are
    superseded, so a restarted Worker cannot execute two generations of the
    same governance sequence.
    """
    prefix = f"durable-autonomy-{manifest_identity(manifest)[:16]}-"
    replacements = {
        "worker_startup_governance_check": ids.get("governance_local_01", ""),
        "worker_lease_continuity_canary": ids.get("phase_a_lease_local_01", ""),
        "worker_supervisor_recovery_canary": ids.get("phase_b_recovery_local_01", ""),
    }
    updates: list[dict[str, Any]] = []
    for task_id, task in tasks.items():
        task_type = str(task.get("task_type") or "")
        if (
            not task_id.startswith(prefix)
            or task_id in set(ids.values())
            or task.get("task_layer") != "engineering_runtime_canary"
            or task.get("dispatch_policy") != "durable_autonomy_cross_node_sequence"
            or task.get("status") not in {"pending", "claimed", "running"}
            or not replacements.get(task_type)
        ):
            continue
        update = dict(task)
        update.update(
            {
                "event": "task_lifecycle",
                "timestamp": now_iso(),
                "status": "superseded",
                "result_status": "superseded",
                "superseded_reason": (
                    f"runtime generation {generation} selected; "
                    "older durable-autonomy canary is audit-only"
                ),
                "superseded_by": replacements[task_type],
                "superseded_generation": generation,
            }
        )
        updates.append(update)
    if not updates:
        return []
    task_ids_to_supersede = sorted(str(item["task_id"]) for item in updates)
    command_id = "task_supersede:" + stable_hash(task_ids_to_supersede + [generation])
    v8_submit_command(
        command_id,
        "task_supersede",
        [(TASKS, item) for item in updates],
        root=ROOT,
        metadata={
            "source": "durable_worker_autonomy_orchestrator",
            "reason": "stale_runtime_generation_canary",
            "generation": generation,
            "task_ids": task_ids_to_supersede,
        },
    )
    append_event(
        {
            "event": "stale_canaries_superseded",
            "timestamp": now_iso(),
            "generation": generation,
            "task_ids": task_ids_to_supersede,
            "superseded_by": {
                item["task_id"]: item["superseded_by"] for item in updates
            },
        }
    )
    return task_ids_to_supersede


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def manifest_identity(manifest: dict[str, Any]) -> str:
    return stable_hash(manifest)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_event(payload: dict[str, Any]) -> None:
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def worker_readiness(manifest: dict[str, Any], node_state: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    workers = node_state.get("workers")
    workers = workers if isinstance(workers, dict) else node_state
    desired_version = normalize_version(manifest.get("worker_version"))
    desired_identity = manifest_identity(manifest)
    result: dict[str, Any] = {}
    for node in NODES:
        row = workers.get(node) if isinstance(workers, dict) else {}
        row = row if isinstance(row, dict) else {}
        stamp = parse_time(row.get("timestamp") or row.get("last_seen"))
        age = (datetime.now(timezone.utc) - stamp).total_seconds() if stamp else None
        checks = {
            "fresh": age is not None and age <= FRESH_SECONDS,
            "version": normalize_version(row.get("worker_version")) == desired_version,
            "package": row.get("package_hash") == manifest.get("package_hash"),
            "source": row.get("runtime_source_hash") == manifest.get("source_hash"),
            "manifest": row.get("manifest_identity_hash") == desired_identity,
            "supervisor": row.get("startup_owner") == CANONICAL_OWNER,
            "credential": row.get("credential_scope") in NODE_SCOPES and bool(row.get("credential_id")),
            "idle": not row.get("current_task") and not row.get("current_claim_id"),
            "canonical": row.get("canonical_authoritative") is True,
        }
        result[node] = {
            "checks": checks,
            "pass": all(checks.values()),
            "heartbeat_at": stamp.isoformat() if stamp else "",
            "current_task": row.get("current_task"),
        }
    return result, all(item["pass"] for item in result.values())


def active_interventions() -> dict[str, Any]:
    state = load_object(INTERVENTIONS)
    nodes = state.get("nodes") if isinstance(state.get("nodes"), dict) else {}
    return {
        node: record
        for node, record in nodes.items()
        if node in NODES
        and isinstance(record, dict)
        and record.get("status") == "ADMIN_RECOVERY_REQUIRED"
    }


def runtime_generation(node_state: dict[str, Any]) -> str:
    """Return a stable, task-id-safe anchor for the active runtime generation."""
    workers = node_state.get("workers")
    workers = workers if isinstance(workers, dict) else node_state
    values = []
    for node in NODES:
        row = workers.get(node) if isinstance(workers, dict) else {}
        row = row if isinstance(row, dict) else {}
        value = str(row.get("runtime_instance_id") or row.get("worker_generation") or "")
        if value:
            values.append(f"{node}:{value}")
    return stable_hash(values)[:16] if values else "unknown"


def canary_generation(
    previous: dict[str, Any],
    durable: dict[str, Any],
    node_state: dict[str, Any],
    worker_ready: bool,
) -> str:
    """Keep one canary generation until a fresh worker recovery is observable.

    A new authenticated runtime generation is a control-plane event. Once the
    canonical readiness checks pass, it must supersede an older generation's
    stale task labels without deleting those historical tasks or replaying them.
    """
    current = runtime_generation(node_state)
    stored = str(previous.get("canary_generation") or "")
    if not stored:
        return current
    if (
        worker_ready
        and current not in {"", "unknown"}
        and current != stored
    ):
        return current
    if previous.get("phase") == "DURABLE_CANARY_SEQUENCE_COMPLETED":
        node = NODES[0] if len(NODES) == 1 else ""
        proof = (durable.get("supervisor_recovery_proofs", {}).get(node, {}) or {})
        expected_after = str(proof.get("runtime_instance_id_after") or "")
        if expected_after and current != stable_hash([f"{node}:{expected_after}"])[:16]:
            return current
    return stored


def task_ids(manifest: dict[str, Any], generation: str) -> dict[str, str]:
    release = manifest_identity(manifest)[:16]
    prefix = f"durable-autonomy-{release}-{generation}"
    return {
        "governance_local_01": f"{prefix}-governance-local-01",
        "governance_local_02": f"{prefix}-governance-local-02",
        "phase_a_lease_local_01": f"{prefix}-phase-a-lease-local-01",
        "phase_a_recovery_local_02": f"{prefix}-phase-a-recovery-local-02",
        "phase_b_lease_local_02": f"{prefix}-phase-b-lease-local-02",
        "phase_b_recovery_local_01": f"{prefix}-phase-b-recovery-local-01",
    }


def task_contract(manifest: dict[str, Any], task_type: str) -> dict[str, Any]:
    version = str(manifest.get("worker_version") or "")
    capabilities = {
        "worker_startup_governance_check": ["startup_governance_check"],
        "worker_lease_continuity_canary": ["worker_lease_continuity_canary_v1123_42"],
        "worker_supervisor_recovery_canary": [
            "worker_supervisor_recovery_canary_v1123_43",
            "worker_transactional_supervisor_install_v1123_44",
            "worker_preexit_host_handoff_v1123_44",
        ],
    }.get(task_type, [])
    advertised = set(manifest.get("capabilities") or [])
    missing = sorted(set(capabilities) - advertised)
    if not version or missing:
        raise ValueError(
            "desired_worker_contract_incomplete:"
            + ("missing_version" if not version else "missing_capabilities=" + "|".join(missing))
        )
    return {
        "require_worker_version": version,
        "required_capabilities": capabilities,
        "enforce_capabilities": True,
    }


def task(
    manifest: dict[str, Any],
    task_id: str,
    task_type: str,
    node: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    created_at = now_iso()
    signature = stable_hash({"task_id": task_id, "task_type": task_type, "node": node, "params": params})
    return {
        "event": "task_created",
        "task_id": task_id,
        "task_type": task_type,
        "target_node": node,
        "status": "pending",
        "task_layer": "engineering_runtime_canary",
        "source_dimension": "stability",
        "source_metric": "durable_worker_autonomy",
        "mode": "light",
        "priority": 98,
        "params": {
            **params,
            **task_contract(manifest, task_type),
            "generated_by": "durable_worker_autonomy_orchestrator",
            "governance_signature": f"qf:{signature[:20]}",
            "research_only": True,
            "no_trading": True,
        },
        "expected_evidence": [task_type],
        "live_forbidden": True,
        "deploy_forbidden": True,
        "dispatch_policy": "durable_autonomy_cross_node_sequence",
        "timestamp": created_at,
        "created_at": created_at,
    }


def emit(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return ingest_tasks(
        rows,
        source="durable_worker_autonomy_orchestrator",
        protect_hot=False,
        dry_run=False,
        payload_label="durable_worker_autonomy_canary_sequence",
        write_evidence=True,
    )


def status_of(tasks: dict[str, dict[str, Any]], task_id: str) -> str:
    return str((tasks.get(task_id) or {}).get("status") or "missing").lower()


def governance_recheck_fingerprint(
    task: dict[str, Any], node_state: dict[str, Any], generation: str
) -> str:
    """Bind a bounded retry to the failed attempt and observed runtime.

    A retry is a new formal task attempt, never a rewrite of the failed row.
    The runtime fields make a package/identity change a valid reopen signal;
    the cooldown makes a repaired scheduler discoverable without a task storm.
    """
    workers = node_state.get("workers")
    workers = workers if isinstance(workers, dict) else node_state
    worker = workers.get(NODES[0], {}) if isinstance(workers, dict) and NODES else {}
    worker = worker if isinstance(worker, dict) else {}
    return stable_hash(
        {
            "generation": generation,
            "task_type": task.get("task_type") or "worker_startup_governance_check",
            "worker_version": worker.get("worker_version"),
            "package_hash": worker.get("package_hash"),
            "runtime_source_hash": worker.get("runtime_source_hash"),
            "manifest_identity_hash": worker.get("manifest_identity_hash"),
        }
    )


def governance_recheck_due(
    previous: dict[str, Any],
    task: dict[str, Any],
    node_state: dict[str, Any],
    generation: str,
) -> tuple[bool, dict[str, Any]]:
    """Permit a bounded same-generation reopen after a terminal failure.

    This is intentionally conservative: no PASS is inferred from a new
    heartbeat.  The next attempt must return a fresh raw governance result.
    A changed runtime/package fingerprint reopens immediately; otherwise a
    five-minute cooldown permits discovery of a Windows-side repair.  At most
    three attempts are opened for one failure fingerprint.
    """
    if str(task.get("status") or "").lower() not in TERMINAL_FAILURE:
        return False, {}
    prior = previous.get("governance_recheck")
    prior = prior if isinstance(prior, dict) else {}
    fingerprint = governance_recheck_fingerprint(task, node_state, generation)
    attempts = int(prior.get("attempts") or 0)
    prior_fingerprint = str(prior.get("failure_fingerprint") or "")
    if prior_fingerprint != fingerprint:
        return True, {
            "attempts": 0,
            "failure_fingerprint": fingerprint,
            "reason": "new_failure_or_runtime_identity",
        }
    if attempts >= GOVERNANCE_RECHECK_MAX_ATTEMPTS:
        return False, {
            "attempts": attempts,
            "failure_fingerprint": fingerprint,
            "reason": "bounded_recheck_limit_reached",
        }
    last = parse_time(prior.get("last_recheck_at"))
    if last is None:
        return True, {
            "attempts": attempts,
            "failure_fingerprint": fingerprint,
            "reason": "initial_same_generation_recheck",
        }
    age = (datetime.now(timezone.utc) - last).total_seconds()
    if age >= GOVERNANCE_RECHECK_COOLDOWN_SECONDS:
        return True, {
            "attempts": attempts,
            "failure_fingerprint": fingerprint,
            "reason": "cooldown_elapsed_after_repair_window",
        }
    return False, {
        "attempts": attempts,
        "failure_fingerprint": fingerprint,
        "reason": "cooldown_active",
    }


def persist(payload: dict[str, Any], previous: dict[str, Any]) -> None:
    semantic = {
        "status": payload.get("status"),
        "phase": payload.get("phase"),
        "desired_manifest_identity": payload.get("desired_manifest_identity"),
        "canary_generation": payload.get("canary_generation"),
        "task_statuses": payload.get("task_statuses"),
        "blockers": payload.get("blockers"),
    }
    fingerprint = stable_hash(semantic)
    payload["state_fingerprint"] = fingerprint
    atomic_json(STATE, payload)
    if previous.get("state_fingerprint") != fingerprint:
        append_event(payload)


def main() -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "SKIPPED_ALREADY_RUNNING"}))
            return 0
        subprocess.run([str(MONITOR)], check=False, timeout=60, stdout=subprocess.DEVNULL)
        manifest = load_object(MANIFEST)
        previous = load_object(STATE)
        node_state = load_object(NODE_STATE)
        durable = load_object(DURABLE_STATE)
        readiness, ready = worker_readiness(manifest, node_state)
        generation = canary_generation(previous, durable, node_state, ready)
        ids = task_ids(manifest, generation)
        if len(NODES) == 1:
            ids = {
                key: ids[key]
                for key in (
                    "governance_local_01",
                    "phase_a_lease_local_01",
                    "phase_b_recovery_local_01",
                )
            }
        tasks = latest_tasks()
        governance_recheck = previous.get("governance_recheck")
        governance_recheck = (
            governance_recheck if isinstance(governance_recheck, dict) else {}
        )
        base_governance_id = ids.get("governance_local_01", "")
        previous_governance_id = str(
            (previous.get("task_ids") or {}).get("governance_local_01") or ""
        )
        if (
            previous_governance_id
            and previous_governance_id in tasks
            and previous_governance_id.startswith(base_governance_id)
        ):
            current_governance_id = previous_governance_id
        else:
            current_governance_id = base_governance_id
        current_governance_task = tasks.get(current_governance_id) or {}
        recheck_due, recheck_decision = governance_recheck_due(
            previous,
            current_governance_task,
            node_state,
            generation,
        )
        if recheck_due and current_governance_task:
            next_attempt = int(governance_recheck.get("attempts") or 0) + 1
            ids["governance_local_01"] = (
                f"{base_governance_id}-recheck-{next_attempt:04d}"
            )
            governance_recheck = {
                **recheck_decision,
                "attempts": next_attempt,
                "last_recheck_at": now_iso(),
                "parent_task_id": current_governance_id,
                "new_task_id": ids["governance_local_01"],
                "generation": generation,
                "status": "REOPENED_FOR_FRESH_PROBE",
            }
            append_event(
                {
                    "event": "governance_reopened_same_generation",
                    "timestamp": now_iso(),
                    "generation": generation,
                    "parent_task_id": current_governance_id,
                    "task_id": ids["governance_local_01"],
                    "attempt": next_attempt,
                    "reason": recheck_decision.get("reason"),
                    "cooldown_seconds": GOVERNANCE_RECHECK_COOLDOWN_SECONDS,
                }
            )
        elif (
            current_governance_id
            and current_governance_id != base_governance_id
            and current_governance_id in tasks
        ):
            ids["governance_local_01"] = current_governance_id
        superseded_task_ids = supersede_stale_canaries(
            tasks, ids, manifest, generation
        )
        if superseded_task_ids:
            tasks = latest_tasks()
        interventions = active_interventions()
        security = load_object(SECURITY_STATE)
        task_statuses = {name: status_of(tasks, task_id) for name, task_id in ids.items()}
        blockers: list[str] = []
        if interventions:
            blockers.append("administrator_recovery_required")
        if security.get("status") != "CUTOVER_PROVEN":
            blockers.append("node_credential_cutover_unproved")
        if not ready:
            blockers.append(
                "active_worker_runtime_not_ready"
                if len(NODES) == 1
                else "dual_node_runtime_not_ready"
            )
        governance_runtime_truth_pass = bool(
            (durable.get("startup_governance_proofs", {}).get("local-01", {}) or {}).get("pass")
        )
        failed = [
            name
            for name, status in task_statuses.items()
            if status in TERMINAL_FAILURE
            and not (name == "governance_local_01" and governance_runtime_truth_pass)
        ]
        if failed:
            blockers.extend(f"canary_failed:{name}" for name in failed)
        if (
            recheck_due
            and current_governance_task
            and ids.get("governance_local_01") != current_governance_id
        ):
            blockers = [item for item in blockers if item != "canary_failed:governance_local_01"]

        phase = (
            "WAITING_FOR_ACTIVE_WORKER_RECOVERY"
            if len(NODES) == 1
            else "WAITING_FOR_DUAL_NODE_RECOVERY"
        )
        emitted: list[str] = []
        if not blockers:
            governance_missing = [
                name
                for name in task_statuses
                if name.startswith("governance_") and task_statuses[name] == "missing"
            ]
            if governance_missing:
                rows = [
                    task(
                        manifest,
                        ids[name],
                        "worker_startup_governance_check",
                        name.removeprefix("governance_").replace("_", "-"),
                        {
                            "recheck_attempt": governance_recheck.get("attempts", 0),
                            "recheck_reason": governance_recheck.get("reason", ""),
                            "parent_task_id": governance_recheck.get("parent_task_id", ""),
                        },
                    )
                    for name in governance_missing
                ]
                result = emit(rows)
                emitted = [str(item.get("task_id")) for item in (result.get("manifest") or {}).get("ingested") or []]
                phase = "GOVERNANCE_CANARIES_EMITTED"
            else:
                governance_pass = all(
                    (durable.get("startup_governance_proofs", {}).get(node, {}) or {}).get("pass")
                    for node in NODES
                )
                if not governance_pass:
                    phase = "WAITING_FOR_GOVERNANCE_EVIDENCE"
                elif len(NODES) == 1:
                    active_node = NODES[0]
                    lease_key = "phase_a_lease_local_01"
                    recovery_key = "phase_b_recovery_local_01"
                    lease_pass = (
                        durable.get("lease_continuity_proofs", {})
                        .get(active_node, {})
                        or {}
                    ).get("pass")
                    recovery_pass = (
                        durable.get("supervisor_recovery_proofs", {})
                        .get(active_node, {})
                        or {}
                    ).get("pass")
                    if task_statuses[lease_key] == "missing":
                        result = emit(
                            [
                                task(
                                    manifest,
                                    ids[lease_key],
                                    "worker_lease_continuity_canary",
                                    active_node,
                                    {
                                        "duration_seconds": 180,
                                        "checkpoint_interval_seconds": 10,
                                        "topology_mode": "single_active_worker",
                                    },
                                )
                            ]
                        )
                        emitted = [
                            str(item.get("task_id"))
                            for item in (result.get("manifest") or {}).get("ingested") or []
                        ]
                        phase = "ACTIVE_WORKER_LEASE_CANARY_EMITTED"
                    elif not lease_pass:
                        phase = "WAITING_FOR_ACTIVE_WORKER_LEASE_EVIDENCE"
                    elif recovery_pass:
                        # A canonical recovery proof is sufficient even when
                        # the proof predates the current orchestrator task id.
                        # Do not re-run a restart canary just to fill a ledger label.
                        phase = "DURABLE_CANARY_SEQUENCE_COMPLETED"
                    elif task_statuses[recovery_key] == "missing":
                        result = emit(
                            [
                                task(
                                    manifest,
                                    ids[recovery_key],
                                    "worker_supervisor_recovery_canary",
                                    active_node,
                                    {"topology_mode": "single_active_worker"},
                                )
                            ]
                        )
                        emitted = [
                            str(item.get("task_id"))
                            for item in (result.get("manifest") or {}).get("ingested") or []
                        ]
                        phase = "ACTIVE_WORKER_SUPERVISOR_RECOVERY_EMITTED"
                    elif not recovery_pass:
                        phase = "WAITING_FOR_ACTIVE_WORKER_SUPERVISOR_EVIDENCE"
                    else:
                        phase = "DURABLE_CANARY_SEQUENCE_COMPLETED"
                elif any(
                    task_statuses[name] == "missing"
                    for name in ("phase_a_lease_local_01", "phase_a_recovery_local_02")
                ):
                    rows = []
                    if task_statuses["phase_a_lease_local_01"] == "missing":
                        rows.append(task(manifest, ids["phase_a_lease_local_01"], "worker_lease_continuity_canary", "local-01", {"duration_seconds": 180, "checkpoint_interval_seconds": 10, "paired_recovery_node": "local-02"}))
                    if task_statuses["phase_a_recovery_local_02"] == "missing":
                        rows.append(task(manifest, ids["phase_a_recovery_local_02"], "worker_supervisor_recovery_canary", "local-02", {"paired_long_task_node": "local-01"}))
                    result = emit(rows)
                    emitted = [str(item.get("task_id")) for item in (result.get("manifest") or {}).get("ingested") or []]
                    phase = "CROSS_NODE_PHASE_A_EMITTED"
                else:
                    lease_a = (durable.get("lease_continuity_proofs", {}).get("local-01", {}) or {}).get("pass")
                    recovery_a = (durable.get("supervisor_recovery_proofs", {}).get("local-02", {}) or {}).get("pass")
                    if not (lease_a and recovery_a):
                        phase = "WAITING_FOR_CROSS_NODE_PHASE_A_EVIDENCE"
                    elif any(
                        task_statuses[name] == "missing"
                        for name in ("phase_b_lease_local_02", "phase_b_recovery_local_01")
                    ):
                        rows = []
                        if task_statuses["phase_b_lease_local_02"] == "missing":
                            rows.append(task(manifest, ids["phase_b_lease_local_02"], "worker_lease_continuity_canary", "local-02", {"duration_seconds": 180, "checkpoint_interval_seconds": 10, "paired_recovery_node": "local-01"}))
                        if task_statuses["phase_b_recovery_local_01"] == "missing":
                            rows.append(task(manifest, ids["phase_b_recovery_local_01"], "worker_supervisor_recovery_canary", "local-01", {"paired_long_task_node": "local-02"}))
                        result = emit(rows)
                        emitted = [str(item.get("task_id")) for item in (result.get("manifest") or {}).get("ingested") or []]
                        phase = "CROSS_NODE_PHASE_B_EMITTED"
                    else:
                        lease_b = (durable.get("lease_continuity_proofs", {}).get("local-02", {}) or {}).get("pass")
                        recovery_b = (durable.get("supervisor_recovery_proofs", {}).get("local-01", {}) or {}).get("pass")
                        phase = (
                            "DURABLE_CANARY_SEQUENCE_COMPLETED"
                            if lease_b and recovery_b
                            else "WAITING_FOR_CROSS_NODE_PHASE_B_EVIDENCE"
                        )
        payload = {
            "schema_version": "durable_worker_autonomy_orchestrator_state_v1",
            "event": "durable_worker_autonomy_orchestrator_state",
            "generated_at": now_iso(),
            "status": "BLOCKED" if blockers else "ACTIVE",
            "phase": phase,
            "desired_manifest_identity": manifest_identity(manifest),
            "canary_generation": generation,
            "worker_readiness": readiness,
            "security_cutover_status": security.get("status"),
            "durable_autonomy_status": durable.get("status"),
            "task_ids": ids,
            "task_statuses": task_statuses,
            "emitted_task_ids": emitted,
            "superseded_task_ids": superseded_task_ids,
            "governance_recheck": governance_recheck,
            "blockers": blockers,
            "active_worker_nodes": list(NODES),
            "retired_worker_nodes": ["local-02"],
            "trading_axis_changed": False,
        }
        persist(payload, previous)
        print(json.dumps({"status": payload["status"], "phase": phase, "emitted": emitted, "blockers": blockers}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
