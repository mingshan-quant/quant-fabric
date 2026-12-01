"""Single-market delayed closed-return rules for the native research backtester."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import partial
import math

from freqtrade.enums import RunMode
from freqtrade.strategy import IStrategy
import numpy as np
import pandas as pd


@contextmanager
def precise_sdk_json_candles():
    """Decode original JSON prices without moving an exchange tick by one float."""
    from freqtrade.data.history.datahandlers import jsondatahandler

    original = jsondatahandler.read_json
    jsondatahandler.read_json = partial(original, precise_float=True)
    try:
        yield
    finally:
        jsondatahandler.read_json = original


def from_candidate(candidate):
    """Translate this expression exactly. Leave other typed rules unsupported."""
    if (candidate["grammar_version"] != "typed_expression/v1"
            or candidate["cross_sectional"] is not False or candidate["baseline"] != "flat"
            or candidate["observation_clock_seconds"] != 3600
            or candidate["decision_delay_seconds"] != 3600
            or candidate["data_visibility_policy"] != "closed_and_available_at_decision_no_future_revisions"):
        raise ValueError("historical_return_candidate_clock")
    expression = candidate["expression"]
    args = expression.get("args") if type(expression) is dict else None
    if type(args) is not list or len(args) != 2 or expression.get("op") != "gt":
        raise ValueError("historical_return_candidate_expression")
    observed, threshold = args
    if type(observed) is not dict or type(threshold) is not dict:
        raise ValueError("historical_return_candidate_expression")
    seconds = observed.get("duration_seconds")
    level = threshold.get("value")
    if (observed != {"op": "past_return", "duration_seconds": seconds,
                            "args": [{"op": "field", "name": "close"}]}
            or threshold != {"op": "const", "type": "ratio", "value": level}
            or type(level) not in (int, float) or not math.isfinite(level)):
        raise ValueError("historical_return_candidate_expression")
    holding = candidate["holding_rule"]
    duration = holding.get("duration_seconds") if type(holding) is dict else None
    if (holding != {"kind": "elapsed_duration", "duration_seconds": duration,
                    "label_window_seconds": duration, "expiry_policy": "censor",
                    "unfilled_exit_policy": "unresolved"}
            or any(type(n) is not int or n < 3600 or n % 3600 for n in (seconds, duration))):
        raise ValueError("historical_return_candidate_holding")
    return {"lookback_hours": seconds // 3600, "hold_hours": duration // 3600, "threshold": level}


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

    def __init__(self, config):
        super().__init__(config)
        runmode = config.get("runmode")
        # Freqtrade lookahead-analysis and recursive-analysis use UTIL_NO_EXCHANGE.
        if (config.get("dry_run") is not True
                or (runmode is not RunMode.BACKTEST and runmode is not RunMode.UTIL_NO_EXCHANGE)
                or config.get("timeframe") != self.timeframe):
            raise ValueError("historical_return_backtest_only")
        settings = config.get("qf_return_history", {})
        if set(settings) != {"lookback_hours", "hold_hours", "threshold", "end"}:
            raise ValueError("historical_return_configuration")
        self.lookback_hours = settings["lookback_hours"]
        self.hold_hours = settings["hold_hours"]
        self.threshold = settings["threshold"]
        self.end = datetime.fromisoformat(settings["end"].replace("Z", "+00:00"))
        self.startup_candle_count = self.lookback_hours + 2

    def populate_indicators(self, dataframe, metadata):
        dates = pd.DatetimeIndex(dataframe["date"])
        if dates.tz is None or dates.has_duplicates or not dates.is_monotonic_increasing:
            raise ValueError("historical_return_candle_clock")
        close = pd.to_numeric(dataframe["close"], errors="coerce")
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
        dataframe["enter_long"] = (known_exit & dataframe["closed_return"].gt(self.threshold)).astype(int)
        dataframe["enter_tag"] = "historical_delayed_closed_return"
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = 0
        return dataframe

    def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
        if current_time >= trade.open_date_utc + timedelta(hours=self.hold_hours):
            return "historical_return_duration"
        return None

"""Unsigned forward adapter; the renderer embeds the pinned historical rule."""

from datetime import datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat

from freqtrade.enums import RunMode
from freqtrade.persistence.key_value_store import KeyValueStore
from freqtrade.strategy import IStrategy
import pandas as pd



class QFFrozenReturnPaper(QFHistoricalReturn):
    """Same closed-return signals and holding exit; no LIVE or qualification."""

    def __init__(self, config):
        if config.get("dry_run") is not True or config.get("runmode") is not RunMode.DRY_RUN:
            raise ValueError("generated_return_paper_only")
        IStrategy.__init__(self, config)
        directory = Path(__file__).resolve().parent
        raw = (directory / "FORWARD.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != config.get("qf_return_paper", {}).get("freeze_sha256"):
            raise ValueError("generated_return_paper_freeze_changed")
        frozen = json.loads(raw)
        if (frozen.get("schema") != "generated_return_forward/v2"
                or frozen.get("economic_qualification") != "NOT_GRANTED"
                or hashlib.sha256(Path(__file__).read_bytes()).hexdigest() != frozen["strategy_sha256"]):
            raise ValueError("generated_return_paper_source_changed")
        # Configuration may add SDK bookkeeping, but cannot change economic
        # inputs or strategy overrides after this independent forward is frozen.
        for key, expected in frozen["execution"].items():
            actual = config.get(key)
            if key == "exchange" and isinstance(actual, dict):
                if any(actual.get(k) for k in ("key", "secret", "password", "uid", "apiKey",
                                               "walletAddress", "privateKey")):
                    raise ValueError("generated_return_paper_credentials")
                if any(actual.get(k) for k in ("ccxt_config", "ccxt_sync_config", "ccxt_async_config")):
                    raise ValueError("generated_return_paper_exchange_override")
                actual = {k: actual.get(k) for k in expected}
            if actual != expected:
                raise ValueError("generated_return_paper_execution_changed:" + key)
        root = directory.parent
        db = root / "trades.dryrun.sqlite"
        if (config.get("db_url") != "sqlite:///" + str(db)
                or Path(config["user_data_dir"]).resolve() != root / "user_data"):
            raise ValueError("generated_return_paper_database_changed")
        self._owner = hashlib.sha256(raw).hexdigest()
        self._pairs = frozenset(frozen["parent_plans"])
        self._start = datetime.fromisoformat(frozen["forward_start"].replace("Z", "+00:00"))
        self.end = datetime.fromisoformat(frozen["observation_end"].replace("Z", "+00:00"))
        settings = frozen["settings"]
        self.signal_kind = settings.get("signal_kind", "past_return")
        self.lookback_hours = settings["lookback_hours"]
        self.hold_hours = settings["hold_hours"]
        self.threshold = settings["threshold"]
        self.startup_candle_count = self.lookback_hours + 2

        # Freqtrade opens the SQLite book after strategy construction and
        # before ft_bot_start. Hold the same book's lease until the bot exits.
        path = root / "single_bot.lock"
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        lock = os.fdopen(os.open(path, flags, 0o600), "r+b")
        try:
            info = os.fstat(lock.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid() or info.st_mode & 0o022):
                raise ValueError("generated_return_paper_writer_lock_changed")
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("generated_return_paper_writer_busy") from exc
            observed = path.lstat()
            if (info.st_dev, info.st_ino) != (observed.st_dev, observed.st_ino):
                raise ValueError("generated_return_paper_writer_lock_changed")
            if db.is_symlink() or db.exists() and db.stat().st_nlink != 1:
                raise ValueError("generated_return_paper_database_changed")
            self._had_db = db.exists()
        except BaseException:
            lock.close()
            raise
        self._book_writer = lock

    def ft_bot_start(self, **kwargs):
        super().ft_bot_start(**kwargs)
        key = "qf_generated_return_owner"
        recorded = KeyValueStore.get_string_value(key)
        if recorded != self._owner:
            if recorded is not None or self._had_db:
                raise ValueError("generated_return_paper_database_unbound_or_changed")
            KeyValueStore.store_value(key, self._owner)

    def populate_entry_trend(self, dataframe, metadata):
        frame = super().populate_entry_trend(dataframe, metadata)
        # A row opens at t and is consumed by the SDK on t+1h. End is the
        # observation endpoint, retaining the parent's complete-hold censoring.
        active = frame["date"] + pd.Timedelta(hours=1) >= self._start
        frame["enter_long"] = (active & frame["enter_long"].eq(1)).astype(int)
        return frame

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        if (pair not in self._pairs or side != "long" or current_time.tzinfo is None
                or current_time < self._start
                or current_time + timedelta(hours=self.hold_hours) >= self.end):
            return False
        try:
            frame, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            row = frame.iloc[-1]
            boundary = pd.Timestamp(current_time).floor("h")
            return bool(pd.Timestamp(row["date"]) + pd.Timedelta(hours=1) == boundary
                        and boundary >= self._start and row["enter_long"] == 1)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            return False

    def check_entry_timeout(self, pair, trade, order, current_time, **kwargs):
        # Cancel an unfilled entry at the next SDK check. A fill racing that
        # check remains in the original paper book and retains its natural exit.
        return current_time + timedelta(hours=self.hold_hours) >= self.end

    # The inherited fixed-duration exit is deliberately independent of forward
    # admission and expiry. Existing paper positions retain their natural exit.
