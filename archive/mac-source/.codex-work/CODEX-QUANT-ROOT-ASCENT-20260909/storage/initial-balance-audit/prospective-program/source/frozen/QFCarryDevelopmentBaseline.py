"""Development research: settled funding persistence, not a funding forecast.

The previous fully available settlement may inform a position. Missing events
are not filled; the source artifact must pass the exact cadence contract first.
Native Freqtrade cashflows, price risk and conservative costs are exported.
"""
import pandas as pd
from freqtrade.strategy import IStrategy


class QFCarryDevelopmentBaseline(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 240
    minimal_roi = {}
    stoploss = -0.10
    trailing_stop = False
    use_exit_signal = True
    process_only_new_candles = True
    position_adjustment_enable = False
    MODE = "baseline"
    HOLD_HOURS = 168
    COST_PER_ROUND_TRIP = 0.002

    def leverage(self, pair, current_time, current_rate, proposed_leverage,
                 max_leverage, entry_tag, side, **kwargs):
        return 1.0

    def informative_pairs(self):
        return [(pair, "1h", "funding_rate") for pair in self.dp.current_whitelist()]

    def populate_indicators(self, dataframe, metadata):
        frame = self.dp.get_pair_dataframe(metadata["pair"], "1h", candle_type="funding_rate")
        funding = frame[["date", "open"]].copy()
        funding["date"] = pd.to_datetime(funding["date"], utc=True).astype("datetime64[ns, UTC]")
        funding = funding.sort_values("date")
        if funding["date"].duplicated().any():
            raise ValueError("duplicate_funding_settlement")
        # No realized next payment enters the information set. An hour of
        # publication lag is conservative and explicit for a settled-rate feed.
        funding["available_at"] = funding["date"] + pd.Timedelta(hours=1)
        funding["carry_rate"] = funding["open"].rolling(3, min_periods=3).mean()
        funding["settlement_gaps"] = funding["date"].diff().dt.total_seconds().ne(28800).rolling(3).sum()
        funding.loc[funding["settlement_gaps"] > 0, "carry_rate"] = float("nan")
        original_index = dataframe.index
        data = dataframe.copy()
        data["date"] = pd.to_datetime(data["date"], utc=True).astype("datetime64[ns, UTC]")
        if data["date"].duplicated().any() or not data["date"].is_monotonic_increasing:
            raise ValueError("invalid_price_time_identity")
        if not data["date"].diff().iloc[1:].eq(pd.Timedelta(hours=1)).all():
            raise ValueError("incomplete_price_cadence")
        merged = pd.merge_asof(data.sort_values("date"), funding[["available_at", "carry_rate"]],
                               left_on="date", right_on="available_at", direction="backward",
                               tolerance=pd.Timedelta(hours=7), allow_exact_matches=True)
        merged.index = original_index
        merged["trend_168h"] = merged["close"].pct_change(168, fill_method=None).shift(1)
        merged["carry_budget"] = merged["carry_rate"].abs() * (self.HOLD_HOURS / 8)
        return merged

    def populate_entry_trend(self, dataframe, metadata):
        dates = pd.to_datetime(dataframe["date"], utc=True)
        decision_time = dates.dt.dayofweek.eq(0) & dates.dt.hour.eq(9)
        available = dataframe["carry_rate"].notna() & dataframe["volume"].gt(0)
        if self.MODE == "baseline":
            dataframe.loc[decision_time & dataframe["volume"].gt(0), ["enter_short", "enter_tag"]] = (1, "unconditional_weekly_short_control")
            return dataframe
        eligible = decision_time & available & dataframe["carry_budget"].ge(self.COST_PER_ROUND_TRIP)
        short = eligible & dataframe["carry_rate"].gt(0)
        long = eligible & dataframe["carry_rate"].lt(0)
        if self.MODE == "trend_guard":
            short &= dataframe["trend_168h"].le(0)
            long &= dataframe["trend_168h"].ge(0)
        dataframe.loc[short, ["enter_short", "enter_tag"]] = (1, "settled_positive_carry")
        dataframe.loc[long, ["enter_long", "enter_tag"]] = (1, "settled_negative_carry")
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if (current_time - trade.open_date_utc).total_seconds() >= self.HOLD_HOURS * 3600:
            return "pre_registered_holding_budget"
        return None
