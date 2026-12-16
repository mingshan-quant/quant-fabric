#!/usr/bin/env python3
"""Absorb indexed V7 futures backtest evidence into canonical Hub ledgers."""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import hashlib
import json
import os
import fcntl
import re
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

from research_identity_v7 import research_identity
from development_economic_interpretation import (
    VERSION as DEVELOPMENT_INTERPRETATION_VERSION,
    development_scope, interpretation, needs_successor, received_body_custody,
    actual_notional_projection,
)

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
TASKS = LEDGERS / "tasks.jsonl"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
EQ = LEDGERS / "execution_quality_ledger.jsonl"
MANIFEST = LEDGERS / "bnb_min_backtest_absorption_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
REPORT = REPORTS / "bnb_min_backtest_absorber_latest.json"

PAIR = "BNB/USDT:USDT"
ASSET_UNIVERSE = {
    "BNB/USDT:USDT",
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
}
SOURCE = "evidence_index_strategy_backtest_absorber_v2"
PNL_SEMANTICS_VERSION = "freqtrade_profit_total_abs_net_after_fees_v1"
VERDICT_SEMANTICS_VERSION = "candidate_gate_aware_verdict_v6"
CANDIDATE_GATE_PROJECTION_SEMANTICS_VERSION = (
    "canonical_projected_sidecar_proof_v1"
)
DATA_CONTINUITY_SEMANTICS_VERSION = "futures_component_continuity_gate_v5"
COLD_MISSING_AGE = timedelta(days=14)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def is_strategy_artifact_task(params: dict) -> bool:
    family = str(params.get("task_family") or "")
    return bool(
        params.get("candidate_id")
        and family in {
            "bnb_strategy_family_artifact_v1",
            "asset_strategy_family_artifact_v1",
        }
    )


def missing_evidence_skip_reason(
    index_row: dict,
    task_row: dict,
    *,
    now: datetime | None = None,
) -> str:
    """Classify missing evidence outside the active V7 research universe."""
    params = task_row.get("params") if isinstance(task_row.get("params"), dict) else {}
    explicit_pairs = params.get("pairs") or [params.get("pair")]
    explicit_pairs = {str(value) for value in explicit_pairs if value}
    if explicit_pairs and not (explicit_pairs & ASSET_UNIVERSE):
        return "outside_v7_asset_universe"

    task_id = str(index_row.get("task_id") or "").lower()
    if "spot" in task_id or "sol" in task_id:
        return "outside_v7_task_universe"

    timestamp = index_row.get("timestamp") or index_row.get("created_at")
    try:
        observed_at = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return ""
    current = now or datetime.now(timezone.utc)
    if current - observed_at.astimezone(timezone.utc) > COLD_MISSING_AGE:
        return "outside_hot_retention_window"
    return ""


def append_jsonl(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def iter_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024):
    if not path.exists():
        return
    size = path.stat().st_size
    start = max(0, size - max_bytes)
    with path.open("rb") as handle:
        handle.seek(start)
        if start:
            handle.readline()
        data = handle.read()
    for line_no, raw in enumerate(data.splitlines(), 1):
        try:
            value = json.loads(raw)
        except Exception:
            continue
        if isinstance(value, dict):
            yield line_no, value


def absorption_key(index_row: dict, structured: dict):
    material = {
        "task_id": index_row.get("task_id"),
        "content_sha256": index_row.get("content_sha256"),
        "export_file_hash": structured.get("export_file_hash"),
        "timeframe": structured.get("timeframe"),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode("utf-8")).hexdigest()


def diagnostic_key(index_row: dict, document: dict):
    material = {
        "task_id": index_row.get("task_id"),
        "content_sha256": index_row.get("content_sha256"),
        "failure_reason": document.get("failure_reason"),
        "parse_error": document.get("parse_error"),
        "parser_stage": document.get("parser_stage"),
        "absorption_rejection_reason": document.get("absorption_rejection_reason"),
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode("utf-8")).hexdigest()


def engine_execution_evaluation(document: dict, structured: dict) -> dict:
    """Separate an engine execution from a worker diagnostic envelope.

    A prepared feature sidecar is an input artifact, not a Freqtrade backtest
    export.  In particular, a failed process must never become economically
    meaningful merely because the worker emitted a placeholder structured
    object around that sidecar.
    """
    command = document.get("backtest_command")
    command = command if isinstance(command, dict) else {}
    export = document.get("export_diagnostics")
    export = export if isinstance(export, dict) else {}
    proof = document.get("feature_sidecar_consumption_proof")
    proof = proof if isinstance(proof, dict) else {}
    result_status = str(
        document.get("result_status") or document.get("status") or ""
    ).lower()
    result_file = str(
        structured.get("result_file")
        or structured.get("backtest_result_file")
        or document.get("backtest_result_file")
        or ""
    )
    result_basename = result_file.replace("\\", "/").rsplit("/", 1)[-1].lower()
    returncode = command.get("returncode")
    parsed_paths = export.get("parsed_export_paths")
    parsed_paths = parsed_paths if isinstance(parsed_paths, list) else []
    parsed_export_present = any(
        isinstance(item, dict)
        and item.get("exists") is True
        and int(item.get("size") or 0) > 0
        for item in parsed_paths
    )
    named_backtest_export = bool(
        result_basename
        and not result_basename.startswith("feature-sidecar-")
        and (
            result_basename.endswith(".zip")
            or result_basename.startswith("backtest-result")
        )
    )
    sidecar_masquerading_as_export = result_basename.startswith("feature-sidecar-")
    real_export_present = bool(
        not sidecar_masquerading_as_export
        and (
            structured.get("export_file_hash")
            or parsed_export_present
            or named_backtest_export
        )
    )
    stderr_text = str(command.get("stderr") or "").lower()
    post_export_ancillary_failure = bool(
        real_export_present
        and structured.get("total_trades") is not None
        and command.get("timeout") is not True
        and "store_backtest_results" in stderr_text
        and "market_change_data.reset_index().to_feather" in stderr_text
        and ("pyarrow" in stderr_text or "_feather" in stderr_text)
    )
    reasons = []
    returncode_zero = False
    if returncode not in (None, ""):
        try:
            returncode_zero = int(returncode) == 0
            if not returncode_zero and not post_export_ancillary_failure:
                reasons.append("engine_returncode_nonzero")
        except (TypeError, ValueError):
            reasons.append("engine_returncode_invalid")
    structured_complete = bool(structured) and structured.get("total_trades") is not None
    complete_export_override = bool(
        real_export_present
        and structured_complete
        and (returncode_zero or post_export_ancillary_failure)
    )
    if document.get("status_ok") is False and not complete_export_override:
        reasons.append("worker_status_not_ok")
    if (
        result_status in {"failed", "error", "partial"}
        and not complete_export_override
    ):
        reasons.append(f"result_status_{result_status}")
    if command.get("timeout") is True and not complete_export_override:
        reasons.append("engine_timeout")
    if sidecar_masquerading_as_export:
        reasons.append("non_backtest_sidecar_selected_as_export")
    if (
        proof.get("required") is True
        and proof.get("successful_backtest_proves_strategy_path_consumed") is False
        and not complete_export_override
    ):
        reasons.append("required_feature_sidecar_not_consumed_by_successful_backtest")
    if parsed_paths and not parsed_export_present and reasons:
        reasons.append("declared_backtest_export_missing")
    reasons = sorted(set(reasons))
    operational_warnings = []
    if document.get("status_ok") is False:
        operational_warnings.append("worker_status_not_ok")
    if result_status in {"failed", "error", "partial"}:
        operational_warnings.append(f"worker_result_status_{result_status}")
    if not returncode_zero and returncode not in (None, ""):
        operational_warnings.append("engine_returncode_nonzero")
    if post_export_ancillary_failure:
        operational_warnings.append("post_export_ancillary_feather_failure")
    return {
        "eligible": not reasons,
        "reasons": reasons,
        "returncode": returncode,
        "result_status": result_status,
        "result_file": result_file,
        "real_export_present": real_export_present,
        "complete_export_override": complete_export_override,
        "post_export_ancillary_failure": post_export_ancillary_failure,
        "degraded_success": bool(complete_export_override and operational_warnings),
        "operational_warnings": sorted(set(operational_warnings)),
        "completion_semantics": "economic_export_and_operational_envelope_split_v1",
    }


def apply_engine_completion_proof(document: dict, execution: dict) -> dict:
    """Project engine completion without rewriting uploaded worker evidence."""
    projected = dict(document)
    projected["engine_execution_evaluation"] = execution
    proof = document.get("feature_sidecar_consumption_proof")
    proof = dict(proof) if isinstance(proof, dict) else {}
    if (
        execution.get("eligible") is True
        and execution.get("complete_export_override") is True
        and proof.get("required") is True
        and proof.get("environment_injected") is True
        and proof.get("successful_backtest_proves_strategy_path_consumed") is not True
    ):
        proof["worker_reported_successful_backtest_proves_strategy_path_consumed"] = False
        proof["successful_backtest_proves_strategy_path_consumed"] = True
        proof["canonical_completion_source"] = (
            "current_run_hashable_trade_export_after_strategy_execution"
        )
        proof["canonical_completion_semantics"] = (
            "economic_export_and_operational_envelope_split_v1"
        )
        projected["feature_sidecar_consumption_proof"] = proof
    return projected


def existing_keys():
    keys = set()
    diagnostic_keys = set()
    semantics_fixed = set()
    verdict_fixed = set()
    continuity_fixed = set()
    superseded = set()
    for _, row in iter_jsonl(MANIFEST) or []:
        if row.get("status") == "absorbed" and row.get("absorption_key"):
            keys.add(row["absorption_key"])
        if row.get("status") == "diagnostic_terminal_skip" and row.get("diagnostic_key"):
            diagnostic_keys.add(row["diagnostic_key"])
    for _, row in iter_jsonl(EQ) or []:
        key = row.get("bnb_min_backtest_absorption_key")
        if key:
            keys.add(key)
            if row.get("pnl_semantics_version") == PNL_SEMANTICS_VERSION:
                semantics_fixed.add(key)
            if row.get("verdict_semantics_version") == VERDICT_SEMANTICS_VERSION:
                verdict_fixed.add(key)
            if row.get("data_continuity_semantics_version") == DATA_CONTINUITY_SEMANTICS_VERSION:
                continuity_fixed.add(key)
        if row.get("supersedes_bnb_min_backtest_absorption_key"):
            superseded.add(row["supersedes_bnb_min_backtest_absorption_key"])
    return keys, diagnostic_keys, semantics_fixed, verdict_fixed, continuity_fixed, superseded


def latest_eq_records_by_task() -> dict[str, dict]:
    latest = {}
    for _, row in iter_jsonl(EQ) or []:
        task_id = str(row.get("source_task_id") or "")
        if task_id and row.get("bnb_min_backtest_absorption_key"):
            latest[task_id] = row
    return latest


def verdict(structured: dict, minimum_trades: int = 30):
    pnl = float(structured.get("profit_total_abs") or 0)
    trades = int(structured.get("total_trades") or 0)
    profit_factor = float(structured.get("profit_factor") or 0)
    if trades <= 0:
        return "NO_TRADES", "insufficient_trade_evidence"
    if pnl > 0 and profit_factor > 1 and trades < minimum_trades:
        return "INCONCLUSIVE_THIN_SAMPLE", "thin_positive_insufficient_sample"
    if pnl > 0 and profit_factor > 1 and trades >= minimum_trades:
        return "POSITIVE", "freqtrade_net_after_fee_positive"
    if pnl > -1 and profit_factor >= 0.95 and trades >= 20:
        return "NEAR_POSITIVE", "thin_net_positive_or_near_positive"
    return "NEGATIVE", structured.get("cost_failure_reason") or "net_negative"


def minimum_trades_gate(params: dict, default: int = 30) -> int:
    success_gates = params.get("success_gates")
    if not isinstance(success_gates, dict):
        return default
    try:
        return max(1, int(success_gates.get("minimum_trades") or default))
    except (TypeError, ValueError):
        return default


def candidate_gate_evaluation(
    structured: dict,
    params: dict,
    slippage_stress_net: float,
    data_continuity: dict,
    feature_sidecar_consumption_proof: dict | None = None,
) -> dict | None:
    if not is_strategy_artifact_task(params):
        return None
    gates = params.get("success_gates")
    if not isinstance(gates, dict) or not gates:
        return None
    trades = int(structured.get("total_trades") or 0)
    net = float(structured.get("profit_total_abs") or 0)
    profit_factor = float(structured.get("profit_factor") or 0)
    drawdown = float(structured.get("max_drawdown") or 0)
    if drawdown > 1:
        drawdown /= 100.0
    unknown_raw = structured.get(
        "exit_reason_unknown_ratio", structured.get("unknown_ratio")
    )
    unknown_ratio = float(unknown_raw) if unknown_raw is not None else 1.0
    checks = {
        "sample_thickness": trades >= int(gates.get("minimum_trades") or 0),
        "profit_factor": profit_factor >= float(gates.get("minimum_profit_factor") or 0),
        "net_after_fee": net > float(gates.get("minimum_net_pnl") or 0),
        "slippage_stress_net": slippage_stress_net
        > float(gates.get("minimum_slippage_stress_net") or 0),
        "drawdown": drawdown <= float(gates.get("maximum_drawdown") or 1),
        "exit_reason_completeness": unknown_ratio
        <= float(gates.get("maximum_unknown_exit_ratio") or 1),
        "data_continuity": bool(data_continuity.get("passed")),
    }
    if params.get("feature_sidecars"):
        checks["input_dataset_content_hash"] = bool(re.fullmatch(
            r"[0-9a-f]{64}",
            str(structured.get("input_dataset_sha256") or ""),
        ))
        proof = feature_sidecar_consumption_proof
        if not isinstance(proof, dict):
            proof = structured.get("feature_sidecar_consumption_proof")
        checks["feature_sidecar_consumed"] = bool(
            isinstance(proof, dict)
            and proof.get("environment_injected") is True
            and proof.get("successful_backtest_proves_strategy_path_consumed")
            is True
        )
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "failed_checks": sorted(key for key, passed in checks.items() if not passed),
        "gates": gates,
    }


def data_continuity_evaluation(document: dict, params: dict) -> dict:
    """Separate expected funding sparsity from stale futures components."""
    texts = []
    for value in (
        (document.get("export_diagnostics") or {}).get("stderr_tail"),
        (document.get("structured_backtest_result") or {}).get("stderr_tail"),
        (document.get("backtest_command") or {}).get("stderr"),
    ):
        if isinstance(value, str) and value:
            texts.append(value)
    combined = "\n".join(texts)
    gaps = []
    pattern = re.compile(
        r"Missing data fillup for\s+([^,]+),\s*([^:]+):\s*"
        r"before:\s*(\d+)\s*-\s*after:\s*(\d+)\s*-\s*([\d.]+)%",
        re.IGNORECASE,
    )
    for match in pattern.finditer(combined):
        gap = {
            "pair": match.group(1).strip(),
            "timeframe": match.group(2).strip(),
            "before_candles": int(match.group(3)),
            "after_candles": int(match.group(4)),
            "filled_missing_pct": float(match.group(5)),
        }
        if gap not in gaps:
            gaps.append(gap)
    missing_funding = bool(re.search(
        r"No history for .*?,\s*funding_rate,\s*\w+\s+found",
        combined,
        re.IGNORECASE,
    ))
    missing_mark = bool(re.search(
        r"No history for .*?,\s*mark,\s*\w+\s+found",
        combined,
        re.IGNORECASE,
    ))
    informative_pairs = [
        row for row in (params.get("informative_pairs") or [])
        if isinstance(row, dict)
    ]
    required_inputs = {
        str(value) for value in (params.get("required_market_inputs") or [])
    }
    funding_declared = bool(
        any(str(row.get("candle_type") or "") == "funding_rate" for row in informative_pairs)
        or any(value.endswith("_funding_1h") for value in required_inputs)
    )
    mark_declared = bool(
        any(str(row.get("candle_type") or "") == "mark" for row in informative_pairs)
        or any("_mark_" in value or value.endswith("_mark_1h") for value in required_inputs)
    )
    component_continuity_required = funding_declared or mark_declared
    non_funding_informatives = [
        row for row in informative_pairs
        if str(row.get("candle_type") or "spot") != "funding_rate"
    ]
    data_prepare = document.get("data_prepare")
    conversions = (
        data_prepare.get("conversions")
        if isinstance(data_prepare, dict)
        and isinstance(data_prepare.get("conversions"), list)
        else []
    )
    ohlcv_window_ready = bool(conversions) and all(
        isinstance(row, dict)
        and row.get("ok") is True
        and row.get("requested_window_ready") is True
        for row in conversions
    )
    base_timeframe = str(
        params.get("timeframe") or document.get("timeframe") or ""
    )
    ohlcv_gaps = [
        row for row in gaps if str(row.get("timeframe") or "") == base_timeframe
    ]
    component_gaps = [row for row in gaps if row not in ohlcv_gaps]
    expected_sparse_funding_fill = bool(
        component_gaps
        and not ohlcv_gaps
        and funding_declared
        and not non_funding_informatives
        and ohlcv_window_ready
    )
    candidate_artifact = is_strategy_artifact_task(params)

    timerange = str(params.get("timerange") or document.get("timerange") or "")
    timerange_end = None
    if re.fullmatch(r"\d{8}-\d{8}", timerange):
        timerange_end = datetime.strptime(
            timerange.rsplit("-", 1)[1], "%Y%m%d"
        ).replace(tzinfo=timezone.utc)
    component_end_pattern = re.compile(
        r"[^,\n]+,\s*(funding_rate|mark),\s*[^,\n]+,\s*"
        r"data ends at\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})",
        re.IGNORECASE,
    )
    component_ends: dict[str, datetime] = {}
    for component, raw in component_end_pattern.findall(combined):
        parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
        current = component_ends.get(component.lower())
        if current is None or parsed > current:
            component_ends[component.lower()] = parsed
    component_end_checks: dict[str, dict] = {}
    for component, maximum_lag_hours in (("funding_rate", 12), ("mark", 2)):
        actual_end = component_ends.get(component)
        passed = bool(
            not candidate_artifact
            or not component_continuity_required
            or
            timerange_end is None
            or actual_end is None
            or actual_end >= timerange_end - timedelta(hours=maximum_lag_hours)
        )
        component_end_checks[component] = {
            "passed": passed,
            "actual_end": actual_end.isoformat() if actual_end else None,
            "required_end": timerange_end.isoformat() if timerange_end else None,
            "maximum_lag_hours": maximum_lag_hours,
            "warning_absent_means_no_stale_end_reported": actual_end is None,
        }
    optional_component_compatibility = bool(
        candidate_artifact and not component_continuity_required
    )
    checks = {
        "diagnostics_present": (
            bool(combined) or bool(conversions)
        ),
        "ohlcv_window_coverage": (
            ohlcv_window_ready and not ohlcv_gaps
            if candidate_artifact
            else ohlcv_window_ready or not conversions
        ),
        "candle_continuity": (
            not ohlcv_gaps
            and (not component_gaps or expected_sparse_funding_fill)
        ),
        "funding_history": (
            True if not funding_declared else not missing_funding
        ),
        "mark_history": (
            True if not mark_declared else not missing_mark
        ),
        "funding_end_fresh": (
            True
            if not funding_declared
            else component_end_checks["funding_rate"]["passed"]
        ),
        "mark_end_fresh": (
            True
            if not mark_declared
            else component_end_checks["mark"]["passed"]
        ),
    }
    sidecar_required = bool(params.get("feature_sidecars"))
    sidecar_prepare = document.get("feature_sidecar_preparation")
    sidecar_proof = document.get("feature_sidecar_consumption_proof")
    if sidecar_required:
        checks["feature_sidecar_continuity"] = bool(
            isinstance(sidecar_prepare, dict)
            and sidecar_prepare.get("all_ready") is True
        )
        checks["feature_sidecar_consumption"] = bool(
            isinstance(sidecar_proof, dict)
            and sidecar_proof.get("environment_injected") is True
            and sidecar_proof.get(
                "successful_backtest_proves_strategy_path_consumed"
            ) is True
        )
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "missing_fill_events": gaps,
        "maximum_filled_missing_pct": max(
            (float(row["filled_missing_pct"]) for row in gaps),
            default=0.0,
        ),
        "expected_sparse_funding_fill": expected_sparse_funding_fill,
        "funding_declared": funding_declared,
        "mark_declared": mark_declared,
        "component_continuity_required": component_continuity_required,
        "feature_sidecar_required": sidecar_required,
        "legacy_ohlcv_evidence_compatibility": (
            optional_component_compatibility
        ),
        "ohlcv_gap_events": ohlcv_gaps,
        "optional_component_gap_events": component_gaps,
        "component_end_checks": component_end_checks,
        "requested_timerange": timerange,
        "source": "worker_backtest_stderr",
        "semantics_version": DATA_CONTINUITY_SEMANTICS_VERSION,
    }


def needs_data_continuity_repair(
    key: str,
    known: set[str],
    continuity_fixed: set[str],
    superseded: set[str],
    candidate_artifact: bool,
    structured: dict,
) -> bool:
    return (
        key in known
        and key not in continuity_fixed
        and key not in superseded
        and candidate_artifact
        and float(structured.get("profit_total_abs") or 0) > 0
        and float(structured.get("profit_factor") or 0) > 1
    )


def needs_classification_repair(
    key: str,
    known: set[str],
    verdict_fixed: set[str],
    superseded: set[str],
    candidate_artifact: bool,
    structured: dict,
    candidate_minimum: int,
) -> bool:
    return (
        key in known
        and key not in verdict_fixed
        and key not in superseded
        and candidate_artifact
        and candidate_minimum > 0
    )


def latest_index_rows():
    by_task = {}
    for line_no, row in iter_jsonl(EVIDENCE_INDEX) or []:
        if row.get("node_id") not in {"local-01", "local-02"}:
            continue
        if row.get("evidence_type") != "freqtrade_min_backtest":
            continue
        task_id = str(row.get("task_id") or "")
        if not task_id:
            continue
        candidate = dict(row)
        candidate["_line_no"] = line_no
        if task_id not in by_task or str(row.get("timestamp") or "") >= str(by_task[task_id].get("timestamp") or ""):
            by_task[task_id] = candidate
    return list(by_task.values())


def latest_task_rows():
    latest = {}
    for _, row in iter_jsonl(TASKS, max_bytes=32 * 1024 * 1024) or []:
        task_id = str(row.get("task_id") or "")
        if task_id:
            previous = latest.get(task_id) or {}
            merged = dict(previous)
            merged.update(row)
            if not isinstance(row.get("params"), dict) and isinstance(previous.get("params"), dict):
                merged["params"] = previous["params"]
            claims = dict(previous.get("_absorber_claims") or {})
            claim_id = row.get("claim_id")
            if claim_id and claim_id not in claims:
                claims[claim_id] = {"commit_seq": row.get("_v8_commit_seq", row.get("kernel_commit_seq")),
                    "runtime_identity": (merged.get("params") or {}).get("require_cashflow_worker_identity")}
            merged["_absorber_claims"] = claims
            latest[task_id] = merged
    return latest


def load_evidence(index_row: dict, task_row: dict):
    stored = index_row.get("stored_as")
    if not isinstance(stored, str) or not stored or stored in {".", ".."} or Path(stored).name != stored or "/" in stored or "\\" in stored:
        raise ValueError("evidence_path_scope")
    path = INBOX.resolve() / stored
    if path.is_symlink():
        raise ValueError("evidence_symlink_forbidden")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("evidence_regular_file_required")
        raw = stream.read()
    document, custody = received_body_custody(raw, index_row, task_row)
    document = dict(document)
    document["_absorber_received_custody"] = custody
    structured = document.get("structured_backtest_result") or {}
    pair = structured.get("pair") or document.get("pair")
    timeframe = structured.get("timeframe") or document.get("timeframe")
    params = task_row.get("params") if isinstance(task_row.get("params"), dict) else {}
    candidate_artifact = is_strategy_artifact_task(params)
    if pair not in ASSET_UNIVERSE or (
        timeframe not in {"5m", "15m"}
        and not (timeframe == "1h" and candidate_artifact)
    ):
        return None
    execution = engine_execution_evaluation(document, structured)
    if not execution["eligible"]:
        document = dict(document)
        document["engine_execution_evaluation"] = execution
        document["absorption_rejection_reason"] = "+".join(execution["reasons"])
        return path, document, None
    document = apply_engine_completion_proof(document, execution)
    if not structured:
        result_status = str(document.get("result_status") or document.get("status") or "").lower()
        if document.get("status_ok") is False or result_status in {"failed", "error", "partial"}:
            return path, document, None
        raise ValueError("structured_backtest_result_missing")
    return path, document, structured


def build_records(index_row: dict, document: dict, structured: dict, key: str, task_row: dict):
    ts = document.get("created_at") or index_row.get("timestamp") or now_iso()
    params = task_row.get("params") if isinstance(task_row.get("params"), dict) else {}
    minimum_trades = minimum_trades_gate(params)
    status, reason = verdict(structured, minimum_trades)
    pnl = structured.get("profit_total_abs")
    fee = structured.get("fee_estimate")
    net_number = float(pnl or 0)
    fee_number = float(fee or 0)
    estimated_gross_before_fee = net_number + fee_number
    fee_to_estimated_gross = (
        fee_number / estimated_gross_before_fee
        if estimated_gross_before_fee > 0
        else None
    )
    raw_decision = document.get("promotion_decision")
    if isinstance(raw_decision, dict):
        if raw_decision.get("promote_candidate"):
            promotion_decision = "promote_candidate"
        elif raw_decision.get("demote_candidate"):
            promotion_decision = "demote_candidate"
        elif raw_decision.get("eliminate_candidate"):
            promotion_decision = "eliminate_candidate"
        else:
            promotion_decision = "observe"
    else:
        promotion_decision = str(raw_decision or "demote_candidate")
    evidence_ref = f"03_evidence/inbox/{index_row.get('stored_as')}"
    task_family = str(params.get("task_family") or "")
    if is_strategy_artifact_task(params):
        promotion_decision = "research_only_candidate_stage_evaluation"
    slippage = float(params.get("slippage_assumption") or 0)
    stake_amount = float(params.get("stake_amount") or 0)
    total_trades = int(structured.get("total_trades") or 0)
    slippage_stress_net = net_number - (
        total_trades * 2 * stake_amount * slippage
    )
    data_continuity = data_continuity_evaluation(document, params)
    candidate_gate = candidate_gate_evaluation(
        structured,
        params,
        slippage_stress_net,
        data_continuity,
        document.get("feature_sidecar_consumption_proof"),
    )
    legacy_candidate_gate = candidate_gate
    legacy_projected_verdict = status
    if candidate_gate and not candidate_gate["passed"]:
        legacy_projected_verdict = ("INCONCLUSIVE_DATA_CONTINUITY"
            if candidate_gate["checks"].get("data_continuity") is False else "NEGATIVE")
    cost_projection = actual_notional_projection(structured, params, legacy_candidate_gate)
    legacy_cost_diagnostics = None
    if cost_projection is not None:
        legacy_cost_diagnostics = {"basis": "stake_proxy_historical_not_actual_notional",
            "fee_estimate": fee, "fee_ratio": structured.get("fee_ratio"),
            "fee_to_profit_ratio": structured.get("fee_to_profit_ratio"),
            "estimated_gross_before_fee": estimated_gross_before_fee,
            "fee_to_estimated_gross_ratio": fee_to_estimated_gross,
            "slippage_stress_net": slippage_stress_net, "candidate_gate": legacy_candidate_gate}
        slippage_stress_net = cost_projection["slippage_stress_net"]
        candidate_gate = cost_projection["candidate_gate"]
        estimated_gross_before_fee = cost_projection.get("gross_before_trading_fees_including_funding")
        fee_to_estimated_gross = cost_projection.get("fee_to_gross_ratio")
    if candidate_gate and not candidate_gate["passed"]:
        if candidate_gate["checks"].get("data_continuity") is False:
            status = "INCONCLUSIVE_DATA_CONTINUITY"
            reason = "candidate_data_continuity_gate_failed"
        else:
            status = "NEGATIVE"
            reason = "candidate_discovery_gate_failed:" + ",".join(
                candidate_gate["failed_checks"]
            )
    if development_scope(params) and status != "INCONCLUSIVE_DATA_CONTINUITY":
        direct_status, direct_reason = verdict(structured, minimum_trades)
        if direct_status in {"NO_TRADES", "INCONCLUSIVE_THIN_SAMPLE"}:
            status, reason = direct_status, direct_reason
        if structured.get("total_trades") is None or structured.get("profit_total_abs") is None:
            status, reason = "INCONCLUSIVE_MISSING_METRICS", "native_required_metrics_missing"
    cost_failure_reason = structured.get("cost_failure_reason")
    if status in {"NEGATIVE", "NO_TRADES"}:
        cost_failure_reason = cost_failure_reason or reason
    else:
        cost_failure_reason = None
    input_dataset_sha256 = (
        document.get("input_dataset_sha256")
        or structured.get("input_dataset_sha256")
    )
    identity_task = dict(task_row)
    identity_params = dict(params)
    if input_dataset_sha256:
        identity_params["data_fingerprint"] = input_dataset_sha256
    identity_task["params"] = identity_params
    resolved_identity = (
        research_identity(identity_task)
        or params.get("research_identity_v7")
        or {}
    )
    engine_execution = document.get("engine_execution_evaluation")
    engine_execution = engine_execution if isinstance(engine_execution, dict) else {}
    common = {
        "absorbed_at": now_iso(),
        "absorbed_by": SOURCE,
        "auto_absorbed": True,
        "bnb_min_backtest_absorption_key": key,
        "source_task_id": index_row.get("task_id"),
        "node_id": index_row.get("node_id"),
        "evidence_index_line": index_row.get("_line_no"),
        "evidence_ref": evidence_ref,
        "content_sha256": index_row.get("content_sha256"),
        "strategy": structured.get("strategy") or document.get("strategy_class"),
        "pair": structured.get("pair") or document.get("pair"),
        "timeframe": structured.get("timeframe") or document.get("timeframe"),
        "timerange": structured.get("timerange") or document.get("timerange"),
        "total_trades": structured.get("total_trades"),
        "closed_trades": structured.get("total_trades"),
        "wins": structured.get("wins"),
        "losses": structured.get("losses"),
        "winrate": structured.get("winrate"),
        "net_pnl": pnl,
        "pnl": pnl,
        "profit_total_abs": pnl,
        "profit_total_pct": structured.get("profit_total_pct"),
        "fee_estimate": fee,
        "fee_ratio": structured.get("fee_ratio"),
        "fee_to_profit_ratio": structured.get("fee_to_profit_ratio"),
        "estimated_gross_before_fee": estimated_gross_before_fee,
        "fee_to_estimated_gross_ratio": fee_to_estimated_gross,
        "slippage_assumption": slippage,
        "slippage_stress_net": slippage_stress_net,
        "pnl_semantics_version": PNL_SEMANTICS_VERSION,
        "pnl_semantics_note": "Freqtrade profit_total_abs already includes trading fees; fee_estimate is diagnostic and must not be subtracted again.",
        "profit_factor": structured.get("profit_factor"),
        "max_drawdown": structured.get("max_drawdown"),
        "avg_duration": structured.get("avg_duration") or structured.get("average_duration"),
        "exit_reason_counts": structured.get("exit_reason_counts") or {},
        "exit_reason_unknown_ratio": structured.get("exit_reason_unknown_ratio", structured.get("unknown_ratio")),
        "cost_failure_reason": cost_failure_reason,
        "evidence_gate_reason": reason,
        "minimum_trades_gate": minimum_trades,
        "verdict_semantics_version": VERDICT_SEMANTICS_VERSION,
        "candidate_gate": candidate_gate,
        "candidate_gate_passed": (
            candidate_gate.get("passed") if candidate_gate else None
        ),
        "candidate_gate_projection_semantics_version": (
            CANDIDATE_GATE_PROJECTION_SEMANTICS_VERSION
            if params.get("feature_sidecars")
            else None
        ),
        "data_continuity_gate": data_continuity,
        "data_continuity_gate_passed": data_continuity.get("passed"),
        "data_continuity_semantics_version": DATA_CONTINUITY_SEMANTICS_VERSION,
        "parser_version": structured.get("parser_version"),
        "result_file": structured.get("result_file") or structured.get("backtest_result_file"),
        "promotion_decision": promotion_decision,
        "verdict": status,
        "near_positive": status == "NEAR_POSITIVE",
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "market_type": "futures",
        "exchange": "binanceusdm",
        "live_forbidden": True,
        "deploy_forbidden": True,
        "research_only": bool(params.get("research_only")),
        "task_family": task_family,
        "research_axis": params.get("research_axis"),
        "candidate_id": params.get("candidate_id"),
        "candidate_stage": params.get("candidate_stage"),
        "strategy_artifact_id": params.get("strategy_artifact_id"),
        "strategy_artifact_sha256": params.get("strategy_file_sha256"),
        "candidate_contract_path": params.get("candidate_contract_path"),
        "strategy_contract_sha256": params.get("strategy_contract_sha256"),
        "hypothesis": params.get("hypothesis"),
        "declared_novelty": params.get("declared_novelty"),
        "parent_failure_cluster": params.get("parent_failure_cluster"),
        "success_gates": params.get("success_gates") or {},
        "validation_plan": params.get("validation_plan") or {},
        "generated_by": params.get("generated_by"),
        "hypothesis_id": params.get("hypothesis_id"),
        "single_innovation": params.get("single_innovation"),
        "economic_mechanism": params.get("economic_mechanism"),
        "expected_regime": params.get("expected_regime"),
        "baseline_lineage_sha256": params.get("baseline_lineage_sha256"),
        "feature_tags": params.get("feature_tags") or [],
        "orthogonality_score": params.get("orthogonality_score"),
        "source_gaps": params.get("source_gaps") or [],
        "source_cluster_ids": params.get("source_cluster_ids") or [],
        "parent_failure_memory_fingerprint": params.get("parent_failure_memory_fingerprint"),
        "knowledge_cutoff": params.get("knowledge_cutoff"),
        "oos_seal": params.get("oos_seal") or {},
        "sealed_oos_id": params.get("sealed_oos_id"),
        "cost_model": params.get("cost_model") or {},
        "mechanism_spec_sha256": params.get("mechanism_spec_sha256"),
        "mechanism_grammar_version": params.get("mechanism_grammar_version"),
        "semantic_lineage_sha256": params.get("semantic_lineage_sha256"),
        "mechanism_lineage_id": (
            resolved_identity.get("mechanism_lineage_id")
            or params.get("mechanism_lineage_id")
        ),
        "mechanism_experiment_sha256": params.get("mechanism_experiment_sha256"),
        "mechanism_family_lineage_sha256": params.get("mechanism_family_lineage_sha256"),
        "evidence_independence_class": params.get("evidence_independence_class"),
        "replication_of_candidate_id": params.get("replication_of_candidate_id"),
        "experiment_type": params.get("experiment_type"),
        "parent_candidate_ids": params.get("parent_candidate_ids") or [],
        "selection_protocol": params.get("selection_protocol"),
        "multiplicity_family_id": params.get("multiplicity_family_id"),
        "family_trial_count": params.get("family_trial_count"),
        "family_trial_budget": params.get("family_trial_budget"),
        "research_identity_v7": resolved_identity,
        "artifact_instance_id": resolved_identity.get("artifact_instance_id"),
        "experiment_id": resolved_identity.get("experiment_id"),
        "validation_window_id": resolved_identity.get("validation_window_id"),
        "evidence_instance_id": resolved_identity.get("evidence_instance_id"),
        "data_fingerprint": input_dataset_sha256,
        "feature_sidecars": params.get("feature_sidecars") or [],
        "feature_sidecar_preparation": (
            document.get("feature_sidecar_preparation") or {}
        ),
        "feature_sidecar_consumption_proof": (
            document.get("feature_sidecar_consumption_proof") or {}
        ),
        "input_dataset_manifest": document.get("input_dataset_manifest") or {},
        "input_dataset_sha256": input_dataset_sha256,
        "engine_execution_evaluation": engine_execution,
        "engine_degraded_success": bool(engine_execution.get("degraded_success")),
        "operational_warnings": engine_execution.get("operational_warnings") or [],
        "worker_reported_result_status": document.get("result_status") or document.get("status"),
        "worker_reported_status_ok": document.get("status_ok"),
    }
    if document.get("_absorber_received_custody"):
        common["received_evidence_custody"] = document["_absorber_received_custody"]
    if cost_projection is not None:
        common.update(cost_projection_semantics_version=cost_projection["semantics_version"],
            actual_notional_costs=cost_projection, actual_fee_total=cost_projection.get("fees"),
            baseline_net_after_slippage=cost_projection.get("baseline_net_after_slippage"),
            preregistered_stress_net=cost_projection.get("preregistered_stress_net"),
            legacy_cost_diagnostics=legacy_cost_diagnostics,
            worker_fee_fields_basis="legacy_diagnostics_only_use_actual_fee_total")
    development = interpretation(structured, params, status, legacy_candidate_gate,
                                data_continuity, index_row, document)
    if development:
        common.update({
            "evidence_id": index_row.get("evidence_id") or document.get("evidence_id"),
            "legacy_projected_verdict": legacy_projected_verdict,
            "development_interpretation_version": DEVELOPMENT_INTERPRETATION_VERSION,
            "development_economic_interpretation": development,
            "development_classification": development["classification"],
            "interpreted_profit_total_pct": development["percentage"]["value"],
        })
        if params.get("require_trade_cashflows") is True:
            common["evidence_authority_class"] = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
            common["independent_mechanism_increment"] = False
            common["promotion_decision"] = "research_only_development_interpretation"
            common["near_positive"] = False
            if status not in {"INCONCLUSIVE_DATA_CONTINUITY", "INCONCLUSIVE_MISSING_METRICS"}:
                if development["cashflow"]["status"] != "VALID":
                    common["verdict"] = "INCONCLUSIVE_CASHFLOW_EVIDENCE"
                elif status not in {"NO_TRADES", "INCONCLUSIVE_THIN_SAMPLE"}:
                    common["verdict"] = "DEVELOPMENT_ONLY"
    structured_record = {
        "event": "structured_backtest_result_absorbed",
        "timestamp": ts,
        "source": SOURCE,
        **common,
        "structured_backtest_result": structured,
    }
    eq_record = {
        "event": "execution_quality_snapshot",
        "timestamp": ts,
        "source": SOURCE,
        **common,
    }
    return structured_record, eq_record


def main():
    known, known_diagnostics, semantics_fixed, verdict_fixed, continuity_fixed, superseded = existing_keys()
    latest_eq = latest_eq_records_by_task()
    absorbed = []
    diagnostic_skips = []
    cold_missing_skips = []
    skipped = []
    errors = []
    selected_timeframes = set()
    task_rows = latest_task_rows()
    # Replay semantic repairs in economic time order.  A late repair of an old
    # evidence instance must never become the apparent newest execution.
    rows = sorted(
        latest_index_rows(), key=lambda row: str(row.get("timestamp") or "")
    )
    for index_row in rows:
        task_id = str(index_row.get("task_id") or "")
        task_row = task_rows.get(task_id) or {}
        task_params = task_row.get("params") if isinstance(task_row.get("params"), dict) else {}
        candidate_artifact = is_strategy_artifact_task(task_params)
        hinted_timeframe = "15m" if "-15m-" in task_id else ("5m" if "-5m-" in task_id else "")
        if not candidate_artifact and hinted_timeframe and hinted_timeframe in selected_timeframes:
            continue
        stored_as = str(index_row.get("stored_as") or "")
        try:
            loaded = load_evidence(index_row, task_row)
            if not loaded:
                continue
            path, document, structured = loaded
            if structured is None:
                key = diagnostic_key(index_row, document)
                if key in known_diagnostics:
                    skipped.append({
                        "task_id": index_row.get("task_id"),
                        "reason": "duplicate_terminal_diagnostic",
                        "diagnostic_key": key,
                    })
                    continue
                diagnostic = {
                    "event": "strategy_backtest_absorption",
                    "timestamp": now_iso(),
                    "status": "diagnostic_terminal_skip",
                    "diagnostic_key": key,
                    "task_id": index_row.get("task_id"),
                    "timeframe": document.get("timeframe"),
                    "evidence_path": str(path),
                    "failure_reason": document.get("failure_reason") or "terminal_backtest_failure",
                    "absorption_rejection_reason": document.get("absorption_rejection_reason"),
                    "engine_execution_evaluation": document.get("engine_execution_evaluation") or {},
                    "parse_error": document.get("parse_error"),
                    "parser_stage": document.get("parser_stage"),
                    "result_status": document.get("result_status") or document.get("status"),
                    "status_ok": document.get("status_ok"),
                    "retry_policy": "do_not_retry_absorption_without_new_evidence",
                }
                append_jsonl(MANIFEST, diagnostic)
                known_diagnostics.add(key)
                diagnostic_skips.append(diagnostic)
                continue
            timeframe = str(structured.get("timeframe") or document.get("timeframe") or "")
            if not candidate_artifact and timeframe in selected_timeframes:
                continue
            if not candidate_artifact:
                selected_timeframes.add(timeframe)
            key = absorption_key(index_row, structured)
            latest_record = latest_eq.get(task_id)
            latest_key = str(
                (latest_record or {}).get("bnb_min_backtest_absorption_key") or ""
            )
            pnl_repair = bool(
                latest_record
                and latest_record.get("pnl_semantics_version")
                != PNL_SEMANTICS_VERSION
            )
            candidate_minimum = minimum_trades_gate(task_params)
            classification_repair = bool(
                latest_record
                and candidate_artifact
                and latest_record.get("verdict_semantics_version")
                != VERDICT_SEMANTICS_VERSION
            )
            continuity_repair = bool(
                latest_record
                and candidate_artifact
                and latest_record.get("data_continuity_semantics_version")
                != DATA_CONTINUITY_SEMANTICS_VERSION
            )
            gate_projection_repair = bool(
                latest_record
                and candidate_artifact
                and task_params.get("feature_sidecars")
                and latest_record.get(
                    "candidate_gate_projection_semantics_version"
                )
                != CANDIDATE_GATE_PROJECTION_SEMANTICS_VERSION
            )
            development_interpretation_repair = False
            if development_scope(task_params):
                preview, _ = build_records(index_row, document, structured, key, task_row)
                development_interpretation_repair = needs_successor(latest_record, preview, index_row)
            repair = (
                pnl_repair
                or classification_repair
                or continuity_repair
                or gate_projection_repair
                or development_interpretation_repair
            )
            if latest_record and not repair:
                skipped.append({"task_id": index_row.get("task_id"), "reason": "duplicate", "absorption_key": key})
                continue
            supersede_key = latest_key if repair else ""
            write_key = (
                hashlib.sha256(
                    (
                        supersede_key
                        + "|"
                        + PNL_SEMANTICS_VERSION
                        + "|"
                        + VERDICT_SEMANTICS_VERSION
                        + "|"
                        + DATA_CONTINUITY_SEMANTICS_VERSION
                        + "|"
                        + CANDIDATE_GATE_PROJECTION_SEMANTICS_VERSION
                        + ("|" + DEVELOPMENT_INTERPRETATION_VERSION
                           if development_interpretation_repair else "")
                    ).encode("utf-8")
                ).hexdigest()
                if repair
                else key
            )
            structured_record, eq_record = build_records(
                index_row, document, structured, write_key, task_row
            )
            if repair:
                structured_record["supersedes_bnb_min_backtest_absorption_key"] = supersede_key
                eq_record["supersedes_bnb_min_backtest_absorption_key"] = supersede_key
                correction_reasons = []
                if pnl_repair:
                    correction_reasons.append("freqtrade_profit_total_abs_was_double_fee_subtracted")
                if classification_repair:
                    correction_reasons.append("candidate_data_precondition_precedes_economic_verdict")
                if continuity_repair:
                    correction_reasons.append("component_continuity_scope_was_not_explicit")
                if gate_projection_repair:
                    correction_reasons.append(
                        "candidate_gate_used_worker_sidecar_flag_instead_of_canonical_projection"
                    )
                if development_interpretation_repair:
                    correction_reasons.append("development_sample_unit_cashflow_successor_interpretation")
                    cost_projection_version = structured_record.get("cost_projection_semantics_version")
                    if cost_projection_version and (latest_record or {}).get("cost_projection_semantics_version") != cost_projection_version:
                        correction_reasons.append("legacy_stake_cost_gate_replaced_by_actual_notional_task_slippage")
                structured_record["correction_reason"] = "+".join(correction_reasons)
                eq_record["correction_reason"] = "+".join(correction_reasons)
            append_jsonl(STRUCTURED, structured_record)
            append_jsonl(EQ, eq_record)
            manifest = {
                "event": "strategy_backtest_absorption",
                "timestamp": now_iso(),
                "status": "absorbed",
                "absorption_key": write_key,
                "task_id": index_row.get("task_id"),
                "timeframe": structured.get("timeframe"),
                "evidence_path": str(path),
                "structured_ledger": str(STRUCTURED),
                "execution_quality_ledger": str(EQ),
            }
            append_jsonl(MANIFEST, manifest)
            known.add(write_key)
            semantics_fixed.add(write_key)
            verdict_fixed.add(write_key)
            continuity_fixed.add(write_key)
            latest_eq[task_id] = eq_record
            absorbed.append(manifest)
        except FileNotFoundError as exc:
            skip_reason = missing_evidence_skip_reason(index_row, task_row)
            if skip_reason:
                cold_missing_skips.append({"task_id": task_id, "stored_as": stored_as, "reason": skip_reason})
            else:
                errors.append({"task_id": task_id, "error": str(exc), "stored_as": stored_as})
        except Exception as exc:
            error = {"task_id": index_row.get("task_id"), "error": str(exc), "stored_as": index_row.get("stored_as")}
            errors.append(error)

    report = {
        "event": "strategy_backtest_absorber_run",
        "timestamp": now_iso(),
        "source": SOURCE,
        "absorbed_count": len(absorbed),
        "absorbed": absorbed,
        "diagnostic_terminal_skip_count": len(diagnostic_skips),
        "diagnostic_terminal_skips": diagnostic_skips,
        "cold_missing_skip_count": len(cold_missing_skips),
        "cold_missing_skips": cold_missing_skips,
        "duplicate_skips": len(skipped),
        "errors": errors,
        "status": "ok" if not errors else "partial",
        "hard_gates": {"verified_positive": 0, "forward_candidate": 0, "live_small_readiness": "NOT_READY"},
    }
    atomic_json(REPORT, report)
    if absorbed or errors or diagnostic_skips:
        append_jsonl(SELF_AUDIT, {
            **report,
            "event": "self_audit_action",
            "organ": SOURCE,
            "action": "absorb_v7_strategy_backtest_evidence",
            "silent": not errors,
        })
    if diagnostic_skips:
        append_jsonl(FAILURES, {
            "event": "failure_pattern_observed",
            "timestamp": now_iso(),
            "pattern_id": "engineering_failure_rejected_from_economic_evidence",
            "root_cause": (
                "worker diagnostic or input artifact was emitted beside a failed "
                "engine execution and must not enter PnL/PF/trade-count control planes"
            ),
            "diagnostic_count": len(diagnostic_skips),
            "diagnostics": diagnostic_skips,
            "immunity_rule": (
                "require successful engine semantics and a real backtest export; "
                "retain failed evidence only as append-only diagnostic truth"
            ),
        })
    if errors:
        append_jsonl(FAILURES, {
            "event": "failure_pattern_observed",
            "timestamp": now_iso(),
            "pattern_id": "v7_strategy_backtest_absorption_error",
            "root_cause": "indexed V7 strategy backtest evidence could not be absorbed",
            "errors": errors,
            "immunity_rule": "retain evidence, expose parse/path errors, and retry idempotently",
        })
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
