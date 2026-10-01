#!/usr/bin/env python3
import tempfile
import types
from pathlib import Path

import local_worker_client as worker


def main():
    instance = object.__new__(worker.LocalWorker)
    with tempfile.TemporaryDirectory() as tmp:
        strategies = Path(tmp) / "strategies"
        strategies.mkdir()
        layout = {"strategies_path": strategies}

        parameter_sets = [
            {
                "parameter_set_id": f"{timeframe}_buy_rsi_{buy_rsi}",
                "timeframe": timeframe,
                "roi": {"0": 0.012},
                "stoploss": -0.05,
                "buy_rsi": buy_rsi,
                "sell_rsi": 75,
                "entry_signal_mode": "ema_and_rsi",
                "exit_signal_mode": "rsi_only",
            }
            for timeframe in ("5m", "15m")
            for buy_rsi in (20, 35, 50, 65)
        ]

        proofs = []
        for index, parameter_set in enumerate(parameter_sets):
            path, proof = instance._write_parameter_strategy(
                layout, f"EntryProbe{index}", parameter_set
            )
            source = path.read_text(encoding="utf-8")
            expected = f'(dataframe["rsi"] > {float(parameter_set["buy_rsi"])})'
            assert expected in source
            assert "populate_entry_trend.buy_rsi" in proof["consumed_by"]
            proofs.append(proof)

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
            buy_rsi = int(parameter_set["buy_rsi"])
            timeframe = parameter_set["timeframe"]
            base = 120 if timeframe == "5m" else 50
            trades = base - buy_rsi
            return {
                "status_ok": True,
                "result_status": "success",
                "structured_backtest_result": {
                    "pair": "BNB/USDT:USDT",
                    "timeframe": timeframe,
                    "timerange": "20260528-20260627",
                    "strategy": strategy_name,
                    "total_trades": trades,
                    "entry_count": trades,
                    "enter_tag_counts": {
                        f"ema_and_rsi_buy_rsi_{buy_rsi}": trades
                    },
                    "exit_reason_counts": {"rsi_only_sell_rsi_75": trades},
                    "profit_total_abs": -1.0,
                    "profit_factor": 0.9,
                },
                "promotion_decision": {
                    "decision": "demote_candidate",
                    "next_experiment": "",
                },
            }

        instance._run_structured_backtest = types.MethodType(
            fake_backtest, instance
        )
        instance._finalize_light_evidence = types.MethodType(
            lambda self, task_id, task_type, evidence: evidence, instance
        )

        evidence = instance._execute_freqtrade_parameter_matrix(
            "semantic-entry-probe",
            {
                "pair": "BNB/USDT:USDT",
                "timeframe": "5m",
                "timerange": "20260528-20260627",
                "parameter_sets": parameter_sets,
            },
        )
        entry = evidence["entry_effectiveness"]
        assert entry["entry_parameter_effective"] is True
        assert entry["entry_count_variance_by_timeframe"] == {
            "5m": 45,
            "15m": 45,
        }
        assert len(evidence["matrix_results"]) == 8
        assert evidence["no_trading_started"] is True
        assert len(proofs) == 8

    print("entry_quality_semantics: PASS")


if __name__ == "__main__":
    main()
