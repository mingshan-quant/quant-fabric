#!/usr/bin/env python3
"""Materialize a minimum-sufficient builder delivery from live P0 artifacts."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
LEDGER = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence/inbox"
DELIVERY = ROOT / "04_reports" / "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
TASK_ID = "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830"
N1 = "cross_asset_funding_oi_price_divergence_reversal_v1"
CURRENT_TASK = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260830-075439"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def latest_task(task_id: str) -> dict[str, Any]:
    last: dict[str, Any] = {}
    tasks = LEDGER / "tasks.jsonl"
    for raw in tasks.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("task_id") == task_id:
            last = row
    return last


def evidence_for(task_id: str, evidence_type: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    path = LEDGER / "evidence_index.jsonl"
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("task_id") == task_id and row.get("evidence_type") == evidence_type:
            rows.append(row)
    return rows[-1] if rows else {}


def write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def relative_hashes() -> dict[str, str]:
    paths = [
        "10_scripts/research_data_time_contract.py",
        "10_scripts/research_opportunity_compiler.py",
        "10_scripts/strategy_research_frontend.py",
        "10_scripts/strategy_family_candidate_engine.py",
        "10_scripts/observer_candidate_bridge.py",
        "10_scripts/safe_task_ingestion.py",
    ]
    return {path: sha256(ROOT / path) for path in paths}


def main() -> None:
    root_pointer_path = ROOT / "00_root_seed/current_root_package.json"
    root_pointer = load(root_pointer_path, {})
    contract_path = ROOT / "11_packages/strategy_family_candidates" / f"{N1}.contract.json"
    contract = load(contract_path, {})
    state = load(LEDGER / "strategy_family_candidate_state.json", {})
    candidate = next((x for x in state.get("candidates", []) if x.get("candidate_id") == N1), {})
    task = latest_task(CURRENT_TASK)
    evidence_index = evidence_for(CURRENT_TASK, "freqtrade_min_backtest")
    evidence_payload = load(INBOX / str(evidence_index.get("stored_as") or ""), {})
    sidecar = evidence_payload.get("feature_sidecar_preparation") or {}
    sidecar_item = (sidecar.get("sidecars") or [{}])[0]
    data_manifest = evidence_payload.get("input_dataset_manifest") or {}

    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    delivery = {
        "task_id": TASK_ID,
        "builder_role": "OpenAI Codex; builder only, not final acceptor",
        "generated_at_utc": generated,
        "builder_status": "DELIVERY_READY_WITH_EXTERNAL_RESOURCE_GAP",
        "fact_cutoff_utc": generated,
        "active_root": {
            "version": root_pointer.get("version"),
            "revision": root_pointer.get("revision"),
            "root_content_sha256": root_pointer.get("sha256"),
            "pointer_sha256": sha256(root_pointer_path),
            "topology": root_pointer.get("active_topology"),
            "economic_gate": root_pointer.get("trading_evidence"),
        },
        "fresh_root_cause": {
            "source_gap": "The official 2026-08-12 BNBUSDT metrics archive contains 285 rather than 288 5m observations, including three consumed observations in the 11:00 UTC output bucket.",
            "original_contract_gap": "A half-open discovery timerange was copied directly into an inclusive Binance Vision historical-date request, allowing the first sealed OOS day to be requested.",
            "control_path_gap": "A day-deduplicated generic historical repair could retain selection priority and mask a distinct ready strategy-family candidate.",
            "separate_remaining_blocker": "The corrected N1 run received complete local historical/sidecar data, then Freqtrade 2026.7 attempted Binance USD-M exchangeInfo and received a real 451 restricted-location response.",
        },
        "architecture_decision": {
            "time_contract": "research_data_time_boundary_v1: research timeranges are UTC half-open; historical archive end dates are inclusive; sidecar dates remain explicitly half-open.",
            "missing_policy": "feature_sidecar_data_quality_v2/exclude_incomplete_bucket permits only deterministic whole-bucket exclusion with an exclusion manifest; strict legacy policy remains fail-closed.",
            "fill_policy": "No forward, backward, stale, interpolated, or future fill is permitted.",
            "dedup_policy": "Terminal generic work remains day-deduplicated but cannot mask a different ready candidate.",
            "minimum_sufficiency": "One shared contract validator and existing task/evidence machinery were extended; no second data store, scheduler, canonical owner, or economic policy was created.",
        },
        "contract_versioning": {
            "n1_execution_contract_revision": contract.get("execution_contract_revision"),
            "n1_contract_sha256": sha256(contract_path),
            "n1_supersedes_contract_sha256": contract.get("supersedes_contract_sha256"),
            "data_requirements": contract.get("data_requirements"),
            "strategy_source_sha256": "9ce8076391b20e9882d55a2b05f402dbdd828b2e45a26b268ac235bb9d05b496",
        },
        "implementation_hashes": relative_hashes(),
        "builder_tests": load(DELIVERY / "BUILDER_TEST_RESULTS.json", {}),
        "n1_formal_chain": {
            "task": {key: task.get(key) for key in ("task_id", "status", "created_at", "claimed_at", "completed_at", "source_metric", "task_type", "target_node", "require_worker_version", "required_capabilities", "failure_reason")},
            "task_contract_sha256": (task.get("params") or {}).get("strategy_contract_sha256"),
            "evidence_id": evidence_index.get("evidence_id"),
            "evidence_content_sha256": evidence_index.get("content_sha256"),
            "evidence_file": evidence_index.get("stored_as"),
            "result_status": evidence_payload.get("result_status"),
            "result_failure_reason": evidence_payload.get("failure_reason"),
            "local_runtime": (evidence_index.get("producer_attestation") or {}).get("runtime_identity"),
            "historical_input": evidence_payload.get("data_prepare"),
            "sidecar": {
                "all_expected_buckets_accounted": sidecar_item.get("all_expected_buckets_accounted"),
                "record_count": sidecar_item.get("record_count"),
                "excluded_output_bucket_count": sidecar_item.get("excluded_output_bucket_count"),
                "exclusion_manifest_sha256": sidecar_item.get("exclusion_manifest_sha256"),
                "canonical_rows_sha256": sidecar_item.get("canonical_rows_sha256"),
                "gap_policy": sidecar_item.get("gap_policy"),
                "data_quality_schema_version": sidecar_item.get("data_quality_schema_version"),
                "anti_lookahead": sidecar_item.get("anti_lookahead"),
            },
            "input_dataset_sha256": data_manifest.get("input_dataset_sha256"),
            "canonical_absorption": "evidence_index append-only record with Hub-computed content hash and authenticated node-bound runtime attestation",
        },
        "future_autonomy": {
            "complete": "Materialize only fully valid aggregation buckets.",
            "exclude": "With data-quality v2 and an explicit exclude policy, omit a contaminated output bucket and preserve exact exclusion provenance.",
            "fail_closed": "Unknown policy, invalid boundary semantics, duplicate/conflicting consumed observation, or a missing mandatory contract rejects before dispatch or materialization.",
            "external_metadata_wait": candidate.get("retry_policy"),
            "wake_conditions": candidate.get("wake_conditions"),
        },
        "rollback": {
            "time_boundary_preimage_manifest": str(DELIVERY / "TIME_BOUNDARY_PREIMAGE_MANIFEST.json"),
            "time_boundary_publish_manifest": str(DELIVERY / "TIME_BOUNDARY_PUBLISH_MANIFEST.json"),
            "observer_selection_preimage_manifest": str(DELIVERY / "OBSERVER_SELECTION_PREIMAGE_MANIFEST.json"),
            "observer_selection_publish_manifest": str(DELIVERY / "OBSERVER_SELECTION_PUBLISH_MANIFEST.json"),
            "asset_verification": str(DELIVERY / "ROLLBACK_ASSET_VERIFICATION.json"),
            "scope": "source-only rollback restores the six time-boundary files and the one observer selection file; append-only tasks/results/evidence are never overwritten.",
        },
        "economic_authority": {
            "builder_economic_result": "NONE; N1 did not obtain a deterministic backtest result.",
            "trading_gate_unchanged": root_pointer.get("trading_evidence"),
            "promotion_authority": "Hermes / canonical research governance only",
        },
        "open_findings": {
            "critical": [],
            "high": [
                {
                    "id": "LOCAL01_BINANCE_USDM_EXCHANGEINFO_451",
                    "scope": "local-01 external market-metadata access",
                    "evidence": evidence_index.get("evidence_id"),
                    "effect": "Blocks N1 deterministic Freqtrade execution after validated local inputs are prepared.",
                    "owner": "canonical research governance / formal local-01 control path; not a Hub data-quality defect",
                }
            ],
            "nonblocking": [
                "bnb_flow_oi_deleveraging_exhaustion_reversal_v1 has a missing top-level execution-contract hash and is now explicitly blocked rather than raising in the frontend; no unrelated repair was made in this task."
            ],
        },
        "independent_acceptance": {
            "acceptor": "cloud-hub-01 / Hermes",
            "must_recompute": [
                "Each live source hash and both publish manifests.",
                "N1 contract historical inclusive end=20260828, discovery half-open end=20260829, and sidecar exclusive end=2026-08-29.",
                "The evidence input manifest, one excluded sidecar bucket, exclusion manifest hash, and no-fill semantics.",
                "Formal task claim/result/evidence lineage and Hub-computed evidence hash.",
                "The exact 451 failure attribution and unchanged economic gate.",
            ],
            "must_not_infer": [
                "No economic promotion from engineering success or failed external metadata access.",
                "No conclusion that local-01 can access Binance USD-M merely because local historical data exists.",
            ],
        },
        "next_action": "Independent acceptance of the data-quality/contract correction; separately, canonical governance should only reopen N1 after a fresh successful local USD-M exchange-metadata probe or an authorized equivalent deterministic validation path.",
        "owner_action": "NONE",
    }
    DELIVERY.mkdir(parents=True, exist_ok=True)
    write_json(DELIVERY / "BUILDER_DELIVERY_CANDIDATE.json", delivery)
    write_json(
        DELIVERY / "INDEPENDENT_ACCEPTANCE_PACKAGE.json",
        {
            "task_id": TASK_ID,
            "delivery_path": str(DELIVERY / "BUILDER_DELIVERY_CANDIDATE.json"),
            "delivery_sha256": sha256(DELIVERY / "BUILDER_DELIVERY_CANDIDATE.json"),
            "builder_status": delivery["builder_status"],
            "acceptor": "cloud-hub-01 / Hermes",
            "procedure": delivery["independent_acceptance"],
            "no_builder_self_acceptance": True,
        },
    )
    print("builder_delivery=" + sha256(DELIVERY / "BUILDER_DELIVERY_CANDIDATE.json"))


if __name__ == "__main__":
    main()
