#!/usr/bin/env python3
"""BNB factory canonical state generator.

Cloud-hub only.  Deterministic/no live actions.  It consolidates the BNB HOT
lane state from evidence_index, EQ, ranking, scheduler, risk/model/cron ledgers
so daily_report and Hub organs stop inventing parallel facts.
"""
# LEDGER_READER_MODE: bounded_tail
import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from canonical_research_evidence import canonicalize_records
from jsonl_safe_reader import read_jsonl_tail

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
BACKUPS = ROOT / "08_backups"
INBOX = ROOT / "03_evidence" / "inbox"
SCHEMAS = ROOT / "09_configs" / "schemas"

PAIR_FUTURES = "BNB/USDT:USDT"
PAIR_SPOT = "BNB/USDT"
SOURCE = "bnb_factory_state_v2"

LEVEL_FULL_NAME_CN = {
    "L1": "数据可用",
    "L2": "策略可运行",
    "L3": "回测证据可计量",
    "L4": "成本、退出与风险可解释",
    "L5": "多窗口、affected-slice 与同口径比较稳定",
    "L6": "独立 OOS / walk-forward 证据形成",
    "L7": "verified_positive 通过预定义独立证据门",
    "L8": "forward_candidate 完整",
    "L9": "live_small readiness package 完整",
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except Exception:
        return None


def read_json(path, default=None):
    if default is None:
        default = {}
    try:
        with open(str(path), encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception:
        return default


def active_root_definition_source(pointer_path=None):
    pointer = read_json(
        Path(pointer_path) if pointer_path else ROOT / "00_root_seed/current_root_package.json",
        {},
    )
    root_path = str(pointer.get("path") or "").strip()
    if root_path:
        return root_path + "#trading-evidence-axis"
    return str(ROOT / "00_root_seed/current_root_package.json") + "#trading-evidence-axis"


def iter_jsonl(path, tail=None):
    result = read_jsonl_tail(
        path,
        limit=tail,
        max_bytes=16 * 1024 * 1024,
    )
    return result["records"]


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def append_jsonl(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def append_jsonl_on_change_or_heartbeat(
    path, payload, *, state_key, heartbeat_hours=6
):
    state_path = LEDGERS / "bnb_factory_append_state.json"
    state = read_json(state_path, {})
    stable_payload = {
        key: value
        for key, value in payload.items()
        if key not in {"timestamp", "generated_at", "updated_at"}
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            stable_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    previous = state.get(state_key) if isinstance(state.get(state_key), dict) else {}
    last_at = parse_ts(previous.get("last_appended_at"))
    heartbeat_due = bool(
        not last_at
        or datetime.now(timezone.utc) - last_at >= timedelta(hours=heartbeat_hours)
    )
    changed = fingerprint != previous.get("fingerprint")
    if not changed and not heartbeat_due:
        return "unchanged"
    append_jsonl(path, payload)
    state[state_key] = {
        "fingerprint": fingerprint,
        "last_appended_at": payload.get("timestamp") or now_iso(),
        "write_reason": "state_change" if changed else "heartbeat",
    }
    write_json(state_path, state)
    return state[state_key]["write_reason"]


def safe_float(value, default=0.0):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except Exception:
        return default


def latest_by_key(rows, key_fn, ts_keys):
    out = {}
    for rec in rows:
        key = key_fn(rec)
        if not key:
            continue
        ts = None
        for tk in ts_keys:
            ts = parse_ts(rec.get(tk))
            if ts:
                break
        old = out.get(key)
        if not old or (ts and ts > old[0]):
            out[key] = (ts or datetime.min.replace(tzinfo=timezone.utc), rec)
    return {k: v[1] for k, v in out.items()}


def bnb_ranking_entries(ranking):
    return [r for r in ranking.get("rankings", []) if r.get("pair") in (PAIR_FUTURES, PAIR_SPOT)]


def choose_strategy005(entries):
    candidates = [e for e in entries if e.get("strategy") == "Strategy005" and e.get("pair") == PAIR_SPOT]
    if not candidates:
        candidates = [e for e in entries if e.get("strategy") == "Strategy005"]
    if not candidates:
        return None
    candidates.sort(key=lambda e: (safe_float(e.get("trades") or e.get("closed_trades")), str(e.get("selected_timestamp") or e.get("ranked_at") or "")), reverse=True)
    return candidates[0]


def build_naming_alignment(ranking, scheduler):
    model_log_tail = iter_jsonl(LEDGERS / "model_usage_log.jsonl", tail=200)
    routes = sorted(set(str(x.get("router") or x.get("route") or x.get("model") or "") for x in model_log_tail if (x.get("router") or x.get("route") or x.get("model"))))
    no_agent_seen = any("no_agent" in r for r in routes) or any(str(x.get("rules_avoided_model_call")).lower() == "true" for x in model_log_tail)
    bnb_entries = bnb_ranking_entries(ranking)
    s005 = choose_strategy005(bnb_entries)
    bnb = scheduler.get("bnb_complete_status", {})
    items = [
        {
            "item": "HOT asset",
            "real_value": PAIR_FUTURES,
            "action": "BNB futures kept as HOT lane; spot BNB dry-run shown as L01 evidence, not futures ranking proof.",
            "status": "aligned",
        },
        {
            "item": "Model canonical names",
            "real_value": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent/deterministic route"],
            "action": "DeepSeek names kept only as routing labels when present in model ledgers.",
            "status": "aligned",
        },
        {
            "item": "no_agent",
            "real_value": "deterministic route / rules_avoided_model_call, not a model provider",
            "action": "Do not treat no_agent as an LLM.",
            "status": "aligned" if no_agent_seen else "not_seen_in_tail",
        },
        {
            "item": "Strategy005 trade_count",
            "real_value": (s005.get("trades") if s005 else None),
            "action": "Select canonical Strategy005 by latest/highest-trade BNB evidence; do not use stale 0t residual.",
            "status": "aligned" if s005 else "missing",
        },
        {
            "item": "live_small",
            "real_value": bnb.get("live_small_readiness", "NOT_READY"),
            "action": "Use scheduler/readiness state; no scope=? or verdict=? in report.",
            "status": "aligned",
        },
        {
            "item": "v8/v9",
            "real_value": "daily_report.sh wrapper + v9 BNB section",
            "action": "v9 BNB canonical section is the report truth for BNB strategy family.",
            "status": "needs_wrapper_rename_later",
        },
    ]
    report = {
        "event": "naming_and_fact_alignment",
        "timestamp": now_iso(),
        "source": SOURCE,
        "routes_seen_tail": routes,
        "items": items,
    }
    write_json(REPORTS / "naming_and_fact_alignment_latest.json", report)
    return report


def build_evidence_graph(ranking, scheduler):
    raw_eq_rows = iter_jsonl(
        LEDGERS / "execution_quality_ledger.jsonl", tail=2000
    )
    eq_projection = canonicalize_records(raw_eq_rows)
    eq_rows = (eq_projection.get("current_control_plane") or {}).get(
        "records"
    ) or []
    bnb_eq = []
    bnb_spot_reference_count = 0
    for rec in eq_rows:
        if rec.get("pair") == PAIR_SPOT:
            bnb_spot_reference_count += 1
            continue
        if rec.get("pair") == PAIR_FUTURES:
            key = str(rec.get("canonical_control_plane_id") or "")
            bnb_eq.append({
                "canonical_key": key,
                "canonical_execution_id": rec.get("canonical_execution_id"),
                "canonical_control_plane_id": rec.get(
                    "canonical_control_plane_id"
                ),
                "canonical_observed_at": rec.get("canonical_observed_at"),
                "strategy": rec.get("strategy"),
                "pair": rec.get("pair"),
                "timeframe": rec.get("timeframe"),
                "source": rec.get("source"),
                "source_task_id": rec.get("source_task_id") or rec.get("task_id"),
                "variant": rec.get("variant") or rec.get("parameter_set_id"),
                "evidence_ref": rec.get("evidence_ref"),
                "total_trades": rec.get("total_trades") or rec.get("closed_trades"),
                "net_pnl": rec.get("net_pnl") if rec.get("net_pnl") is not None else rec.get("profit_total_abs"),
                "fee_ratio": rec.get("fee_ratio"),
                "fee_estimate": rec.get("fee_estimate"),
                "estimated_gross_before_fee": rec.get("estimated_gross_before_fee"),
                "fee_to_estimated_gross_ratio": rec.get("fee_to_estimated_gross_ratio"),
                "pnl_semantics_version": rec.get("pnl_semantics_version"),
                "profit_factor": rec.get("profit_factor"),
                "max_drawdown": rec.get("max_drawdown"),
                "exit_reason_counts": rec.get("exit_reason_counts") or {},
                "cost_failure_reason": rec.get("cost_failure_reason"),
                "exit_signal_mode": rec.get("exit_signal_mode"),
                "cost_failure_reason": rec.get("cost_failure_reason"),
                "verdict": rec.get("verdict"),
                "duplicate_class": rec.get("duplicate_class"),
                "research_axis": rec.get("research_axis"),
                "parameter_effective": rec.get("parameter_effective"),
                "exit_signal_variance": rec.get("exit_signal_variance"),
                "signal_exit_by_variant": rec.get("signal_exit_by_variant") or {},
                "entry_effectiveness": rec.get("entry_effectiveness") or {},
                "entry_parameter_effective": rec.get(
                    "entry_parameter_effective"
                ),
                "entry_count_variance": rec.get("entry_count_variance"),
                "entry_count_variance_by_timeframe": rec.get(
                    "entry_count_variance_by_timeframe"
                )
                or {},
                "entry_count_by_variant": rec.get("entry_count_by_variant")
                or {},
                "entry_count_by_timeframe": rec.get("entry_count_by_timeframe")
                or {},
                "buy_rsi_by_variant": rec.get("buy_rsi_by_variant") or {},
                "entry_count": rec.get("entry_count"),
                "enter_tag_counts": rec.get("enter_tag_counts") or {},
                "regime_effectiveness": rec.get("regime_effectiveness") or {},
                "regime_filter_effective": rec.get(
                    "regime_filter_effective"
                ),
                "entry_filter_mode": rec.get("entry_filter_mode"),
                "exit_signal_mode": rec.get("exit_signal_mode"),
                "adx_threshold": rec.get("adx_threshold"),
                "informative_timeframes": rec.get(
                    "informative_timeframes"
                )
                or [],
                "regime_consensus": rec.get("regime_consensus"),
                "fee_aware_effectiveness": rec.get(
                    "fee_aware_effectiveness"
                )
                or {},
                "fee_aware_target_met": rec.get("fee_aware_target_met"),
                "radar_effectiveness": rec.get("radar_effectiveness") or {},
                "radar_stage": rec.get("radar_stage"),
                "radar_window_id": rec.get("radar_window_id"),
                "radar_candidate_eligible": rec.get(
                    "radar_candidate_eligible"
                ),
                "radar_cost_adjusted_net": rec.get(
                    "radar_cost_adjusted_net"
                ),
                "parent_fingerprint": rec.get("parent_fingerprint"),
                "temporal_fold_id": rec.get("temporal_fold_id"),
                "validation_semantics": rec.get(
                    "validation_semantics"
                ),
                "strategy_family_label": rec.get(
                    "strategy_family_label"
                ),
                "strategy_parameter_consumption_proof": rec.get(
                    "strategy_parameter_consumption_proof"
                )
                or {},
                "verified_positive": rec.get("verified_positive", 0),
                "forward_candidate": rec.get("forward_candidate", 0),
                "near_positive": rec.get("near_positive", False),
                "candidate_gate_passed": rec.get(
                    "candidate_gate_passed", False
                ),
                "slippage_stress_net": rec.get("slippage_stress_net"),
            })
    raw_bnb_eq_count = sum(
        1 for row in raw_eq_rows if row.get("pair") == PAIR_FUTURES
    )
    ranking_bnb = bnb_ranking_entries(ranking)
    s005 = choose_strategy005(ranking_bnb)
    bnb = scheduler.get("bnb_complete_status", {})
    graph = {
        "event": "bnb_canonical_evidence_graph",
        "timestamp": now_iso(),
        "source": SOURCE,
        "hot_asset": PAIR_FUTURES,
        "lineages": {
            "strategy005_l01_spot_dry_run": s005 or {},
            "freqai_bnb_futures_parameter_matrix": bnb.get("parameter_matrix_duplicate_summary", {}),
        },
        "eq_bnb_rows": bnb_eq,
        "eq_bnb_count": len(bnb_eq),
        "eq_bnb_raw_rows": raw_bnb_eq_count,
        "eq_bnb_scope": "BNB_USDT_USDT_FUTURES_ONLY",
        "eq_bnb_spot_reference_count": bnb_spot_reference_count,
        "spot_reference_policy": (
            "BNB/USDT spot remains audit-only and cannot satisfy BNB futures "
            "profit, risk, level, or readiness gates."
        ),
        "eq_bnb_superseded_corrections_hidden": (
            raw_bnb_eq_count - len(bnb_eq)
        ),
        "canonical_projection": eq_projection.get("stats") or {},
        "cross_execution_superseded": (
            (eq_projection.get("current_control_plane") or {}).get(
                "superseded_executions"
            )
            or []
        ),
        "eq_l02_matrix_count": len([x for x in bnb_eq if x.get("source") == "evidence_index_parameter_matrix_absorber_v1" and x.get("pair") == PAIR_FUTURES]),
        "eq_regime_matrix_count": len([
            x for x in bnb_eq
            if x.get("research_axis") == "entry_regime_adx_mtf_v1"
        ]),
        "regime_effective_count": len([
            x for x in bnb_eq
            if x.get("research_axis") == "entry_regime_adx_mtf_v1"
            and x.get("regime_filter_effective") is True
            and (x.get("regime_effectiveness") or {}).get(
                "control_valid"
            )
            is True
            and (x.get("regime_effectiveness") or {}).get(
                "all_variants_valid"
            )
            is True
        ]),
        "fee_aware_matrix_count": len([
            x for x in bnb_eq
            if x.get("research_axis") == "entry_regime_fee_aware_v1"
        ]),
        "fee_aware_target_met_count": len([
            x for x in bnb_eq
            if x.get("research_axis") == "entry_regime_fee_aware_v1"
            and x.get("fee_aware_target_met") is True
        ]),
        "radar_discovery_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_radar_discovery_v1"
        ]),
        "radar_oos_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_radar_oos_v1"
        ]),
        "radar_sample_expansion_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_radar_sample_expansion_v1"
        ]),
        "radar_full_coverage_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_radar_full_coverage_v1"
        ]),
        "temporal_robustness_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_temporal_robustness_v1"
        ]),
        "temporal_regime_selector_count": len([
            x for x in bnb_eq
            if x.get("research_axis")
            == "strategy_family_temporal_regime_selector_v1"
        ]),
        "radar_candidate_count": len([
            x for x in bnb_eq
            if x.get("radar_candidate_eligible") is True
        ]),
        "ranking_refs": [
            {
                "strategy": x.get("strategy"),
                "pair": x.get("pair"),
                "trades": x.get("trades") or x.get("closed_trades"),
                "net_pnl": x.get("net_pnl"),
                "latest_evidence": x.get("latest_evidence"),
                "status": x.get("status"),
                "verdict": x.get("verdict"),
            }
            for x in ranking_bnb
        ],
        "scheduler_state": {
            "parameter_matrix_state": bnb.get("parameter_matrix_state"),
            "verified_positive": bnb.get("verified_positive", 0),
            "forward_candidate": bnb.get("forward_candidate", 0),
            "live_small_readiness": bnb.get("live_small_readiness", "NOT_READY"),
            "parameter_matrix_seen_results": bnb.get("parameter_matrix_seen_results", 0),
            "parameter_matrix_negative_results": bnb.get("parameter_matrix_negative_results", 0),
            "next_experiment": bnb.get("next_experiment"),
            "temporal_failure_cluster": bnb.get(
                "temporal_failure_cluster"
            ),
            "next_direction": bnb.get("next_direction"),
        },
        "conflicts": [],
        "cold_residuals": [],
        "conflict_policy": {
            "scope": "same_strategy_pair_timeframe_and_fresh_evidence",
            "freshness_hours": 24,
            "cold_sources": ["external_scout"],
        },
    }
    if s005 and safe_float(s005.get("trades") or 0) > 0:
        for row in ranking_bnb:
            if row is s005 or row.get("strategy") != "Strategy005":
                continue
            unreliable = bool(row.get("null_trades_gate") or row.get("na_pnl_gate"))
            zero_trades = safe_float(row.get("trades") or row.get("closed_trades") or 0) == 0
            if not (unreliable or zero_trades):
                continue
            selected_at = parse_ts(row.get("selected_timestamp") or row.get("ranked_at"))
            age_hours = (
                (datetime.now(timezone.utc) - selected_at).total_seconds() / 3600
                if selected_at
                else None
            )
            source = str(row.get("source") or "")
            status = str(row.get("status") or "")
            same_lineage = (
                row.get("pair") == s005.get("pair")
                and row.get("timeframe") == s005.get("timeframe")
            )
            fresh = age_hours is not None and age_hours <= 24
            has_evidence = bool(row.get("latest_evidence"))
            explicitly_cold = (
                source.startswith("external_scout")
                or "COLD" in status.upper()
                or unreliable
            )
            record = {
                "type": "STRATEGY005_UNRELIABLE_OR_ZERO_TRADE_RESIDUAL",
                "residual": row,
                "canonical_trades": s005.get("trades"),
                "same_lineage": same_lineage,
                "age_hours": round(age_hours, 2) if age_hours is not None else None,
                "has_evidence": has_evidence,
            }
            if same_lineage and fresh and has_evidence and not explicitly_cold:
                graph["conflicts"].append(record)
            else:
                record["cold_reason"] = (
                    "different_lineage"
                    if not same_lineage
                    else "stale_or_unreliable_without_current_evidence"
                )
                graph["cold_residuals"].append(record)
    write_json(LEDGERS / "bnb_canonical_evidence_graph.json", graph)
    return graph


def latest_risk_state():
    risk_rows = [r for r in iter_jsonl(LEDGERS / "futures_risk_ledger.jsonl", tail=200) if r.get("pair") in (PAIR_FUTURES, PAIR_SPOT)]
    source_rows = [
        r for r in risk_rows
        if r.get("event") == "futures_risk_market_snapshot_v2"
        or str(r.get("event") or "").startswith("futures_risk_validation")
        or r.get("risk_model_version")
        or r.get("source_ledger")
    ]
    # Prefer Stage3 public-market snapshots when present; they contain explicit
    # status/failure_reason and avoid naked unknowns in downstream reports.
    public_rows = [
        r for r in risk_rows
        if r.get("event") == "futures_risk_market_snapshot_v2"
        and r.get("pair") == PAIR_FUTURES
    ]
    if public_rows:
        source_rows = public_rows
    latest = None
    for rec in source_rows or risk_rows:
        if rec.get("pair") == PAIR_FUTURES:
            latest = rec
    if not latest and risk_rows:
        latest = risk_rows[-1]
    if not latest:
        latest = {}
    risk_status = (
        latest.get("risk_source_status")
        or latest.get("status")
        or ("PARTIAL_ESTIMATE_FROM_BACKTEST" if latest else "RISK_SOURCE_UNAVAILABLE")
    )
    if risk_status == "OK":
        risk_status = "BINANCE_USDT_M_PUBLIC_SNAPSHOT"
    state = {
        "event": "bnb_futures_risk_state",
        "timestamp": now_iso(),
        "source": SOURCE,
        "pair": PAIR_FUTURES,
        "risk_source_status": risk_status,
        "funding_rate": latest.get("funding_rate") if latest.get("funding_rate") is not None else latest.get("funding_rate_assumption", "RISK_SOURCE_UNAVAILABLE"),
        "mark_price": latest.get("mark_price", "RISK_SOURCE_UNAVAILABLE"),
        "open_interest": latest.get("open_interest", "RISK_SOURCE_UNAVAILABLE"),
        "index_price": latest.get("index_price", "RISK_SOURCE_UNAVAILABLE"),
        "next_funding_time": latest.get("next_funding_time", "RISK_SOURCE_UNAVAILABLE"),
        "slippage_estimate": latest.get("slippage_cost_estimate") if latest.get("slippage_cost_estimate") is not None else latest.get("slippage_estimate", latest.get("slippage_assumption", "RISK_SOURCE_UNAVAILABLE")),
        "slippage_estimate_bps": latest.get("slippage_estimate_bps", "RISK_SOURCE_UNAVAILABLE"),
        "slippage_source_status": latest.get("slippage_source_status", "RISK_SOURCE_UNAVAILABLE"),
        "slippage_measurement": latest.get("slippage_measurement", ""),
        "slippage_scenarios": latest.get("slippage_scenarios") or [],
        "liquidation_distance_pct": latest.get("liquidation_distance_pct_estimate", latest.get("liquidation_distance_pct", "RISK_SOURCE_UNAVAILABLE")),
        "liquidation_risk_level": latest.get("liquidation_risk_level", "RISK_SOURCE_UNAVAILABLE"),
        "liquidation_source_status": latest.get("liquidation_source_status", "RISK_SOURCE_UNAVAILABLE"),
        "position_source_status": latest.get("position_source_status", "RISK_SOURCE_UNAVAILABLE"),
        "leverage_assumption": latest.get("requested_leverage", "RISK_SOURCE_UNAVAILABLE"),
        "leverage_native_confirmed": latest.get("leverage_native_confirmed", False),
        "fee_model": latest.get("fee_estimate", "RISK_SOURCE_UNAVAILABLE"),
        "failure_reason": latest.get("failure_reason", ""),
        "risk_note": latest.get("risk_note") or "Risk fields are estimates unless data source says otherwise; no live authorization.",
        "evidence_ref": latest.get("evidence_ref") or latest.get("task_id"),
    }
    append_jsonl_on_change_or_heartbeat(
        LEDGERS / "futures_risk_ledger.jsonl",
        dict(state, ledger_note="factory_state_snapshot"),
        state_key="futures_risk_state",
    )
    return state


def model_state():
    report = read_json(REPORTS / "model_routing_value_audit_latest.json", {})
    values = iter_jsonl(LEDGERS / "model_value_ledger.jsonl", tail=200)
    downgrade = sum(
        1 for x in values
        if x.get("model_call_executed") is True
        and x.get("downgrade_candidate")
    )
    route_downgrade = sum(
        1 for x in values if x.get("route_downgrade_recommendation")
    )
    pro = sum(
        1 for x in values
        if x.get("model_call_executed") is True
        and x.get("model") == "DeepSeek V4 Pro"
    )
    no_agent = sum(1 for x in values if x.get("recommended_model") == "no_agent")
    return {
        "event": "bnb_model_route_state",
        "timestamp": now_iso(),
        "canonical_names": ["DeepSeek V4 Pro", "DeepSeek V4 Flash", "no_agent/deterministic_route"],
        "no_agent_meaning": "deterministic route, not a model",
        "latest_report": str(REPORTS / "model_routing_value_audit_latest.json"),
        "records_written_latest": report.get("records_written"),
        "actual_model_calls_seen_latest": report.get(
            "actual_model_calls_seen", 0
        ),
        "pro_downgrade_candidates_tail": downgrade,
        "route_downgrade_recommendations_tail": route_downgrade,
        "pro_tail": pro,
        "no_agent_recommended_tail": no_agent,
        "qfmatrix_waste_status": "DETECTED_AND_DOWNGRADE_CANDIDATE" if downgrade else "NO_RECENT_PRO_WASTE_IN_TAIL",
    }


def cron_state():
    report = read_json(REPORTS / "cron_stderr_audit_latest.json", {})
    return {
        "event": "bnb_cron_stderr_state",
        "timestamp": now_iso(),
        "latest_report": str(REPORTS / "cron_stderr_audit_latest.json"),
        "status": report.get("status", "UNKNOWN"),
        "findings": report.get("findings", 0),
        "high_risk": report.get("high_risk", 0),
        "hot_lane_priority": "daily_report.sh and pool_health bridge stderr first",
    }


def build_scores(graph, risk, model, cron):
    sched = graph["scheduler_state"]
    eq_count = graph["eq_l02_matrix_count"]
    conflicts = len(graph["conflicts"])
    verified = int(sched.get("verified_positive") or 0)
    forward = int(sched.get("forward_candidate") or 0)
    risk_complete = risk.get("risk_source_status") != "RISK_SOURCE_UNAVAILABLE"
    high_risk = int(cron.get("high_risk") or 0)
    gate_positive_count = sum(
        1
        for row in graph.get("eq_bnb_rows") or []
        if row.get("candidate_gate_passed") is True
        and safe_float(row.get("net_pnl")) > 0
        and safe_float(row.get("slippage_stress_net")) >= 0
    )
    near_positive_count = sum(
        1 for row in graph.get("eq_bnb_rows") or []
        if row.get("near_positive") is True
    )
    # Negative samples increase evidence and evolution, never the profit score.
    profit = 2.0 + min(1.0, gate_positive_count * 0.5)
    profit += min(0.5, near_positive_count * 0.25)
    if verified == 0:
        profit = min(profit, 3.5)
    efficiency = 5.5
    if model.get("pro_downgrade_candidates_tail"):
        efficiency -= 0.5
    elif model.get("route_downgrade_recommendations_tail"):
        efficiency += 0.3
    if high_risk > 100:
        efficiency -= 0.8
    stability = 5.5
    if conflicts:
        stability -= 0.8
    if high_risk > 0:
        stability -= 0.5
    evidence = 5.0 + min(2.0, eq_count / 12.0)
    if risk_complete:
        evidence += 0.8
    evolution = 5.0
    if graph.get("eq_l02_matrix_count"):
        evolution += 0.8
    if model.get("qfmatrix_waste_status", "").startswith("DETECTED"):
        evolution += 0.4
    scores = {
        "profit": round(max(0, min(10, profit)), 1),
        "efficiency": round(max(0, min(10, efficiency)), 1),
        "stability": round(max(0, min(10, stability)), 1),
        "evidence": round(max(0, min(10, evidence)), 1),
        "evolution": round(max(0, min(10, evolution)), 1),
    }
    sub = {
        "profit": {
            "verified_positive": verified,
            "forward_candidate": forward,
            "live_small_readiness": sched.get("live_small_readiness"),
            "matrix_thickness": eq_count,
            "gate_positive_count": gate_positive_count,
            "near_positive_count": near_positive_count,
            "up_condition": "fee-verified positive BNB futures result plus forward evidence",
            "down_condition": "new negative matrix or stale dry-run lineage",
            "evidence_path": str(LEDGERS / "bnb_canonical_evidence_graph.json"),
        },
        "efficiency": {
            "model_downgrade_candidates": model.get("pro_downgrade_candidates_tail"),
            "route_downgrade_recommendations": model.get(
                "route_downgrade_recommendations_tail"
            ),
            "high_risk_stderr": high_risk,
            "up_condition": "HOT errors logged and Pro calls reserved for uncertainty",
            "down_condition": "one-shot or silent stderr returns to critical path",
            "evidence_path": str(REPORTS / "model_routing_value_audit_latest.json"),
        },
        "stability": {
            "lineage_conflicts": conflicts,
            "cron_high_risk": high_risk,
            "up_condition": "zero HOT lineage conflicts and cron high-risk shrinking",
            "down_condition": "Strategy005 zero-trade residual resurfaces in main report",
            "evidence_path": str(REPORTS / "cron_stderr_audit_latest.json"),
        },
        "evidence": {
            "eq_l02_matrix_count": eq_count,
            "risk_source_status": risk.get("risk_source_status"),
            "up_condition": "exit_reason/duration/fee_ratio/drawdown trade summary lands from L02",
            "down_condition": "scheduler/report state without EQ source",
            "evidence_path": str(LEDGERS / "execution_quality_ledger.jsonl"),
        },
        "evolution": {
            "reusable_organs": ["evidence_index_absorber", "bnb_factory_state_v2", "model_value_audit", "cron_stderr_audit"],
            "up_condition": "queued schema/audit items close without human prompts",
            "down_condition": "same failure pattern repeats without rule_self_audit update",
            "evidence_path": str(LEDGERS / "rule_self_audit.jsonl"),
        },
    }
    entry = {
        "event": "five_dimension_metrics_v2",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "scores_0_10": scores,
        "subdimensions": sub,
        "verified_positive": verified,
        "forward_candidate": forward,
        "live_small_readiness": sched.get("live_small_readiness", "NOT_READY"),
    }
    entry["write_result"] = append_jsonl_on_change_or_heartbeat(
        LEDGERS / "five_dimension_metrics_v2.jsonl",
        entry,
        state_key="five_dimension_metrics_v2",
    )
    return entry


def independent_oos_rows(candidate_state):
    rows = []
    for candidate in candidate_state.get("candidates") or []:
        evaluation = (candidate.get("evaluations") or {}).get("oos_validation") or {}
        metrics = evaluation.get("metrics") or {}
        if not evaluation.get("evidence_ref") or not metrics:
            continue
        plan = candidate.get("validation_plan") or {}
        if plan and not plan.get("oos_window_is_disjoint", True):
            continue
        rows.append({
            "candidate_id": candidate.get("candidate_id"),
            "evidence_ref": evaluation.get("evidence_ref"),
            "passed": bool(evaluation.get("passed")),
            "total_trades": metrics.get("total_trades"),
            "profit_factor": metrics.get("profit_factor"),
            "net_after_fee": metrics.get("net_after_fee"),
        })
    return rows


def level_gate(graph, risk, data_coverage, temporal, candidate_state):
    sched = graph["scheduler_state"]
    verified = int(sched.get("verified_positive") or 0)
    forward = int(sched.get("forward_candidate") or 0)
    live_ready = sched.get("live_small_readiness") == "READY"
    risk_status = str(risk.get("risk_source_status") or "")
    risk_visible = risk_status != "RISK_SOURCE_UNAVAILABLE"
    explainable_rows = [
        row for row in graph.get("eq_bnb_rows") or []
        if int(row.get("total_trades") or 0) > 0
        and bool(row.get("exit_reason_counts"))
        and row.get("profit_factor") is not None
        and row.get("max_drawdown") is not None
        and (row.get("fee_estimate") is not None or row.get("fee_ratio") is not None)
    ]
    expected_folds = int(temporal.get("expected_folds") or 0)
    completed_folds = int(temporal.get("completed_folds") or 0)
    historical_multi_window_complete = (
        expected_folds > 0
        and completed_folds >= expected_folds
        and temporal.get("validation_semantics")
        == "HISTORICAL_TEMPORAL_DIAGNOSTIC_NOT_OOS"
    )
    oos_rows = independent_oos_rows(candidate_state)
    future_oos_pending = any(
        candidate.get("stage") == "OOS_SEALED_WAIT_FOR_WINDOW"
        for candidate in candidate_state.get("candidates") or []
    )
    oos_eligible_candidate = any(
        str(candidate.get("candidate_stage") or "") == "oos_validation"
        and not str(candidate.get("stage") or "").startswith("COLD_ARCHIVE")
        for candidate in candidate_state.get("candidates") or []
    )
    l1 = bool(data_coverage.get("coverage_gate_passed"))
    l2 = l1 and (
        any(candidate.get("loadable_contract") for candidate in candidate_state.get("candidates") or [])
        or graph.get("eq_bnb_count", 0) > 0
    )
    l3 = l2 and graph.get("eq_bnb_count", 0) > 0
    l4 = l3 and risk_visible and bool(explainable_rows)
    l5 = l4 and historical_multi_window_complete
    l6 = l5 and bool(oos_rows)
    l7 = l6 and verified > 0
    l8 = l7 and forward > 0
    l9 = l8 and live_ready
    levels = [
        ("L1", "data available", l1, 1.0 if l1 else 0.0, "coverage_gate_passed with auditable source data", "ACHIEVED" if l1 else "DATA_COVERAGE_MISSING"),
        ("L2", "strategy runnable", l2, 1.0 if l2 else 0.0, "loadable strategy contract or measured executable baseline", "ACHIEVED" if l2 else "STRATEGY_NOT_RUNNABLE"),
        ("L3", "backtest evidence measurable", l3, 1.0 if l3 else 0.0, "structured/EQ BNB backtest evidence exists", "ACHIEVED" if l3 else "BACKTEST_EVIDENCE_MISSING"),
        ("L4", "cost, exit and risk explainable", l4, 1.0 if l4 else 0.0, "fee/exit/drawdown plus explicit futures risk source semantics", "ACHIEVED" if l4 else "COST_EXIT_RISK_GAP"),
        ("L5", "multi-window affected-slice comparison stable", l5, 1.0 if l5 else 0.0, "complete historical multi-window same-semantics diagnostic; not OOS", "ACHIEVED" if l5 else "MULTI_WINDOW_EVIDENCE_INCOMPLETE"),
        (
            "L6",
            "independent OOS / walk-forward evidence formed",
            l6,
            1.0 if l6 else 0.0,
            "disjoint sealed OOS or walk-forward evidence with metrics and evidence_ref",
            "ACHIEVED"
            if l6
            else "PENDING_FUTURE_OOS"
            if future_oos_pending
            else "OOS_EVIDENCE_MISSING"
            if oos_eligible_candidate
            else "NO_OOS_ELIGIBLE_CANDIDATE",
        ),
        ("L7", "verified_positive independent gate", l7, 1.0 if l7 else 0.0, "verified_positive after predefined independent evidence gate", "ACHIEVED" if l7 else ("PENDING_VERIFIED_POSITIVE" if l6 else "BLOCKED_BY_L6")),
        ("L8", "forward_candidate complete", l8, 1.0 if l8 else 0.0, "forward_candidate after L7; MingShan approval still required", "ACHIEVED" if l8 else "BLOCKED_BY_L7_OR_FORWARD_CANDIDATE"),
        ("L9", "live_small readiness package complete", l9, 1.0 if l9 else 0.0, "live_small readiness plus authorization_scope and MingShan approval", "ACHIEVED" if l9 else "BLOCKED_BY_L8_OR_LIVE_READINESS"),
    ]
    out_levels = []
    for name, title, passed, completion, note, gate_state in levels:
        out_levels.append({
            "level": name,
            "title": title,
            "level_full_name_cn": LEVEL_FULL_NAME_CN.get(name, name),
            "passed": bool(passed),
            "completion": round(float(completion), 2),
            "required_evidence": note,
            "gap": "" if passed else note,
            "gate_state": gate_state,
            "axis": "trading_evidence",
            "owner": "Hub/Codex/L01/L02 by evidence path",
            "ming_shan_decision_required": name in {"L8", "L9"},
        })
    current = "L0"
    for item in out_levels:
        if not item["passed"]:
            break
        current = item["level"]
    next_level_number = min(9, int(current[1:]) + 1) if current != "L0" else 1
    next_gate = next(
        (item for item in out_levels if item["level"] == "L%s" % next_level_number),
        out_levels[-1],
    )
    doc = {
        "event": "level_gate_v2",
        "timestamp": now_iso(),
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "current_level": current,
        "current_level_full_name_cn": LEVEL_FULL_NAME_CN.get(current, current),
        "axis": "trading_evidence",
        "definition_source": active_root_definition_source(),
        "next_gate": {
            "level": next_gate["level"],
            "state": next_gate["gate_state"],
            "required_evidence": next_gate["required_evidence"],
        },
        "independent_oos_evidence": oos_rows,
        "historical_diagnostic_is_not_oos": True,
        "levels": out_levels,
        "verified_positive": verified,
        "forward_candidate": forward,
        "live_small_readiness": sched.get("live_small_readiness", "NOT_READY"),
        "factory_autonomy_maturity": {
            "name": "engineering_factory_autonomy",
            "axis": "engineering_autonomy",
            "grade": "F7_PARTIAL",
            "completion": 0.68,
            "dimensions": {
                "self_discovery": bool(graph.get("eq_l02_matrix_count")),
                "self_dispatch": bool(sched.get("parameter_matrix_seen_results")),
                "self_absorption": bool(graph.get("eq_bnb_count")),
                "self_cleanup": (
                    REPORTS / "hub_deep_slim_post_manifest_20260628.json"
                ).exists(),
                "self_rollback": (
                    BACKUPS / "hub_critical_recovery_20260628"
                ).exists(),
            },
            "note": "Engineering autonomy is measured separately from trading L8/L9 readiness; it cannot open forward or live gates.",
        },
    }
    write_json(LEDGERS / "level_gate_v2.json", doc)
    return doc


def write_trade_summary_schema():
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "BNB trade summary evidence v1",
        "type": "object",
        "required": ["event", "strategy", "pair", "timeframe", "trade_count", "net_after_fee", "exit_reason_counts"],
        "properties": {
            "event": {"const": "bnb_trade_summary_evidence"},
            "strategy": {"type": "string"},
            "pair": {"enum": [PAIR_FUTURES, PAIR_SPOT]},
            "timeframe": {"type": "string"},
            "trade_count": {"type": "integer", "minimum": 0},
            "net_after_fee": {"type": "number"},
            "fee_ratio": {"type": ["number", "null"]},
            "duration_avg_minutes": {"type": ["number", "null"]},
            "drawdown": {"type": ["number", "null"]},
            "profit_factor": {"type": ["number", "null"]},
            "exit_reason_counts": {"type": "object"},
            "risk_snapshot_ref": {"type": ["string", "null"]},
            "evidence_ref": {"type": ["string", "null"]},
        },
        "additionalProperties": True,
    }
    write_json(SCHEMAS / "bnb_trade_summary_evidence_v1.schema.json", schema)
    task = {
        "task_type": "freqtrade_trade_summary_extract",
        "target_node": "local-02",
        "research_only": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "pair": PAIR_FUTURES,
        "schema_ref": str(SCHEMAS / "bnb_trade_summary_evidence_v1.schema.json"),
        "required_fields": ["exit_reason_counts", "duration_avg_minutes", "fee_ratio", "drawdown", "profit_factor", "net_after_fee"],
        "status": "TEMPLATE_NOT_DISPATCHED",
    }
    write_json(LEDGERS / "bnb_trade_summary_task_template.json", task)
    return {"schema": str(SCHEMAS / "bnb_trade_summary_evidence_v1.schema.json"), "task_template": str(LEDGERS / "bnb_trade_summary_task_template.json")}


def resource_manifest():
    paths = [ROOT, ROOT / "03_evidence", ROOT / "04_reports", ROOT / "05_logs", ROOT / "08_backups", ROOT / "14_ledgers"]
    sizes = {}
    for p in paths:
        try:
            proc = subprocess.Popen(["du", "-sb", str(p)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            out, _ = proc.communicate(timeout=20)
            sizes[str(p)] = int(out.decode().split()[0]) if out else None
        except Exception:
            sizes[str(p)] = None
    manifest = {
        "event": "resource_slim_manifest",
        "timestamp": now_iso(),
        "source": SOURCE,
        "mode": "scan_only",
        "sizes_bytes": sizes,
        "action": "no deletion in this run; root disk previously safe and active evidence protected",
    }
    write_json(REPORTS / "resource_slim_manifest_latest.json", manifest)
    return manifest


def markdown(state):
    scores = state["five_dimension"]["scores_0_10"]
    risk = state["risk"]
    level = state["level_gate"]
    graph = state["evidence_graph"]
    s005 = graph.get("lineages", {}).get("strategy005_l01_spot_dry_run", {})
    lines = []
    lines.append("## BNB Factory State v2")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps({
        "asset": PAIR_FUTURES,
        "verified_positive": state["scheduler"].get("verified_positive", 0),
        "forward_candidate": state["scheduler"].get("forward_candidate", 0),
        "live_small_readiness": state["scheduler"].get("live_small_readiness", "NOT_READY"),
        "current_level": level.get("current_level"),
    }, ensure_ascii=False, sort_keys=True))
    lines.append("```")
    lines.append("")
    lines.append("### Canonical Status")
    lines.append("- Strategy005 canonical evidence: `%st / PnL=%s / %s`" % (s005.get("trades", 0), s005.get("net_pnl", 0), s005.get("verdict", "UNKNOWN")))
    lines.append("- L02 futures matrix EQ rows: `%s`; verified_positive=`%s`; forward_candidate=`%s`." % (graph.get("eq_l02_matrix_count"), state["scheduler"].get("verified_positive", 0), state["scheduler"].get("forward_candidate", 0)))
    lines.append("- Live small: `%s`." % state["scheduler"].get("live_small_readiness", "NOT_READY"))
    next_experiment = state["scheduler"].get("next_experiment") or {}
    temporal_failure_cluster = (
        state["scheduler"].get("temporal_failure_cluster") or {}
    )
    if temporal_failure_cluster:
        lines.append(
            "- Temporal failure cluster: `%s`; loss clusters=`%s`; "
            "static exits rejected=`%s/%s`."
            % (
                temporal_failure_cluster.get("state"),
                temporal_failure_cluster.get("loss_cluster_counts"),
                temporal_failure_cluster.get("variant_count"),
                temporal_failure_cluster.get("expected_variants"),
            )
        )
    if next_experiment:
        lines.append(
            "- Next experiment: `%s / %s`; historical-only=`%s`."
            % (
                next_experiment.get("type"),
                next_experiment.get("state"),
                next_experiment.get("historical_diagnostic_only"),
            )
        )
    lines.append("")
    lines.append("### Five Dimension v2 (0-10)")
    lines.append("| Dimension | Score | Evidence |")
    lines.append("|-----------|-------|----------|")
    for k in ["profit", "efficiency", "stability", "evidence", "evolution"]:
        sub = state["five_dimension"]["subdimensions"].get(k, {})
        lines.append("| %s | %.1f | `%s` |" % (k, scores.get(k, 0), sub.get("evidence_path", "")))
    lines.append("")
    lines.append("### Level Gate v2")
    lines.append("- Current: `%s`" % level.get("current_level"))
    lines.append("- L8/L9 blocked while verified_positive=0 / forward_candidate=0 / live_small=NOT_READY.")
    lines.append("")
    lines.append("### Risk State")
    lines.append("- Source: `%s`; funding=`%s`; mark=`%s`; OI=`%s`; slippage=`%s`; liquidation=`%s`." % (
        risk.get("risk_source_status"), risk.get("funding_rate"), risk.get("mark_price"), risk.get("open_interest"), risk.get("slippage_estimate"), risk.get("liquidation_distance_pct")))
    lines.append("- Slippage source: `%s`; orderbook impact bps=`%s`; liquidation source: `%s`." % (
        risk.get("slippage_source_status"), risk.get("slippage_estimate_bps"), risk.get("liquidation_source_status")))
    lines.append("")
    coverage = state.get("data_coverage") or {}
    lines.append("### Historical Data Coverage")
    lines.append(
        "- backfill=`%s`; gate=`%s`; fingerprint=`%s`; evidence=`%s`."
        % (
            coverage.get("backfill_complete"),
            coverage.get("coverage_gate_passed"),
            coverage.get("coverage_fingerprint", ""),
            coverage.get("evidence_ref", ""),
        )
    )
    for timeframe, item in (coverage.get("timeframes") or {}).items():
        lines.append(
            "- %s: %s -> %s; coverage=%s%%; missing=%s."
            % (
                timeframe,
                item.get("requested_start"),
                item.get("requested_end"),
                item.get("coverage_pct"),
                len(item.get("missing_dates") or []),
            )
        )
    temporal = state.get("temporal_robustness") or {}
    lines.append("")
    lines.append("### Frozen Parent Temporal Robustness")
    lines.append(
        "- classification=`%s`; folds=%s/%s; pass=%s; trades=%s; "
        "aggregate PF=%s; stressed net=%s."
        % (
            temporal.get("classification", "AWAITING_EVIDENCE"),
            temporal.get("completed_folds", 0),
            temporal.get("expected_folds", 4),
            temporal.get("pass_folds", 0),
            temporal.get("total_trades", 0),
            temporal.get("aggregate_profit_factor"),
            temporal.get("aggregate_net_after_fee_slippage_stress"),
        )
    )
    lines.append(
        "- Semantics: historical diagnostic only; never OOS, verified, "
        "forward, or live evidence."
    )
    lines.append("")
    latest_exit_rows = {}
    for row in (
        (state.get("exploration_radar") or {}).get("latest_rows") or []
    ):
        if (
            row.get("research_axis")
            != "strategy_family_radar_temporal_exit_attribution_v1"
        ):
            continue
        variant = str(
            row.get("parameter_set_id") or row.get("variant") or "unknown"
        )
        latest_exit_rows[variant] = row
    if latest_exit_rows:
        lines.append("### Latest Temporal Exit Affected-Slice")
        lines.append("| Exit mode | Trades | Net PnL | PF | Cost failure | Verdict |")
        lines.append("|---|---:|---:|---:|---|---|")
        for variant, row in sorted(latest_exit_rows.items()):
            lines.append(
                "| %s | %s | %.4f | %s | %s | %s |"
                % (
                    row.get("exit_signal_mode") or variant,
                    row.get("total_trades", 0),
                    float(row.get("net_pnl") or 0),
                    row.get("profit_factor", "N/A"),
                    row.get("cost_failure_reason") or "unclassified",
                    row.get("verdict") or "unknown",
                )
            )
        lines.append(
            "- Gate: historical affected-slice only; all rows remain "
            "research evidence and cannot open forward/live."
        )
        lines.append("")
    latest_selector_rows = {}
    for row in graph.get("eq_bnb_rows") or []:
        if (
            row.get("research_axis")
            != "strategy_family_temporal_regime_selector_v1"
        ):
            continue
        variant = str(
            row.get("parameter_set_id") or row.get("variant") or "unknown"
        )
        latest_selector_rows[variant] = row
    if latest_selector_rows:
        lines.append("### Latest Temporal Regime Selector")
        lines.append(
            "| Selector | ADX | Trades | Net PnL | PF | Cost failure | Verdict |"
        )
        lines.append("|---|---:|---:|---:|---:|---|---|")
        for variant, row in sorted(latest_selector_rows.items()):
            lines.append(
                "| %s | %s | %s | %.4f | %s | %s | %s |"
                % (
                    variant,
                    row.get("adx_threshold"),
                    row.get("total_trades", 0),
                    float(row.get("net_pnl") or 0),
                    row.get("profit_factor", "N/A"),
                    row.get("cost_failure_reason") or "none",
                    row.get("verdict") or "unknown",
                )
            )
        lines.append(
            "- Gate: a failed-slice selector can only request pass-fold replay; "
            "it cannot become verified/forward/live evidence."
        )
        lines.append("")
    lines.append("### Model / Cron")
    lines.append("- Model route: `%s`; no_agent means deterministic route, not an LLM." % state["model"].get("qfmatrix_waste_status"))
    lines.append("- Cron stderr: `%s`, high_risk=%s." % (state["cron"].get("status"), state["cron"].get("high_risk")))
    multi_asset = state.get("multi_asset_v7") or {}
    if multi_asset:
        lines.append("")
        lines.append("### V7 Multi-Asset Opportunity State")
        lines.append(
            "- mode=`%s`; HOT lease=`%s`; candidates=`%s`; market_snapshot=`%s`."
            % (
                multi_asset.get("mode") or "UNKNOWN",
                multi_asset.get("hot_asset") or "UNKNOWN",
                multi_asset.get("candidate_count", 0),
                multi_asset.get("market_snapshot_path") or "UNKNOWN",
            )
        )
        for asset, role in sorted((multi_asset.get("asset_roles") or {}).items()):
            lines.append(
                "- `%s`: role=`%s`; score=`%s`; identity_ok=`%s`; coverage=`%s`."
                % (
                    asset,
                    role.get("role") or "UNKNOWN",
                    role.get("role_score"),
                    (role.get("identity") or {}).get("identity_ok"),
                    (role.get("data_coverage") or {}).get("status") or "MISSING",
                )
            )
    fee_state = state.get("fee_sensitivity_research") or {}
    latest_fee = fee_state.get("latest_attempt") or {}
    if latest_fee:
        lines.append("")
        lines.append("### Research Canary: Fee Sensitivity")
        lines.append(
            "- latest=`%s`; node=`%s`; status=`%s`; failure=`%s`; natural_retry_blocked=`%s`; next_retry_after=`%s`."
            % (
                latest_fee.get("task_id"),
                latest_fee.get("node_id"),
                latest_fee.get("result_status"),
                latest_fee.get("failure_class"),
                fee_state.get("natural_retry_blocked"),
                fee_state.get("next_retry_after", ""),
            )
        )
        lines.append(
            "- EQ pollution guard: failed/partial fee-sensitivity attempts remain research diagnostics until structured samples exist."
        )
    candidate_state = state.get("strategy_family_candidates") or {}
    frontend_state = state.get("strategy_research_frontend") or {}
    governor_state = state.get("strategy_hypothesis_governor") or {}
    failure_memory = state.get("strategy_failure_memory") or {}
    trial_state = state.get("research_trial_ledger") or {}
    active_candidate = candidate_state.get("active_candidate") or {}
    governor_candidates = [
        row for row in candidate_state.get("candidates") or []
        if row.get("generated_by") in {
            "strategy_family_proposer_v1", "strategy_family_proposer_v2",
            "strategy_family_proposer_v3",
        }
    ]
    governor_candidates.sort(
        key=lambda row: str((row.get("artifact_lifecycle") or {}).get("validated_at") or ""),
        reverse=True,
    )
    display_candidate = active_candidate or (governor_candidates[0] if governor_candidates else {})
    lines.append("")
    lines.append("### Strategy Family Candidate")
    lines.append(
        "- status=`%s`; candidate=`%s`; stage=`%s`; novelty=`%s`."
        % (
            candidate_state.get("status") or "NO_CANDIDATE",
            display_candidate.get("candidate_id") or "NONE",
            display_candidate.get("stage") or display_candidate.get("candidate_stage") or "NONE",
            display_candidate.get("declared_novelty") or "NONE",
        )
    )
    lines.append(
        "- Gate: discovery/OOS are research-only; neither can open forward or live without independent downstream evidence."
    )
    lines.append(
        "- research_frontend=`%s`; next_recipe=`%s`; deterministic_renderers_only=`%s`."
        % (
            frontend_state.get("status") or "UNKNOWN",
            frontend_state.get("next_recipe_id") or "NONE",
            (frontend_state.get("policy") or {}).get("deterministic_renderers_only"),
        )
    )
    lines.append(
        "- hypothesis_governor=`%s`; reason=`%s`; trials=`%s`; unique_experiments=`%s`; knowledge_cutoff=`%s`."
        % (
            governor_state.get("status") or "UNKNOWN",
            governor_state.get("reason") or "NONE",
            trial_state.get("source_record_count", 0),
            trial_state.get("unique_experiment_count", 0),
            trial_state.get("max_observed_window_end") or "UNKNOWN",
        )
    )
    lines.append(
        "- failure_memory=`%s`; economic_rejects=`%s`; thin_positive_inconclusive=`%s`; sealed_oos=`%s`."
        % (
            str(failure_memory.get("memory_fingerprint") or "")[:16] or "NONE",
            failure_memory.get("economic_reject_count", 0),
            failure_memory.get("inconclusive_thin_positive_count", 0),
            (display_candidate.get("oos_seal") or {}).get("state") or "NONE",
        )
    )
    return "\n".join(lines) + "\n"


def main():
    timestamp = now_iso()
    ranking = read_json(LEDGERS / "strategy_pool_ranking.json", {})
    scheduler_doc = read_json(LEDGERS / "strategy_scheduler.json", {})
    scheduler = scheduler_doc.get("bnb_complete_status", {}) if isinstance(scheduler_doc.get("bnb_complete_status"), dict) else {}
    naming = build_naming_alignment(ranking, scheduler_doc)
    graph = build_evidence_graph(ranking, scheduler_doc)
    risk = latest_risk_state()
    model = model_state()
    cron = cron_state()
    data_coverage = read_json(
        LEDGERS / "bnb_data_coverage_state.json", {}
    )
    temporal_robustness = read_json(
        LEDGERS / "bnb_temporal_robustness_state.json", {}
    )
    strategy_family_candidates = read_json(
        LEDGERS / "strategy_family_candidate_state.json", {}
    )
    scores = build_scores(graph, risk, model, cron)
    level = level_gate(
        graph,
        risk,
        data_coverage,
        temporal_robustness,
        strategy_family_candidates,
    )
    schema = write_trade_summary_schema()
    resources = resource_manifest()
    fee_sensitivity_research = read_json(
        LEDGERS / "fee_sensitivity_research_state.json", {}
    )
    strategy_research_frontend = read_json(
        LEDGERS / "strategy_research_frontend_state.json", {}
    )
    strategy_hypothesis_governor = read_json(
        LEDGERS / "strategy_hypothesis_supply_state.json", {}
    )
    strategy_failure_memory = read_json(
        LEDGERS / "strategy_failure_memory.json", {}
    )
    research_trial_ledger = read_json(
        LEDGERS / "research_trial_ledger_state.json", {}
    )
    multi_asset_v7 = read_json(
        LEDGERS / "multi_asset_factory_state_v7.json", {}
    )
    state = {
        "event": "bnb_factory_state_v2",
        "timestamp": timestamp,
        "source": SOURCE,
        "asset": PAIR_FUTURES,
        "scheduler": scheduler,
        "naming_alignment": naming,
        "evidence_graph": graph,
        "risk": risk,
        "model": model,
        "cron": cron,
        "five_dimension": scores,
        "level_gate": level,
        "trade_summary_schema": schema,
        "resource_manifest": resources,
        "data_coverage": data_coverage,
        "temporal_robustness": temporal_robustness,
        "fee_sensitivity_research": fee_sensitivity_research,
        "strategy_family_candidates": strategy_family_candidates,
        "strategy_research_frontend": strategy_research_frontend,
        "strategy_hypothesis_governor": strategy_hypothesis_governor,
        "strategy_failure_memory": strategy_failure_memory,
        "research_trial_ledger": research_trial_ledger,
        "multi_asset_v7": multi_asset_v7,
        "verified_positive": scheduler.get("verified_positive", 0),
        "forward_candidate": scheduler.get("forward_candidate", 0),
        "live_small_readiness": scheduler.get("live_small_readiness", "NOT_READY"),
        "live_forbidden": True,
        "authorization_scope_changed": False,
    }
    radar_rows = [
        row for row in graph.get("eq_bnb_rows", [])
        if str(row.get("research_axis") or "").startswith(
            "strategy_family_radar_"
        )
        or row.get("research_axis")
        == "strategy_family_temporal_robustness_v1"
    ]
    radar_state = {
        "event": "bnb_exploration_radar_state",
        "timestamp": timestamp,
        "asset": PAIR_FUTURES,
        "discovery_rows": graph.get("radar_discovery_count", 0),
        "oos_rows": graph.get("radar_oos_count", 0),
        "temporal_rows": graph.get("temporal_robustness_count", 0),
        "temporal_robustness": temporal_robustness,
        "eligible_rows": graph.get("radar_candidate_count", 0),
        "latest_rows": radar_rows[-12:],
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "source": SOURCE,
    }
    state["exploration_radar"] = radar_state
    write_json(LEDGERS / "bnb_exploration_radar_state.json", radar_state)
    write_json(LEDGERS / "bnb_factory_state.json", state)
    md = markdown(state)
    (REPORTS / "bnb_factory_state_latest.md").write_text(md, encoding="utf-8")
    append_jsonl_on_change_or_heartbeat(LEDGERS / "self_audit_actions.jsonl", {
        "event": "self_audit_action",
        "timestamp": timestamp,
        "source": SOURCE,
        "action": "bnb_factory_state_v2_generated",
        "status": "completed",
        "report_path": str(REPORTS / "bnb_factory_state_latest.md"),
        "state_path": str(LEDGERS / "bnb_factory_state.json"),
    }, state_key="factory_state_self_audit")
    append_jsonl_on_change_or_heartbeat(LEDGERS / "rule_self_audit.jsonl", {
        "event": "rule_self_audit",
        "timestamp": timestamp,
        "source": SOURCE,
        "rule": "BNB_FACTORY_CANONICAL_STATE_REQUIRED_BEFORE_REPORT",
        "status": "active",
        "state_path": str(LEDGERS / "bnb_factory_state.json"),
    }, state_key="factory_state_rule_self_audit")
    print(json.dumps({
        "ok": True,
        "state_path": str(LEDGERS / "bnb_factory_state.json"),
        "report_path": str(REPORTS / "bnb_factory_state_latest.md"),
        "level": level.get("current_level"),
        "verified_positive": state["verified_positive"],
        "forward_candidate": state["forward_candidate"],
        "live_small_readiness": state["live_small_readiness"],
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
