"""Closed-bar cross-sectional research in one native shared-capital backtest.

Rank the frozen peers by trailing close return; long the strongest, short the
weakest at the next native bar. Ties use sorted symbols; a flat/unknown panel
cannot create an entry. Daily/weekly decisions use Monday 00UTC as the anchor.
No FreqAI, LIVE export or inference of complete execution costs is provided.
"""
from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd


class QFHistoricalPanel(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    startup_candle_count = 721
    process_only_new_candles = True
    can_short = True
    minimal_roi = {}
    stoploss = -.10

    def __init__(self, config):
        super().__init__(config)
        self._settings()

    def _settings(self):
        if self.config.get("dry_run") is not True or self.config.get("runmode") is not RunMode.BACKTEST:
            raise ValueError("historical_panel_backtest_only")
        s = self.config.get("qf_panel_history")
        if (self.config.get("timeframe") != "1h" or type(s) is not dict
                or set(s) != {"pairs", "lookback_hours", "rebalance_hours"}
                or type(s["pairs"]) is not list or not 2 <= len(s["pairs"]) <= 8
                or s["pairs"] != sorted(set(s["pairs"]))
                or self.config.get("exchange", {}).get("pair_whitelist") != s["pairs"]
                or type(s["lookback_hours"]) is not int or s["lookback_hours"] not in (168, 720)
                or type(s["rebalance_hours"]) is not int or s["rebalance_hours"] not in (24, 168)):
            raise ValueError("historical_panel_configuration")
        return s

    def populate_indicators(self, dataframe, metadata):
        s = self._settings()
        index = pd.DatetimeIndex(dataframe["date"])
        scores = {}
        for pair in s["pairs"]:
            peer = self.dp.get_pair_dataframe(pair=pair, timeframe=self.timeframe)
            series = pd.Series(dtype=float)
            if not peer.empty:
                dates = pd.DatetimeIndex(peer["date"])
                if dates.tz is None or dates.has_duplicates or not dates.is_monotonic_increasing:
                    raise ValueError("historical_panel_peer_clock")
                close = pd.to_numeric(peer["close"], errors="coerce")
                volume = pd.to_numeric(peer["volume"], errors="coerce")
                valid = np.isfinite(close) & close.gt(0) & np.isfinite(volume) & volume.gt(0)
                series = pd.Series(close.where(valid).to_numpy(), index=dates)
            current = series.reindex(index).to_numpy()
            previous = series.reindex(index-pd.Timedelta(hours=s["lookback_hours"])).to_numpy()
            scores[pair] = current/previous-1
        panel = pd.DataFrame(scores, index=index)
        known = np.isfinite(panel).all(axis=1) & panel.max(axis=1).gt(panel.min(axis=1))
        # All columns are pre-sorted; numpy argmax/argmin deterministically pick
        # the first tie. Unknown rows have no target, never an imputed zero score.
        values = panel.to_numpy()
        symbols = np.array(s["pairs"])
        top = symbols[np.argmax(values, axis=1)] if len(values) else []
        bottom = symbols[np.argmin(values, axis=1)] if len(values) else []
        anchor = pd.Timestamp("1970-01-05", tz="UTC")
        rebalance = ((index-anchor)//pd.Timedelta(hours=1)) % s["rebalance_hours"] == 0
        dataframe["panel_rebalance"] = rebalance
        dataframe["panel_long"] = known.to_numpy() & (top == metadata["pair"])
        dataframe["panel_short"] = known.to_numpy() & (bottom == metadata["pair"])
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        self._settings()
        dataframe["enter_long"] = (dataframe.panel_rebalance & dataframe.panel_long).astype(int)
        dataframe["enter_short"] = (dataframe.panel_rebalance & dataframe.panel_short).astype(int)
        dataframe["enter_tag"] = "historical_csm_shared_capital"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        self._settings()
        dataframe["exit_long"] = (dataframe.panel_rebalance & ~dataframe.panel_long).astype(int)
        dataframe["exit_short"] = (dataframe.panel_rebalance & ~dataframe.panel_short).astype(int)
        return dataframe
