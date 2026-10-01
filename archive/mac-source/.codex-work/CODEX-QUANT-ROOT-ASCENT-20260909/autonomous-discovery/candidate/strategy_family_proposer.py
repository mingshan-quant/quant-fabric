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

from canonical_research_evidence import canonicalize_records
from jsonl_safe_reader import read_jsonl_tail
from research_opportunity_compiler import (
    asset_discovery_readiness,
    failure_memory_rows,
    normalize_typed_mechanism_dag,
    select_failure_conditioned_parents,
    typed_execution_experiment_sha256,
)


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
TOPOLOGY = ROOT / "09_configs" / "quant_fabric_topology_v1.json"
LEDGERS = ROOT / "14_ledgers"
CATALOG_PATH = ROOT / "11_packages" / "strategy_family_candidates" / "strategy_family_recipe_catalog.json"
SCHEDULER_PATH = LEDGERS / "strategy_scheduler.json"
RADAR_PATH = LEDGERS / "bnb_exploration_radar_state.json"
MARKET_OPPORTUNITY_PATH = LEDGERS / "multi_asset_factory_state_v7.json"
OPPORTUNITY_COMPILER_STATE = LEDGERS / "research_opportunity_compiler_state.json"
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
ASSET_UNIVERSE = (
    "BNB/USDT:USDT",
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
)
TERMINAL_PREFIXES = ("COLD_ARCHIVE_", "RESEARCH_VALIDATED_")
PARKED_WAIT_STAGES = frozenset({
    "OOS_SEALED_WAIT_FOR_WINDOW",
    "DISCOVERY_EXTERNAL_MARKET_METADATA_WAIT",
    "OOS_EXTERNAL_MARKET_METADATA_WAIT",
    "OOS_DATA_CONTINUITY_WAIT",
    "BLOCKED_INVALID_ARTIFACT",
})


def active_research_worker() -> str:
    """Keep recipe resource ownership aligned with the canonical topology."""
    try:
        payload = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "worker_pool"
    nodes = payload.get("active_worker_nodes")
    if isinstance(nodes, list):
        for node in nodes:
            if str(node):
                return str(node)
    return "worker_pool"
BASE_DAILY_PROPOSAL_CREDITS = 1
DAILY_PROPOSAL_SAFETY_CEILING = 8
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
    {
        "mechanism_id": "conditional_beta_break_continuation_v1",
        "strategy_class": "BNBConditionalBetaBreakContinuationV1",
        "family_axis": "conditional_beta_break_continuation",
        "economic_mechanism": (
            "BNB conditional beta expansion that persists after aligned BTC and ETH movement"
        ),
        "expected_regime": "btc_eth_directional_alignment_with_bnb_beta_state_shift",
        "declared_novelty": (
            "rolling_beta_shift_event_with_residual_confirmation_and_beta_normalization_exit"
        ),
        "hypothesis": (
            "When BTC and ETH move in the same direction, a statistically unusual shift in "
            "BNB rolling beta plus same-direction residual confirmation may persist long enough "
            "to overcome fees; normalization is an explicit falsifier and exit."
        ),
        "feature_tags": [
            "dual_direction", "event_entry", "conditional_beta", "beta_state_shift",
            "btc_eth_context", "market_consensus", "residual_confirmation",
        ],
        "required_market_inputs": ["cross_asset_ohlcv_1h"],
        "data_pairs": ["BNB/USDT:USDT", "BTC/USDT:USDT", "ETH/USDT:USDT"],
        "informative_pairs": [
            {"pair": "BTC/USDT:USDT", "timeframe": "1h"},
            {"pair": "ETH/USDT:USDT", "timeframe": "1h"},
        ],
        "information_gain_score": 96,
        "template_id": "conditional_beta_break_continuation_v1",
    },
)


# V3 composes reviewed economic primitives instead of adding one Python
# renderer per hypothesis.  Only combinations listed here are executable; the
# proposer never turns model text into code or expands a parameter grid.
MECHANISM_PRIMITIVES_V3: dict[str, dict[str, dict[str, Any]]] = {
    "alpha": {
        "cross_asset_residual": {
            "feature_tags": ["cross_asset_beta", "btc_eth_context", "residual_return"],
            "required_market_inputs": ["cross_asset_ohlcv_1h"],
            "data_pairs": [HOT_ASSET, "BTC/USDT:USDT", "ETH/USDT:USDT"],
        },
        "cross_asset_lead_lag": {
            "feature_tags": ["cross_asset_lead_lag", "btc_eth_context", "relative_timing"],
            "required_market_inputs": ["cross_asset_ohlcv_1h"],
            "data_pairs": [HOT_ASSET, "BTC/USDT:USDT", "ETH/USDT:USDT"],
        },
        "semivariance_imbalance": {
            "feature_tags": ["semivariance", "volatility_asymmetry", "tail_pressure"],
            "required_market_inputs": ["bnb_ohlcv_1h"],
            "data_pairs": [HOT_ASSET],
        },
        "funding_pressure": {
            "feature_tags": [
                "funding_rate",
                "crowding_pressure",
                "derivatives_native",
            ],
            "required_market_inputs": ["bnb_ohlcv_1h", "bnb_funding_1h"],
            "data_pairs": [HOT_ASSET],
            "informative_pairs": [
                {
                    "pair": HOT_ASSET,
                    "timeframe": "1h",
                    "candle_type": "funding_rate",
                }
            ],
        },
    },
    "response": {
        "mean_reversion": {"feature_tags": ["mean_reversion", "response_inversion"]},
        "catch_up": {"feature_tags": ["catch_up", "lead_lag_response"]},
        "shock_reversal": {"feature_tags": ["shock_reversal", "tail_reversal"]},
        "crowding_reversal": {
            "feature_tags": ["crowding_reversal", "funding_contrarian_response"]
        },
    },
    "regime": {
        "residual_extreme_market_neutral": {
            "feature_tags": ["residual_extreme", "market_beta_veto"]
        },
        "btc_eth_directional_alignment": {
            "feature_tags": ["cross_asset_alignment", "market_direction"]
        },
        "volatility_expansion": {
            "feature_tags": ["volatility_expansion", "state_transition"]
        },
        "funding_extreme_with_liquid_price": {
            "feature_tags": ["funding_extreme", "liquidity_gate"]
        },
    },
    "exit": {
        "alpha_zero_cross": {"feature_tags": ["alpha_decay_exit"]},
        "relative_gap_decay": {"feature_tags": ["relative_gap_exit"]},
        "volatility_normalization": {"feature_tags": ["volatility_state_exit"]},
        "funding_normalization": {"feature_tags": ["funding_normalization_exit"]},
    },
}


MECHANISM_COMPOSITIONS_V3: tuple[dict[str, Any], ...] = (
    {
        "composition_id": "cross_asset_residual_reversal_v1",
        "strategy_class": "BNBCrossAssetResidualReversalV1",
        "alpha": "cross_asset_residual",
        "response": "mean_reversion",
        "regime": "residual_extreme_market_neutral",
        "exit": "alpha_zero_cross",
        "economic_mechanism": (
            "BNB-specific residual overshoot mean reversion after removing aligned BTC/ETH beta"
        ),
        "expected_regime": "large_asset_specific_residual_with_bounded_common_market_move",
        "hypothesis": (
            "The near-positive residual-momentum result may be exposing a residual factor rather than "
            "a continuation response.  A one-shot response inversion tests whether large BNB residual "
            "overshoots mean-revert after common BTC/ETH beta is removed."
        ),
        "information_gain_score": 99,
        "failure_conditioned_operator": {
            "operator": "invert_rejected_response",
            "parents": [{
                "alpha": "cross_asset_residual",
                "failure_classifications": ["ECONOMIC_REJECT", "REJECT"],
            }],
        },
        "thresholds": {"residual_z": 1.6, "market_return_cap": 0.06},
    },
    {
        "composition_id": "cross_asset_lead_lag_catchup_v1",
        "strategy_class": "BNBCrossAssetLeadLagCatchupV1",
        "alpha": "cross_asset_lead_lag",
        "response": "catch_up",
        "regime": "btc_eth_directional_alignment",
        "exit": "relative_gap_decay",
        "economic_mechanism": (
            "BNB catch-up response to a jointly aligned BTC/ETH move that BNB has not yet matched"
        ),
        "expected_regime": "aligned_btc_eth_direction_with_temporary_bnb_response_lag",
        "hypothesis": (
            "When BTC and ETH move together but BNB lags the common move, the relative timing gap may "
            "close before the market impulse decays; this is distinct from residual momentum."
        ),
        "information_gain_score": 95,
        "failure_conditioned_operator": {
            "operator": "change_timing_of_rejected_cross_asset_signal",
            "parents": [{
                "alpha": "cross_asset_residual",
                "failure_classifications": ["ECONOMIC_REJECT", "REJECT"],
            }],
        },
        "thresholds": {"lead_gap_z": 1.5, "minimum_market_return": 0.006},
    },
    {
        "composition_id": "semivariance_shock_reversal_v1",
        "strategy_class": "BNBSemivarianceShockReversalV1",
        "alpha": "semivariance_imbalance",
        "response": "shock_reversal",
        "regime": "volatility_expansion",
        "exit": "volatility_normalization",
        "economic_mechanism": (
            "directional reversal after one-sided realized semivariance becomes extreme and normalizes"
        ),
        "expected_regime": "one_sided_tail_pressure_during_realized_volatility_expansion",
        "hypothesis": (
            "The rejected realized-volatility continuation response does not falsify an asymmetric "
            "tail-pressure reversal.  Separating upside and downside semivariance tests that response."
        ),
        "information_gain_score": 91,
        "failure_conditioned_operator": {
            "operator": "split_and_invert_rejected_volatility_response",
            "parents": [{
                "alpha": "realized_volatility",
                "failure_classifications": ["ECONOMIC_REJECT", "REJECT"],
            }],
        },
        "thresholds": {"semivariance_ratio": 1.9, "rv_ratio": 1.2},
    },
    {
        "composition_id": "funding_crowding_reversal_v1",
        "strategy_class": "BNBFundingCrowdingReversalV1",
        "alpha": "funding_pressure",
        "response": "crowding_reversal",
        "regime": "funding_extreme_with_liquid_price",
        "exit": "funding_normalization",
        "economic_mechanism": (
            "contrarian BNB response after persistent futures funding crowding "
            "reaches an extreme and then normalizes"
        ),
        "expected_regime": (
            "liquid BNB perpetual market with statistically extreme funding pressure"
        ),
        "hypothesis": (
            "Extreme positive or negative BNB perpetual funding can identify crowded "
            "positioning whose unwind produces a fee-after contrarian response. "
            "The one-shot experiment exits when funding pressure normalizes."
        ),
        "information_gain_score": 98,
        "thresholds": {
            "funding_z": 1.5,
            "minimum_abs_funding": 0.00003,
            "exit_z": 0.25,
        },
    },
)


LEGACY_MECHANISM_DIMENSIONS: dict[str, dict[str, str]] = {
    "cross_asset_residual_momentum_v1": {
        "alpha": "cross_asset_residual",
        "response": "continuation",
        "regime": "market_direction",
        "exit": "alpha_zero_cross",
    },
    "realized_volatility_persistence_v1": {
        "alpha": "realized_volatility",
        "response": "continuation",
        "regime": "volatility_expansion",
        "exit": "persistence_failure",
    },
    "candle_pressure_reversal_v1": {
        "alpha": "candle_pressure",
        "response": "reversal",
        "regime": "volume_shock",
        "exit": "mean_target",
    },
    "conditional_beta_break_continuation_v1": {
        "alpha": "conditional_beta_shift",
        "response": "continuation",
        "regime": "btc_eth_directional_alignment",
        "exit": "beta_normalization",
    },
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def asset_symbol(asset: str) -> str:
    return str(asset).split("/", 1)[0].upper()


def asset_slug(asset: str) -> str:
    return asset_symbol(asset).lower()


def asset_input_key(asset: str) -> str:
    return f"{asset_slug(asset)}_ohlcv_1h"


def strategy_class_for_asset(base_class: str, asset: str) -> str:
    prefix = asset_symbol(asset)
    return re.sub(r"^(BNB|BTC|ETH)", prefix, str(base_class), count=1)


def select_research_asset(
    market_state: dict[str, Any], candidate_state: dict[str, Any]
) -> str:
    """Choose one evidence-starved executable asset without changing HOT ownership."""
    # The typed compiler is the current opportunity selector.  Its selected
    # card must drive the materialization lane; independently choosing a warm
    # asset here made a valid BTC selection invisible to the frontend while a
    # BNB fallback reported an unrelated market-input wait.
    opportunity_state = read_json(OPPORTUNITY_COMPILER_STATE, {})
    selected_ids = set(
        str(value)
        for value in opportunity_state.get("selected_opportunity_ids") or []
    )
    for card in opportunity_state.get("cards") or []:
        if not isinstance(card, dict) or card.get("eligible") is not True:
            continue
        if not (
            card.get("selected") is True
            or str(card.get("opportunity_id") or "") in selected_ids
        ):
            continue
        selected_asset = str(
            card.get("execution_asset")
            or card.get("hot_asset")
            or HOT_ASSET
        )
        if selected_asset in ASSET_UNIVERSE:
            return selected_asset
    roles = market_state.get("asset_roles")
    roles = roles if isinstance(roles, dict) else {}
    candidates = candidate_state.get("candidates")
    candidates = candidates if isinstance(candidates, list) else []
    candidate_counts: dict[str, int] = {}
    blocked_assets: set[str] = set()
    for row in candidates:
        if not isinstance(row, dict):
            continue
        asset = str(
            row.get("execution_asset") or row.get("hot_asset") or HOT_ASSET
        )
        candidate_counts[asset] = candidate_counts.get(asset, 0) + 1
        stage = str(row.get("stage") or "")
        if (
            not stage.startswith(TERMINAL_PREFIXES)
            and stage not in PARKED_WAIT_STAGES
        ):
            blocked_assets.add(asset)
    warm: list[tuple[int, int, float, str]] = []
    for asset in ASSET_UNIVERSE:
        if asset == HOT_ASSET or asset in blocked_assets:
            continue
        role = roles.get(asset)
        role = role if isinstance(role, dict) else {}
        identity = role.get("identity")
        identity = identity if isinstance(identity, dict) else {}
        profile = role.get("evidence_profile")
        profile = profile if isinstance(profile, dict) else {}
        readiness = asset_discovery_readiness(market_state, asset)
        if (
            role.get("role") == "WARM_CHALLENGER"
            and identity.get("identity_ok") is True
            and readiness.get("ready") is True
            and candidate_counts.get(asset, 0) < 2
        ):
            warm.append(
                (
                    candidate_counts.get(asset, 0),
                    int(profile.get("independent_rows_bounded") or 0),
                    -float(role.get("role_score") or 0),
                    asset,
                )
            )
    return sorted(warm)[0][3] if warm else HOT_ASSET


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


def append_failure_once(payload: dict[str, Any]) -> bool:
    """Append one failure state transition, not one copy per daemon tick."""
    pattern_id = str(payload.get("pattern_id") or "")
    memory_fingerprint = str(payload.get("memory_fingerprint") or "")
    recent = read_jsonl_tail(FAILURES, limit=5000, max_bytes=16 * 1024 * 1024)
    duplicate = any(
        str(row.get("pattern_id") or "") == pattern_id
        and str(row.get("memory_fingerprint") or "") == memory_fingerprint
        for row in recent.get("records") or []
    )
    if duplicate:
        return False
    append_jsonl(FAILURES, payload)
    return True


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
    continuity = row.get("data_continuity_gate")
    if isinstance(continuity, dict) and continuity.get("passed") is False:
        return "INCONCLUSIVE_DATA_CONTINUITY"
    if row.get("eligible_for_current_control_plane") is False:
        return "SUPERSEDED_DATA_SNAPSHOT"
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


def trial_experiment_type(row: dict[str, Any]) -> str:
    """Classify an execution without inflating economic mechanism thickness."""
    declared = str(row.get("experiment_type") or "").upper()
    if declared in {
        "MECHANISM", "PARAMETER", "COST_SENSITIVITY", "DATA_REPAIR",
        "ASSET_REPLICATION", "VALIDATION_WINDOW",
    }:
        return declared
    axis = " ".join(
        str(row.get(key) or "")
        for key in ("research_axis", "candidate_stage", "task_type")
    ).lower()
    if "fee_sens" in axis or "fee_matrix" in axis:
        return "COST_SENSITIVITY"
    if any(marker in axis for marker in ("continuity", "backfill", "data_repair")):
        return "DATA_REPAIR"
    if row.get("parameter_set_id") or row.get("variant"):
        return "PARAMETER"
    if str(row.get("evidence_independence_class") or "").startswith(
        "ASSET_TRANSFER_REPLICATION"
    ):
        return "ASSET_REPLICATION"
    if any(
        marker in axis
        for marker in ("oos", "walk_forward", "lookahead", "recursive", "validation")
    ):
        return "VALIDATION_WINDOW"
    if row.get("semantic_lineage_sha256") or row.get("candidate_id"):
        return "MECHANISM"
    return "LEGACY_UNCLASSIFIED"


def trial_record(row: dict[str, Any], replicate_index: int) -> dict[str, Any] | None:
    pair = str(row.get("pair") or row.get("hot_asset") or "")
    if pair not in ASSET_UNIVERSE:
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
    if pair != HOT_ASSET:
        experiment["asset"] = pair
    signature = stable_hash(experiment)
    semantic_lineage = str(row.get("semantic_lineage_sha256") or "")
    mechanism_family = str(
        row.get("mechanism_family_lineage_sha256")
        or semantic_lineage
        or row.get("candidate_id")
        or ""
    )
    experiment_type = trial_experiment_type(row)
    identity = {
        "projection_schema": "research_trial_v2",
        **experiment,
        "canonical_execution_id": row.get("canonical_execution_id"),
    }
    trial_id = stable_hash(identity)
    return {
        "event": "research_trial_observed",
        "schema_version": "research_trial_v2",
        "trial_id": trial_id,
        "experiment_signature": signature,
        "replicate_index": replicate_index,
        "is_replicate": replicate_index > 0,
        "experiment_type": experiment_type,
        "independent_mechanism_increment": bool(
            experiment_type == "MECHANISM" and mechanism_family
        ),
        "semantic_lineage_sha256": semantic_lineage or None,
        "mechanism_family_lineage_sha256": mechanism_family or None,
        "evidence_independence_class": row.get("evidence_independence_class"),
        "multiplicity_family_id": row.get("multiplicity_family_id"),
        "asset": pair,
        **identity,
        "source_task_id": row.get("source_task_id") or row.get("task_id"),
        "evidence_ref": row.get("evidence_ref") or row.get("source_evidence"),
        "canonical_observed_at": row.get("canonical_observed_at"),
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
    projection = canonicalize_records(structured.get("records") or [])
    canonical_rows = projection.get("records") or []
    signature_counts: dict[str, int] = {}
    records: list[dict[str, Any]] = []
    for row in canonical_rows:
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
    asset_counts: dict[str, int] = {}
    experiment_type_counts: dict[str, int] = {}
    mechanism_families: set[str] = set()
    family_execution_counts: dict[str, int] = {}
    for row in records:
        key = str(row["result_classification"])
        classifications[key] = classifications.get(key, 0) + 1
        asset = str(row.get("asset") or "")
        asset_counts[asset] = asset_counts.get(asset, 0) + 1
        experiment_type = str(row.get("experiment_type") or "LEGACY_UNCLASSIFIED")
        experiment_type_counts[experiment_type] = (
            experiment_type_counts.get(experiment_type, 0) + 1
        )
        family = str(row.get("mechanism_family_lineage_sha256") or "")
        if family and experiment_type == "MECHANISM":
            mechanism_families.add(family)
            family_execution_counts[family] = family_execution_counts.get(family, 0) + 1
    independent_mechanism_count = len(mechanism_families)
    execution_density = (
        round(len(records) / independent_mechanism_count, 6)
        if independent_mechanism_count else None
    )
    state = {
        "event": "research_trial_ledger_state",
        "schema_version": "v2",
        "generated_at": now_iso(),
        "asset_scope": list(ASSET_UNIVERSE),
        "asset_record_counts": asset_counts,
        "source_path": str(STRUCTURED),
        "source_record_count": len(records),
        "trial_eligible_execution_count": len(records),
        "canonical_execution_count": int(
            (projection.get("stats") or {}).get("canonical_execution_count")
            or 0
        ),
        "trade_producing_execution_count": int(
            (projection.get("stats") or {}).get(
                "trade_producing_execution_count"
            )
            or 0
        ),
        "zero_trade_execution_count": int(
            (projection.get("stats") or {}).get("zero_trade_execution_count")
            or 0
        ),
        "trade_count_unknown_execution_count": int(
            (projection.get("stats") or {}).get(
                "trade_count_unknown_execution_count"
            )
            or 0
        ),
        "execution_trade_count_identity_pass": bool(
            (projection.get("stats") or {}).get(
                "execution_trade_count_identity_pass"
            )
        ),
        "canonical_record_count": int(
            (projection.get("stats") or {}).get("canonical_record_count")
            or 0
        ),
        "non_execution_envelope_count": int(
            (projection.get("stats") or {}).get(
                "non_execution_envelope_count"
            )
            or 0
        ),
        "raw_structured_record_count": int(
            (projection.get("stats") or {}).get("raw_record_count") or 0
        ),
        "superseded_record_count": int(
            (projection.get("stats") or {}).get("superseded_record_count")
            or 0
        ),
        "duplicate_execution_snapshot_count": int(
            (projection.get("stats") or {}).get(
                "duplicate_execution_snapshot_count"
            )
            or 0
        ),
        "classification_identity_pass": bool(
            (projection.get("stats") or {}).get(
                "classification_identity_pass"
            )
        ),
        "duplicate_or_repair_rows_excluded": int(
            (projection.get("stats") or {}).get(
                "duplicate_or_repair_rows_removed"
            )
            or 0
        ),
        "unique_experiment_count": len(signature_counts),
        "replicate_count": sum(max(0, count - 1) for count in signature_counts.values()),
        "experiment_type_counts": experiment_type_counts,
        "independent_mechanism_count": independent_mechanism_count,
        "executions_per_independent_mechanism": execution_density,
        "mechanism_family_execution_counts": family_execution_counts,
        "multiple_testing_governance": {
            "attempt_count_preserved": len(records),
            "independent_mechanism_count": independent_mechanism_count,
            "parameter_cost_data_repair_replication_inflate_mechanism_count": False,
            "deflated_sharpe_ratio": "INSUFFICIENT_RETURN_SERIES",
            "probability_of_backtest_overfitting": "INSUFFICIENT_DESIGN",
            "verified_gate_effect": "BLOCK_UNTIL_INDEPENDENT_RETURN_SERIES_AND_PREDECLARED_VALIDATION",
        },
        "new_trial_records": len(new_records),
        "result_classifications": classifications,
        "max_observed_window_end": observed_ends[-1] if observed_ends else None,
        "all_observed_windows_class": "historical_diagnostic",
        "reader": {
            "records_read": len(structured.get("records") or []),
            "parse_errors": len(structured.get("errors") or []),
            "quarantine_records": len(structured.get("quarantined") or []),
        },
        "canonical_projection": projection.get("stats") or {},
        "hard_gate_authority": "none",
        "dry_run": dry_run,
    }
    state["state_fingerprint"] = stable_hash({k: v for k, v in state.items() if k != "generated_at"})
    if not dry_run:
        atomic_json(TRIAL_STATE, state)
    return state


def inferred_feature_tags(row: dict[str, Any]) -> set[str]:
    declared = row.get("feature_tags")
    declared_tags = {
        str(tag) for tag in (declared if isinstance(declared, list) else [])
        if isinstance(tag, str) and tag
    }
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
    tags = declared_tags | {tag for token, tag in mapping.items() if token in haystack}
    if "dual_direction" not in tags and "long_only" not in tags:
        tags.add("long_only")
    return tags


def mechanism_dimensions(row: dict[str, Any]) -> dict[str, str]:
    spec = row.get("mechanism_spec")
    spec = spec if isinstance(spec, dict) else {}
    dimensions = spec.get("dimensions")
    if isinstance(dimensions, dict):
        normalized = {
            key: str(dimensions.get(key) or "")
            for key in ("alpha", "response", "regime", "exit")
        }
        if all(normalized.values()):
            return normalized
    mechanism_id = str(spec.get("mechanism_id") or "")
    return dict(LEGACY_MECHANISM_DIMENSIONS.get(mechanism_id) or {})


def semantic_lineage_sha256(
    dimensions: dict[str, str],
    data_pairs: list[str],
    asset: str = HOT_ASSET,
) -> str:
    return stable_hash({
        "asset": asset,
        "timeframe": "1h",
        "dimensions": dimensions,
        "data_pairs": sorted(data_pairs),
    })


def mechanism_family_lineage_sha256(
    dimensions: dict[str, str], typed_dag: dict[str, Any] | None = None
) -> str:
    """Cross-asset mechanism identity; asset instances are evidence replications."""
    if typed_dag:
        normalized = normalize_typed_mechanism_dag(typed_dag)
        return stable_hash({
            "identity_version": "typed_mechanism_identity_v1",
            "market_type": "binance_usdm_futures_perpetual",
            "timeframe": "1h",
            "typed_mechanism_dag_sha256": stable_hash(normalized),
        })
    return stable_hash({
        "market_type": "binance_usdm_futures_perpetual",
        "timeframe": "1h",
        "dimensions": dimensions,
    })


def mechanism_candidate_id(
    mechanism: dict[str, Any], asset: str = HOT_ASSET
) -> str:
    return f"{asset_slug(asset)}_{str(mechanism['mechanism_id'])}"


def compiler_blueprints_for_asset(target_asset: str) -> list[dict[str, Any]]:
    """Project typed compiler cards into exactly their execution-asset lane."""
    opportunity_state = read_json(OPPORTUNITY_COMPILER_STATE, {})
    rows: list[dict[str, Any]] = []
    for card in opportunity_state.get("cards") or []:
        if not isinstance(card, dict):
            continue
        execution_asset = str(
            card.get("execution_asset")
            or card.get("hot_asset")
            or HOT_ASSET
        )
        if execution_asset != target_asset:
            continue
        blocked_reasons = [
            str(value) for value in card.get("blocked_reasons") or [] if value
        ]
        rows.append(
            {
                **card,
                "execution_asset": execution_asset,
                "mechanism_dimensions": (
                    (card.get("mechanism_spec") or {}).get("dimensions") or {}
                ),
                "data_gate_passed": bool(card.get("data_gate_passed")),
                "event_thickness_gate_passed": bool(
                    card.get("event_thickness_gate_passed")
                ),
                "failure_condition_gate_passed": bool(
                    card.get("failure_condition_gate_passed")
                ),
                "compiler_eligible": bool(card.get("eligible")),
                "missing_prerequisites": blocked_reasons,
                "missing_market_inputs": card.get("missing_market_inputs") or [],
                "information_gain_score": int(
                    card.get("information_gain_score") or 0
                ),
            }
        )
    return rows


def compiler_superseded_candidate_ids() -> set[str]:
    """Candidates whose immutable trial memory has already consumed the run."""
    opportunity_state = read_json(OPPORTUNITY_COMPILER_STATE, {})
    terminal_markers = {
        "candidate_economic_trial_observed",
        "mechanism_family_trial_budget_exhausted",
    }
    return {
        str(card.get("candidate_id") or "")
        for card in opportunity_state.get("cards") or []
        if isinstance(card, dict)
        and card.get("candidate_id")
        and terminal_markers.intersection(
            str(value) for value in card.get("blocked_reasons") or []
        )
    }


def mechanism_blueprints(
    market_state: dict[str, Any],
    target_asset: str = HOT_ASSET,
) -> list[dict[str, Any]]:
    """Compile the reviewed mechanism grammar into deterministic blueprints.

    The grammar is a bounded DSL, not model-authored Python.  Market inputs only
    open or close data gates; they never change the immutable mechanism identity.
    """
    inputs = market_state.get("research_input_state")
    inputs = inputs if isinstance(inputs, dict) else {}
    rows: list[dict[str, Any]] = []
    for mechanism in MECHANISM_GRAMMAR:
        if (
            target_asset != HOT_ASSET
            and "cross_asset_ohlcv_1h"
            in set(mechanism.get("required_market_inputs") or [])
        ):
            continue
        asset_native = target_asset != HOT_ASSET
        required_inputs = (
            [asset_input_key(target_asset)]
            if asset_native
            else list(mechanism.get("required_market_inputs") or [])
        )
        missing_inputs = [
            name for name in required_inputs
            if not bool((inputs.get(name) or {}).get("ready"))
        ]
        candidate_id = mechanism_candidate_id(mechanism, target_asset)
        strategy_class = strategy_class_for_asset(
            str(mechanism["strategy_class"]), target_asset
        )
        data_pairs = (
            [target_asset]
            if asset_native
            else list(mechanism.get("data_pairs") or [HOT_ASSET])
        )
        informative_pairs = (
            []
            if asset_native
            else list(mechanism.get("informative_pairs") or [])
        )
        spec_core = {
            "mechanism_id": mechanism["mechanism_id"],
            "family_axis": mechanism["family_axis"],
            "feature_tags": mechanism["feature_tags"],
            "execution_asset": target_asset,
            "data_pairs": data_pairs,
            "informative_pairs": informative_pairs,
        }
        dimensions = dict(LEGACY_MECHANISM_DIMENSIONS.get(mechanism["mechanism_id"]) or {})
        semantic_sha = semantic_lineage_sha256(
            dimensions, list(spec_core["data_pairs"]), target_asset
        ) if dimensions else ""
        family_sha = (
            mechanism_family_lineage_sha256(dimensions) if dimensions else ""
        )
        rows.append({
            **mechanism,
            "execution_asset": target_asset,
            "strategy_class": strategy_class,
            "required_market_inputs": required_inputs,
            "data_pairs": data_pairs,
            "informative_pairs": informative_pairs,
            "economic_mechanism": str(mechanism["economic_mechanism"]).replace(
                "BNB", asset_symbol(target_asset)
            ),
            "hypothesis": str(mechanism["hypothesis"]).replace(
                "BNB", asset_symbol(target_asset)
            ),
            "blueprint_id": mechanism["mechanism_id"],
            "candidate_id": candidate_id,
            "artifact_file": f"{strategy_class}.py",
            "renderer": "mechanism_spec_v2",
            "generated_by": "strategy_family_proposer_v2",
            "mechanism_spec": spec_core,
            "mechanism_spec_sha256": stable_hash(spec_core),
            "mechanism_dimensions": dimensions,
            "semantic_lineage_sha256": semantic_sha,
            "mechanism_family_lineage_sha256": family_sha,
            "evidence_independence_class": (
                "ASSET_TRANSFER_REPLICATION_NOT_NEW_MECHANISM"
                if asset_native
                else "ORIGIN_ASSET_MECHANISM"
            ),
            "replication_of_candidate_id": (
                mechanism_candidate_id(mechanism, HOT_ASSET)
                if asset_native
                else None
            ),
            "data_gate_passed": not missing_inputs,
            "missing_market_inputs": missing_inputs,
            "missing_prerequisites": [],
        })
    if target_asset != HOT_ASSET:
        rows.extend(compiler_blueprints_for_asset(target_asset))
        return rows
    candidate_snapshot = read_json(
        ROOT / "14_ledgers" / "strategy_family_candidate_state.json", {}
    )
    shared_failure_rows = failure_memory_rows(
        read_json(FAILURE_MEMORY, {}), candidate_snapshot
    )
    for composition in MECHANISM_COMPOSITIONS_V3:
        dimensions = {
            key: str(composition[key])
            for key in ("alpha", "response", "regime", "exit")
        }
        primitive_rows = [
            MECHANISM_PRIMITIVES_V3[key][value]
            for key, value in dimensions.items()
        ]
        required_inputs = sorted({
            str(name)
            for primitive in primitive_rows
            for name in primitive.get("required_market_inputs") or []
        })
        data_pairs = list(dict.fromkeys(
            pair
            for primitive in primitive_rows
            for pair in primitive.get("data_pairs") or []
        )) or [HOT_ASSET]
        informative_pairs: list[dict[str, Any]] = []
        for pair in data_pairs:
            if pair != HOT_ASSET:
                informative_pairs.append({"pair": pair, "timeframe": "1h"})
        for primitive in primitive_rows:
            for informative in primitive.get("informative_pairs") or []:
                if not isinstance(informative, dict):
                    continue
                normalized = {
                    key: informative[key]
                    for key in ("pair", "timeframe", "candle_type")
                    if informative.get(key)
                }
                if normalized and normalized not in informative_pairs:
                    informative_pairs.append(normalized)
        feature_tags = sorted({
            "dual_direction", "event_entry", "compositional_mechanism_v3",
            *(
                str(tag)
                for primitive in primitive_rows
                for tag in primitive.get("feature_tags") or []
            ),
        })
        missing_inputs = [
            name for name in required_inputs
            if not bool((inputs.get(name) or {}).get("ready"))
        ]
        parent_failure_proof, missing_prerequisites = (
            select_failure_conditioned_parents(
                composition, shared_failure_rows
            )
        )
        parent_candidate_ids = sorted(
            str(row.get("candidate_id") or "")
            for row in parent_failure_proof if row.get("candidate_id")
        )
        semantic_sha = semantic_lineage_sha256(dimensions, data_pairs)
        mechanism_id = str(composition["composition_id"])
        spec_core = {
            "mechanism_id": mechanism_id,
            "grammar_version": "bounded_compositional_mechanism_v3",
            "dimensions": dimensions,
            "thresholds": composition.get("thresholds") or {},
            "feature_tags": feature_tags,
            "data_pairs": data_pairs,
            "informative_pairs": informative_pairs,
            "semantic_lineage_sha256": semantic_sha,
            "failure_conditioned_operator": composition.get(
                "failure_conditioned_operator"
            ),
            "parent_candidate_ids": parent_candidate_ids,
        }
        rows.append({
            **composition,
            "mechanism_id": mechanism_id,
            "execution_asset": target_asset,
            "family_axis": mechanism_id.rsplit("_v1", 1)[0],
            "declared_novelty": "__".join(dimensions.values()),
            "feature_tags": feature_tags,
            "required_market_inputs": required_inputs,
            "data_pairs": data_pairs,
            "informative_pairs": informative_pairs,
            "template_id": mechanism_id,
            "blueprint_id": mechanism_id,
            "candidate_id": mechanism_candidate_id({"mechanism_id": mechanism_id}),
            "artifact_file": f"{composition['strategy_class']}.py",
            "renderer": "mechanism_composition_v3",
            "generated_by": "strategy_family_proposer_v3",
            "mechanism_spec": spec_core,
            "mechanism_spec_sha256": stable_hash(spec_core),
            "mechanism_dimensions": dimensions,
            "semantic_lineage_sha256": semantic_sha,
            "failure_conditioned_operator": composition.get(
                "failure_conditioned_operator"
            ),
            "parent_candidate_ids": parent_candidate_ids,
            "parent_failure_proof": parent_failure_proof,
            "data_gate_passed": not missing_inputs and not missing_prerequisites,
            "missing_market_inputs": missing_inputs,
            "missing_prerequisites": missing_prerequisites,
        })
    rows.extend(compiler_blueprints_for_asset(target_asset))
    return rows


def terminal_failure_row(row: dict[str, Any]) -> dict[str, Any]:
    asset = str(row.get("hot_asset") or HOT_ASSET)
    evaluation = ((row.get("evaluations") or {}).get("discovery") or {})
    historical_identity = (
        row.get("historical_observation_identity")
        if isinstance(row.get("historical_observation_identity"), dict)
        else {}
    )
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
    if checks.get("data_continuity") is False:
        classification = "INCONCLUSIVE_DATA_CONTINUITY"
    elif trades > 0 and trades < 20 and net > 0 and profit_factor > 1.0:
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
    dimensions = mechanism_dimensions(row)
    requirements = row.get("data_requirements")
    requirements = requirements if isinstance(requirements, dict) else {}
    data_pairs = list(requirements.get("data_pairs") or [HOT_ASSET])
    semantic_sha = str(
        historical_identity.get("semantic_lineage_sha256")
        or row.get("semantic_lineage_sha256")
        or ""
    )
    if not semantic_sha and dimensions:
        semantic_sha = semantic_lineage_sha256(dimensions, data_pairs, asset)
    return {
        "asset": asset,
        "execution_asset": str(
            historical_identity.get("asset")
            or row.get("execution_asset")
            or asset
        ),
        "candidate_id": row.get("candidate_id"),
        "stage": row.get("stage"),
        "family_axis": row.get("family_axis"),
        "declared_novelty": row.get("declared_novelty"),
        "feature_tags": sorted(inferred_feature_tags(row)),
        "mechanism_dimensions": dimensions,
        "semantic_lineage_sha256": semantic_sha,
        "mechanism_family_lineage_sha256": str(
            historical_identity.get("mechanism_family_lineage_sha256")
            or row.get("mechanism_family_lineage_sha256")
            or ""
        ),
        "asset_instance_sha256": str(
            historical_identity.get("asset_instance_sha256")
            or row.get("asset_instance_sha256")
            or row.get("semantic_lineage_sha256")
            or ""
        ),
        "experiment_type": row.get("experiment_type") or "MECHANISM",
        "evidence_independence_class": row.get("evidence_independence_class"),
        "replication_of_candidate_id": row.get("replication_of_candidate_id"),
        "typed_mechanism_dag": row.get("typed_mechanism_dag") or (
            row.get("mechanism_spec") or {}
        ).get("typed_mechanism_dag") or {},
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
    target_asset: str = HOT_ASSET,
) -> dict[str, Any]:
    scheduler = scheduler if isinstance(scheduler, dict) else read_json(SCHEDULER_PATH, {})
    radar = radar if isinstance(radar, dict) else read_json(RADAR_PATH, {})
    trial_state = trial_state if isinstance(trial_state, dict) else read_json(TRIAL_STATE, {})
    all_candidates = (
        candidate_state.get("candidates")
        if isinstance(candidate_state.get("candidates"), list)
        else []
    )
    candidates = [
        row
        for row in all_candidates
        if str(row.get("hot_asset") or HOT_ASSET) == target_asset
    ]
    compiler_superseded = compiler_superseded_candidate_ids()
    terminal = [
        terminal_failure_row(row) for row in candidates
        if str(row.get("stage") or "").startswith(TERMINAL_PREFIXES)
    ]
    parked = [
        {
            "candidate_id": row.get("candidate_id"),
            "stage": row.get("stage"),
            "candidate_stage": row.get("candidate_stage"),
            "semantic_lineage_sha256": row.get("semantic_lineage_sha256"),
            "sealed_oos_window": row.get("sealed_oos_window"),
            "dispatch_ready": bool(row.get("dispatch_ready")),
        }
        for row in candidates
        if str(row.get("stage") or "") in PARKED_WAIT_STAGES
    ]
    candidate_blocking = [
        {
            "candidate_id": row.get("candidate_id"),
            "stage": row.get("stage"),
            "candidate_stage": row.get("candidate_stage"),
            "dispatch_ready": bool(row.get("dispatch_ready")),
        }
        for row in candidates
        if not str(row.get("stage") or "").startswith(TERMINAL_PREFIXES)
        and str(row.get("stage") or "") not in PARKED_WAIT_STAGES
        and str(row.get("candidate_id") or "") not in compiler_superseded
    ]
    execution_blocking = [
        row for row in candidate_blocking
        if any(
            marker in str(row.get("stage") or "")
            for marker in ("_ACTIVE", "_AWAITING_EVIDENCE")
        )
    ]
    repair_ready = [
        row for row in candidate_blocking if row.get("dispatch_ready") is True
    ]
    repair_required = [
        row for row in candidate_blocking
        if "ENGINEERING_REPAIR" in str(row.get("stage") or "")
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
    market_state = read_json(MARKET_OPPORTUNITY_PATH, {})
    reviewed_blueprints = mechanism_blueprints(market_state, target_asset)
    mechanism_coverage = [
        {
            "mechanism_id": row["mechanism_id"],
            "candidate_id": row["candidate_id"],
            "observed": row["candidate_id"] in observed_candidate_ids,
            "feature_tags": row["feature_tags"],
            "grammar_version": (
                "v3"
                if row.get("generated_by") == "strategy_family_proposer_v3"
                else str((row.get("mechanism_spec") or {}).get("grammar_version") or "v2")
            ),
            "semantic_lineage_sha256": row.get("semantic_lineage_sha256"),
        }
        for row in reviewed_blueprints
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
                "data_continuity_before_economic_inference"
                if row.get("failure_classification") == "INCONCLUSIVE_DATA_CONTINUITY"
                else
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
        "asset": target_asset,
        "terminal_candidate_count": len(terminal),
        "all_current_candidates_terminal": bool(candidates) and len(terminal) == len(candidates),
        "all_current_candidates_terminal_or_parked": (
            bool(candidates) and not candidate_blocking
        ),
        "execution_slot_available": not execution_blocking,
        "execution_slot_state": (
            "EMPTY"
            if not execution_blocking
            else "OCCUPIED"
        ),
        "execution_blocking_candidate_count": len(execution_blocking),
        "execution_blocking_candidates": execution_blocking,
        "candidate_slot_available": not candidate_blocking,
        "candidate_slot_state": (
            "EMPTY"
            if not candidate_blocking
            else "EXECUTION_ACTIVE"
            if execution_blocking
            else "REPAIR_REQUIRED"
            if repair_required
            else "READY_TO_DISPATCH"
            if repair_ready
            else "RESERVED"
        ),
        "candidate_blocking_count": len(candidate_blocking),
        "candidate_blocking_candidates": candidate_blocking,
        "compiler_superseded_candidate_ids": sorted(compiler_superseded),
        "candidate_repair_ready_count": len(repair_ready),
        "candidate_repair_required_count": len(repair_required),
        "candidate_repair_required": repair_required,
        "parked_candidate_count": len(parked),
        "parked_candidates": parked,
        "terminal_candidates": terminal,
        "economic_reject_count": len(disproved),
        "inconclusive_thin_positive_count": len(inconclusive),
        "disproved_candidate_ids": sorted(str(row.get("candidate_id")) for row in disproved),
        "inconclusive_candidate_ids": sorted(str(row.get("candidate_id")) for row in inconclusive),
        "evidence_seals": sorted(str(row.get("evidence_seal_sha256")) for row in terminal),
        "observed_semantic_lineages": sorted({
            str(row.get("semantic_lineage_sha256")) for row in terminal
            if row.get("semantic_lineage_sha256")
        }),
        "failure_clusters": failure_clusters,
        "used_feature_tags": used_tags,
        "uncovered_axes": gaps,
        "mechanism_coverage": mechanism_coverage,
        "mechanism_grammar_version": "bounded_compositional_mechanism_v3",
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


def semantic_orthogonality(
    blueprint: dict[str, Any], prior: dict[str, Any]
) -> float:
    """Compare typed operators; names, tags and parameters confer no novelty."""
    blueprint_class = str(
        blueprint.get("evidence_independence_class") or ""
    )
    if blueprint_class.startswith("ASSET_TRANSFER_REPLICATION"):
        replication_target = str(
            blueprint.get("replication_of_candidate_id") or ""
        )
        prior_candidate_id = str(prior.get("candidate_id") or "")
        if replication_target and prior_candidate_id == replication_target:
            return 0.0
        blueprint_dimensions = blueprint.get("mechanism_dimensions") or {}
        prior_dimensions = prior.get("mechanism_dimensions") or {}
        if blueprint_dimensions and blueprint_dimensions == prior_dimensions:
            return 0.0
    family_sha = str(blueprint.get("mechanism_family_lineage_sha256") or "")
    prior_family_sha = str(prior.get("mechanism_family_lineage_sha256") or "")
    if family_sha and prior_family_sha:
        return 0.0 if family_sha == prior_family_sha else 1.0
    dag = blueprint.get("typed_mechanism_dag") or (
        blueprint.get("mechanism_spec") or {}
    ).get("typed_mechanism_dag")
    prior_dag = prior.get("typed_mechanism_dag") or (
        prior.get("mechanism_spec") or {}
    ).get("typed_mechanism_dag")
    if dag and prior_dag:
        return 0.0 if stable_hash(normalize_typed_mechanism_dag(dag)) == stable_hash(
            normalize_typed_mechanism_dag(prior_dag)
        ) else 1.0
    dimensions = blueprint.get("mechanism_dimensions") or {}
    prior_dimensions = prior.get("mechanism_dimensions") or {}
    if not dimensions or not prior_dimensions:
        left = blueprint.get("mechanism_spec") or {}
        right = prior.get("mechanism_spec") or {}
        return 0.0 if left and stable_hash(left) == stable_hash(right) else 1.0
    keys = ("alpha", "response", "regime", "exit")
    if all(dimensions.get(key) == prior_dimensions.get(key) for key in keys):
        return 0.0
    weights = {"alpha": 0.30, "response": 0.45, "regime": 0.15, "exit": 0.10}
    dimension_distance = sum(
        weights[key]
        for key in keys if dimensions.get(key) != prior_dimensions.get(key)
    )
    return round(dimension_distance, 6)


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


def proposal_records_today(reference: datetime | None = None) -> list[dict[str, Any]]:
    result = read_jsonl_tail(
        PROPOSALS,
        limit=PROPOSAL_READ_LIMIT,
        max_bytes=PROPOSAL_READ_BYTES,
    )
    today = factory_day(reference)
    rows: dict[str, dict[str, Any]] = {}
    for row in result["records"]:
        if row.get("event") != "strategy_hypothesis_proposal":
            continue
        timestamp = parse_timestamp(row.get("timestamp"))
        if timestamp and timestamp.astimezone(FACTORY_TIMEZONE).date().isoformat() == today:
            identity = str(
                row.get("candidate_id")
                or row.get("hypothesis_id")
                or stable_hash(row)
            )
            rows[identity] = row
    return list(rows.values())


def proposal_count_today(reference: datetime | None = None) -> int:
    return len(proposal_records_today(reference))


def adaptive_evidence_capacity(
    failure_memory: dict[str, Any],
    scored_blueprints: list[dict[str, Any]],
    reference: datetime | None = None,
) -> dict[str, Any]:
    """Issue one new research credit only after downstream evidence closes.

    The fixed daily limit throttled a healthy worker even after the previous
    candidate had become canonical terminal evidence.  A single bootstrap
    credit plus one replenishment per terminal proposal preserves one-open
    flow control while allowing throughput to follow actual absorption speed.
    The safety ceiling is a runaway guard, not a throughput target.
    """
    all_proposals = proposal_records_today(reference)
    target_asset = str(failure_memory.get("asset") or HOT_ASSET)
    proposals = [
        row
        for row in all_proposals
        if str(
            row.get("execution_asset")
            or row.get("hot_asset")
            or HOT_ASSET
        )
        == target_asset
    ]
    proposal_ids = {
        str(row.get("candidate_id") or row.get("hypothesis_id") or "")
        for row in proposals
        if row.get("candidate_id") or row.get("hypothesis_id")
    }
    terminal_ids = {
        str(row.get("candidate_id") or "")
        for row in failure_memory.get("terminal_candidates") or []
        if row.get("candidate_id")
    }
    terminal_today = sorted(proposal_ids & terminal_ids)
    unresolved_today = sorted(proposal_ids - terminal_ids)
    effective_limit = min(
        DAILY_PROPOSAL_SAFETY_CEILING,
        BASE_DAILY_PROPOSAL_CREDITS + len(terminal_today),
    )
    proposal_count = len(proposal_ids)
    global_available = max(
        0, DAILY_PROPOSAL_SAFETY_CEILING - len(all_proposals)
    )
    available_credits = min(
        max(0, effective_limit - proposal_count),
        global_available,
    )
    eligible = [row for row in scored_blueprints if row.get("eligible")]
    return {
        "mode": "terminal_evidence_replenished_flow_v1",
        "factory_day": factory_day(reference),
        "asset": target_asset,
        "base_credits": BASE_DAILY_PROPOSAL_CREDITS,
        "terminal_replenishment_count": len(terminal_today),
        "terminal_proposal_ids": terminal_today,
        "unresolved_proposal_ids": unresolved_today,
        "proposal_count": proposal_count,
        "global_proposal_count": len(all_proposals),
        "effective_proposal_limit": effective_limit,
        "available_credits": available_credits,
        "eligible_blueprint_count": len(eligible),
        "safety_ceiling": DAILY_PROPOSAL_SAFETY_CEILING,
        "downstream_absorption_ready": not unresolved_today,
        "execution_capacity_owner": "observer_worker_route_and_resource_gate",
        "safety_semantics": "ceiling_only_not_throughput_target",
    }


def select_blueprint(
    failure_memory: dict[str, Any], candidate_state: dict[str, Any], catalog: dict[str, Any],
    market_state: dict[str, Any] | None = None,
    target_asset: str = HOT_ASSET,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    candidates = candidate_state.get("candidates") or []
    existing_ids = {str(row.get("candidate_id") or "") for row in candidates}
    existing_ids.update(str(row.get("candidate_id") or "") for row in catalog.get("recipes") or [])
    prior_rows = list(failure_memory.get("terminal_candidates") or [])
    observed_semantic = {
        str(row.get("semantic_lineage_sha256") or "")
        for row in prior_rows if row.get("semantic_lineage_sha256")
    }
    observed_asset_instances = {
        str(row.get("asset_instance_sha256") or "")
        for row in prior_rows if row.get("asset_instance_sha256")
    }
    observed_families_by_asset = {
        (
            str(row.get("mechanism_family_lineage_sha256") or ""),
            str(row.get("execution_asset") or row.get("hot_asset") or HOT_ASSET),
        )
        for row in prior_rows if row.get("mechanism_family_lineage_sha256")
    }
    market_state = market_state if isinstance(market_state, dict) else read_json(
        MARKET_OPPORTUNITY_PATH, {}
    )
    scored: list[dict[str, Any]] = []
    for blueprint in mechanism_blueprints(market_state, target_asset):
        distances = [
            semantic_orthogonality(blueprint, prior) for prior in prior_rows
        ]
        orthogonality = min(distances, default=1.0)
        covered = [f"MECHANISM_NOT_PROBED:{blueprint['mechanism_id']}"]
        semantic_seen = bool(
            blueprint.get("semantic_lineage_sha256")
            and blueprint.get("semantic_lineage_sha256") in observed_semantic
        )
        asset_instance_seen = bool(
            blueprint.get("asset_instance_sha256")
            and blueprint.get("asset_instance_sha256") in observed_asset_instances
        )
        family_asset_seen = (
            str(blueprint.get("mechanism_family_lineage_sha256") or ""),
            str(blueprint.get("execution_asset") or target_asset),
        ) in observed_families_by_asset
        already_observed = bool(
            blueprint["candidate_id"] in existing_ids
            or semantic_seen
            or asset_instance_seen
            or family_asset_seen
        )
        compiler_gate = bool(blueprint.get("compiler_eligible", True))
        eligible = (
            not already_observed
            and blueprint["data_gate_passed"]
            and compiler_gate
            and orthogonality >= MIN_ORTHOGONALITY
        )
        scored.append({
            **blueprint,
            "orthogonality_score": orthogonality,
            "covered_gaps": covered,
            "eligible": eligible,
            "already_observed": already_observed,
            "semantic_lineage_seen": semantic_seen,
            "asset_instance_seen": asset_instance_seen,
            "family_asset_seen": family_asset_seen,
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
    if blueprint.get("execution_scope") == "DEVELOPMENT_ONLY":
        from autonomous_development import recipe_from_card
        return recipe_from_card(ROOT, blueprint)
    fingerprint = str(memory["memory_fingerprint"])
    execution_asset = str(blueprint.get("execution_asset") or HOT_ASSET)
    source_cluster_ids = sorted(
        str(row.get("cluster_id")) for row in memory.get("failure_clusters") or []
        if row.get("cluster_id")
    )
    if not source_cluster_ids and execution_asset != HOT_ASSET:
        source_cluster_ids = [
            "asset-gap-"
            + stable_hash({
                "asset": execution_asset,
                "gap": "ASSET_NATIVE_INDEPENDENT_EVIDENCE_GAP",
            })[:20]
        ]
    hypothesis_id = (
        f"hyp-{asset_slug(execution_asset)}-{blueprint['blueprint_id']}-"
        f"{fingerprint[:12]}"
    )
    knowledge_cutoff = str(
        blueprint.get("knowledge_cutoff") or memory["knowledge_cutoff"]
    )
    windows = sealed_windows(knowledge_cutoff)
    cost_model = {
        "fee_rate": 0.0005,
        "slippage_rate": 0.0005,
        "funding_and_mark_history": "required_before_verified_gate",
    }
    semantic_sha = str(blueprint.get("semantic_lineage_sha256") or "")
    compiler_experiment_sha = str(
        blueprint.get("mechanism_experiment_sha256") or ""
    )
    asset_instance_sha = str(
        blueprint.get("asset_instance_sha256") or semantic_sha
    )
    experiment_sha = typed_execution_experiment_sha256(
        asset_instance_sha256=asset_instance_sha,
        compiler_experiment_sha256=compiler_experiment_sha,
        mechanism_spec_sha256=blueprint.get("mechanism_spec_sha256"),
        development_window=windows["development"],
        cost_model=cost_model,
    )
    return {
        "recipe_id": blueprint["candidate_id"],
        "renderer": blueprint.get("renderer") or "mechanism_spec_v2",
        "template_id": blueprint["template_id"],
        "candidate_id": blueprint["candidate_id"],
        "execution_asset": execution_asset,
        "strategy_class": blueprint["strategy_class"],
        "artifact_file": blueprint["artifact_file"],
        "family_axis": blueprint["family_axis"],
        "declared_novelty": blueprint["declared_novelty"],
        "hypothesis": blueprint["hypothesis"],
        "addresses_failure_clusters": (
            [
                "ALL_CURRENT_STRATEGY_FAMILIES_TERMINAL",
                "STATIC_EXIT_FAMILY_4_OF_4_REJECTED",
                "REGIME_CONCENTRATED_OR_UNSTABLE",
            ]
            if execution_asset == HOT_ASSET
            else [
                "ASSET_NATIVE_INDEPENDENT_EVIDENCE_GAP",
                "BNB_MECHANISM_TRANSFERABILITY_UNMEASURED",
            ]
        ),
        "source_cluster_ids": source_cluster_ids,
        "information_gain_score": blueprint["information_gain_score"],
        "generated_by": blueprint.get("generated_by") or "strategy_family_proposer_v2",
        "mechanism_grammar_version": (
            str(
                (blueprint.get("mechanism_spec") or {}).get("grammar_version")
                or "typed_opportunity_compiler_v1"
            )
            if blueprint.get("generated_by") == "research_opportunity_compiler_v1"
            else
            "bounded_compositional_mechanism_v3"
            if blueprint.get("generated_by") == "strategy_family_proposer_v3"
            else "bounded_mechanism_grammar_v2"
        ),
        "admission_id": blueprint.get("admission_id"),
        "admission_contract_sha256": blueprint.get(
            "admission_contract_sha256"
        ),
        "execution_contract_sha256": blueprint.get(
            "execution_contract_sha256"
        ),
        "builder_translation_contract": blueprint.get(
            "builder_translation_contract"
        ) or {},
        "builder_translation_contract_sha256": blueprint.get(
            "builder_translation_contract_sha256"
        ),
        "hypothesis_id": hypothesis_id,
        "feature_tags": blueprint["feature_tags"],
        "orthogonality_score": blueprint["orthogonality_score"],
        "source_gaps": blueprint["covered_gaps"],
        "mechanism_spec": blueprint.get("mechanism_spec") or {},
        "mechanism_spec_sha256": blueprint.get("mechanism_spec_sha256"),
        "typed_mechanism_dag": blueprint.get("typed_mechanism_dag") or (
            blueprint.get("mechanism_spec") or {}
        ).get("typed_mechanism_dag") or {},
        "typed_mechanism_dag_sha256": blueprint.get(
            "typed_mechanism_dag_sha256"
        ),
        "semantic_lineage_sha256": semantic_sha,
        "mechanism_lineage_id": f"mechanism_{semantic_sha[:20]}" if semantic_sha else "",
        "mechanism_family_lineage_sha256": blueprint.get(
            "mechanism_family_lineage_sha256"
        ),
        "asset_instance_sha256": asset_instance_sha,
        "compiler_experiment_sha256": compiler_experiment_sha or None,
        "opportunity_id": blueprint.get("opportunity_id"),
        "identity_contract": {
            "version": "typed_mechanism_identity_v1",
            "layer_1_mechanism_family": blueprint.get(
                "mechanism_family_lineage_sha256"
            ),
            "layer_2_asset_instance": asset_instance_sha,
            "layer_3_experiment": experiment_sha,
            "layer_4_opportunity": blueprint.get("opportunity_id"),
        },
        "evidence_independence_class": blueprint.get(
            "evidence_independence_class"
        ),
        "replication_of_candidate_id": blueprint.get(
            "replication_of_candidate_id"
        ),
        "experiment_type": blueprint.get("experiment_type") or "MECHANISM",
        "parent_candidate_ids": blueprint.get("parent_candidate_ids") or [],
        "parent_failure_proof": blueprint.get("parent_failure_proof") or [],
        "failure_conditioned_operator": blueprint.get(
            "failure_conditioned_operator"
        ),
        "failure_condition_sha256": blueprint.get(
            "failure_condition_sha256"
        ),
        "selection_protocol": blueprint.get("selection_protocol")
        or "pre_registered_one_shot_no_parameter_search",
        "multiplicity_family_id": blueprint.get("multiplicity_family_id"),
        "family_trial_count": int(blueprint.get("family_trial_count") or 0),
        "family_trial_budget": int(blueprint.get("family_trial_budget") or 1),
        "mechanism_experiment_sha256": experiment_sha,
        "data_pairs": blueprint.get("data_pairs") or [HOT_ASSET],
        "informative_pairs": blueprint.get("informative_pairs") or [],
        "feature_sidecars": blueprint.get("feature_sidecars") or [],
        "required_worker_capabilities": blueprint.get(
            "required_worker_capabilities"
        ) or [],
        "required_worker_version": blueprint.get("required_worker_version"),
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
        "cost_model": cost_model,
        "explicit_falsifier": (
            "Reject at discovery when fee-after net, profit factor, sample thickness, drawdown, "
            "exit completeness, or slippage-stress gate fails; never tune against sealed OOS."
        ),
        "trial_budget": {"discovery_runs": 1, "sample_expansion_runs": 1, "sealed_oos_runs": 1},
        "resource_budget": {
            "worker": active_research_worker(),
            "maximum_concurrent_tasks": 1,
        },
    }


def update_catalog(
    catalog: dict[str, Any], recipe: dict[str, Any], capacity: dict[str, Any]
) -> dict[str, Any]:
    updated = dict(catalog)
    rows = list(catalog.get("recipes") or [])
    if not any(row.get("candidate_id") == recipe["candidate_id"] for row in rows):
        rows.append(recipe)
    updated["recipes"] = rows
    updated["auto_supply"] = {
        "version": "strategy_family_proposer_v4",
        "capacity_mode": capacity["mode"],
        "effective_proposal_limit": capacity["effective_proposal_limit"],
        "daily_safety_ceiling": capacity["safety_ceiling"],
        "minimum_orthogonality": MIN_ORTHOGONALITY,
        "arbitrary_runtime_code_generation": False,
        "last_hypothesis_id": recipe["hypothesis_id"],
        "last_semantic_lineage_sha256": recipe.get("semantic_lineage_sha256"),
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
    import autonomous_development as autonomous
    if autonomous.active(ROOT):
        return autonomous.propose(ROOT, candidate_state, catalog, dry_run=dry_run)
    trial_state = rebuild_trial_ledger(dry_run=dry_run)
    market_state = market_state if isinstance(market_state, dict) else read_json(
        MARKET_OPPORTUNITY_PATH, {}
    )
    target_asset = select_research_asset(market_state, candidate_state)
    memory = build_failure_memory(
        candidate_state,
        scheduler=scheduler,
        radar=radar,
        trial_state=trial_state,
        target_asset=target_asset,
    )
    previous_memory = read_json(FAILURE_MEMORY, {})
    selected, scored = select_blueprint(
        memory,
        candidate_state,
        catalog,
        market_state=market_state,
        target_asset=target_asset,
    )
    capacity = adaptive_evidence_capacity(memory, scored)
    count_today = int(capacity["proposal_count"])
    reason = "READY"
    if not memory.get("knowledge_cutoff"):
        selected = None
        reason = "KNOWLEDGE_CUTOFF_UNAVAILABLE"
    elif not memory.get("candidate_slot_available", memory.get("execution_slot_available")):
        selected = None
        slot_state = str(memory.get("candidate_slot_state") or "")
        repair_stages = {
            str(row.get("stage") or "")
            for row in memory.get("candidate_repair_required") or []
            if isinstance(row, dict)
        }
        if slot_state == "REPAIR_REQUIRED" and any(
            "DATA_CONTRACT" in stage for stage in repair_stages
        ):
            reason = "CANDIDATE_DATA_CONTRACT_REPAIR_REQUIRED"
        else:
            reason = {
                "EXECUTION_ACTIVE": "CANDIDATE_EXECUTION_ACTIVE",
                "REPAIR_REQUIRED": "CANDIDATE_ENGINEERING_REPAIR_REQUIRED",
                "READY_TO_DISPATCH": "CANDIDATE_READY_FOR_DISPATCH",
            }.get(slot_state, "CANDIDATE_SLOT_RESERVED")
    elif not capacity["available_credits"]:
        selected = None
        reason = (
            "ADAPTIVE_EVIDENCE_SAFETY_CEILING"
            if count_today >= capacity["safety_ceiling"]
            else "ADAPTIVE_EVIDENCE_CAPACITY_WAIT"
        )
    elif not selected:
        pending_data = [
            row for row in scored
            if not row["already_observed"] and row["missing_market_inputs"]
        ]
        parked_stages = {
            str(row.get("stage") or "")
            for row in memory.get("parked_candidates") or []
        }
        if "OOS_DATA_CONTINUITY_WAIT" in parked_stages:
            reason = "OOS_DATA_CONTINUITY_WAIT"
        elif (
            "OOS_EXTERNAL_MARKET_METADATA_WAIT" in parked_stages
            or "DISCOVERY_EXTERNAL_MARKET_METADATA_WAIT" in parked_stages
        ):
            external_reasons = [
                str(row.get("external_failure_reason") or "")
                for row in candidate_state.get("candidates") or []
                if str(row.get("stage") or "") in {
                    "OOS_EXTERNAL_MARKET_METADATA_WAIT",
                    "DISCOVERY_EXTERNAL_MARKET_METADATA_WAIT",
                }
                and row.get("external_failure_reason")
            ]
            reason = external_reasons[0] if external_reasons else "EXTERNAL_MARKET_METADATA_WAIT"
        elif pending_data:
            reason = "MARKET_INPUT_GATE_WAIT"
        elif scored and all(row["already_observed"] for row in scored):
            reason = "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED"
        else:
            reason = "ORTHOGONALITY_GATE_WAIT"
    recipe = recipe_from_blueprint(selected, memory) if selected else None
    state = {
        "event": "strategy_hypothesis_supply_state",
        "schema_version": "v3",
        "generated_at": now_iso(),
        "asset": target_asset,
        "asset_role": (
            ((market_state.get("asset_roles") or {}).get(target_asset) or {}).get(
                "role"
            )
        ),
        "asset_selection": (
            "WARM_EVIDENCE_GAP"
            if target_asset != HOT_ASSET
            else "HOT_FALLBACK"
        ),
        "asset_readiness": {
            asset: asset_discovery_readiness(market_state, asset)
            for asset in ASSET_UNIVERSE
        },
        "status": "PROPOSAL_READY" if recipe else "WAIT_WITH_REASON",
        "reason": reason,
        "reason_scope": {
            "asset": target_asset,
            "grammar_version": "v3",
            "reviewed_blueprint_count": len(scored),
            "global_research_space_exhaustion_claim": False,
        },
        "proposal_count_today": count_today,
        "daily_proposal_limit": capacity["effective_proposal_limit"],
        "proposal_capacity": capacity,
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
            {key: row.get(key) for key in (
                "blueprint_id", "candidate_id", "eligible", "orthogonality_score",
                "covered_gaps", "selection_score", "data_gate_passed",
                "missing_market_inputs", "mechanism_spec_sha256", "already_observed",
                "missing_prerequisites", "semantic_lineage_sha256",
                "semantic_lineage_seen", "generated_by", "renderer",
                "execution_asset", "mechanism_family_lineage_sha256",
                "evidence_independence_class", "replication_of_candidate_id",
            )}
            for row in scored
        ],
        "policy": {
            "one_open_candidate": True,
            "one_dispatchable_candidate": True,
            "parked_oos_does_not_consume_execution_slot": True,
            "terminal_evidence_replenishes_capacity": True,
            "fixed_daily_throughput_target": False,
            "one_innovation_per_candidate": True,
            "bounded_mechanism_grammar_only": False,
            "mechanism_grammar_version": "v3_plus_typed_opportunity_compiler_v2",
            "static_v3_catalog_retained_as_reviewed_legacy": True,
            "typed_registry_composition_enabled": True,
            "outcome_free_opportunity_compilation": True,
            "sealed_oos_input_exclusion_required": True,
            "semantic_lineage_separate_from_experiment": True,
            "asset_instance_separate_from_mechanism_family": True,
            "cross_asset_replication_is_not_new_mechanism": True,
            "reviewed_primitives_only": True,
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
    if target_asset == HOT_ASSET:
        atomic_json(FAILURE_MEMORY, memory_record)
    atomic_json(SUPPLY_STATE, state)
    if (
        target_asset != HOT_ASSET
        or previous_memory.get("memory_fingerprint") != memory["memory_fingerprint"]
    ):
        append_jsonl(FAILURE_MEMORY_LEDGER, {
            "event": "strategy_failure_memory_snapshot",
            "timestamp": state["generated_at"],
            **memory,
        })
    if recipe:
        atomic_json(CATALOG_PATH, update_catalog(catalog, recipe, capacity))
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
    elif reason == "REVIEWED_PRIMITIVE_SPACE_EXHAUSTED":
        signature = stable_hash({"reason": reason, "memory": memory["memory_fingerprint"]})[:16]
        append_failure_once({
            "event": "failure_pattern_observed",
            "timestamp": state["generated_at"],
            "pattern_id": f"reviewed_mechanism_primitive_space_exhausted_{signature}",
            "classification": reason,
            "memory_fingerprint": memory["memory_fingerprint"],
            "immunity_rule": (
                "Do not claim market-space exhaustion or recycle terminal families.  "
                "Extend only the reviewed primitive registry with a new economic response, "
                "data source, or regime that has an explicit falsifier."
            ),
            "live_forbidden": True,
        })
    return state


if __name__ == "__main__":
    state = read_json(LEDGERS / "strategy_family_candidate_state.json", {})
    catalog = read_json(CATALOG_PATH, {"recipes": []})
    print(json.dumps(propose(state, catalog, dry_run=True), ensure_ascii=False, indent=2, sort_keys=True))
