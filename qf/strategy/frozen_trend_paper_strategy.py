"""Keyless forward observation of a separately frozen four-hour paper candidate."""
import hashlib
import json
import logging
from pathlib import Path
import math
import os

import numpy as np

import pandas as pd
from freqtrade.enums import CandleType, RunMode
from freqtrade.persistence.key_value_store import KeyValueStore
from freqtrade.util import datetime_helpers
from producer import historical_trend_strategy as original

log = logging.getLogger(__name__)


class QFFrozen4hPaper(original.QFHistoricalTrend):
    def __init__(self, config):
        if config.get("dry_run") is not True or config.get("runmode") is not RunMode.DRY_RUN:
            raise ValueError("frozen_trend_paper_dry_run_only")
        binding = config["qf_trend_paper"]
        raw = (Path(__file__).parent / "CANDIDATE_GROUP_FREEZE.json").read_bytes()
        self.group_sha = hashlib.sha256(raw).hexdigest()
        if self.group_sha != binding["group_sha256"]:
            raise ValueError("frozen_trend_paper_group_changed")
        group = json.loads(raw)
        member = group["candidates"][binding["member"]]
        recipe = member["recipe"]
        pairs = config["exchange"]["pair_whitelist"]
        source = hashlib.sha256(Path(original.__file__).read_bytes()).hexdigest()
        if (group["state"] != "TWO_PREDECLARED_CANDIDATES_FROZEN_PRESERVE_HOLDOUT"
                or recipe["strategy"] != "QFHistoricalTrend" or source != recipe["mechanism_sha256"]
                or pairs != [recipe["pair"]] or config["timeframe"] != recipe["timeframe"] or config["timeframe"] != "4h"
                or (recipe["fast"], recipe["slow"]) != (20, 80)
                or config["stake_amount"] != recipe["stake_amount"] or config["fee"] != recipe["fee_per_side"]
                or config["dry_run_wallet"] != recipe["capital"] or config["available_capital"] != recipe["capital"]):
            raise ValueError("frozen_trend_paper_recipe_changed")
        self._periods = (recipe["fast"], recipe["slow"])
        self._first_close_after = max(pd.Timestamp(group["at"]), pd.Timestamp(datetime_helpers.dt_now()))
        self._pair = recipe["pair"]
        self._raw = {}
        self._last_raw_open = None
        self._raw_at = None
        self._score = None
        self._root = Path(config["user_data_dir"]).parent
        db = self._root / "trades.dryrun.sqlite"
        if (self._root.name != "trend4h-" + self.group_sha + "-" + binding["member"].lower()
                or self._root.resolve() != self._root or config["db_url"] != "sqlite:///" + str(db)
                or db.is_symlink() or db.exists() and db.stat().st_nlink != 1):
            raise ValueError("paper_member_database_changed")
        self._had_db = db.exists()
        self._owner = self.group_sha + ":" + self._pair
        super().__init__(config)

    def _settings(self):
        return self._periods

    def ft_bot_start(self, **kwargs):
        super().ft_bot_start(**kwargs)
        key = "qf_frozen_paper_owner"
        recorded = KeyValueStore.get_string_value(key)
        if recorded != self._owner:
            if recorded is not None or self._had_db:
                raise ValueError("paper_member_database_unbound_or_changed")
            KeyValueStore.store_value(key, self._owner)
        score = self._root / "scorecard.json"
        self._score = json.loads(score.read_bytes()) if score.exists() else dict(
            owner=self._owner, decisions=[], hypothetical_fee_per_side=self.config["fee"],
            actual_fees_and_funding="UNKNOWN", economic_qualification=False)
        if self._score["owner"] != self._owner:
            raise ValueError("paper_scorecard_owner_changed")
        exchange = self.dp._exchange
        process = exchange._process_ohlcv_df

        def observe(pair, timeframe, c_type, ticks, cache, drop_incomplete, fetch_start_ms):
            result = process(pair, timeframe, c_type, ticks, cache, drop_incomplete, fetch_start_ms)
            if cache and (pair, timeframe, c_type) == (self._pair, self.timeframe, CandleType.FUTURES):
                step = 14400000
                current = fetch_start_ms // step * step
                first = current - step * self.startup_candle_count
                self._raw = {stamp: v for stamp, v in self._raw.items() if stamp >= first}
                self._last_raw_open = None
                self._raw_at = fetch_start_ms
                final = bool(ticks) and exchange._candle_is_final(ticks[-1][0], timeframe, current, fetch_start_ms)
                for idx, tick in enumerate(ticks):
                    stamp = tick[0]
                    if not first <= stamp < current or stamp % step or drop_incomplete and idx == len(ticks) - 1 and not final:
                        continue
                    values = tuple(tick[1:6])
                    if len(values) == 5 and all(isinstance(v, (float, int)) and math.isfinite(v) for v in values):
                        self._raw[stamp] = values
                        if stamp == current-step:
                            self._last_raw_open = stamp
            return result

        exchange._process_ohlcv_df = observe

    def _raw_state(self, frame, now):
        current = int(now.floor("4h").timestamp() * 1000)
        last = current - 14400000
        if self._last_raw_open != last or self._raw_at is None or self._raw_at > now.timestamp() * 1000:
            return "UNKNOWN_CURRENT_PUBLIC_CANDLE"
        if frame.empty or int(pd.Timestamp(frame.iloc[-1].date).timestamp()*1000) != last:
            return "UNKNOWN_ANALYZED_CANDLE"
        count = self.startup_candle_count
        stamps = range(current - count*14400000, current, 14400000)
        if len(frame) < count or any(stamp not in self._raw for stamp in stamps):
            return "UNKNOWN_WARMUP_GAP"
        actual = frame.tail(count)
        if (not np.array_equal(pd.DatetimeIndex(actual.date).as_unit("ms").asi8, stamps)
                or not np.array_equal(actual[["open","high","low","close","volume"]].to_numpy(), [self._raw[t] for t in stamps])):
            return "UNKNOWN_PUBLIC_INPUT_MISMATCH"
        return "OBSERVED"

    def populate_entry_trend(self, dataframe, metadata):
        frame = super().populate_entry_trend(dataframe, metadata)
        now = pd.Timestamp(datetime_helpers.dt_now())
        if len(frame) and (now.floor("4h") <= self._first_close_after or self._raw_state(frame, now) != "OBSERVED"):
            frame.loc[frame.index[-1], ["enter_long", "enter_short"]] = 0
        return frame

    def _assess(self, pair, now):
        try:
            frame, at = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            state = self._raw_state(frame, now)
            if state == "OBSERVED" and not now.floor("4h") <= pd.Timestamp(at) <= now:
                state = "UNKNOWN_ANALYSIS_TIME"
            return state, frame, at
        except (AttributeError, KeyError, IndexError, ValueError, TypeError, OverflowError):
            return "UNKNOWN_ANALYSIS_INPUT", None, None

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time, entry_tag, side, **kwargs):
        now = pd.Timestamp(current_time)
        return (pair == self._pair and now.floor("4h") > self._first_close_after
                and self._assess(pair, now)[0] == "OBSERVED")

    def analyze_pair(self, pair):
        # Retry analysis if raw repair arrives for a bar previously marked unknown.
        now = pd.Timestamp(datetime_helpers.dt_now())
        expected = now.floor("4h")
        prev = self._score["decisions"][-1] if self._score["decisions"] else None
        recovering = (prev and prev["close"] == expected.isoformat() and prev["state"] != "OBSERVED"
                      and self._raw_state(self.dp.ohlcv(pair, self.timeframe), now) == "OBSERVED")
        only_new = self.process_only_new_candles
        try:
            if recovering:
                self.process_only_new_candles = False
            super().analyze_pair(pair)
        finally:
            self.process_only_new_candles = only_new
        if expected <= self._first_close_after:
            return
        now = pd.Timestamp(datetime_helpers.dt_now())
        state, frame, at = self._assess(pair, now)
        key = now.floor("4h").isoformat()
        previous = next((x for x in reversed(self._score["decisions"]) if x["close"] == key), None)
        if previous and previous["state"] == state:
            return
        row = frame.iloc[-1] if state == "OBSERVED" else None
        observation = dict(group=self.group_sha, pair=pair, close=key, observed=now.isoformat(), state=state,
            raw_fetch_ms=self._raw_at, analyzed_at=pd.Timestamp(at).isoformat() if row is not None else None,
            enter_long=int(row.enter_long) if row is not None else None, enter_short=int(row.enter_short) if row is not None else None)
        # A later recovery changes evidence for this opportunity; group/pair/close stays one ID.
        self._score["decisions"].append(observation)
        tmp = self._root / "scorecard.tmp"
        tmp.write_text(json.dumps(self._score, separators=(",", ":"))+"\n")
        os.replace(tmp, self._root/"scorecard.json")
        log.info("QF_4H_PAPER_DECISION %s", json.dumps(observation))
