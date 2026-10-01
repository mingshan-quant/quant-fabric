#!/usr/bin/env python3
"""Absorb BNB parameter-matrix evidence from evidence_index/inbox into EQ.

Hub-only, deterministic, idempotent.  This closes the gap where L02 evidence is
indexed and stored in the inbox but never reaches execution_quality/ranking
because older absorbers only read R4 staging files.
"""
# LEDGER_READER_MODE: bounded_tail
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
EQ = LEDGERS / "execution_quality_ledger.jsonl"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
SCHEDULER = LEDGERS / "strategy_scheduler.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
RULE_SELF_AUDIT = LEDGERS / "rule_self_audit.jsonl"
MANIFEST = LEDGERS / "parameter_matrix_absorption_manifest.jsonl"
MANIFEST_STATE = LEDGERS / "parameter_matrix_absorption_manifest_state.json"
TEMPORAL_STATE = LEDGERS / "bnb_temporal_robustness_state.json"
RANKING_PATHS = [
    LEDGERS / "strategy_pool_ranking.json",
    LEDGERS / "pools" / "strategy_pool_ranking.json",
    ROOT / "pools" / "strategy_pool_ranking.json",
]

SOURCE = "evidence_index_parameter_matrix_absorber_v1"
PAIR = "BNB/USDT:USDT"
PNL_SEMANTICS_VERSION = "freqtrade_profit_total_abs_net_after_fees_v1"
POST_GATE_GUARD = ROOT / "10_scripts" / "ranking_post_gate_guard.py"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_json_atomic(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def semantic_value(value):
    """Drop transport timestamps while preserving decision-bearing state."""
    volatile_keys = {
        "timestamp",
        "generated_at",
        "updated_at",
        "absorbed_at",
        "observed_at",
        "last_seen_at",
        "parameter_matrix_absorbed_at",
        "parameter_matrix_absorbed_results",
    }
    if isinstance(value, dict):
        return {
            key: semantic_value(item)
            for key, item in sorted(value.items())
            if key not in volatile_keys
        }
    if isinstance(value, list):
        return [semantic_value(item) for item in value]
    return value


def bnb_scheduler_fingerprint(value):
    projection = {
        key: value.get(key)
        for key in (
            "parameter_matrix_state",
            "parameter_matrix_seen_results",
            "parameter_matrix_negative_results",
            "parameter_matrix_duplicate_summary",
            "verified_positive",
            "forward_candidate",
            "live_small_readiness",
            "strategy_family_radar",
            "temporal_robustness",
            "temporal_failure_cluster",
            "next_experiment",
            "next_direction",
        )
    }
    return sha_text(
        json.dumps(
            semantic_value(projection),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def append_jsonl(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def read_json(path, default=None):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value
    except Exception:
        return default


def append_manifest_event(summary, report_path):
    """Keep the append-only audit concise while the full snapshot stays in reports."""
    duplicate_summary = summary.get("duplicate_summary") or {}
    duplicate_records = sum(
        int(item.get("evidence_index_records") or 0)
        for item in duplicate_summary.values()
        if isinstance(item, dict)
    )
    semantic = {
        "seen_results": int(summary.get("seen_results") or 0),
        "new_entry_count": int(summary.get("new_entries") or 0),
        "skipped_existing": int(summary.get("skipped_existing") or 0),
        "positive_results": int(summary.get("positive_results") or 0),
        "negative_results": int(summary.get("negative_results") or 0),
        "near_positive_results": int(summary.get("near_positive_results") or 0),
        "verified_positive": int(summary.get("verified_positive") or 0),
        "forward_candidate": int(summary.get("forward_candidate") or 0),
        "live_small_readiness": summary.get("live_small_readiness") or "NOT_READY",
        "duplicate_task_count": len(duplicate_summary),
        "duplicate_evidence_record_count": duplicate_records,
        "error_count": len(summary.get("errors") or []),
    }
    fingerprint = sha_text(
        json.dumps(semantic, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    )
    state = read_json(MANIFEST_STATE, {}) or {}
    last_appended = None
    try:
        last_appended = datetime.fromisoformat(
            str(state.get("last_appended_at") or "").replace("Z", "+00:00")
        )
        if last_appended.tzinfo is None:
            last_appended = last_appended.replace(tzinfo=timezone.utc)
    except Exception:
        last_appended = None
    timestamp = datetime.now(timezone.utc)
    interval_due = bool(
        not last_appended
        or (timestamp - last_appended).total_seconds() >= 6 * 3600
    )
    changed = fingerprint != state.get("fingerprint")
    should_append = bool(
        semantic["new_entry_count"]
        or semantic["error_count"]
        or changed
        or interval_due
    )
    if should_append:
        append_jsonl(
            MANIFEST,
            {
                "event": "parameter_matrix_absorption_manifest_event_v2",
                "timestamp": timestamp.isoformat(),
                "source": SOURCE,
                "pair": PAIR,
                **semantic,
                "state_fingerprint": fingerprint,
                "full_snapshot_path": str(report_path),
                "append_policy": "semantic_change_or_6h_heartbeat",
            },
        )
        write_json_atomic(
            MANIFEST_STATE,
            {
                "event": "parameter_matrix_absorption_manifest_state",
                "updated_at": timestamp.isoformat(),
                "last_appended_at": timestamp.isoformat(),
                "fingerprint": fingerprint,
                "semantic": semantic,
                "full_snapshot_path": str(report_path),
            },
        )
    return {
        "appended": should_append,
        "state_fingerprint": fingerprint,
        "policy": "semantic_change_or_6h_heartbeat",
        "full_snapshot_retained": True,
    }


def iter_jsonl(path, max_bytes=32 * 1024 * 1024):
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
            yield line_no, json.loads(raw)
        except Exception:
            continue


def existing_absorption_keys():
    keys = set()
    repairable = set()
    superseded = set()
    for _, rec in iter_jsonl(EQ) or []:
        key = rec.get("matrix_absorption_key")
        if key:
            keys.add(key)
            if rec.get("profit_total_abs") is None and (rec.get("total_trades") or 0) > 0:
                repairable.add(key)
        if rec.get("supersedes_matrix_absorption_key"):
            superseded.add(rec["supersedes_matrix_absorption_key"])
    return keys, repairable, superseded


def existing_structured_keys():
    keys = set()
    repairable = set()
    superseded = set()
    for _, rec in iter_jsonl(STRUCTURED) or []:
        key = rec.get("matrix_absorption_key")
        if key:
            keys.add(key)
            if rec.get("profit_total_abs") is None and (rec.get("total_trades") or 0) > 0:
                repairable.add(key)
        if rec.get("supersedes_matrix_absorption_key"):
            superseded.add(rec["supersedes_matrix_absorption_key"])
    return keys, repairable, superseded


def latest_parameter_matrix_index_records():
    by_task = {}
    counts = {}
    lines = {}
    for line_no, rec in iter_jsonl(EVIDENCE_INDEX) or []:
        filename = str(rec.get("filename") or "")
        evidence_type = str(rec.get("evidence_type") or "")
        fee_evidence = (
            evidence_type == "freqtrade_fee_sensitivity"
            or "freqtrade_fee_sensitivity" in filename
        )
        if rec.get("node_id") != "local-02" and not fee_evidence:
            continue
        if (
            evidence_type not in {"freqtrade_parameter_matrix", "freqtrade_fee_sensitivity"}
            and not filename.startswith("freqtrade_parameter_matrix")
            and "freqtrade_fee_sensitivity" not in filename
        ):
            continue
        task_id = rec.get("task_id") or ""
        if not task_id:
            continue
        counts[task_id] = counts.get(task_id, 0) + 1
        lines.setdefault(task_id, []).append(line_no)
        if task_id not in by_task or str(rec.get("timestamp") or "") >= str(by_task[task_id].get("timestamp") or ""):
            rec = dict(rec)
            rec["_evidence_index_line"] = line_no
            by_task[task_id] = rec
    return by_task, counts, lines


def safe_number(value):
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def derive_cost_failure_reason(structured, pnl, fee_estimate):
    existing = str(structured.get("cost_failure_reason") or "")
    if existing or pnl is None or pnl >= 0:
        return existing
    if (
        fee_estimate is not None
        and pnl + fee_estimate > 0
    ):
        return "fee_wall_dominant"
    stats = structured.get("exit_reason_stdout_tag_stats") or {}
    losses = []
    for reason, item in stats.items():
        try:
            profit_abs = float((item or {}).get("profit_abs"))
        except (TypeError, ValueError):
            continue
        if profit_abs < 0:
            losses.append((profit_abs, str(reason).lower()))
    if not losses:
        return "negative_without_exit_pnl_attribution"
    _, reason = min(losses)
    if "stop_loss" in reason or "stoploss" in reason:
        return "stop_loss_dominant"
    if "force_exit" in reason:
        return "force_exit_loss_dominant"
    if "roi" in reason:
        return "roi_loss_dominant"
    if any(token in reason for token in ("signal", "sell", "rsi", "ema")):
        return "exit_signal_loss_dominant"
    return "unclassified_exit_loss_dominant"


def timerange_days(value):
    try:
        start, end = str(value or "").split("-", 1)
        a = datetime.strptime(start, "%Y%m%d")
        b = datetime.strptime(end, "%Y%m%d")
        return max(1, (b - a).days)
    except Exception:
        return None


def temporal_robustness_summary(entries):
    latest = {}
    for entry in entries:
        if (
            entry.get("research_axis")
            != "strategy_family_temporal_robustness_v1"
        ):
            continue
        parent = str(entry.get("parent_fingerprint") or "")
        fold = str(
            entry.get("temporal_fold_id")
            or entry.get("radar_window_id")
            or ""
        )
        variant = str(entry.get("parameter_set_id") or "")
        if not parent or not fold:
            continue
        key = (parent, fold, variant)
        previous = latest.get(key)
        if previous is None or int(
            entry.get("evidence_index_line") or 0
        ) >= int(previous.get("evidence_index_line") or 0):
            latest[key] = entry
    rows = sorted(
        latest.values(),
        key=lambda row: str(row.get("temporal_fold_id") or ""),
    )
    passes = sum(
        row.get("verdict") == "TEMPORAL_WINDOW_PASS" for row in rows
    )
    insufficient = sum(
        row.get("verdict") == "TEMPORAL_INSUFFICIENT_EVIDENCE"
        for row in rows
    )
    total_trades = sum(int(row.get("total_trades") or 0) for row in rows)
    total_net = round(
        sum(float(row.get("net_pnl") or 0) for row in rows), 8
    )
    total_stressed = round(
        sum(
            float(
                row.get("net_after_fee_slippage_stress")
                if row.get("net_after_fee_slippage_stress") is not None
                else row.get("net_pnl")
                or 0
            )
            for row in rows
        ),
        8,
    )
    gross_profit = 0.0
    gross_loss = 0.0
    for row in rows:
        net = safe_number(row.get("net_pnl"))
        pf = safe_number(row.get("profit_factor"))
        if net is None or pf is None or pf <= 0 or abs(pf - 1.0) < 1e-9:
            continue
        loss = net / (pf - 1.0)
        gross = pf * loss
        if loss > 0 and gross >= 0:
            gross_loss += loss
            gross_profit += gross
    aggregate_pf = (
        round(gross_profit / gross_loss, 8)
        if gross_loss > 0
        else None
    )
    positive_nets = [
        float(row.get("net_pnl") or 0)
        for row in rows
        if float(row.get("net_pnl") or 0) > 0
    ]
    concentration = (
        round(max(positive_nets) / sum(positive_nets), 8)
        if positive_nets and sum(positive_nets) > 0
        else None
    )
    complete = len(rows) >= 4
    historical_robust = bool(
        complete
        and insufficient == 0
        and passes >= 3
        and total_trades >= 50
        and aggregate_pf is not None
        and aggregate_pf > 1.05
        and total_stressed > 0
        and concentration is not None
        and concentration <= 0.60
    )
    classification = (
        "HISTORICAL_ROBUST_DIAGNOSTIC_ONLY"
        if historical_robust
        else "INSUFFICIENT_EVIDENCE"
        if complete and insufficient
        else "REGIME_CONCENTRATED_OR_UNSTABLE"
        if complete
        else "IN_PROGRESS"
    )
    return {
        "event": "bnb_temporal_robustness_state",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR,
        "expected_folds": 4,
        "completed_folds": len(rows),
        "pass_folds": passes,
        "insufficient_folds": insufficient,
        "total_trades": total_trades,
        "aggregate_net_pnl": total_net,
        "aggregate_net_after_fee_slippage_stress": total_stressed,
        "aggregate_profit_factor": aggregate_pf,
        "positive_profit_concentration": concentration,
        "classification": classification,
        "historical_robust": historical_robust,
        "validation_semantics": (
            "HISTORICAL_TEMPORAL_DIAGNOSTIC_NOT_OOS"
        ),
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "folds": [
            {
                "fold_id": row.get("temporal_fold_id")
                or row.get("radar_window_id"),
                "timerange": row.get("timerange"),
                "trades": row.get("total_trades"),
                "net_pnl": row.get("net_pnl"),
                "profit_factor": row.get("profit_factor"),
                "net_after_fee_slippage_stress": row.get(
                    "net_after_fee_slippage_stress"
                ),
                "verdict": row.get("verdict"),
                "evidence_ref": row.get("evidence_ref"),
            }
            for row in rows
        ],
    }


def variant_status(task_id):
    if "103022" in task_id:
        return "DUPLICATE_BASELINE_EQUIVALENT"
    if "040021" in task_id:
        return "DUPLICATE_BASELINE_EQUIVALENT_CANONICAL"
    if "034500" in task_id:
        return "DUPLICATE_EXECUTION"
    return "UNCLASSIFIED_MATRIX_EVIDENCE"


def verdict_from_result(structured):
    pnl = safe_number(structured.get("profit_total_abs"))
    trades = int(structured.get("total_trades") or 0)
    profit_factor = safe_number(structured.get("profit_factor")) or 0.0
    if pnl is not None and pnl > 0 and profit_factor > 1.05 and trades >= 30:
        return "POSITIVE", pnl
    if pnl is not None and pnl > -1 and profit_factor >= 0.95 and trades >= 20:
        return "NEAR_POSITIVE", pnl
    return "NEGATIVE", pnl


def extract_entries(record, duplicate_count, duplicate_lines):
    stored = record.get("stored_as")
    path = INBOX / stored if stored else None
    if not path or not path.exists():
        return [], {"task_id": record.get("task_id"), "error": "stored_file_missing", "stored_as": stored}
    try:
        doc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:
        return [], {"task_id": record.get("task_id"), "error": "stored_file_parse_error", "detail": str(exc), "stored_as": stored}

    task_id = doc.get("task_id") or record.get("task_id")
    document_research_axis = (
        doc.get("research_axis")
        or (doc.get("params") or {}).get("research_axis")
        or ""
    )
    parameter_effectiveness = (
        doc.get("parameter_effectiveness")
        if isinstance(doc.get("parameter_effectiveness"), dict)
        else {}
    )
    entry_effectiveness = (
        doc.get("entry_effectiveness")
        if isinstance(doc.get("entry_effectiveness"), dict)
        else {}
    )
    regime_effectiveness = (
        dict(doc.get("regime_effectiveness"))
        if isinstance(doc.get("regime_effectiveness"), dict)
        else {}
    )
    fee_aware_effectiveness = (
        dict(doc.get("fee_aware_effectiveness"))
        if document_research_axis == "entry_regime_fee_aware_v1"
        and isinstance(doc.get("fee_aware_effectiveness"), dict)
        else {}
    )
    radar_effectiveness = (
        dict(doc.get("radar_effectiveness"))
        if isinstance(doc.get("radar_effectiveness"), dict)
        else {}
    )
    radar_rows = {
        str(row.get("parameter_set_id") or ""): row
        for row in radar_effectiveness.get("rows") or []
        if isinstance(row, dict)
    }
    matrix_results = doc.get("matrix_results") or []
    if not matrix_results and (
        doc.get("task_type") == "freqtrade_fee_sensitivity"
        or doc.get("capability") in {
            "freqtrade_fee_sensitivity_v1123_27",
            "freqtrade_fee_sensitivity_v1123_28",
        }
    ):
        document_research_axis = (
            document_research_axis or "fee_sensitivity_maker_vs_taker_v1"
        )
        matrix_results = []
        invariant = doc.get("invariant") if isinstance(doc.get("invariant"), dict) else {}
        for sample in doc.get("samples") or []:
            if not isinstance(sample, dict):
                continue
            parameter_set_id = sample.get("sample_id") or sample.get("label")
            parameter_set = {
                "parameter_set_id": parameter_set_id,
                "fee": sample.get("fee"),
                "single_variable": "fee",
                "label": sample.get("label"),
            }
            matrix_results.append({
                "parameter_set_id": parameter_set_id,
                "pair": invariant.get("pair") or doc.get("pair") or PAIR,
                "timeframe": invariant.get("timeframe") or doc.get("timeframe"),
                "strategy": invariant.get("strategy") or doc.get("strategy"),
                "parameter_set": parameter_set,
                "structured_backtest_result": sample.get("structured_backtest_result") or {},
                "status_ok": sample.get("status_ok"),
                "result_status": "success" if sample.get("status_ok") else "failed",
                "failure_reason": sample.get("failure_reason"),
                "parse_error": sample.get("parse_error"),
                "backtest_results_dir": sample.get("backtest_results_dir"),
                "backtest_result_file": sample.get("backtest_result_file"),
                "fee_argument_injected": sample.get("fee_argument_injected"),
                "export_ok": sample.get("export_ok"),
                "baseline_trade_count_match": sample.get("baseline_trade_count_match"),
            })
    if doc.get("research_axis") == "entry_regime_adx_mtf_v1":
        failed_variants = [
            result.get("parameter_set_id")
            for result in matrix_results
            if not (result.get("structured_backtest_result") or {})
        ]
        control_valid = any(
            result.get("parameter_set_id") == "15m_control_buy_rsi_65"
            and bool(result.get("structured_backtest_result"))
            for result in matrix_results
        )
        regime_effectiveness["control_valid"] = control_valid
        regime_effectiveness["all_variants_valid"] = not failed_variants
        regime_effectiveness["failed_variants"] = failed_variants
        if failed_variants:
            regime_effectiveness["regime_filter_effective"] = False
            regime_effectiveness["classification"] = (
                "REGIME_FILTER_INCONCLUSIVE_CONTROL_FAILED"
                if not control_valid
                else "REGIME_FILTER_INCONCLUSIVE_VARIANT_FAILED"
            )
    entries = []
    variant_diagnostics = []
    for result in matrix_results:
        structured = result.get("structured_backtest_result") or {}
        if not structured:
            variant_diagnostics.append({
                "task_id": task_id,
                "parameter_set_id": result.get("parameter_set_id"),
                "status": "upstream_variant_failed_skip_eq",
                "result_status": result.get("result_status"),
                "failure_reason": result.get("failure_reason"),
                "parse_error": result.get("parse_error"),
                "parser_stage": result.get("parser_stage"),
                "backtest_results_dir": result.get("backtest_results_dir"),
                "available_files": result.get("available_files") or [],
                "retry_policy": "repair_or_retry_variant_without_creating_empty_EQ",
            })
            continue
        if structured.get("pair") != PAIR and result.get("pair") != PAIR and doc.get("pair") != PAIR:
            continue
        parameter_set_id = result.get("parameter_set_id") or (result.get("parameter_set") or {}).get("parameter_set_id") or "unknown"
        key_material = {
            "source_task_id": task_id,
            "content_sha256": record.get("content_sha256"),
            "parameter_set_id": parameter_set_id,
        }
        absorption_key = sha_text(json.dumps(key_material, ensure_ascii=False, sort_keys=True))
        verdict, conservative_net = verdict_from_result(structured)
        research_axis = document_research_axis
        radar_row = radar_rows.get(str(parameter_set_id), {})
        radar_candidate_eligible = bool(radar_row.get("eligible"))
        success_gates = (
            doc.get("success_gates")
            or (doc.get("params") or {}).get("success_gates")
            or {}
        )
        radar_minimum_trades = int(
            success_gates.get("minimum_trades_per_variant") or 20
        )
        radar_trades = int(
            structured.get("total_trades")
            or structured.get("closed_trades")
            or 0
        )
        if research_axis == "strategy_family_radar_discovery_v1":
            verdict = (
                "RADAR_DISCOVERY_ELIGIBLE"
                if radar_candidate_eligible
                else "RADAR_DISCOVERY_REJECT"
            )
        elif research_axis == "strategy_family_radar_sample_expansion_v1":
            verdict = (
                "RADAR_SAMPLE_EXPANSION_ELIGIBLE"
                if radar_candidate_eligible
                else "RADAR_SAMPLE_EXPANSION_REJECT"
            )
        elif research_axis == "strategy_family_radar_full_coverage_v1":
            verdict = (
                "RADAR_FULL_COVERAGE_ELIGIBLE"
                if radar_candidate_eligible
                else "RADAR_FULL_COVERAGE_REJECT"
            )
        elif research_axis == "strategy_family_radar_oos_v1":
            verdict = (
                "RADAR_OOS_INSUFFICIENT_EVIDENCE"
                if radar_trades < radar_minimum_trades
                else "RADAR_OOS_ELIGIBLE"
                if radar_candidate_eligible
                else "RADAR_OOS_REJECT"
            )
        elif research_axis == "strategy_family_temporal_robustness_v1":
            verdict = (
                "TEMPORAL_INSUFFICIENT_EVIDENCE"
                if radar_trades < radar_minimum_trades
                else "TEMPORAL_WINDOW_PASS"
                if radar_candidate_eligible
                else "TEMPORAL_WINDOW_FAIL"
            )
        elif (
            research_axis
            == "strategy_family_radar_temporal_exit_attribution_v1"
        ):
            verdict = (
                "TEMPORAL_EXIT_INSUFFICIENT_EVIDENCE"
                if radar_trades < radar_minimum_trades
                else "TEMPORAL_EXIT_CANDIDATE"
                if radar_candidate_eligible
                else "TEMPORAL_EXIT_REJECT"
            )
        elif (
            research_axis
            == "strategy_family_temporal_regime_selector_v1"
        ):
            verdict = (
                "TEMPORAL_REGIME_SELECTOR_INSUFFICIENT_EVIDENCE"
                if radar_trades < radar_minimum_trades
                else "TEMPORAL_REGIME_SELECTOR_PASS_FOLD_REPLAY_REQUIRED"
                if radar_candidate_eligible
                else "TEMPORAL_REGIME_SELECTOR_REJECT"
            )
        pnl = safe_number(structured.get("profit_total_abs"))
        fee_estimate = safe_number(structured.get("fee_estimate"))
        estimated_gross_before_fee = (
            pnl + fee_estimate
            if pnl is not None and fee_estimate is not None
            else None
        )
        cost_failure_reason = derive_cost_failure_reason(
            structured, pnl, fee_estimate
        )
        fee_to_estimated_gross = (
            fee_estimate / estimated_gross_before_fee
            if fee_estimate is not None
            and estimated_gross_before_fee is not None
            and estimated_gross_before_fee > 0
            else None
        )
        parameter_set = result.get("parameter_set") or {}
        consumption_proof = (
            result.get("strategy_parameter_consumption_proof")
            if isinstance(result.get("strategy_parameter_consumption_proof"), dict)
            else {}
        )
        trades = structured.get("total_trades")
        wins = structured.get("wins")
        losses = structured.get("losses")
        winrate = safe_number(structured.get("winrate"))
        duplicate_class = variant_status(task_id)
        range_days = timerange_days(structured.get("timerange") or doc.get("timerange"))
        slippage_assumption = safe_number(parameter_set.get("slippage_assumption"))
        stake_amount = safe_number(parameter_set.get("stake_amount")) or safe_number(doc.get("stake_amount")) or 100.0
        estimated_slippage_cost = None
        if slippage_assumption is not None and isinstance(trades, (int, float)):
            estimated_slippage_cost = round(float(trades) * stake_amount * slippage_assumption * 2.0, 8)
        flags = [duplicate_class]
        if duplicate_count > 1:
            flags.append("DUPLICATE_UPLOAD_SEEN_IN_EVIDENCE_INDEX")
        eq = {
            "event": "execution_quality_snapshot",
            "timestamp": doc.get("created_at")
            or record.get("timestamp")
            or now_iso(),
            "source": SOURCE,
            "absorbed_by": SOURCE,
            "auto_absorbed": True,
            "absorbed_at": now_iso(),
            "matrix_absorption_key": absorption_key,
            "node_id": record.get("node_id"),
            "source_task_id": task_id,
            "evidence_index_line": record.get("_evidence_index_line"),
            "evidence_index_duplicate_lines": duplicate_lines,
            "evidence_ref": f"03_evidence/inbox/{stored}",
            "content_sha256": record.get("content_sha256"),
            "stored_as": stored,
            "strategy": structured.get("strategy") or result.get("strategy") or doc.get("strategy_family"),
            "strategy_family": doc.get("strategy_family"),
            "research_axis": research_axis
            or (
                "entry_quality_buy_signal_v1"
                if entry_effectiveness or "bnb_buy_signal_entry" in str(task_id)
                else "exit_signal_parameter_effectiveness_v1"
                if parameter_effectiveness
                or "bnb_exit_signal_para" in str(task_id)
                or "exit-signal-effectiveness" in str(task_id)
                else "fee_efficiency_frequency_roi_duration_v1"
                if "bnb_fee_efficiency" in str(task_id)
                else "signal_exit_threshold_roi_stoploss_v1"
            ),
            "task_family": doc.get("task_family")
            or (doc.get("params") or {}).get("task_family")
            or (
                "bnb_fee_sensitivity_v1"
                if research_axis == "fee_sensitivity_maker_vs_taker_v1"
                or doc.get("task_type") == "freqtrade_fee_sensitivity"
                else
                "bnb_buy_signal_entry_quality_v1"
                if entry_effectiveness or "bnb_buy_signal_entry" in str(task_id)
                else "bnb_exit_signal_parameter_effectiveness_v1"
                if parameter_effectiveness
                or "bnb_exit_signal_para" in str(task_id)
                or "exit-signal-effectiveness" in str(task_id)
                else "bnb_fee_efficiency_research_matrix_v1"
                if "bnb_fee_efficiency" in str(task_id)
                else "bnb_signal_exit_research_matrix_v1"
            ),
            "success_gates": doc.get("success_gates")
            or (doc.get("params") or {}).get("success_gates")
            or {},
            "evidence_gate": doc.get("evidence_gate")
            or (doc.get("params") or {}).get("evidence_gate")
            or {},
            "parameter_effectiveness": parameter_effectiveness,
            "parameter_effective": parameter_effectiveness.get(
                "parameter_effective"
            ),
            "exit_signal_variance": parameter_effectiveness.get(
                "signal_exit_variance"
            ),
            "signal_exit_by_variant": parameter_effectiveness.get(
                "signal_exit_by_variant"
            )
            or {},
            "entry_effectiveness": entry_effectiveness,
            "entry_parameter_effective": entry_effectiveness.get(
                "entry_parameter_effective"
            ),
            "entry_count_variance": entry_effectiveness.get(
                "entry_count_variance"
            ),
            "entry_count_variance_by_timeframe": entry_effectiveness.get(
                "entry_count_variance_by_timeframe"
            )
            or {},
            "entry_count_by_variant": entry_effectiveness.get(
                "entry_count_by_variant"
            )
            or {},
            "entry_count_by_timeframe": entry_effectiveness.get(
                "entry_count_by_timeframe"
            )
            or {},
            "buy_rsi_by_variant": entry_effectiveness.get("buy_rsi_by_variant")
            or {},
            "entry_count": structured.get("entry_count"),
            "enter_tag_counts": structured.get("enter_tag_counts") or {},
            "regime_effectiveness": regime_effectiveness,
            "regime_filter_effective": regime_effectiveness.get(
                "regime_filter_effective"
            ),
            "fee_aware_effectiveness": fee_aware_effectiveness,
            "fee_aware_target_met": fee_aware_effectiveness.get("target_met"),
            "radar_effectiveness": radar_effectiveness,
            "radar_stage": doc.get("radar_stage"),
            "radar_window_id": doc.get("radar_window_id"),
            "radar_candidate_eligible": radar_candidate_eligible,
            "parent_fingerprint": (
                doc.get("parent_fingerprint")
                or (
                    doc.get("evidence_gate")
                    or (doc.get("params") or {}).get("evidence_gate")
                    or {}
                ).get("parent_fingerprint")
            ),
            "temporal_fold_id": (
                doc.get("temporal_fold_id")
                or (
                    doc.get("evidence_gate")
                    or (doc.get("params") or {}).get("evidence_gate")
                    or {}
                ).get("temporal_fold_id")
            ),
            "validation_semantics": (
                doc.get("validation_semantics")
                or (
                    doc.get("evidence_gate")
                    or (doc.get("params") or {}).get("evidence_gate")
                    or {}
                ).get("validation_semantics")
            ),
            "radar_cost_adjusted_net": safe_number(
                radar_row.get("cost_adjusted_net")
            ),
            "strategy_family_label": parameter_set.get("strategy_family")
            or result.get("strategy_family_label"),
            "entry_filter_mode": result.get("entry_filter_mode")
            or parameter_set.get("entry_signal_mode"),
            "exit_signal_mode": parameter_set.get("exit_signal_mode")
            or result.get("exit_signal_mode"),
            "adx_threshold": result.get("adx_threshold"),
            "informative_timeframes": result.get("informative_timeframes")
            or [],
            "regime_consensus": result.get("regime_consensus"),
            "data_prepare": result.get("data_prepare") or {},
            "strategy_parameter_consumption_proof": consumption_proof,
            "pair": PAIR,
            "timeframe": structured.get("timeframe") or result.get("timeframe") or doc.get("timeframe"),
            "timerange": structured.get("timerange") or doc.get("timerange"),
            "variant": parameter_set_id,
            "parameter_set_id": parameter_set_id,
            "parameter_set": parameter_set,
            "closed_trades": trades,
            "total_trades": trades,
            "wins": wins,
            "losses": losses,
            "winrate": winrate,
            "winrate_pct": winrate,
            "pnl": pnl,
            "net_pnl": pnl,
            "profit_total_abs": pnl,
            "profit_total_pct": safe_number(structured.get("profit_total_pct")),
            "conservative_net_after_fee": conservative_net,
            "estimated_gross_before_fee": estimated_gross_before_fee,
            "fee_to_estimated_gross_ratio": fee_to_estimated_gross,
            "pnl_semantics_version": PNL_SEMANTICS_VERSION,
            "pnl_semantics_note": "Freqtrade profit_total_abs already includes trading fees; fee_estimate is diagnostic and must not be subtracted again.",
            "fee_estimate": fee_estimate,
            "fee_ratio": safe_number(structured.get("fee_ratio")),
            "fee_to_profit_ratio": safe_number(structured.get("fee_to_profit_ratio")),
            "profit_factor": safe_number(structured.get("profit_factor")),
            "max_drawdown": safe_number(structured.get("max_drawdown")),
            "avg_duration": safe_number(structured.get("avg_duration") or structured.get("average_duration")),
            "timerange_days": range_days,
            "trade_frequency_per_day": (
                round(float(trades) / range_days, 8)
                if isinstance(trades, (int, float)) and range_days
                else None
            ),
            "slippage_assumption": slippage_assumption,
            "slippage_model": "stress_estimate_not_exchange_execution",
            "estimated_slippage_cost": estimated_slippage_cost,
            "net_after_fee_slippage_stress": (
                round(conservative_net - estimated_slippage_cost, 8)
                if conservative_net is not None and estimated_slippage_cost is not None
                else None
            ),
            "liquidation_risk_status": "UNAVAILABLE_REQUIRES_POSITION_LEVEL_LEVERAGE_ENTRY_MARK",
            "exit_reason_counts": structured.get("exit_reason_counts") or {},
            "exit_reason_stdout_tag_stats": (
                structured.get("exit_reason_stdout_tag_stats") or {}
            ),
            "exit_reason_unknown_ratio": safe_number(structured.get("exit_reason_unknown_ratio")),
            "result_file": structured.get("result_file") or structured.get("backtest_result_file"),
            "parser_version": structured.get("parser_version"),
            "cost_failure_reason": cost_failure_reason,
            "verdict": verdict,
            "candidate_gate": (
                "OOS_REQUIRED"
                if verdict in {
                    "RADAR_DISCOVERY_ELIGIBLE",
                    "RADAR_SAMPLE_EXPANSION_ELIGIBLE",
                    "RADAR_FULL_COVERAGE_ELIGIBLE",
                }
                else "WALK_FORWARD_REQUIRED"
                if verdict == "RADAR_OOS_ELIGIBLE"
                else "INSUFFICIENT_INDEPENDENT_OOS"
                if verdict == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
                else "HISTORICAL_DIAGNOSTIC_ONLY"
                if verdict.startswith("TEMPORAL_")
                else "REJECTED"
            ),
            "positive": verdict == "POSITIVE",
            "near_positive": (
                verdict.startswith("NEAR_POSITIVE")
            ),
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
            "duplicate_class": duplicate_class,
            "duplicate_flags": flags,
            "market_type": "futures",
            "exchange": "binanceusdm",
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
        }
        entries.append(eq)
    return entries, (
        {
            "warning_only": True,
            "task_id": task_id,
            "variant_diagnostics": variant_diagnostics,
        }
        if variant_diagnostics
        else None
    )


def structured_record(entry):
    if entry.get("verdict") in {
        "RADAR_DISCOVERY_ELIGIBLE",
        "RADAR_SAMPLE_EXPANSION_ELIGIBLE",
        "RADAR_FULL_COVERAGE_ELIGIBLE",
    }:
        promotion_decision = "oos_validation_required"
    elif entry.get("verdict") == "RADAR_OOS_ELIGIBLE":
        promotion_decision = "walk_forward_required"
    elif entry.get("verdict") == "RADAR_OOS_INSUFFICIENT_EVIDENCE":
        promotion_decision = "accumulate_independent_oos"
    elif str(entry.get("verdict") or "").startswith("TEMPORAL_"):
        promotion_decision = "historical_robustness_diagnostic"
    elif str(entry.get("verdict") or "").startswith("RADAR_"):
        promotion_decision = "cold_archive"
    else:
        promotion_decision = (
            "near_positive"
            if entry.get("near_positive")
            else "promote_candidate"
            if entry.get("positive")
            else "demote_candidate"
        )
    return {
        **entry,
        "event": "structured_backtest_result",
        "source": SOURCE,
        "absorbed_by": SOURCE,
        "structured_result_version": "bnb_parameter_matrix_v2",
        "result_status": "success",
        "promotion_decision": promotion_decision,
    }


def temporal_failure_cluster_summary(all_entries):
    """Collapse the latest static-exit diagnosis into one scheduler memory."""
    groups = {}
    axis = "strategy_family_radar_temporal_exit_attribution_v1"
    for entry in all_entries:
        if entry.get("research_axis") != axis:
            continue
        task_id = str(entry.get("source_task_id") or "")
        variant = str(
            entry.get("parameter_set_id") or entry.get("variant") or ""
        )
        if not task_id or not variant:
            continue
        current = groups.setdefault(task_id, {}).get(variant)
        if current is None or int(
            entry.get("evidence_index_line") or 0
        ) >= int(current.get("evidence_index_line") or 0):
            groups[task_id][variant] = entry
    if not groups:
        return {}
    task_id, rows_by_variant = max(
        groups.items(),
        key=lambda item: max(
            int(row.get("evidence_index_line") or 0)
            for row in item[1].values()
        ),
    )
    rows = list(rows_by_variant.values())
    cluster_counts = {}
    variants = {}
    for row in rows:
        cluster = str(row.get("cost_failure_reason") or "unknown")
        cluster_counts[cluster] = cluster_counts.get(cluster, 0) + 1
        variant = str(
            row.get("parameter_set_id") or row.get("variant") or "unknown"
        )
        variants[variant] = {
            "exit_signal_mode": row.get("exit_signal_mode"),
            "net_pnl": row.get("net_pnl"),
            "profit_factor": row.get("profit_factor"),
            "total_trades": row.get("total_trades"),
            "cost_failure_reason": cluster,
            "exit_reason_counts": row.get("exit_reason_counts") or {},
            "verdict": row.get("verdict"),
        }
    complete = len(rows) >= 4
    all_rejected = complete and all(
        safe_number(row.get("net_pnl")) is not None
        and safe_number(row.get("net_pnl")) <= 0
        for row in rows
    )
    required_clusters = {
        "stop_loss_dominant",
        "exit_signal_loss_dominant",
    }
    return {
        "state": (
            "STATIC_EXIT_FAMILY_4_OF_4_REJECTED"
            if all_rejected and required_clusters.issubset(cluster_counts)
            else "STATIC_EXIT_ATTRIBUTION_INCOMPLETE"
        ),
        "source_task_id": task_id,
        "research_axis": axis,
        "timerange": next(
            (
                str(row.get("timerange") or "")
                for row in rows
                if row.get("timerange")
            ),
            "",
        ),
        "variant_count": len(rows),
        "expected_variants": 4,
        "all_rejected": all_rejected,
        "loss_cluster_counts": cluster_counts,
        "variants": variants,
        "regime_state": "REGIME_CONCENTRATED_OR_UNSTABLE",
        "wide_hold_near_positive_gap": {
            "historical_best_path": "wide_hold",
            "status": "HISTORICAL_DIAGNOSTIC_ONLY",
            "requires_new_regime_hypothesis": True,
        },
        "next_required_evidence": "TEMPORAL_REGIME_SELECTOR",
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
    }


def update_scheduler(summary):
    try:
        scheduler = json.loads(SCHEDULER.read_text(encoding="utf-8"))
    except Exception:
        scheduler = {}
    bnb = scheduler.get("bnb_complete_status") if isinstance(scheduler.get("bnb_complete_status"), dict) else {}
    previous_bnb_fingerprint = bnb_scheduler_fingerprint(bnb)
    radar = summary.get("radar_effectiveness") or {}
    radar_candidates = int(summary.get("radar_candidate_count") or 0)
    current_stage_candidates = int(radar.get("candidate_count") or 0)
    oos_insufficient = int(summary.get("oos_insufficient_count") or 0)
    temporal = summary.get("temporal_robustness") or {}
    temporal_failure_cluster = (
        summary.get("temporal_failure_cluster") or {}
    )
    radar_stage = str(radar.get("stage") or "")
    next_experiment = None
    if (
        temporal.get("classification")
        == "REGIME_CONCENTRATED_OR_UNSTABLE"
        and radar_stage == "temporal_exit_attribution"
        and current_stage_candidates == 0
    ):
        next_experiment = {
            "state": "READY",
            "type": "temporal_regime_selector",
            "research_axis": "strategy_family_temporal_regime_selector_v1",
            "reason": (
                "static exit families all failed with both stop-loss and "
                "exit-signal loss clusters; test a bounded stronger-ADX "
                "no-trade selector before any new exit family"
            ),
            "source_stage": radar_stage,
            "source_window_id": radar.get("window_id"),
            "variants": [
                "failed_slice_regime_adx20",
                "failed_slice_regime_adx25",
                "failed_slice_regime_adx30",
            ],
            "pass_fold_replay_required": True,
            "historical_diagnostic_only": True,
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        }
    elif radar_stage == "temporal_regime_selector":
        next_experiment = {
            "state": (
                "PASS_FOLD_REPLAY_READY"
                if current_stage_candidates
                else "PARENT_COLD_ARCHIVE_READY"
            ),
            "type": "temporal_regime_selector",
            "research_axis": "strategy_family_temporal_regime_selector_v1",
            "source_window_id": radar.get("window_id"),
            "candidate_count": current_stage_candidates,
            "pass_fold_replay_required": bool(current_stage_candidates),
            "historical_diagnostic_only": True,
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
        }
    bnb.update({
        "parameter_matrix_state": (
            (
                "TEMPORAL_REGIME_SELECTOR_PASS_FOLD_REPLAY_REQUIRED"
                if current_stage_candidates
                else "TEMPORAL_REGIME_SELECTOR_REJECTED"
            )
            if radar_stage == "temporal_regime_selector"
            else "TEMPORAL_EXIT_ATTRIBUTION_ALL_REJECTED"
            if radar_stage == "temporal_exit_attribution"
            and current_stage_candidates == 0
            else
            "TEMPORAL_ROBUSTNESS_"
            + str(temporal.get("classification") or "IN_PROGRESS")
            if temporal.get("completed_folds")
            else
            "RADAR_OOS_INSUFFICIENT_EVIDENCE"
            if oos_insufficient
            else
            "RADAR_OOS_REQUIRED"
            if radar_candidates
            and radar.get("stage") in {
                "discovery",
                "sample_expansion",
                "full_coverage_recheck",
            }
            else "RADAR_WALK_FORWARD_REQUIRED"
            if radar_candidates and radar.get("stage") == "oos_validation"
            else "RADAR_NO_ELIGIBLE_PARENT"
            if radar.get("probe_present")
            else "PARAM_MATRIX_PARTIAL_NEGATIVE"
        ),
        "parameter_matrix_absorbed_by": SOURCE,
        "parameter_matrix_absorbed_at": summary["timestamp"],
        "parameter_matrix_absorbed_results": summary["new_entries"],
        "parameter_matrix_seen_results": summary["seen_results"],
        "parameter_matrix_negative_results": summary["negative_results"],
        "parameter_matrix_duplicate_summary": summary["duplicate_summary"],
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "strategy_family_radar": radar,
        "temporal_robustness": temporal,
        "temporal_failure_cluster": temporal_failure_cluster,
        "next_experiment": next_experiment,
        "next_direction": (
            "Replay the only cost-adjusted selector candidate on the prior pass folds; never promote from this failed slice."
            if radar_stage == "temporal_regime_selector"
            and current_stage_candidates
            else "The bounded ADX selector also failed; cold-archive this parent and require a genuinely new family hypothesis."
            if radar_stage == "temporal_regime_selector"
            else "Run one frozen-parent ADX20/25/30 no-trade selector on the combined failed folds; do not add another static exit family."
            if radar_stage == "temporal_exit_attribution"
            and radar_candidates == 0
            else
            "Complete frozen-parent temporal diagnostics; these folds cannot open verified/forward gates."
            if temporal.get("completed_folds")
            and temporal.get("completed_folds") < temporal.get(
                "expected_folds", 4
            )
            else "Historical parent is time-unstable or concentrated; keep it out of forward/live and require a new hypothesis."
            if temporal.get("classification")
            == "REGIME_CONCENTRATED_OR_UNSTABLE"
            else "Historical parent is robust across diagnostics, but still requires genuinely unseen forward evidence."
            if temporal.get("classification")
            == "HISTORICAL_ROBUST_DIAGNOSTIC_ONLY"
            else
            "Independent OOS is below its declared minimum; accumulate future evidence and run historical diagnostics without treating either as promotion proof."
            if oos_insufficient
            else
            "Validate discovery-eligible family on the disjoint OOS window."
            if radar_candidates
            and radar.get("stage") in {
                "discovery",
                "sample_expansion",
                "full_coverage_recheck",
            }
            else "Require walk-forward and native lookahead/recursive gates; do not open forward/live."
            if radar_candidates and radar.get("stage") == "oos_validation"
            else "No radar parent passed; archive this bounded window and wait for a new hypothesis/window."
            if radar.get("probe_present")
            else "No forward/live_small candidate. Use negative parameter matrix as evidence; next work is parser/risk/schema engineering, not repeated blind retest."
        ),
    })
    next_bnb_fingerprint = bnb_scheduler_fingerprint(bnb)
    semantic_changed = next_bnb_fingerprint != previous_bnb_fingerprint
    if not summary["new_entries"] and not semantic_changed:
        return False
    scheduler["bnb_complete_status"] = bnb
    actions = scheduler.get("auto_actions_taken")
    if not isinstance(actions, list):
        actions = []
    actions = [
        item for item in actions
        if not (
            str(item).startswith(
                "Evidence-index BNB parameter matrix absorbed: 0 new"
            )
        )
    ]
    if summary["new_entries"]:
        action = (
            "Evidence-index BNB parameter matrix absorbed: "
            f"{summary['new_entries']} new / {summary['seen_results']} seen; "
            "verified_positive=0"
        )
        if action not in actions:
            actions.append(action)
    if next_experiment and next_experiment.get("state") == "READY":
        next_action = (
            "NEXT_EXPERIMENT_READY: temporal_regime_selector "
            "ADX20/25/30 on failed temporal slice"
        )
        if next_action not in actions:
            actions.append(next_action)
    scheduler["auto_actions_taken"] = actions[-25:]
    scheduler["latest_parameter_matrix_absorption"] = {
        "timestamp": summary["timestamp"],
        "new_entries": summary["new_entries"],
        "seen_results": summary["seen_results"],
        "verified_positive": 0,
    }
    scheduler["timestamp"] = summary["timestamp"]
    scheduler["parameter_matrix_semantic_fingerprint"] = next_bnb_fingerprint
    scheduler["ranking_refresh_needed"] = True
    scheduler["ranking_refresh_reason"] = (
        "bnb_parameter_matrix_eq_absorbed"
        if summary["new_entries"]
        else "bnb_parameter_matrix_semantic_change"
    )
    write_json_atomic(SCHEDULER, scheduler)
    return True


def scheduler_needs_semantic_update(summary):
    try:
        scheduler = json.loads(SCHEDULER.read_text(encoding="utf-8"))
    except Exception:
        scheduler = {}
    bnb = scheduler.get("bnb_complete_status")
    if not isinstance(bnb, dict):
        return True
    if (
        summary.get("oos_insufficient_count")
        and bnb.get("parameter_matrix_state")
        != "RADAR_OOS_INSUFFICIENT_EVIDENCE"
    ):
        return True
    temporal = summary.get("temporal_robustness") or {}
    if temporal.get("completed_folds") and semantic_value(
        bnb.get("temporal_robustness") or {}
    ) != semantic_value(temporal):
        return True
    radar = summary.get("radar_effectiveness") or {}
    if (
        temporal.get("classification")
        == "REGIME_CONCENTRATED_OR_UNSTABLE"
        and radar.get("stage") == "temporal_exit_attribution"
        and (bnb.get("next_experiment") or {}).get("type")
        != "temporal_regime_selector"
    ):
        return True
    if (
        (summary.get("temporal_failure_cluster") or {}).get("state")
        == "STATIC_EXIT_FAMILY_4_OF_4_REJECTED"
        and (bnb.get("temporal_failure_cluster") or {}).get("state")
        != "STATIC_EXIT_FAMILY_4_OF_4_REJECTED"
    ):
        return True
    if (
        radar.get("stage") == "temporal_regime_selector"
        and (bnb.get("next_experiment") or {}).get("state")
        not in {"PASS_FOLD_REPLAY_READY", "PARENT_COLD_ARCHIVE_READY"}
    ):
        return True
    return False


def annotate_ranking(summary):
    payload = {
        "status": "PARAM_MATRIX_PARTIAL_NEGATIVE",
        "absorbed_at": summary["timestamp"],
        "new_entries": summary["new_entries"],
        "seen_results": summary["seen_results"],
        "negative_results": summary["negative_results"],
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "source": SOURCE,
    }
    updated = []
    for path in RANKING_PATHS:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["bnb_parameter_matrix_absorption"] = payload
            data["verified_positive"] = 0
            data["forward_candidate"] = 0
            data["live_small_readiness"] = "NOT_READY"
            write_json_atomic(path, data)
            updated.append(str(path))
        except Exception:
            continue
    return updated


def ranking_needs_metadata(summary):
    for path in RANKING_PATHS:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        current = data.get("bnb_parameter_matrix_absorption")
        if not isinstance(current, dict):
            return True
        if current.get("source") != SOURCE:
            return True
        if current.get("seen_results") != summary.get("seen_results"):
            return True
        if current.get("verified_positive") != 0 or current.get("forward_candidate") != 0:
            return True
    return False


def run_post_gate_guard():
    if not POST_GATE_GUARD.exists():
        return {"ok": False, "reason": "guard_missing"}
    proc = subprocess.run(
        [sys.executable, str(POST_GATE_GUARD)],
        universal_newlines=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout_tail": proc.stdout[-1200:],
        "stderr_tail": proc.stderr[-1200:],
    }


def main():
    timestamp = now_iso()
    existing, repairable, superseded = existing_absorption_keys()
    existing_structured, structured_repairable, structured_superseded = existing_structured_keys()
    latest, counts, lines = latest_parameter_matrix_index_records()
    all_entries = []
    errors = []
    diagnostic_skips = []
    duplicate_summary = {}
    for task_id, record in sorted(latest.items()):
        entries, error = extract_entries(record, counts.get(task_id, 0), lines.get(task_id, []))
        if error:
            if error.get("warning_only"):
                diagnostic_skips.extend(error.get("variant_diagnostics") or [])
            else:
                errors.append(error)
                continue
        bnb_entries = [e for e in entries if e.get("pair") == PAIR]
        if not bnb_entries:
            continue
        duplicate_summary[task_id] = {
            "evidence_index_records": counts.get(task_id, 0),
            "latest_line": record.get("_evidence_index_line"),
            "duplicate_class": variant_status(task_id),
            "variants": [e.get("variant") for e in bnb_entries],
        }
        all_entries.extend(bnb_entries)

    new_entries = []
    for entry in all_entries:
        key = entry.get("matrix_absorption_key")
        effectiveness_repair_key = sha_text(
            key + "|parameter_effectiveness_v1"
        )
        regime_truth_repair_key = sha_text(
            key + "|regime_control_truth_v1"
        )
        radar_semantics_repair_key = sha_text(
            key + "|radar_fee_semantics_v1"
        )
        thin_oos_repair_key = sha_text(
            key + "|thin_oos_insufficient_v1"
        )
        temporal_exit_fields_repair_key = sha_text(
            key + "|temporal_exit_fields_v1"
        )
        if key not in existing:
            new_entries.append(entry)
        elif (
            entry.get("verdict")
            == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
            and thin_oos_repair_key not in existing
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = thin_oos_repair_key
            repaired["correction_reason"] = (
                "oos_below_declared_minimum_is_insufficient_not_reject_v1"
            )
            new_entries.append(repaired)
        elif (
            entry.get("research_axis") == "entry_regime_adx_mtf_v1"
            and (entry.get("regime_effectiveness") or {}).get(
                "control_valid"
            )
            is False
            and regime_truth_repair_key not in existing
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = regime_truth_repair_key
            repaired["correction_reason"] = (
                "failed_control_cannot_prove_regime_effectiveness"
            )
            new_entries.append(repaired)
        elif (
            entry.get("research_axis")
            == "strategy_family_radar_temporal_exit_attribution_v1"
            and temporal_exit_fields_repair_key not in existing
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = (
                temporal_exit_fields_repair_key
            )
            repaired["correction_reason"] = (
                "temporal_exit_mode_and_cost_failure_fields_v1"
            )
            new_entries.append(repaired)
        elif (
            entry.get("parameter_effective") is True
            and effectiveness_repair_key not in existing
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = effectiveness_repair_key
            repaired["correction_reason"] = (
                "parameter_effectiveness_metadata_repair_v1"
            )
            new_entries.append(repaired)
        elif (
            str(entry.get("research_axis") or "").startswith(
                "strategy_family_radar_"
            )
            and radar_semantics_repair_key not in existing
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = radar_semantics_repair_key
            repaired["correction_reason"] = (
                "radar_does_not_inherit_fee_aware_axis_target_v1"
            )
            new_entries.append(repaired)
        elif key in repairable and key not in superseded:
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = sha_text(key + "|numeric_repair_v1")
            repaired["correction_reason"] = "safe_number_numeric_parse_repair_v1"
            new_entries.append(repaired)
    for entry in new_entries:
        append_jsonl(EQ, entry)
        if entry.get("verdict") == "RADAR_OOS_ELIGIBLE":
            append_jsonl(LEDGERS / "bnb_parent_registry.jsonl", {
                "event": "bnb_parent_candidate",
                "timestamp": timestamp,
                "asset": PAIR,
                "strategy_family": entry.get("strategy_family_label"),
                "variant": entry.get("variant"),
                "parameter_set": entry.get("parameter_set") or {},
                "source_task_id": entry.get("source_task_id"),
                "evidence_ref": entry.get("evidence_ref"),
                "oos_window_id": entry.get("radar_window_id"),
                "status": "WALK_FORWARD_REQUIRED",
                "eligible_for_positive_ranking": False,
                "verified_positive": 0,
                "forward_candidate": 0,
                "live_small_readiness": "NOT_READY",
                "source": SOURCE,
            })
    structured_new = []
    for entry in all_entries:
        key = entry.get("matrix_absorption_key")
        effectiveness_repair_key = sha_text(
            key + "|parameter_effectiveness_v1"
        )
        regime_truth_repair_key = sha_text(
            key + "|regime_control_truth_v1"
        )
        radar_semantics_repair_key = sha_text(
            key + "|radar_fee_semantics_v1"
        )
        thin_oos_repair_key = sha_text(
            key + "|thin_oos_insufficient_v1"
        )
        if key not in existing_structured:
            structured_new.append(entry)
        elif (
            entry.get("verdict")
            == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
            and thin_oos_repair_key not in existing_structured
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = thin_oos_repair_key
            repaired["correction_reason"] = (
                "oos_below_declared_minimum_is_insufficient_not_reject_v1"
            )
            structured_new.append(repaired)
        elif (
            entry.get("research_axis") == "entry_regime_adx_mtf_v1"
            and (entry.get("regime_effectiveness") or {}).get(
                "control_valid"
            )
            is False
            and regime_truth_repair_key not in existing_structured
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = regime_truth_repair_key
            repaired["correction_reason"] = (
                "failed_control_cannot_prove_regime_effectiveness"
            )
            structured_new.append(repaired)
        elif (
            entry.get("parameter_effective") is True
            and effectiveness_repair_key not in existing_structured
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = effectiveness_repair_key
            repaired["correction_reason"] = (
                "parameter_effectiveness_metadata_repair_v1"
            )
            structured_new.append(repaired)
        elif (
            str(entry.get("research_axis") or "").startswith(
                "strategy_family_radar_"
            )
            and radar_semantics_repair_key not in existing_structured
        ):
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = radar_semantics_repair_key
            repaired["correction_reason"] = (
                "radar_does_not_inherit_fee_aware_axis_target_v1"
            )
            structured_new.append(repaired)
        elif key in structured_repairable and key not in structured_superseded:
            repaired = dict(entry)
            repaired["supersedes_matrix_absorption_key"] = key
            repaired["matrix_absorption_key"] = sha_text(key + "|numeric_repair_v1")
            repaired["correction_reason"] = "safe_number_numeric_parse_repair_v1"
            structured_new.append(repaired)
    for entry in structured_new:
        append_jsonl(STRUCTURED, structured_record(entry))

    negative_results = sum(1 for entry in all_entries if str(entry.get("verdict")) == "NEGATIVE")
    positive_results = sum(1 for entry in all_entries if entry.get("positive"))
    near_positive = sum(1 for entry in all_entries if entry.get("near_positive"))
    effectiveness_entries = [
        entry
        for entry in all_entries
        if entry.get("research_axis") == "exit_signal_parameter_effectiveness_v1"
    ]
    effectiveness = (
        max(
            effectiveness_entries,
            key=lambda entry: int(entry.get("evidence_index_line") or 0),
        ).get("parameter_effectiveness")
        if effectiveness_entries
        else {}
    )
    entry_effectiveness_entries = [
        entry
        for entry in all_entries
        if entry.get("research_axis") == "entry_quality_buy_signal_v1"
    ]
    latest_entry_effectiveness = (
        max(
            entry_effectiveness_entries,
            key=lambda entry: int(entry.get("evidence_index_line") or 0),
        ).get("entry_effectiveness")
        if entry_effectiveness_entries
        else {}
    )
    regime_effectiveness_entries = [
        entry
        for entry in all_entries
        if entry.get("regime_effectiveness")
        or entry.get("research_axis") == "entry_regime_adx_mtf_v1"
    ]
    latest_regime_effectiveness = (
        max(
            regime_effectiveness_entries,
            key=lambda entry: int(entry.get("evidence_index_line") or 0),
        ).get("regime_effectiveness")
        if regime_effectiveness_entries
        else {}
    )
    fee_aware_effectiveness_entries = [
        entry
        for entry in all_entries
        if entry.get("research_axis") == "entry_regime_fee_aware_v1"
    ]
    latest_fee_aware_effectiveness = (
        max(
            fee_aware_effectiveness_entries,
            key=lambda entry: int(entry.get("evidence_index_line") or 0),
        ).get("fee_aware_effectiveness")
        if fee_aware_effectiveness_entries
        else {}
    )
    radar_entries = [
        entry
        for entry in all_entries
        if (
            str(entry.get("research_axis") or "").startswith(
                "strategy_family_radar_"
            )
            or entry.get("research_axis")
            == "strategy_family_temporal_regime_selector_v1"
        )
    ]
    latest_radar_effectiveness = (
        max(
            radar_entries,
            key=lambda entry: int(entry.get("evidence_index_line") or 0),
        ).get("radar_effectiveness")
        if radar_entries
        else {}
    )
    temporal_state = temporal_robustness_summary(all_entries)
    temporal_failure_cluster = temporal_failure_cluster_summary(all_entries)
    summary = {
        "event": "evidence_index_parameter_matrix_absorption",
        "timestamp": timestamp,
        "source": SOURCE,
        "pair": PAIR,
        "seen_results": len(all_entries),
        "new_entries": len(new_entries),
        "structured_new_entries": len(structured_new),
        "skipped_existing": len(all_entries) - len(new_entries),
        "negative_results": negative_results,
        "positive_results": positive_results,
        "near_positive_results": near_positive,
        "parameter_effectiveness": effectiveness,
        "entry_effectiveness": latest_entry_effectiveness,
        "regime_effectiveness": latest_regime_effectiveness,
        "fee_aware_effectiveness": latest_fee_aware_effectiveness,
        "radar_effectiveness": latest_radar_effectiveness,
        "temporal_robustness": temporal_state,
        "temporal_failure_cluster": temporal_failure_cluster,
        "radar_candidate_count": sum(
            1 for entry in radar_entries
            if entry.get("radar_candidate_eligible")
        ),
        "oos_insufficient_count": sum(
            1 for entry in radar_entries
            if entry.get("verdict")
            == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
        ),
        "upstream_variant_diagnostic_skips": diagnostic_skips,
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "duplicate_summary": duplicate_summary,
        "errors": errors,
    }
    write_json_atomic(TEMPORAL_STATE, temporal_state)

    needs_ranking_metadata = ranking_needs_metadata(summary) if all_entries else False
    if new_entries or scheduler_needs_semantic_update(summary):
        update_scheduler(summary)
    if new_entries or needs_ranking_metadata:
        summary["post_gate_guard"] = run_post_gate_guard()
        # post_gate may rewrite ranking documents.  Write BNB matrix metadata
        # after the guard so the report/ranking downstream can see the
        # evidence-index absorption state on the final files.
        summary["ranking_metadata_paths"] = annotate_ranking(summary)
    else:
        summary["ranking_metadata_paths"] = []
        summary["post_gate_guard"] = {"ok": True, "reason": "no_new_entries"}

    report = REPORTS / "evidence_index_parameter_matrix_absorber_latest.json"
    summary["manifest_event"] = append_manifest_event(summary, report)
    write_json_atomic(report, summary)
    if new_entries or errors:
        evidence_path = INBOX / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_cloud-hub-01_evidence_index_parameter_matrix_absorber.json")
        write_json_atomic(evidence_path, summary)
        append_jsonl(SELF_AUDIT, {**summary, "ledger_event": SOURCE, "evidence_path": str(evidence_path), "report_path": str(report)})
    if errors:
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern",
            "pattern_id": "evidence_index_parameter_matrix_absorber_error",
            "timestamp": timestamp,
            "source": SOURCE,
            "errors": errors,
            "report_path": str(report),
        })
    if new_entries and effectiveness_entries:
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U006_EXIT_SIGNAL_PARAMETER_EFFECTIVENESS",
            "timestamp": timestamp,
            "status": "active",
            "rule": "When sell_rsi varies across >=3 matrix variants, signal_exit must show non-zero variance and every generated strategy must carry parameter consumption proof.",
            "parameter_effectiveness": effectiveness,
            "report_path": str(report),
        })
        if not effectiveness.get("parameter_effective"):
            append_jsonl(FAILURE_PATTERNS, {
                "event": "failure_pattern_observed",
                "pattern_id": "exit_signal_parameter_invariance_after_matrix",
                "timestamp": timestamp,
                "source": SOURCE,
                "root_cause": "critical exit parameter changed but signal_exit remained invariant",
                "parameter_effectiveness": effectiveness,
                "immunity_rule": "escalate to Codex and suppress blind matrix reruns until strategy consumption proof is repaired",
                "report_path": str(report),
            })
    if new_entries and entry_effectiveness_entries:
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U007_ENTRY_SIGNAL_PARAMETER_EFFECTIVENESS",
            "timestamp": timestamp,
            "status": "active",
            "rule": "When buy_rsi varies across >=4 variants per timeframe, entry_count must show non-zero within-timeframe variance and every generated strategy must carry parameter consumption proof.",
            "entry_effectiveness": latest_entry_effectiveness,
            "report_path": str(report),
        })
        if not latest_entry_effectiveness.get("entry_parameter_effective"):
            append_jsonl(FAILURE_PATTERNS, {
                "event": "failure_pattern_observed",
                "pattern_id": "entry_signal_parameter_invariance_after_matrix",
                "timestamp": timestamp,
                "source": SOURCE,
                "root_cause": "critical entry parameter changed but entry_count remained invariant",
                "entry_effectiveness": latest_entry_effectiveness,
                "immunity_rule": "suppress blind entry-matrix reruns until strategy consumption proof is repaired",
                "report_path": str(report),
            })
    if new_entries and regime_effectiveness_entries:
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U008_REGIME_ADX_MTF_EFFECTIVENESS",
            "timestamp": timestamp,
            "status": "active",
            "rule": "A regime/ADX affected-slice must reproduce its control, prove data readiness and strategy consumption, then change executed entry counts before profit claims are considered.",
            "regime_effectiveness": latest_regime_effectiveness,
            "report_path": str(report),
        })
        if not latest_regime_effectiveness.get("regime_filter_effective"):
            append_jsonl(FAILURE_PATTERNS, {
                "event": "failure_pattern_observed",
                "pattern_id": "regime_filter_invariance_after_matrix",
                "timestamp": timestamp,
                "source": SOURCE,
                "root_cause": "ADX or informative-timeframe filters did not change executed entry counts",
                "regime_effectiveness": latest_regime_effectiveness,
                "immunity_rule": "suppress blind regime reruns until data readiness and generated-strategy consumption proof are repaired",
                "report_path": str(report),
            })
    if new_entries and fee_aware_effectiveness_entries:
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U010_REGIME_FEE_AWARE_AFFECTED_SLICE",
            "timestamp": timestamp,
            "status": "active",
            "rule": "A fee-aware regime refinement must reproduce the 1h control, keep all variants valid, report fee-after PF/net/trades, and cannot open forward/live gates from one window.",
            "fee_aware_effectiveness": latest_fee_aware_effectiveness,
            "report_path": str(report),
        })
    if new_entries and radar_entries:
        append_jsonl(LEDGERS / "bnb_exploration_decisions.jsonl", {
            "event": "bnb_exploration_decision",
            "timestamp": timestamp,
            "asset": PAIR,
            "stage": latest_radar_effectiveness.get("stage"),
            "window_id": latest_radar_effectiveness.get("window_id"),
            "candidate_count": latest_radar_effectiveness.get(
                "candidate_count", 0
            ),
            "candidates": latest_radar_effectiveness.get("candidates") or [],
            "decision": (
                "HISTORICAL_TEMPORAL_DIAGNOSTIC"
                if latest_radar_effectiveness.get("stage")
                == "temporal_robustness"
                else "PASS_FOLD_REPLAY_REQUIRED"
                if latest_radar_effectiveness.get("stage")
                == "temporal_regime_selector"
                and latest_radar_effectiveness.get("candidate_count")
                else "COLD_ARCHIVE_PARENT"
                if latest_radar_effectiveness.get("stage")
                == "temporal_regime_selector"
                else
                "OOS_VALIDATE"
                if latest_radar_effectiveness.get("candidate_count")
                and latest_radar_effectiveness.get("stage") == "discovery"
                else "WALK_FORWARD_REQUIRED"
                if latest_radar_effectiveness.get("candidate_count")
                and latest_radar_effectiveness.get("stage")
                == "oos_validation"
                else "COLD_ARCHIVE_WINDOW"
            ),
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small_readiness": "NOT_READY",
            "source": SOURCE,
            "report_path": str(report),
        })
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U012_BNB_STRATEGY_FAMILY_RADAR",
            "timestamp": timestamp,
            "status": "active",
            "rule": "Discovery may only route sample-thick fee-after and cost-adjusted candidates into a disjoint OOS window; OOS still cannot open forward/live gates.",
            "radar_effectiveness": latest_radar_effectiveness,
            "report_path": str(report),
        })
    if any(
        entry.get("verdict")
        == "RADAR_OOS_INSUFFICIENT_EVIDENCE"
        for entry in new_entries
    ):
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern_observed",
            "pattern_id": "partial_month_oos_misclassified_as_reject",
            "timestamp": timestamp,
            "source": SOURCE,
            "root_cause": (
                "calendar-month-to-date OOS contained fewer trades than "
                "its declared minimum but was previously labelled reject"
            ),
            "immunity_rule": (
                "below-minimum independent windows are INSUFFICIENT_EVIDENCE; "
                "they cannot prove or disprove edge"
            ),
            "report_path": str(report),
        })
    if new_entries and temporal_state.get("completed_folds"):
        append_jsonl(RULE_SELF_AUDIT, {
            "event": "rule_self_audit",
            "rule_id": "U013_BNB_TEMPORAL_ROBUSTNESS",
            "timestamp": timestamp,
            "status": "active",
            "rule": (
                "Replay a frozen parent across four non-overlapping historical "
                "folds to detect profit concentration. These folds are "
                "diagnostic only and can never open verified/forward/live gates."
            ),
            "temporal_robustness": temporal_state,
            "report_path": str(report),
        })
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
