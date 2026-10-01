"""Create a declared non-economic Freqtrade fixture for offline loader testing."""

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric/04_reports/CODEX-DETERMINISTIC-VALIDATOR-METADATA-REPRODUCIBILITY-ROOT-CLOSURE-20260830/tests/freqtrade_offline_fixture")


def main():
    if ROOT.exists():
        shutil.rmtree(ROOT)
    strategies = ROOT / "user_data" / "strategies"
    data = ROOT / "data" / "futures"
    strategies.mkdir(parents=True)
    data.mkdir(parents=True)
    strategy = '''from freqtrade.strategy import IStrategy


class OfflineMetadataSmokeStrategy(IStrategy):
    INTERFACE_VERSION = 3
    can_short = False
    timeframe = "1h"
    startup_candle_count = 0
    minimal_roi = {"0": 10.0}
    stoploss = -0.99

    def populate_indicators(self, dataframe, metadata):
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = 0
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        return dataframe
'''
    (strategies / "OfflineMetadataSmokeStrategy.py").write_text(strategy, encoding="utf-8")
    started = datetime(2025, 1, 1, tzinfo=timezone.utc)
    rows = []
    for index in range(48):
        stamp = int((started + timedelta(hours=index)).timestamp() * 1000)
        price = 700.0 + index
        rows.append([stamp, price, price + 2, price - 2, price + 0.5, 1000 + index])
    (data / "BNB_USDT_USDT-1h-futures.json").write_text(json.dumps(rows), encoding="utf-8")
    config = {
        "max_open_trades": 1,
        "stake_currency": "USDT",
        "stake_amount": 100,
        "dry_run_wallet": 10000,
        "tradable_balance_ratio": 0.99,
        "fiat_display_currency": "USD",
        "dry_run": True,
        "dataformat_ohlcv": "json",
        "dataformat_trades": "json",
        "cancel_open_orders_on_exit": False,
        "trading_mode": "futures",
        "margin_mode": "isolated",
        "timeframe": "1h",
        "exchange": {
            "name": "binanceusdm",
            "key": "",
            "secret": "",
            "ccxt_config": {},
            "ccxt_async_config": {},
            "pair_whitelist": ["BNB/USDT:USDT"],
            "pair_blacklist": [],
        },
        "pairlists": [{"method": "StaticPairList"}],
        "bot_name": "offline_metadata_non_economic_smoke",
        "initial_state": "stopped",
        "internals": {"process_throttle_secs": 5},
        "entry_pricing": {
            "price_side": "same", "use_order_book": True, "order_book_top": 1,
            "price_last_balance": 0.0,
            "check_depth_of_market": {"enabled": False, "bids_to_ask_delta": 1},
        },
        "exit_pricing": {"price_side": "same", "use_order_book": True, "order_book_top": 1},
        "order_types": {
            "entry": "limit", "exit": "limit", "emergency_exit": "market",
            "force_entry": "market", "force_exit": "market", "stoploss": "market",
            "stoploss_on_exchange": False,
        },
        "order_time_in_force": {"entry": "GTC", "exit": "GTC"},
        "unfilledtimeout": {"entry": 10, "exit": 10, "exit_timeout_count": 0, "unit": "minutes"},
        "telegram": {"enabled": False, "token": "quant_fabric_disabled_telegram_token", "chat_id": "0"},
    }
    (ROOT / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"root": str(ROOT), "rows": len(rows), "purpose": "non_economic_offline_loader_smoke"}, sort_keys=True))


if __name__ == "__main__":
    main()
