#!/usr/bin/env python3
"""Artifact and lineage gate for research task emission.

The Hub may derive hypotheses from aggregate evidence, but it may only emit a
backtest task when the concrete strategy, baseline, data window, and export
lineage are reproducible. The registries are derived views; ledgers and worker
evidence remain the facts.
"""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from canonical_research_evidence import canonicalize_records
from jsonl_safe_reader import read_jsonl_tail
from research_identity_v7 import attach_research_identity


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
WORKER_SOURCE = (
    ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py"
)
STRATEGY_REGISTRY = LEDGERS / "strategy_artifact_registry.json"
LINEAGE_REGISTRY = LEDGERS / "baseline_lineage_registry.json"
CANDIDATE_DIR = ROOT / "11_packages" / "strategy_family_candidates"
TOPOLOGY = ROOT / "09_configs" / "quant_fabric_topology_v1.json"
HOT_ASSET = "BNB/USDT:USDT"
ALLOWED_RESEARCH_DATA_PAIRS = {
    HOT_ASSET, "BTC/USDT:USDT", "ETH/USDT:USDT"
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def active_worker_nodes() -> list[str]:
    """Read the current topology instead of retaining retired worker IDs."""
    try:
        payload = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    nodes = payload.get("active_worker_nodes")
    if not isinstance(nodes, list):
        return []
    return sorted({str(node) for node in nodes if str(node)})


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_id(prefix: str, payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    return f"{prefix}_{hashlib.sha256(encoded).hexdigest()[:20]}"


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def class_exists(path: Path, class_name: str) -> bool:
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, SyntaxError, UnicodeError):
        return False
    direct = any(
        isinstance(node, ast.ClassDef) and node.name == class_name
        for node in ast.walk(tree)
    )
    # The worker stores its default strategy as a generated source template.
    # A successful baseline evidence row is still required before this template
    # can become a reproducible lineage.
    templated = re.search(
        rf"(?m)^\s*class\s+{re.escape(class_name)}\s*\(",
        text,
    )
    return direct or bool(templated)


def artifact_rows() -> list[dict[str, Any]]:
    current_nodes = active_worker_nodes()
    candidates = [
        {
            "strategy_class": "QuantFabricSampleStrategy",
            "source_path": WORKER_SOURCE,
            "artifact_type": "worker_embedded_strategy",
            "target_nodes": current_nodes,
            "worker_loadable": True,
            "deployment_required": False,
        },
        {
            "strategy_class": "Strategy005",
            "source_path": (
                ROOT
                / "12_workers/external_scout_freqtrade_strategies"
                / "user_data/strategies/Strategy005.py"
            ),
            "artifact_type": "hub_external_scout_artifact",
            "target_nodes": [],
            "worker_loadable": False,
            "deployment_required": True,
        },
        {
            "strategy_class": "FreqAIBoost005Strategy",
            "source_path": ROOT / "11_packages/qfs-mtf/FreqAIBoost005Strategy.py",
            "artifact_type": "expected_package_artifact",
            "target_nodes": [],
            "worker_loadable": False,
            "deployment_required": True,
        },
    ]
    rows = []
    for candidate in candidates:
        path = candidate.pop("source_path")
        exists = path.is_file()
        class_found = exists and class_exists(path, candidate["strategy_class"])
        identity = {
            "strategy_class": candidate["strategy_class"],
            "source_path": str(path),
            "sha256": sha256_file(path) if exists else "",
        }
        rows.append(
            {
                "artifact_id": stable_id("strategy", identity),
                **candidate,
                **identity,
                "file_exists": exists,
                "class_found": class_found,
                "loadable_contract": bool(
                    exists and class_found and candidate["worker_loadable"]
                ),
                "status": (
                    "LOADABLE"
                    if exists and class_found and candidate["worker_loadable"]
                    else "DEPLOYMENT_REQUIRED"
                    if exists and class_found
                    else "MISSING_OR_INVALID"
                ),
            }
        )
    rows.append(
        {
            "artifact_id": "worker_generated_qfmatrix_v1123_27",
            "strategy_class": "QFMatrix_*",
            "source_path": str(WORKER_SOURCE),
            "sha256": sha256_file(WORKER_SOURCE),
            "artifact_type": "worker_generated_strategy",
            "target_nodes": current_nodes,
            "worker_loadable": True,
            "deployment_required": False,
            "file_exists": True,
            "class_found": True,
            "loadable_contract": True,
            "status": "LOADABLE_WHEN_PARAMETER_SET_IS_PRESENT",
        }
    )
    from research_program_controller import registered_contract_paths
    for contract_path in sorted(set(CANDIDATE_DIR.glob("*.contract.json")) | set(registered_contract_paths(ROOT))):
        try:
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        strategy_class = str(contract.get("strategy_class") or "")
        source_path = contract_path.parent / str(contract.get("artifact_file") or "")
        exists = bool(strategy_class and source_path.is_file())
        actual_sha = sha256_file(source_path) if exists else ""
        expected_sha = str(contract.get("artifact_sha256") or "")
        class_found = exists and class_exists(source_path, strategy_class)
        contract_safe = bool(
            contract.get("research_only") is True
            and contract.get("live_forbidden") is True
            and contract.get("deploy_forbidden") is True
            and contract.get("dry_run_forbidden") is True
            and contract.get("hot_asset") in ALLOWED_RESEARCH_DATA_PAIRS
            and expected_sha
            and actual_sha == expected_sha
        )
        identity = {
            "strategy_class": strategy_class,
            "source_path": str(source_path),
            "sha256": actual_sha,
        }
        rows.append({
            "artifact_id": stable_id("strategy", identity),
            **identity,
            "candidate_id": contract.get("candidate_id"),
            "hot_asset": contract.get("hot_asset"),
            "contract_path": str(contract_path),
            "contract_sha256": sha256_file(contract_path),
            "generated_by": contract.get("generated_by"),
            "hypothesis_id": contract.get("hypothesis_id"),
            "economic_mechanism": contract.get("economic_mechanism"),
            "expected_regime": contract.get("expected_regime"),
            "baseline_lineage_sha256": contract.get("baseline_lineage_sha256"),
            "feature_tags": contract.get("feature_tags") or [],
            "orthogonality_score": contract.get("orthogonality_score"),
            "knowledge_cutoff": contract.get("knowledge_cutoff"),
            "oos_seal": contract.get("oos_seal") or {},
            "sealed_oos_id": contract.get("sealed_oos_id"),
            "mechanism_spec": contract.get("mechanism_spec") or {},
            "mechanism_spec_sha256": contract.get("mechanism_spec_sha256"),
            "mechanism_grammar_version": contract.get("mechanism_grammar_version"),
            "semantic_lineage_sha256": contract.get("semantic_lineage_sha256"),
            "mechanism_lineage_id": contract.get("mechanism_lineage_id"),
            "mechanism_experiment_sha256": contract.get("mechanism_experiment_sha256"),
            "mechanism_family_lineage_sha256": contract.get(
                "mechanism_family_lineage_sha256"
            ),
            "evidence_independence_class": contract.get(
                "evidence_independence_class"
            ),
            "replication_of_candidate_id": contract.get(
                "replication_of_candidate_id"
            ),
            "experiment_type": contract.get("experiment_type"),
            "parent_candidate_ids": contract.get("parent_candidate_ids") or [],
            "selection_protocol": contract.get("selection_protocol"),
            "multiplicity_family_id": contract.get("multiplicity_family_id"),
            "family_trial_count": contract.get("family_trial_count"),
            "family_trial_budget": contract.get("family_trial_budget"),
            "data_requirements": contract.get("data_requirements") or {},
            "artifact_type": "hub_inline_research_strategy",
            "target_nodes": current_nodes,
            "worker_loadable": True,
            "deployment_required": False,
            "deployment_mode": "inline_content_ephemeral_research_only",
            "file_exists": exists,
            "class_found": class_found,
            "loadable_contract": bool(exists and class_found and contract_safe),
            "status": "LOADABLE_RESEARCH_ONLY" if exists and class_found and contract_safe else "MISSING_OR_INVALID",
        })
    rows.append(
        {
            "artifact_id": "invalid_organ_label_temporal_regime_selector",
            "strategy_class": "temporal_regime_selector",
            "artifact_type": "hub_organ_label_not_strategy",
            "target_nodes": [],
            "worker_loadable": False,
            "deployment_required": False,
            "file_exists": False,
            "class_found": False,
            "loadable_contract": False,
            "status": "REJECT_NON_STRATEGY_LABEL",
        }
    )
    return rows


def resolve_evidence_path(value: Any) -> Path | None:
    if not value:
        return None
    path = Path(str(value))
    if not path.is_absolute():
        path = ROOT / path
    return path if path.is_file() else None


def load_evidence_summary(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    export_path = (
        document.get("backtest_result_file")
        or (document.get("structured_backtest_result") or {}).get(
            "backtest_result_file"
        )
    )
    data_prepare = document.get("data_prepare") or {}
    return {
        "evidence_path": str(path),
        "evidence_sha256": sha256_file(path),
        "worker_strategy_path": str(document.get("strategy_path") or ""),
        "export_locator": str(export_path or ""),
        "export_discovered": bool(export_path),
        "data_ready": bool(data_prepare.get("all_ready")),
        "market_type": str(document.get("market_type") or ""),
        "status_ok": bool(document.get("status_ok")),
    }


def build_registries(write: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    artifacts = artifact_rows()
    artifact_by_class = {
        row["strategy_class"]: row
        for row in artifacts
        if row["strategy_class"] != "QFMatrix_*"
    }
    structured = read_jsonl_tail(
        LEDGERS / "structured_backtest_results.jsonl",
        limit=5000,
        max_bytes=64 * 1024 * 1024,
        include_recovered=True,
    )
    projection = canonicalize_records(structured["records"])
    current_rows = (projection.get("current_control_plane") or {}).get(
        "records"
    ) or []
    lineages = []
    seen = set()
    for row in reversed(current_rows):
        pair = str(row.get("pair") or "")
        strategy = str(row.get("strategy") or row.get("strategy_class") or "")
        timeframe = str(row.get("timeframe") or "")
        timerange = str(row.get("timerange") or "")
        total_trades = int(row.get("total_trades") or 0)
        if pair not in ALLOWED_RESEARCH_DATA_PAIRS or not strategy or not timeframe or not timerange:
            continue
        identity = (strategy, pair, timeframe, timerange)
        if identity in seen:
            continue
        seen.add(identity)
        evidence_path = resolve_evidence_path(
            row.get("evidence_ref") or row.get("source_evidence")
        )
        evidence = load_evidence_summary(evidence_path)
        artifact = artifact_by_class.get(strategy)
        if strategy.startswith("QFMatrix_"):
            artifact = next(
                item
                for item in artifacts
                if item["artifact_id"] == "worker_generated_qfmatrix_v1123_27"
            )
        reproducible = bool(
            artifact
            and artifact.get("loadable_contract")
            and evidence.get("status_ok")
            and evidence.get("data_ready")
            and evidence.get("export_discovered")
            and total_trades > 0
        )
        fee_eligible = bool(
            reproducible
            and strategy == "QuantFabricSampleStrategy"
            and total_trades >= 30
        )
        core = {
            "strategy": strategy,
            "pair": pair,
            "timeframe": timeframe,
            "timerange": timerange,
            "source_task_id": row.get("source_task_id") or row.get("task_id"),
            "evidence_sha256": evidence.get("evidence_sha256") or "",
        }
        lineages.append(
            {
                "baseline_lineage_id": stable_id("baseline", core),
                **core,
                "strategy_artifact_id": (
                    artifact.get("artifact_id") if artifact else ""
                ),
                "total_trades": total_trades,
                "net_pnl": row.get("net_pnl")
                if row.get("net_pnl") is not None
                else row.get("profit_total_abs"),
                "profit_factor": row.get("profit_factor"),
                "evidence_ref": (
                    str(evidence_path.relative_to(ROOT)) if evidence_path else ""
                ),
                "worker_strategy_path": evidence.get("worker_strategy_path") or "",
                "export_locator": evidence.get("export_locator") or "",
                "data_ready": bool(evidence.get("data_ready")),
                "reproducible": reproducible,
                "fee_sensitivity_eligible": fee_eligible,
                "rejection_reasons": [
                    reason
                    for reason, failed in (
                        ("strategy_artifact_not_loadable", not artifact or not artifact.get("loadable_contract")),
                        ("evidence_missing_or_failed", not evidence.get("status_ok")),
                        ("data_not_ready", not evidence.get("data_ready")),
                        ("export_not_located", not evidence.get("export_discovered")),
                        ("sample_too_thin", total_trades < 30),
                    )
                    if failed
                ],
            }
        )
    artifact_registry = {
        "governed_program_identity": governed_program_identity(),
        "event": "strategy_artifact_registry",
        "schema_version": "v1",
        "generated_at": now_iso(),
        "source_of_truth_note": (
            "Derived registry only; source files, worker package hash, and "
            "evidence remain canonical."
        ),
        "artifacts": artifacts,
    }
    lineage_registry = {
        "event": "baseline_lineage_registry",
        "schema_version": "v1",
        "generated_at": now_iso(),
        "hot_asset": HOT_ASSET,
        "source_ledger": str(LEDGERS / "structured_backtest_results.jsonl"),
        "reader_errors": structured["errors"],
        "quarantined_rows": structured["quarantined"],
        "canonical_projection": projection.get("stats") or {},
        "lineages": lineages,
    }
    if write:
        atomic_json(STRATEGY_REGISTRY, artifact_registry)
        atomic_json(LINEAGE_REGISTRY, lineage_registry)
    return artifact_registry, lineage_registry


def governed_program_identity():
    from research_program_controller import registered_contract_paths
    return stable_id("program_contracts", {
        str(path): sha256_file(path) for path in registered_contract_paths(ROOT)
    })


def load_or_refresh() -> tuple[dict[str, Any], dict[str, Any]]:
    source = LEDGERS / "structured_backtest_results.jsonl"
    candidate_mtime = max(
        (path.stat().st_mtime for path in CANDIDATE_DIR.glob("*") if path.is_file()),
        default=0,
    )
    if (
        not STRATEGY_REGISTRY.exists()
        or not LINEAGE_REGISTRY.exists()
        or LINEAGE_REGISTRY.stat().st_mtime < source.stat().st_mtime
        or STRATEGY_REGISTRY.stat().st_mtime < WORKER_SOURCE.stat().st_mtime
        or STRATEGY_REGISTRY.stat().st_mtime < candidate_mtime
        or json.loads(STRATEGY_REGISTRY.read_text(encoding="utf-8")).get(
            "governed_program_identity") != governed_program_identity()
    ):
        return build_registries(write=True)
    return (
        json.loads(STRATEGY_REGISTRY.read_text(encoding="utf-8")),
        json.loads(LINEAGE_REGISTRY.read_text(encoding="utf-8")),
    )


def best_fee_lineage() -> dict[str, Any] | None:
    _, registry = load_or_refresh()
    eligible = [
        row
        for row in registry.get("lineages", [])
        if row.get("fee_sensitivity_eligible")
    ]
    if not eligible:
        return None
    return max(
        eligible,
        key=lambda row: (
            float(row.get("profit_factor") or 0),
            float(row.get("net_pnl") or -999999),
            str(row.get("timerange") or ""),
        ),
    )


def validate_task(task: dict[str, Any]) -> dict[str, Any]:
    params = task.get("params") or {}
    if (params.get("autonomous_admission_id") or str(params.get("candidate_id", "")).startswith("auto-dev-") or
            str(params.get("strategy_class", "")).startswith("AutoDev")):
        from autonomous_development import validate_task as validate_development_task
        return validate_development_task(ROOT, task)
    artifacts, lineages = load_or_refresh()
    params = task.get("params") if isinstance(task.get("params"), dict) else {}
    task_type = str(task.get("task_type") or "").lower().replace("-", "_")
    errors = []
    checks: dict[str, Any] = {}

    if task_type not in {
        "freqtrade_min_backtest",
        "freqtrade_structured_backtest",
        "structured_backtest",
        "freqtrade_parameter_matrix",
        "freqtrade_fee_sensitivity",
        "fee_sensitivity",
        "freqtrade_fee_matrix",
        "freqtrade_bias_analysis",
        "freqtrade_walk_forward_validation",
    }:
        return {"status": "PASS", "applicable": False, "errors": [], "checks": {}}

    pair = str(params.get("pair") or "")
    timeframe = str(params.get("timeframe") or "")
    timerange = str(params.get("timerange") or "")
    strategy = str(params.get("strategy") or params.get("strategy_class") or "")
    checks["asset_in_v7_universe"] = pair in ALLOWED_RESEARCH_DATA_PAIRS
    checks["timeframe_present"] = bool(timeframe)
    checks["window_locatable"] = bool(timerange or params.get("days"))
    if pair not in ALLOWED_RESEARCH_DATA_PAIRS:
        errors.append("pair_outside_v7_universe")
    if not timeframe:
        errors.append("timeframe_missing")
    if not timerange and not params.get("days"):
        errors.append("timerange_or_days_missing")

    artifact = next(
        (
            row
            for row in artifacts.get("artifacts", [])
            if row.get("strategy_class") == strategy
            and (not params.get("research_program_id") or (
                row.get("candidate_id") == params.get("candidate_id")
                and row.get("contract_sha256") == params.get("strategy_contract_sha256")))
        ),
        None,
    )
    if task_type == "freqtrade_parameter_matrix":
        artifact = next(
            (
                row
                for row in artifacts.get("artifacts", [])
                if row.get("artifact_id") == "worker_generated_qfmatrix_v1123_27"
            ),
            None,
        )
        if not isinstance(params.get("parameter_sets"), list) or not params.get("parameter_sets"):
            errors.append("parameter_sets_missing")
    if not artifact or not artifact.get("loadable_contract"):
        errors.append("strategy_artifact_not_loadable")
    checks["strategy_artifact_id"] = artifact.get("artifact_id") if artifact else ""
    if params.get("task_family") in {
        "bnb_strategy_family_artifact_v1",
        "bnb_strategy_family_validation_v1",
        "asset_strategy_family_artifact_v1",
        "asset_strategy_family_validation_v1",
    }:
        content = params.get("strategy_file_content")
        expected_sha = str(params.get("strategy_file_sha256") or "")
        actual_sha = hashlib.sha256(
            (
                content if isinstance(content, str) and content.endswith("\n")
                else str(content or "") + "\n"
            ).encode("utf-8")
        ).hexdigest()
        checks["inline_artifact_sha256"] = actual_sha
        checks["artifact_contract_path"] = artifact.get("contract_path") if artifact else ""
        checks["artifact_contract_sha256"] = artifact.get("contract_sha256") if artifact else ""
        if not isinstance(content, str) or not content.strip():
            errors.append("inline_strategy_content_missing")
        if not artifact or expected_sha != artifact.get("sha256") or actual_sha != expected_sha:
            errors.append("inline_strategy_hash_mismatch")
        if params.get("artifact_deploy_scope") != "ephemeral_research_only":
            errors.append("artifact_deploy_scope_invalid")
        if params.get("generated_by") in {
            "strategy_family_proposer_v1", "strategy_family_proposer_v2",
            "strategy_family_proposer_v3",
            "research_opportunity_compiler_v1",
        }:
            if str(params.get("strategy_contract_sha256") or "") != str(
                (artifact or {}).get("contract_sha256") or ""
            ):
                errors.append("strategy_contract_sha256_mismatch")
            if params.get("hypothesis_id") != (artifact or {}).get("hypothesis_id"):
                errors.append("hypothesis_id_mismatch")
            if params.get("knowledge_cutoff") != (artifact or {}).get("knowledge_cutoff"):
                errors.append("knowledge_cutoff_mismatch")
            if params.get("oos_seal") != (artifact or {}).get("oos_seal"):
                errors.append("oos_seal_mismatch")
            if params.get("generated_by") in {
                "strategy_family_proposer_v2", "strategy_family_proposer_v3",
                "research_opportunity_compiler_v1",
            }:
                data_pairs = params.get("data_pairs") or []
                execution_pairs = params.get("pairs") or []
                checks["data_pairs"] = data_pairs
                checks["execution_pairs"] = execution_pairs
                if execution_pairs != [pair]:
                    errors.append("execution_pairs_must_equal_hot_asset")
                if not isinstance(data_pairs, list) or pair not in data_pairs:
                    errors.append("hot_asset_missing_from_data_pairs")
                elif not set(data_pairs).issubset(ALLOWED_RESEARCH_DATA_PAIRS):
                    errors.append("data_pairs_outside_v7_universe")
                contract_requirements = (artifact or {}).get("data_requirements") or {}
                if data_pairs != (contract_requirements.get("data_pairs") or [pair]):
                    errors.append("data_pairs_contract_mismatch")
                if params.get("mechanism_spec_sha256") != (
                    (artifact or {}).get("mechanism_spec_sha256")
                ):
                    errors.append("mechanism_spec_sha256_mismatch")
            if params.get("generated_by") in {
                "strategy_family_proposer_v3",
                "research_opportunity_compiler_v1",
            }:
                for key in (
                    "mechanism_grammar_version", "semantic_lineage_sha256",
                    "mechanism_lineage_id", "mechanism_experiment_sha256",
                    "mechanism_family_lineage_sha256",
                    "evidence_independence_class", "experiment_type",
                    "multiplicity_family_id", "family_trial_count",
                    "family_trial_budget",
                ):
                    if params.get(key) != (artifact or {}).get(key):
                        errors.append(f"{key}_mismatch")
            if params.get("generated_by") == "research_opportunity_compiler_v1":
                mechanism_spec = (artifact or {}).get("mechanism_spec") or {}
                if mechanism_spec.get("grammar_version") == "typed_opportunity_compiler_v2":
                    if params.get("selection_protocol") != (
                        "pre_registered_one_shot_no_parameter_search"
                    ):
                        errors.append("typed_selection_protocol_invalid")
                    if params.get("parent_candidate_ids") != (
                        (artifact or {}).get("parent_candidate_ids") or []
                    ):
                        errors.append("typed_parent_candidate_ids_mismatch")
        allowed_stages = (
            {"discovery", "oos_validation"}
            if params.get("task_family") in {
                "bnb_strategy_family_artifact_v1",
                "asset_strategy_family_artifact_v1",
            }
            else {"lookahead_analysis", "recursive_analysis", "walk_forward"}
        )
        if params.get("candidate_stage") not in allowed_stages:
            errors.append("candidate_stage_invalid")

    lineage = None
    fee_task = task_type in {
        "freqtrade_fee_sensitivity",
        "fee_sensitivity",
        "freqtrade_fee_matrix",
    }
    if fee_task:
        lineage_id = str(params.get("baseline_lineage_id") or "")
        lineage = next(
            (
                row
                for row in lineages.get("lineages", [])
                if row.get("baseline_lineage_id") == lineage_id
            ),
            None,
        )
        if not lineage or not lineage.get("fee_sensitivity_eligible"):
            errors.append("baseline_lineage_not_fee_sensitivity_eligible")
        elif any(
            (
                lineage.get("strategy") != strategy,
                lineage.get("pair") != pair,
                lineage.get("timeframe") != timeframe,
                lineage.get("timerange") != timerange,
            )
        ):
            errors.append("baseline_lineage_task_mismatch")
        samples = params.get("samples")
        if not isinstance(samples, list) or not (2 <= len(samples) <= 8):
            errors.append("fee_samples_invalid")
        else:
            fees = []
            for sample in samples:
                if not isinstance(sample, dict) or set(sample) - {
                    "sample_id",
                    "label",
                    "role",
                    "fee",
                }:
                    errors.append("fee_samples_change_non_fee_fields")
                    break
                try:
                    fees.append(float(sample.get("fee")))
                except (TypeError, ValueError):
                    errors.append("fee_samples_invalid")
                    break
            if len(set(fees)) < 2:
                errors.append("fee_samples_not_distinct")
        checks["baseline_lineage_id"] = (
            lineage.get("baseline_lineage_id") if lineage else ""
        )
        checks["export_locator"] = lineage.get("export_locator") if lineage else ""
        checks["data_ready"] = bool(lineage and lineage.get("data_ready"))

    return {
        "status": "PASS" if not errors else "REJECT",
        "applicable": True,
        "errors": sorted(set(errors)),
        "checks": checks,
        "strategy_artifact_id": artifact.get("artifact_id") if artifact else "",
        "baseline_lineage_id": (
            lineage.get("baseline_lineage_id") if lineage else ""
        ),
        "gate_version": "hypothesis_pre_emit_gate_v1",
        "checked_at": now_iso(),
    }


def annotate_task(task: dict[str, Any]) -> dict[str, Any]:
    result = validate_task(task)
    if result["status"] == "PASS" and result.get("applicable"):
        params = task.setdefault("params", {})
        params["pre_emit_gate"] = result
        params["strategy_artifact_id"] = result.get("strategy_artifact_id")
        if result.get("baseline_lineage_id"):
            params["baseline_lineage_id"] = result["baseline_lineage_id"]
        identity = attach_research_identity(task)
        if identity:
            result["research_identity_v7"] = {
                key: identity[key]
                for key in (
                    "status",
                    "mechanism_lineage_id",
                    "artifact_instance_id",
                    "experiment_id",
                    "validation_window_id",
                    "evidence_instance_id",
                )
            }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--best-fee-lineage", action="store_true")
    parser.add_argument("--check-task")
    args = parser.parse_args()
    if args.refresh:
        artifacts, lineages = build_registries(write=True)
        print(
            json.dumps(
                {
                    "status": "PASS",
                    "artifacts": len(artifacts["artifacts"]),
                    "lineages": len(lineages["lineages"]),
                    "fee_eligible": sum(
                        bool(row.get("fee_sensitivity_eligible"))
                        for row in lineages["lineages"]
                    ),
                },
                ensure_ascii=False,
            )
        )
    elif args.best_fee_lineage:
        print(json.dumps(best_fee_lineage() or {}, ensure_ascii=False, indent=2))
    elif args.check_task:
        task = json.loads(Path(args.check_task).read_text(encoding="utf-8"))
        print(json.dumps(validate_task(task), ensure_ascii=False, indent=2))
    else:
        parser.error("choose --refresh, --best-fee-lineage, or --check-task")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
