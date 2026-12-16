#!/usr/bin/env python3
"""Reconcile admitted profit-evidence lineages before new-candidate supply.

This module is a derived reconciliation/projection layer.  It is deliberately
not a task writer, scheduler, canonical writer, or economic acceptor.  The
existing observer remains the only admission path and sends returned resume
requests through its normal validation, worker-gate, and safe ingestion path.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGER = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
TASKS = LEDGER / "tasks.jsonl"
RESULTS = LEDGER / "results.jsonl"
CONTINUITY = LEDGER / "futures_data_continuity_state.json"
CONTINUITY_LEDGER = LEDGER / "futures_data_continuity_ledger.jsonl"
CANDIDATE_STATE = LEDGER / "strategy_family_candidate_state.json"
NODE_STATE = LEDGER / "latest_node_state.json"
AUDIT = LEDGER / "self_audit_actions.jsonl"
STATE = LEDGER / "profit_evidence_orchestration_state.json"
REPORT = REPORTS / "profit_evidence_orchestration_latest.json"
RESEARCH_ARTIFACT_PUBLICATION_STATE = LEDGER / "research_artifact_publication_state.json"

SCHEMA_VERSION = "profit_evidence_orchestration_v2"
OBSERVER_INTERVAL_SECONDS = 600
MAX_JSONL_BYTES = 64 * 1024 * 1024
MAX_JSONL_ROWS = 24000

ACTIVE_STATUSES = {
    "pending",
    "claimed",
    "running",
    "need_worker_upgrade",
    "worker_version_mismatch",
}
NON_TERMINAL_STATUSES = ACTIVE_STATUSES | {"partial", "retry_ready"}
TERMINAL_STATUSES = {
    "completed",
    "success",
    "rejected",
    "cancelled",
    "superseded",
    "archived",
    "economic_rejected",
    "economic_reject",
    "not_ready",
    "invalid",
}
ENVIRONMENT_MARKERS = (
    "futures_data_continuity_incomplete",
    "data_gap",
    "no_data_found",
    "insufficient_history",
    "feature_sidecar_not_ready",
    "worker_lost",
    "heartbeat_stale",
    "dispatch_deferred",
    "network",
    "timeout",
    "lease",
    "claim",
    "launcher",
    "application control",
    "identity",
    "metadata_unreachable",
    "exchange_market_metadata_unreachable",
)
ECONOMIC_MARKERS = (
    "economic_reject",
    "economic_rejected",
    "negative_net",
    "profit_factor",
    "minimum_trades",
    "slippage_stress",
    "drawdown",
    "insufficient_signals",
    "gate_failed",
    "verified_positive",
)


def _json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    return str(value)


def stable_hash(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_default,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def _read_jsonl(path: Path, *, max_rows: int = MAX_JSONL_ROWS) -> list[dict[str, Any]]:
    """Read a bounded tail without making a malformed prefix fatal."""
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > MAX_JSONL_BYTES:
                handle.seek(size - MAX_JSONL_BYTES)
            raw = handle.read(MAX_JSONL_BYTES)
    except OSError:
        return []
    rows: list[dict[str, Any]] = []
    for line in raw.splitlines()[-max_rows:]:
        try:
            value = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, TypeError):
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def _append_jsonl_once(path: Path, event: dict[str, Any]) -> bool:
    """Append an audit event only once, using the existing audit surface."""
    event_id = str(event.get("event_id") or event.get("action_id") or "")
    if not event_id:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl

        with path.open("a", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            if any(
                str(row.get("event_id") or row.get("action_id") or "") == event_id
                for row in _read_jsonl(path, max_rows=12000)
            ):
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                return False
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return True
    except (OSError, ImportError):
        return False


def _parse_ts(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _timestamp(row: dict[str, Any]) -> str:
    return str(
        row.get("completed_at")
        or row.get("result_timestamp")
        or row.get("timestamp")
        or row.get("created_at")
        or ""
    )


def _status(row: dict[str, Any]) -> str:
    details = row.get("result_details")
    details = details if isinstance(details, dict) else {}
    return str(
        row.get("result_status")
        or row.get("status")
        or details.get("result_status")
        or ""
    ).strip().lower()


def _params(row: dict[str, Any]) -> dict[str, Any]:
    params = row.get("params")
    return params if isinstance(params, dict) else {}


def _candidate_id(row: dict[str, Any]) -> str:
    params = _params(row)
    return str(params.get("candidate_id") or row.get("candidate_id") or "")


def _candidate_stage(row: dict[str, Any]) -> str:
    params = _params(row)
    return str(params.get("candidate_stage") or row.get("candidate_stage") or "")


def _lineage_key(
    candidate_id: str,
    stage: str,
    *,
    artifact_sha256: str = "",
    contract_sha256: str = "",
    timerange: str = "",
) -> str:
    values = {
        "candidate_id": candidate_id,
        "candidate_stage": stage,
        "artifact_sha256": artifact_sha256,
        "contract_sha256": contract_sha256,
        "timerange": timerange,
    }
    return "lineage:" + stable_hash(values)[:24]


def _logical_lineage_key(candidate_id: str, stage: str, timerange: str) -> str:
    """Identify one admitted hypothesis window across artifact revisions."""
    return "logical-lineage:" + stable_hash({
        "candidate_id": candidate_id,
        "candidate_stage": stage,
        "timerange": timerange,
    })[:24]


def _merge_task_rows() -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for row in _read_jsonl(TASKS):
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        merged = dict(by_id.get(task_id) or {})
        previous_params = merged.get("params")
        merged.update(row)
        if not isinstance(row.get("params"), dict) and isinstance(previous_params, dict):
            merged["params"] = previous_params
        by_id[task_id] = merged
    for row in _read_jsonl(RESULTS):
        task_id = str(row.get("task_id") or "")
        if not task_id or task_id not in by_id:
            continue
        merged = by_id[task_id]
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        merged["result_seen"] = True
        merged["result_timestamp"] = row.get("completed_at") or row.get("timestamp") or row.get("created_at")
        merged["result_status"] = str(
            row.get("result_status") or row.get("status") or details.get("result_status") or ""
        )
        merged["failure_reason"] = row.get("failure_reason") or details.get("failure_reason") or merged.get("failure_reason") or ""
        merged["result_details"] = details
    return by_id


def _continuity_rows() -> list[dict[str, Any]]:
    rows = _read_jsonl(CONTINUITY_LEDGER, max_rows=8000)
    snapshot = _read_json(CONTINUITY, {})
    if isinstance(snapshot, dict):
        key = str(snapshot.get("continuity_absorption_key") or snapshot.get("continuity_fingerprint") or "")
        if not any(str(row.get("continuity_absorption_key") or row.get("continuity_fingerprint") or "") == key for row in rows):
            rows.append(snapshot)
    return rows


def _continuity_for(
    candidate_id: str,
    artifact_sha256: str,
    contract_sha256: str,
    timerange: str,
    task_id: str = "",
) -> dict[str, Any]:
    rows = _continuity_rows()
    for row in reversed(rows):
        if task_id and str(row.get("task_id") or "") == task_id:
            return row
    for row in reversed(rows):
        if (
            str(row.get("candidate_id") or "") == candidate_id
            and str(row.get("strategy_artifact_sha256") or "") == artifact_sha256
            and str(row.get("strategy_contract_sha256") or "") == contract_sha256
            and str(row.get("timerange") or "") == timerange
        ):
            return row
    return {}


def _candidate_rows() -> list[dict[str, Any]]:
    state = _read_json(CANDIDATE_STATE, {})
    if not isinstance(state, dict):
        return []
    return [row for row in state.get("candidates") or [] if isinstance(row, dict) and row.get("candidate_id")]


def _worker_snapshot() -> dict[str, Any]:
    state = _read_json(NODE_STATE, {})
    if not isinstance(state, dict):
        return {"available": False, "reason": "latest_node_state_missing"}
    workers = state.get("workers") if isinstance(state.get("workers"), dict) else {}
    worker = workers.get("local-01") if isinstance(workers.get("local-01"), dict) else {}
    if not worker:
        active = state.get("active_worker_nodes") or []
        if active:
            worker = workers.get(active[0]) if isinstance(workers.get(active[0]), dict) else {}
    if not worker:
        return {"available": False, "reason": "local01_missing"}
    identity_conflict = bool(worker.get("identity_conflict"))
    heartbeat = _parse_ts(worker.get("updated_at") or worker.get("observed_at") or state.get("updated_at"))
    age = (datetime.now(timezone.utc) - heartbeat).total_seconds() if heartbeat else None
    healthy = not identity_conflict and (age is None or age <= 3 * OBSERVER_INTERVAL_SECONDS)
    return {
        "available": True,
        "healthy": healthy,
        "identity_conflict": identity_conflict,
        "version": worker.get("worker_version") or worker.get("version"),
        "package_sha256": worker.get("package_sha256") or worker.get("package_hash"),
        "source_sha256": worker.get("source_sha256") or worker.get("source_hash"),
        "manifest_sha256": worker.get("manifest_sha256") or worker.get("manifest_identity"),
        "current_task": worker.get("current_task") or "",
        "heartbeat_age_seconds": round(age, 3) if age is not None else None,
    }


def _compact_components(continuity: dict[str, Any]) -> dict[str, Any]:
    components = continuity.get("components")
    if not isinstance(components, dict):
        components = {}
    compact: dict[str, Any] = {}
    for name, value in sorted(components.items()):
        if not isinstance(value, dict):
            compact[name] = value
            continue
        compact[name] = {
            key: value.get(key)
            for key in (
                "actual",
                "expected",
                "missing",
                "duplicate",
                "first_timestamp",
                "last_timestamp",
                "target_sha256",
                "source_sha256",
                "passed",
            )
            if key in value
        }
    return compact


def _research_artifact_for_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Resolve the latest formally published input for this logical candidate.

    Publication state is a source-to-artifact projection only.  It does not
    write tasks or accept economic evidence.  A task-carried artifact remains
    the fallback for an already admitted attempt, which preserves its exact
    pre-image while a newer publication is being reconciled.
    """
    supplied = candidate.get("research_input_artifact")
    supplied = supplied if isinstance(supplied, dict) else {}
    state = _read_json(RESEARCH_ARTIFACT_PUBLICATION_STATE, {})
    state = state if isinstance(state, dict) else {}
    bindings = state.get("bindings")
    bindings = bindings if isinstance(bindings, dict) else {}
    candidate_id = str(candidate.get("candidate_id") or "")
    candidate_identity = candidate.get("research_identity")
    candidate_identity = candidate_identity if isinstance(candidate_identity, dict) else {}
    for record in bindings.values():
        if not isinstance(record, dict):
            continue
        latest = record.get("latest")
        latest = latest if isinstance(latest, dict) else {}
        identity = latest.get("research_identity")
        identity = identity if isinstance(identity, dict) else {}
        latest_candidate_id = str(identity.get("candidate_id") or latest.get("candidate_id") or "")
        if candidate_id and latest_candidate_id and latest_candidate_id != candidate_id:
            continue
        if candidate_identity and identity:
            if str(identity.get("strategy_artifact_sha256") or "") != str(candidate_identity.get("strategy_artifact_sha256") or ""):
                continue
            if str(identity.get("strategy_contract_sha256") or "") != str(candidate_identity.get("strategy_contract_sha256") or ""):
                continue
        if latest.get("artifact_id") and latest.get("artifact_version"):
            return {
                "artifact_id": latest.get("artifact_id"),
                "artifact_version": latest.get("artifact_version"),
                "bundle_sha256": latest.get("bundle_sha256"),
                "bundle_url": latest.get("bundle_url"),
                "external_fetch_forbidden": True,
                "manifest_sha256": latest.get("manifest_sha256"),
                "manifest_url": latest.get("manifest_url"),
                "required_components": latest.get("required_components") or [],
                "research_identity": identity,
                "research_identity_sha256": latest.get("research_identity_sha256"),
                "source_mode": latest.get("source_mode") or "hub_prepared_offline",
                "artifact_type": latest.get("artifact_type"),
                "requested_window": latest.get("requested_window"),
                "time_semantics": latest.get("time_semantics"),
                "publication_id": latest.get("publication_id"),
                "material_signature_sha256": latest.get("material_signature_sha256"),
            }
    return supplied


def _readiness_core(candidate: dict[str, Any], continuity: dict[str, Any]) -> dict[str, Any]:
    requirements = candidate.get("data_requirements") if isinstance(candidate.get("data_requirements"), dict) else {}
    windows = candidate.get("windows") if isinstance(candidate.get("windows"), dict) else {}
    component_pass = continuity.get("component_pass")
    component_pass = component_pass if isinstance(component_pass, dict) else {}
    research_artifact = _research_artifact_for_candidate(candidate)
    return {
        "candidate_id": candidate.get("candidate_id"),
        "candidate_stage": candidate.get("candidate_stage"),
        "artifact_sha256": candidate.get("artifact_sha256_actual") or candidate.get("artifact_sha256"),
        "contract_sha256": candidate.get("contract_sha256_actual") or candidate.get("contract_sha256"),
        "timerange": windows.get("discovery") or candidate.get("timerange"),
        "continuity_fingerprint": continuity.get("continuity_fingerprint") or (candidate.get("continuity_proof") or {}).get("continuity_fingerprint"),
        "evidence_sha256": continuity.get("evidence_sha256") or "",
        "continuity_gate_passed": bool(continuity.get("continuity_gate_passed")),
        "failure_reason": continuity.get("failure_reason") or candidate.get("wait_reason") or "",
        "component_pass": component_pass,
        "components": _compact_components(continuity),
        "required_data_pairs": requirements.get("data_pairs") or [],
        "required_informative_pairs": requirements.get("informative_pairs") or [],
        "artifact_input_sha256": (candidate.get("informative_input_gap") or {}).get("input_dataset_sha256") if isinstance(candidate.get("informative_input_gap"), dict) else "",
        "research_input_artifact": research_artifact,
    }


def _readiness_fingerprint(candidate: dict[str, Any], continuity: dict[str, Any]) -> str:
    return stable_hash(_readiness_core(candidate, continuity))


def _task_readiness_fingerprint(
    task: dict[str, Any],
    candidate: dict[str, Any],
    continuity_by_task: dict[str, dict[str, Any]],
) -> str:
    params = _params(task)
    explicit = str(params.get("orchestration_readiness_fingerprint") or "")
    if explicit:
        return explicit
    candidate_copy = dict(candidate)
    candidate_copy["candidate_stage"] = params.get("candidate_stage") or candidate_copy.get("candidate_stage")
    candidate_copy["artifact_sha256_actual"] = params.get("strategy_artifact_sha256") or params.get("strategy_file_sha256") or candidate_copy.get("artifact_sha256_actual")
    candidate_copy["contract_sha256_actual"] = params.get("strategy_contract_sha256") or candidate_copy.get("contract_sha256_actual")
    candidate_copy["windows"] = {"discovery": params.get("timerange") or (candidate.get("windows") or {}).get("discovery")}
    carried_artifact = params.get("research_input_artifact")
    if isinstance(carried_artifact, dict):
        candidate_copy["research_input_artifact"] = carried_artifact
    # Prefer immutable values carried by the original task when present.  A
    # receiving-side snapshot may legitimately be refreshed under the same
    # lineage, and must then compare as a new readiness observation rather
    # than silently rewriting the old attempt's pre-image.
    parameter_fingerprint = str(params.get("continuity_fingerprint") or "")
    historical = _historical_continuity_for_task(
        str(task.get("task_id") or ""), parameter_fingerprint
    )
    if historical:
        continuity = dict(historical)
        if params.get("evidence_sha256"):
            continuity["evidence_sha256"] = params["evidence_sha256"]
        if params.get("component_pass"):
            continuity["component_pass"] = params["component_pass"]
        continuity["failure_reason"] = task.get("failure_reason") or continuity.get("failure_reason") or ""
    elif parameter_fingerprint or params.get("evidence_sha256"):
        continuity = {
            "continuity_fingerprint": parameter_fingerprint,
            "evidence_sha256": params.get("evidence_sha256") or "",
            "continuity_gate_passed": params.get("continuity_gate_passed", False),
            "component_pass": params.get("component_pass") or {},
            "failure_reason": task.get("failure_reason") or "",
        }
    else:
        continuity = continuity_by_task.get(str(task.get("task_id") or "")) or {}
    if not continuity:
        continuity = {
            "continuity_fingerprint": params.get("continuity_fingerprint"),
            "evidence_sha256": params.get("evidence_sha256") or "",
            "continuity_gate_passed": params.get("continuity_gate_passed", False),
            "component_pass": params.get("component_pass") or {},
            "failure_reason": task.get("failure_reason") or "",
        }
    return _readiness_fingerprint(candidate_copy, continuity)


def _failure_text(task: dict[str, Any]) -> str:
    details = task.get("result_details")
    details = details if isinstance(details, dict) else {}
    values = [
        task.get("failure_reason"),
        details.get("failure_reason"),
        details.get("error"),
        details.get("classification"),
    ]
    return " ".join(str(value or "") for value in values).lower()


def _environmental_failure(task: dict[str, Any]) -> bool:
    text = _failure_text(task)
    return any(marker in text for marker in ENVIRONMENT_MARKERS) and not _economic_failure(task)


def _economic_failure(task: dict[str, Any]) -> bool:
    text = _failure_text(task)
    return any(marker in text for marker in ECONOMIC_MARKERS)


def _is_active(task: dict[str, Any]) -> bool:
    return _status(task) in ACTIVE_STATUSES


def _is_terminal_lineage(candidate: dict[str, Any], task: dict[str, Any] | None) -> bool:
    stage = str(candidate.get("stage") or "")
    if stage.startswith("COLD_ARCHIVE") or stage.endswith("_REJECT"):
        return True
    if not task:
        return False
    status = _status(task)
    if status in {"superseded", "cancelled", "archived", "rejected", "economic_reject", "economic_rejected"}:
        return True
    if _economic_failure(task) and not _environmental_failure(task):
        return True
    return False


def _stage_route(candidate: dict[str, Any]) -> tuple[str, str]:
    stage = str(candidate.get("candidate_stage") or "")
    current = str(candidate.get("stage") or "")
    if stage in {"data_continuity_repair", "continuity_repair"} or "CONTINUITY" in current:
        return "bnb_strategy_family_data_continuity", "data_continuity_repair"
    if stage in {"data_backfill", "historical_backfill"} or "BACKFILL" in current:
        return "bnb_strategy_family_data_backfill", "data_backfill"
    if stage in {"lookahead_analysis", "recursive_analysis", "bias_validation"} or "BIAS" in current:
        return "bnb_strategy_family_bias_validation", stage or "lookahead_analysis"
    if stage in {"walk_forward", "walk_forward_validation"} or "WALK_FORWARD" in current:
        return "bnb_strategy_family_walk_forward", "walk_forward"
    return "bnb_strategy_family_artifact", stage or "discovery"


def _lineage_from_candidate(candidate: dict[str, Any]) -> tuple[str, str]:
    artifact = str(candidate.get("artifact_sha256_actual") or candidate.get("artifact_sha256") or "")
    contract = str(candidate.get("contract_sha256_actual") or candidate.get("contract_sha256") or "")
    windows = candidate.get("windows") if isinstance(candidate.get("windows"), dict) else {}
    timerange = str(windows.get("discovery") or candidate.get("timerange") or "")
    return (
        _lineage_key(str(candidate.get("candidate_id") or ""), str(candidate.get("candidate_stage") or ""), artifact_sha256=artifact, contract_sha256=contract, timerange=timerange),
        timerange,
    )


def _logical_lineage_from_candidate(candidate: dict[str, Any]) -> str:
    _, timerange = _lineage_from_candidate(candidate)
    return _logical_lineage_key(
        str(candidate.get("candidate_id") or ""),
        str(candidate.get("candidate_stage") or ""),
        timerange,
    )


def _resume_candidate(
    candidate: dict[str, Any],
    task: dict[str, Any],
    continuity: dict[str, Any],
    readiness_fp: str,
    previous_fp: str,
    generation: int,
    reason: str,
) -> dict[str, Any]:
    handler, stage = _stage_route(candidate)
    candidate_out = dict(candidate)
    research_artifact = _research_artifact_for_candidate(candidate)
    candidate_out.update({
        "candidate": handler,
        "candidate_stage": stage,
        "task_id": f"profit-evidence-resume-{str(candidate.get('candidate_id')).replace('_', '-')[:48]}-{readiness_fp[:16]}",
        "dedup_key": f"profit_evidence_resume_{candidate.get('candidate_id')}_{stage}_{readiness_fp[:16]}",
        "orchestration_event_id": f"profit-evidence-reopen-{readiness_fp[:24]}",
        "orchestration_readiness_fingerprint": readiness_fp,
        "previous_readiness_fingerprint": previous_fp,
        "reopen_of_task_id": task.get("task_id"),
        "resume_of_task_id": task.get("task_id"),
        "reopen_reason": reason,
        "reopen_generation": generation,
        "recovery_trigger": reason,
        "lineage_key": _lineage_from_candidate(candidate)[0],
        "continuity_fingerprint": continuity.get("continuity_fingerprint") or (candidate.get("continuity_proof") or {}).get("continuity_fingerprint"),
        "evidence_sha256": continuity.get("evidence_sha256") or "",
        "candidate_state_fingerprint": candidate.get("state_fingerprint"),
        "post_continuity_rerun": stage == "discovery" and bool(continuity.get("continuity_gate_passed")),
    })
    if research_artifact:
        candidate_out["research_input_artifact"] = research_artifact
    return candidate_out


def _continuity_map() -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    for row in _continuity_rows():
        task_id = str(row.get("task_id") or "")
        if task_id:
            mapping[task_id] = row
    return mapping


def _historical_continuity_for_task(task_id: str, fingerprint: str) -> dict[str, Any]:
    if not task_id or not fingerprint:
        return {}
    for row in reversed(_continuity_rows()):
        if (
            str(row.get("task_id") or "") == task_id
            and str(row.get("continuity_fingerprint") or "") == fingerprint
        ):
            return row
    return {}


def _audit_ids() -> set[str]:
    ids: set[str] = set()
    for row in _read_jsonl(AUDIT, max_rows=12000):
        for key in ("event_id", "action_id", "orchestration_event_id"):
            value = row.get(key)
            if value:
                ids.add(str(value))
    return ids


def _write_projection(state: dict[str, Any]) -> None:
    for path in (STATE, REPORT):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(temporary, path)
        except OSError:
            continue


def _continuity_by_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    proof = candidate.get("continuity_proof")
    proof = proof if isinstance(proof, dict) else {}
    artifact = str(candidate.get("artifact_sha256_actual") or candidate.get("artifact_sha256") or "")
    contract = str(candidate.get("contract_sha256_actual") or candidate.get("contract_sha256") or "")
    windows = candidate.get("windows") if isinstance(candidate.get("windows"), dict) else {}
    timerange = str(windows.get("discovery") or candidate.get("timerange") or "")
    snapshot = _continuity_for(str(candidate.get("candidate_id") or ""), artifact, contract, timerange, str(proof.get("source_task_id") or ""))
    if snapshot:
        return snapshot
    return {
        "continuity_fingerprint": proof.get("continuity_fingerprint"),
        "continuity_gate_passed": proof.get("continuity_gate_passed", False),
        "evidence_sha256": "",
        "evidence_file_verified": False,
        "component_pass": proof.get("component_pass") or {},
        "failure_reason": candidate.get("wait_reason") or "",
        "task_id": proof.get("source_task_id"),
    }


def reconcile(*, write: bool = True, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    tasks = _merge_task_rows()
    continuity_by_task = _continuity_map()
    candidates = _candidate_rows()
    previous_projection = _read_json(STATE, {})
    previous_projection_lineages = {
        str(row.get("lineage_key")): row
        for row in (previous_projection.get("lineages") or [])
        if isinstance(row, dict) and row.get("lineage_key")
    }
    candidates_by_id = {str(row.get("candidate_id")): row for row in candidates}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    logical_grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for task in tasks.values():
        candidate_id = _candidate_id(task)
        stage = _candidate_stage(task)
        if not candidate_id or not stage:
            continue
        candidate = candidates_by_id.get(candidate_id)
        artifact = str(_params(task).get("strategy_artifact_sha256") or _params(task).get("strategy_file_sha256") or (candidate or {}).get("artifact_sha256") or "")
        contract = str(_params(task).get("strategy_contract_sha256") or (candidate or {}).get("contract_sha256") or "")
        timerange = str(_params(task).get("timerange") or (((candidate or {}).get("windows") or {}).get("discovery") if isinstance((candidate or {}).get("windows"), dict) else "") or "")
        grouped[_lineage_key(candidate_id, stage, artifact_sha256=artifact, contract_sha256=contract, timerange=timerange)].append(task)
        logical_grouped[_logical_lineage_key(candidate_id, stage, timerange)].append(task)

    previous_fingerprints: set[str] = set()
    for task in tasks.values():
        candidate = candidates_by_id.get(_candidate_id(task))
        if candidate:
            previous_fingerprints.add(_task_readiness_fingerprint(task, candidate, continuity_by_task))
        explicit = str(_params(task).get("orchestration_readiness_fingerprint") or "")
        if explicit:
            previous_fingerprints.add(explicit)

    worker = _worker_snapshot()
    lineages: list[dict[str, Any]] = []
    resume_requests: list[dict[str, Any]] = []
    deferred_resume_requests: list[dict[str, Any]] = []
    audit_events: list[dict[str, Any]] = []
    known_audit_ids = _audit_ids()

    all_lineage_ids = set(grouped)
    for candidate in candidates:
        lineage_key, _ = _lineage_from_candidate(candidate)
        all_lineage_ids.add(lineage_key)

    for lineage_key in sorted(all_lineage_ids):
        candidate = None
        candidate_tasks = grouped.get(lineage_key, [])
        if candidate_tasks:
            candidate = candidates_by_id.get(_candidate_id(candidate_tasks[-1]))
        if candidate is None:
            for row in candidates:
                if _lineage_from_candidate(row)[0] == lineage_key:
                    candidate = row
                    break
        current_candidate_lineage = _lineage_from_candidate(candidate)[0] if candidate else ""
        current_identity = bool(
            candidate
            and lineage_key == current_candidate_lineage
        )
        logical_lineage_key = _logical_lineage_from_candidate(candidate) if candidate else ""
        predecessor_lineage_key = ""
        if current_identity and not candidate_tasks and logical_lineage_key:
            # An artifact/contract revision changes the versioned lineage key,
            # but it must not orphan an admitted hypothesis in the same fixed
            # candidate/stage/window.  Carry only the latest predecessor task
            # context forward; the new request is built from the current
            # candidate's hashes and remains a distinct versioned task.
            predecessors = list(logical_grouped.get(logical_lineage_key) or [])
            if predecessors:
                predecessors.sort(key=lambda row: _timestamp(row))
                candidate_tasks = predecessors
                latest_predecessor = predecessors[-1]
                predecessor_artifact = str(
                    _params(latest_predecessor).get("strategy_artifact_sha256")
                    or _params(latest_predecessor).get("strategy_file_sha256")
                    or ""
                )
                predecessor_contract = str(
                    _params(latest_predecessor).get("strategy_contract_sha256") or ""
                )
                predecessor_timerange = str(
                    _params(latest_predecessor).get("timerange") or ""
                )
                predecessor_lineage_key = _lineage_key(
                    _candidate_id(latest_predecessor),
                    _candidate_stage(latest_predecessor),
                    artifact_sha256=predecessor_artifact,
                    contract_sha256=predecessor_contract,
                    timerange=predecessor_timerange,
                )
        candidate_tasks.sort(key=lambda row: _timestamp(row))
        latest = candidate_tasks[-1] if candidate_tasks else None
        active = [row for row in candidate_tasks if _is_active(row)]
        current_continuity = _continuity_by_candidate(candidate) if candidate else {}
        current_fp = _readiness_fingerprint(candidate, current_continuity) if candidate else ""
        prior_fps = [
            _task_readiness_fingerprint(row, candidate, continuity_by_task)
            for row in candidate_tasks
            if candidate
        ]
        previous_fp = prior_fps[-1] if prior_fps else ""
        current_gate = bool(current_continuity.get("continuity_gate_passed"))
        latest_status = _status(latest) if latest else ""
        latest_failure = _failure_text(latest) if latest else ""
        current_stage = str(candidate.get("stage") or "") if candidate else ""
        terminal = _is_terminal_lineage(candidate or {}, latest)
        previous_projection_row = previous_projection_lineages.get(lineage_key) or {}
        previous_projection_fp = str(
            previous_projection_row.get("current_readiness_fingerprint") or ""
        )
        if previous_projection_fp:
            readiness_changed = bool(current_fp and current_fp != previous_projection_fp)
        else:
            readiness_changed = bool(
                current_fp
                and prior_fps
                and current_fp not in set(prior_fps)
                and current_fp not in previous_fingerprints
            )
        previous_worker = previous_projection.get("worker")
        previous_worker = previous_worker if isinstance(previous_worker, dict) else {}
        worker_recovery_edge = bool(
            worker.get("healthy") is True
            and previous_worker.get("healthy") is False
        )
        worker_recovered = bool(
            worker_recovery_edge
            and latest
            and any(marker in latest_failure for marker in ("worker", "heartbeat", "lease", "claim", "identity", "timeout", "launcher"))
        )
        environmental = bool(latest and (_environmental_failure(latest) or latest_status in {"partial", "need_worker_upgrade", "worker_version_mismatch"}))
        latest_params = _params(latest) if latest else {}
        contract_bearing_task = bool(
            latest
            and (
                latest_params.get("strategy_artifact_sha256")
                or latest_params.get("strategy_file_sha256")
            )
            and latest_params.get("strategy_contract_sha256")
            and latest_params.get("timerange")
        )
        candidate_stage_present = bool(str(candidate.get("candidate_stage") or "")) if candidate else False
        resumable_stage = bool(
            candidate
            and candidate_stage_present
            and bool(candidate.get("loadable_contract", True))
            and (
                "CONTINUITY" in current_stage.upper()
                or "BACKFILL" in current_stage.upper()
                or "ENGINEERING_REPAIR" in current_stage.upper()
                or "WAIT" in current_stage.upper()
                or bool(current_continuity.get("failure_reason"))
            )
        )
        route_candidate = bool(
            resumable_stage
            and not terminal
            and not active
            and current_fp
            and contract_bearing_task
        )
        decision = "UNRESOLVED_NO_CONTRACT"
        reason = ""
        if not candidate:
            decision = "WAIT_NO_CONTRACT"
            reason = "historical_lineage_has_no_current_candidate_contract"
        elif not current_identity:
            decision = "HISTORICAL_SUPERSEDED"
            reason = "task_identity_is_not_the_current_candidate_artifact_contract_window"
        elif terminal:
            decision = "TERMINAL"
            reason = "economic_or_explicit_terminal_state"
        elif active:
            decision = "ACTIVE"
            reason = "task_already_pending_or_running"
        elif current_gate:
            decision = "NORMAL_CANDIDATE_ENGINE"
            reason = (
                "current_candidate_engine_owns_dispatch"
                if bool(candidate.get("dispatch_ready"))
                else "continuity_recovered_but_candidate_engine_has_other_gate"
            )
        elif route_candidate and (readiness_changed or worker_recovered):
            trigger = (
                "data_or_artifact_readiness_changed"
                if readiness_changed
                else "worker_recovered_after_environmental_failure"
            )
            # A resume is built from the current candidate contract, but it
            # must never bypass the candidate engine's own dispatch gate.  In
            # particular, a shared-probe sibling can observe a fresh recovery
            # while still awaiting the single authoritative probe.  Project it
            # visibly as deferred instead of turning an incomplete/blocked
            # lineage into a synthetic task that can pre-empt normal supply.
            if candidate.get("dispatch_ready") is not True:
                decision = "DEFERRED_CURRENT_CANDIDATE_GATE"
                reason = "current_candidate_engine_dispatch_not_ready"
                deferred = {
                    "lineage_key": lineage_key,
                    "candidate_id": candidate.get("candidate_id"),
                    "candidate_stage": candidate.get("candidate_stage"),
                    "candidate_stage_state": current_stage,
                    "latest_task_id": latest.get("task_id") if latest else None,
                    "readiness_fingerprint": current_fp,
                    "previous_readiness_fingerprint": previous_fp,
                    "recovery_trigger": trigger,
                    "reason": reason,
                    "candidate_wait_reason": candidate.get("wait_reason") or "",
                    "shared_probe_candidate_id": candidate.get("shared_probe_candidate_id") or "",
                    "task_eligible": False,
                }
                deferred_resume_requests.append(deferred)
                deferred_event_id = (
                    "profit-evidence-reopen-deferred-"
                    f"{stable_hash(deferred)[:24]}"
                )
                if deferred_event_id not in known_audit_ids:
                    audit_events.append({
                        "event": "self_audit_action",
                        "event_id": deferred_event_id,
                        "action_id": deferred_event_id,
                        "action_type": "profit_evidence_lineage_reopen",
                        "organ": "profit_evidence_orchestrator_v1",
                        "status": "deferred_by_current_candidate_gate",
                        **deferred,
                        "live_forbidden": True,
                        "timestamp": now.isoformat(),
                    })
            else:
                decision = "REOPEN_AND_ENQUEUE"
                reason = trigger
                generation = sum(
                    1 for row in candidate_tasks
                    if _params(row).get("orchestration_readiness_fingerprint")
                ) + 1
                request = _resume_candidate(candidate, latest or {}, current_continuity, current_fp, previous_fp, generation, reason)
                resume_requests.append(request)
                event_id = str(request["orchestration_event_id"])
                if event_id not in known_audit_ids:
                    audit_events.append({
                        "event": "self_audit_action",
                        "event_id": event_id,
                        "action_id": event_id,
                        "action_type": "profit_evidence_lineage_reopen",
                        "organ": "profit_evidence_orchestrator_v1",
                        "status": "reopen_eligible",
                        "lineage_key": lineage_key,
                        "candidate_id": candidate.get("candidate_id"),
                        "readiness_fingerprint": current_fp,
                        "previous_readiness_fingerprint": previous_fp,
                        "reason": reason,
                        "task_id": latest.get("task_id") if latest else None,
                        "live_forbidden": True,
                        "timestamp": now.isoformat(),
                    })
        elif route_candidate:
            decision = "WAIT_NO_CHANGE"
            reason = "blocking_evidence_or_readiness_fingerprint_unchanged"
        else:
            decision = "WAIT_NO_CHANGE"
            reason = "no_legal_resume_trigger"

        last_progress = _parse_ts(_timestamp(latest)) if latest else None
        age = (now - last_progress).total_seconds() if last_progress else None
        timeout = 1800
        params = _params(latest) if latest else {}
        try:
            timeout = max(60, int(params.get("timeout_seconds") or 1800))
        except (TypeError, ValueError):
            timeout = 1800
        slo = max(3600, 2 * timeout, 3 * OBSERVER_INTERVAL_SECONDS)
        watchdog_due = bool(
            latest
            and current_identity
            and route_candidate
            and not active
            and not terminal
            and age is not None
            and age >= slo
            and (environmental or decision in {"WAIT_NO_CHANGE", "UNRESOLVED_NO_CONTRACT"})
        )
        watchdog_event_id = f"profit-evidence-watchdog-{stable_hash({'lineage': lineage_key, 'fp': current_fp, 'decision': decision})[:24]}"
        if watchdog_due and watchdog_event_id not in known_audit_ids:
            audit_events.append({
                "event": "self_audit_action",
                "event_id": watchdog_event_id,
                "action_id": watchdog_event_id,
                "action_type": "PROFIT_EVIDENCE_PRODUCTION_ROOT_AUDIT",
                "organ": "profit_evidence_orchestrator_v1",
                "status": "triggered",
                "lineage_key": lineage_key,
                "candidate_id": candidate.get("candidate_id") if candidate else _candidate_id(latest or {}),
                "reason": "admitted_lineage_without_fresh_economic_decision",
                "age_seconds": round(age, 3) if age is not None else None,
                "slo_seconds": slo,
                "promotion_gate_changed": False,
                "live_forbidden": True,
                "timestamp": now.isoformat(),
            })
        lineages.append({
            "lineage_key": lineage_key,
            "logical_lineage_key": logical_lineage_key,
            "predecessor_lineage_key": predecessor_lineage_key or None,
            "candidate_id": candidate.get("candidate_id") if candidate else _candidate_id(latest or {}),
            "candidate_stage": candidate.get("candidate_stage") if candidate else _candidate_stage(latest or {}),
            "candidate_present": bool(candidate),
            "candidate_stage_state": current_stage,
            "latest_task_id": latest.get("task_id") if latest else None,
            "latest_status": latest_status,
            "active_task_count": len(active),
            "current_blocker": current_continuity.get("failure_reason") or (candidate or {}).get("wait_reason") or "",
            "current_readiness_fingerprint": current_fp,
            "previous_readiness_fingerprint": previous_fp,
            "continuity_gate_passed": current_gate,
            "readiness_changed": readiness_changed,
            "worker_recovered": worker_recovered,
            "candidate_dispatch_ready": (
                candidate.get("dispatch_ready") is True if candidate else False
            ),
            "decision": decision,
            "reason": reason,
            "watchdog": {
                "due": watchdog_due,
                "slo_seconds": slo,
                "age_seconds": round(age, 3) if age is not None else None,
                "event_id": watchdog_event_id if watchdog_due else None,
            },
        })

    for event in audit_events:
        if write:
            _append_jsonl_once(AUDIT, event)

    counts = {
        "lineage_count": len(lineages),
        "active_lineage_count": sum(bool(row["active_task_count"]) for row in lineages),
        "reopen_ready_count": len(resume_requests),
        "reopen_deferred_count": len(deferred_resume_requests),
        "unresolved_lineage_count": sum(row["decision"] == "UNRESOLVED_NO_CONTRACT" for row in lineages),
        "watchdog_due_count": sum(bool(row["watchdog"]["due"]) for row in lineages),
    }
    state = {
        "event": "profit_evidence_orchestration_state",
        "schema_version": SCHEMA_VERSION,
        "generated_at": now.isoformat(),
        "projection_only_not_a_task_owner": True,
        "task_owner": "observer_candidate_bridge_existing_cron",
        "canonical_owner": "cloud-hub-01",
        "worker": worker,
        "counts": counts,
        "lineages": lineages,
        "resume_requests": resume_requests,
        "deferred_resume_requests": deferred_resume_requests,
        "audit_events": [event.get("event_id") for event in audit_events],
        "policy": {
            "candidate_supply_is_not_lineage_reconciliation": True,
            "candidate_zero_does_not_erase_admitted_lineage": True,
            "economic_terminal_state_is_not_reopened": True,
            "unchanged_blocker_does_not_create_retry": True,
            "current_continuity_gate_true_delegates_to_normal_candidate_engine": True,
            "resume_requires_current_candidate_engine_dispatch_ready": True,
            "deferred_resume_requests_are_visible_but_not_task_eligible": True,
            "promotion_gate_unchanged": True,
            "no_second_scheduler": True,
            "no_external_live_fetch_or_trading": True,
        },
    }
    # Heartbeat age is useful as an observation, but it is not a readiness
    # transition.  Exclude that volatile field so a healthy worker cannot
    # create a fresh orchestration state on every observer cycle.
    stable_worker = {
        key: value
        for key, value in worker.items()
        if key != "heartbeat_age_seconds"
    }
    fingerprint_input = {
        key: value
        for key, value in state.items()
        if key not in {"generated_at", "audit_events", "worker"}
    }
    fingerprint_input["worker"] = stable_worker
    stable_lineages = []
    for lineage in state.get("lineages") or []:
        if not isinstance(lineage, dict):
            stable_lineages.append(lineage)
            continue
        stable_lineage = dict(lineage)
        watchdog = stable_lineage.get("watchdog")
        if isinstance(watchdog, dict):
            stable_watchdog = dict(watchdog)
            stable_watchdog.pop("age_seconds", None)
            stable_lineage["watchdog"] = stable_watchdog
        stable_lineages.append(stable_lineage)
    fingerprint_input["lineages"] = stable_lineages
    state["state_fingerprint"] = stable_hash(fingerprint_input)
    if write:
        _write_projection(state)
    return state


def main() -> int:
    print(json.dumps(reconcile(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
