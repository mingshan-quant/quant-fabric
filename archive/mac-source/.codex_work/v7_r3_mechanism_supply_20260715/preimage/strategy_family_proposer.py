#!/usr/bin/env python3
"""Unified Hypothesis Governor for the BNB research factory.

The governor reconstructs the global trial ledger, seals already-observed
windows as historical diagnostics, derives typed economic failure memory, and
emits at most one bounded orthogonal recipe.  It never dispatches, optimizes,
executes, dry-runs, deploys, or trades.
"""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
CATALOG_PATH = ROOT / "11_packages" / "strategy_family_candidates" / "strategy_family_recipe_catalog.json"
SCHEDULER_PATH = LEDGERS / "strategy_scheduler.json"
RADAR_PATH = LEDGERS / "bnb_exploration_radar_state.json"
MARKET_OPPORTUNITY_PATH = LEDGERS / "multi_asset_factory_state_v7.json"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
FAILURE_MEMORY = LEDGERS / "strategy_failure_memory.json"
FAILURE_MEMORY_LEDGER = LEDGERS / "strategy_failure_memory.jsonl"
SUPPLY_STATE = LEDGERS / "strategy_hypothesis_supply_state.json"
TRIAL_LEDGER = LEDGERS / "research_trial_ledger.jsonl"
TRIAL_STATE = LEDGERS / "research_trial_ledger_state.json"
PROPOSALS = LEDGERS / "strategy_family_proposals.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
HOT_ASSET = "BNB/USDT:USDT"
TERMINAL_PREFIXES = ("COLD_ARCHIVE_", "RESEARCH_VALIDATED_")
DAILY_PROPOSAL_LIMIT = 2
MIN_ORTHOGONALITY = 0.60
TRIAL_READ_LIMIT = 50000
TRIAL_READ_BYTES = 256 * 1024 * 1024
PROPOSAL_READ_LIMIT = 2000
PROPOSAL_READ_BYTES = 16 * 1024 * 1024
FACTORY_TIMEZONE_NAME = "Asia/Shanghai"
FACTORY_TIMEZONE = ZoneInfo(FACTORY_TIMEZONE_NAME)


MECHANISM_GRAMMAR: tuple[dict[str, Any], ...] = (
    {
        "mechanism_id": "cross_asset_residual_momentum_v1",
        "strategy_class": "BNBCrossAssetResidualMomentumV1",
        "family_axis": "cross_asset_residual_momentum",
        "economic_mechanism": "BNB residual momentum after removing the equal-weight BTC/ETH market move",
        "expected_regime": "liquid_market_direction_with_asset_specific_relative_strength",
        "declared_novelty": "btc_eth_beta_residual_event_entry_in_both_futures_directions",
        "hypothesis": (
            "A fresh BNB return residual relative to an equal-weight BTC/ETH futures basket can "
            "separate asset-specific continuation from common market beta and test both directions "
            "without renaming any rejected BNB-only price family."
        ),
        "feature_tags": [
            "dual_direction", "event_entry", "cross_asset_beta", "relative_strength",
            "btc_eth_context", "residual_momentum",
        ],
        "required_market_inputs": ["cross_asset_ohlcv_1h"],
        "data_pairs": ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"],
        "informative_pairs": [
            {"pair": "BTC/USDT:USDT", "timeframe": "1h"},
            {"pair": "ETH/USDT:USDT", "timeframe": "1h"},
        ],
        "information_gain_score": 98,
        "template_id": "cross_asset_residual_momentum_v1",
    },
    {
        "mechanism_id": "realized_volatility_persistence_v1",
        "strategy_class": "BNBRealizedVolatilityPersistenceV1",
        "family_axis": "realized_volatility_persistence",
        "economic_mechanism": "directional return persistence conditioned on a realized-volatility state change",
        "expected_regime": "volatility_expansion_with_directional_persistence",
        "declared_novelty": "realized_volatility_ratio_and_return_persistence_event_entry",
        "hypothesis": (
            "A transition from quiet to expanding realized volatility, combined with signed return "
            "persistence, can isolate a state change not represented by the rejected indicator families."
        ),
        "feature_tags": [
            "dual_direction", "event_entry", "realized_volatility", "return_persistence",
            "volatility_state_change",
        ],
        "required_market_inputs": ["bnb_ohlcv_1h"],
        "data_pairs": ["BNB/USDT:USDT"],
        "informative_pairs": [],
        "information_gain_score": 90,
        "template_id": "realized_volatility_persistence_v1",
    },
    {
        "mechanism_id": "candle_pressure_reversal_v1",
        "strategy_class": "BNBCandlePressureReversalV1",
        "family_axis": "candle_pressure_reversal",
        "economic_mechanism": "failed directional auction inferred from wick/body pressure and volume shock",
        "expected_regime": "liquidity_sweep_then_failed_break",
        "declared_novelty": "wick_body_pressure_reversal_after_volume_shock",
        "hypothesis": (
            "A one-bar liquidity sweep with extreme wick pressure and abnormal volume, followed by "
            "a close back inside the prior range, can test failed auctions without Bollinger or channel reuse."
        ),
        "feature_tags": [
            "dual_direction", "event_entry", "candle_pressure", "volume_shock", "failed_auction",
        ],
        "required_market_inputs": ["bnb_ohlcv_1h"],
        "data_pairs": ["BNB/USDT:USDT"],
        "informative_pairs": [],
        "information_gain_score": 84,
        "template_id": "candle_pressure_reversal_v1",
    },
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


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


def safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_timerange(value: Any) -> tuple[str, str] | None:
    match = re.fullmatch(r"(20\d{6})-(20\d{6})", str(value or ""))
    if not match:
        return None
    left, right = match.groups()
    try:
        start = datetime.strptime(left, "%Y%m%d")
        end = datetime.strptime(right, "%Y%m%d")
    except ValueError:
        return None
    return (left, right) if start < end else None


def trial_result_classification(row: dict[str, Any]) -> str:
    trades = int(row.get("total_trades") or row.get("closed_trades") or 0)
    net = safe_float(
        row.get("net_pnl")
        if row.get("net_pnl") is not None
        else row.get("profit_total_abs")
    )
    profit_factor = safe_float(row.get("profit_factor"))
    if trades <= 0:
        return "NO_SAMPLE"
    if net > 0 and profit_factor > 1.0 and trades < 20:
        return "INCONCLUSIVE_THIN_POSITIVE"
    if net > 0 and profit_factor >= 1.05 and trades >= 20:
        return "DEVELOPMENT_GATE_POSITIVE_NOT_VERIFIED"
    if net <= 0 or profit_factor < 1.0:
        return "ECONOMIC_REJECT"
    return "INCONCLUSIVE_MIXED"


def trial_record(row: dict[str, Any], replicate_index: int) -> dict[str, Any] | None:
    pair = str(row.get("pair") or row.get("hot_asset") or "")
    if "BNB/USDT" not in pair:
        return None
    timerange = str(row.get("timerange") or "")
    parsed = parse_timerange(timerange)
    experiment = {
        "candidate_id": row.get("candidate_id"),
        "strategy": row.get("strategy"),
        "candidate_stage": row.get("candidate_stage") or row.get("research_axis"),
        "timerange": timerange,
        "strategy_artifact_sha256": row.get("strategy_artifact_sha256")
        or row.get("strategy_file_sha256"),
        "parameter_set_id": row.get("parameter_set_id") or row.get("variant"),
        "fee": row.get("fee") or row.get("fee_rate"),
        "slippage_assumption": row.get("slippage_assumption"),
    }
    signature = stable_hash(experiment)
    identity = {
        **experiment,
        "source_task_id": row.get("source_task_id") or row.get("task_id"),
        "evidence_ref": row.get("evidence_ref") or row.get("source_evidence"),
        "canonical_key": row.get("canonical_key"),
    }
    trial_id = stable_hash(identity)
    return {
        "event": "research_trial_observed",
        "schema_version": "research_trial_v1",
        "trial_id": trial_id,
        "experiment_signature": signature,
        "replicate_index": replicate_index,
        "is_replicate": replicate_index > 0,
        "asset": HOT_ASSET,
        **identity,
        "window_class": "historical_diagnostic",
        "observed_window_start": parsed[0] if parsed else None,
        "observed_window_end": parsed[1] if parsed else None,
        "result_classification": trial_result_classification(row),
        "metrics": {
            "total_trades": int(row.get("total_trades") or row.get("closed_trades") or 0),
            "net_after_fee": safe_float(
                row.get("net_pnl")
                if row.get("net_pnl") is not None
                else row.get("profit_total_abs")
            ),
            "profit_factor": safe_float(row.get("profit_factor")),
            "max_drawdown": safe_float(row.get("max_drawdown")),
            "fee": safe_float(row.get("fee") or row.get("fee_estimate")),
        },
        "source_row_sha256": stable_hash(row),
    }


def rebuild_trial_ledger(*, dry_run: bool) -> dict[str, Any]:
    structured = read_jsonl_tail(
        STRUCTURED,
        limit=TRIAL_READ_LIMIT,
        max_bytes=TRIAL_READ_BYTES,
        include_recovered=True,
    )
    existing = read_jsonl_tail(
        TRIAL_LEDGER,
        limit=TRIAL_READ_LIMIT,
        max_bytes=TRIAL_READ_BYTES,
        include_recovered=True,
    )
    known_ids = {
        str(row.get("trial_id") or "") for row in existing.get("records") or []
        if row.get("trial_id")
    }
    signature_counts: dict[str, int] = {}
    records: list[dict[str, Any]] = []
    for row in structured.get("records") or []:
        preliminary = trial_record(row, 0)
        if not preliminary:
            continue
        signature = str(preliminary["experiment_signature"])
        replicate_index = signature_counts.get(signature, 0)
        signature_counts[signature] = replicate_index + 1
        record = trial_record(row, replicate_index)
        if record:
            records.append(record)
    new_records = [row for row in records if row["trial_id"] not in known_ids]
    if not dry_run:
        for row in new_records:
            append_jsonl(TRIAL_LEDGER, {**row, "recorded_at": now_iso()})
    observed_ends = sorted(
        str(row.get("observed_window_end")) for row in records if row.get("observed_window_end")
    )
    classifications: dict[str, int] = {}
    for row in records:
        key = str(row["result_classification"])
        classifications[key] = classifications.get(key, 0) + 1
    state = {
        "event": "research_trial_ledger_state",
        "schema_version": "v1",
        "generated_at": now_iso(),
        "asset": HOT_ASSET,
        "source_path": str(STRUCTURED),
        "source_record_count": len(records),
        "unique_experiment_count": len(signature_counts),
        "replicate_count": sum(max(0, count - 1) for count in signature_counts.values()),
        "new_trial_records": len(new_records),
        "result_classifications": classifications,
        "max_observed_window_end": observed_ends[-1] if observed_ends else None,
        "all_observed_windows_class": "historical_diagnostic",
        "reader": {
            "records_read": len(structured.get("records") or []),
            "parse_errors": len(structured.get("errors") or []),
            "quarantine_records": len(structured.get("quarantined") or []),
        },
        "hard_gate_authority": "none",
        "dry_run": dry_run,
    }
    state["state_fingerprint"] = stable_hash({k: v for k, v in state.items() if k != "generated_at"})
    if not dry_run:
        atomic_json(TRIAL_STATE, state)
    return state


def inferred_feature_tags(row: dict[str, Any]) -> set[str]:
    haystack = " ".join(
        str(row.get(key) or "")
        for key in ("candidate_id", "family_axis", "declared_novelty", "hypothesis")
    ).lower()
    mapping = {
        "ema": "ema_trend",
        "rsi": "rsi",
        "adx": "adx",
        "bollinger": "bollinger",
        "range": "range_reversion",
        "donchian": "channel_breakout",
        "breakout": "breakout",
        "squeeze": "volatility_compression",
        "pullback": "pullback",
        "atr": "atr_normalized",
        "volume": "volume_filter",
        "short": "dual_direction",
        "efficiency": "kaufman_efficiency",
        "aroon": "aroon_recency",
        "money_flow": "money_flow",
        "obv": "obv_slope",
    }
    tags = {tag for token, tag in mapping.items() if token in haystack}
    if "dual_direction" not in tags:
        tags.add("long_only")
    return tags


def mechanism_candidate_id(mechanism: dict[str, Any]) -> str:
    return f"bnb_{str(mechanism['mechanism_id'])}"


def mechanism_blueprints(market_state: dict[str, Any]) -> list[dict[str, Any]]:
    """Compile the reviewed mechanism grammar into deterministic blueprints.

    The grammar is a bounded DSL, not model-authored Python.  Market inputs only
    open or close data gates; they never change the immutable mechanism identity.
    """
    inputs = market_state.get("research_input_state")
    inputs = inputs if isinstance(inputs, dict) else {}
    rows: list[dict[str, Any]] = []
    for mechanism in MECHANISM_GRAMMAR:
        required_inputs = list(mechanism.get("required_market_inputs") or [])
        missing_inputs = [
            name for name in required_inputs
            if not bool((inputs.get(name) or {}).get("ready"))
        ]
        candidate_id = mechanism_candidate_id(mechanism)
        spec_core = {
            "mechanism_id": mechanism["mechanism_id"],
            "family_axis": mechanism["family_axis"],
            "feature_tags": mechanism["feature_tags"],
            "data_pairs": mechanism.get("data_pairs") or [HOT_ASSET],
            "informative_pairs": mechanism.get("informative_pairs") or [],
        }
        rows.append({
            **mechanism,
            "blueprint_id": mechanism["mechanism_id"],
            "candidate_id": candidate_id,
            "artifact_file": f"{mechanism['strategy_class']}.py",
            "renderer": "mechanism_spec_v2",
            "mechanism_spec": spec_core,
            "mechanism_spec_sha256": stable_hash(spec_core),
            "data_gate_passed": not missing_inputs,
            "missing_market_inputs": missing_inputs,
        })
    return rows


def terminal_failure_row(row: dict[str, Any]) -> dict[str, Any]:
    evaluation = ((row.get("evaluations") or {}).get("discovery") or {})
    metrics = evaluation.get("metrics") if isinstance(evaluation.get("metrics"), dict) else {}
    checks = evaluation.get("checks") if isinstance(evaluation.get("checks"), dict) else {}
    reasons: list[str] = []
    if checks:
        reasons = sorted(key for key, passed in checks.items() if passed is False)
    if not reasons and str(row.get("stage") or "").startswith("COLD_ARCHIVE_"):
        reasons = ["terminal_without_structured_gate_detail"]
    trades = int(metrics.get("total_trades") or 0)
    net = safe_float(metrics.get("net_after_fee"))
    profit_factor = safe_float(metrics.get("profit_factor"))
    if trades > 0 and trades < 20 and net > 0 and profit_factor > 1.0:
        classification = "INCONCLUSIVE_THIN_POSITIVE"
    elif net <= 0 or profit_factor < 1.0:
        classification = "ECONOMIC_REJECT"
    else:
        classification = "GATE_REJECT_OTHER"
    evidence_seal = stable_hash({
        "candidate_id": row.get("candidate_id"),
        "artifact_sha256": row.get("artifact_sha256_actual") or row.get("artifact_sha256"),
        "evaluation": evaluation,
    })
    return {
        "candidate_id": row.get("candidate_id"),
        "stage": row.get("stage"),
        "family_axis": row.get("family_axis"),
        "declared_novelty": row.get("declared_novelty"),
        "feature_tags": sorted(inferred_feature_tags(row)),
        "failed_checks": reasons,
        "failure_classification": classification,
        "evidence_seal_sha256": evidence_seal,
        "metrics": {
            "total_trades": int(metrics.get("total_trades") or 0),
            "net_after_fee": safe_float(metrics.get("net_after_fee")),
            "profit_factor": safe_float(metrics.get("profit_factor")),
            "slippage_stress_net": safe_float(metrics.get("slippage_stress_net")),
            "max_drawdown": safe_float(metrics.get("max_drawdown")),
        },
        "evidence_ref": evaluation.get("evidence_ref"),
        "source_task_id": evaluation.get("source_task_id"),
    }


def build_failure_memory(
    candidate_state: dict[str, Any],
    scheduler: dict[str, Any] | None = None,
    radar: dict[str, Any] | None = None,
    trial_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scheduler = scheduler if isinstance(scheduler, dict) else read_json(SCHEDULER_PATH, {})
    radar = radar if isinstance(radar, dict) else read_json(RADAR_PATH, {})
    trial_state = trial_state if isinstance(trial_state, dict) else read_json(TRIAL_STATE, {})
    candidates = candidate_state.get("candidates") if isinstance(candidate_state.get("candidates"), list) else []
    terminal = [
        terminal_failure_row(row) for row in candidates
        if str(row.get("stage") or "").startswith(TERMINAL_PREFIXES)
    ]
    used_tags = sorted({tag for row in terminal for tag in row.get("feature_tags") or []})
    disproved = [row for row in terminal if row.get("failure_classification") == "ECONOMIC_REJECT"]
    inconclusive = [
        row for row in terminal
        if row.get("failure_classification") == "INCONCLUSIVE_THIN_POSITIVE"
    ]
    observed_candidate_ids = {
        str(row.get("candidate_id") or "") for row in candidates
    }
    mechanism_coverage = [
        {
            "mechanism_id": row["mechanism_id"],
            "candidate_id": mechanism_candidate_id(row),
            "observed": mechanism_candidate_id(row) in observed_candidate_ids,
            "feature_tags": row["feature_tags"],
        }
        for row in MECHANISM_GRAMMAR
    ]
    gaps = [
        f"MECHANISM_NOT_PROBED:{row['mechanism_id']}"
        for row in mechanism_coverage if not row["observed"]
    ]
    temporal = ((scheduler.get("bnb_complete_status") or {}).get("temporal_failure_cluster") or {})
    if not temporal:
        temporal = scheduler.get("temporal_failure_cluster") or {}
    failure_clusters = []
    for row in terminal:
        cluster_core = {
            "classification": row.get("failure_classification"),
            "candidate_id": row.get("candidate_id"),
            "family_axis": row.get("family_axis"),
            "failed_checks": row.get("failed_checks") or [],
            "evidence_seal_sha256": row.get("evidence_seal_sha256"),
        }
        failure_clusters.append({
            "cluster_id": f"fc-{stable_hash(cluster_core)[:20]}",
            **cluster_core,
            "confidence": "HIGH" if row.get("evidence_ref") else "MEDIUM",
            "disproved_constraint": (
                "fee_after_candidate_gate"
                if row.get("failure_classification") == "ECONOMIC_REJECT"
                else "sample_thickness_only"
                if row.get("failure_classification") == "INCONCLUSIVE_THIN_POSITIVE"
                else "mixed_gate"
            ),
        })
    if temporal:
        temporal_core = {
            "classification": "TEMPORAL_FAILURE_CLUSTER",
            "state": temporal.get("state"),
            "regime_state": temporal.get("regime_state"),
            "loss_cluster_counts": temporal.get("loss_cluster_counts") or {},
            "source_task_id": temporal.get("source_task_id"),
            "timerange": temporal.get("timerange"),
        }
        failure_clusters.append({
            "cluster_id": f"fc-{stable_hash(temporal_core)[:20]}",
            **temporal_core,
            "confidence": "HIGH" if temporal.get("source_task_id") else "MEDIUM",
            "disproved_constraint": "static_exit_family_without_regime_conditioning",
        })
    core = {
        "schema_version": "strategy_failure_memory_v1",
        "asset": HOT_ASSET,
        "terminal_candidate_count": len(terminal),
        "all_current_candidates_terminal": bool(candidates) and len(terminal) == len(candidates),
        "terminal_candidates": terminal,
        "economic_reject_count": len(disproved),
        "inconclusive_thin_positive_count": len(inconclusive),
        "disproved_candidate_ids": sorted(str(row.get("candidate_id")) for row in disproved),
        "inconclusive_candidate_ids": sorted(str(row.get("candidate_id")) for row in inconclusive),
        "evidence_seals": sorted(str(row.get("evidence_seal_sha256")) for row in terminal),
        "failure_clusters": failure_clusters,
        "used_feature_tags": used_tags,
        "uncovered_axes": gaps,
        "mechanism_coverage": mechanism_coverage,
        "mechanism_grammar_version": "bounded_mechanism_grammar_v2",
        "temporal_failure_cluster": temporal,
        "radar_summary": {
            "discovery_rows": int(radar.get("discovery_rows") or 0),
            "eligible_rows": int(radar.get("eligible_rows") or 0),
            "verified_positive": int(radar.get("verified_positive") or 0),
            "forward_candidate": int(radar.get("forward_candidate") or 0),
        },
        "hard_gates": candidate_state.get("hard_gates") or {},
        "trial_ledger_fingerprint": trial_state.get("state_fingerprint"),
        "global_trial_count": trial_state.get("source_record_count", 0),
        "global_unique_experiment_count": trial_state.get("unique_experiment_count", 0),
        "knowledge_cutoff": trial_state.get("max_observed_window_end"),
    }
    core["memory_fingerprint"] = stable_hash(core)
    return core


def jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def parse_timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def factory_day(reference: datetime | None = None) -> str:
    current = reference or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(FACTORY_TIMEZONE).date().isoformat()


def proposal_count_today(reference: datetime | None = None) -> int:
    result = read_jsonl_tail(
        PROPOSALS,
        limit=PROPOSAL_READ_LIMIT,
        max_bytes=PROPOSAL_READ_BYTES,
    )
    today = factory_day(reference)
    count = 0
    for row in result["records"]:
        if row.get("event") != "strategy_hypothesis_proposal":
            continue
        timestamp = parse_timestamp(row.get("timestamp"))
        if timestamp and timestamp.astimezone(FACTORY_TIMEZONE).date().isoformat() == today:
            count += 1
    return count


def select_blueprint(
    failure_memory: dict[str, Any], candidate_state: dict[str, Any], catalog: dict[str, Any],
    market_state: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    candidates = candidate_state.get("candidates") or []
    existing_ids = {str(row.get("candidate_id") or "") for row in candidates}
    existing_ids.update(str(row.get("candidate_id") or "") for row in catalog.get("recipes") or [])
    prior_tag_sets = [set(row.get("feature_tags") or []) for row in failure_memory.get("terminal_candidates") or []]
    market_state = market_state if isinstance(market_state, dict) else read_json(
        MARKET_OPPORTUNITY_PATH, {}
    )
    scored: list[dict[str, Any]] = []
    for blueprint in mechanism_blueprints(market_state):
        tags = set(blueprint["feature_tags"])
        max_overlap = max((jaccard(tags, prior) for prior in prior_tag_sets), default=0.0)
        orthogonality = round(1.0 - max_overlap, 6)
        covered = [f"MECHANISM_NOT_PROBED:{blueprint['mechanism_id']}"]
        eligible = (
            blueprint["candidate_id"] not in existing_ids
            and blueprint["data_gate_passed"]
            and orthogonality >= MIN_ORTHOGONALITY
        )
        scored.append({
            **blueprint,
            "orthogonality_score": orthogonality,
            "covered_gaps": covered,
            "eligible": eligible,
            "already_observed": blueprint["candidate_id"] in existing_ids,
            "selection_score": int(blueprint["information_gain_score"]),
        })
    eligible_rows = [row for row in scored if row["eligible"]]
    eligible_rows.sort(key=lambda row: (-row["selection_score"], row["blueprint_id"]))
    return (eligible_rows[0] if eligible_rows else None), scored


def sealed_windows(knowledge_cutoff: str) -> dict[str, Any]:
    cutoff = datetime.strptime(knowledge_cutoff, "%Y%m%d")
    oos_start = cutoff + timedelta(days=1)
    oos_end = oos_start + timedelta(days=31)
    return {
        "development": f"20250601-{oos_start.strftime('%Y%m%d')}",
        "sealed_oos": f"{oos_start.strftime('%Y%m%d')}-{oos_end.strftime('%Y%m%d')}",
        "knowledge_cutoff": knowledge_cutoff,
        "oos_not_before": oos_end.strftime("%Y%m%d"),
        "gap_days": 1,
    }


def recipe_from_blueprint(blueprint: dict[str, Any], memory: dict[str, Any]) -> dict[str, Any]:
    fingerprint = str(memory["memory_fingerprint"])
    hypothesis_id = f"hyp-{blueprint['blueprint_id']}-{fingerprint[:12]}"
    windows = sealed_windows(str(memory["knowledge_cutoff"]))
    return {
        "recipe_id": blueprint["candidate_id"],
        "renderer": blueprint.get("renderer") or "mechanism_spec_v2",
        "template_id": blueprint["template_id"],
        "candidate_id": blueprint["candidate_id"],
        "strategy_class": blueprint["strategy_class"],
        "artifact_file": blueprint["artifact_file"],
        "family_axis": blueprint["family_axis"],
        "declared_novelty": blueprint["declared_novelty"],
        "hypothesis": blueprint["hypothesis"],
        "addresses_failure_clusters": [
            "ALL_CURRENT_STRATEGY_FAMILIES_TERMINAL",
            "STATIC_EXIT_FAMILY_4_OF_4_REJECTED",
            "REGIME_CONCENTRATED_OR_UNSTABLE",
        ],
        "source_cluster_ids": sorted(
            str(row.get("cluster_id")) for row in memory.get("failure_clusters") or []
            if row.get("cluster_id")
        ),
        "information_gain_score": blueprint["information_gain_score"],
        "generated_by": "strategy_family_proposer_v2",
        "hypothesis_id": hypothesis_id,
        "feature_tags": blueprint["feature_tags"],
        "orthogonality_score": blueprint["orthogonality_score"],
        "source_gaps": blueprint["covered_gaps"],
        "mechanism_spec": blueprint.get("mechanism_spec") or {},
        "mechanism_spec_sha256": blueprint.get("mechanism_spec_sha256"),
        "data_pairs": blueprint.get("data_pairs") or [HOT_ASSET],
        "informative_pairs": blueprint.get("informative_pairs") or [],
        "required_market_inputs": blueprint.get("required_market_inputs") or [],
        "parent_failure_memory_fingerprint": fingerprint,
        "single_innovation": blueprint["family_axis"],
        "economic_mechanism": blueprint["economic_mechanism"],
        "expected_regime": blueprint["expected_regime"],
        "baseline_lineage_sha256": fingerprint,
        "development_window": windows["development"],
        "sealed_oos_window": windows["sealed_oos"],
        "knowledge_cutoff": windows["knowledge_cutoff"],
        "oos_not_before": windows["oos_not_before"],
        "oos_gap_days": windows["gap_days"],
        "sealed_oos_id": f"sealed-oos-{stable_hash(windows)[:16]}",
        "cost_model": {
            "fee_rate": 0.0005,
            "slippage_rate": 0.0005,
            "funding_and_mark_history": "required_before_verified_gate",
        },
        "explicit_falsifier": (
            "Reject at discovery when fee-after net, profit factor, sample thickness, drawdown, "
            "exit completeness, or slippage-stress gate fails; never tune against sealed OOS."
        ),
        "trial_budget": {"discovery_runs": 1, "sample_expansion_runs": 1, "sealed_oos_runs": 1},
        "resource_budget": {"worker": "local-02", "maximum_concurrent_tasks": 1},
    }


def update_catalog(catalog: dict[str, Any], recipe: dict[str, Any]) -> dict[str, Any]:
    updated = dict(catalog)
    rows = list(catalog.get("recipes") or [])
    if not any(row.get("candidate_id") == recipe["candidate_id"] for row in rows):
        rows.append(recipe)
    updated["recipes"] = rows
    updated["auto_supply"] = {
        "version": "strategy_family_proposer_v2",
        "daily_proposal_limit": DAILY_PROPOSAL_LIMIT,
        "minimum_orthogonality": MIN_ORTHOGONALITY,
        "arbitrary_runtime_code_generation": False,
        "last_hypothesis_id": recipe["hypothesis_id"],
        "last_failure_memory_fingerprint": recipe["parent_failure_memory_fingerprint"],
    }
    return updated


def propose(
    candidate_state: dict[str, Any],
    catalog: dict[str, Any],
    *,
    dry_run: bool = False,
    scheduler: dict[str, Any] | None = None,
    radar: dict[str, Any] | None = None,
    market_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    trial_state = rebuild_trial_ledger(dry_run=dry_run)
    memory = build_failure_memory(
        candidate_state,
        scheduler=scheduler,
        radar=radar,
        trial_state=trial_state,
    )
    previous_memory = read_json(FAILURE_MEMORY, {})
    count_today = proposal_count_today()
    market_state = market_state if isinstance(market_state, dict) else read_json(
        MARKET_OPPORTUNITY_PATH, {}
    )
    selected, scored = select_blueprint(
        memory, candidate_state, catalog, market_state=market_state
    )
    reason = "READY"
    if not memory.get("knowledge_cutoff"):
        selected = None
        reason = "KNOWLEDGE_CUTOFF_UNAVAILABLE"
    elif not memory.get("all_current_candidates_terminal") and candidate_state.get("candidates"):
        selected = None
        reason = "NON_TERMINAL_CANDIDATE_PRESENT"
    elif count_today >= DAILY_PROPOSAL_LIMIT:
        selected = None
        reason = "DAILY_INFORMATION_BUDGET_EXHAUSTED"
    elif not selected:
        pending_data = [
            row for row in scored
            if not row["already_observed"] and row["missing_market_inputs"]
        ]
        if pending_data:
            reason = "MARKET_INPUT_GATE_WAIT"
        elif scored and all(row["already_observed"] for row in scored):
            reason = "MECHANISM_GRAMMAR_EXHAUSTED"
        else:
            reason = "ORTHOGONALITY_GATE_WAIT"
    recipe = recipe_from_blueprint(selected, memory) if selected else None
    state = {
        "event": "strategy_hypothesis_supply_state",
        "schema_version": "v2",
        "generated_at": now_iso(),
        "asset": HOT_ASSET,
        "status": "PROPOSAL_READY" if recipe else "WAIT_WITH_REASON",
        "reason": reason,
        "proposal_count_today": count_today,
        "daily_proposal_limit": DAILY_PROPOSAL_LIMIT,
        "budget_day": factory_day(),
        "budget_timezone": FACTORY_TIMEZONE_NAME,
        "memory_fingerprint": memory["memory_fingerprint"],
        "trial_ledger_fingerprint": trial_state.get("state_fingerprint"),
        "global_trial_count": trial_state.get("source_record_count", 0),
        "global_unique_experiment_count": trial_state.get("unique_experiment_count", 0),
        "knowledge_cutoff": memory.get("knowledge_cutoff"),
        "selected_hypothesis_id": (recipe or {}).get("hypothesis_id"),
        "selected_candidate_id": (recipe or {}).get("candidate_id"),
        "selected_recipe": recipe,
        "blueprint_evaluations": [
            {key: row[key] for key in (
                "blueprint_id", "candidate_id", "eligible", "orthogonality_score",
                "covered_gaps", "selection_score", "data_gate_passed",
                "missing_market_inputs", "mechanism_spec_sha256", "already_observed",
            )}
            for row in scored
        ],
        "policy": {
            "one_open_candidate": True,
            "one_innovation_per_candidate": True,
            "bounded_mechanism_grammar_only": True,
            "mechanism_grammar_version": "v2",
            "arbitrary_runtime_code_generation": False,
            "discovery_cannot_promote": True,
            "hard_gates_untouched": True,
            "observed_windows_are_historical_diagnostic": True,
            "sealed_oos_is_one_shot": True,
        },
        "dry_run": dry_run,
    }
    if dry_run:
        return state
    memory_record = {**memory, "generated_at": state["generated_at"]}
    atomic_json(FAILURE_MEMORY, memory_record)
    atomic_json(SUPPLY_STATE, state)
    if previous_memory.get("memory_fingerprint") != memory["memory_fingerprint"]:
        append_jsonl(FAILURE_MEMORY_LEDGER, {
            "event": "strategy_failure_memory_snapshot",
            "timestamp": state["generated_at"],
            **memory,
        })
    if recipe:
        atomic_json(CATALOG_PATH, update_catalog(catalog, recipe))
        append_jsonl(PROPOSALS, {
            "event": "strategy_hypothesis_proposal",
            "timestamp": state["generated_at"],
            "status": "CATALOGED",
            **recipe,
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
        })
        append_jsonl(SELF_AUDIT, {
            "event": "self_audit_action",
            "timestamp": state["generated_at"],
            "action_id": f"strategy-hypothesis-{recipe['hypothesis_id']}",
            "action_type": "terminal_failure_memory_to_orthogonal_hypothesis",
            "status": "CATALOGED",
            "candidate_id": recipe["candidate_id"],
            "memory_fingerprint": memory["memory_fingerprint"],
            "orthogonality_score": recipe["orthogonality_score"],
            "live_forbidden": True,
        })
    elif reason == "MECHANISM_GRAMMAR_EXHAUSTED":
        signature = stable_hash({"reason": reason, "memory": memory["memory_fingerprint"]})[:16]
        append_jsonl(FAILURES, {
            "event": "failure_pattern_observed",
            "timestamp": state["generated_at"],
            "pattern_id": f"orthogonal_strategy_blueprint_supply_exhausted_{signature}",
            "classification": reason,
            "memory_fingerprint": memory["memory_fingerprint"],
            "immunity_rule": "Do not recycle terminal families; add a reviewed economic mechanism to the bounded grammar before further research dispatch.",
            "live_forbidden": True,
        })
    return state


if __name__ == "__main__":
    state = read_json(LEDGERS / "strategy_family_candidate_state.json", {})
    catalog = read_json(CATALOG_PATH, {"recipes": []})
    print(json.dumps(propose(state, catalog, dry_run=True), ensure_ascii=False, indent=2, sort_keys=True))
