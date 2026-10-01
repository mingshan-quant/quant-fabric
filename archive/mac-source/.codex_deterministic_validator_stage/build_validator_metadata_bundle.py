#!/usr/bin/env python3
"""Build one immutable, as-of market-metadata bundle through the Hub guard."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
sys.path.insert(0, str(ROOT / "10_scripts"))

from binance_rate_limit_guard import fetch_json  # noqa: E402


SOURCE_URL = "https://fapi.binance.com/fapi/v1/exchangeInfo"
SCHEMA_VERSION = "deterministic_validator_metadata_bundle_v1"


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--raw-output", required=True)
    parser.add_argument("--symbol", action="append", required=True)
    parser.add_argument("--freqtrade-version", required=True)
    parser.add_argument("--ccxt-version", required=True)
    parser.add_argument("--producer", default="deterministic_validator_metadata_bundle_v1")
    args = parser.parse_args()

    requested_symbols = sorted(set(args.symbol))
    raw = fetch_json(
        SOURCE_URL,
        producer=args.producer,
        timeout=15,
        weight=1,
        min_interval_seconds=60,
    )
    if not isinstance(raw, dict) or not isinstance(raw.get("symbols"), list):
        raise RuntimeError("exchange_info_symbols_missing")
    raw_bytes = canonical_bytes(raw)
    raw_sha = sha256_bytes(raw_bytes)
    selected = [
        row for row in raw["symbols"]
        if isinstance(row, dict) and str(row.get("symbol") or "") in {
            symbol.replace("/", "").replace(":USDT", "") for symbol in requested_symbols
        }
    ]
    selected_by_id = {str(row.get("symbol") or ""): row for row in selected}
    expected_ids = {symbol.replace("/", "").replace(":USDT", "") for symbol in requested_symbols}
    if set(selected_by_id) != expected_ids:
        raise RuntimeError("requested_symbol_missing_from_exchange_info")
    observed_at = utc_now()
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "artifact_type": "freqtrade_offline_market_metadata_bundle",
        "generated_at": observed_at,
        "semantic_class": "AS_OF_AUTHORITATIVE_SNAPSHOT",
        "historical_truth": False,
        "network_mode": "offline_replay_fail_closed",
        "source": {
            "url": SOURCE_URL,
            "producer": args.producer,
            "observed_at": observed_at,
            "raw_exchange_info_sha256": raw_sha,
            "raw_exchange_info_schema": "binance_usdm_exchange_info",
        },
        "exchange": {
            "ccxt_id": "binanceusdm",
            "freqtrade_version_expected": args.freqtrade_version,
            "ccxt_version_expected": args.ccxt_version,
            "symbols": selected,
            "required_symbols": requested_symbols,
        },
        "execution_assumptions": {
            "semantic_class": "PRE_REGISTERED_EXECUTION_ASSUMPTION",
            "fee_source": "task_explicit_only",
            "leverage_tier_source": "freqtrade_builtin_static_file",
            "market_metadata_role": "pair_identity_precision_and_limits_startup_compatibility",
            "historical_economic_truth_claim": False,
        },
    }
    output = Path(args.output)
    raw_output = Path(args.raw_output)
    output.parent.mkdir(parents=True, exist_ok=True)
    raw_output.parent.mkdir(parents=True, exist_ok=True)
    raw_output.write_bytes(raw_bytes)
    output.write_bytes(canonical_bytes(bundle) + b"\n")
    print(json.dumps({
        "bundle_path": str(output),
        "bundle_sha256": sha256_bytes(output.read_bytes()),
        "raw_path": str(raw_output),
        "raw_exchange_info_sha256": raw_sha,
        "symbols": requested_symbols,
        "semantic_class": bundle["semantic_class"],
        "historical_truth": False,
    }, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
