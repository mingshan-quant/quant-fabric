#!/usr/bin/env python3
"""Dry-run receiving-side checks for a time-bound data-backfill task."""

from __future__ import annotations

import copy

from research_data_time_contract import (
    SIDECAR_WINDOW_SEMANTICS,
    data_time_requirements,
)
from safe_task_ingestion import validate_strategy_family_data_backfill_task


def record() -> dict:
    requirements = data_time_requirements(
        knowledge_cutoff="20260828",
        discovery_timerange="20250515-20260829",
        oos_timerange="20260829-20260929",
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
    params = {
        "task_family": "bnb_strategy_family_data_backfill_v1",
        "candidate_id": "time-boundary-admission-probe",
        "candidate_stage": "data_backfill",
        "pair": "BNB/USDT:USDT",
        "market_type": "futures",
        "trading_mode": "futures",
        "timeframes": ["1h"],
        "historical_ranges": requirements["historical_ranges"],
        "timerange": "20250515-20260829",
        "knowledge_cutoff": "20260828",
        "windows": {
            "discovery": "20250515-20260829",
            "oos_validation": "20260829-20260929",
        },
        "time_boundary_contract": requirements["time_boundary_contract"],
        "data_requirements": requirements,
        "feature_sidecars": [sidecar],
        "backfill_mode": "historical_prepend",
        "check_only": False,
        "strategy_artifact_sha256": "a" * 64,
        "strategy_contract_sha256": "b" * 64,
        "research_only": True,
        "live_forbidden": True,
        "deploy_forbidden": True,
        "dry_run_forbidden": True,
    }
    return {
        "task_type": "freqtrade_download_sample_data",
        "target_node": "local-01",
        "params": params,
    }


def main() -> None:
    valid = record()
    validate_strategy_family_data_backfill_task(valid)

    future = copy.deepcopy(valid)
    future["params"]["historical_ranges"]["1h"]["end_date"] = "20260829"
    future["params"]["data_requirements"]["historical_ranges"]["1h"][
        "end_date"
    ] = "20260829"
    try:
        validate_strategy_family_data_backfill_task(future)
    except ValueError as exc:
        assert "research_time_contract_historical_range_after_knowledge_cutoff:1h" in str(exc)
    else:
        raise AssertionError("future_date_backfill_was_not_rejected")
    print("research_time_task_admission_tests=PASS")


if __name__ == "__main__":
    main()
