"""Closed-bar cross-sectional research in one native shared-capital backtest.

Rank the frozen peers by trailing close return; long the strongest, short the
weakest at the next native bar. Ties use sorted symbols; a flat/unknown panel
cannot create an entry. Daily/weekly decisions use Monday 00UTC as the anchor.
Receipt-bound portfolios can replay their exact closed-bar positions.
No FreqAI, LIVE export or inference of complete execution costs is provided.
"""
import logging
import re

from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd


logger = logging.getLogger(__name__)

HOUR_MS = 3_600_000


def frozen_book_points(book, pairs):
    """Accept a terminally flat, receipt-bound replay of an already frozen book."""
    pins = ('question_id', 'block_id', 'receipt_sha256')
    if (type(book) is not dict or set(book) != {*pins, 'points'}
            or any(type(book[key]) is not str or not re.fullmatch('[0-9a-f]{64}', book[key]) for key in pins)
            or type(book['points']) is not list or len(book['points']) < 2):
        raise ValueError('historical_panel_frozen_book')
    members = set(pairs)
    prior = 0
    for point in book['points']:
        if (type(point) is not dict or set(point) != {'decision_candle_open_ms', 'long', 'short'}
                or type(point['decision_candle_open_ms']) is not int
                or point['decision_candle_open_ms'] <= prior or point['decision_candle_open_ms'] % HOUR_MS
                or any(type(point[side]) is not list
                       or any(type(pair) is not str or pair not in members for pair in point[side])
                       or len(point[side]) != len(set(point[side])) for side in ('long', 'short'))
                or set(point['long']).intersection(point['short'])):
            raise ValueError('historical_panel_frozen_book_point')
        prior = point['decision_candle_open_ms']
    if point['long'] or point['short'] or not any(p['long'] or p['short'] for p in book['points']):
        raise ValueError('historical_panel_frozen_book_terminal')
    return book['points']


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
        settings = self._settings()
        book = settings.get('frozen_book')
        self._frozen_points = frozen_book_points(book, settings['pairs']) if book is not None else None
        if self._frozen_points is not None:
            # The paired SDK replay reads a prepared closed-bar decision tape.
            self.startup_candle_count = 0
            self.stoploss = -.99

    def _settings(self):
        if self.config.get("dry_run") is not True or self.config.get("runmode") is not RunMode.BACKTEST:
            raise ValueError("historical_panel_backtest_only")
        s = self.config.get("qf_panel_history")
        if (self.config.get("timeframe") != "1h" or type(s) is not dict
                or type(s.get("pairs")) is not list or len(s["pairs"]) < 2
                or s["pairs"] != sorted(set(s["pairs"]))
                or self.config.get("exchange", {}).get("pair_whitelist") != s["pairs"]):
            raise ValueError("historical_panel_configuration")
        if set(s) == {'pairs', 'frozen_book'} and type(s['frozen_book']) is dict:
            return s
        if (set(s) - {"volatility_stake_cap"} != {"pairs", "lookback_hours", "rebalance_hours"}
                or ("volatility_stake_cap" in s and s["volatility_stake_cap"] is not True)
                or type(s["lookback_hours"]) is not int or s["lookback_hours"] not in (168, 720)
                or type(s["rebalance_hours"]) is not int or s["rebalance_hours"] not in (24, 168)):
            raise ValueError("historical_panel_configuration")
        return s

    def populate_indicators(self, dataframe, metadata):
        s = self._settings()
        index = pd.DatetimeIndex(dataframe["date"])
        if self._frozen_points is not None:
            pair = metadata['pair']
            points = self._frozen_points
            dataframe['panel_rebalance'] = index.isin(pd.to_datetime(
                [point['decision_candle_open_ms'] for point in points], unit='ms', utc=True))
            for side in ('long', 'short'):
                dates = [point['decision_candle_open_ms'] for point in points if pair in point[side]]
                dataframe['panel_'+side] = index.isin(pd.to_datetime(dates, unit='ms', utc=True))
            return dataframe
        scores = {}
        volatilities = {}
        for pair in s["pairs"]:
            peer = self.dp.get_pair_dataframe(pair=pair, timeframe=self.timeframe)
            series = pd.Series(dtype=float, index=pd.DatetimeIndex([]))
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
            if s.get("volatility_stake_cap"):
                # A missing hour interrupts the window even if later rows exist.
                hourly = series.index.to_series().diff().eq(pd.Timedelta(hours=1))
                returns = np.log(series).diff().where(hourly)
                volatilities[pair] = returns.rolling(168).std().reindex(index)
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
        if volatilities:
            vol = pd.DataFrame(volatilities, index=index)
            known_volatility = np.isfinite(vol).all(axis=1) & vol.gt(0).all(axis=1)
            fraction = (vol.median(axis=1) / vol[metadata["pair"]]).clip(upper=1)
            dataframe["panel_stake_fraction"] = fraction.where(known_volatility).to_numpy()
        return dataframe

    def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake,
                            min_stake, max_stake, leverage, entry_tag, side, **kwargs):
        if self._frozen_points is not None:
            requested = max(proposed_stake, min_stake or 0)
            return requested if requested <= max_stake else 0.0
        if not self.config["qf_panel_history"].get("volatility_stake_cap"):
            return proposed_stake
        try:
            frame, _ = self.dp.get_analyzed_dataframe(pair=pair, timeframe=self.timeframe)
            previous = pd.Timestamp(current_time).floor("h") - pd.Timedelta(hours=1)
            tail = frame.tail(2)
            factors = tail.loc[tail["date"].eq(previous), "panel_stake_fraction"]
            if len(factors) != 1:
                return 0.0
            fraction = float(factors.iloc[0])
            size = min(proposed_stake * fraction, max_stake)
            if np.isfinite(size) and 0 < fraction <= 1 and size >= (min_stake or 0):
                return size
        except Exception as error:
            # The engine's exception fallback would otherwise use the unscaled stake.
            logger.warning("Cannot size offline panel entry for %s at %s: %s",
                           pair, current_time, type(error).__name__)
            return 0.0
        return 0.0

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
