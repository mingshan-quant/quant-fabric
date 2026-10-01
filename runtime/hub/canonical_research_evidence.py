#!/usr/bin/env python3
"""Project append-only research evidence into one deterministic current view.

The source ledgers remain immutable.  Corrections are resolved by their
explicit supersede links, while separate executions are ordered by economic
observation time rather than by the time a repair row was appended.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable


KEY_LINKS = (
    ("bnb_min_backtest_absorption_key", "supersedes_bnb_min_backtest_absorption_key"),
    ("matrix_absorption_key", "supersedes_matrix_absorption_key"),
)


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
    ).hexdigest()


def parse_timestamp(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def observation_timestamp(row: dict[str, Any]) -> str:
    """Return when the economic observation occurred, not repair append time."""
    for key in (
        "timestamp",
        "result_timestamp",
        "completed_at",
        "finished_at",
        "created_at",
    ):
        parsed = parse_timestamp(row.get(key))
        if parsed:
            return parsed.isoformat()
    return ""


def absorption_link(row: dict[str, Any]) -> tuple[str, str, str] | None:
    for key_field, supersedes_field in KEY_LINKS:
        key = str(row.get(key_field) or "")
        supersedes = str(row.get(supersedes_field) or "")
        if key or supersedes:
            return key_field, key, supersedes
    return None


def execution_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Identity of one engine execution/variant, independent of repair rows."""
    source_task_id = str(row.get("source_task_id") or row.get("task_id") or "")
    evidence_ref = str(row.get("evidence_ref") or row.get("source_evidence") or "")
    return {
        "source_task_id": source_task_id,
        "evidence_ref": evidence_ref if not source_task_id else "",
        "candidate_id": row.get("candidate_id"),
        "candidate_stage": row.get("candidate_stage") or row.get("research_axis"),
        "parameter_set_id": row.get("parameter_set_id") or row.get("variant"),
        "strategy": row.get("strategy"),
        "pair": row.get("pair") or row.get("hot_asset"),
        "timerange": row.get("timerange"),
    }


def execution_id(row: dict[str, Any]) -> str:
    return stable_hash(execution_identity(row))


def control_plane_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Economic experiment slot whose newest valid execution controls state."""
    return {
        "candidate_id": row.get("candidate_id"),
        "candidate_stage": row.get("candidate_stage") or row.get("research_axis"),
        "mechanism_lineage_id": row.get("mechanism_lineage_id"),
        "artifact_instance_id": row.get("artifact_instance_id"),
        "strategy": row.get("strategy") or row.get("strategy_class"),
        "pair": row.get("pair") or row.get("hot_asset"),
        "timeframe": row.get("timeframe"),
        "timerange": row.get("timerange"),
        "parameter_set_id": row.get("parameter_set_id") or row.get("variant"),
        "validation_window_id": row.get("validation_window_id"),
    }


def control_plane_id(row: dict[str, Any]) -> str:
    identity = control_plane_identity(row)
    has_research_identity = bool(
        identity.get("candidate_id")
        or identity.get("mechanism_lineage_id")
        or identity.get("artifact_instance_id")
    )
    has_experiment_shape = bool(
        identity.get("strategy")
        and identity.get("pair")
        and identity.get("timeframe")
        and identity.get("timerange")
    )
    if not (has_research_identity or has_experiment_shape):
        return "execution:" + str(
            row.get("canonical_execution_id") or execution_id(row)
        )
    return stable_hash(identity)


def _continuity_rank(row: dict[str, Any]) -> int:
    gate = row.get("data_continuity_gate")
    if isinstance(gate, dict) and "passed" in gate:
        return 2 if gate.get("passed") is True else 0
    verdict = str(row.get("verdict") or "").upper()
    if "DATA_CONTINUITY" in verdict:
        return 0
    return 1


def _control_authority_key(row: dict[str, Any]) -> tuple[int, int, str, str, int]:
    fingerprint = str(
        row.get("data_fingerprint")
        or ((row.get("research_identity_v7") or {}).get("experiment_descriptor") or {}).get(
            "data_fingerprint"
        )
        or ""
    )
    declared_fingerprint = int(bool(fingerprint and fingerprint != "UNDECLARED"))
    observed, task_id, ordinal = _observation_key(row)
    return _continuity_rank(row), declared_fingerprint, observed, task_id, ordinal


def current_control_plane(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Choose one execution per economic slot without deleting older evidence."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for source in records:
        if not isinstance(source, dict):
            continue
        row = dict(source)
        groups.setdefault(control_plane_id(row), []).append(row)
    selected: list[dict[str, Any]] = []
    superseded: list[dict[str, Any]] = []
    for identity, group in groups.items():
        group.sort(key=_control_authority_key)
        winner = dict(group[-1])
        winner["canonical_control_plane_id"] = identity
        winner["eligible_for_current_control_plane"] = True
        selected.append(winner)
        for loser in group[:-1]:
            superseded.append(
                {
                    "canonical_control_plane_id": identity,
                    "superseded_execution_id": loser.get("canonical_execution_id")
                    or execution_id(loser),
                    "superseded_source_task_id": loser.get("source_task_id")
                    or loser.get("task_id"),
                    "current_execution_id": winner.get("canonical_execution_id")
                    or execution_id(winner),
                    "current_source_task_id": winner.get("source_task_id")
                    or winner.get("task_id"),
                    "reason": "newer_or_more_complete_execution_for_same_economic_slot",
                }
            )
    selected.sort(key=_observation_key)
    return {
        "records": selected,
        "superseded_executions": superseded,
        "slot_count": len(groups),
    }


def _authority_key(row: dict[str, Any]) -> tuple[int, str, int]:
    correction = 1 if row.get("correction_reason") else 0
    absorbed = str(row.get("absorbed_at") or row.get("recorded_at") or "")
    return correction, absorbed, int(row.get("_ledger_ordinal") or 0)


def _observation_key(row: dict[str, Any]) -> tuple[str, str, int]:
    return (
        observation_timestamp(row),
        str(row.get("source_task_id") or row.get("task_id") or ""),
        int(row.get("_ledger_ordinal") or 0),
    )


def non_execution_reason(row: dict[str, Any]) -> str:
    """Explain why one append-only row is not an engine observation."""
    if str(row.get("event") or "") == "structured_backtest_result_repair":
        return "repair_envelope"
    if row.get("economic_execution_eligible") is False:
        return str(row.get("non_execution_reason") or "explicitly_ineligible")
    structured = row.get("structured_backtest_result")
    structured = structured if isinstance(structured, dict) else {}
    result_file = str(
        row.get("result_file")
        or structured.get("result_file")
        or structured.get("backtest_result_file")
        or ""
    )
    basename = result_file.replace("\\", "/").rsplit("/", 1)[-1].lower()
    proof = row.get("feature_sidecar_consumption_proof")
    proof = proof if isinstance(proof, dict) else {}
    stderr = str(structured.get("stderr_tail") or row.get("stderr_tail") or "").lower()
    launcher_blocked = any(
        marker in stderr
        for marker in (
            "winerror 4551",
            "application control policy has blocked",
            "\u5e94\u7528\u7a0b\u5e8f\u63a7\u5236\u7b56\u7565\u5df2\u963b\u6b62",
        )
    )
    sidecar_masquerading_as_export = basename.startswith("feature-sidecar-")
    sidecar_not_consumed = proof.get("required") is True and proof.get(
        "successful_backtest_proves_strategy_path_consumed"
    ) is False
    if sidecar_masquerading_as_export and (sidecar_not_consumed or launcher_blocked):
        return "failed_engine_sidecar_misclassified_as_backtest_export"
    return ""


def is_economic_execution(row: dict[str, Any]) -> bool:
    """Keep diagnostics and repair envelopes out of economic control planes."""
    return not non_execution_reason(row)


def execution_trade_count(row: dict[str, Any]) -> int | None:
    """Return an explicit engine trade count without treating missing as zero."""
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    for source in (row, metrics):
        for key in ("total_trades", "closed_trades", "trade_count"):
            value = source.get(key)
            if value is None or value == "":
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return None


def canonicalize_records(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Resolve correction chains and exact duplicate execution snapshots."""
    rows: list[dict[str, Any]] = []
    keyed: dict[tuple[str, str], dict[str, Any]] = {}
    superseded: set[tuple[str, str]] = set()
    correction_count = 0
    for ordinal, source in enumerate(records, 1):
        if not isinstance(source, dict):
            continue
        row = dict(source)
        row["_ledger_ordinal"] = ordinal
        link = absorption_link(row)
        if link:
            key_field, key, previous = link
            if key:
                keyed[(key_field, key)] = row
            if previous:
                superseded.add((key_field, previous))
                correction_count += 1
        rows.append(row)

    terminal: list[dict[str, Any]] = []
    keyed_ordinals: set[int] = set()
    for (key_field, key), row in keyed.items():
        keyed_ordinals.add(int(row["_ledger_ordinal"]))
        if (key_field, key) not in superseded:
            terminal.append(row)
    terminal.extend(
        row for row in rows if int(row["_ledger_ordinal"]) not in keyed_ordinals
    )

    by_execution: dict[str, dict[str, Any]] = {}
    for row in terminal:
        identity = execution_id(row)
        previous = by_execution.get(identity)
        if previous is None or _authority_key(row) >= _authority_key(previous):
            by_execution[identity] = row

    canonical: list[dict[str, Any]] = []
    for identity, source in by_execution.items():
        row = dict(source)
        row["canonical_execution_id"] = identity
        row["canonical_observed_at"] = observation_timestamp(row)
        row["canonical_source"] = "correction_supersede_projection_v1"
        row["canonical_record_class"] = (
            "economic_execution"
            if is_economic_execution(row)
            else "non_execution_repair_envelope"
        )
        reason = non_execution_reason(row)
        if reason:
            row["non_execution_reason"] = reason
            row["economic_execution_eligible"] = False
        canonical.append(row)
    canonical.sort(key=_observation_key)
    economic_executions = [
        row for row in canonical if is_economic_execution(row)
    ]
    non_execution_envelopes = [
        row for row in canonical if not is_economic_execution(row)
    ]
    trade_counts = [execution_trade_count(row) for row in economic_executions]
    trade_producing_executions = sum(
        count is not None and count > 0 for count in trade_counts
    )
    zero_trade_executions = sum(count == 0 for count in trade_counts)
    trade_count_unknown_executions = sum(count is None for count in trade_counts)

    latest_by_candidate_stage: dict[tuple[str, str], dict[str, Any]] = {}
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in economic_executions:
        candidate_id = str(row.get("candidate_id") or "")
        stage = str(row.get("candidate_stage") or "")
        if candidate_id and stage:
            grouped.setdefault((candidate_id, stage), []).append(row)
    for identity, group in grouped.items():
        group.sort(key=_observation_key)
        latest_by_candidate_stage[identity] = {
            **group[-1],
            "_evidence_rows": group,
        }

    duplicate_execution_snapshots = max(0, len(terminal) - len(canonical))
    stats = {
        "schema_version": "canonical_research_evidence_projection_v2",
        "raw_record_count": len(rows),
        "keyed_record_count": len(keyed),
        "superseded_record_count": len(superseded),
        "correction_record_count": correction_count,
        "terminal_record_count": len(terminal),
        "duplicate_execution_snapshot_count": duplicate_execution_snapshots,
        "canonical_record_count": len(canonical),
        "canonical_execution_count": len(economic_executions),
        "trade_producing_execution_count": trade_producing_executions,
        "zero_trade_execution_count": zero_trade_executions,
        "trade_count_unknown_execution_count": trade_count_unknown_executions,
        "execution_trade_count_identity_pass": bool(
            len(economic_executions)
            == trade_producing_executions
            + zero_trade_executions
            + trade_count_unknown_executions
        ),
        "non_execution_envelope_count": len(non_execution_envelopes),
        "duplicate_or_repair_rows_removed": max(0, len(rows) - len(canonical)),
        "candidate_stage_count": len(latest_by_candidate_stage),
    }
    stats["classification_identity_pass"] = bool(
        len(rows)
        == stats["superseded_record_count"]
        + stats["duplicate_execution_snapshot_count"]
        + stats["canonical_execution_count"]
        + stats["non_execution_envelope_count"]
    )
    control = current_control_plane(economic_executions)
    stats["current_control_plane_count"] = len(control["records"])
    stats["cross_execution_superseded_count"] = len(
        control["superseded_executions"]
    )
    stats["projection_fingerprint"] = stable_hash(
        {
            "canonical_execution_ids": [
                row["canonical_execution_id"] for row in canonical
            ],
            **{k: v for k, v in stats.items() if k != "projection_fingerprint"},
        }
    )
    return {
        "records": canonical,
        "latest_by_candidate_stage": latest_by_candidate_stage,
        "current_control_plane": control,
        "stats": stats,
    }


def public_record(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if not key.startswith("_ledger_")}
