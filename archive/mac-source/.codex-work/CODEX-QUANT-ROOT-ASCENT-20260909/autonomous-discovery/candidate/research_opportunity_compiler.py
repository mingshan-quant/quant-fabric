#!/usr/bin/env python3
"""Compile typed market inputs into bounded, falsifiable opportunity cards.

The compiler never reads returns after an event and never calls a model.  It
uses input readiness and event thickness only; profitability remains the job
of the worker evidence chain.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path
from statistics import fmean, pstdev, pvariance
from typing import Any

from canonical_research_evidence import canonicalize_records, is_economic_execution, stable_hash
from deterministic_hypothesis_dsl import validate_execution_contract
from jsonl_safe_reader import read_jsonl_tail
from research_data_time_contract import SIDECAR_WINDOW_SEMANTICS
from worker_dispatch_gate import evaluate_worker_dispatch


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
REGISTRY = Path(os.environ.get(
    "QF_MECHANISM_REGISTRY",
    str(ROOT / "09_configs" / "schemas" / "research_mechanism_registry_v1.json"),
))
TOPOLOGY = ROOT / "09_configs" / "quant_fabric_topology_v1.json"
MICROSTRUCTURE = LEDGERS / "usdm_microstructure_1h.jsonl"
MICROSTRUCTURE_STATE = LEDGERS / "usdm_microstructure_1h_state.json"
STRUCTURED = LEDGERS / "structured_backtest_results.jsonl"
HEARTBEATS = LEDGERS / "heartbeats.jsonl"
LATEST_NODE_STATE = LEDGERS / "latest_node_state.json"
MARKET_STATE = LEDGERS / "multi_asset_factory_state_v7.json"
CANDIDATE_STATE = LEDGERS / "strategy_family_candidate_state.json"
FAILURE_MEMORY = LEDGERS / "strategy_failure_memory.json"
STATE = LEDGERS / "research_opportunity_compiler_state.json"
REPORT = REPORTS / "research_opportunity_compiler_latest.json"
HOT_ASSET = "BNB/USDT:USDT"
DISCOVERY_ASSETS = (
    "BNB/USDT:USDT",
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def safe_float(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def asset_symbol(asset: str) -> str:
    return str(asset).split("/", 1)[0].upper()


def asset_slug(asset: str) -> str:
    return asset_symbol(asset).lower()


def asset_input_key(asset: str, suffix: str = "ohlcv_1h") -> str:
    return f"{asset_slug(asset)}_{suffix}"


def asset_scoped_name(name: str, asset: str) -> str:
    """Map registry's BNB-scoped input names to the execution asset."""
    prefix = "bnb_"
    value = str(name)
    return f"{asset_slug(asset)}_{value[len(prefix):]}" if value.startswith(prefix) else value


def asset_scoped_pair(value: Any, asset: str) -> Any:
    if str(value or "") == HOT_ASSET:
        return asset
    return value


_COSMETIC_DAG_KEYS = {
    "candidate_id", "description", "display_name", "id", "label",
    "mechanism_id", "name", "title",
}


def _normalize_dag_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): _normalize_dag_value(item)
            for key, item in sorted(value.items())
            if key not in _COSMETIC_DAG_KEYS
        }
    if isinstance(value, list):
        normalized = [_normalize_dag_value(item) for item in value]
        if all(isinstance(item, dict) for item in normalized):
            return sorted(normalized, key=stable_hash)
        return normalized
    if isinstance(value, float):
        return round(value, 12)
    return value


def normalize_typed_mechanism_dag(value: Any) -> dict[str, Any]:
    """Return the economic operator graph, excluding names and parameters."""
    dag = value if isinstance(value, dict) else {}
    normalized = _normalize_dag_value(dag)
    return {
        "schema_version": "typed_mechanism_dag_v1",
        "signals": normalized.get("signals") or [],
        "relation": normalized.get("relation") or {},
        "direction": normalized.get("direction"),
        "response": normalized.get("response"),
        "regime": normalized.get("regime"),
        "exit": normalized.get("exit"),
    }


TYPED_DAG_GRAMMAR_VERSIONS = frozenset({
    "typed_opportunity_compiler_v1",
    "typed_opportunity_compiler_v2",
    "typed_opportunity_compiler_v3",
    "deterministic_hypothesis_dsl_v1",
    "deterministic_hypothesis_dsl_v2",
})


def typed_execution_experiment_sha256(
    *,
    asset_instance_sha256: str | None,
    compiler_experiment_sha256: str | None,
    mechanism_spec_sha256: str | None,
    development_window: str | None,
    cost_model: dict[str, Any] | None,
) -> str:
    """Hash a recipe execution identity separately from compiler identity."""
    return stable_hash({
        "asset_instance_sha256": asset_instance_sha256,
        "compiler_experiment_sha256": compiler_experiment_sha256,
        "mechanism_spec_sha256": mechanism_spec_sha256,
        "development_window": development_window,
        "cost_model": cost_model or {},
    })


def build_typed_identity(
    typed_dag: dict[str, Any],
    *,
    asset: str,
    thresholds: dict[str, Any],
    knowledge_cutoff: str | None,
    cutoff_input_sha256: str | None,
    failure_condition_sha256: str | None,
    evidence_gap: str,
    execution_contract_sha256: str | None = None,
) -> dict[str, str]:
    """Build four explicit identities; only experiments include parameters."""
    normalized = normalize_typed_mechanism_dag(typed_dag)
    dag_sha = stable_hash(normalized)
    family_sha = stable_hash({
        "identity_version": "typed_mechanism_identity_v1",
        "market_type": "binance_usdm_futures_perpetual",
        "timeframe": "1h",
        "typed_mechanism_dag_sha256": dag_sha,
    })
    asset_sha = stable_hash({
        "mechanism_family_lineage_sha256": family_sha,
        "execution_asset": asset,
    })
    experiment_sha = stable_hash({
        "asset_instance_sha256": asset_sha,
        "thresholds": _normalize_dag_value(thresholds),
        "knowledge_cutoff": knowledge_cutoff,
        "cutoff_input_sha256": cutoff_input_sha256,
        "selection_protocol": "pre_registered_one_shot_no_parameter_search",
        **(
            {"execution_contract_sha256": execution_contract_sha256}
            if execution_contract_sha256 else {}
        ),
    })
    opportunity_sha = stable_hash({
        "mechanism_experiment_sha256": experiment_sha,
        "failure_condition_sha256": failure_condition_sha256,
        "evidence_gap": evidence_gap,
    })
    return {
        "typed_mechanism_dag_sha256": dag_sha,
        "mechanism_family_lineage_sha256": family_sha,
        "asset_instance_sha256": asset_sha,
        "mechanism_experiment_sha256": experiment_sha,
        "opportunity_id": f"opportunity_{opportunity_sha[:20]}",
    }


RESEARCH_IDENTITY_CONTRACT_VERSION = "research_identity_v2"


def _identity_sources(value: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the row and its params without letting either hide identity fields."""
    row = value if isinstance(value, dict) else {}
    params = row.get("params") if isinstance(row.get("params"), dict) else {}
    return row, params


def _identity_get(value: Any, *keys: str) -> Any:
    row, params = _identity_sources(value)
    for key in keys:
        if key in row and row.get(key) not in (None, "", [], {}):
            return row.get(key)
        if key in params and params.get(key) not in (None, "", [], {}):
            return params.get(key)
    return None


def _identity_asset(value: Any) -> str:
    candidate = _identity_get(
        value, "execution_asset", "hot_asset", "target_pair", "pair", "asset"
    )
    return str(candidate or "").strip().upper()


def _identity_stage(value: Any, stage: str | None) -> str:
    return str(stage or _identity_get(value, "candidate_stage", "stage") or "").strip()


def _identity_timerange(value: Any, stage: str | None) -> str:
    direct = _identity_get(value, "timerange")
    if direct:
        return str(direct)
    windows = _identity_get(value, "windows")
    if not isinstance(windows, dict):
        return ""
    lookup_stage = str(stage or "")
    if lookup_stage in {"lookahead_analysis", "recursive_analysis", "walk_forward"}:
        lookup_stage = "oos_validation"
    if lookup_stage == "data_continuity_repair":
        lookup_stage = "discovery"
    return str(windows.get(lookup_stage) or "")


def _identity_data_contract(value: Any) -> str:
    """Hash economic input semantics, not mutable runtime capability metadata.

    Older Worker evidence often predates the Hub's richer ``data_requirements``
    projection.  Recover the same declared inputs from its immutable dataset
    manifest where possible.  Runtime capabilities, worker versions, and
    generic validator requirements are deliberately excluded: changing those
    must not turn an already observed economic question into a new trial.
    """
    requirements = _identity_get(value, "data_requirements")
    requirements = requirements if isinstance(requirements, dict) else {}
    manifest = _identity_get(value, "input_dataset_manifest")
    manifest = manifest if isinstance(manifest, dict) else {}
    components = manifest.get("components")
    components = components if isinstance(components, list) else []

    def component_pairs(kinds: set[str]) -> list[str]:
        pairs: set[str] = set()
        for component in components:
            if not isinstance(component, dict):
                continue
            if str(component.get("kind") or "").strip().lower() not in kinds:
                continue
            pair = component.get("pair") or component.get("symbol")
            if pair:
                pairs.add(str(pair).strip().upper())
        return sorted(pairs)

    data_pairs = requirements.get("data_pairs")
    if not data_pairs:
        data_pairs = component_pairs({"ohlcv", "funding_rate", "mark"})
    informative_pairs = requirements.get("informative_pairs")
    if not informative_pairs:
        informative_pairs = []

    sidecars = requirements.get("feature_sidecars") or _identity_get(
        value, "feature_sidecars"
    )
    if not sidecars:
        sidecars = [
            {
                key: component.get(key)
                for key in (
                    "feature_id", "source", "symbol", "aggregation",
                    "availability_lag_buckets", "date_window_semantics",
                    "source_period", "output_period", "fields",
                    "continuity_required", "gap_policy", "missing_data_policy",
                    "duplicate_policy", "completeness_policy",
                )
                if component.get(key) not in (None, "", [], {})
            }
            for component in components
            if isinstance(component, dict)
            and str(component.get("kind") or "").strip().lower()
            == "feature_sidecar"
        ]

    projection: dict[str, Any] = {
        "data_pairs": data_pairs,
        "informative_pairs": informative_pairs,
        "feature_sidecars": sidecars,
    }
    for key in (
        "required_microstructure_streams",
        "timeframe",
        "informative_timeframes",
        "data_source_mode",
        "input_schema_version",
        "missing_data_policy",
        "duplicate_policy",
        "completeness_policy",
    ):
        item = requirements.get(key)
        if item in (None, "", [], {}):
            item = _identity_get(value, key)
        if item not in (None, "", [], {}):
            projection[key] = _normalize_dag_value(item)
    projection = {
        key: value
        for key, value in projection.items()
        if value not in (None, "", [], {})
    }
    if not projection:
        return ""
    return stable_hash({"contract_version": "research_input_identity_v2", **projection})


def _identity_family(value: Any, timeframe: str) -> str:
    family = _identity_get(
        value, "mechanism_family_lineage_sha256", "mechanism_family_sha256"
    )
    if family:
        return str(family)
    spec = _identity_get(value, "mechanism_spec")
    spec = spec if isinstance(spec, dict) else {}
    dag = spec.get("typed_mechanism_dag")
    if not isinstance(dag, dict):
        dag = _identity_get(value, "typed_mechanism_dag")
    if not isinstance(dag, dict) or not dag:
        return ""
    dag_sha = stable_hash(normalize_typed_mechanism_dag(dag))
    return stable_hash({
        "identity_version": "typed_mechanism_identity_v1",
        "market_type": str(_identity_get(value, "market_type") or "binance_usdm_futures_perpetual"),
        "timeframe": timeframe or "1h",
        "typed_mechanism_dag_sha256": dag_sha,
    })


def research_identity_projection(
    value: Any,
    *,
    stage: str | None = None,
    timerange: str | None = None,
) -> dict[str, Any]:
    """Project logical research identity separately from implementation hashes.

    Contract, artifact, input-content, and experiment hashes describe an
    implementation or observation revision.  They must not make a normal
    rerun of the same economic question look independent.  Explicit
    replication/reopen metadata remains visible to the caller as an allowed
    exception rather than being silently inferred.
    """
    identity_stage = _identity_stage(value, stage)
    identity_timerange = str(timerange or _identity_timerange(value, identity_stage))
    timeframe = str(_identity_get(value, "timeframe") or "").strip()
    family = _identity_family(value, timeframe)
    semantic = str(
        _identity_get(value, "semantic_lineage_sha256", "asset_instance_sha256") or ""
    )
    asset = _identity_asset(value)
    data_contract = _identity_data_contract(value)
    experiment = str(
        _identity_get(value, "mechanism_experiment_sha256", "experiment_id") or ""
    )
    experiment_type = str(_identity_get(value, "experiment_type") or "").upper()
    replication = bool(
        _identity_get(value, "replication_of_candidate_id", "replication_of_lineage")
        or experiment_type in {"REPLICATION", "REPLICATION_CHECK"}
    )
    reopen = bool(
        _identity_get(value, "reopen_of_candidate_id", "research_reopen_reason", "reopen_reason")
        or experiment_type in {"REOPEN", "LEGAL_REOPEN"}
    )
    logical_payload = {
        "contract_version": RESEARCH_IDENTITY_CONTRACT_VERSION,
        "mechanism_family_lineage_sha256": family,
        "semantic_lineage_sha256": semantic,
        "asset": asset,
        "timeframe": timeframe,
        "timerange": identity_timerange,
        "stage": identity_stage,
        "data_contract_sha256": data_contract,
    }
    return {
        **logical_payload,
        "logical_research_lineage_key": stable_hash(logical_payload),
        "mechanism_identity_key": family,
        "experiment_identity": experiment,
        "experiment_type": experiment_type or "MECHANISM",
        "admission_exception": "REOPEN" if reopen else "REPLICATION" if replication else "NONE",
        "valid_for_dedup": bool(family and asset and identity_timerange and identity_stage),
    }


def research_identity_key(
    value: Any,
    *,
    stage: str | None = None,
    timerange: str | None = None,
) -> str:
    return str(
        research_identity_projection(value, stage=stage, timerange=timerange).get(
            "logical_research_lineage_key"
        )
        or ""
    )


def research_identity_has_explicit_exception(value: Any) -> bool:
    return research_identity_projection(value).get("admission_exception") != "NONE"


def research_identity_match(
    left: Any,
    right: Any,
    *,
    stage: str | None = None,
    timerange: str | None = None,
) -> bool:
    """Match a same logical research question without using mutable revisions."""
    lhs = research_identity_projection(left, stage=stage, timerange=timerange)
    rhs = research_identity_projection(right, stage=stage, timerange=timerange)
    if not lhs.get("valid_for_dedup") or not rhs.get("valid_for_dedup"):
        return False
    for key in (
        "mechanism_family_lineage_sha256",
        "asset",
        "timeframe",
        "timerange",
        "stage",
    ):
        if lhs.get(key) != rhs.get(key):
            return False
    for key in ("semantic_lineage_sha256", "data_contract_sha256"):
        if lhs.get(key) and rhs.get(key) and lhs.get(key) != rhs.get(key):
            return False
    return True


def latest_worker_state(node_id: str) -> dict[str, Any]:
    snapshot = read_json(LATEST_NODE_STATE)
    workers = snapshot.get("workers") if isinstance(snapshot, dict) else None
    projected: dict[str, Any] = {}
    if isinstance(workers, dict):
        worker = workers.get(node_id)
        if isinstance(worker, dict):
            projected = worker
    return projected


def active_worker_nodes() -> list[str]:
    """Read the canonical active topology; retired nodes cannot block dispatch."""
    topology = read_json(TOPOLOGY)
    nodes = topology.get("active_worker_nodes")
    if isinstance(nodes, list):
        normalized = sorted({str(node) for node in nodes if str(node)})
        if normalized:
            return normalized
    return ["local-01"]


def worker_version_tuple(value: Any) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", str(value or "")))


def worker_capability_gate(alpha: dict[str, Any]) -> dict[str, Any]:
    required = {
        str(value) for value in alpha.get("required_worker_capabilities") or []
    }
    required_version = str(alpha.get("required_worker_version") or "")
    evaluations = []
    for node_id in active_worker_nodes():
        worker = latest_worker_state(node_id)
        dispatch_gate = evaluate_worker_dispatch(
            node_id,
            required_capabilities=sorted(required),
            required_version=required_version or None,
            require_idle=False,
            heartbeat_fresh_seconds=600,
            task_risk_class='RESEARCH_EXECUTION',
        )
        actual = {str(value) for value in worker.get("capabilities") or []}
        last_seen = parse_timestamp(worker.get("last_seen") or worker.get("timestamp"))
        fresh = bool(
            last_seen
            and datetime.now(timezone.utc) - last_seen <= timedelta(minutes=10)
        )
        actual_version = str(worker.get("worker_version") or "")
        version_ok = bool(
            not required_version
            or worker_version_tuple(actual_version)
            >= worker_version_tuple(required_version)
        )
        missing = sorted(required - actual)
        current_task = str(worker.get("current_task") or "")
        evaluations.append({
            "node_id": node_id,
            "passed": bool(dispatch_gate.get("dispatch_eligible")),
            "heartbeat_fresh": fresh,
            "last_seen": last_seen.isoformat() if last_seen else None,
            "worker_version": actual_version,
            "version_ok": version_ok,
            "package_hash": worker.get("package_hash"),
            "missing_capabilities": missing,
            "current_task": current_task,
            "idle": not current_task,
            "dispatch_gate": dispatch_gate,
        })
    external_blocked = any(
        (row.get("dispatch_gate") or {}).get("decision") == "DEFER_EXTERNAL_BLOCKER"
        for row in evaluations
    )
    if external_blocked:
        for row in evaluations:
            row["passed"] = False
    eligible = [row for row in evaluations if row["passed"]]
    eligible.sort(
        key=lambda row: (
            bool(row.get("idle")),
            str(row.get("last_seen") or ""),
        ),
        reverse=True,
    )
    selected = eligible[0] if eligible else {}
    return {
        "passed": bool(eligible) or (
            not external_blocked and not required and not required_version
        ),
        "node_id": selected.get("node_id") or "worker_pool",
        "selected_node_id": selected.get("node_id"),
        "eligible_node_ids": [row["node_id"] for row in eligible],
        "heartbeat_fresh": bool(selected.get("heartbeat_fresh")),
        "worker_version": selected.get("worker_version") or "",
        "required_worker_version": required_version,
        "package_hash": selected.get("package_hash"),
        "required_capabilities": sorted(required),
        "missing_capabilities": (
            []
            if eligible or (not required and not required_version)
            else sorted(
                set.intersection(
                    *(set(row["missing_capabilities"]) for row in evaluations)
                ) if evaluations else required
            )
        ),
        "worker_evaluations": evaluations,
        "external_worker_recovery_required": external_blocked,
        "routing_policy": "fresh_capable_worker_pool_semver_gte_v1",
    }


def parse_timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def feature_sidecar_spec(
    alpha: dict[str, Any], knowledge_cutoff: str | None, asset: str = HOT_ASSET
) -> list[dict[str, Any]]:
    base = alpha.get("feature_sidecar")
    if not isinstance(base, dict):
        return []
    if not knowledge_cutoff:
        return []
    cutoff = datetime.strptime(knowledge_cutoff, "%Y%m%d").replace(
        tzinfo=timezone.utc
    )
    end = cutoff + timedelta(days=1)
    start = end - timedelta(days=int(alpha.get("sidecar_history_days") or 0))
    scoped = {
        **base,
        "start_date": start.strftime("%Y-%m-%d"),
        "end_date": end.strftime("%Y-%m-%d"),
        "date_window_semantics": SIDECAR_WINDOW_SEMANTICS,
        "knowledge_cutoff": knowledge_cutoff,
    }
    gap_policy = str(scoped.get("gap_policy") or "strict_fail_closed")
    if gap_policy not in {"strict_fail_closed", "exclude_incomplete_bucket"}:
        raise ValueError(f"feature_sidecar_gap_policy_invalid:{gap_policy}")
    if (
        gap_policy == "exclude_incomplete_bucket"
        and scoped.get("data_quality_schema_version")
        != "feature_sidecar_data_quality_v2"
    ):
        raise ValueError("feature_sidecar_gap_policy_schema_invalid")
    if scoped.get("symbol"):
        scoped["symbol"] = f"{asset_symbol(asset)}USDT"
    if scoped.get("pair"):
        scoped["pair"] = asset
    return [scoped]


def asset_discovery_readiness(
    market_state: dict[str, Any],
    asset: str,
    micro_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Gate asset identity/OHLCV only; each alpha owns its true dependencies."""
    roles = market_state.get("asset_roles")
    roles = roles if isinstance(roles, dict) else {}
    role = roles.get(asset) if isinstance(roles.get(asset), dict) else {}
    identity = role.get("identity") if isinstance(role.get("identity"), dict) else {}
    coverage = role.get("data_coverage") if isinstance(role.get("data_coverage"), dict) else {}
    inputs = market_state.get("research_input_state")
    inputs = inputs if isinstance(inputs, dict) else {}
    ohlcv_key = asset_input_key(asset)
    ohlcv = inputs.get(ohlcv_key) if isinstance(inputs.get(ohlcv_key), dict) else {}
    micro_state = micro_state if isinstance(micro_state, dict) else read_json(MICROSTRUCTURE_STATE)
    asset_state = micro_state.get("asset_state")
    asset_state = asset_state if isinstance(asset_state, dict) else {}
    micro = asset_state.get(asset) if isinstance(asset_state.get(asset), dict) else {}
    streams = micro.get("streams") if isinstance(micro.get("streams"), dict) else {}
    diagnostic_streams = {"basis", "open_interest", "taker_buy_sell"}
    stream_ready = {
        name: bool(
            isinstance(streams.get(name), dict)
            and streams[name].get("research_input_ready") is True
        )
        for name in sorted(diagnostic_streams)
    }
    reasons: list[str] = []
    if role.get("role") not in {"HOT_ALPHA", "WARM_CHALLENGER"}:
        reasons.append("asset_role_not_research_eligible")
    if identity.get("identity_ok") is not True:
        reasons.append("asset_identity_not_verified")
    if ohlcv.get("ready") is not True:
        reasons.append(f"missing_market_input:{ohlcv_key}")
    return {
        "asset": asset,
        "asset_role": role.get("role"),
        "ready": not reasons,
        "reasons": reasons,
        "identity_ok": identity.get("identity_ok") is True,
        "ohlcv_input_key": ohlcv_key,
        "ohlcv_ready": ohlcv.get("ready") is True,
        "requested_window_ready": coverage.get("requested_window_ready") is True,
        "microstructure_historical_input_ready": micro.get("historical_input_ready") is True,
        "microstructure_streams": stream_ready,
        "readiness_basis": "asset_identity_plus_ohlcv; alpha_dependencies_are_scoped_per_card",
        "deterministic_validation_window_is_separate": True,
    }


def required_microstructure_stream_readiness(
    micro_state: dict[str, Any],
    asset: str,
    required_streams: list[str] | tuple[str, ...] | None,
) -> tuple[dict[str, Any], list[str]]:
    """Resolve only the streams explicitly required by one research card."""
    names = sorted({str(name).strip() for name in required_streams or [] if name})
    asset_state = micro_state.get("asset_state")
    asset_state = asset_state if isinstance(asset_state, dict) else {}
    row = asset_state.get(asset)
    row = row if isinstance(row, dict) else {}
    streams = row.get("streams")
    streams = streams if isinstance(streams, dict) else {}
    readiness: dict[str, Any] = {}
    missing: list[str] = []
    for name in names:
        stream = streams.get(name)
        stream = stream if isinstance(stream, dict) else {}
        ready = stream.get("research_input_ready") is True
        readiness[name] = {
            "research_input_ready": ready,
            "last_timestamp_ms": stream.get("last_timestamp_ms"),
            "status": stream.get("status"),
            "reason": stream.get("reason"),
        }
        if not ready:
            missing.append(name)
    return readiness, missing


def rolling_z_crossings(values: list[tuple[int, float]], window: int = 72) -> int:
    history: deque[float] = deque(maxlen=window)
    previous_extreme = False
    crossings = 0
    for _, value in values:
        zscore = None
        if len(history) >= max(24, window // 2):
            scale = pstdev(history)
            if scale > 0:
                zscore = (value - fmean(history)) / scale
        extreme = bool(zscore is not None and abs(zscore) >= 1.5)
        if extreme and not previous_extreme:
            crossings += 1
        previous_extreme = extreme
        history.append(value)
    return crossings


def rolling_z_values(
    values: list[tuple[int, float]], window: int = 72
) -> list[tuple[int, float]]:
    """Return lag-safe rolling z-scores using only prior observations."""
    history: deque[float] = deque(maxlen=window)
    rows: list[tuple[int, float]] = []
    for timestamp, value in values:
        if len(history) >= max(24, window // 2):
            scale = pstdev(history)
            if scale > 0:
                rows.append((timestamp, (value - fmean(history)) / scale))
        history.append(value)
    return rows


def rolling_variance_compression_events(
    values: list[tuple[int, float]],
    *,
    variance_window: int = 24,
    baseline_window: int = 120,
    minimum_baseline: int = 48,
    compression_z: float = -1.5,
    minimum_abs_flow: float = 0.12,
    flow_z_threshold: float = 1.0,
) -> int:
    """Count lag-safe episodes for the reviewed flow-variance transform.

    Each current variance uses only completed prior flow observations.  The
    comparison baseline is built from earlier variances, so this radar count
    cannot use the event candle or any future outcome.  The Worker repeats the
    same transform on its checksum-pinned sidecar during validation.
    """
    if len(values) <= variance_window + minimum_baseline:
        return 0
    variances: list[tuple[int, float, float, float | None]] = []
    raw = [value for _, value in values]
    for index in range(variance_window + 1, len(raw)):
        prior = raw[index - variance_window - 1:index - 1]
        if len(prior) != variance_window:
            continue
        variance = pvariance(prior)
        history = [item[1] for item in variances[-baseline_window:]]
        zscore = None
        if len(history) >= minimum_baseline:
            scale = pstdev(history)
            if scale > 0:
                zscore = (variance - fmean(history)) / scale
        prior_flow = raw[index - 1]
        flow_history = raw[max(0, index - baseline_window - 1):index - 1]
        flow_z = None
        if len(flow_history) >= minimum_baseline:
            scale = pstdev(flow_history)
            if scale > 0:
                flow_z = (prior_flow - fmean(flow_history)) / scale
        variances.append((values[index][0], variance, abs(prior_flow), flow_z))
    episodes = 0
    previous = False
    for index, (_, variance, flow_abs, flow_z) in enumerate(variances):
        history = [
            item[1] for item in variances[max(0, index - baseline_window):index]
        ]
        variance_z = None
        if len(history) >= minimum_baseline:
            scale = pstdev(history)
            if scale > 0:
                variance_z = (variance - fmean(history)) / scale
        current = bool(
            flow_abs >= minimum_abs_flow
            and flow_z is not None
            and abs(flow_z) >= flow_z_threshold
            and variance_z is not None
            and variance_z <= compression_z
        )
        if current and not previous:
            episodes += 1
        previous = current
    return episodes


def episode_count(flags: list[bool]) -> int:
    episodes = 0
    previous = False
    for current in flags:
        if current and not previous:
            episodes += 1
        previous = current
    return episodes


def sealed_knowledge_cutoff(candidate_state: dict[str, Any]) -> str | None:
    """Return the earliest protected cutoff, including repairable candidates.

    A malformed candidate can be stuck in ``BLOCKED_INVALID_ARTIFACT`` before
    the normal parked stage is restored.  Losing its seal at that point makes
    the compiler omit the sidecar cutoff needed to repair the same contract,
    creating a cross-organ deadlock.  Sealed, non-terminal candidates retain
    their cutoff while the contract engine repairs the execution metadata.
    """
    cutoffs: list[str] = []
    for row in candidate_state.get("candidates") or []:
        seal = row.get("oos_seal") if isinstance(row.get("oos_seal"), dict) else {}
        cutoff = str(seal.get("knowledge_cutoff") or "")
        stage = str(row.get("stage") or "")
        if (
            not stage.startswith("COLD_ARCHIVE_")
            and seal.get("reuse_for_future_hypotheses_forbidden") is True
            and str(seal.get("state") or "").startswith("SEALED")
            and len(cutoff) == 8
            and cutoff.isdigit()
        ):
            cutoffs.append(cutoff)
    return min(cutoffs) if cutoffs else None


def microstructure_event_counts(
    knowledge_cutoff: str | None, asset: str = HOT_ASSET, *,
    source_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = source_snapshot if source_snapshot is not None else read_jsonl_tail(
        MICROSTRUCTURE, limit=50000, max_bytes=64 * 1024 * 1024,
        include_recovered=True,
    )
    cutoff_ms = None
    if knowledge_cutoff:
        cutoff_end = datetime.strptime(knowledge_cutoff, "%Y%m%d").replace(
            tzinfo=timezone.utc
        ) + timedelta(days=1)
        cutoff_ms = int(cutoff_end.timestamp() * 1000)
    latest: dict[tuple[str, int], dict[str, Any]] = {}
    rows_excluded_after_cutoff = 0
    for row in source.get("records") or []:
        if row.get("pair") != asset:
            continue
        metric = str(row.get("metric") or "")
        timestamp = int(row.get("timestamp_ms") or 0)
        if cutoff_ms is not None and timestamp >= cutoff_ms:
            rows_excluded_after_cutoff += 1
            continue
        if metric and timestamp:
            latest[(metric, timestamp)] = row
    by_metric: dict[str, list[tuple[int, float]]] = {}
    for (metric, timestamp), row in latest.items():
        values = row.get("values") if isinstance(row.get("values"), dict) else {}
        raw = None
        if metric == "basis":
            raw = values.get("basisRate")
        elif metric == "taker_buy_sell":
            ratio = safe_float(values.get("buySellRatio"))
            raw = math.log(max(ratio, 0.01)) if ratio is not None else None
        elif metric == "open_interest":
            raw = values.get("sumOpenInterestValue")
        number = safe_float(raw)
        if number is not None:
            by_metric.setdefault(metric, []).append((timestamp, number))
    for rows in by_metric.values():
        rows.sort()
    oi_raw = by_metric.get("open_interest") or []
    oi_changes: list[tuple[int, float]] = []
    for index in range(12, len(oi_raw)):
        prior = oi_raw[index - 12][1]
        current = oi_raw[index][1]
        if prior > 0:
            oi_changes.append((oi_raw[index][0], current / prior - 1.0))
    flow_z = dict(rolling_z_values(by_metric.get("taker_buy_sell") or []))
    oi_z = dict(rolling_z_values(oi_changes, window=120))
    interaction_events = 0
    previous_extreme = False
    deleveraging_flags: list[bool] = []
    divergence_flags: list[bool] = []
    for timestamp in sorted(set(flow_z) & set(oi_z)):
        extreme = abs(flow_z[timestamp]) >= 1.5 and oi_z[timestamp] >= 1.0
        if extreme and not previous_extreme:
            interaction_events += 1
        previous_extreme = extreme
        divergence_flags.append(extreme)
        deleveraging_flags.append(
            abs(flow_z[timestamp]) >= 1.0 and oi_z[timestamp] <= -1.0
        )
    timestamps = sorted(
        timestamp for rows in by_metric.values() for timestamp, _ in rows
    )
    span_days = (
        (timestamps[-1] - timestamps[0]) / 86_400_000 if timestamps else 0.0
    )
    return {
        "asset": asset,
        "span_days": round(span_days, 3),
        "basis_dislocation": rolling_z_crossings(by_metric.get("basis") or []),
        "taker_flow_imbalance": rolling_z_crossings(
            by_metric.get("taker_buy_sell") or []
        ),
        "open_interest_impulse": rolling_z_crossings(oi_changes, window=120),
        "positioning_flow_confirmation": interaction_events,
        "flow_oi_deleveraging": episode_count(deleveraging_flags),
        # This is the flow/OI precondition count. The worker applies the
        # lagged-price-disagreement filter during deterministic validation.
        "taker_flow_oi_divergence": episode_count(divergence_flags),
        "taker_flow_variance_compression": rolling_variance_compression_events(
            by_metric.get("taker_buy_sell") or []
        ),
        "cutoff_input_sha256": stable_hash([
            {
                "metric": metric,
                "timestamp_ms": timestamp,
                "value": number,
            }
            for metric, rows in sorted(by_metric.items())
            for timestamp, number in rows
        ]),
        "rows_read": len(source.get("records") or []),
        "parse_errors": len(source.get("errors") or []),
        "quarantined_records": len(source.get("quarantined") or []),
        "structural_warnings": source.get("structural_warnings") or [],
        "reader": "jsonl_safe_reader.read_jsonl_tail",
        "knowledge_cutoff": knowledge_cutoff,
        "rows_excluded_after_cutoff": rows_excluded_after_cutoff,
    }


def compatible_rows(
    registry: dict[str, Any], section: str, alpha: str
) -> list[tuple[str, dict[str, Any]]]:
    return [
        (name, row)
        for name, row in (registry.get(section) or {}).items()
        if alpha in set(row.get("compatible_alphas") or [])
    ]


def _candidate_failure_classification(row: dict[str, Any]) -> str:
    explicit = str(
        row.get("failure_classification")
        or row.get("classification")
        or row.get("verdict")
        or ""
    ).upper()
    if explicit:
        return explicit
    evaluation = (row.get("evaluations") or {}).get("discovery") or {}
    checks = evaluation.get("checks") or {}
    if (
        checks.get("data_continuity") is not False
        and (
            checks.get("net_after_fee") is False
            or checks.get("profit_factor") is False
        )
    ):
        return "ECONOMIC_REJECT"
    stage = str(row.get("stage") or "").upper()
    return "REJECT" if stage.startswith("COLD_ARCHIVE") else stage


def _mechanism_dimensions(row: dict[str, Any]) -> dict[str, Any]:
    """Read mechanism dimensions from every supported lineage projection."""
    for key in ("mechanism_dimensions", "dimensions"):
        value = row.get(key)
        if isinstance(value, dict) and value:
            return value
    mechanism_spec = row.get("mechanism_spec")
    if isinstance(mechanism_spec, dict):
        value = mechanism_spec.get("dimensions")
        if isinstance(value, dict) and value:
            return value
    return {}


def _parent_failure_proof_rows(
    candidate_state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Project explicit parent proofs into the failure-memory read model.

    Parent proofs are the canonical candidate-local evidence for derived
    mechanisms.  They must remain usable even while the child artifact is
    being repaired and therefore is not yet in a terminal stage.
    """
    candidates = [
        row for row in candidate_state.get("candidates") or []
        if isinstance(row, dict)
    ]
    by_id = {
        str(row.get("candidate_id") or ""): row
        for row in candidates
        if row.get("candidate_id")
    }
    projected: list[dict[str, Any]] = []
    for child in candidates:
        proof = child.get("parent_failure_proof")
        if not isinstance(proof, list):
            continue
        for item in proof:
            if not isinstance(item, dict) or not item.get("candidate_id"):
                continue
            row = dict(item)
            parent = by_id.get(str(item.get("candidate_id")))
            dimensions = _mechanism_dimensions(row)
            if not dimensions and parent:
                dimensions = _mechanism_dimensions(parent)
            if dimensions:
                row["mechanism_dimensions"] = dimensions
            if row.get("economic_reject") is True and not row.get(
                "failure_classification"
            ):
                row["failure_classification"] = "ECONOMIC_REJECT"
            projected.append(row)
    return projected


def failure_memory_rows(
    memory: dict[str, Any], candidate_state: dict[str, Any]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in ("terminal_candidates", "failure_clusters", "records", "failures"):
        value = memory.get(key)
        if isinstance(value, list):
            rows.extend(row for row in value if isinstance(row, dict))
    rows.extend(
        row for row in candidate_state.get("candidates") or []
        if isinstance(row, dict)
        and str(row.get("stage") or "").startswith(
            ("COLD_ARCHIVE_", "RESEARCH_VALIDATED_")
        )
    )
    rows.extend(_parent_failure_proof_rows(candidate_state))
    unique: dict[str, dict[str, Any]] = {}
    for row in rows:
        candidate_id = str(row.get("candidate_id") or row.get("parent_candidate_id") or "")
        dimensions = _mechanism_dimensions(row)
        key = candidate_id or stable_hash({
            "dimensions": dimensions,
            "classification": _candidate_failure_classification(row),
        })
        existing = unique.get(key)
        if existing is None:
            unique[key] = dict(row)
            continue
        # The failure-memory projector deliberately emits both a rich terminal
        # record and a compact cluster record.  Preserve the rich lineage while
        # allowing the compact record to add an explicit classification.
        merged = dict(existing)
        for field, value in row.items():
            if value not in (None, "", [], {}):
                merged[field] = value
        unique[key] = merged
    return [unique[key] for key in sorted(unique)]


def select_failure_conditioned_parents(
    alpha: dict[str, Any], rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    operator = alpha.get("failure_conditioned_operator")
    if not isinstance(operator, dict):
        return [], []
    selected: list[dict[str, Any]] = []
    missing: list[str] = []
    for condition in operator.get("parents") or []:
        expected_alpha = str(condition.get("alpha") or "")
        accepted = {
            str(value).upper()
            for value in condition.get("failure_classifications") or []
        }
        matches = []
        for row in rows:
            dimensions = _mechanism_dimensions(row)
            row_alpha = str(dimensions.get("alpha") or row.get("alpha") or "")
            classification = _candidate_failure_classification(row)
            if row_alpha == expected_alpha and (not accepted or classification in accepted):
                matches.append(row)
        matches.sort(key=lambda row: str(row.get("candidate_id") or ""))
        if not matches:
            missing.append(expected_alpha or stable_hash(condition)[:12])
            continue
        row = matches[0]
        evaluation = (row.get("evaluations") or {}).get("discovery") or {}
        selected.append({
            "candidate_id": row.get("candidate_id"),
            "alpha": expected_alpha,
            "failure_classification": _candidate_failure_classification(row),
            "stage": row.get("stage"),
            "canonical_execution_id": evaluation.get("canonical_execution_id"),
            "evidence_ref": evaluation.get("evidence_ref") or row.get("evidence_ref"),
        })
    return selected, missing


def candidate_has_economic_observation(row: dict[str, Any]) -> bool:
    """Return true only after canonical economic evidence exists.

    A validated artifact reserves its identity but is not a trial.  Keeping
    those states separate prevents a worker-capacity wait from consuming the
    one-shot family budget while still blocking renamed duplicate artifacts.
    """
    evaluations = row.get("evaluations")
    if not isinstance(evaluations, dict):
        return False
    return any(
        isinstance(evaluation, dict)
        and bool(
            evaluation.get("canonical_execution_id")
            or evaluation.get("evidence_ref")
        )
        for evaluation in evaluations.values()
    )


def candidate_artifact_is_current(row: dict[str, Any]) -> bool:
    """Return true only for a hash-verified, loadable current artifact.

    Candidate existence reserves a lineage identity, but it is not proof that
    the previously materialized artifact is still valid.  Invalid or stale
    artifacts must be repairable without being treated as a permanent family
    reservation.
    """
    if not bool(row.get("loadable_contract")):
        return False
    lifecycle = row.get("artifact_lifecycle")
    if not isinstance(lifecycle, dict) or lifecycle.get("state") != "VALIDATED":
        return False
    declared = str(
        row.get("artifact_sha256")
        or lifecycle.get("artifact_sha256")
        or ""
    )
    actual = str(row.get("artifact_sha256_actual") or "")
    if not declared or not actual or declared != actual:
        return False
    return not bool(row.get("validation_errors"))


def candidate_family_lineage(
    row: dict[str, Any], registry: dict[str, Any]
) -> str:
    dimensions = row.get("mechanism_dimensions") or row.get("dimensions") or {}
    alpha = (registry.get("alphas") or {}).get(dimensions.get("alpha")) or {}
    spec = row.get("mechanism_spec") or {}
    dag = spec.get("typed_mechanism_dag") or alpha.get("typed_mechanism_dag")
    family_sha = str(row.get("mechanism_family_lineage_sha256") or "")
    if dag:
        family_sha = build_typed_identity(
            dag,
            asset=str(row.get("execution_asset") or HOT_ASSET),
            thresholds={},
            knowledge_cutoff=None,
            cutoff_input_sha256=None,
            failure_condition_sha256=None,
            evidence_gap="",
        )["mechanism_family_lineage_sha256"]
    return family_sha


def historical_economic_observations() -> list[dict[str, Any]]:
    """Read canonical observations for lineage admission, never raw snapshots."""
    result = read_jsonl_tail(
        STRUCTURED, limit=12000, max_bytes=64 * 1024 * 1024, include_recovered=True
    )
    projection = canonicalize_records(result.get("records") or [])
    return [
        row for row in projection.get("records") or []
        if isinstance(row, dict) and is_economic_execution(row)
    ]


def build_state() -> dict[str, Any]:
    import autonomous_development as autonomous
    if autonomous.active(ROOT):
        return autonomous.compiler_state(ROOT)
    registry = read_json(REGISTRY)
    market = read_json(MARKET_STATE)
    candidate_state = read_json(CANDIDATE_STATE)
    failure_memory = read_json(FAILURE_MEMORY)
    micro_state = read_json(MICROSTRUCTURE_STATE)
    knowledge_cutoff = sealed_knowledge_cutoff(candidate_state)
    # One immutable read per refresh; no cache survives a source revision.
    microstructure_snapshot = read_jsonl_tail(
        MICROSTRUCTURE, limit=50000, max_bytes=64 * 1024 * 1024,
        include_recovered=True,
    )
    count_cache: dict[tuple[str | None, str], dict[str, Any]] = {}

    def event_counts(cutoff: str | None, asset: str) -> dict[str, Any]:
        key = (cutoff, asset)
        if key not in count_cache:
            count_cache[key] = microstructure_event_counts(
                cutoff, asset, source_snapshot=microstructure_snapshot,
            )
        return count_cache[key]

    asset_readiness = {
        asset: asset_discovery_readiness(market, asset, micro_state)
        for asset in DISCOVERY_ASSETS
    }
    discovery_assets = [
        asset for asset in DISCOVERY_ASSETS
        if asset_readiness[asset]["ready"]
    ]
    asset_counts = {
        asset: event_counts(knowledge_cutoff, asset)
        for asset in DISCOVERY_ASSETS
    }
    counts = asset_counts.get(HOT_ASSET) or event_counts(
        knowledge_cutoff, HOT_ASSET
    )
    microstructure_state_sha = str(
        micro_state.get("state_sha256")
        or micro_state.get("state_fingerprint")
        or ""
    )
    failure_rows = failure_memory_rows(failure_memory, candidate_state)
    failure_memory_fingerprint = str(
        failure_memory.get("state_fingerprint")
        or failure_memory.get("memory_fingerprint")
        or stable_hash([
            {
                "candidate_id": row.get("candidate_id"),
                "dimensions": _mechanism_dimensions(row),
                "classification": _candidate_failure_classification(row),
            }
            for row in failure_rows
        ])
    )
    candidate_rows = [
        row for row in candidate_state.get("candidates") or []
        if isinstance(row, dict)
    ]
    historical_observations = historical_economic_observations()
    materialized_candidates = {
        str(row.get("candidate_id") or "")
        for row in candidate_rows
        if candidate_artifact_is_current(row)
    }
    observed_rows = [
        row for row in candidate_rows if candidate_has_economic_observation(row)
    ]
    observed_candidates = {
        str(row.get("candidate_id") or "") for row in observed_rows
    }
    observed_candidates.update(
        str(row.get("candidate_id") or "")
        for row in historical_observations
        if row.get("candidate_id")
    )
    reserved_family_lineages = {
        family_sha
        for row in candidate_rows
        if candidate_artifact_is_current(row)
        and (family_sha := candidate_family_lineage(row, registry))
    }
    observed_family_lineages: dict[str, int] = {}
    historical_family_assets: set[tuple[str, str]] = set()
    historical_asset_instances: set[str] = set()
    for row in historical_observations:
        family_sha = str(row.get("mechanism_family_lineage_sha256") or "")
        asset = _identity_asset(row)
        semantic = str(
            row.get("semantic_lineage_sha256")
            or row.get("asset_instance_sha256")
            or ""
        )
        if family_sha:
            observed_family_lineages[family_sha] = (
                observed_family_lineages.get(family_sha, 0) + 1
            )
            if asset:
                historical_family_assets.add((family_sha, asset))
        if semantic:
            historical_asset_instances.add(semantic)
    # A candidate-state observation can exist before the structured ledger is
    # projected (for example while an inbox row is being absorbed).  It is a
    # conservative fallback for family budgeting, not a second truth source.
    if not historical_observations:
        for row in observed_rows:
            family_sha = candidate_family_lineage(row, registry)
            if family_sha:
                observed_family_lineages[family_sha] = (
                    observed_family_lineages.get(family_sha, 0) + 1
                )
    inputs = market.get("research_input_state")
    inputs = inputs if isinstance(inputs, dict) else {}
    cards: list[dict[str, Any]] = []
    for execution_asset in discovery_assets:
        for alpha_name, alpha in (registry.get("alphas") or {}).items():
            origin_assets = {
                str(value) for value in alpha.get("origin_assets") or []
            }
            if origin_assets and execution_asset not in origin_assets:
                continue
            # ``None`` means this reviewed alpha has no sealed cutoff.  Keep
            # that absence typed; stringifying it creates an invalid date and
            # makes a normal post-terminal discovery refresh crash.
            alpha_cutoff = alpha.get("knowledge_cutoff") or knowledge_cutoff
            counts_for_asset = event_counts(
                alpha_cutoff, execution_asset
            )
            worker_gate = worker_capability_gate(alpha)
            sidecars = feature_sidecar_spec(
                alpha, alpha_cutoff, execution_asset
            )
            responses = compatible_rows(registry, "responses", alpha_name)
            regimes = compatible_rows(registry, "regimes", alpha_name)
            exits = compatible_rows(registry, "exits", alpha_name)
            for (
                response_name,
                response,
                regime_name,
                regime,
                exit_name,
                exit_row,
            ) in (
                (*response_item, *regime_item, *exit_item)
                for response_item, regime_item, exit_item in product(
                    responses, regimes, exits
                )
            ):
                    dimensions = {
                        "alpha": alpha_name,
                        "response": response_name,
                        "regime": regime_name,
                        "exit": exit_name,
                    }
                    grammar_version = str(
                        alpha.get("grammar_version")
                        or "typed_opportunity_compiler_v1"
                    )
                    mechanism_id = str(
                        alpha.get("mechanism_id")
                        or f"{alpha_name}_{response_name}_v1"
                    )
                    class_version = "V1"
                    if grammar_version == "typed_opportunity_compiler_v2":
                        mechanism_id = (
                            f"{alpha_name}_{response_name}_"
                            f"{stable_hash(dimensions)[:10]}_v2"
                        )
                        class_version = "V2"
                    candidate_id = str(
                        alpha.get("candidate_id")
                        or f"{asset_slug(execution_asset)}_{mechanism_id}"
                    )
                    origin_assets = {
                        str(value).strip().upper()
                        for value in alpha.get("origin_assets") or []
                        if value
                    }
                    is_asset_transfer_replication = bool(
                        execution_asset != HOT_ASSET
                        and (not origin_assets or HOT_ASSET in origin_assets)
                    )
                    evidence_independence_class = (
                        "ASSET_TRANSFER_REPLICATION_NOT_NEW_MECHANISM"
                        if is_asset_transfer_replication
                        else (
                            alpha.get("evidence_independence_class")
                            or "ORIGIN_ASSET_MECHANISM"
                        )
                    )
                    replication_of_candidate_id = (
                        f"{asset_slug(HOT_ASSET)}_{mechanism_id}"
                        if is_asset_transfer_replication
                        else alpha.get("replication_of_candidate_id")
                    )
                    default_class_name = asset_symbol(execution_asset) + "".join(
                        token.title()
                        for token in re.sub(r"_v\d+$", "", mechanism_id).split("_")
                    ) + class_version
                    strategy_class = str(
                        alpha.get("strategy_class") or default_class_name
                    )
                    artifact_file = str(
                        alpha.get("artifact_file") or f"{strategy_class}.py"
                    )
                    required = [
                        asset_scoped_name(name, execution_asset)
                        for name in alpha.get("required_market_inputs") or []
                    ]
                    required_microstructure_streams = [
                        str(name).strip()
                        for name in alpha.get("required_microstructure_streams") or []
                        if str(name).strip()
                    ]
                    microstructure_stream_readiness, missing_microstructure_streams = (
                        required_microstructure_stream_readiness(
                            micro_state,
                            execution_asset,
                            required_microstructure_streams,
                        )
                    )
                    hub_snapshot_missing = [
                        name for name in required
                        if not bool((inputs.get(name) or {}).get("ready"))
                    ]
                    sidecar_provided = {
                        asset_scoped_name(name, execution_asset)
                        for name in alpha.get("sidecar_provides_market_inputs") or []
                    }
                    worker_provided = sidecar_provided | {
                        asset_scoped_name(name, execution_asset)
                        for name in alpha.get("worker_provides_market_inputs") or []
                    }
                    missing = [
                        name for name in hub_snapshot_missing
                        if name not in worker_provided
                        or (
                            name in sidecar_provided
                            and not sidecars
                        )
                    ]
                    planned_input_days = int(
                        alpha.get("sidecar_history_days") or 0
                    )
                    effective_input_span = float(
                        planned_input_days
                        if sidecars
                        else counts_for_asset["span_days"]
                    )
                    span_ok = effective_input_span >= float(
                        alpha.get("minimum_input_days") or 0
                    )
                    event_count = int(counts_for_asset.get(alpha_name) or 0)
                    event_count_gate = bool(alpha.get("event_count_gate", True))
                    events_ok = (
                        event_count >= int(alpha.get("minimum_extreme_events") or 0)
                        if event_count_gate else True
                    )
                    executable = bool(alpha.get("executable"))
                    observed = candidate_id in observed_candidates
                    artifact_materialized = candidate_id in materialized_candidates
                    parent_failure_rows, missing_parent_conditions = (
                        select_failure_conditioned_parents(alpha, failure_rows)
                    )
                    required_parents = sorted(
                        str(row.get("candidate_id") or "")
                        for row in parent_failure_rows
                        if row.get("candidate_id")
                    )
                    parent_gate_passed = not missing_parent_conditions
                    failure_condition_sha = stable_hash({
                        "operator": alpha.get("failure_conditioned_operator") or {},
                        "parents": [
                            {
                                "candidate_id": row.get("candidate_id"),
                                "alpha": row.get("alpha"),
                                "classification": row.get("failure_classification"),
                            }
                            for row in parent_failure_rows
                        ],
                    }) if alpha.get("failure_conditioned_operator") else ""
                    typed_dag = normalize_typed_mechanism_dag(
                        alpha.get("typed_mechanism_dag") or {}
                    )
                    admission_contract = alpha.get("admission_contract") or {}
                    if admission_contract:
                        if stable_hash(admission_contract) != str(
                            alpha.get("admission_contract_sha256") or ""
                        ):
                            raise ValueError("admission_contract_sha256_mismatch")
                        if str(admission_contract.get("admission_id") or "") != str(
                            alpha.get("admission_id") or ""
                        ):
                            raise ValueError("admission_contract_id_mismatch")
                    builder_translation = alpha.get(
                        "builder_translation_contract"
                    ) or {}
                    if builder_translation and stable_hash(
                        builder_translation
                    ) != str(
                        alpha.get("builder_translation_contract_sha256") or ""
                    ):
                        raise ValueError(
                            "builder_translation_contract_sha256_mismatch"
                        )
                    execution_contract = alpha.get("execution_contract") or {}
                    execution_contract_sha = ""
                    if execution_contract:
                        execution_contract = validate_execution_contract(
                            execution_contract
                        )
                        if str(
                            execution_contract.get(
                                "builder_translation_contract_sha256"
                            ) or ""
                        ) != str(
                            alpha.get("builder_translation_contract_sha256") or ""
                        ):
                            raise ValueError(
                                "execution_builder_translation_sha256_mismatch"
                            )
                        execution_contract_sha = stable_hash(execution_contract)
                    identities = build_typed_identity(
                        typed_dag,
                        asset=execution_asset,
                        thresholds=alpha.get("thresholds") or {},
                        knowledge_cutoff=alpha_cutoff,
                        cutoff_input_sha256=counts_for_asset.get("cutoff_input_sha256"),
                        failure_condition_sha256=failure_condition_sha,
                        evidence_gap=str(
                            (alpha.get("failure_conditioned_operator") or {}).get(
                                "operator"
                            )
                            or alpha_name
                        ),
                        execution_contract_sha256=execution_contract_sha or None,
                    )
                    family_sha = identities["mechanism_family_lineage_sha256"]
                    logical_observation_match = bool(
                        (family_sha, execution_asset.strip().upper())
                        in historical_family_assets
                        or identities["asset_instance_sha256"]
                        in historical_asset_instances
                    )
                    observed = bool(observed or logical_observation_match)
                    family_trial_count = observed_family_lineages.get(family_sha, 0)
                    family_reserved = family_sha in reserved_family_lineages
                    family_trial_budget = int(
                        alpha.get("family_trial_budget")
                        or (registry.get("policy") or {}).get(
                            "maximum_trials_per_mechanism_family"
                        )
                        or 1
                    )
                    family_budget_passed = family_trial_count < family_trial_budget
                    data_gate_passed = bool(
                        not missing
                        and not missing_microstructure_streams
                        and span_ok
                        and counts_for_asset["parse_errors"] == 0
                        and counts_for_asset.get("cutoff_input_sha256")
                        and microstructure_state_sha
                    )
                    eligible = bool(
                        executable
                        and not observed
                        and not artifact_materialized
                        and not family_reserved
                        and data_gate_passed
                        and events_ok
                        and parent_gate_passed
                        and family_budget_passed
                        and worker_gate["passed"]
                    )
                    feature_tags = sorted(
                        {
                            "compositional_mechanism_v4",
                            "dual_direction",
                            "event_entry",
                            *[str(tag) for tag in alpha.get("feature_tags") or []],
                            *[str(tag) for tag in response.get("feature_tags") or []],
                            *[str(tag) for tag in regime.get("feature_tags") or []],
                            *[str(tag) for tag in exit_row.get("feature_tags") or []],
                        }
                    )
                    semantic_sha = identities["asset_instance_sha256"]
                    spec = {
                        "mechanism_id": mechanism_id,
                        "grammar_version": grammar_version,
                        "dimensions": dimensions,
                        "thresholds": alpha.get("thresholds") or {},
                        "feature_tags": feature_tags,
                        "data_pairs": [execution_asset],
                        "informative_pairs": [
                            {
                                **item,
                                "pair": asset_scoped_pair(
                                    item.get("pair"), execution_asset
                                ),
                            }
                            for item in alpha.get("informative_pairs") or []
                        ],
                        "feature_sidecars": sidecars,
                        "required_worker_capabilities": worker_gate[
                            "required_capabilities"
                        ],
                        "required_worker_version": worker_gate[
                            "required_worker_version"
                        ],
                        "typed_mechanism_dag": typed_dag,
                        "required_microstructure_streams": (
                            required_microstructure_streams
                        ),
                        "microstructure_stream_readiness": (
                            microstructure_stream_readiness
                        ),
                        **identities,
                        "semantic_lineage_sha256": semantic_sha,
                    }
                    if admission_contract:
                        spec.update({
                            "admission_id": alpha.get("admission_id"),
                            "admission_contract": admission_contract,
                            "admission_contract_sha256": alpha.get(
                                "admission_contract_sha256"
                            ),
                        })
                    if builder_translation:
                        spec.update({
                            "builder_translation_contract": builder_translation,
                            "builder_translation_contract_sha256": alpha.get(
                                "builder_translation_contract_sha256"
                            ),
                        })
                    if execution_contract:
                        spec.update({
                            "execution_contract": execution_contract,
                            "execution_contract_sha256": execution_contract_sha,
                        })
                    if alpha.get("selection_protocol") or alpha.get(
                        "experiment_type"
                    ):
                        spec.update({
                            "selection_protocol": alpha.get(
                                "selection_protocol"
                            ) or "pre_registered_one_shot_no_parameter_search",
                            "experiment_type": alpha.get("experiment_type")
                            or "MECHANISM",
                        })
                    if alpha.get("failure_conditioned_operator"):
                        spec.update({
                            "parent_candidate_ids": required_parents,
                            "parent_alphas": alpha.get("parent_alphas") or [],
                            "failure_conditioned_operator": alpha.get(
                                "failure_conditioned_operator"
                            ),
                            "failure_condition_sha256": failure_condition_sha,
                            "selection_protocol": alpha.get("selection_protocol"),
                            "experiment_type": alpha.get("experiment_type")
                            or "MECHANISM",
                        })
                    blocked_reasons = [
                        *[
                            f"failure_parent_not_found:{value}"
                            for value in missing_parent_conditions
                        ],
                    ]
                    blocked_reasons.extend(
                        f"missing_market_input:{value}" for value in missing
                    )
                    blocked_reasons.extend(
                        f"missing_microstructure_stream:{value}"
                        for value in missing_microstructure_streams
                    )
                    if not span_ok:
                        blocked_reasons.append("insufficient_input_span")
                    if not microstructure_state_sha:
                        blocked_reasons.append("microstructure_state_sha256_missing")
                    if counts_for_asset["parse_errors"]:
                        blocked_reasons.append("microstructure_parse_errors")
                    if not events_ok:
                        blocked_reasons.append("insufficient_independent_event_episodes")
                    if observed:
                        blocked_reasons.append("candidate_economic_trial_observed")
                    elif artifact_materialized:
                        blocked_reasons.append(
                            "candidate_artifact_materialized_pending_lifecycle"
                        )
                    if family_reserved and not artifact_materialized:
                        blocked_reasons.append(
                            "mechanism_family_reserved_by_materialized_artifact"
                        )
                    if not family_budget_passed:
                        blocked_reasons.append("mechanism_family_trial_budget_exhausted")
                    if not worker_gate["passed"]:
                        blocked_reasons.append(
                            "worker_feature_sidecar_capability_not_active"
                        )
                    cards.append(
                        {
                            "opportunity_id": identities["opportunity_id"],
                            "candidate_id": candidate_id,
                            "execution_asset": execution_asset,
                            "blueprint_id": mechanism_id,
                            "template_id": mechanism_id,
                            "mechanism_id": mechanism_id,
                            "strategy_class": strategy_class,
                            "artifact_file": artifact_file,
                            "family_axis": mechanism_id.rsplit("_v1", 1)[0],
                            "declared_novelty": "__".join(dimensions.values()),
                            "economic_mechanism": alpha.get("economic_mechanism"),
                            "expected_regime": regime_name,
                            "hypothesis": alpha.get("hypothesis"),
                            "feature_tags": feature_tags,
                            "required_market_inputs": required,
                            "required_microstructure_streams": (
                                required_microstructure_streams
                            ),
                            "microstructure_stream_readiness": (
                                microstructure_stream_readiness
                            ),
                            "missing_market_inputs": missing,
                            "hub_snapshot_missing_market_inputs": hub_snapshot_missing,
                            "sidecar_provided_market_inputs": sorted(sidecar_provided),
                            "worker_provided_market_inputs": sorted(worker_provided),
                            "input_readiness_contract": (
                                "worker_execution_must_return_checksum_pinned_input_proof"
                                if worker_provided
                                else "hub_snapshot_readiness"
                            ),
                            "data_pairs": [execution_asset],
                            "informative_pairs": [
                                {
                                    **item,
                                    "pair": asset_scoped_pair(
                                        item.get("pair"), execution_asset
                                    ),
                                }
                                for item in alpha.get("informative_pairs") or []
                            ],
                            "feature_sidecars": sidecars,
                            "required_worker_capabilities": worker_gate[
                                "required_capabilities"
                            ],
                            "required_worker_version": worker_gate[
                                "required_worker_version"
                            ],
                            "worker_capability_gate": worker_gate,
                            "mechanism_spec": spec,
                            "mechanism_spec_sha256": stable_hash(spec),
                            "evidence_independence_class": evidence_independence_class,
                            **(
                                {"replication_of_candidate_id": replication_of_candidate_id}
                                if replication_of_candidate_id
                                else {}
                            ),
                            **(
                                {
                                    "admission_id": alpha.get("admission_id"),
                                    "admission_contract": admission_contract,
                                    "admission_contract_sha256": alpha.get(
                                        "admission_contract_sha256"
                                    ),
                                }
                                if admission_contract else {}
                            ),
                            **(
                                {
                                    "builder_translation_contract": builder_translation,
                                    "builder_translation_contract_sha256": alpha.get(
                                        "builder_translation_contract_sha256"
                                    ),
                                }
                                if builder_translation else {}
                            ),
                            **(
                                {"execution_contract_sha256": execution_contract_sha}
                                if execution_contract else {}
                            ),
                            "typed_mechanism_dag": typed_dag,
                            "typed_mechanism_dag_sha256": identities[
                                "typed_mechanism_dag_sha256"
                            ],
                            "semantic_lineage_sha256": semantic_sha,
                            "mechanism_family_lineage_sha256": family_sha,
                            "asset_instance_sha256": identities[
                                "asset_instance_sha256"
                            ],
                            "mechanism_experiment_sha256": identities[
                                "mechanism_experiment_sha256"
                            ],
                            "identity_contract": {
                                "version": "typed_mechanism_identity_v1",
                                "layer_1_mechanism_family": family_sha,
                                "layer_2_asset_instance": identities[
                                    "asset_instance_sha256"
                                ],
                                "layer_3_experiment": identities[
                                    "mechanism_experiment_sha256"
                                ],
                                "layer_4_opportunity": identities["opportunity_id"],
                                "rename_parameter_asset_copy_is_new_family": False,
                            },
                            "evidence_independence_class": evidence_independence_class,
                            **(
                                {"replication_of_candidate_id": replication_of_candidate_id}
                                if replication_of_candidate_id
                                else {}
                            ),
                            "experiment_type": (
                                "ASSET_REPLICATION"
                                if is_asset_transfer_replication
                                else alpha.get("experiment_type") or "MECHANISM"
                            ),
                            "parent_candidate_ids": required_parents,
                            "parent_failure_proof": parent_failure_rows,
                            "failure_conditioned_operator": alpha.get(
                                "failure_conditioned_operator"
                            ),
                            "failure_condition_sha256": failure_condition_sha,
                            "failure_memory_fingerprint": failure_memory_fingerprint,
                            "selection_protocol": alpha.get("selection_protocol")
                            or "pre_registered_one_shot_no_parameter_search",
                            "multiplicity_family_id": f"family_{family_sha[:20]}",
                            "family_trial_count": family_trial_count,
                            "family_trial_budget": family_trial_budget,
                            "family_trial_budget_passed": family_budget_passed,
                            "family_trial_count_source": (
                                "canonical_candidate_evaluations"
                            ),
                            "information_gain_score": int(
                                alpha.get("information_gain_score")
                                or (100 if executable else 80)
                            ),
                            "event_count": event_count,
                            "event_count_gate": event_count_gate,
                            "minimum_extreme_events": int(
                                alpha.get("minimum_extreme_events") or 0
                            ),
                            "event_thickness_gate_passed": events_ok,
                            "input_span_days": effective_input_span,
                            "radar_observed_span_days": counts_for_asset["span_days"],
                            "input_span_semantics": (
                                "requested_checksum_verified_sidecar_window_pending_worker_proof"
                                if sidecars
                                else "hub_radar_observed_input_span"
                            ),
                            "knowledge_cutoff": alpha_cutoff,
                            "cutoff_input_sha256": counts_for_asset.get(
                                "cutoff_input_sha256"
                            ),
                            "microstructure_state_sha256": microstructure_state_sha,
                            "data_gate_passed": data_gate_passed,
                            "failure_condition_gate_passed": parent_gate_passed,
                            "executable": executable,
                            "blocked_by": (
                                alpha.get("blocked_by")
                                or (blocked_reasons[0] if blocked_reasons else None)
                            ),
                            "blocked_reasons": blocked_reasons,
                            "already_observed": observed,
                            "logical_research_identity": research_identity_projection(
                                {
                                    "mechanism_family_lineage_sha256": family_sha,
                                    "semantic_lineage_sha256": semantic_sha,
                                    "execution_asset": execution_asset,
                                    "timeframe": "1h",
                                    "candidate_stage": "discovery",
                                    "timerange": str(
                                        (alpha.get("windows") or {}).get("discovery")
                                        or ""
                                    ),
                                    "data_requirements": {
                                        "data_pairs": [execution_asset],
                                        "informative_pairs": [
                                            {
                                                **item,
                                                "pair": asset_scoped_pair(
                                                    item.get("pair"), execution_asset
                                                ),
                                            }
                                            for item in alpha.get("informative_pairs") or []
                                        ],
                                        "feature_sidecars": sidecars,
                                        "required_market_inputs": required,
                                        "required_microstructure_streams": (
                                            required_microstructure_streams
                                        ),
                                    },
                                },
                                stage="discovery",
                            ),
                            "logical_observation_match": logical_observation_match,
                            "observed_match_basis": (
                                "candidate_id_or_canonical_logical_identity"
                                if observed else "none"
                            ),
                            "artifact_materialized": artifact_materialized,
                            "economic_trial_observed": observed,
                            "mechanism_family_reserved": family_reserved,
                            "eligible": eligible,
                            "renderer": "mechanism_composition_v4",
                            "generated_by": "research_opportunity_compiler_v1",
                            "research_semantics": "opportunity_input_not_trading_evidence",
                            "outcomes_examined": False,
                            "parent_failure_memory_used": bool(
                                alpha.get("failure_conditioned_operator")
                            ),
                        }
                    )
    eligible_cards = [row for row in cards if row.get("eligible")]
    eligible_cards.sort(
        key=lambda row: (
            -int(row.get("information_gain_score") or 0),
            str(row.get("candidate_id") or ""),
        )
    )
    maximum = int((registry.get("policy") or {}).get("maximum_eligible_cards") or 1)
    selected_ids = {
        row["opportunity_id"] for row in eligible_cards[:maximum]
    }
    for row in cards:
        row["selected"] = row.get("opportunity_id") in selected_ids
    external_blockers = [
        {
            "candidate_id": row.get("candidate_id"),
            "stage": row.get("stage"),
            "dependency": row.get("external_dependency"),
            "failure_reason": row.get("external_failure_reason"),
            "probe_proof": row.get("probe_proof"),
        }
        for row in candidate_rows
        if str(row.get("stage") or "") in {
            "DISCOVERY_EXTERNAL_MARKET_METADATA_WAIT",
            "OOS_EXTERNAL_MARKET_METADATA_WAIT",
        }
    ]
    wait_reason = (
        "EXTERNAL_EXECUTION_PREREQUISITE_WAIT"
        if not selected_ids and external_blockers
        else "NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY"
    )
    root_pointer = read_json(
        ROOT / "00_root_seed" / "current_root_package.json"
    )
    core = {
        "event": "research_opportunity_compiler_state",
        "schema_version": "v3",
        "active_root_revision": root_pointer.get("review_revision")
        or root_pointer.get("revision")
        or root_pointer.get("version"),
        "hot_asset": HOT_ASSET,
        "status": "OPPORTUNITY_READY" if selected_ids else "WAIT_WITH_REASON",
        "reason": "TYPED_EXECUTABLE_OPPORTUNITY_READY" if selected_ids else wait_reason,
        "selected_opportunity_ids": sorted(selected_ids),
        "cards": cards,
        "external_blockers": external_blockers,
        "input_diagnostics": counts,
        "asset_input_diagnostics": asset_counts,
        "discovery_surface": {
            "candidate_assets": list(DISCOVERY_ASSETS),
            "ready_assets": list(discovery_assets),
            "asset_readiness": asset_readiness,
            "asset_count": len(discovery_assets),
            "registry_alpha_count": len(registry.get("alphas") or {}),
            "card_count": len(cards),
            "mechanism_family_count": len({
                str(row.get("mechanism_family_lineage_sha256"))
                for row in cards
                if row.get("mechanism_family_lineage_sha256")
            }),
            "readiness_semantics": (
                "discovery_input_ready_is_separate_from_full_validation_window"
            ),
        },
        "microstructure_state_sha256": microstructure_state_sha,
        "microstructure_state_fingerprint": microstructure_state_sha,
        "failure_memory_fingerprint": failure_memory_fingerprint,
        "policy": registry.get("policy") or {},
        "independence_governance": {
            "identity_version": "typed_mechanism_identity_v1",
            "mechanism_identity_layer": "normalized_typed_mechanism_dag",
            "asset_identity_layer": "asset_instance_sha256",
            "execution_identity_layer": "mechanism_experiment_sha256",
            "opportunity_identity_layer": "opportunity_id",
            "parameter_cost_data_repair_asset_replication_count_as_new_mechanism": False,
            "family_trial_budget_enforced_pre_emit": True,
            "artifact_identity_reservation_separate_from_economic_trial": True,
            "family_trial_count_source": "canonical_candidate_evaluations",
        },
        "hard_gate_authority": "none",
        "sealed_oos_read": False,
        "sealed_oos_policy": {
            "default_knowledge_cutoff": knowledge_cutoff,
            "card_knowledge_cutoffs": {
                str(row.get("candidate_id")): row.get("knowledge_cutoff")
                for row in cards if row.get("candidate_id")
            },
            "post_cutoff_values_excluded_from_compilation": True,
            "cutoff_input_fingerprint_excludes_post_cutoff_values": True,
            "event_episode_thickness_required_pre_emit": True,
        },
    }
    core["state_fingerprint"] = stable_hash(core)
    return {**core, "generated_at": now_iso()}


def refresh(*, write: bool = True) -> dict[str, Any]:
    state = build_state()
    if write:
        atomic_json(STATE, state)
        atomic_json(REPORT, state)
    return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(json.dumps(refresh(write=not args.dry_run), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
