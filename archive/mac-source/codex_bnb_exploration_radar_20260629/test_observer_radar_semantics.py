#!/usr/bin/env python3
import observer_candidate_bridge as observer


def main():
    original_resource = observer.l02_resource_gate
    original_recent = observer.recent_jsonl_records
    original_active = observer._radar_task_active
    original_window = observer._radar_window
    try:
        observer.l02_resource_gate = lambda required_capability=None: (
            True,
            {
                "required_capability": required_capability,
                "required_capability_present": True,
            },
        )
        observer._radar_task_active = lambda stage, window: False
        observer._radar_window = lambda: {
            "discovery_timerange": "20260301-20260601",
            "discovery_window_id": "20260301_20260601",
            "oos_timerange": "20260601-20260629",
            "oos_window_id": "20260601_20260629",
            "sample_expansion_timerange": "20250601-20260601",
            "sample_expansion_window_id": "20250601_20260601",
        }
        fee_rows = [
            {
                "pair": observer.DEFAULT_HOT_ASSET,
                "research_axis": "entry_regime_fee_aware_v1",
                "source_task_id": "fee-source",
                "parameter_set_id": "fee-%d" % index,
                "net_pnl": -1.0,
                "fee_aware_target_met": False,
                "evidence_index_line": 100 + index,
            }
            for index in range(4)
        ]
        observer.recent_jsonl_records = (
            lambda path, limit=0: fee_rows
            if path.endswith("execution_quality_ledger.jsonl")
            else []
        )
        candidate = observer.bnb_strategy_family_radar_candidate()
        assert candidate["radar_stage"] == "discovery"
        task = observer.build_task(
            "bnb_strategy_family_radar",
            observer.HANDLER_MAP["bnb_strategy_family_radar"],
            "20260629",
            market_context={},
            candidate=candidate,
        )
        params = task["params"]
        assert params["research_axis"] == (
            "strategy_family_radar_discovery_v1"
        )
        assert len(params["parameter_sets"]) == 6
        assert params["live_forbidden"] is True
        assert params["deploy_forbidden"] is True
        assert params["dry_run_forbidden"] is True
        assert "20260301_20260601" in params["dedup_key"]
        valid, errors = observer.validate_regime_adx_task(task)
        assert valid, errors

        discovery_rows = [
            {
                "pair": observer.DEFAULT_HOT_ASSET,
                "research_axis": "strategy_family_radar_discovery_v1",
                "source_task_id": "discovery-source",
                "parameter_set_id": "1h_trend_4h",
                "parameter_set": {
                    "parameter_set_id": "1h_trend_4h",
                    "strategy_family": "trend_regime_parent",
                    "timeframe": "1h",
                    "entry_signal_mode": "ema_rsi_adx_4h",
                    "fee": 0.0005,
                    "slippage_assumption": 0.0005,
                },
                "timeframe": "1h",
                "total_trades": 6,
                "profit_factor": 1.286,
                "net_pnl": 2.04,
                "net_after_fee_slippage_stress": 1.44,
                "exit_reason_unknown_ratio": 0,
            }
        ] + [
            {
                "pair": observer.DEFAULT_HOT_ASSET,
                "research_axis": "strategy_family_radar_discovery_v1",
                "source_task_id": "discovery-source",
                "parameter_set_id": "reject-%d" % index,
                "timeframe": "15m",
                "total_trades": 30,
                "profit_factor": 0.7,
                "net_pnl": -2.0,
                "net_after_fee_slippage_stress": -3.0,
                "exit_reason_unknown_ratio": 0,
            }
            for index in range(5)
        ]
        observer.recent_jsonl_records = (
            lambda path, limit=0: fee_rows + discovery_rows
            if path.endswith("execution_quality_ledger.jsonl")
            else []
        )
        sample = observer.bnb_strategy_family_radar_candidate()
        assert sample["radar_stage"] == "sample_expansion"
        assert sample["timeframe"] == "1h"
        sample_task = observer.build_task(
            "bnb_strategy_family_radar",
            observer.HANDLER_MAP["bnb_strategy_family_radar"],
            "20260629",
            market_context={},
            candidate=sample,
        )
        sample_params = sample_task["params"]
        assert sample_params["research_axis"] == (
            "strategy_family_radar_sample_expansion_v1"
        )
        assert sample_params["days"] == 365
        assert sample_params["timeframe"] == "1h"
        assert len(sample_params["parameter_sets"]) == 1
        valid, errors = observer.validate_regime_adx_task(sample_task)
        assert valid, errors
    finally:
        observer.l02_resource_gate = original_resource
        observer.recent_jsonl_records = original_recent
        observer._radar_task_active = original_active
        observer._radar_window = original_window
    print("observer_radar_semantics: PASS")


if __name__ == "__main__":
    main()
