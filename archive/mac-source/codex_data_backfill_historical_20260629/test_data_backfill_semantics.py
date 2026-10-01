#!/usr/bin/env python3
import json
import tempfile
from pathlib import Path

import observer_candidate_bridge as observer


def main():
    original_resource = observer.l02_resource_gate
    original_recent = observer.recent_jsonl_records
    original_state = observer.DATA_COVERAGE_STATE
    original_active = observer._backfill_task_active
    try:
        observer.l02_resource_gate = lambda required_capability=None: (
            True,
            {
                "required_capability": required_capability,
                "required_capability_present": True,
            },
        )
        observer._backfill_task_active = lambda dedup_key: False
        source = {
            "source_task_id": "sample-expansion-source",
            "evidence_ref": "sample-expansion.json",
            "research_axis": "strategy_family_radar_sample_expansion_v1",
            "parameter_set_id": "sample_expansion_1h_trend_4h",
            "data_prepare": {
                "conversions": [
                    {
                        "timeframe": "1h",
                        "first_candle_ms": 1766448000000,
                    },
                    {
                        "timeframe": "4h",
                        "first_candle_ms": 1776816000000,
                    },
                ]
            },
        }
        observer.recent_jsonl_records = (
            lambda path, limit=0: [source]
            if path.endswith("execution_quality_ledger.jsonl")
            else []
        )
        with tempfile.TemporaryDirectory() as tmp:
            observer.DATA_COVERAGE_STATE = str(
                Path(tmp) / "coverage_state.json"
            )
            candidate = observer.bnb_historical_backfill_candidate()
            assert candidate["candidate"] == "data_backfill_historical"
            assert candidate["historical_ranges"]["1h"] == {
                "start_date": "2025-06-01",
                "end_date": "2025-12-22",
            }
            assert candidate["historical_ranges"]["4h"] == {
                "start_date": "2025-05-15",
                "end_date": "2026-04-21",
            }
            task = observer.build_task(
                "data_backfill_historical",
                observer.HANDLER_MAP["data_backfill_historical"],
                "20260629",
                market_context={},
                candidate=candidate,
            )
            params = task["params"]
            assert task["task_type"] == "freqtrade_download_sample_data"
            assert task["target_node"] == "local-02"
            assert params["timeframes"] == ["1h", "4h"]
            assert params["backfill_mode"] == "historical_prepend"
            assert params["check_only"] is False
            assert params["research_only"] is True
            assert params["live_forbidden"] is True
            assert params["deploy_forbidden"] is True
            assert params["dry_run_forbidden"] is True
            assert params["days"] == 547
            assert "historical_ranges" in params
            assert "backfill_complete" in task["expected_evidence"]
            valid, errors = observer.validate_data_backfill_task(task)
            assert valid, errors
            invalid = json.loads(json.dumps(task))
            invalid["params"]["live_forbidden"] = False
            valid, errors = observer.validate_data_backfill_task(invalid)
            assert not valid and "live_forbidden" in errors

            coverage_path = Path(observer.DATA_COVERAGE_STATE)
            coverage_path.write_text(
                json.dumps(
                    {
                        "backfill_complete": True,
                        "coverage_gate_passed": True,
                        "coverage_fingerprint": "a" * 64,
                        "evidence_ref": "backfill.json",
                    }
                ),
                encoding="utf-8",
            )
            discovery = [
                {
                    "source_task_id": "discovery",
                    "evidence_index_line": 1,
                    "pair": "BNB/USDT:USDT",
                    "research_axis": "strategy_family_radar_discovery_v1",
                    "parameter_set_id": f"discovery-{idx}",
                    "net_pnl": -1,
                    "profit_factor": 0.8,
                    "total_trades": 30,
                }
                for idx in range(6)
            ]
            fee_rows = [
                {
                    "source_task_id": "fee",
                    "evidence_index_line": 1,
                    "pair": "BNB/USDT:USDT",
                    "research_axis": "entry_regime_fee_aware_v1",
                    "parameter_set_id": f"fee-{idx}",
                    "net_pnl": -1,
                    "profit_factor": 0.8,
                }
                for idx in range(4)
            ]
            expansion = dict(source)
            expansion.update(
                {
                    "evidence_index_line": 2,
                    "pair": "BNB/USDT:USDT",
                    "net_pnl": 2.0,
                    "profit_factor": 1.2,
                    "total_trades": 6,
                    "parameter_set": {
                        "parameter_set_id": "sample_expansion_1h_trend_4h",
                        "timeframe": "1h",
                        "entry_signal_mode": "ema_rsi_adx_4h",
                        "informative_timeframes": ["4h"],
                    },
                }
            )
            observer.recent_jsonl_records = (
                lambda path, limit=0: fee_rows + discovery + [expansion]
                if path.endswith("execution_quality_ledger.jsonl")
                else []
            )
            observer._radar_task_active = lambda stage, window: False
            rerun = observer.bnb_strategy_family_radar_candidate()
            assert rerun["radar_stage"] == "full_coverage_recheck"
            assert rerun["parameter_sets"][0]["coverage_fingerprint"] == "a" * 64
            rerun_task = observer.build_task(
                "bnb_strategy_family_radar",
                observer.HANDLER_MAP["bnb_strategy_family_radar"],
                "20260629",
                market_context={},
                candidate=rerun,
            )
            assert (
                rerun_task["params"]["research_axis"]
                == "strategy_family_radar_full_coverage_v1"
            )
            assert rerun_task["params"]["timerange"] == "20250601-20260601"
            assert len(rerun_task["params"]["parameter_sets"]) == 1
    finally:
        observer.l02_resource_gate = original_resource
        observer.recent_jsonl_records = original_recent
        observer.DATA_COVERAGE_STATE = original_state
        observer._backfill_task_active = original_active
    print("data_backfill_semantics: PASS")


if __name__ == "__main__":
    main()
