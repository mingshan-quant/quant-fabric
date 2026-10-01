#!/usr/bin/env python3
"""Regression checks for bounded data repair and truthful slot semantics."""

from strategy_family_candidate_engine import data_backfill_completion_proof, stage_state
from strategy_family_proposer import build_failure_memory


def task(task_id, status, stage, created_at):
    return {
        "task_id": task_id,
        "status": status,
        "created_at": created_at,
        "params": {
            "candidate_id": "candidate-1",
            "candidate_stage": stage,
            "strategy_artifact_sha256": "artifact-sha",
            "strategy_contract_sha256": "contract-sha",
            "timerange": "20250601-20260712" if stage == "discovery" else "",
        },
    }


contract = {
    "candidate_id": "candidate-1",
    "hot_asset": "BNB/USDT:USDT",
    "loadable_contract": True,
    "artifact_sha256": "artifact-sha",
    "contract_sha256_actual": "contract-sha",
    "windows": {"discovery": "20250601-20260712"},
    "data_requirements": {"data_pairs": ["BNB/USDT:USDT"]},
}
discovery = task("discovery-1", "failed", "discovery", "2026-07-26T05:00:00+00:00")
discovery["failure_reason"] = "no_data_found"

first_backfill = task(
    "backfill-1", "failed", "data_backfill", "2026-07-26T05:10:00+00:00"
)
first = stage_state(
    contract,
    {
        ("candidate-1", "discovery"): {**discovery, "_attempt_rows": [discovery]},
        ("candidate-1", "data_backfill"): {
            **first_backfill,
            "_attempt_rows": [first_backfill],
            "_attempt_count": 1,
        },
    },
    {},
    [],
)
assert first["stage"] == "DISCOVERY_DATA_BACKFILL_RETRY_READY", first
assert first["dispatch_ready"] is True, first
assert first["retry_generation"] == 2, first

second_backfill = task(
    "backfill-2", "failed", "data_backfill", "2026-07-26T05:20:00+00:00"
)
second = stage_state(
    contract,
    {
        ("candidate-1", "discovery"): {**discovery, "_attempt_rows": [discovery]},
        ("candidate-1", "data_backfill"): {
            **second_backfill,
            "_attempt_rows": [first_backfill, second_backfill],
            "_attempt_count": 2,
        },
    },
    {},
    [],
)
assert second["stage"] == "DISCOVERY_DATA_BACKFILL_ENGINEERING_REPAIR", second
assert second["dispatch_ready"] is False, second

complete_partial = task(
    "backfill-2", "partial", "data_backfill", "2026-07-26T05:20:00+00:00"
)
complete_partial["params"].update(
    {
        "timeframe": "1h",
        "timeframes": ["1h"],
        "historical_ranges": {
            "1h": {"start_date": "2025-06-01", "end_date": "20260712"}
        },
    }
)
complete_partial["failure_reason"] = "official_binance_vision_partial_download"
complete_partial["result_timestamp"] = "2026-07-26T05:30:00+00:00"
complete_partial["result_details"] = {
    "backfill_complete": True,
    "coverage_pct": 100.0,
    "expected_files": 407,
    "available_files": 407,
    "missing_dates": {"1h": []},
    "coverage_fingerprint": "coverage-sha",
    "historical_ranges": {
        "1h": {"start_date": "2025-06-01", "end_date": "20260712"}
    },
    "binance_vision_download": {
        "success_count": 407,
        "total_count": 407,
        "records": [{"ok": True} for _ in range(407)],
    },
    "freqtrade_data_conversions": {
        "1h": {
            "ok": True,
            "target_exists": True,
            "converted_candles": 9768,
            "errors": [],
        }
    },
}
proof = data_backfill_completion_proof(complete_partial)
assert proof["passed"] is True, proof
after_effective_backfill = stage_state(
    contract,
    {
        ("candidate-1", "discovery"): {**discovery, "_attempt_rows": [discovery]},
        ("candidate-1", "data_backfill"): {
            **complete_partial,
            "_attempt_rows": [complete_partial],
            "_attempt_count": 1,
        },
    },
    {},
    [],
)
assert after_effective_backfill["stage"] == "DISCOVERY_RETRY_READY", after_effective_backfill
assert after_effective_backfill["dependency_evidence"]["completion_proof"]["passed"] is True

for mutation, expected_failure in (
    (("missing_dates", {"1h": ["2026-07-01"]}), "missing_dates_present"),
    (("coverage_pct", 99.0), "coverage_below_100"),
):
    broken = {**complete_partial, "result_details": {**complete_partial["result_details"]}}
    broken["result_details"][mutation[0]] = mutation[1]
    broken_proof = data_backfill_completion_proof(broken)
    assert broken_proof["passed"] is False, broken_proof
    assert expected_failure in broken_proof["failures"], broken_proof

broken_conversion = {
    **complete_partial,
    "result_details": {
        **complete_partial["result_details"],
        "freqtrade_data_conversions": {
            "1h": {"ok": False, "target_exists": False, "converted_candles": 0}
        },
    },
}
assert "conversion_incomplete:1h" in data_backfill_completion_proof(broken_conversion)["failures"]

broken_records = {
    **complete_partial,
    "result_details": {
        **complete_partial["result_details"],
        "binance_vision_download": {
            **complete_partial["result_details"]["binance_vision_download"],
            "records": [{"ok": False}] + [{"ok": True} for _ in range(406)],
        },
    },
}
assert "download_record_failure" in data_backfill_completion_proof(broken_records)["failures"]

memory = build_failure_memory(
    {
        "candidates": [
            {
                "candidate_id": "candidate-1",
                "hot_asset": "BNB/USDT:USDT",
                "stage": "DISCOVERY_DATA_BACKFILL_ENGINEERING_REPAIR",
                "candidate_stage": "data_backfill",
                "dispatch_ready": False,
            }
        ],
        "hard_gates": {},
    },
    scheduler={},
    radar={},
    trial_state={"max_observed_window_end": "20260711"},
    target_asset="BNB/USDT:USDT",
)
assert memory["execution_slot_available"] is True, memory
assert memory["execution_slot_state"] == "EMPTY", memory
assert memory["candidate_slot_available"] is False, memory
assert memory["candidate_slot_state"] == "REPAIR_REQUIRED", memory

print("PASS: bounded repair, verified backfill completion, and split slot semantics")
