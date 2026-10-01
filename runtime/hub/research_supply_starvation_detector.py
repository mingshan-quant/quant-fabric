#!/usr/bin/env python3
"""Read-only research-supply health classifier for the existing V9 timer.

This module owns neither task creation nor economic promotion.  It distinguishes
a legitimate low-cost wait from a discovery-supply failure by requiring a
conjunction of evidence: idle capacity, fresh data, a healthy worker, no
eligible candidate, no recent independent trial, and a structurally blocked or
exhausted discovery surface.  Its result is a projection, not a second truth
source or scheduler.
"""

import hashlib
import json
import math
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from capacity_guard import current_policy as capacity_policy


COUNT_BASIS_SCHEMA = "v81_historical_valid_event_count_basis_v1"
STARVATION_HORIZON_HOURS = 72
DATA_FRESHNESS_MAX_AGE_SECONDS = 3 * 60 * 60
RESEARCH_ACTIVITY_STATES = {"pending", "claimed", "running"}
ACTIVE_TASK_STATES = RESEARCH_ACTIVITY_STATES | {"need_worker_upgrade"}


def _now(value=None):
    return value or datetime.now(timezone.utc)


def _parse_time(value):
    try:
        return datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _hours_since(value, now):
    parsed = _parse_time(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds() / 3600.0)


def _read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def _sha(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _resource_snapshot(root):
    total_kb = available_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                available_kb = int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    # This is bounded review headroom, not permission for an unbounded trial.
    capacity = capacity_policy(root, requested_bytes=100*1024, requested_inodes=4)
    load1 = os.getloadavg()[0] if hasattr(os, "getloadavg") else None
    memory_percent = None
    if total_kb and available_kb:
        memory_percent = round((1 - available_kb / total_kb) * 100, 1)
    disk_percent = capacity.get("usage_percent")
    headroom = bool(
        (memory_percent is None or memory_percent < 90.0)
        and capacity.get("admission_allowed", False)
        and (load1 is None or load1 < 4.0)
    )
    return {
        "load1": round(load1, 3) if load1 is not None else None,
        "memory_percent": memory_percent,
        "disk_percent": disk_percent,
        "capacity": capacity,
        "capacity_scope": "BOUNDED_100_KIB_REVIEW_NOT_TRIAL_ADMISSION",
        "headroom_available": headroom,
    }


def _data_freshness(root, now):
    path = Path(root) / "14_ledgers" / "usdm_microstructure_1h.jsonl"
    file_update = {"available": False, "age_seconds": None}
    try:
        stat = path.stat()
        file_update = {
            "available": True,
            "age_seconds": round(max(0.0, now.timestamp() - stat.st_mtime), 1),
            "bytes": stat.st_size,
        }
    except OSError:
        pass
    state_path = path.with_name("usdm_microstructure_1h_state.json")
    state = _read_json(state_path)
    assets = state.get("asset_state")
    assets = assets if isinstance(assets, dict) else {}
    scopes = {}
    for asset, asset_state in sorted(assets.items()):
        streams = asset_state.get("streams") if isinstance(asset_state, dict) else {}
        streams = streams if isinstance(streams, dict) else {}
        for metric in sorted(set(streams) | {"basis", "open_interest", "taker_buy_sell"}):
            stream = streams.get(metric)
            stream = stream if isinstance(stream, dict) else {}
            timestamp = stream.get("last_timestamp_ms")
            valid = (
                isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool)
                and math.isfinite(timestamp) and timestamp > 0
            )
            age = now.timestamp() - timestamp / 1000.0 if valid else None
            status = (
                "UNKNOWN" if age is None else "INVALID_FUTURE_EVENT" if age < 0 else
                "FRESH" if age <= DATA_FRESHNESS_MAX_AGE_SECONDS else "STALE"
            )
            scopes[f"{asset}|{metric}"] = {
                "asset": asset, "metric": metric,
                "last_timestamp_ms": timestamp if valid else None,
                "age_seconds": round(age, 1) if age is not None else None,
                "status": status, "fresh": status == "FRESH",
            }
    fresh_scopes = [key for key, scope in scopes.items() if scope["fresh"]]
    blocked_scopes = [key for key, scope in scopes.items() if not scope["fresh"]]
    status = (
        "UNKNOWN" if not scopes else "FRESH" if not blocked_scopes else
        "PARTIALLY_FRESH" if fresh_scopes else
        "STALE" if all(scope["status"] == "STALE" for scope in scopes.values()) else "UNKNOWN"
    )
    return {
        "available": bool(scopes),
        "fresh": status == "FRESH",
        "status": status,
        "freshness_basis": "ASSET_METRIC_EVENT_TIMESTAMPS",
        "path": str(state_path),
        "file_update": {"path": str(path), **file_update},
        "max_age_seconds": DATA_FRESHNESS_MAX_AGE_SECONDS,
        "scopes": scopes,
        "fresh_scopes": fresh_scopes,
        "blocked_scopes": blocked_scopes,
        "global_data_failure_inferred": False,
    }


def _task_evidence(task_state, controller_state):
    task_state = task_state if isinstance(task_state, dict) else {}
    rows = task_state.get("tasks")
    rows = rows if isinstance(rows, list) else []
    active = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        task_id = str(row.get("task_id") or "").strip()
        status = str(row.get("status") or "").lower()
        if task_id and status in ACTIVE_TASK_STATES:
            active[task_id] = {"task_id": task_id, "status": status, "task_type": row.get("task_type")}
    declared = task_state.get("active_count")
    count_valid = isinstance(declared, int) and not isinstance(declared, bool) and declared >= 0
    research_queue = [
        row for row in active.values()
        if row["task_id"] == controller_state.get("task_id")
        or row["task_type"] == "deepseek_harness_blind_hypothesis"
    ]
    return {
        "declared_active_count": declared,
        "verified_active_count": len(active),
        "count_consistent": count_valid and declared == len(active),
        "research_tasks": sorted(
            (row for row in research_queue if row["status"] in RESEARCH_ACTIVITY_STATES),
            key=lambda row: row["task_id"],
        ),
        "blocked_research_tasks": sorted(
            (row for row in research_queue if row["status"] == "need_worker_upgrade"),
            key=lambda row: row["task_id"],
        ),
    }


def _worker_health(worker_gates):
    gates = worker_gates if isinstance(worker_gates, dict) else {}
    active = [gate for gate in gates.values() if isinstance(gate, dict)]
    allowed = bool(active) and all(
        gate.get("decision") == "ALLOW" and gate.get("dispatch_eligible") is True
        for gate in active
    )
    # Busy denies new dispatch, not the existence of an already verified task.
    only_dispatch_busy = bool(active) and not allowed and all(
        (gate.get("decision") == "ALLOW" and gate.get("dispatch_eligible") is True)
        or (gate.get("decision") == "DENY" and gate.get("dispatch_eligible") is False
            and isinstance(gate.get("blockers"), list) and gate["blockers"]
            and all(blocker == "worker_busy" for blocker in gate["blockers"]))
        for gate in active
    )
    return {
        "active_worker_count": len(active),
        "research_dispatch_allowed": allowed,
        "only_dispatch_busy": only_dispatch_busy,
        "decisions": {
            str(node_id): str(gate.get("decision") or "UNKNOWN")
            for node_id, gate in gates.items() if isinstance(gate, dict)
        },
    }


def _candidate_supply(compiler, candidate_state):
    cards = compiler.get("cards") if isinstance(compiler.get("cards"), list) else []
    candidates = candidate_state.get("candidates") if isinstance(candidate_state.get("candidates"), list) else []
    selected = compiler.get("selected_opportunity_ids") if isinstance(compiler.get("selected_opportunity_ids"), list) else []
    eligible_cards = [card for card in cards if isinstance(card, dict) and card.get("eligible") is True]
    unresolved_cards = [
        card for card in cards
        if isinstance(card, dict) and card.get("already_observed") is not True
    ]
    dispatch_ready = [
        candidate for candidate in candidates
        if isinstance(candidate, dict) and candidate.get("dispatch_ready") is True
    ]
    exhausted = (
        bool(cards) and all(isinstance(card, dict) for card in cards)
        and not eligible_cards and not unresolved_cards and not selected and not dispatch_ready
    )
    return {
        "compiled_card_count": len(cards),
        "eligible_card_count": len(eligible_cards),
        "unresolved_card_count": len(unresolved_cards),
        "selected_opportunity_count": len(selected),
        "dispatch_ready_candidate_count": len(dispatch_ready),
        "candidate_space_exhausted": exhausted,
    }


def _trial_summary(controller_state, now):
    trials = controller_state.get("family_trials") if isinstance(controller_state.get("family_trials"), list) else []
    valid_trials = [trial for trial in trials if isinstance(trial, dict)]
    last_recorded_at = max(
        (str(trial.get("recorded_at") or "") for trial in valid_trials),
        default="",
    )
    return {
        "independent_trial_count": len(valid_trials),
        "last_trial_recorded_at": last_recorded_at or None,
        "hours_since_last_independent_trial": _hours_since(last_recorded_at, now),
    }


def assess_research_supply(root, information_gain, task_state, worker_gates, compiler_state, candidate_state, observed_at=None):
    """Return a deterministic, no-dispatch classification for the current state."""
    root = Path(root)
    now = _now(observed_at)
    controller_state = _read_json(root / "14_ledgers" / "v81_information_gain_state.json")
    metadata = controller_state.get("metadata") if isinstance(controller_state.get("metadata"), dict) else {}
    basis = metadata.get("sample_count_basis") if isinstance(metadata.get("sample_count_basis"), dict) else {}
    basis_valid = basis.get("schema_version") == COUNT_BASIS_SCHEMA
    frontier = controller_state.get("orthogonal_frontier") if isinstance(controller_state.get("orthogonal_frontier"), dict) else {}
    remaining = frontier.get("remaining_operator_ids") if isinstance(frontier.get("remaining_operator_ids"), list) else []
    ready = frontier.get("ready_operator_ids") if isinstance(frontier.get("ready_operator_ids"), list) else []
    data = _data_freshness(root, now)
    worker = _worker_health(worker_gates)
    resources = _resource_snapshot(root)
    candidates = _candidate_supply(compiler_state, candidate_state)
    trials = _trial_summary(controller_state, now)
    phase = str(controller_state.get("phase") or information_gain.get("status") or "UNKNOWN")
    wait_hours = _hours_since(
        controller_state.get("phase_started_at") or controller_state.get("updated_at"), now
    )
    task_evidence = _task_evidence(task_state, controller_state)
    active_tasks = task_evidence["verified_active_count"]
    active_research = bool(task_evidence["research_tasks"] and task_evidence["count_consistent"])
    active_phase = phase in {"HYPOTHESIS_PENDING", "ORTHOGONAL_REFORMULATION"}
    error = any(
        str(value or "").upper() == "ERROR" or str(value or "").upper().startswith("ERROR_")
        for value in (phase, information_gain.get("status"), compiler_state.get("status"))
    )
    prompt_diagnostics = basis.get("prompt_window_reachability_diagnostic") if basis_valid else {}
    count_basis_summary = {
        "valid": basis_valid,
        "schema_version": basis.get("schema_version") if basis_valid else None,
        "count_source": basis.get("count_source") if basis_valid else None,
        "effective_observed_counts": basis.get("effective_observed_counts") if basis_valid else {},
        "required_count": basis.get("required_count") if basis_valid else None,
        "visible_prompt_event_counts": basis.get("visible_prompt_event_counts") if basis_valid else {},
        "prompt_window_reachability_diagnostic": prompt_diagnostics if isinstance(prompt_diagnostics, dict) else {},
    }

    state = "HEALTHY_WAIT"
    reason = "NO_ACTIONABLE_RESEARCH_SUPPLY_DEFECT"
    owner_attention = False
    if error:
        state = "ERROR"
        reason = "EXISTING_RESEARCH_ERROR_REQUIRES_RECHECK"
    elif active_research:
        if worker["research_dispatch_allowed"] or worker["only_dispatch_busy"]:
            state = "ACTIVE_RESEARCH"
            reason = "CANONICAL_RESEARCH_WORK_ALREADY_IN_PROGRESS"
        else:
            state = "RUNTIME_CAPABILITY_BLOCKED"
            reason = "NO_HEALTHY_RESEARCH_EXECUTION_WORKER"
    elif task_evidence["blocked_research_tasks"] and task_evidence["count_consistent"]:
        state = "RUNTIME_CAPABILITY_BLOCKED"
        reason = "RESEARCH_TASK_AWAITING_WORKER_UPGRADE"
    elif active_phase and not active_research:
        state = "STALLED" if wait_hours is not None and wait_hours >= STARVATION_HORIZON_HOURS else "RECHECK_REQUIRED"
        reason = "RESEARCH_PHASE_HAS_NO_VERIFIED_ACTIVE_TASK"
    elif not task_evidence["count_consistent"]:
        state = "RECHECK_REQUIRED"
        reason = "ACTIVE_TASK_COUNT_HAS_NO_CONSISTENT_IDENTITY_STATUS_EVIDENCE"
    elif not basis_valid:
        state = "COUNT_BASIS_METADATA_PENDING"
        reason = "CURRENT_FRONTIER_HAS_NO_VERSIONED_HISTORICAL_COUNT_BASIS"
    elif not data.get("fresh"):
        state = "DATA_FRESHNESS_PARTIAL" if data["fresh_scopes"] else "DATA_FRESHNESS_BLOCKED"
        reason = "ASSET_METRIC_EVENT_FRESHNESS_REQUIRES_SCOPED_RECHECK"
    elif not worker.get("research_dispatch_allowed"):
        state = "RUNTIME_CAPABILITY_BLOCKED"
        reason = "NO_HEALTHY_RESEARCH_EXECUTION_WORKER"
    elif not resources.get("headroom_available"):
        state = "RESOURCE_BOUND"
        reason = "HUB_RESOURCE_HEADROOM_INSUFFICIENT_FOR_SAFE_RESEARCH_REVIEW"
    elif active_tasks:
        state = "HEALTHY_WAIT"
        reason = "OTHER_CANONICAL_TASKS_ALREADY_IN_PROGRESS"
    elif ready:
        state = "TRIAL_ELIGIBLE"
        reason = "UNTESTED_OPERATOR_HAS_PRE_REGISTERED_HISTORICAL_SAMPLE_POWER"
    else:
        no_recent_gain = (
            trials["hours_since_last_independent_trial"] is None
            or trials["hours_since_last_independent_trial"] >= STARVATION_HORIZON_HOURS
        )
        long_wait = wait_hours is not None and wait_hours >= STARVATION_HORIZON_HOURS
        # An empty operator frontier says nothing about unresolved compiler cards.
        structural_evidence = candidates["candidate_space_exhausted"]
        if phase == "ORTHOGONAL_SAMPLE_WAIT" and long_wait and no_recent_gain and structural_evidence:
            state = "RESEARCH_SUPPLY_STARVATION"
            reason = "FRESH_DATA_HEALTHY_WORKER_IDLE_CAPACITY_NO_ELIGIBLE_OR_UNRESOLVED_INDEPENDENT_RESEARCH_SUPPLY"
            owner_attention = True
        elif phase == "ORTHOGONAL_SAMPLE_WAIT":
            state = "HEALTHY_EVIDENCE_WAIT"
            reason = "VALID_HISTORY_BELOW_PRE_REGISTERED_THRESHOLD_OR_AWAITING_NEW_OBSERVATION"
        elif candidates["candidate_space_exhausted"]:
            state = "CANDIDATE_SPACE_EXHAUSTED"
            reason = "CURRENT_TYPED_CANDIDATE_SPACE_HAS_NO_UNOBSERVED_MEMBER"
            owner_attention = bool(long_wait and no_recent_gain)

    payload = {
        "schema_version": "research_supply_starvation_detector_v1",
        "projection_only_not_a_canonical_or_task_owner": True,
        "observed_at": now.isoformat(),
        "state": state,
        "reason": reason,
        "owner_attention_required": owner_attention,
        "busywork_forbidden": True,
        "automatic_task_generation": "FORBIDDEN_BY_DETECTOR",
        "next_action_kind": (
            "NORMAL_OBSERVER_MAY_MATERIALIZE_EXISTING_TRIAL_ELIGIBLE_OPERATOR"
            if state == "TRIAL_ELIGIBLE" else
            "RESEARCH_SUPPLY_REVIEW_CANDIDATE_ONLY" if state == "RESEARCH_SUPPLY_STARVATION" else
            "RECHECK_EXISTING_RESEARCH_STATE" if state in {"STALLED", "RECHECK_REQUIRED", "ERROR"} else
            "CONTINUE_LOW_COST_OBSERVATION"
        ),
        "inputs": {
            "phase": phase,
            "wait_hours": round(wait_hours, 3) if wait_hours is not None else None,
            "information_gain_status": information_gain.get("status"),
            "active_task_count": active_tasks,
            "task_evidence": task_evidence,
            "remaining_operator_ids": remaining,
            "ready_operator_ids": ready,
            "count_basis": count_basis_summary,
            "data_freshness": data,
            "worker_health": worker,
            "resources": resources,
            "candidate_supply": candidates,
            "independent_information_gain": trials,
            "dedup_and_exhaustion": {
                "family_trial_operator_ids": sorted({
                    str(trial.get("operator_id") or "")
                    for trial in controller_state.get("family_trials") or []
                    if isinstance(trial, dict) and trial.get("operator_id")
                }),
                "frontier_phase": phase,
            },
        },
    }
    fingerprint_inputs = payload["inputs"]
    payload["material_fingerprint"] = _sha({
        "state": payload["state"],
        "reason": payload["reason"],
        "owner_attention_required": payload["owner_attention_required"],
        "next_action_kind": payload["next_action_kind"],
        "phase": fingerprint_inputs["phase"],
        "active_task_count": fingerprint_inputs["active_task_count"],
        "task_evidence": fingerprint_inputs["task_evidence"],
        "remaining_operator_ids": fingerprint_inputs["remaining_operator_ids"],
        "ready_operator_ids": fingerprint_inputs["ready_operator_ids"],
        "count_basis": {
            "valid": fingerprint_inputs["count_basis"]["valid"],
            "effective_observed_counts": fingerprint_inputs["count_basis"]["effective_observed_counts"],
            "required_count": fingerprint_inputs["count_basis"]["required_count"],
        },
        "data_fresh": fingerprint_inputs["data_freshness"]["fresh"],
        "data_scope_statuses": {
            key: scope["status"]
            for key, scope in fingerprint_inputs["data_freshness"]["scopes"].items()
        },
        "worker_decisions": fingerprint_inputs["worker_health"]["decisions"],
        "resource_headroom": fingerprint_inputs["resources"]["headroom_available"],
        "candidate_supply": fingerprint_inputs["candidate_supply"],
        "independent_trial_count": fingerprint_inputs["independent_information_gain"]["independent_trial_count"],
        "last_trial_recorded_at": fingerprint_inputs["independent_information_gain"]["last_trial_recorded_at"],
    })
    return payload


def write_projection(root, payload):
    path = Path(root) / "04_reports" / "research_supply_starvation_latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return path
