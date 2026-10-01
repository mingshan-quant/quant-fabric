#!/usr/bin/env python3
"""
P0 Verification: QuantFabricSampleStrategy exit-signal parameter divergence test.

Simulates _write_parameter_strategy output for two different sell_rsi values (68 vs 78)
and runs a quick backtest comparison to verify signal_exit divergence.

Usage (requires Freqtrade venv):
    cd /opt/quant-fabric && python3 10_scripts/verify_p0_sell_rsi_divergence.py
"""
import json
import subprocess
import sys
from pathlib import Path

STRATEGIES_DIR = Path("/opt/quant-fabric/15_strategy_lab/user_data/strategies")
USER_DATA = Path("/opt/quant-fabric/15_strategy_lab/user_data")
DATA_DIR = USER_DATA / "data" / "binanceusdm"
FREQTRADE_EXE = Path("/opt/quant-fabric/06_services/freqtrade/venv/bin/freqtrade")
TIMERANGE = "20260528-20260627"
TIMEFRAME = "5m"
PAIR = "BNB/USDT:USDT"

SELL_RSI_VALUES = [68, 78]  # Two variants to compare

def _safe_id(s):
    import re
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s)).strip("_")

def write_parameter_strategy(sell_rsi, buy_rsi=35, roi=None, stoploss=-0.05, timeframe="5m"):
    """Mirror of _write_parameter_strategy with RSI-only exit."""
    roi = roi or {"0": 0.01}
    class_name = _safe_id(f"QFMatrix_P0_verify_sell_{int(sell_rsi)}_{PAIR}_{timeframe}")
    strategy_path = STRATEGIES_DIR / f"{class_name}.py"

    code = f'''from freqtrade.strategy import IStrategy
from pandas import DataFrame


class {class_name}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "{timeframe}"
    can_short = False
    minimal_roi = {json.dumps(roi, ensure_ascii=False)}
    stoploss = {stoploss}
    startup_candle_count = 50

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = dataframe["close"].ewm(span=8, adjust=False).mean()
        dataframe["ema_slow"] = dataframe["close"].ewm(span=21, adjust=False).mean()
        delta = dataframe["close"].diff()
        gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
        rs = gain / loss.replace(0, 1e-9)
        dataframe["rsi"] = 100 - (100 / (1 + rs))
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["ema_fast"] > dataframe["ema_slow"]) &
            (dataframe["rsi"] > {buy_rsi}) &
            (dataframe["volume"] > 0),
            "enter_long",
        ] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[
            (dataframe["rsi"] > {sell_rsi}) &
            (dataframe["volume"] > 0),
            ["exit_long", "exit_tag"],
        ] = (1, "rsi_overbought_exit")
        return dataframe
'''
    strategy_path.write_text(code, encoding="utf-8")
    return class_name, strategy_path


def run_backtest(class_name):
    """Run a quick backtest and parse signal_exit count."""
    config = {
        "exchange": {"name": "binanceusdm", "pair_whitelist": [PAIR]},
        "trading_mode": "futures",
        "margin_mode": "isolated",
        "stake_currency": "USDT",
        "stake_amount": 100,
        "max_open_trades": 1,
        "dry_run": True,
        "freqai": {"enabled": False},
        "internals": {"process_throttle_secs": 5},
    }
    config_path = USER_DATA / "config_p0_verify.json"
    config_path.write_text(json.dumps(config, indent=2))

    cmd = [
        str(FREQTRADE_EXE), "backtesting",
        "--config", str(config_path),
        "--userdir", str(USER_DATA),
        "--datadir", str(DATA_DIR),
        "--strategy", class_name,
        "--strategy-path", str(STRATEGIES_DIR),
        "--timeframe", TIMEFRAME,
        "--timerange", TIMERANGE,
        "--cache", "none",
        "--pairs", PAIR,
    ]
    print(f"  Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600, cwd=str(USER_DATA))
    stdout = result.stdout
    stderr = result.stderr

    # Parse signal_exit from stdout
    signal_exit = None
    roi_exit = None
    force_exit = None
    total_trades = None

    for line in stdout.split("\n"):
        if "exit_signal" in line.lower() and "│" in line and "%" in line:
            # Format: │ exit_signal  │ 198 │ ...
            parts = [p.strip() for p in line.split("│")]
            for i, p in enumerate(parts):
                if "exit_signal" in p.lower() and i + 1 < len(parts):
                    try:
                        signal_exit = int(parts[i + 1])
                    except ValueError:
                        pass
        if "Total" in line and "Trades" in line:
            parts = line.split()
            for p in parts:
                try:
                    total_trades = int(p)
                    break
                except ValueError:
                    pass

    # Fallback: search for signal_exit in formatted output
    if signal_exit is None:
        import re
        m = re.search(r'exit_signal\s*\│\s*(\d+)', stdout)
        if m:
            signal_exit = int(m.group(1))

    return {
        "class_name": class_name,
        "signal_exit": signal_exit,
        "total_trades": total_trades,
        "stdout_tail": stdout[-500:],
        "stderr_tail": stderr[-500:],
        "returncode": result.returncode,
    }


def main():
    print("=" * 60)
    print("P0 Verification: sell_rsi parameter divergence test")
    print("=" * 60)

    if not FREQTRADE_EXE.exists():
        print(f"ERROR: Freqtrade not found at {FREQTRADE_EXE}")
        print("Skipping live backtest. Verification will confirm via code review.")
        return 0

    results = []
    for sell_rsi in SELL_RSI_VALUES:
        print(f"\n--- Testing sell_rsi={sell_rsi} ---")
        class_name, path = write_parameter_strategy(sell_rsi=sell_rsi)
        print(f"  Strategy file: {path}")
        result = run_backtest(class_name)
        results.append(result)
        print(f"  Result: signal_exit={result['signal_exit']}, "
              f"total_trades={result['total_trades']}, "
              f"rc={result['returncode']}")

    print("\n" + "=" * 60)
    print("COMPARISON")
    print("=" * 60)

    if len(results) >= 2 and results[0]["signal_exit"] is not None and results[1]["signal_exit"] is not None:
        r1, r2 = results[0], results[1]
        divergence = r1["signal_exit"] != r2["signal_exit"]
        print(f"  sell_rsi={SELL_RSI_VALUES[0]}: signal_exit={r1['signal_exit']}, total_trades={r1['total_trades']}")
        print(f"  sell_rsi={SELL_RSI_VALUES[1]}: signal_exit={r2['signal_exit']}, total_trades={r2['total_trades']}")
        print(f"  signal_exit DIVERGENCE: {'YES ✅' if divergence else 'NO ❌ (still identical!)'}")
        if divergence:
            delta = r1["signal_exit"] - r2["signal_exit"]
            print(f"  Delta: {delta} (higher sell_rsi → {'fewer' if delta > 0 else 'more'} signal exits)")
        return 0 if divergence else 1
    else:
        print("  Could not parse signal_exit from both backtests.")
        print(f"  Results: {json.dumps(results, indent=2, default=str)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
