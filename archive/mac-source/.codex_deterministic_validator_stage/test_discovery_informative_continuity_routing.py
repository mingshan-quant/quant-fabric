#!/usr/bin/env python3
"""Builder-side adversarial coverage for informative-input repair routing."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


SOURCE = Path(__file__).with_name("strategy_family_candidate_engine.py")
sys.path.insert(0, "/opt/quant-fabric/10_scripts")
SPEC = importlib.util.spec_from_file_location("candidate_engine_under_test", SOURCE)
assert SPEC and SPEC.loader
ENGINE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ENGINE)

CANDIDATE_ID = "test_informative_continuity"
ARTIFACT_SHA = "a" * 64
CONTRACT_SHA = "b" * 64
TIMERANGE = "20250101-20250102"
PAIR = "BNB/USDT:USDT"


def contract(*, candle_types: tuple[str, ...] = ("funding_rate", "mark")):
    return {
        "candidate_id": CANDIDATE_ID,
        "artifact_sha256_actual": ARTIFACT_SHA,
        "contract_sha256_actual": CONTRACT_SHA,
        "hot_asset": PAIR,
        "windows": {"discovery": TIMERANGE},
        "generated_by": "strategy_family_proposer_v3",
        "loadable_contract": True,
        "data_requirements": {
            "informative_pairs": [
                {"candle_type": kind, "pair": PAIR, "timeframe": "1h"}
                for kind in candle_types
            ],
        },
    }


def discovery_row(*, legacy: bool = False, post_continuity: bool = False):
    details = {
        "failure_reason": "no_data_found",
        "input_dataset_manifest": {
            "schema_version": "backtest_input_dataset_manifest_v1",
            "input_dataset_sha256": "c" * 64,
            "components": [
                {"kind": "ohlcv", "pair": PAIR, "timeframe": "1h"},
            ],
        },
    }
    if not legacy:
        details["deterministic_validator_metadata"] = {
            "prepared": True,
            "runtime_audit_valid": True,
            "execution_contract_sha256": "d" * 64,
        }
    return {
        "task_id": "discovery-post" if post_continuity else "discovery",
        "status": "failed",
        "timestamp": "2026-01-02T00:00:00+00:00" if post_continuity else "2026-01-01T00:00:00+00:00",
        "result_timestamp": "2026-01-02T00:00:00+00:00" if post_continuity else "2026-01-01T00:00:00+00:00",
        "failure_reason": "no_data_found",
        "result_details": details,
        "params": {
            "candidate_id": CANDIDATE_ID,
            "candidate_stage": "discovery",
            "strategy_file_sha256": ARTIFACT_SHA,
            "strategy_contract_sha256": CONTRACT_SHA,
            "timerange": TIMERANGE,
            "post_continuity_rerun": post_continuity,
            "continuity_fingerprint": "proof-1" if post_continuity else "",
        },
    }


def backfill_row():
    return {
        "task_id": "generic-backfill",
        "status": "completed",
        "timestamp": "2026-01-01T00:01:00+00:00",
        "result_timestamp": "2026-01-01T00:01:00+00:00",
        "params": {
            "candidate_id": CANDIDATE_ID,
            "candidate_stage": "data_backfill",
            "strategy_file_sha256": ARTIFACT_SHA,
            "strategy_contract_sha256": CONTRACT_SHA,
            "timerange": TIMERANGE,
            "timeframe": "1h",
        },
        "result_details": {
            "backfill_complete": True,
            "coverage_pct": 100,
            "expected_files": 1,
            "available_files": 1,
            "binance_vision_download": {
                "total_count": 1,
                "success_count": 1,
                "records": [{"ok": True}],
            },
            "freqtrade_data_conversions": {
                "1h": {
                    "ok": True,
                    "target_exists": True,
                    "converted_candles": 1,
                    "errors": [],
                },
            },
            "missing_dates": {},
        },
    }


def repair_row():
    return {
        "task_id": "continuity-repair",
        "status": "completed",
        "timestamp": "2026-01-01T00:02:00+00:00",
        "result_timestamp": "2026-01-01T00:02:00+00:00",
        "params": {
            "candidate_id": CANDIDATE_ID,
            "candidate_stage": "data_continuity_repair",
            "strategy_file_sha256": ARTIFACT_SHA,
            "strategy_contract_sha256": CONTRACT_SHA,
            "timerange": TIMERANGE,
        },
    }


def task_group(*rows):
    return {"_attempt_rows": list(rows), "_attempt_count": len(rows)}


def state(tasks, *, proofs=()):
    return ENGINE.stage_state(contract(), tasks, {}, list(proofs))


def require(label, actual, expected):
    assert actual == expected, f"{label}: expected {expected!r}, got {actual!r}"


def main():
    first = discovery_row()
    generic = backfill_row()
    tasks = {
        (CANDIDATE_ID, "discovery"): task_group(first),
        (CANDIDATE_ID, "data_backfill"): task_group(generic),
    }
    first_state = state(tasks)
    require(
        "generic OHLCV backfill cannot satisfy missing mark/funding",
        first_state["stage"],
        "DISCOVERY_DATA_CONTINUITY_REPAIR_READY",
    )
    require("repair is dispatchable", first_state["candidate_stage"], "data_continuity_repair")
    require(
        "both declared inputs are recorded",
        [item["candle_type"] for item in first_state["informative_input_gap"]["missing_informative_inputs"]],
        ["funding_rate", "mark"],
    )

    legacy_state = ENGINE.stage_state(
        contract(),
        {
            (CANDIDATE_ID, "discovery"): task_group(discovery_row(legacy=True)),
            (CANDIDATE_ID, "data_backfill"): task_group(generic),
        },
        {},
        [],
    )
    require("legacy no-data behavior remains bounded", legacy_state["stage"], "DISCOVERY_RETRY_READY")

    unsupported = ENGINE.stage_state(
        contract(candle_types=("premium_index",)),
        {(CANDIDATE_ID, "discovery"): task_group(first)},
        {},
        [],
    )
    require(
        "unsupported informative type fails closed",
        unsupported["stage"],
        "DISCOVERY_INFORMATIVE_INPUT_CONTRACT_ENGINEERING_REPAIR",
    )

    proof = {
        "candidate_id": CANDIDATE_ID,
        "strategy_artifact_sha256": ARTIFACT_SHA,
        "strategy_contract_sha256": CONTRACT_SHA,
        "timerange": TIMERANGE,
        "continuity_gate_passed": True,
        "evidence_file_verified": True,
        "continuity_fingerprint": "proof-1",
        "task_id": "continuity-repair",
    }
    repaired_tasks = {
        (CANDIDATE_ID, "discovery"): task_group(first),
        (CANDIDATE_ID, "data_continuity_repair"): task_group(repair_row()),
    }
    repaired = state(repaired_tasks, proofs=(proof,))
    require(
        "verified exact proof reopens exactly one retry",
        repaired["stage"],
        "DISCOVERY_RETRY_READY_AFTER_CONTINUITY",
    )

    bounded_tasks = {
        (CANDIDATE_ID, "discovery"): task_group(first, discovery_row(post_continuity=True)),
        (CANDIDATE_ID, "data_continuity_repair"): task_group(repair_row()),
    }
    bounded = state(bounded_tasks, proofs=(proof,))
    require(
        "failed post-proof retry does not loop", bounded["stage"],
        "DISCOVERY_RETRY_ENGINEERING_REPAIR",
    )

    print(json.dumps({
        "status": "PASS",
        "cases": {
            "generic_ohlcv_not_full_informative_proof": first_state["stage"],
            "legacy_behavior": legacy_state["stage"],
            "unsupported_type": unsupported["stage"],
            "verified_proof_reopen": repaired["stage"],
            "post_proof_bound": bounded["stage"],
        },
    }, sort_keys=True))


if __name__ == "__main__":
    main()
