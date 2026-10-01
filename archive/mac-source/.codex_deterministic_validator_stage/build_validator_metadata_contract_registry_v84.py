#!/usr/bin/env python3
"""Publish a narrow, hash-pinned offline validator contract registry entry.

The registry maps an existing immutable research contract to an as-of exchange
metadata snapshot.  It intentionally cannot alter the underlying hypothesis,
its strategy source, or any economic gate.
"""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


REGISTRY_SCHEMA = "deterministic_validator_metadata_contract_registry_v1"
CONTRACT_SCHEMA = "deterministic_validator_execution_contract_v1"
HASH_ALGORITHM = "sha256_canonical_json_utf8_sort_keys_compact_v1"


def canonical_bytes(value):
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha256_path(path):
    return sha256_bytes(Path(path).read_bytes())


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--candidate-contract", required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--required-symbol", action="append", required=True)
    parser.add_argument("--freqtrade-version", required=True)
    parser.add_argument("--ccxt-version", required=True)
    parser.add_argument("--raw-artifact-path", required=True)
    parser.add_argument("--implementation-release", required=True)
    parser.add_argument("--execution-contract-revision", required=True)
    args = parser.parse_args()

    bundle_path = Path(args.bundle)
    candidate_path = Path(args.candidate_contract)
    raw_path = Path(args.raw_artifact_path)
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    if bundle.get("schema_version") != "deterministic_validator_metadata_bundle_v1":
        raise RuntimeError("metadata_bundle_schema_invalid")
    if bundle.get("semantic_class") != "AS_OF_AUTHORITATIVE_SNAPSHOT":
        raise RuntimeError("metadata_bundle_semantic_class_invalid")
    if bundle.get("historical_truth") is not False:
        raise RuntimeError("metadata_bundle_claims_historical_truth")
    if bundle.get("network_mode") != "offline_replay_fail_closed":
        raise RuntimeError("metadata_bundle_network_mode_invalid")
    if candidate.get("candidate_id") != args.candidate_id:
        raise RuntimeError("candidate_id_does_not_match_contract")
    source = bundle.get("source") if isinstance(bundle.get("source"), dict) else {}
    raw_sha = sha256_path(raw_path)
    if str(source.get("raw_exchange_info_sha256") or "").lower() != raw_sha:
        raise RuntimeError("raw_artifact_hash_does_not_match_bundle")
    required_symbols = sorted(set(args.required_symbol))
    exchange = bundle.get("exchange") if isinstance(bundle.get("exchange"), dict) else {}
    available_symbols = {
        str(row.get("symbol") or "")
        for row in (exchange.get("symbols") or [])
        if isinstance(row, dict)
    }
    expected_raw_ids = {
        value.split(":", 1)[0].replace("/", "") for value in required_symbols
    }
    if not expected_raw_ids.issubset(available_symbols):
        raise RuntimeError("bundle_does_not_cover_required_symbols")
    if str(exchange.get("freqtrade_version_expected") or "") != args.freqtrade_version:
        raise RuntimeError("bundle_freqtrade_version_mismatch")
    if str(exchange.get("ccxt_version_expected") or "") != args.ccxt_version:
        raise RuntimeError("bundle_ccxt_version_mismatch")

    contract = {
        "schema_version": CONTRACT_SCHEMA,
        "contract_hash_algorithm": HASH_ALGORITHM,
        "candidate_id": args.candidate_id,
        "strategy_contract_sha256": sha256_path(candidate_path),
        "metadata_bundle_schema_version": bundle["schema_version"],
        "bundle_filename": bundle_path.name,
        "bundle_sha256": sha256_path(bundle_path),
        "raw_exchange_info_sha256": raw_sha,
        "metadata_semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
        "historical_truth": False,
        "network_mode": "offline_replay_fail_closed",
        "execution_assumption_semantic_class": "PRE_REGISTERED_EXECUTION_ASSUMPTION",
        "fee_source": "task_explicit_only",
        "exchange": "binanceusdm",
        "market_type": "futures",
        "required_symbols": required_symbols,
        "freqtrade_version_expected": args.freqtrade_version,
        "ccxt_version_expected": args.ccxt_version,
        "implementation_release": args.implementation_release,
        "execution_contract_revision": args.execution_contract_revision,
        "implementation_change_class": "outcome_blind_metadata_preflight_correction",
    }
    contract["execution_contract_sha256"] = sha256_bytes(canonical_bytes(contract))
    entry = {
        "candidate_id": args.candidate_id,
        "strategy_contract_sha256": contract["strategy_contract_sha256"],
        "execution_contract_sha256": contract["execution_contract_sha256"],
        "raw_artifact_path": str(raw_path),
        "raw_artifact_sha256": raw_sha,
        "execution_contract": contract,
    }
    registry = {
        "schema_version": REGISTRY_SCHEMA,
        "contract_hash_algorithm": HASH_ALGORITHM,
        "generated_at": utc_now(),
        "entries": [entry],
        "scope": "research_only_offline_deterministic_validator_metadata",
        "economic_promotion_authority": "none",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(canonical_bytes(registry) + b"\n")
    print(json.dumps({
        "registry_path": str(output),
        "registry_sha256": sha256_path(output),
        "candidate_id": args.candidate_id,
        "strategy_contract_sha256": contract["strategy_contract_sha256"],
        "execution_contract_sha256": contract["execution_contract_sha256"],
        "bundle_sha256": contract["bundle_sha256"],
        "raw_exchange_info_sha256": raw_sha,
        "historical_truth": False,
    }, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
