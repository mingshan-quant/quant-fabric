#!/usr/bin/env python3
"""Deterministic V7 research identity contract and derived registry.

Economic mechanism lineage is stable across source/config revisions. Artifact,
experiment, validation-window, and evidence-instance identities change only at
their own layer. Existing append-only rows are never rewritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
TASKS = ROOT / "14_ledgers" / "tasks.jsonl"
STATE = ROOT / "14_ledgers" / "research_identity_v7_state.json"
IDENTITY_VERSION = "research_identity_v7"
RESEARCH_TASK_TYPES = {
    "freqtrade_min_backtest",
    "freqtrade_structured_backtest",
    "structured_backtest",
    "freqtrade_parameter_matrix",
    "freqtrade_fee_sensitivity",
    "fee_sensitivity",
    "freqtrade_fee_matrix",
    "freqtrade_bias_analysis",
    "freqtrade_walk_forward_validation",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [canonical(item) for item in value]
    if isinstance(value, tuple):
        return [canonical(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def digest(prefix: str, value: Any, length: int = 24) -> str:
    encoded = json.dumps(
        canonical(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return f"{prefix}_{hashlib.sha256(encoded).hexdigest()[:length]}"


def first(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def task_type_slug(task: dict[str, Any]) -> str:
    return str(task.get("task_type") or "").strip().lower().replace("-", "_")


def is_research_task(task: dict[str, Any]) -> bool:
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    return bool(
        task_type_slug(task) in RESEARCH_TASK_TYPES
        and (params.get("research_only") is True or task.get("research_only") is True)
    )


def infer_edge_class(params: dict[str, Any]) -> str:
    declared = str(params.get("edge_class") or "").strip()
    if declared:
        return declared
    mechanism = " ".join(
        str(params.get(key) or "")
        for key in ("economic_mechanism", "mechanism_family", "research_axis")
    ).lower()
    if "funding" in mechanism or "carry" in mechanism:
        return "carry_funding"
    if "relative" in mechanism or "spread" in mechanism:
        return "relative_value"
    if "cross_asset" in mechanism or "regime_graph" in mechanism:
        return "cross_asset_regime"
    if "beta" in mechanism or "market_timing" in mechanism:
        return "market_timing_beta"
    return "asset_specific_alpha"


def infer_experiment_type(task: dict[str, Any], params: dict[str, Any]) -> str:
    declared = str(params.get("experiment_type") or "").upper()
    if declared in {
        "MECHANISM", "PARAMETER", "COST_SENSITIVITY", "DATA_REPAIR",
        "ASSET_REPLICATION", "VALIDATION_WINDOW",
    }:
        return declared
    axis = " ".join(
        str(value or "")
        for value in (
            task_type_slug(task), params.get("research_axis"),
            params.get("candidate_stage"),
        )
    ).lower()
    if "fee" in axis and ("sensitivity" in axis or "matrix" in axis):
        return "COST_SENSITIVITY"
    if any(value in axis for value in ("continuity", "backfill", "data_repair")):
        return "DATA_REPAIR"
    if params.get("parameter_set") or params.get("parameter_sets") or params.get("variant"):
        return "PARAMETER"
    if str(params.get("evidence_independence_class") or "").startswith(
        "ASSET_TRANSFER_REPLICATION"
    ):
        return "ASSET_REPLICATION"
    if any(value in axis for value in ("oos", "walk_forward", "lookahead", "recursive", "validation")):
        return "VALIDATION_WINDOW"
    return "MECHANISM"


def research_identity(task: dict[str, Any]) -> dict[str, Any] | None:
    if not is_research_task(task):
        return None
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    asset = str(first(params.get("pair"), task.get("pair"), params.get("asset")) or "")
    market_type = str(first(params.get("market_type"), params.get("trading_mode")) or "")
    edge_class = infer_edge_class(params)
    experiment_type = infer_experiment_type(task, params)
    mechanism_family = str(
        first(
            params.get("mechanism_family"),
            params.get("single_innovation"),
            params.get("economic_mechanism"),
            params.get("research_axis"),
            params.get("strategy_family"),
            params.get("strategy"),
            params.get("strategy_class"),
        )
        or ""
    )
    economic_hypothesis = str(
        first(
            params.get("economic_hypothesis"),
            params.get("economic_mechanism"),
            params.get("single_innovation"),
            params.get("hypothesis_id"),
            params.get("hypothesis"),
            mechanism_family,
        )
        or ""
    )
    economic_mechanism = str(params.get("economic_mechanism") or economic_hypothesis)
    parent_mechanism = str(
        first(
            params.get("parent_mechanism_lineage_id"),
            params.get("mechanism_parent_id"),
            "ROOT",
        )
    )
    mechanism_descriptor = {
        "market_type": market_type,
        "edge_class": edge_class,
        "mechanism_family": mechanism_family,
        "economic_hypothesis": economic_hypothesis,
        "economic_mechanism": economic_mechanism,
        "parent_mechanism_lineage": parent_mechanism,
    }
    semantic_sha = str(params.get("semantic_lineage_sha256") or "")
    declared_lineage = str(params.get("mechanism_lineage_id") or "")
    trusted_declared_lineage = bool(
        re.fullmatch(r"[0-9a-f]{64}", semantic_sha)
        and declared_lineage == f"mechanism_{semantic_sha[:20]}"
    )
    mechanism_descriptor["semantic_lineage_sha256"] = semantic_sha or None
    mechanism_lineage_id = (
        declared_lineage
        if trusted_declared_lineage
        else digest("mechanism", mechanism_descriptor)
    )

    strategy_sha = str(
        first(
            params.get("strategy_file_sha256"),
            params.get("strategy_artifact_sha256"),
            params.get("artifact_sha256"),
            params.get("strategy_artifact_id"),
        )
        or ""
    )
    config_sha = str(
        first(
            params.get("config_sha256"),
            params.get("config_content_sha256"),
            params.get("config_fingerprint"),
        )
        or "UNDECLARED"
    )
    engine_compatibility = str(
        first(
            task.get("require_worker_version"),
            params.get("handler_schema"),
            params.get("freqtrade_version"),
            "UNDECLARED",
        )
    )
    artifact_descriptor = {
        "strategy_sha256_or_registry_id": strategy_sha,
        "config_sha256": config_sha,
        "engine_compatibility": engine_compatibility,
    }
    artifact_instance_id = digest("artifact", artifact_descriptor)

    parameter_payload = first(
        params.get("parameter_set"),
        params.get("parameter_sets"),
        params.get("samples"),
        params.get("fee_sensitivity"),
        {},
    )
    data_fingerprint = str(
        first(
            params.get("data_fingerprint"),
            params.get("coverage_fingerprint"),
            params.get("range_fingerprint"),
            params.get("continuity_fingerprint"),
            "UNDECLARED",
        )
    )
    train_window = first(params.get("train_window"), params.get("timerange"), params.get("days"))
    experiment_descriptor = {
        "mechanism_lineage_id": mechanism_lineage_id,
        "experiment_type": experiment_type,
        "artifact_instance_id": artifact_instance_id,
        "parameter_payload": parameter_payload,
        "data_fingerprint": data_fingerprint,
        "train_window": train_window,
        "failure_context_fingerprint": params.get("parent_failure_memory_fingerprint"),
    }
    experiment_id = digest("experiment", experiment_descriptor)

    seal = params.get("oos_seal") if isinstance(params.get("oos_seal"), dict) else {}
    validation_descriptor = {
        "window": first(seal.get("window"), params.get("timerange"), params.get("days")),
        "seal_id": first(params.get("sealed_oos_id"), seal.get("seal_id"), "UNSEALED"),
        "knowledge_cutoff": first(params.get("knowledge_cutoff"), seal.get("knowledge_cutoff"), "UNDECLARED"),
        "reuse_count": first(params.get("holdout_reuse_count"), seal.get("reuse_count"), 0),
        "candidate_stage": params.get("candidate_stage"),
    }
    validation_window_id = digest("window", validation_descriptor)
    evidence_descriptor = {
        "experiment_id": experiment_id,
        "validation_window_id": validation_window_id,
        "cost_model_version": first(params.get("cost_model_version"), params.get("cost_model"), "UNDECLARED"),
        "engine_version": first(params.get("freqtrade_version"), task.get("require_worker_version"), "UNDECLARED"),
        "execution_id": first(task.get("task_id"), task.get("generation_id")),
    }
    evidence_instance_id = digest("evidence", evidence_descriptor)

    missing = []
    for name, value in (
        ("asset", asset),
        ("market_type", market_type),
        ("mechanism_family", mechanism_family),
        ("economic_hypothesis", economic_hypothesis),
        ("economic_mechanism", economic_mechanism),
        ("strategy_artifact", strategy_sha),
        ("data_fingerprint", data_fingerprint),
        ("validation_window", validation_descriptor["window"]),
        ("execution_id", evidence_descriptor["execution_id"]),
    ):
        if value in (None, "", "UNDECLARED"):
            missing.append(name)
    return {
        "identity_version": IDENTITY_VERSION,
        "status": "COMPLETE" if not missing else "PARTIAL_IDENTITY_WITH_REASON",
        "missing_fields": missing,
        "edge_evidence_eligible": not missing,
        "asset": asset,
        "edge_class": edge_class,
        "experiment_type": experiment_type,
        "independent_mechanism_increment": experiment_type == "MECHANISM",
        "mechanism_lineage_id": mechanism_lineage_id,
        "artifact_instance_id": artifact_instance_id,
        "experiment_id": experiment_id,
        "validation_window_id": validation_window_id,
        "evidence_instance_id": evidence_instance_id,
        "mechanism_descriptor": mechanism_descriptor,
        "mechanism_identity_source": (
            "validated_semantic_lineage_sha256"
            if trusted_declared_lineage else "derived_legacy_descriptor"
        ),
        "artifact_descriptor": artifact_descriptor,
        "experiment_descriptor": experiment_descriptor,
        "validation_descriptor": validation_descriptor,
        "evidence_descriptor": evidence_descriptor,
        "baseline_lineage_compatibility_id": params.get("baseline_lineage_id"),
        "immutability_note": "source/config changes update artifact identity, not economic mechanism lineage",
    }


def attach_research_identity(task: dict[str, Any]) -> dict[str, Any] | None:
    identity = research_identity(task)
    if identity is None:
        return None
    params = task.setdefault("params", {})
    params["research_identity_v7"] = identity
    for key in (
        "mechanism_lineage_id",
        "artifact_instance_id",
        "experiment_id",
        "validation_window_id",
        "evidence_instance_id",
    ):
        params[key] = identity[key]
    return identity


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def refresh_registry(write: bool = True) -> dict[str, Any]:
    result = read_jsonl_tail(TASKS, limit=5000, max_bytes=64 * 1024 * 1024, include_recovered=True)
    latest: dict[str, dict[str, Any]] = {}
    for row in result["records"]:
        task_id = str(row.get("task_id") or "")
        if task_id:
            latest[task_id] = row
    rows = []
    for task_id, task in sorted(latest.items()):
        params = task.get("params") if isinstance(task.get("params"), dict) else {}
        identity = params.get("research_identity_v7")
        if isinstance(identity, dict):
            rows.append({
                "task_id": task_id,
                "task_type": task.get("task_type"),
                "status": task.get("status"),
                "target_node": task.get("target_node"),
                "identity": identity,
            })
    state = {
        "event": "research_identity_v7_state",
        "generated_at": now_iso(),
        "source": str(TASKS),
        "source_reader": "jsonl_safe_reader bounded tail",
        "historical_rows_rewritten": False,
        "identity_rows": len(rows),
        "complete_rows": sum(row["identity"].get("status") == "COMPLETE" for row in rows),
        "partial_rows": sum(row["identity"].get("status") != "COMPLETE" for row in rows),
        "reader_errors": result["errors"],
        "quarantined_rows": result["quarantined"],
        "rows": rows[-500:],
    }
    if write:
        atomic_json(STATE, state)
    return state


def self_test() -> dict[str, Any]:
    base = {
        "task_id": "identity-smoke",
        "task_type": "freqtrade_min_backtest",
        "research_only": True,
        "require_worker_version": "V1.1.23.33",
        "params": {
            "research_only": True,
            "pair": "BNB/USDT:USDT",
            "market_type": "futures",
            "strategy": "ExampleStrategy",
            "strategy_file_sha256": "a" * 64,
            "config_sha256": "b" * 64,
            "economic_mechanism": "volume-backed reversal",
            "mechanism_family": "volume_flow_reversal",
            "hypothesis_id": "hyp-volume-flow",
            "timerange": "20260101-20260201",
            "parameter_set": {"threshold": 1},
        },
    }
    source_revision = json.loads(json.dumps(base))
    source_revision["params"]["strategy_file_sha256"] = "c" * 64
    parameter_revision = json.loads(json.dumps(base))
    parameter_revision["params"]["parameter_set"] = {"threshold": 2}
    mechanism_revision = json.loads(json.dumps(base))
    mechanism_revision["params"]["economic_mechanism"] = "breakout continuation"
    failure_context_revision = json.loads(json.dumps(base))
    failure_context_revision["params"]["parent_failure_memory_fingerprint"] = "failure-b"
    execution_revision = json.loads(json.dumps(base))
    execution_revision["task_id"] = "identity-smoke-rerun"
    a = research_identity(base) or {}
    b = research_identity(source_revision) or {}
    c = research_identity(parameter_revision) or {}
    d = research_identity(mechanism_revision) or {}
    e = research_identity(failure_context_revision) or {}
    f = research_identity(execution_revision) or {}
    checks = {
        "source_change_preserves_mechanism": a.get("mechanism_lineage_id") == b.get("mechanism_lineage_id"),
        "source_change_updates_artifact": a.get("artifact_instance_id") != b.get("artifact_instance_id"),
        "parameter_change_preserves_mechanism": a.get("mechanism_lineage_id") == c.get("mechanism_lineage_id"),
        "parameter_change_updates_experiment": a.get("experiment_id") != c.get("experiment_id"),
        "economic_change_updates_mechanism": a.get("mechanism_lineage_id") != d.get("mechanism_lineage_id"),
        "failure_context_preserves_mechanism": a.get("mechanism_lineage_id") == e.get("mechanism_lineage_id"),
        "new_execution_updates_evidence_instance": a.get("evidence_instance_id") != f.get("evidence_instance_id"),
        "complete_identity": a.get("status") == "COMPLETE",
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks, "identity": a}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--task-file")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        result = self_test()
    elif args.task_file:
        task = json.loads(Path(args.task_file).read_text(encoding="utf-8"))
        identity = attach_research_identity(task)
        result = {"status": "PASS" if identity else "NOT_APPLICABLE", "task": task}
    elif args.refresh:
        result = refresh_registry(write=not args.no_write)
    else:
        parser.error("choose --self-test, --task-file, or --refresh")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("status") != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
