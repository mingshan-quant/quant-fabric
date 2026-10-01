#!/usr/bin/env python3
"""Read-only projection of the current research lifecycle.

This module does not admit work or accept evidence.  It derives one typed
current-state view from the existing compiler, task, worker, result, and
evidence ledgers so readiness cannot be reported as durable execution.
"""

from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
STATE = LEDGERS / "research_lifecycle_truth_state.json"
COMPILER = LEDGERS / "research_opportunity_compiler_state.json"
FRONTEND = LEDGERS / "strategy_research_frontend_state.json"
CANDIDATES = LEDGERS / "strategy_family_candidate_state.json"
TASKS = LEDGERS / "tasks.jsonl"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE = LEDGERS / "evidence_index.jsonl"
NODES = LEDGERS / "latest_node_state.json"
RESULT_CONSUMER = ROOT / "10_scripts/evidence_index_bnb_min_backtest_absorber.py"
WORKER_FRESHNESS_SECONDS = int(os.environ.get("QF_RESEARCH_RUNTIME_FRESHNESS_SECONDS", "180"))

TERMINAL = {
    "completed", "success", "failed", "cancelled", "superseded", "expired",
    "rejected", "partial",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def candidate_id_from(row: dict[str, Any]) -> str:
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    return str(row.get("candidate_id") or params.get("candidate_id") or "")


def task_id_from(row: dict[str, Any]) -> str:
    return str(row.get("task_id") or (row.get("task") or {}).get("task_id") or "")


def latest_records(path: Path, *, limit: int, max_bytes: int) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        row for row in read_jsonl_tail(path, limit=limit, max_bytes=max_bytes)["records"]
        if isinstance(row, dict)
    ]


def latest_task(candidate_id: str) -> dict[str, Any]:
    rows = latest_records(TASKS, limit=12000, max_bytes=96 * 1024 * 1024)
    matching = [row for row in rows if candidate_id_from(row) == candidate_id]
    if not matching:
        return {}
    by_task: dict[str, dict[str, Any]] = {}
    for row in matching:
        task_id = task_id_from(row)
        if task_id:
            by_task[task_id] = row
    if not by_task:
        return {}
    return max(
        by_task.values(),
        key=lambda row: (
            int(row.get("_v8_commit_seq") or 0),
            str(row.get("completed_at") or row.get("claimed_at") or row.get("created_at") or ""),
        ),
    )


def row_mentions_task(row: dict[str, Any], task_id: str) -> bool:
    if not task_id:
        return False
    if str(row.get("task_id") or row.get("source_task_id") or "") == task_id:
        return True
    return task_id in json.dumps(row, ensure_ascii=False, sort_keys=True)


def selected_card(compiler: dict[str, Any]) -> dict[str, Any]:
    selected_ids = set(str(value) for value in compiler.get("selected_opportunity_ids") or [])
    for row in compiler.get("cards") or []:
        if not isinstance(row, dict):
            continue
        if row.get("selected") is True or str(row.get("opportunity_id") or "") in selected_ids:
            return row
    return {}


def project(*, write: bool = True) -> dict[str, Any]:
    observed_at = now_iso()
    now = datetime.now(timezone.utc)
    compiler = read_json(COMPILER, {})
    frontend = read_json(FRONTEND, {})
    candidates = read_json(CANDIDATES, {})
    nodes = read_json(NODES, {})
    card = selected_card(compiler)
    legacy_candidate_id = ""
    if not compiler and not frontend:
        legacy_candidate_id = str(
            (candidates.get("active_candidate") or {}).get("candidate_id") or ""
        )
    candidate_id = str(
        card.get("candidate_id")
        or frontend.get("active_candidate_id")
        or legacy_candidate_id
        or ""
    )
    candidate = next(
        (
            row for row in candidates.get("candidates") or []
            if isinstance(row, dict) and str(row.get("candidate_id") or "") == candidate_id
        ),
        {},
    )
    task = latest_task(candidate_id) if candidate_id else {}
    task_id = task_id_from(task)
    task_status = str(task.get("status") or "").lower()
    claim_id = str(task.get("claim_id") or "")
    lease_expires = parse_time(task.get("lease_expires_at"))
    lease_active = bool(lease_expires and lease_expires > now)
    worker_id = str(task.get("claimed_by") or task.get("target_node") or "local-01")
    worker = ((nodes.get("workers") or {}).get(worker_id) or {}) if worker_id else {}
    current_task = str(worker.get("current_task") or "")
    runtime_identity = str(worker.get("runtime_instance_id") or "")
    claimed_worker_generation = str(task.get("worker_generation") or "")
    generation_match = bool(
        claimed_worker_generation
        and runtime_identity
        and claimed_worker_generation == runtime_identity
    )
    worker_observed_at = parse_time(
        worker.get("canonical_runtime_observed_at")
        or worker.get("last_seen")
        or worker.get("timestamp")
    )
    worker_age_seconds = (
        max(0.0, (now - worker_observed_at).total_seconds())
        if worker_observed_at else None
    )
    worker_fresh = bool(
        worker_age_seconds is not None
        and worker_age_seconds <= WORKER_FRESHNESS_SECONDS
    )
    supervisor_present = bool(
        worker.get("startup_owner") == "task_scheduler_worker_host"
        and "worker_persistent_supervisor_v1123_42" in set(worker.get("capabilities") or [])
    )
    checkpoint = str(task.get("lease_renewed_at") or "")
    checkpoint_present = bool(checkpoint or (task_id and current_task == task_id))
    result_rows = latest_records(RESULTS, limit=6000, max_bytes=96 * 1024 * 1024)
    evidence_rows = latest_records(EVIDENCE, limit=8000, max_bytes=64 * 1024 * 1024)
    result = next((row for row in reversed(result_rows) if row_mentions_task(row, task_id)), {})
    evidence = next((row for row in reversed(evidence_rows) if row_mentions_task(row, task_id)), {})
    result_consumer_present = RESULT_CONSUMER.is_file() and EVIDENCE.is_file()

    materialized = bool(candidate and candidate.get("loadable_contract"))
    dispatch_ready = bool(candidate.get("dispatch_ready"))
    compiler_eligible = bool(card.get("eligible"))
    lifecycle = "NO_RESEARCH_CANDIDATE"
    blocker = {
        "code": "no_selected_eligible_opportunity",
        "observed_value": compiler.get("status"),
        "required_value": "OPPORTUNITY_READY with one eligible selected card",
        "responsible_consumer": "research_opportunity_compiler",
    }
    if candidate_id and compiler_eligible and not materialized:
        lifecycle = "ELIGIBLE_AWAITING_MATERIALIZATION"
        blocker = {
            "code": "selected_compiler_card_not_materialized",
            "observed_value": {
                "candidate_id": candidate_id,
                "frontend_active_candidate_id": frontend.get("active_candidate_id"),
                "frontend_next_recipe_id": frontend.get("next_recipe_id"),
            },
            "required_value": "matching loadable candidate contract and artifact",
            "responsible_consumer": "strategy_research_frontend",
        }
    elif dispatch_ready and not task_id:
        lifecycle = "DISPATCH_READY_AWAITING_CONSUMPTION"
        blocker = {
            "code": "dispatch_ready_not_yet_consumed",
            "observed_value": True,
            "required_value": "one canonical task_id",
            "responsible_consumer": "observer_candidate_bridge",
        }
    elif task_id and not claim_id and task_status not in TERMINAL:
        lifecycle = "TASK_CREATED"
        blocker = {
            "code": "claim_pending",
            "observed_value": task_status or "pending",
            "required_value": "claim_id and active lease",
            "responsible_consumer": worker_id or "selected_worker",
        }
    elif task_id and claim_id and task_status not in TERMINAL and not (
        lease_active and runtime_identity and generation_match and worker_fresh
        and checkpoint_present and supervisor_present
    ):
        lifecycle = "CLAIMED"
        blocker = {
            "code": "durable_runtime_checkpoint_incomplete",
            "observed_value": {
                "lease_active": lease_active,
                "runtime_identity_present": bool(runtime_identity),
                "worker_generation_matches_claim": generation_match,
                "worker_runtime_fresh": worker_fresh,
                "worker_runtime_age_seconds": worker_age_seconds,
                "checkpoint_present": checkpoint_present,
                "persistent_supervisor_present": supervisor_present,
            },
            "required_value": {
                "lease_active": True,
                "runtime_identity_present": True,
                "worker_generation_matches_claim": True,
                "worker_runtime_fresh": True,
                "checkpoint_present": True,
                "persistent_supervisor_present": True,
            },
            "responsible_consumer": worker_id or "selected_worker",
        }
    elif task_id and claim_id and task_status not in TERMINAL:
        lifecycle = "RESEARCH_RUNNING_DURABLY"
        blocker = None
    elif task_id and (task_status in TERMINAL or result):
        lifecycle = "EVIDENCE_ABSORBED" if evidence else "TERMINAL"
        blocker = None if evidence else {
            "code": "terminal_result_awaiting_evidence_absorption",
            "observed_value": task_status or result.get("status"),
            "required_value": "evidence_index entry bound to task_id",
            "responsible_consumer": "evidence_index_bnb_min_backtest_absorber_v2",
        }

    if blocker is not None:
        blocker.update({
            "next_check": "next observer cycle",
            "wake_condition": "responsible consumer commits the required successor state",
            "source_paths": [str(COMPILER), str(FRONTEND), str(CANDIDATES), str(TASKS), str(NODES)],
            "observed_at": observed_at,
        })

    state = {
        "event": "research_lifecycle_truth_projection",
        "schema_version": "research_lifecycle_truth_v1",
        "generated_at": observed_at,
        "projection_only_not_authority": True,
        "lifecycle_state": lifecycle,
        "candidate_id": candidate_id or None,
        "opportunity_id": card.get("opportunity_id"),
        "task_id": task_id or None,
        "claim_id": claim_id or None,
        "lease": {
            "active": lease_active,
            "expires_at": task.get("lease_expires_at"),
            "fence_sha256": task.get("lease_token_sha256"),
        },
        "executor": {
            "node_id": worker_id or None,
            "runtime_instance_id": runtime_identity or None,
            "claimed_worker_generation": claimed_worker_generation or None,
            "generation_match": generation_match,
            "runtime_observed_at": worker_observed_at.isoformat() if worker_observed_at else None,
            "runtime_age_seconds": worker_age_seconds,
            "runtime_fresh": worker_fresh,
            "current_task": current_task or None,
            "checkpoint": checkpoint or None,
            "persistent_supervisor": supervisor_present,
        },
        "terminal_result": {
            "present": bool(result),
            "result_id": result.get("result_id") or result.get("evidence_id"),
            "status": result.get("status"),
        },
        "evidence_absorption": {
            "consumer_path_present": result_consumer_present,
            "absorbed": bool(evidence),
            "evidence_id": evidence.get("evidence_id") or evidence.get("id"),
        },
        "blocker": blocker,
        "state_order": [
            "NOTIFIED", "ELIGIBLE", "DISPATCH_READY_AWAITING_CONSUMPTION",
            "TASK_CREATED", "CLAIMED", "RESEARCH_RUNNING_DURABLY", "TERMINAL",
            "EVIDENCE_ABSORBED",
        ],
        "invariants": {
            "dispatch_ready_is_not_running": True,
            "claim_is_not_running_without_active_lease_runtime_checkpoint_and_supervisor": True,
            "terminal_is_not_evidence_absorbed_without_index_entry": True,
            "historical_reports_are_immutable": True,
            "economic_gates_unchanged": True,
        },
        "source_paths": [
            str(COMPILER), str(FRONTEND), str(CANDIDATES), str(TASKS),
            str(RESULTS), str(EVIDENCE), str(NODES),
        ],
    }
    fingerprint = deepcopy(state)
    fingerprint.pop("generated_at", None)
    fingerprint.get("executor", {}).pop("runtime_age_seconds", None)
    if isinstance(fingerprint.get("blocker"), dict):
        fingerprint["blocker"].pop("observed_at", None)
    state["state_fingerprint"] = stable_hash(fingerprint)
    if write:
        atomic_json(STATE, state)
    return state


if __name__ == "__main__":
    print(json.dumps(project(write=True), ensure_ascii=False, indent=2, sort_keys=True))
