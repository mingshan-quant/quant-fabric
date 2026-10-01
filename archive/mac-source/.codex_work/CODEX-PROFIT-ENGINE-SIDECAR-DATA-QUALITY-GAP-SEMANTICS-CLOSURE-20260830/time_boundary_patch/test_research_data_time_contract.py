#!/usr/bin/env python3
"""Boundary tests for half-open research windows and inclusive archive dates."""

from __future__ import annotations

import copy

from research_data_time_contract import (
    SIDECAR_WINDOW_SEMANTICS,
    data_time_requirements,
    validate_research_data_time_contract,
)


def specimen() -> dict:
    windows = {
        "discovery": "20250515-20260829",
        "oos_validation": "20260829-20260929",
    }
    requirements = data_time_requirements(
        knowledge_cutoff="20260828",
        discovery_timerange=windows["discovery"],
        oos_timerange=windows["oos_validation"],
        informative_timeframes=["1h"],
    )
    sidecar = {
        "source": "binance_vision_usdm_daily_metrics",
        "source_period": "5m",
        "output_period": "1h",
        "start_date": "2026-07-18",
        "end_date": "2026-08-29",
        "date_window_semantics": SIDECAR_WINDOW_SEMANTICS,
        "knowledge_cutoff": "20260828",
    }
    requirements["feature_sidecars"] = [sidecar]
    return {
        "knowledge_cutoff": "20260828",
        "windows": windows,
        "timerange": windows["discovery"],
        "oos_timerange": windows["oos_validation"],
        "data_requirements": requirements,
        "feature_sidecars": [sidecar],
    }


def assert_has(payload: dict, expected: str) -> None:
    errors = validate_research_data_time_contract(payload)
    assert expected in errors, (expected, errors)


def main() -> None:
    valid = specimen()
    assert valid["data_requirements"]["historical_ranges"]["1h"]["end_date"] == "20260828"
    assert validate_research_data_time_contract(valid) == []

    future_ohlcv = copy.deepcopy(valid)
    future_ohlcv["data_requirements"]["historical_ranges"]["1h"]["end_date"] = "20260829"
    assert_has(future_ohlcv, "historical_range_after_knowledge_cutoff:1h")

    stale_contract = copy.deepcopy(valid)
    stale_contract["data_requirements"].pop("time_boundary_contract")
    assert_has(stale_contract, "time_boundary_contract_missing_or_mismatched")

    future_sidecar = copy.deepcopy(valid)
    future_sidecar["feature_sidecars"][0]["end_date"] = "2026-08-30"
    future_sidecar["data_requirements"]["feature_sidecars"][0]["end_date"] = "2026-08-30"
    assert_has(future_sidecar, "feature_sidecar_after_knowledge_cutoff:0")

    ambiguous_sidecar = copy.deepcopy(valid)
    ambiguous_sidecar["feature_sidecars"][0].pop("date_window_semantics")
    assert_has(ambiguous_sidecar, "feature_sidecar_window_semantics_invalid:0")

    print("research_data_time_contract_tests=PASS")


if __name__ == "__main__":
    main()
