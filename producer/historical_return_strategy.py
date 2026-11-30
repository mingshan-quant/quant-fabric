"""Single-market delayed closed-bar rules for the native research backtester."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math

from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd


def _generated_entry_windows(candidate):
    if "dependency_membership_intervals" not in candidate:
        if "universe_content_sha256" in candidate.get("frozen_context", {}):
            raise ValueError("historical_return_entry_membership_missing")
        return None
    records = candidate["dependency_membership_intervals"]
    context = candidate["frozen_context"]
    expected = context["universe_content_sha256"]
    for coverage in ("DECLARED_COMPLETE", "UNKNOWN"):
        content = dict(membership_intervals=records, coverage=coverage)
        wire = json.dumps(content, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode()
        if sha256(wire).hexdigest() == expected:
            break
    else:
        raise ValueError("historical_return_entry_membership_identity")

    def stamp(value):
        clock = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if clock.utcoffset() != timedelta(0):
            raise ValueError("historical_return_entry_clock")
        # Entries use integer milliseconds. Round both edges up to preserve the
        # original half-open interval even if a revision carries sub-ms time.
        return -((datetime(1970, 1, 1, tzinfo=timezone.utc) - clock) // timedelta(milliseconds=1))

    (window,) = context["split"]["windows"]
    left, right = stamp(window["start"]), stamp(window["end"])
    intervals = []
    for row in records:
        if row["symbol"] != candidate["symbol"]:
            raise ValueError("historical_return_entry_membership_symbol")
        start, end = max(left, stamp(row["start"])), min(right, stamp(row["end"]))
        if start < end:
            intervals.append([start, end])
    if not intervals:
        raise ValueError("historical_return_entry_membership_empty")
    return None if intervals == [[left, right]] else intervals


def from_candidate(candidate):
    """Translate the supported frozen shapes without changing their bar clocks."""
    if (candidate["grammar_version"] != "typed_expression/v1"
            or candidate["cross_sectional"] is not False or candidate["baseline"] != "flat"
            or candidate["observation_clock_seconds"] != 3600
            or candidate["decision_delay_seconds"] != 3600
            or candidate["data_visibility_policy"] != "closed_and_available_at_decision_no_future_revisions"):
        raise ValueError("historical_return_candidate_clock")
    expression = candidate["expression"]
    args = expression.get("args") if type(expression) is dict else None
    if type(args) is not list or len(args) != 2 or expression.get("op") not in {"gt", "gte"}:
        raise ValueError("historical_return_candidate_expression")
    observed, threshold = args
    if type(observed) is not dict or type(threshold) is not dict:
        raise ValueError("historical_return_candidate_expression")
    level = threshold.get("value")
    if (threshold != {"op": "const", "type": "ratio", "value": level}
            or type(level) not in (int, float) or not math.isfinite(level)):
        raise ValueError("historical_return_candidate_expression")
    settings = {}
    if expression["op"] == "gt" and observed.get("op") == "past_return":
        seconds = observed.get("duration_seconds")
        expected = {"op": "past_return", "duration_seconds": seconds,
                    "args": [{"op": "field", "name": "close"}]}
    elif expression["op"] == "gt":
        operands = observed.get("args")
        mean = operands[1] if type(operands) is list and len(operands) == 2 else {}
        seconds = mean.get("duration_seconds") if type(mean) is dict else None
        expected = {"op": "safe_div", "zero_policy": "unresolved", "args": [
            {"op": "field", "name": "volume"},
            {"op": "rolling_mean", "duration_seconds": seconds,
             "args": [{"op": "field", "name": "volume"}]}]}
        if level < 0:
            raise ValueError("historical_return_candidate_expression")
        settings["signal_kind"] = "volume_mean_ratio"
    else:
        operands = observed.get("args")
        peak = operands[1] if type(operands) is list and len(operands) == 2 else {}
        seconds = peak.get("duration_seconds") if type(peak) is dict else None
        expected = {"op": "safe_div", "zero_policy": "unresolved", "args": [
            {"op": "field", "name": "close"},
            {"op": "rolling_max", "duration_seconds": seconds,
             "args": [{"op": "field", "name": "high"}]}]}
        if not 0 < level <= 1:
            raise ValueError("historical_return_candidate_expression")
        settings["signal_kind"] = "near_high_ratio"
    if observed != expected:
        raise ValueError("historical_return_candidate_expression")
    holding = candidate["holding_rule"]
    duration = holding.get("duration_seconds") if type(holding) is dict else None
    if (holding != {"kind": "elapsed_duration", "duration_seconds": duration,
                    "label_window_seconds": duration, "expiry_policy": "censor",
                    "unfilled_exit_policy": "unresolved"}
            or any(type(n) is not int or n < 3600 or n % 3600 for n in (seconds, duration))):
        raise ValueError("historical_return_candidate_holding")
    windows = _generated_entry_windows(candidate)
    if windows is not None:
        settings["entry_windows_ms"] = windows
    return {"lookback_hours": seconds // 3600, "hold_hours": duration // 3600,
            "threshold": level, **settings}


def _same_reported_price(order_price, trade_price):
    try:
        order = float(Decimal(str(order_price)))
    except InvalidOperation:
        return False
    trade = float(trade_price)
    if not (math.isfinite(order) and math.isfinite(trade) and order > 0 and trade > 0):
        return False
    # Freqtrade stores the normalized trade and its order at separate steps.
    # Allow one binary-float step while keeping the trade price for accounting.
    return order == trade or order == math.nextafter(trade, order)


def cost_breakdown(trades, net_profit, costs, config):
    """Check the documented fill approximation against the original report."""
    decimal = lambda value: Decimal(str(value))
    commission_rate = decimal(costs["commission_bps"]) / 10000
    slippage_rate = decimal(costs["slippage_bps"]) / 10000
    fee = commission_rate + slippage_rate
    hold_ms = config["hold_hours"] * 3_600_000
    cutoff_ms = int(datetime.fromisoformat(config["end"].replace("Z", "+00:00")).timestamp() * 1000)
    gross = notional = funding = Decimal(0)
    for trade in trades:
        amount, opened, closed = (decimal(trade[k]) for k in ("amount", "open_rate", "close_rate"))
        orders = trade["orders"]
        if (trade["is_open"] is not False or trade["is_short"] is not False or trade["leverage"] != 1
                or trade["exit_reason"] != "historical_return_duration"
                or trade["close_timestamp"] - trade["open_timestamp"] != hold_ms
                or trade["close_timestamp"] >= cutoff_ms
                or ("entry_windows_ms" in config and not any(
                    left <= trade["open_timestamp"] < right for left, right in config["entry_windows_ms"]))
                or len(orders) != 2 or [o["ft_is_entry"] for o in orders] != [True, False]
                or any(decimal(o["amount"]) != amount for o in orders)
                or any(not _same_reported_price(order["safe_price"], price)
                       for order, price in zip(orders, (opened, closed)))
                or any(decimal(trade[k]) != fee for k in ("fee_open", "fee_close"))):
            raise ValueError("historical_return_unmodelled_trade")
        gross += amount * (closed - opened)
        notional += amount * (opened + closed)
        funding += decimal(trade["funding_fees"])
    commission, slippage = notional * commission_rate, notional * slippage_rate
    residual = gross - commission - slippage + funding - decimal(net_profit)
    # SDK profit_abs is rounded to 8 decimal places before aggregation.
    if abs(residual) > Decimal("0.00000001") * max(1, len(trades)):
        raise ValueError("historical_return_net_reconciliation")
    return dict(gross_price_usdt=str(gross), commission_usdt=str(commission),
                slippage_cost_usdt=str(slippage), signed_funding_usdt=str(funding),
                net_usdt=str(net_profit), residual_usdt=str(residual),
                fill_assumption=costs["fill_assumption"])


class QFHistoricalReturn(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    process_only_new_candles = True
    can_short = False
    minimal_roi = {}
    stoploss = -.99
    entry_windows_ms = None

    def __init__(self, config):
        super().__init__(config)
        runmode = config.get("runmode")
        # Freqtrade lookahead-analysis and recursive-analysis use UTIL_NO_EXCHANGE.
        if (config.get("dry_run") is not True
                or (runmode is not RunMode.BACKTEST and runmode is not RunMode.UTIL_NO_EXCHANGE)
                or config.get("timeframe") != self.timeframe):
            raise ValueError("historical_return_backtest_only")
        settings = config.get("qf_return_history", {})
        fields = {"lookback_hours", "hold_hours", "threshold", "end"}
        if settings.get("signal_kind") in {"near_high_ratio", "volume_mean_ratio"}:
            fields.add("signal_kind")
        if "entry_windows_ms" in settings:
            fields.add("entry_windows_ms")
        if set(settings) != fields:
            raise ValueError("historical_return_configuration")
        self.signal_kind = settings.get("signal_kind", "past_return")
        self.lookback_hours = settings["lookback_hours"]
        self.hold_hours = settings["hold_hours"]
        self.threshold = settings["threshold"]
        self.end = datetime.fromisoformat(settings["end"].replace("Z", "+00:00"))
        self.entry_windows_ms = settings.get("entry_windows_ms")
        self.startup_candle_count = self.lookback_hours + 2

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(dataframe["date"])
        if dates.tz is None or dates.has_duplicates or not dates.is_monotonic_increasing:
            raise ValueError("historical_return_candle_clock")
        close = pd.to_numeric(dataframe["close"], errors="coerce")
        if self.signal_kind == "volume_mean_ratio":
            # The DSL mean includes its current observed bar. Shift the entire
            # input once, just as for the other closed-bar generated shapes.
            volume = pd.to_numeric(dataframe["volume"], errors="coerce").shift(1)
            mean = volume.rolling(self.lookback_hours, min_periods=self.lookback_hours).mean()
            valid_volume = (np.isfinite(volume) & volume.ge(0)).astype(int)
            contiguous = dataframe["date"].diff().eq(pd.Timedelta(hours=1)).astype(int)
            valid = valid_volume.rolling(self.lookback_hours).sum().eq(self.lookback_hours)
            valid &= contiguous.rolling(self.lookback_hours).sum().eq(self.lookback_hours)
            valid &= np.isfinite(mean) & mean.gt(0)
            dataframe["volume_mean_ratio"] = (volume / mean.where(mean.gt(0))).where(valid)
            return dataframe
        if self.signal_kind == "near_high_ratio":
            # The signal consumes only complete high bars ending at t-1.
            # Freqtrade enters on t+1, preserving the full closed-bar delay.
            high = pd.to_numeric(dataframe["high"], errors="coerce").shift(1)
            peak = high.rolling(self.lookback_hours, min_periods=self.lookback_hours).max()
            valid_high = (np.isfinite(high) & high.gt(0)).astype(int)
            contiguous = dataframe["date"].diff().eq(pd.Timedelta(hours=1)).astype(int)
            valid = valid_high.rolling(self.lookback_hours).sum().eq(self.lookback_hours)
            valid &= contiguous.rolling(self.lookback_hours).sum().eq(self.lookback_hours)
            recent = close.shift(1)
            valid &= np.isfinite(recent) & recent.gt(0)
            dataframe["near_high_ratio"] = (recent / peak).where(valid)
            return dataframe
        # Volume is absent from the frozen price expression, including on
        # a valid closed bar whose volume is zero.
        recent, past = close.shift(1), close.shift(1 + self.lookback_hours)
        clocks = dataframe["date"]
        contiguous = (clocks - clocks.shift(1)).eq(pd.Timedelta(hours=1))
        contiguous &= (clocks.shift(1) - clocks.shift(1 + self.lookback_hours)).eq(
            pd.Timedelta(hours=self.lookback_hours))
        valid = contiguous & np.isfinite(recent) & np.isfinite(past) & recent.gt(0) & past.gt(0)
        dataframe["closed_return"] = (recent / past - 1).where(valid)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        # Freqtrade consumes the signal on the next bar. An opportunity whose
        # fixed exit cannot be observed inside the window is censored.
        known_exit = dataframe["date"] + pd.Timedelta(hours=1 + self.hold_hours) < self.end
        if self.entry_windows_ms is not None:
            next_open = dataframe["date"] + pd.Timedelta(hours=1)
            allowed = pd.Series(False, index=dataframe.index)
            for start, end in self.entry_windows_ms:
                allowed |= (next_open >= pd.to_datetime(start, unit="ms", utc=True)) & (
                    next_open < pd.to_datetime(end, unit="ms", utc=True))
            known_exit &= allowed
        if self.signal_kind == "near_high_ratio":
            signal = dataframe["near_high_ratio"].ge(self.threshold)
            tag = "historical_delayed_near_high"
        elif self.signal_kind == "volume_mean_ratio":
            signal = dataframe["volume_mean_ratio"].gt(self.threshold)
            tag = "historical_delayed_volume_mean"
        else:
            signal = dataframe["closed_return"].gt(self.threshold)
            tag = "historical_delayed_closed_return"
        dataframe["enter_long"] = (known_exit & signal).astype(int)
        dataframe["enter_tag"] = tag
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if current_time >= trade.open_date_utc + timedelta(hours=self.hold_hours):
            return "historical_return_duration"
        return None
