#!/usr/bin/env python3
import py_compile
import tempfile
import types
from pathlib import Path

import local_worker_client as worker


def main():
    instance = object.__new__(worker.LocalWorker)
    parameter_sets = [
        {
            "parameter_set_id": "breakout",
            "strategy_family": "donchian_breakout",
            "timeframe": "15m",
            "roi": {"0": 0.018},
            "stoploss": -0.04,
            "buy_rsi": 55,
            "sell_rsi": 76,
            "entry_signal_mode": "breakout_rsi_adx_1h",
            "exit_signal_mode": "rsi_only",
            "adx_threshold": 20,
            "informative_timeframes": ["1h"],
            "fee": 0.0005,
            "slippage_assumption": 0.0005,
        },
        {
            "parameter_set_id": "mean_reversion",
            "strategy_family": "bollinger_mean_reversion",
            "timeframe": "15m",
            "roi": {"0": 0.01},
            "stoploss": -0.03,
            "buy_rsi": 30,
            "sell_rsi": 55,
            "entry_signal_mode": "mean_reversion_bb",
            "exit_signal_mode": "rsi_only",
            "adx_threshold": 25,
            "fee": 0.0005,
            "slippage_assumption": 0.0005,
        },
    ]
    with tempfile.TemporaryDirectory() as tmp:
        strategies = Path(tmp) / "strategies"
        strategies.mkdir()
        layout = {"strategies_path": strategies}
        for index, parameter_set in enumerate(parameter_sets):
            path, proof = instance._write_parameter_strategy(
                layout, "RadarStrategy%d" % index, parameter_set
            )
            py_compile.compile(str(path), doraise=True)
            source = path.read_text(encoding="utf-8")
            assert proof["strategy_family"] == parameter_set["strategy_family"]
            if parameter_set["parameter_set_id"] == "breakout":
                assert "donchian_high_20" in source
                assert "volume_mean_20" in source
                assert '@informative("1h")' in source
            else:
                assert "bb_lower" in source
                assert '(dataframe["rsi"] < 30.0)' in source

        instance._freqtrade_layout = types.MethodType(
            lambda self, params: layout, instance
        )
        instance._ensure_freqtrade_dirs = types.MethodType(
            lambda self, current_layout: None, instance
        )

        def fake_backtest(
            self,
            task_id,
            params,
            strategy_name=None,
            strategy_path=None,
            parameter_set=None,
        ):
            eligible = parameter_set["parameter_set_id"] == "breakout"
            return {
                "status_ok": True,
                "result_status": "success",
                "structured_backtest_result": {
                    "pair": "BNB/USDT:USDT",
                    "timeframe": parameter_set["timeframe"],
                    "timerange": "20260301-20260601",
                    "strategy": strategy_name,
                    "total_trades": 32 if eligible else 24,
                    "entry_count": 32 if eligible else 24,
                    "exit_reason_unknown_ratio": 0,
                    "exit_reason_counts": {"roi": 20, "stop_loss": 12},
                    "profit_total_abs": 4.0 if eligible else -2.0,
                    "profit_factor": 1.2 if eligible else 0.8,
                    "max_drawdown": 0.08,
                    "futures_risk": {
                        "slippage_cost_estimate": 0.5,
                        "funding_cost_estimate": 0.2,
                    },
                },
                "promotion_decision": {},
            }

        instance._run_structured_backtest = types.MethodType(
            fake_backtest, instance
        )
        instance._finalize_light_evidence = types.MethodType(
            lambda self, task_id, task_type, evidence: evidence, instance
        )
        evidence = instance._execute_freqtrade_parameter_matrix(
            "radar-semantic-probe",
            {
                "pair": "BNB/USDT:USDT",
                "timeframe": "15m",
                "timerange": "20260301-20260601",
                "parameter_sets": parameter_sets,
                "strategy_family_radar_probe": True,
                "radar_stage": "discovery",
                "radar_window_id": "20260301_20260601",
                "success_gates": {
                    "minimum_trades_per_variant": 20,
                    "profit_factor_target": 1.05,
                    "net_pnl_target": 0,
                    "max_drawdown_limit": 0.15,
                },
            },
        )
        radar = evidence["radar_effectiveness"]
        assert radar["candidate_count"] == 1
        assert radar["candidates"][0]["parameter_set_id"] == "breakout"
        assert radar["candidates"][0]["cost_adjusted_net"] == 3.3
        assert radar["classification"] == (
            "RADAR_DISCOVERY_CANDIDATE_REQUIRES_OOS"
        )
        assert evidence["live_forbidden"] is True
        assert evidence["dry_run_forbidden"] is True

    print("radar_semantics: PASS")


if __name__ == "__main__":
    main()
