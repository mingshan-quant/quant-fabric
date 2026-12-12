"""Finite development plans for the existing R41 research loop.

The caller owns S's original core-write lock and persists the returned state
with its existing batch intent. This module does not execute, upload, allocate
funds, change the old history plan, or declare economic/holdout qualification.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import ast
import json
import math
from pathlib import Path
import re

import historical_research_v1 as H
import supply_core as S

VERSION = "R41-continuing-development-v1"
OWNER_SOURCE_SHA256 = "2de0d46096f8b5e8d3a44c90aadcc82ffe7cd3b22884d35cfe60ef0002f3eec0"
PLAN_SIZE = 12
LINEAGE_FIELDS = ("continuing_plan_id", "research_purpose", "mechanism_semantic_sha256")
NODE_RESEARCH_PATH = "config/node_research.json"
NODE_RESEARCH_VERSION = "R55-node-research-v1"
LEADER_PAIRS = {"CSMLBTC": "BTC/USDT:USDT", "CSMLETH": "ETH/USDT:USDT"}
EXPRESSION_B_PAIRS = [s+'/USDT:USDT' for s in ('1000PEPE','AAVE','ADA','ALGO','APT','ARB','ATOM','AVAX','BCH','BNB','BTC','DOGE','DOT','ETC','ETH','FIL','INJ','JUP','LINK','LTC','NEAR','OP','SAND','SOL','SUI','TRX','UNI','WIF','XLM','XRP')]
EXPRESSION_B_FUNDING_INDEX = 'c7382e799dda09488f8c98b857487496fc6ccb17879fde679138ac1ddd0f5406'
EXPRESSION_B_SOURCE_SHA256 = 'e5e2beccf926be08c3cde09ed1b0f332ee36f6ab0113727212c85709f1754c78'

UTC_HOUR_SEASONALITY = '''"""Previous natural days' same-entry-UTC-hour response; no hour selection."""
from datetime import timedelta
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = {preheat}
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = {stop}

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(pd.to_datetime(dataframe["date"], utc=True))
        opens = pd.to_numeric(dataframe["open"], errors="coerce")
        volumes = pd.to_numeric(dataframe["volume"], errors="coerce")
        valid = (np.isfinite(opens) & opens.gt(0) & np.isfinite(volumes)
                 & volumes.gt(0) & (dates.floor("h") == dates))
        prices = pd.Series(opens.where(valid).to_numpy(), index=dates)
        # Signal row t closes at t+1; trade opens at t+1, exits at t+2.
        # Historical observations use the SAME UTC entry hour, not row offsets.
        samples = []
{sample_lines}
        history = np.column_stack(samples)
        complete = np.isfinite(history).all(axis=1) & valid.to_numpy()
        estimate = history.mean(axis=1)
        dataframe["utc_hour_positive"] = complete & (estimate > {threshold})
        dataframe["utc_hour_negative"] = complete & (estimate < -{threshold})
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["{long_event}"].astype(int)
        dataframe["enter_short"] = dataframe["{short_event}"].astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        return (current_time - trade.open_date_utc >= timedelta(hours={hold})
                and "utc_hour_fixed_horizon" or None)
'''

MARK_PRICE_DEVIATION = '''"""Frozen same-perpetual traded/mark-price deviation study."""
from datetime import timedelta
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = {preheat}
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = {stop}

    def informative_pairs(self):
        return {informative}

    def populate_indicators(self, dataframe, metadata):
        dates = pd.to_datetime(dataframe["date"], utc=True)
        marks = self.dp.get_pair_dataframe(pair=metadata["pair"], timeframe="1h", candle_type="mark")
        marks = marks.reindex(columns=["date", "close"]).copy()
        marks["date"] = pd.to_datetime(marks["date"], utc=True)
        # A missing/duplicate mark is unavailable; never fill or join a later price.
        marks = marks.loc[~marks["date"].duplicated(keep=False)].set_index("date")
        mark = pd.Series(pd.to_numeric(marks["close"], errors="coerce")
                         .reindex(pd.DatetimeIndex(dates)).to_numpy(), index=dataframe.index)
        prices = dataframe[["open", "high", "low", "close"]]
        valid = (np.isfinite(prices).all(axis=1) & prices.gt(0).all(axis=1)
                 & prices["high"].ge(prices[["open", "close"]].max(axis=1))
                 & prices["low"].le(prices[["open", "close"]].min(axis=1))
                 & np.isfinite(dataframe["volume"]) & dataframe["volume"].gt(0)
                 & np.isfinite(mark) & mark.gt(0) & ~dates.duplicated(keep=False)
                 & dates.eq(dates.dt.floor("h")))
        complete = (valid.rolling({window_plus_one}).sum().eq({window_plus_one})
                    & dates.diff().eq(pd.Timedelta(hours=1)).rolling({window}).sum().eq({window}))
        basis = np.log((prices["close"] / mark).where(valid))
        prior = basis.shift(1).rolling({window})
        scale = prior.std(ddof=0)
        zscore = ((basis - prior.mean()) / scale).where(complete & scale.gt(0))
        event = complete & np.isfinite(zscore) & zscore.abs().ge({entry_z})
        dataframe["mark_deviation_zscore"] = zscore
        dataframe["mark_deviation_event"] = event
        # Bar t closes at t+1. Shift one extra hour; the SDK executes at t+2 open.
        delay_complete = dates.diff({delay}).eq(pd.Timedelta(hours={delay}))
        dataframe["mark_deviation_positive"] = (event & zscore.gt(0)).shift({delay}, fill_value=False) & delay_complete
        dataframe["mark_deviation_negative"] = (event & zscore.lt(0)).shift({delay}, fill_value=False) & delay_complete
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["{long_event}"].astype(int)
        dataframe["enter_short"] = dataframe["{short_event}"].astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        expired = current_time - trade.open_date_utc >= timedelta(hours={hold})
        return expired and "mark_deviation_horizon" or None
'''

RANGE_COMPRESSION = '''"""Paired development study of a range break after a quiet day."""
from datetime import timedelta
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = {preheat}
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = -0.035

    def populate_indicators(self, dataframe, metadata):
        dates = pd.to_datetime(dataframe["date"], utc=True)
        prices = dataframe[["open", "high", "low", "close"]]
        finite = np.isfinite(prices).all(axis=1) & np.isfinite(dataframe["volume"])
        valid = (finite & prices.gt(0).all(axis=1) & dataframe["volume"].gt(0)
                 & prices["high"].ge(prices[["open", "close"]].max(axis=1))
                 & prices["low"].le(prices[["open", "close"]].min(axis=1)))
        regular = dates.diff().eq(pd.Timedelta(hours=1))
        complete = (valid.rolling(49).sum().eq(49) & regular.rolling(48).sum().eq(48)
                    & dates.eq(dates.dt.floor("h")))
        # Both bands end before the decision bar. Compute in relative price units.
        upper = prices["high"].shift(1).rolling(24).max()
        lower = prices["low"].shift(1).rolling(24).min()
        width = upper / lower - 1
        prior_width = width.shift(24)
        compressed = complete & prior_width.gt(0) & width.le(prior_width / 2)
        dataframe["break_up"] = compressed & prices["close"].gt(upper)
        dataframe["break_down"] = compressed & prices["close"].lt(lower)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["{long_event}"].astype(int)
        dataframe["enter_short"] = dataframe["{short_event}"].astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        expired = current_time - trade.open_date_utc >= timedelta(hours=12)
        return expired and "range_break_horizon" or None
'''

CROSS_SECTIONAL_FUNDING = '''"""Settled-rate global selector; one target per shadow arm, no spot leg."""
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = {preheat}
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = {stop}

    def informative_pairs(self):
        return {informative}

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(pd.to_datetime(dataframe["date"], utc=True)).as_unit("ns")
        known = pd.DataFrame({{"cutoff": dates - pd.Timedelta(hours={delay})}})
        panel = {{}}
{panel_lines}
        rates = pd.DataFrame(panel, index=dates)
        complete = rates.notna().all(axis=1) & np.isfinite(rates).all(axis=1)
        winner = rates.abs().fillna(-1).idxmax(axis=1)
        selected = winner.eq(metadata["pair"]) & complete & (dataframe["volume"].to_numpy() > 0)
        score = rates[metadata["pair"]]
        rebalance = (dates.hour % {period} == {delay} % {period}) & (dates.minute == 0)
        dataframe["funding_rebalance"] = rebalance
        dataframe["funding_long"] = (selected & rebalance & score.lt(0)).to_numpy(dtype=int)
        dataframe["funding_short"] = (selected & rebalance & score.gt(0)).to_numpy(dtype=int)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["funding_long"]
        dataframe["enter_short"] = dataframe["funding_short"]
        dataframe.loc[(dataframe["enter_long"] + dataframe["enter_short"]) > 0, "enter_tag"] = "settled_funding_shadow"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        available = dataframe["funding_rebalance"] & dataframe["volume"].gt(0)
        dataframe["exit_long"] = (available & dataframe["funding_long"].eq(0)).astype(int)
        dataframe["exit_short"] = (available & dataframe["funding_short"].eq(0)).astype(int)
        return dataframe
'''

CROSS_SECTIONAL_MOMENTUM = '''"""Frozen global selector, one target per research arm; not a portfolio return."""
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 40
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = {stop}
    panel_pairs = {pairs}

    def informative_pairs(self):
        return {informative}

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(pd.to_datetime(dataframe["date"], utc=True))
        panel = {{}}
{panel_lines}
        closes = pd.DataFrame(panel, index=dates)
        closes = closes.where((closes > 0) & np.isfinite(closes))
        complete = closes.rolling({lookback}+1).count().eq({lookback}+1).all(axis=1)
        # Missing hours cannot masquerade as a complete 168-hour observation.
        hourly = dates.to_series().diff().eq(pd.Timedelta(hours=1))
        complete = complete & hourly.rolling({lookback}).sum().eq({lookback})
        returns = closes / closes.shift({lookback}) - 1
        winner = returns.abs().fillna(-1).idxmax(axis=1)
        selected = winner.eq(metadata["pair"]) & complete
        score = returns[metadata["pair"]]{confirmation}
        # A candle stamped 23:00 closes at 00:00. Freqtrade enters next bar.
        rebalance = ((dates.hour + 1) % 24 == {rebalance_hour}) & (dates.minute == 0)
        dataframe["csm_rebalance"] = rebalance
        dataframe["csm_long"] = (selected & rebalance & score.gt(0)).to_numpy(dtype=int)
        dataframe["csm_short"] = (selected & rebalance & score.lt(0)).to_numpy(dtype=int)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["csm_long"]
        dataframe["enter_short"] = dataframe["csm_short"]
        dataframe.loc[(dataframe["enter_long"] + dataframe["enter_short"]) > 0, "enter_tag"] = "global_momentum_shadow"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        # Keep a reselected position. FT processes entries before exits, so a
        # forced daily close would otherwise leave persistent winners flat.
        dataframe["exit_long"] = (dataframe["csm_rebalance"] & dataframe["csm_long"].eq(0)).astype(int)
        dataframe["exit_short"] = (dataframe["csm_rebalance"] & dataframe["csm_short"].eq(0)).astype(int)
        return dataframe
'''

LEADER_FOLLOWING = '''"""Closed-hour leader shock and follower underreaction; fixed horizon."""
from datetime import timedelta
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = {preheat}
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = {stop}

    def informative_pairs(self):
        return [({leader}, "1h")]

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(pd.to_datetime(dataframe["date"], utc=True))
        candles = self.dp.get_pair_dataframe(pair={leader}, timeframe=self.timeframe)
        candles = candles.reindex(columns=["date", "close", "volume"])
        closes = pd.Series(candles["close"].where(candles["volume"] > 0).to_numpy(),
            index=pd.DatetimeIndex(pd.to_datetime(candles["date"], utc=True))).reindex(dates)
        closes = closes.where((closes > 0) & np.isfinite(closes))
        complete = closes.rolling({state_hours}+{lag}+1).count().eq({state_hours}+{lag}+1)
        hourly = dates.to_series().diff().eq(pd.Timedelta(hours=1))
        complete = complete & hourly.rolling({state_hours}+{lag}).sum().eq({state_hours}+{lag})
        # At candle close, lag=0 uses that closed hour; lag=1 uses its predecessor.
        shock = (closes / closes.shift(1) - 1).shift({lag})
        target = dataframe["close"].where((dataframe["close"] > 0)
            & np.isfinite(dataframe["close"]) & dataframe["volume"].gt(0))
        own = target / target.shift(1) - 1
        usable = (complete.to_numpy() & np.isfinite(own) & dataframe["volume"].gt(0)
                  & (metadata["pair"] != {leader}))
        dataframe["leader_long"] = (usable & (shock.to_numpy() >= {move})
                                     & own.lt(shock.to_numpy())).astype(int)
        dataframe["leader_short"] = (usable & (shock.to_numpy() <= -{move})
                                      & own.gt(shock.to_numpy())).astype(int)
        # Regime is visible now and only labels trades, never selects a winner.
        dataframe["leader_market_up"] = (closes >= closes.shift({state_hours})).to_numpy()
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["{long_signal}"]
        dataframe["enter_short"] = dataframe["{short_signal}"]
        active = dataframe["enter_long"].eq(1) | dataframe["enter_short"].eq(1)
        dataframe.loc[active, "enter_tag"] = np.where(
            dataframe.loc[active, "leader_market_up"], "leader_market_up", "leader_market_down")
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        expired = current_time - trade.open_date_utc >= timedelta(hours={hold})
        return expired and "leader_fixed_horizon" or None
'''

# All four phases are causal; parameters are frozen in node_research.json.
CRASH_REBOUND_SHORT = '''"""Preregistered crash -> reclaim -> failed advance -> renewed decline."""
from freqtrade.strategy import IStrategy

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = True
    startup_candle_count = 40
    process_only_new_candles = True
    minimal_roi = {{"0": {roi}}}
    stoploss = {stop}

    def populate_indicators(self, dataframe, metadata):
        dataframe["ema_fast"] = dataframe["close"].ewm(span={drop_bars}, adjust=False).mean()
        dataframe["prior_low"] = dataframe["low"].rolling({weak_bars}).min().shift(1)
        dataframe["prior_high"] = dataframe["high"].rolling({weak_bars}).max().shift(1)
        bar = dataframe["close"].notna().cumsum() - 1
        crash = ((dataframe["close"] / dataframe["close"].shift({drop_bars}) - 1 <= -{drop_fraction})
                 & (dataframe["close"] < dataframe["close"].shift(1)) & (dataframe["volume"] > 0))
        # A new crash replaces the setup on the NEXT bar, so a renewed large
        # decline can finish the previous setup on its own closed candle.
        group = crash.shift(1, fill_value=False).cumsum()
        dropped = bar.where(crash).shift(1).ffill()
        anchor = dataframe["close"].where(crash).shift(1).ffill()
        reclaim = ((dataframe["close"] >= anchor * (1 + {reclaim_fraction}))
                   & (bar - dropped <= {rebound_bars}) & (group > 0))
        first_reclaim = reclaim & (reclaim.groupby(group).cumsum() == 1)
        reclaimed = bar.where(first_reclaim).groupby(group).ffill()
        peak = dataframe["high"].where(bar >= reclaimed).groupby(group).cummax()
        new_peak = peak.notna() & (peak.ne(peak.shift(1)) | first_reclaim)
        peaked = bar.where(new_peak).groupby(group).ffill()
        weak = (bar - peaked >= {weak_bars}) & (bar - reclaimed <= {failure_bars})
        candidate = (weak.shift(1, fill_value=False) & group.eq(group.shift(1))
                     & (bar - reclaimed <= {failure_bars}) & (dataframe["volume"] > 0)
                     & (dataframe["close"] < dataframe["prior_low"])
                     & (dataframe["close"] / dataframe["close"].shift(1) - 1 <= -{renewed_drop_fraction}))
        dataframe["crash_short_entry"] = (candidate & (candidate.groupby(group).cumsum() == 1)).astype(int)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = 0
        dataframe["enter_short"] = dataframe["crash_short_entry"]
        dataframe.loc[dataframe["enter_short"] == 1, "enter_tag"] = "crash_reclaim_failure"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        dataframe["exit_short"] = (dataframe["close"] > dataframe["prior_high"]).astype(int)
        return dataframe
'''


LIQUIDITY_WICK = '''"""Research-only OHLCV proxy for temporary liquidity absorption."""
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd

class {cls}(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    startup_candle_count = {preheat}
    can_short = True
    process_only_new_candles = True
    minimal_roi = {{}}
    stoploss = -0.035

    def populate_indicators(self, dataframe, metadata):
        dates = pd.to_datetime(dataframe["date"], utc=True)
        bars = dataframe[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
        volumes = pd.to_numeric(dataframe["volume"], errors="coerce")
        body_low = bars[["open", "close"]].min(axis=1)
        body_high = bars[["open", "close"]].max(axis=1)
        spread = bars.high - bars.low
        valid = (np.isfinite(bars).all(axis=1) & bars.gt(0).all(axis=1)
                 & bars.low.le(body_low) & bars.high.ge(body_high)
                 & np.isfinite(volumes) & volumes.gt(0))
        # A missing row or off-hour stamp invalidates the whole trailing window.
        hour = dates.dt.floor("h").eq(dates)
        window_ok = (valid & hour).rolling(25, min_periods=25).sum().eq(25)
        contiguous = dates.diff().eq(pd.Timedelta(hours=1)).rolling(24, min_periods=24).sum().eq(24)
        typical_volume = volumes.shift(1).rolling(24, min_periods=24).median()
        event = (window_ok & contiguous & spread.gt(0) & volumes.ge(2 * typical_volume)
                 & dates.dt.hour.mod(4).eq(0))
        dataframe["lower_wick"] = event & ((body_low - bars.low) * 3 >= spread * 2)
        dataframe["upper_wick"] = event & ((bars.high - body_high) * 3 >= spread * 2)
        dataframe["wick_exit"] = dates.dt.hour.mod(4).eq(2)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = dataframe["{long_event}"].astype(int)
        dataframe["enter_short"] = dataframe["{short_event}"].astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = dataframe["wick_exit"].astype(int)
        dataframe["exit_short"] = dataframe["wick_exit"].astype(int)
        return dataframe
'''


def _momentum_score_mode(cross, preheat):
    base = {"lookback_hours", "rebalance_utc_hour"}
    if (type(cross) is not dict or not base <= set(cross)
            or set(cross)-base-{"score_mode", "volatility_lookback_hours"}
            or type(cross["lookback_hours"]) is not int
            or not 1 <= cross["lookback_hours"] < preheat
            or type(cross["rebalance_utc_hour"]) is not int
            or not 0 <= cross["rebalance_utc_hour"] < 24):
        raise ValueError("research_cross_sectional_configuration")
    mode = cross.get("score_mode", "RAW")
    if mode == "RAW" and "volatility_lookback_hours" not in cross:
        return mode
    if (mode == "TWO_DAY_DIRECTION_AGREEMENT" and cross["lookback_hours"] == 24
            and "volatility_lookback_hours" not in cross and preheat >= 49):
        return mode
    # One fixed development question, not a volatility/window search grid.
    if (mode != "LAGGED_RETURN_STD" or cross["lookback_hours"] != 24
            or type(cross.get("volatility_lookback_hours")) is not int
            or cross["volatility_lookback_hours"] != 168 or preheat < 24+168):
        raise ValueError("research_cross_sectional_normalization")
    return mode


def research_configuration(value):
    """Closed, pre-outcome node input; no return, rank or adaptive window field."""
    fields = {"schema_version", "purpose", "training_interval", "reserved_intervals",
              "preheat_hours", "pairs", "timeframe", "concurrency", "fee_per_side",
              "coordinates", "criteria"}
    if (type(value) is not dict or not fields <= set(value)
            or set(value)-fields-{"training_intervals", "family_priority", "omit_unused_breakout_atr", "training_clock", "minimum_training_days", "crash_rebound_failure", "feedback_only_coordinates", "cross_sectional_momentum", "cross_sectional_funding", "leader_following", "liquidity_wick", "range_compression", "mark_price_deviation", "utc_hour_seasonality", "execution_pairs", "trend_direction", "trend_entry_mode", "comparison_sprint", "funding_time_contract", "funding_archive_index_sha256", "research_expression_b", "research_expression_variant", "research_expression_generic"}
            or type(value["schema_version"]) is not int or value["schema_version"] not in (1, 2)):
        raise ValueError("research_configuration_schema")
    if 'funding_time_contract' in value and (value['schema_version']!=2
            or value['funding_time_contract']!='EXACT_MS_V1'):
        raise ValueError('research_funding_time_contract')
    if 'funding_archive_index_sha256' in value and (value.get('funding_time_contract')!='EXACT_MS_V1'
            or type(value['funding_archive_index_sha256']) is not str
            or re.fullmatch(r'[0-9a-f]{64}',value['funding_archive_index_sha256']) is None):
        raise ValueError('research_funding_archive_index')
    # This metadata is read by the existing offline evaluator, not a new node
    # execution recipe. Old frozen configurations and their criteria stay intact.
    if "comparison_sprint" in value:
        draft = value["comparison_sprint"]
        if (type(draft) is not dict or draft.get("state") not in ("DRAFT_NOT_FROZEN", "FROZEN_METHOD_NOT_RANKING")
                or draft.get("execution_scope") != "OFFLINE_EVALUATOR_ONLY"
                or draft.get("rankings_enabled") is not False):
            raise ValueError("research_comparison_sprint_scope")
    generic=value.get('research_expression_generic')
    minimum_preheat=240
    if generic is not None:
        from producer import expression_preheat_research_v1 as ExpressionPreheat
        base={'schema','experiment_id','packet_sha256','coarse_state','template_path','funding_index_path','expression'}
        activity={'activity_path','activity_sha256','activity_manifest_path','activity_manifest_sha256',
                  'activity_config_path','activity_config_sha256'}
        if (type(generic)is not dict or set(generic) not in (base,base|activity)
            or generic.get('schema') not in ('qf.expression-research-source.v1','qf.expression-research-source.v2','qf.expression-research-source.v3')
            or ((generic.get('schema')=='qf.expression-research-source.v3') != ('activity_path' in generic))
            or (generic.get('schema')=='qf.expression-research-source.v3' and
                (any(type(generic.get(k))is not str or not generic[k] or generic[k].startswith('/')
                     or '..' in Path(generic[k]).parts for k in ('activity_path','activity_manifest_path','activity_config_path'))
                 or any(type(generic.get(k))is not str or re.fullmatch(r'[a-f0-9]{64}',generic[k]) is None
                        for k in ('activity_sha256','activity_manifest_sha256','activity_config_sha256'))))
            or type(generic.get('experiment_id'))is not str or re.fullmatch(r'coarse-panel-[a-f0-9]{64}',generic['experiment_id']) is None
            or type(generic.get('packet_sha256'))is not str or re.fullmatch(r'[a-f0-9]{64}',generic['packet_sha256']) is None
            or any(type(generic.get(k))is not str or not generic[k] or generic[k].startswith('/') or '..' in Path(generic[k]).parts for k in ('coarse_state','template_path','funding_index_path'))
            or type(generic.get('expression'))is not str or value['schema_version']!=2
            or value.get('training_clock')!='FIXED_CLOSED_UTC_WINDOW'
            or value.get('funding_time_contract')!='EXACT_MS_V1' or 'research_expression_b' in value):
            raise ValueError('research_expression_generic_configuration')
        minimum_preheat=ExpressionPreheat.required({'expression':generic['expression']})['preheat_hours']
    if (value["purpose"] != "DEVELOPMENT_ONLY" or value["timeframe"] != "1h"
            or type(value["concurrency"]) is not int or value["concurrency"] != 1
            or type(value["preheat_hours"]) is not int or value["preheat_hours"] < minimum_preheat
            or (generic is None and value["preheat_hours"]>720)
            or value["preheat_hours"] % 24
            or type(value["fee_per_side"]) not in (int, float)
            or not math.isfinite(value["fee_per_side"]) or not 0 < value["fee_per_side"] <= .01):
        raise ValueError("research_configuration_scope")
    pairs = value["pairs"]
    if (type(pairs) is not list or not 1 <= len(pairs) <= 30
            or any(type(pair) is not str or re.fullmatch(r"[A-Z0-9]{1,30}/USDT:USDT", pair) is None for pair in pairs)
            or len(pairs) != len(set(pairs))):
        raise ValueError("research_configuration_pairs")
    if "execution_pairs" in value:
        selected = value["execution_pairs"]
        if (value["schema_version"] != 2 or type(selected) is not list or not 2 <= len(selected) <= 12
                or any(type(pair) is not str for pair in selected)
                or len(set(selected)) != len(selected) or not set(selected) <= set(pairs)
                or type(value["coordinates"]) is not list or len(value["coordinates"]) != 1):
            raise ValueError("research_configuration_joint")
    def interval(text):
        if type(text) is not str or not re.fullmatch(r"\d{8}-\d{8}", text):
            raise ValueError("research_configuration_interval")
        left, right = [datetime.strptime(v, "%Y%m%d").replace(tzinfo=timezone.utc) for v in text.split("-")]
        if left >= right:raise ValueError("research_configuration_interval")
        return left, right
    left, right = interval(value["training_interval"])
    holdouts = value["reserved_intervals"]
    # A reviewed fixed development recipe may declare shorter listed history.
    # Leave the field absent for every existing recipe: its bytes, identity and
    # 365-day default stay unchanged. This does not waive observed input cover.
    minimum_days = value.get("minimum_training_days", 365)
    if "minimum_training_days" in value and (
            value["schema_version"] != 2
            or value.get("training_clock") != "FIXED_CLOSED_UTC_WINDOW"
            or type(minimum_days) is not int or not 1 <= minimum_days <= 3650):
        raise ValueError("research_configuration_minimum_training_days")
    if (type(holdouts) is not list or not holdouts or len(holdouts) != len(set(holdouts))
            or not minimum_days <= (right-left).days <= 3650
            or right > datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)):
        raise ValueError("research_configuration_training_or_holdout")
    if value["schema_version"] == 1:
        if H.OLD_OOS not in holdouts or "training_clock" in value:
            raise ValueError("research_configuration_training_or_holdout")
    elif (value.get("training_clock") not in ("EXPANDING_CLOSED_UTC_DAY", "FIXED_CLOSED_UTC_WINDOW")
            or "training_intervals" in value
            or value["training_clock"] == "EXPANDING_CLOSED_UTC_DAY" and holdouts != [
                (right+timedelta(days=1)).strftime("%Y%m%d")+"-"+(right+timedelta(days=15)).strftime("%Y%m%d")]):
        # A new development experiment has its own prospective holdout. Old
        # version-1 frozen experiments keep their original holdout unchanged.
        raise ValueError("research_configuration_forward_holdout")
    for reserved in holdouts:
        a, b = interval(reserved)
        # Fixed development may reuse released data; retain its historical
        # reserved marker without declaring another independent holdout.
        if (value.get("training_clock") != "FIXED_CLOSED_UTC_WINDOW"
                and left-timedelta(hours=value["preheat_hours"]) < b and right > a):
            raise ValueError("research_configuration_holdout_overlap")
    if "training_intervals" in value:
        windows = value["training_intervals"]
        if (type(windows) is not list or not 2 <= len(windows) <= 8
                or any(type(window) is not str for window in windows)
                or value["training_interval"] not in windows or len(set(windows)) != len(windows)):
            raise ValueError("research_configuration_window_sequence")
        ranges = [interval(window) for window in windows]
        for i, (a, b) in enumerate(ranges):
            if not 365 <= (b-a).days <= 3650 or b > datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0):
                raise ValueError("research_configuration_training_or_holdout")
            if any(a < d and b > c for c, d in ranges[:i]):
                raise ValueError("research_configuration_window_overlap")
            if any(a-timedelta(hours=value["preheat_hours"]) < d and b > c for c, d in map(interval, holdouts)):
                raise ValueError("research_configuration_holdout_overlap")
    criteria = value["criteria"]
    if (type(criteria) is not dict or set(criteria) != {"walk_forward_folds", "cost_multiplier", "minimum_trades",
            "positive_doubled_cost_required", "positive_folds_required", "funding_required",
            "lookahead_required", "recursive_required"}
            or type(criteria["walk_forward_folds"]) is not int or not 5 <= criteria["walk_forward_folds"] <= 10
            or type(criteria["minimum_trades"]) is not int or not 30 <= criteria["minimum_trades"] <= 100000
            or type(criteria["cost_multiplier"]) not in (int, float) or criteria["cost_multiplier"] != 2
            or any(criteria[k] is not True for k in ("positive_doubled_cost_required", "positive_folds_required",
                "funding_required", "lookahead_required", "recursive_required"))):
        raise ValueError("research_configuration_criteria")
    # research_folds reserves the first segment for training, then emits the
    # declared validation folds. Every segment must contain a whole UTC day;
    # this structural lower bound grants no sample or economic qualification.
    if minimum_days < criteria["walk_forward_folds"] + 1:
        raise ValueError("research_configuration_training_folds")
    rows = value["coordinates"]
    if generic is not None:
        if rows!=[]:raise ValueError('research_expression_generic_configuration')
        return value
    if 'research_expression_variant' in value and 'research_expression_b' not in value:
        raise ValueError('research_expression_b_configuration')
    if 'research_expression_b' in value:
        allowed=fields|{'training_clock','minimum_training_days','funding_time_contract','funding_archive_index_sha256','research_expression_b'}
        variant=value.get('research_expression_variant')
        if variant is not None:allowed.add('research_expression_variant')
        if (set(value)!=allowed or variant not in (None,'F8_DECISION_ONLY_V1') or value['research_expression_b'] is not True or value['schema_version']!=2
                or value.get('training_clock')!='FIXED_CLOSED_UTC_WINDOW'
                or value['training_interval']!='20260115-20260228' or value['preheat_hours']!=312
                or value['fee_per_side']!=.0035 or value['pairs']!=EXPRESSION_B_PAIRS or rows!=[]
                or value.get('funding_time_contract')!='EXACT_MS_V1'
                or value.get('funding_archive_index_sha256')!=EXPRESSION_B_FUNDING_INDEX):
            raise ValueError('research_expression_b_configuration')
        return value
    if type(rows) is not list or not (1 if "execution_pairs" in value else 3) <= len(rows) <= 512:
        raise ValueError("research_configuration_coordinates")
    if "utc_hour_seasonality" in value:
        season = value["utc_hour_seasonality"]
        if (type(season) is not dict or set(season) != {"arm", "lookback_days", "entry_return", "holding_hours"}
                or season.get("arm") not in ("FOLLOW", "FADE")
                or type(season.get("lookback_days")) is not int
                or not 1 <= season["lookback_days"] * 24 <= value["preheat_hours"]
                or type(season.get("entry_return")) not in (int, float)
                or not math.isfinite(season["entry_return"]) or not 0 < season["entry_return"] < 1
                or type(season.get("holding_hours")) is not int or season["holding_hours"] != 1
                or value.get("execution_pairs") != pairs
                or rows != [["trend", "UtcHourSeasonality", season["lookback_days"], season["holding_hours"], "0", "-0.035"]]
                or any(k in value for k in ("range_compression", "liquidity_wick", "leader_following",
                    "cross_sectional_funding", "cross_sectional_momentum", "mark_price_deviation"))):
            raise ValueError("research_utc_hour_seasonality_profile")
    if "mark_price_deviation" in value:
        deviation = value["mark_price_deviation"]
        if (type(deviation) is not dict or set(deviation) != {
                "arm", "lookback_hours", "entry_z", "holding_hours", "signal_delay_hours", "funding_contract"}
                or deviation.get("arm") not in ("MEAN_REVERSION", "CONTINUATION")
                or type(deviation.get("lookback_hours")) is not int
                or not 24 <= deviation["lookback_hours"] < value["preheat_hours"]
                or type(deviation.get("entry_z")) not in (int, float)
                or not math.isfinite(deviation["entry_z"]) or not 0 < deviation["entry_z"] <= 10
                or type(deviation.get("holding_hours")) is not int or not 1 <= deviation["holding_hours"] <= 24
                or type(deviation.get("signal_delay_hours")) is not int or deviation["signal_delay_hours"] != 1
                or deviation.get("funding_contract") != "RAW_MS_FUNDING_EXIT_ENTRY_V1"
                or value.get("execution_pairs") != value["pairs"]
                or len(rows) != 1 or rows[0] != ["mean_reversion", "MRMarkDeviation",
                    deviation["lookback_hours"], deviation["holding_hours"], "0", "-0.035"]
                or any(k in value for k in ("range_compression", "liquidity_wick", "leader_following",
                    "cross_sectional_funding", "cross_sectional_momentum"))):
            raise ValueError("research_mark_price_deviation_profile")
    if "range_compression" in value:
        if (value["range_compression"] not in ("CONTINUATION", "FADE")
                or rows != [["breakout", "BORangeCompression", 24, 48, "0", "-0.035"]]
                or value.get("execution_pairs") != ["BTC/USDT:USDT", "ETH/USDT:USDT"]
                or value["pairs"] != value["execution_pairs"]):
            raise ValueError("research_range_compression_profile")
    if "liquidity_wick" in value:
        if (value["liquidity_wick"] not in ("ABSORPTION", "CONTINUATION")
                or rows != [["mean_reversion", "MRLiquidityWick", 2, 24, "0", "-0.035"]]
                or value.get("execution_pairs") != ["BTC/USDT:USDT", "ETH/USDT:USDT"]
                or value["pairs"] != value["execution_pairs"]):
            raise ValueError("research_liquidity_wick_profile")
    feedback_only = value.get("feedback_only_coordinates", [])
    if (type(feedback_only) is not list
            or any(type(row) is not list or row not in rows for row in feedback_only)
            or len({S.digest(row) for row in feedback_only}) != len(feedback_only)):
        raise ValueError("research_configuration_feedback_reserve")
    if "crash_rebound_failure" in value:
        variant = value["crash_rebound_failure"]
        if (type(variant) is not dict or set(variant) != {"drop_fraction", "reclaim_fraction",
                "weak_bars", "failure_bars", "renewed_drop_fraction"}
                or any(type(variant[k]) not in (int, float) or not math.isfinite(variant[k])
                    or not 0 < variant[k] < 1 for k in ("drop_fraction", "reclaim_fraction", "renewed_drop_fraction"))
                or type(variant["weak_bars"]) is not int or type(variant["failure_bars"]) is not int
                or not 1 <= variant["weak_bars"] < variant["failure_bars"] <= value["preheat_hours"]):
            raise ValueError("research_crash_rebound_parameters")
    seen, families = set(), set()
    leader = value.get("leader_following")
    if leader is not None and (type(leader) is not dict
            or not {"minimum_move", "holding_hours"} <= set(leader)
            or set(leader)-{"minimum_move", "holding_hours", "direction"}
            or leader.get("direction", "follow") not in ("follow", "fade")
            or type(leader["minimum_move"]) not in (int, float)
            or not math.isfinite(leader["minimum_move"]) or not 0 < leader["minimum_move"] < 1
            or type(leader["holding_hours"]) is not int or not 1 <= leader["holding_hours"] <= 24):
        raise ValueError("research_leader_configuration")
    funding = value.get("cross_sectional_funding")
    if funding is not None and (type(funding) is not dict
            or set(funding) != {"settlement_hours", "signal_delay_hours"}
            or any(type(funding[k]) is not int for k in funding)
            or not 1 <= funding["signal_delay_hours"] <= funding["settlement_hours"] <= 24
            or 24 % funding["settlement_hours"] or len(pairs) < 2):
        raise ValueError("research_funding_configuration")
    cross = value.get("cross_sectional_momentum")
    if cross is not None:
        if len(pairs) < 2:raise ValueError("research_cross_sectional_configuration")
        _momentum_score_mode(cross, value["preheat_hours"])
    for row in rows:
        if (type(row) is not list or len(row) != 6 or row[0] not in {"trend", "breakout", "mean_reversion"}
                or type(row[1]) is not str or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", row[1])
                or S.family(row[1]) != row[0]
                or any(type(row[k]) is not int for k in (2, 3))):
            raise ValueError("research_configuration_coordinate")
        if row[0] in ("trend", "breakout") and max(row[2], row[3])+1 > value["preheat_hours"]:
            raise ValueError("research_configuration_coordinate_preheat")
        spec = dict(param_id=row[1], ema_fast=row[2], ema_slow=row[3], minimal_roi=row[4], stoploss=row[5])
        source = research_strategy(spec, "FrozenIdentity", value)
        key = H.mechanism_semantic_hash(source)
        if key in seen:raise ValueError("research_configuration_duplicate_mechanism")
        seen.add(key);families.add(row[0])
    if "execution_pairs" not in value and families != {"trend", "breakout", "mean_reversion"}:
        raise ValueError("research_configuration_mechanisms")
    if "family_priority" in value:
        priority = value["family_priority"]
        if (type(priority) is not list or len(priority) != len(families)
                or any(type(v) is not str for v in priority) or set(priority) != families):
            raise ValueError("research_configuration_family_priority")
    if "omit_unused_breakout_atr" in value and type(value["omit_unused_breakout_atr"]) is not bool:
        raise ValueError("research_configuration_unused_indicator")
    return value


def research_strategy(row, name, configuration):
    if row["param_id"] == "UtcHourSeasonality":
        season = configuration.get("utc_hour_seasonality")
        if type(season) is not dict or season.get("arm") not in ("FOLLOW", "FADE"):
            raise ValueError("research_utc_hour_seasonality_profile")
        follow = season["arm"] == "FOLLOW"
        sample_lines = "\n".join(
            "        starts = dates + pd.Timedelta(hours="+str(1-24*day)+")\n"
            "        ends = starts + pd.Timedelta(hours=1)\n"
            "        samples.append(prices.reindex(ends).to_numpy() / prices.reindex(starts).to_numpy() - 1)"
            for day in range(1, season["lookback_days"]+1))
        return UTC_HOUR_SEASONALITY.format(cls="QFThin"+name, preheat=configuration["preheat_hours"],
            stop=row["stoploss"], sample_lines=sample_lines, threshold=season["entry_return"],
            hold=season["holding_hours"], long_event="utc_hour_positive" if follow else "utc_hour_negative",
            short_event="utc_hour_negative" if follow else "utc_hour_positive")
    if row["param_id"] == "MRMarkDeviation":
        deviation = configuration.get("mark_price_deviation")
        if type(deviation) is not dict or deviation.get("arm") not in ("MEAN_REVERSION", "CONTINUATION"):
            raise ValueError("research_mark_price_deviation_profile")
        fade = deviation["arm"] == "MEAN_REVERSION"
        return MARK_PRICE_DEVIATION.format(cls="QFThin"+name, preheat=configuration["preheat_hours"],
            stop=row["stoploss"], informative=repr([(pair, "1h", "mark") for pair in configuration["pairs"]]),
            window=deviation["lookback_hours"], window_plus_one=deviation["lookback_hours"]+1,
            entry_z=deviation["entry_z"], delay=deviation["signal_delay_hours"], hold=deviation["holding_hours"],
            long_event="mark_deviation_negative" if fade else "mark_deviation_positive",
            short_event="mark_deviation_positive" if fade else "mark_deviation_negative")
    if row["param_id"] == "BORangeCompression":
        mode = configuration.get("range_compression")
        if mode not in ("CONTINUATION", "FADE"):
            raise ValueError("research_range_compression_profile")
        return RANGE_COMPRESSION.format(cls="QFThin"+name, preheat=configuration["preheat_hours"],
            long_event="break_up" if mode == "CONTINUATION" else "break_down",
            short_event="break_down" if mode == "CONTINUATION" else "break_up")
    if row["param_id"] == "MRLiquidityWick" and "liquidity_wick" in configuration:
        absorb = configuration["liquidity_wick"] == "ABSORPTION"
        return LIQUIDITY_WICK.format(cls="QFThin"+name, preheat=configuration["preheat_hours"],
            long_event="lower_wick" if absorb else "upper_wick",
            short_event="upper_wick" if absorb else "lower_wick")
    direction = configuration.get("trend_direction", "LONG")
    if direction not in ("LONG", "SHORT"):
        raise ValueError("research_trend_direction")
    entry_mode = configuration.get("trend_entry_mode", "STATE")
    if entry_mode not in ("STATE", "FIRST_CROSS"):
        raise ValueError("research_trend_entry_mode")
    if row["param_id"].startswith("CSML"):
        leader = LEADER_PAIRS.get(row["param_id"])
        parameters = configuration.get("leader_following")
        if (leader not in configuration["pairs"] or type(parameters) is not dict
                or parameters.get("direction", "follow") not in ("follow", "fade")
                or row["ema_fast"] not in (0, 1) or row["ema_slow"] != 24
                or str(row["minimal_roi"]) != "0"
                or not re.fullmatch(r"-0\.\d+", str(row["stoploss"]))
                or not -1 < float(row["stoploss"]) < 0):
            raise ValueError("research_leader_coordinate")
        return LEADER_FOLLOWING.format(cls="QFThin"+name, leader=repr(leader),
            preheat=configuration["preheat_hours"], lag=row["ema_fast"], state_hours=row["ema_slow"],
            move=parameters["minimum_move"], hold=parameters["holding_hours"], stop=row["stoploss"],
            long_signal="leader_short" if parameters.get("direction", "follow")=="fade" else "leader_long",
            short_signal="leader_long" if parameters.get("direction", "follow")=="fade" else "leader_short")
    if row["param_id"].startswith("CSMF"):
        funding = configuration.get("cross_sectional_funding")
        if (type(funding) is not dict or row["ema_fast"] != funding["signal_delay_hours"]
                or row["ema_slow"] != funding["settlement_hours"] or str(row["minimal_roi"]) != "0"
                or not re.fullmatch(r"-0\.\d+", str(row["stoploss"])) or not -1 < float(row["stoploss"]) < 0):
            raise ValueError("research_funding_coordinate")
        panel_lines=[]
        for pair in sorted(configuration["pairs"]):
            panel_lines.extend([
                '        observations = self.dp.get_pair_dataframe(pair='+repr(pair)+', timeframe=self.timeframe, candle_type="funding_rate")',
                '        observations = observations.reindex(columns=["date", "funding_rate"]).copy()',
                '        observations["funding_rate"] = pd.to_numeric(observations["funding_rate"], errors="coerce")',
                '        observations["date"] = pd.DatetimeIndex(pd.to_datetime(observations["date"], utc=True)).as_unit("ns")',
                '        observations = observations.sort_values("date")',
                '        matched = pd.merge_asof(known, observations, left_on="cutoff", right_on="date", direction="backward",',
                '            tolerance=pd.Timedelta(hours='+str(funding["settlement_hours"])+') - pd.Timedelta(nanoseconds=1))',
                '        panel['+repr(pair)+'] = matched["funding_rate"].to_numpy()'])
        return CROSS_SECTIONAL_FUNDING.format(cls="QFThin"+name, preheat=configuration["preheat_hours"],panel_lines='\n'.join(panel_lines),
            delay=funding["signal_delay_hours"], period=funding["settlement_hours"], stop=row["stoploss"],
            pairs=repr(sorted(configuration["pairs"])),
            informative=repr([(p,"1h","funding_rate") for p in sorted(configuration["pairs"])]))
    if row["param_id"].startswith("CSM"):
        cross = configuration.get("cross_sectional_momentum")
        mode = _momentum_score_mode(cross, configuration["preheat_hours"])
        if (type(cross) is not dict or row["ema_fast"] != cross["lookback_hours"]
                or row["ema_slow"] != 24 or str(row["minimal_roi"]) != "0"
                or not re.fullmatch(r"-0\.\d+", str(row["stoploss"]))
                or not -1 < float(row["stoploss"]) < 0):
            raise ValueError("research_cross_sectional_coordinate")
        panel_lines = "\n".join(
            "        candles = self.dp.get_pair_dataframe(pair="+repr(pair)+", timeframe=self.timeframe).reindex(columns=['date','close','volume'])\n"
            "        panel["+repr(pair)+"] = pd.Series(candles['close'].where(candles['volume'] > 0).to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(candles['date'], utc=True))).reindex(dates)"
            for pair in sorted(configuration["pairs"]))
        source = CROSS_SECTIONAL_MOMENTUM.format(cls="QFThin"+name,
            lookback=cross["lookback_hours"], rebalance_hour=cross["rebalance_utc_hour"],
            confirmation=('\n        previous = score.shift(24)'
                          '\n        selected = selected & complete.shift(24, fill_value=False)'
                          '\n        selected = selected & np.isfinite(score) & np.isfinite(previous)'
                          '\n        selected = selected & score.ne(0) & np.sign(score).eq(np.sign(previous))'
                          if mode == "TWO_DAY_DIRECTION_AGREEMENT" else ""),
            pairs=repr(sorted(configuration["pairs"])), stop=row["stoploss"], panel_lines=panel_lines,
            informative=repr([(pair,"1h") for pair in sorted(configuration["pairs"])] )).replace(
                "startup_candle_count = 40", "startup_candle_count = " + str(configuration["preheat_hours"]))
        if mode == "LAGGED_RETURN_STD":
            original = ('        winner = returns.abs().fillna(-1).idxmax(axis=1)\n'
                        '        selected = winner.eq(metadata["pair"]) & complete\n')
            if source.count(original) != 1:raise ValueError("research_cross_sectional_template")
            source = source.replace(original, '''        # Each scale uses only 168 prior complete, closed 24-hour returns.
        prior = returns.where(complete, np.nan).where(np.isfinite(returns)).shift(1)
        scale = prior.rolling(168, min_periods=168).std(ddof=0)
        scale = scale.where((scale > 0) & np.isfinite(scale))
        ranked = returns / scale
        valid = complete & np.isfinite(ranked).all(axis=1)
        winner = pd.Series(None, index=dates, dtype=object)
        winner.loc[valid] = ranked.loc[valid].abs().idxmax(axis=1)
        selected = winner.eq(metadata["pair"]) & valid
''')
        return source
    original = S.render(row, name)  # reuse the existing coordinate/literal contract
    crash = row["param_id"].startswith("BOCR")
    if crash:
        variant = configuration.get("crash_rebound_failure")
        if type(variant) is not dict:raise ValueError("research_crash_rebound_not_declared")
        source = CRASH_REBOUND_SHORT.format(cls="QFThin"+name, roi=row["minimal_roi"], stop=row["stoploss"],
            drop_bars=row["ema_fast"], rebound_bars=row["ema_slow"], **variant)
        ast.parse(source)
    else:
        source = original
        if direction == "SHORT" and S.family(row["param_id"]) == "trend":
            required = ('    can_short = False',
                '    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n',
                '    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n',
                '(dataframe["ema_fast"] > dataframe["ema_slow"])',
                '(dataframe["ema_fast"] < dataframe["ema_slow"])',
                '            "enter_long",', '            "exit_long",')
            if any(source.count(token) != 1 for token in required):
                raise ValueError("research_trend_template")
            source = source.replace("    can_short = False", "    can_short = True").replace(
                "long only, no shorting.", "short only.")
            for callback, signal, comparison in (("entry", "enter", ">"), ("exit", "exit", "<")):
                signature = f"    def populate_{callback}_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n"
                source = source.replace(signature, signature +
                    f'        dataframe["{signal}_long"] = 0\n        dataframe["{signal}_short"] = 0\n')
                source = source.replace(
                    f'(dataframe["ema_fast"] {comparison} dataframe["ema_slow"])',
                    f'(dataframe["ema_slow"] {comparison} dataframe["ema_fast"])')
                source = source.replace(f'            "{signal}_long",', f'            "{signal}_short",')
    if not crash and S.family(row["param_id"]) == "trend" and entry_mode == "FIRST_CROSS":
        left, right = ("ema_slow", "ema_fast") if direction == "SHORT" else ("ema_fast", "ema_slow")
        current = f'(dataframe["{left}"] > dataframe["{right}"])'
        previous = f'(dataframe["{left}"].shift(1) <= dataframe["{right}"].shift(1))'
        if source.count(current) != 1:raise ValueError("research_trend_entry_template")
        source = source.replace(current, current + " & " + previous)
    source, count = re.subn(r"(?m)^    startup_candle_count = \d+$",
        "    startup_candle_count = " + str(configuration["preheat_hours"]), source)
    if count != 1:raise ValueError("research_strategy_preheat")
    if not crash and configuration.get("omit_unused_breakout_atr") and S.family(row["param_id"]) == "breakout":
        dead = '        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)\n'
        nodes = list(ast.walk(ast.parse(source)))
        if (source.count(dead) != 1
                or sum(isinstance(n, ast.Constant) and n.value == "atr" for n in nodes) != 1
                or any(isinstance(n, ast.Attribute) and n.attr == "atr" for n in nodes)):
            raise ValueError("research_unused_indicator_has_consumer")
        source = source.replace(dead, "")
    return source


def _read_research_slot(root):
    path = _safe(root, NODE_RESEARCH_PATH)
    if not path.exists():return None, None
    if not path.is_file() or path.stat().st_size > 32768:raise ValueError("research_configuration_bound")
    raw = path.read_bytes()
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:raise ValueError("research_configuration_duplicate_field")
            result[key] = value
        return result
    return raw, json.loads(raw, object_pairs_hook=pairs)


def _sprint_interval(interval):
    if (type(interval) is not list or len(interval) != 2
            or any(type(value) is not str or not value.endswith("Z") for value in interval)):
        raise ValueError("research_sprint_sealed_interval")
    start, end = (datetime.fromisoformat(value[:-1] + "+00:00") for value in interval)
    if start >= end:
        raise ValueError("research_sprint_sealed_interval")
    return start, end


def _profile_queue(value):
    if not isinstance(value, dict) or value.get("schema") not in (
            "fixed_development_queue_v1", "fixed_development_queue_tail_v1"):
        return None
    entries = value.get("profiles")
    if (set(value) - {"sealed_interval_utc", "generated_space_continuations", "generated_archive_supply", "archive_seeds", "automatic_tail"} != {"schema", "profiles"}
            or not isinstance(entries, list) or not entries
            or type(value.get("generated_space_continuations", {})) is not dict):
        raise ValueError("research_queue_schema")
    if "sealed_interval_utc" in value:
        _sprint_interval(value["sealed_interval_utc"])
    pins = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"sha256", "value"}:
            raise ValueError("research_queue_entry")
        profile = research_configuration(entry["value"])
        pin = S.digest(S.canonical(profile) + b"\n")
        if (entry["sha256"] != pin or pin in pins or profile.get("schema_version") != 2
                or profile.get("training_clock") != "FIXED_CLOSED_UTC_WINDOW"):
            raise ValueError("research_queue_profile_changed_or_repeated")
        pins.add(pin)
    seeds = value.get("archive_seeds", {})
    if (type(seeds) is not dict or not set(seeds) <= pins
            or any(type(pin) is not str or not re.fullmatch(r"[a-f0-9]{64}", pin)
                   for pin in seeds.values())):
        raise ValueError("research_queue_archive_seeds")
    return entries


def research_queue(root):
    _, value = _read_research_slot(root)
    return _profile_queue(value)


def research_reserved_windows(root):
    """Return the development exclusions declared by the installed research profiles."""
    _, slot = _read_research_slot(root)
    profiles = _profile_queue(slot)
    windows = {}
    if profiles is None:
        current = node_research(root)
        profiles = [current] if current is not None else []
    elif slot is not None and "sealed_interval_utc" in slot:
        # The queue's seal is a reservation, independent of any frozen recipe.
        interval = slot["sealed_interval_utc"]
        windows["/".join(interval)] = _sprint_interval(interval)
    for pin in profiles:
        profile = pin["value"]
        for interval in profile["reserved_intervals"]:
            windows[interval] = tuple(datetime.strptime(value, "%Y%m%d").replace(tzinfo=timezone.utc)
                                      for value in interval.split("-"))
        sprint = profile.get("comparison_sprint", {})
        # A profile-specific frozen method need not declare the global data seal.
        if sprint.get("state") == "FROZEN_METHOD_NOT_RANKING" and "data" in sprint:
            data = sprint.get("data")
            interval = data.get("sealed_interval_utc") if isinstance(data, dict) else None
            bounds = _sprint_interval(interval)
            windows["/".join(interval)] = bounds
    return windows


def research_reserved_overlap(reserved, spans):
    for interval, (start, end) in reserved.items():
        if any(left < end and start < right for left, right in spans):
            return interval
    return None


def node_research(root, *, interval=None):
    raw, value = _read_research_slot(root)
    if raw is None:
        return None
    queue = _profile_queue(value)
    if queue is not None:
        if interval is not None and interval != queue[0]["value"]["training_interval"]:
            raise ValueError("research_queue_current_interval")
        return queue[0]
    value = research_configuration(value)
    if value.get("training_clock"):
        selected = value["training_interval"] if interval is None else interval
        a, b = value["training_interval"].split("-")
        if (type(selected) is not str or not re.fullmatch(r"\d{8}-\d{8}", selected)
                or selected.split("-")[0] != a or selected.split("-")[1] < b
                or value["training_clock"] == "FIXED_CLOSED_UTC_WINDOW" and selected != value["training_interval"]):
            raise ValueError("research_configuration_undeclared_window")
        if value["training_clock"] == "EXPANDING_CLOSED_UTC_DAY":
            end = datetime.strptime(selected.split("-")[1], "%Y%m%d")
            value = research_configuration(dict(value, training_interval=selected,
                reserved_intervals=[(end+timedelta(days=1)).strftime("%Y%m%d")+"-"+(end+timedelta(days=15)).strftime("%Y%m%d")]))
        raw = S.canonical(value)+b"\n"
    elif "training_intervals" in value:
        selected = value["training_interval"] if interval is None else interval
        if selected not in value["training_intervals"]:
            raise ValueError("research_configuration_undeclared_window")
        value = dict(value, training_interval=selected)
        raw = S.canonical(value)+b"\n"
    elif interval is not None and interval != value["training_interval"]:
        raise ValueError("research_configuration_undeclared_window")
    return {"sha256": S.digest(raw), "value": value}


def matches_node_research(root, reference):
    if type(reference) is not dict:return False
    queue = research_queue(root)
    if queue is not None:
        return reference in queue
    try:current = node_research(root, interval=reference["value"]["training_interval"])
    except (KeyError, ValueError):return False
    return current == reference


def queued_successor(queue, previous):
    index = queue.index(previous) + 1 if previous in queue else 0
    return queue[index] if index < len(queue) else None


def next_node_research(root, previous):
    # The committed input manifest is the cursor. A failed acquisition or a
    # restart will select the same entry until the original publisher commits.
    queue = research_queue(root)
    if queue is not None:
        return queued_successor(queue, previous)
    current = node_research(root)
    if current is None:return None
    if current["value"].get("training_clock") == "EXPANDING_CLOSED_UTC_DAY":
        start = current["value"]["training_interval"].split("-")[0]
        end = datetime.now(timezone.utc).strftime("%Y%m%d")
        return node_research(root, interval=start+"-"+end)
    if current["value"].get("training_clock") == "FIXED_CLOSED_UTC_WINDOW":
        return None if previous == current else current
    windows = current["value"].get("training_intervals")
    if windows is None:return current
    if matches_node_research(root, previous):
        index = windows.index(previous["value"]["training_interval"])+1
        return None if index == len(windows) else node_research(root, interval=windows[index])
    return node_research(root, interval=windows[0])


def freeze_node_research(root, configuration, *, reviewed_queue=None, incremental=False):
    queue = research_queue(root) if reviewed_queue is None else _profile_queue(reviewed_queue)
    if queue is not None:
        if configuration not in queue:
            raise ValueError("research_queue_changed_before_freeze")
        for entry in queue:
            path = _safe(root, "freeze/research_configs/" + entry["sha256"] + ".json")
            raw = S.canonical(entry["value"]) + b"\n"
            if incremental and entry != configuration:
                # Previously registered profiles must already be immutable; do
                # not fsync and recreate every old item on every new question.
                if not path.is_file() or path.is_symlink() or path.read_bytes() != raw:
                    raise ValueError("research_queue_prior_profile_changed")
            else:
                S.exclusive(path, raw)
        return "freeze/research_configs/" + configuration["sha256"] + ".json"
    current = node_research(root, interval=configuration["value"]["training_interval"])
    if current != configuration:raise ValueError("research_configuration_changed_before_freeze")
    path = _safe(root, NODE_RESEARCH_PATH)
    relative = "freeze/research_configs/" + configuration["sha256"] + ".json"
    if "training_intervals" in configuration["value"]:
        # All arms and their unchanged criteria are immutable before the first
        # download. Later selection depends only on catalogue exhaustion/order.
        for window in configuration["value"]["training_intervals"]:
            arm = node_research(root, interval=window)
            S.exclusive(_safe(root, "freeze/research_configs/"+arm["sha256"]+".json"),
                        S.canonical(arm["value"])+b"\n")
    else:S.exclusive(_safe(root, relative), S.canonical(configuration["value"])+b"\n"
        if configuration["value"].get("training_clock") else path.read_bytes())
    return relative


def frozen_research(root, manifest):
    ref = manifest.get("identity", {}).get("research_configuration")
    if ref is None:return None
    if type(ref) is not dict or set(ref) != {"sha256", "value"} or not H.HEX.fullmatch(str(ref.get("sha256", ""))):
        raise ValueError("research_configuration_reference")
    path = _safe(root, "freeze/research_configs/"+ref["sha256"]+".json")
    raw = path.read_bytes()
    if len(raw) > 32768 or S.digest(raw) != ref["sha256"] or json.loads(raw) != ref["value"]:
        raise ValueError("research_configuration_original_changed")
    return research_configuration(ref["value"])


def research_folds(configuration):
    start, end = [datetime.strptime(v, "%Y%m%d") for v in configuration["training_interval"].split("-")]
    count = configuration["criteria"]["walk_forward_folds"];days = (end-start).days
    edges = [start+timedelta(days=days*i//(count+1)) for i in range(1, count+2)]
    return [{"train_interval":start.strftime("%Y%m%d")+"-"+edges[i].strftime("%Y%m%d"),
             "validation_interval":edges[i].strftime("%Y%m%d")+"-"+edges[i+1].strftime("%Y%m%d"),
             "parameter_fit":"NONE_FROZEN_MECHANISM"} for i in range(count)]


def research_pair(context, pair, *, panel=False, panel_kind="futures"):
    result = deepcopy(context);configuration = result["research_configuration"]
    if pair not in configuration["pairs"]:raise ValueError("research_configuration_pair_not_declared")
    if configuration.get('research_expression_generic') is not None:
        # A generic expression consumes the entire frozen pool. Rebuild its
        # source and data from original receipts before retaining the pool.
        from producer import expression_input_research_v1 as Expression
        import input_versions as I
        source=configuration['research_expression_generic'];data=Path(result['config']['datadir']).resolve(strict=True)
        root=data.parents[2]
        if (pair!=configuration['pairs'][0] or data!=I.version_path(root,result['input_version'],native=True)
                or result['manifest']['identity'].get('analysis_publication_contract')!='MULTIPARENT_FUNDING_V1'):
            raise ValueError('research_expression_generic_context')
        original=I.resolve(root,{'input_version':result['input_version']})
        if any(result.get(k)!=original.get(k) for k in ('research_configuration','config','rules','manifest','data_sha256')):
            raise ValueError('research_expression_generic_context')
        packet=I.safe(root,'freeze/coarse-books/'+source['packet_sha256']+'/PACKET.json').read_bytes()
        proof=Expression.bind_original(root=root,coarse_state=I.safe(root,source['coarse_state']),
            experiment_id=source['experiment_id'],packet_bytes=packet,
            template_bytes=I.safe(root,source['template_path']).read_bytes(),input_version=result['input_version'],
            funding_index_path=I.safe(root,source['funding_index_path']))
        if proof['identity']['request_id']!=result['manifest']['identity']['expression_analysis_originals']['request_id']:
            raise ValueError('research_expression_generic_identity')
        result['expression_research_binding']=proof
        return result
    if configuration.get('research_expression_b') is True:
        # Deliberately unreachable from the current registered configuration
        # schema/catalogue.  This isolates the original B full-account mapping
        # while expression registration and runner integration remain closed.
        from producer import runtime_context_v1 as R, research_funding_clock as Funding
        from producer import expression_inputs_v1 as Inputs
        originals=result.get('expression_originals')
        if type(originals) is not dict or set(originals)!={'profile','packet','pit','source','config','funding_index'}:
            raise ValueError('research_expression_originals_required')
        binding=R._expression_isolated_binding(originals['profile'],originals['packet'],originals['pit'],
                                               originals['source'],originals['config'])
        packet=Inputs._json(originals['packet']);pool=packet['pool']
        index_bytes=originals['funding_index'];index_sha=packet.get('exact_funding_index_sha256')
        if type(index_bytes) is not bytes or S.digest(index_bytes)!=index_sha:
            raise ValueError('research_expression_b_funding_index_changed')
        index=Inputs._json(index_bytes)
        if type(index) is not dict or set(index)!=set(pool):
            raise ValueError('research_expression_b_funding_index_changed')
        pairs=[s[:-4]+'/USDT:USDT' for s in pool]
        cfg=result['config'];manifest=result['manifest'];data=result['data_sha256']
        expected={p.replace('/','_').replace(':','_')+'-1h-'+kind+'.json'
                  for p in pairs for kind in ('futures','mark','funding_rate')}
        if (len(pairs)!=30 or len(set(pairs))!=30 or configuration['pairs']!=pairs or pair!=pairs[0]
                or configuration.get('funding_time_contract')!='EXACT_MS_V1'
                or manifest.get('identity',{}).get('funding_time_contract')!='EXACT_MS_V1'
                or configuration.get('funding_archive_index_sha256')!=index_sha
                or manifest.get('identity',{}).get('funding_archive_index_sha256')!=index_sha
                or cfg.get('dry_run') is not True or cfg.get('dry_run_wallet')!=600
                or cfg.get('available_capital')!=600 or cfg.get('stake_amount')!=40
                or cfg.get('max_open_trades')!=12 or cfg.get('fee')!=.0035
                or cfg.get('exchange',{}).get('pair_whitelist')!=pairs or set(data)!=expected):
            raise ValueError('research_expression_b_context_invalid')
        pins=manifest.get('identity',{}).get('files')
        if type(pins) is not dict or set(pins)!=expected:
            raise ValueError('research_expression_b_manifest_files')
        root=Path(cfg['datadir']).resolve(strict=True)
        for name in expected:
            entry=pins.get(name);path=root/'futures'/name
            if (type(entry) is not dict or entry.get('sha256')!=data[name]
                    or path.is_symlink() or not path.is_file() or path.resolve()!=path
                    or S.file_hash(path)!=data[name]):
                raise ValueError('research_expression_b_input_file_changed')
            if name.endswith(('-futures.json','-mark.json')):
                pin=packet.get('path_members',{}).get(name,{})
                if data[name]!=pin.get('sha256'):
                    raise ValueError('research_expression_b_market_changed')
        funding=Funding.make_binding(Path(cfg['datadir']),manifest,pairs)
        for symbol,selected_pair in zip(pool,pairs):
            original_pages=index[symbol];selected=funding['pairs'][selected_pair]
            if type(original_pages) is not list or not original_pages:
                raise ValueError('research_expression_b_funding_source_changed')
            if 'archive_parent' in selected:
                parent=selected['archive_parent']
                if parent.get('index',{}).get('sha256')!=index_sha:
                    raise ValueError('research_expression_b_funding_source_changed')
            elif ([(p.get('sha256'),p.get('bytes')) for p in selected['pages']]
                    != [(p.get('sha256'),p.get('bytes')) for p in original_pages]):
                raise ValueError('research_expression_b_funding_source_changed')
        result['expression_research_binding']=binding
        return result
    if "execution_pairs" in configuration:
        selected = configuration["execution_pairs"];legacy = configuration["coordinates"][0][1]
        if pair != selected[0]:raise ValueError("research_joint_anchor")
        prefixes = tuple(p.replace("/", "_").replace(":", "_")+"-1h-" for p in selected)
        kind = "funding_rate" if legacy.startswith("CSMF") else "futures" if legacy.startswith("CSM") else None
        result["config"]["exchange"]["pair_whitelist"] = list(selected)
        result["config"].update(dry_run_wallet=500,available_capital=500,stake_amount=20,max_open_trades=-1)
        result["data_sha256"] = {name:pin for name,pin in context["data_sha256"].items()
            if name.startswith(prefixes) or kind is not None and name.endswith("-1h-"+kind+".json")}
        expected = 3*len(selected) if kind is None else 2*len(selected)+len(configuration["pairs"])
        if len(result["data_sha256"]) != expected:raise ValueError("research_joint_data")
        return result
    result["config"]["exchange"]["pair_whitelist"] = [pair]
    prefix = pair.replace("/", "_").replace(":", "_")+"-1h-"
    if panel_kind not in ("futures", "funding_rate", "leader_following", "leader_fade"):raise ValueError("research_panel_kind")
    if panel_kind in ("leader_following", "leader_fade"):panel_kind = "futures"
    result["data_sha256"] = {name:pin for name,pin in context["data_sha256"].items()
        if name.startswith(prefix) or panel and name.endswith("-1h-"+panel_kind+".json")}
    expected = len(configuration["pairs"])+2 if panel else 3
    if len(result["data_sha256"]) != expected:raise ValueError("research_configuration_pair_data")
    return result


def research_context(root, context):
    import input_versions as I
    configuration = frozen_research(root, context["manifest"])
    if configuration is None:raise ValueError("research_configuration_required")
    cfg, rules, identity = context["config"], context["rules"], context["manifest"]["identity"]
    generic=configuration.get('research_expression_generic')
    account=identity.get('expression_analysis_originals',{}).get('account') if generic is not None else None
    if generic is not None and (type(account)is not dict or any(cfg.get(k)!=account.get(k)
            for k in ('dry_run_wallet','available_capital','stake_amount','max_open_trades'))):
        raise ValueError('research_expression_account_changed')
    expected = {pair.replace("/", "_").replace(":", "_")+"-1h-"+kind+".json"
                for pair in configuration["pairs"] for kind in I.KINDS}
    if (identity["timerange"] != configuration["training_interval"]
            or set(context["data_sha256"]) != expected or set(identity.get("download_raw", {})) != expected
            or cfg.get("dry_run") is not True or cfg.get("trading_mode") != "futures"
            or cfg.get("margin_mode") != "isolated" or cfg.get("max_open_trades") != (account['max_open_trades'] if generic is not None else 12 if configuration.get('research_expression_b') is True else 1)
            or cfg.get("timeframe") != "1h" or cfg.get("fee") != configuration["fee_per_side"]
            or cfg.get("exchange", {}).get("pair_whitelist") != configuration["pairs"]
            or rules["ranges"]["out_of_sample_reserved"] != (
                configuration["reserved_intervals"][0] if configuration["schema_version"] == 2 else H.OLD_OOS)
            or rules["ranges"]["in_sample"] != configuration["training_interval"]
            or not I.native_plan(context["manifest"])
            or rules["engine"]["version_expected"] != identity["native_profile"]["engine"]):
        raise ValueError("research_configuration_input_binding")
    I.validate_data_batch(Path(cfg["datadir"])/"futures", context["manifest"])
    return dict(context, research_configuration=configuration)


def generic_expression_native_source(proof):
    """Bind an original rendered strategy to the existing node class contract."""
    source=proof['source'];source_hash=proof['identity']['strategy_sha256']
    if S.digest(source.encode())!=source_hash:raise ValueError('research_expression_generic_source')
    tree=ast.parse(source)
    classes=[n.name for n in tree.body if isinstance(n,ast.ClassDef) and n.name.startswith('QFResearch')]
    if len(classes)!=1:raise ValueError('research_expression_generic_source')
    param='NR'+S.digest({'source_sha256':source_hash,'request_id':proof['identity']['request_id']})[:16]
    wrapped=source+'\nclass QFThin'+param+'('+classes[0]+'):\n    pass\n'
    ast.parse(wrapped)
    return {'param_id':param,'source':wrapped,'source_sha256':S.digest(wrapped.encode()),
            'original_source_sha256':source_hash}


def research_catalogue(root, context):
    configuration = context["research_configuration"];members=[]
    if configuration.get('research_expression_generic') is not None:
        paired=research_pair(context,configuration['pairs'][0]);proof=paired['expression_research_binding']
        wrapped=generic_expression_native_source(proof);label=wrapped['param_id']
        member=dict(coordinate=[],row={'param_id':label},legacy_param_id=label,family='expression',
            pair=configuration['pairs'][0],mechanism_semantic_sha256='UNKNOWN',
            mechanism_source_sha256=wrapped['source_sha256'],original_source_sha256=wrapped['original_source_sha256'],
            research_expression_generic=True,
            eligible=True,reason='ORIGINAL_EXPRESSION_RESEARCH_ONLY_NOT_ADMITTED',missing_hours=0)
        member['member_id']=S.digest(member);members.append(member)
        identity=dict(version=NODE_RESEARCH_VERSION,research_configuration=context['manifest']['identity']['research_configuration'],
            members=members,input_version=context['input_version'],order='ORIGINAL_EXPRESSION_ONLY',
            global_total_trials='UNKNOWN_NOT_RESET',first_discovery_countable=False)
        return {'catalogue_id':S.digest(identity),'identity':identity}
    if configuration.get('research_expression_b') is True:
        from producer import expression_b_structural_v1 as Structural
        originals=context.get('expression_originals')
        if type(originals) is not dict or type(originals.get('source')) is not bytes:
            raise ValueError('research_expression_b_originals_required')
        is_f8=configuration.get('research_expression_variant')=='F8_DECISION_ONLY_V1'
        selected=Structural.fixed_f8(originals['source']) if is_f8 else originals['source']
        structural=Structural.structure(selected) if is_f8 else Structural.fixed_b(selected)
        label='QFExpressionPanelF8' if is_f8 else 'QFExpressionPanel'
        member={'coordinate':[], 'row':{'param_id':label}, 'legacy_param_id':label,
                'family':'expression', 'pair':configuration['pairs'][0],
                'mechanism_semantic_sha256':'UNKNOWN','mechanism_source_sha256':Structural.F8_SOURCE_SHA256 if is_f8 else EXPRESSION_B_SOURCE_SHA256,'research_expression':True,
                'mechanism_structural_sha256':structural['sha256'],'mechanism_structural_scheme':structural['scheme'],
                'mechanism_structural_python':structural['python_ast_version'],
                'eligible':True,'reason':'FIXED_F8_RESEARCH_ONLY_NOT_ADMITTED' if is_f8 else 'FIXED_B_RESEARCH_ONLY_NOT_ADMITTED','missing_hours':0}
        member['member_id']=S.digest(member);members.append(member)
        identity=dict(version=NODE_RESEARCH_VERSION,research_configuration=context['manifest']['identity']['research_configuration'],
            members=members,input_version=context['input_version'],order='FROZEN_FIXED_F8_ONLY' if is_f8 else 'FROZEN_FIXED_B_ONLY',
            global_total_trials='UNKNOWN_NOT_RESET',first_discovery_countable=False)
        return {'catalogue_id':S.digest(identity),'identity':identity}
    for family in configuration.get("family_priority", ("trend", "mean_reversion", "breakout")):
        for coordinate in sorted(v for v in configuration["coordinates"] if v[0] == family):
            _, legacy, fast, slow, roi, stop = coordinate
            row = dict(param_id=legacy, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss=stop)
            source = research_strategy(row, "FrozenIdentity", configuration)
            # This identity depends on the mechanism, not the target pair.
            identity_source = (research_strategy(row, "FrozenIdentity",
                dict(configuration, omit_unused_breakout_atr=False))
                if configuration.get("omit_unused_breakout_atr") else source)
            mechanism_sha = H.mechanism_semantic_hash(identity_source)
            for pair in (configuration["execution_pairs"][:1] if "execution_pairs" in configuration else configuration["pairs"]):
                member = dict(coordinate=coordinate, row=row, legacy_param_id=legacy, family=family, pair=pair,
                    mechanism_semantic_sha256=mechanism_sha, eligible=True,
                    reason="PREREGISTERED_TRAINING_WITH_FULL_PREHEAT", missing_hours=0)
                joint = configuration.get("execution_pairs")
                if joint:member["execution_pairs"] = list(joint)
                if legacy.startswith("CSM") and not joint:member["research_panel"] = True
                if legacy.startswith("CSMF") and not joint:member["research_panel_kind"] = "funding_rate"
                if legacy.startswith("CSML"):
                    if not joint:member["research_panel_kind"] = ("leader_fade"
                        if configuration["leader_following"].get("direction", "follow")=="fade" else "leader_following")
                    if LEADER_PAIRS[legacy] in (joint or [pair]):
                        member.update(eligible=False, reason="LEADER_IS_NOT_A_FOLLOWER")
                if coordinate in configuration.get("feedback_only_coordinates", []):
                    member["feedback_only"] = True
                member["member_id"] = S.digest(member);members.append(member)
    identity = dict(version=NODE_RESEARCH_VERSION, research_configuration=context["manifest"]["identity"]["research_configuration"],
        members=members, input_version=context["input_version"], order="FROZEN_FAMILY_COORDINATE_PAIR",
        global_total_trials="UNKNOWN_NOT_RESET", first_discovery_countable=False)
    result = {"catalogue_id":S.digest(identity), "identity":identity}
    if len(S.canonical(result)) > S.MAX_STATE:raise ValueError("research_catalogue_bound")
    return result


def research_result_fields(record, job):
    """Sample adequacy and useful execution are separate from qualification."""
    if job.get("research_pair") is None:return {}
    minimum = job["research_criteria"]["minimum_trades"]
    metrics = [row.get("metrics") for row in record.get("runs", [])]
    main = metrics[0] if metrics else None
    complete = record.get("research_status") == "LOCAL_UNSIGNED_COMPLETE"
    expected = 2 + len(job["research_folds"])
    enough = len(metrics) == expected and all(type(m) is dict and type(m.get("trades")) is int
        and m["trades"] >= minimum for m in metrics)
    below = any(type(m) is dict and m.get("trades", 0) < minimum for m in metrics)
    economic = "INSUFFICIENT" if below else "NOT_FORMALLY_EVALUATED" if enough else "UNKNOWN"
    profits = complete and enough and metrics[1]["Absolute profit"] > 0 and all(m["Absolute profit"] > 0 for m in metrics[2:])
    funding = {name:pin for name,pin in job["data_sha256"].items() if name.endswith("-funding_rate.json")}
    fields = dict(research_config_sha256=job["research_config_sha256"], research_question_sha256=job["research_question_sha256"], pair=job["research_pair"],
        research_criteria=job["research_criteria"], research_folds=job["research_folds"],
        economic_evidence=economic, main_trade_count=None if main is None else main["trades"],
        counts_as_effective_research=bool(complete and enough), counts_as_trial=True,
        economic_candidate_criteria_passed=bool(profits), funding_raw_sha256=funding,
        formal_qualification="NOT_EVALUATED")
    if "research_decision" in job:fields["research_decision"] = job["research_decision"]
    if "execution_pairs" in job:
        fields.update(execution_pairs=job["execution_pairs"],research_scope="JOINT_EXECUTION_DEVELOPMENT",
            execution_account={"dry_run_wallet":500,"available_capital":500,"stake_amount":20,"max_open_trades":-1})
    if job.get("research_panel"):
        fields.update(research_scope="SINGLE_TARGET_CROSS_SECTION_SHADOW",
            research_method=("LEADER_FADE" if job.get("research_panel_kind")=="leader_fade"
                             else "LEADER_FOLLOWING" if job.get("research_panel_kind")=="leader_following"
                             else "CROSS_SECTIONAL_FUNDING" if job.get("research_panel_kind")=="funding_rate"
                             else "CROSS_SECTIONAL_MOMENTUM"),
            research_panel_pairs=job["research_panel_pairs"])
    if job.get("research_funding_contract") == "RAW_MS_FUNDING_EXIT_ENTRY_V1":
        stages = list(record.get("runs", [])) + [record.get(tag, {}) for tag in ("lookahead", "recursive")]
        pins = [stage.get("research_funding_clock_sha256") for stage in stages]
        applied = complete and len(stages) == expected + 2 and all(
            type(pin) is str and H.HEX.fullmatch(pin) for pin in pins) and len(set(pins)) == 1
        fields.update(funding_evidence="UNKNOWN", research_funding_contract=job["research_funding_contract"],
            research_funding_execution="SIMULATED_RAW_SETTLEMENT_MODEL" if applied else "RAW_SETTLEMENT_REPLAY_REQUIRED")
        if not applied:
            fields.update(economic_evidence="UNKNOWN", economic_candidate_criteria_passed=False,
                          counts_as_effective_research=False)
    return fields


def research_followup(root, state, parent_id):
    """Durable attribution, never a promotion, reward tuner or new dispatcher."""
    if parent_id is None:
        return {"parent_plan_id":None, "reason":"INITIAL_PREDECLARED_DEVELOPMENT",
                "selection":"NEXT_UNTRIED_FROZEN_MECHANISM", "formal_qualification":"NOT_EVALUATED"}
    parents = [j for j in state["supply"]["jobs"] if j.get("local_plan_id") == parent_id]
    event = S.isolation_event(state, parents[0]) if len(parents) == 1 else None
    if event is not None:
        # Bound to the recorded isolation, not to the job's current status: a
        # late result for the same attempt is appended to the ledger and does
        # not reopen a successor already chosen on this attribution.
        return dict(parent_plan_id=parent_id, parent_item=event["item"], parent_attempt_id=event["attempt_id"],
            parent_pid=event["pid"], parent_born=event["born"], parent_isolated_at=event["at"],
            parent_result_sha256=None, selection="NEXT_UNTRIED_FROZEN_MECHANISM", formal_qualification="NOT_EVALUATED",
            old_feedback_ack_unchanged=True, reason="ISOLATED_UNKNOWN_EXIT_NO_ECONOMIC_INFERENCE")
    if len(parents) != 1 or parents[0]["status"] not in {"LOCAL_RESULT_READY", "FAILED", "PACKAGED"}:
        raise ValueError("research_parent_unsettled")
    job = parents[0];pin = job.get("result_sha256")
    value = dict(parent_plan_id=parent_id, parent_item=job["item"], parent_attempt_id=job["attempt_id"],
        parent_result_sha256=pin, selection="NEXT_UNTRIED_FROZEN_MECHANISM",
        formal_qualification="NOT_EVALUATED", old_feedback_ack_unchanged=True)
    if pin is None:
        if job["status"] != "FAILED":raise ValueError("research_parent_result_missing")
        return dict(value, reason="KNOWN_EXECUTION_FAILURE_NO_ECONOMIC_INFERENCE")
    path = _safe(root, "items/"+job["item"]+"/result.json")
    if S.file_hash(path) != pin:raise ValueError("research_parent_result_changed")
    record = S.load(path)
    if any(record.get(k) != job[k] for k in ("item", "attempt_id", "candidate_hash")):
        raise ValueError("research_parent_identity")
    metrics = [r.get("metrics") for r in record.get("runs", [])]
    main = metrics[0] if metrics else None
    double = metrics[1] if len(metrics)>1 else None
    if record.get("research_status") != "LOCAL_UNSIGNED_COMPLETE" or type(main) is not dict:
        return dict(value, reason="EXECUTION_FAILURE_NO_ECONOMIC_INFERENCE")
    n, net = main.get("trades"), main.get("Absolute profit")
    doubled = None if type(double) is not dict else double.get("Absolute profit")
    if (type(n) is not int or n < 0 or type(net) not in (int,float) or not math.isfinite(net)
            or doubled is not None and (type(doubled) not in (int,float) or not math.isfinite(doubled))):
        raise ValueError("research_parent_metrics")
    if (job.get("research_funding_contract") == "RAW_MS_FUNDING_EXIT_ENTRY_V1"
            and research_result_fields(record, job).get("research_funding_execution") != "SIMULATED_RAW_SETTLEMENT_MODEL"):
        # A real SDK baseline may complete and unblock the next frozen arm,
        # but its projected funding cannot establish an economic loss or gain.
        return dict(value, reason="RAW_SETTLEMENT_REPLAY_REQUIRED", sdk_baseline_only=True,
                    denominator_retained=True, family_elimination=False)
    minimum = job.get("research_criteria", {}).get("minimum_trades", 30)
    reason = ("INSUFFICIENT_SAMPLE" if n < minimum else "NET_LOSS" if net <= 0 else
              "COST_SENSITIVE_LOSS" if doubled is not None and doubled <= 0 else "UNQUALIFIED_DEVELOPMENT_RESULT")
    family = S.family(job["param_id"])
    # Native aliases encode a plan digest; their original family is in the
    # immutable plan member, rather than inferred from the alias spelling.
    plan = S.load(_safe(root, "freeze/native_plans/"+parent_id+".json"))
    if plan.get("catalogue_ref"):
        catalogue = S.load(_safe(root, plan["catalogue_ref"]["path"]))
        member = next((m for m in catalogue["identity"]["members"] if m["member_id"] == plan["member_id"]), None)
        if member is None:raise ValueError("research_parent_member_missing")
        family = member["family"]
    return dict(value, reason=reason, parent_family=family, main_trades=n, main_net=net,
        doubled_cost_net=doubled, denominator_retained=True, family_elimination=False)


def research_order(members, decision, configuration):
    families = list(configuration.get("family_priority", ("trend", "mean_reversion", "breakout")))
    parent = decision.get("parent_family")
    if parent in families:
        index = (families.index(parent)+1) % len(families)
        families = families[index:]+families[:index]
    return [m for family in families for m in members if m["family"] == family]


def validate_research_followup(root, state, decision):
    if type(decision) is not dict or research_followup(root, state, decision.get("parent_plan_id")) != decision:
        raise ValueError("research_frozen_decision_changed")
# This finite search rule is frozen independently of results. It neither reads
# OOS metrics nor extends a range in response to profitability. No grid tuning.
RULE = {
    "version": VERSION, "plan_size": PLAN_SIZE, "timeframe": "1h",
    "range": H.IS_RANGE, "old_oos_excluded": H.OLD_OOS,
    "selection": "THREE_FAMILY_ROUND_ROBIN_FIXED_COORDINATE_ORDER",
    "trend": {"fast": [5, 8, 12, 16, 20, 24, 32], "slow": [24, 36, 48, 72, 96]},
    "mean_reversion": {"fast": [20, 25, 30, 35, 40], "slow": [50, 55, 60, 65, 70]},
    "breakout": {"fast": [12, 20, 32, 48, 72, 96], "slow": [6, 10, 16, 24, 36]},
    "economics": "ORIGINAL_COSTS; DEVELOPMENT_ONLY; NO_NEW_HOLDOUT; NO_FORMAL_PROMOTION",
    "execution": {"single_job": True, "max_items_per_batch": 3, "max_candidates": PLAN_SIZE,
                  "stages_per_candidate": 4, "stage_wall_seconds": 300,
                  "cpu_target_percent": 70, "minimum_memory_headroom_percent": 25},
}
KNOWN_STATUS = {"HISTORY_RETEST", "LOCAL_RESULT_READY", "RESERVED", "STARTING", "RESEARCHING", "RESULT_READY", "PACKAGED", "PACK_ERROR",
                "FAILED", "RECONCILE_REQUIRED", "WAIT_HISTORY_BINDING", "WAIT_HISTORY_BUDGET", "WAIT_ANALYSIS_EVIDENCE"}
TERMINAL = {"HISTORY_RETEST", "PACKAGED", "LOCAL_RESULT_READY", "FAILED", "WAIT_ANALYSIS_EVIDENCE"}


def _safe(root, relative):
    root = Path(root).resolve()
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise ValueError("continuing_path")
    current = path
    while current != root:
        if current.is_symlink():
            raise ValueError("continuing_symlink")
        current = current.parent
    return path


def _wait(state, reason):
    state["continuing_wait"] = {"reason": reason, "owner": "producer.loop",
        "checked_at": S.now(), "next_check_seconds": 30,
        "release_condition": "Original loop reconciles the named dependency or verified frozen inputs become usable"}


def _authorized(root, state):
    """Reuse the received R41 provenance; absence keeps old callers unchanged.

    The old study's budget/TTL is not a fresh resource allocation. The original
    loop still applies current resource guards; this adds no remote authority.
    """
    active = state.get("historical_research", {})
    version = active.get("version", "")
    if type(version) is not str or not H.HEX.fullmatch(version):
        return False
    path = _safe(root, "freeze/history/" + version + ".json")
    if not path.exists():
        return False
    if S.file_hash(path) != active.get("manifest_sha256"):
        raise ValueError("continuing_owner_provenance_changed")
    manifest = S.load(path)
    if manifest.get("version") != version or S.digest(manifest["identity"]) != version:
        raise ValueError("continuing_owner_provenance_identity")
    return manifest["identity"].get("request", {}).get("authority") == {
        "kind": "R41_CONTINUING_OWNER", "source_sha256": OWNER_SOURCE_SHA256}


def _basis(root):
    _, rules, sources = S.catalogue(root)
    config = _safe(root, "config/qfthin_bt.json")
    cfg = S.load(config)
    if (cfg.get("timeframe") != "1h" or cfg.get("trading_mode") != "futures"
            or cfg.get("exchange", {}).get("pair_whitelist") != [H.PAIRS[0]]
            or rules.get("engine", {}).get("version_expected") != "2026.9"
            or rules.get("ranges", {}).get("in_sample") != H.IS_RANGE
            or rules.get("ranges", {}).get("out_of_sample_reserved") != H.OLD_OOS):
        raise ValueError("continuing_original_scope")
    # Same actual configuration/data/evaluator as I.resolve's default branch.
    # Do not make a shadow config whose binding the existing runner cannot read.
    data = S.data_identity(root, rules)
    if set(data) != set(S.DATA_NAMES) or any(not H.HEX.fullmatch(v) for v in data.values()):
        raise ValueError("continuing_actual_data_pin")
    basis = {"pair": H.PAIRS[0], "timeframe": "1h", "timerange": H.IS_RANGE,
             "data_sha256": data, "config_sha256": S.file_hash(config),
             "evaluation_sha256": S.digest(rules), "costs_sha256": S.digest(rules["costs"]),
             "engine_version": "2026.9", "catalogue_sources": sources}
    return rules, sources, basis


def _source_key(root, param, expected=None):
    if type(param) is not str or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
        raise ValueError("continuing_prior_identity")
    source = _safe(root, "strategies/qfthin_" + param.lower() + ".py")
    if not source.is_file() or source.stat().st_size <= 0:
        raise ValueError("continuing_prior_source_missing_or_bound")
    if expected is not None and S.file_hash(source) != expected:
        raise ValueError("continuing_prior_source_changed")
    semantic = H.mechanism_semantic_hash(source.read_text(encoding="utf-8"))
    return semantic


def _legacy_alias_seen(root, aliases, jobs, contexts):
    """Classify each original row; one paired alias never erases old BTC rows.

    Old unversioned rows with an independently identified old item retain the
    original BTC-default contract. A row that could be a new paired item but
    lacks its ref is unresolved, not permission to guess BTC or forget it.
    """
    if not aliases:
        return set()
    seen, covered = set(), set()
    by_item = {}
    for job in jobs:
        by_item.setdefault(job.get("item"), []).append(job)
    def consume(row, item=None):
        if type(row) is not dict or row.get("param_id") not in aliases:
            return
        param = row["param_id"]
        if item is None:
            item = row.get("item")
        if (type(item) is not str or not item.isdigit()
                or row.get("item", item) != item):
            raise ValueError("continuing_legacy_pair_item_unknown")
        bound = row.get("input_binding", {})
        if type(bound) is not dict:
            raise ValueError("continuing_legacy_pair_binding_unknown")
        ref = {}
        for name in ("pair", "pair_context_id", "pair_context_manifest_sha256", "input_version", "historical_version"):
            if name in row and name in bound and row[name] != bound[name]:
                raise ValueError("continuing_legacy_pair_reference_conflict")
            if name in row or name in bound:
                ref[name] = row.get(name, bound.get(name))
        versioned = (any(k in ref for k in ("pair_context_id", "pair_context_manifest_sha256"))
                     or any(ref.get(k) for k in ("input_version", "historical_version")))
        known_paired = [j for j in by_item.get(item, [])
                        if "pair_context_id" in j or "pair_context_manifest_sha256" in j]
        if known_paired and not versioned:
            raise ValueError("continuing_legacy_pair_reference_missing")
        pair = H.PAIRS[0]
        if versioned:
            import input_versions as I
            request = dict(ref, stage=row.get("stage"), timerange=row.get("timerange"),
                           candidate_hash=row.get("candidate_hash"))
            identity = tuple(request.get(k) for k in ("pair", "pair_context_id", "pair_context_manifest_sha256",
                "input_version", "historical_version", "stage", "timerange", "candidate_hash"))
            if identity not in contexts:
                contexts[identity] = I.resolve(root, request)
            context = contexts[identity]
            pairs = context["config"].get("exchange", {}).get("pair_whitelist")
            if type(pairs) is not list or len(pairs) != 1 or pairs[0] not in H.PAIRS:
                raise ValueError("continuing_legacy_pair_context_unknown")
            pair = pairs[0]
            if ref.get("pair", pair) != pair:
                raise ValueError("continuing_legacy_pair_reference_conflict")
            current = {"data_sha256": context["data_sha256"],
                       "config_sha256": S.file_hash(context["config_path"]),
                       "evaluation_sha256": S.digest(context["rules"])}
            if any(k in bound and bound[k] != value for k, value in current.items()):
                raise ValueError("continuing_legacy_pair_context_binding")
            if any(any(j.get(k) != ref.get(k) for k in ("pair", "pair_context_id", "pair_context_manifest_sha256"))
                   for j in known_paired):
                raise ValueError("continuing_legacy_pair_reference_conflict")
        elif ref.get("pair") not in (None, H.PAIRS[0]) or row.get("stage") not in {"IS", "OOS"}:
            raise ValueError("continuing_legacy_pair_unresolved")
        semantic = _source_key(root, param, bound.get("strategy_sha256", row.get("strategy_sha256")))
        seen.add(H.candidate_identity_key(pair, semantic))
        covered.add((param, row.get("stage"), row.get("timerange")))
    for path in sorted(_safe(root, "items").glob("*/result.json")):
        consume(S.load(_safe(root, str(path.relative_to(root)))), path.parent.name)
    ledger = _safe(root, "records/qfthin_research.jsonl")
    if ledger.exists():
        with ledger.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("classification") == "RESEARCH_ITEM":
                    consume(row)
    expected = {row for row in S.legacy_attempts(root) if row[0] in aliases}
    if covered != expected:
        raise ValueError("continuing_legacy_pair_source_coverage_unknown")
    return seen


def _seen(root, jobs):
    seen = set()
    by_param = {}
    paired_params, contexts = set(), {}
    for job in jobs:
        param = job["param_id"]
        expected = job.get("strategy_sha256")
        semantic = _source_key(root, param, expected)
        pair, index = H.PAIRS[0], param
        if "pair_context_id" in job or "pair_context_manifest_sha256" in job:
            import input_versions as I
            identity = (job.get("pair_context_id"), job.get("pair_context_manifest_sha256"), job.get("pair"),
                        job.get("stage"), job.get("timerange"))
            if identity not in contexts:
                contexts[identity] = I.resolve(root, job)
            context = contexts[identity]
            if (job.get("data_sha256") != context["data_sha256"]
                    or job.get("config_sha256") != S.file_hash(context["config_path"])
                    or job.get("evaluation_sha256") != S.digest(context["rules"])):
                raise ValueError("continuing_prior_pair_context_binding")
            pair, index = context["pair"], (param, context["pair"])
            paired_params.add(param)
        key = H.candidate_identity_key(pair, semantic)
        if index != param and job.get("candidate_identity_key") not in (None, key):
            raise ValueError("continuing_prior_pair_identity_conflict")
        if index in by_param and by_param[index] != key:
            raise ValueError("continuing_prior_identity_conflict")
        by_param[index] = key
        seen.add(key)
        # An arbitrary lineage string never substitutes for the actual source.
        supplied = job.get("mechanism_semantic_sha256")
        if supplied is not None and supplied != semantic:
            raise ValueError("continuing_prior_semantic_binding")
    for param, _, _ in S.legacy_attempts(root):
        if param not in by_param and param not in paired_params:
            seen.add(H.candidate_identity_key(H.PAIRS[0], _source_key(root, param)))
    seen.update(_legacy_alias_seen(root, paired_params, jobs, contexts))
    return seen


def _grid(seen):
    families = {}
    for family in H.FAMILIES:
        rows = []
        for fast in RULE[family]["fast"]:
            for slow in RULE[family]["slow"]:
                if (fast <= slow if family == "breakout" else fast >= slow):
                    continue
                row = H.frozen_row(family)
                row.update(ema_fast=fast, ema_slow=slow)
                source = S.render(row, "FrozenContinuingIdentity")
                semantic = H.mechanism_semantic_hash(source)
                key = H.candidate_identity_key(H.PAIRS[0], semantic)
                if key not in seen:
                    rows.append({"row": row, "family": family, "mechanism_semantic_key": key,
                                 "mechanism_semantic_sha256": semantic})
        families[family] = rows
    selected = []
    while len(selected) < PLAN_SIZE:
        added = False
        for family in H.FAMILIES:
            if families[family]:
                candidate = families[family].pop(0)
                if candidate["mechanism_semantic_key"] not in seen:
                    selected.append(candidate)
                    seen.add(candidate["mechanism_semantic_key"])
                    added = True
                    if len(selected) == PLAN_SIZE:
                        break
        if not added:
            break
    return selected


def _load_plan(root, pointer):
    plan_id = pointer.get("plan_id", "")
    if type(plan_id) is not str or not H.HEX.fullmatch(plan_id):
        raise ValueError("continuing_plan_id")
    path = _safe(root, "freeze/continuing/" + plan_id + ".json")
    if S.file_hash(path) != pointer.get("manifest_sha256"):
        raise ValueError("continuing_manifest_pin")
    plan = S.load(path)
    if plan.get("plan_id") != plan_id or S.digest(plan["identity"]) != plan_id:
        raise ValueError("continuing_manifest_identity")
    return plan, path


def _specs(plan, seen):
    result = []
    for c in plan["identity"]["candidates"]:
        key, row, family = c["mechanism_semantic_key"], c["row"], c["family"]
        if key in seen:
            continue
        param = "R41C" + {"trend": "T", "mean_reversion": "M", "breakout": "B"}[family] + key[:16]
        result.append({"legacy_param_id": param, "family": family,
            "coordinate": [family, str(row["ema_fast"]), str(row["ema_slow"]),
                           str(row["minimal_roi"]), str(row["stoploss"])],
            "timerange": H.IS_RANGE, "stage": "IS", "row": deepcopy(row),
            "continuing_plan_id": plan["plan_id"], "research_purpose": "DEVELOPMENT_ONLY",
            "mechanism_semantic_sha256": c["mechanism_semantic_sha256"]})
    return result


def options(root, state):
    """Return catalogue-shaped specs under the caller's existing core lock.

    The original replenish caller must carry LINEAGE_FIELDS into its immutable
    candidate/job and persist this state in that same batch-intent transaction.
    In particular, continuing_plan_id must exclude these development IS jobs
    from the legacy KEEP -> old OOS successor rule. No OOS result is read here.
    """
    root = Path(root).resolve()
    if not _authorized(root, state):
        return [], {}, {}
    rules, sources, basis = _basis(root)
    jobs = state.get("supply", {}).get("jobs", [])
    if type(jobs) is not list or any(type(j) is not dict or j.get("status") not in KNOWN_STATUS for j in jobs):
        raise ValueError("continuing_job_state_unknown")
    if state.get("supply", {}).get("pending_batch"):
        _wait(state, "CONTINUING_PRIOR_BATCH_INTENT")
        return [], rules, sources
    if any(j.get("history_stage_reservation") or j["status"] in
           {"STARTING", "RESEARCHING", "RECONCILE_REQUIRED"} for j in jobs):
        _wait(state, "CONTINUING_PRIOR_EXECUTION_OR_RESERVATION")
        return [], rules, sources
    seen = _seen(root, jobs)
    pointer = state.get("continuing_research")
    previous, previous_path, closed = None, None, 0
    if pointer:
        previous, previous_path = _load_plan(root, pointer)
        if previous["identity"]["basis"] != basis or previous["identity"]["rule_sha256"] != S.digest(RULE):
            raise ValueError("continuing_frozen_basis_changed")
        remaining = _specs(previous, seen)
        if remaining:
            state.pop("continuing_wait", None)
            return remaining, rules, dict(sources, continuing_plan_manifest=S.file_hash(previous_path))
        attempts = [j for j in jobs if j.get("continuing_plan_id") == previous["plan_id"]]
        expected = {c["mechanism_semantic_key"] for c in previous["identity"]["candidates"]}
        terminal = {H.candidate_identity_key(H.PAIRS[0], j.get("mechanism_semantic_sha256", ""))
                    for j in attempts if j["status"] in TERMINAL}
        if not expected <= terminal:
            _wait(state, "CONTINUING_CURRENT_PLAN_NOT_TERMINAL")
            return [], rules, sources
        closed = pointer.get("closed_plan_count", 0) + (pointer.get("state") != "EXHAUSTED")
    selected = _grid(set(seen))
    if not selected:
        if pointer:
            pointer.update(state="EXHAUSTED", closed_plan_count=closed,
                           closure="ALL_PLAN_ATTEMPTS_TERMINAL; FINITE_DECLARED_GRID_EXHAUSTED")
        _wait(state, "CONTINUING_DECLARED_GRID_EXHAUSTED")
        return [], rules, sources
    parent = previous["plan_id"] if previous else state.get("historical_research", {}).get("version")
    identity = {"version": VERSION, "authority": {"kind": "R41_CONTINUING_OWNER", "source_sha256": OWNER_SOURCE_SHA256},
        "parent_plan": parent, "rule_sha256": S.digest(RULE), "rule": RULE,
        "basis": basis, "candidates": selected, "research_purpose": "DEVELOPMENT_ONLY",
        "formal_qualification": "NOT_EVALUATED", "new_forward_evidence": False}
    plan = {"plan_id": S.digest(identity), "identity": identity, "declared_before_execution": True}
    raw = S.canonical(plan) + b"\n"
    if len(raw) > 50_000:
        raise ValueError("continuing_manifest_bound")
    path = _safe(root, "freeze/continuing/" + plan["plan_id"] + ".json")
    S.exclusive(path, raw)  # Replay of an interrupted freeze must be byte-identical.
    state["continuing_research"] = {"version": VERSION, "plan_id": plan["plan_id"],
        "manifest_sha256": S.digest(raw), "state": "ACTIVE", "closed_plan_count": closed,
        "parent_plan": parent, "last_closed_plan": previous["plan_id"] if previous else None}
    state.pop("continuing_wait", None)
    return _specs(plan, seen), rules, dict(sources, continuing_plan_manifest=S.digest(raw))
