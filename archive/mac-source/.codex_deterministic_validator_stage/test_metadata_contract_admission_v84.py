#!/usr/bin/env python3
"""Adversarial admission checks for the offline metadata execution contract."""

import copy
import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
DELIVERY = ROOT / "04_reports" / "CODEX-DETERMINISTIC-VALIDATOR-METADATA-REPRODUCIBILITY-ROOT-CLOSURE-20260830"
ACTIVE = ROOT / "10_scripts" / "safe_task_ingestion.py"
ARTIFACTS = ROOT / "11_packages"
CANDIDATE_ID = "cross_asset_funding_oi_price_divergence_reversal_v1"


def load_module():
    active_scripts = str(ROOT / "10_scripts")
    if active_scripts not in sys.path:
        sys.path.insert(0, active_scripts)
    spec = importlib.util.spec_from_file_location("qf_active_safe_ingestion", ACTIVE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def canonical_contract_hash(module, contract):
    identity = {key: value for key, value in contract.items() if key != "execution_contract_sha256"}
    contract["execution_contract_sha256"] = module.canonical_contract_sha256(identity)


def source_task():
    selected = None
    for line in (ROOT / "14_ledgers" / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        params = record.get("params") if isinstance(record.get("params"), dict) else {}
        if params.get("candidate_id") == CANDIDATE_ID and params.get("candidate_stage") == "discovery":
            selected = record
    if not selected:
        raise RuntimeError("source_n1_task_missing")
    return selected


def assert_rejected(module, record, label):
    try:
        module.validate_task_semantics(record)
    except ValueError as exc:
        return {"label": label, "rejected": True, "reason": str(exc)}
    raise AssertionError(label + ": accepted unexpectedly")


def main():
    module = load_module()
    registry = json.loads((ARTIFACTS / "deterministic_validator_metadata_contract_registry_v1.json").read_text(encoding="utf-8"))
    contract = registry["entries"][0]["execution_contract"]
    valid = copy.deepcopy(source_task())
    valid["params"]["deterministic_validator_metadata"] = copy.deepcopy(contract)
    valid["require_worker_version"] = "V1.1.23.84"
    valid["required_capabilities"] = list(dict.fromkeys([
        *(valid.get("required_capabilities") or []),
        "freqtrade_offline_market_metadata_bundle_v1123_83",
        "freqtrade_offline_market_metadata_fail_closed_v1123_83",
        "deterministic_validator_metadata_semantics_v1",
        "freqtrade_offline_market_metadata_filename_contract_v1123_84",
        "freqtrade_offline_market_metadata_preflight_evidence_v1123_84",
    ]))
    module.validate_task_semantics(valid)

    attacks = []
    overclaim = copy.deepcopy(valid)
    overclaim["params"]["deterministic_validator_metadata"]["historical_truth"] = True
    canonical_contract_hash(module, overclaim["params"]["deterministic_validator_metadata"])
    attacks.append(assert_rejected(module, overclaim, "historical_truth_overclaim"))

    symbol_swap = copy.deepcopy(valid)
    symbol_swap["params"]["deterministic_validator_metadata"]["required_symbols"] = ["BTC/USDT:USDT"]
    canonical_contract_hash(module, symbol_swap["params"]["deterministic_validator_metadata"])
    attacks.append(assert_rejected(module, symbol_swap, "cross_candidate_symbol_reuse"))

    bundle_swap = copy.deepcopy(valid)
    bundle_swap["params"]["deterministic_validator_metadata"]["bundle_sha256"] = "f" * 64
    canonical_contract_hash(module, bundle_swap["params"]["deterministic_validator_metadata"])
    attacks.append(assert_rejected(module, bundle_swap, "producer_bundle_hash_rewrite"))

    stale_hash = copy.deepcopy(valid)
    stale_hash["params"]["deterministic_validator_metadata"]["fee_source"] = "implicit_exchange_fee"
    attacks.append(assert_rejected(module, stale_hash, "self_hash_stale_after_contract_mutation"))

    print(json.dumps({
        "status": "pass",
        "module_path": str(ACTIVE),
        "bundle_path": str(ARTIFACTS / "validator_metadata_bundle_v1.json"),
        "registry_path": str(ARTIFACTS / "deterministic_validator_metadata_contract_registry_v1.json"),
        "valid_contract": contract["execution_contract_sha256"],
        "attacks": attacks,
    }, ensure_ascii=True, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
