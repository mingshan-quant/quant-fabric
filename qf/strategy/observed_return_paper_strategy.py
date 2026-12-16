"""Optional evidence for a new frozen dry-run, embedded by generated_return_paper."""
import base64
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import sqlite3

import pandas as pd

from producer.frozen_return_paper_strategy import QFFrozenReturnPaper as _FrozenReturnBase


class QFFrozenReturnPaper(_FrozenReturnBase):
    def bot_loop_start(self, current_time, **kwargs):
        self._paper_loop_at = current_time
        return super().bot_loop_start(current_time=current_time, **kwargs)

    def _missing_observation(self, stage, error):
        # A prolonged SQLite/write failure should not log every control cycle.
        if not hasattr(self, "_missing_stages"):
            self._missing_stages = set()
        if stage not in self._missing_stages:
            self._missing_stages.add(stage)
            logging.getLogger(__name__).warning("paper_forward_observation_missing stage=%s cause=%s",
                                                stage, type(error).__name__)

    def _observe(self, pair, at, stage, value, side, *, parent_closed_at=None):
        """Retain the first observation of each result per pair/side/hour/stage."""
        try:
            if pair not in self.config["exchange"]["pair_whitelist"] or side not in ("long", "short"):
                return
            clock = pd.Timestamp(at)
            if clock.tzinfo is None or not self._start <= clock < self.end:
                return
            at = clock.tz_convert("UTC")
            slot = at.floor("h").isoformat()
            if stage == "STRATEGY_CONFIRMATION" and value is True:
                parent_closed_at = slot
            marker = (stage, pair, side, value)
            if not hasattr(self, "_last_evidence_slot"):
                self._last_evidence_slot = {}
            if self._last_evidence_slot.get(marker) == slot:
                return
            identity = json.dumps([self._owner, slot, *marker], separators=(",", ":")).encode()
            key = "qfop1:" + base64.urlsafe_b64encode(hashlib.sha256(identity).digest()).decode().rstrip("=")
            payload = json.dumps(dict(pair=pair, side=side, stage=stage, value=value, at=at.isoformat(),
                                      parent_closed_at=parent_closed_at), separators=(",", ":"), allow_nan=False)
            if len(payload) > 255:
                raise ValueError("paper_observation_value_bound")
            # KeyValueStore.store_value() commits the SDK's Trade.session. An
            # independent nonwaiting insert preserves the bot's transaction.
            path = Path(__file__).resolve().parent.parent / "trades.dryrun.sqlite"
            with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0,
                                         isolation_level=None)) as db:
                db.execute("BEGIN IMMEDIATE")
                owner = db.execute('SELECT string_value FROM "KeyValueStore" WHERE key=? AND value_type=?',
                                   ("qf_generated_return_owner", "str")).fetchall()
                if owner != [(self._owner,)]:
                    raise ValueError("paper_observation_book_owner_unknown")
                db.execute('INSERT INTO "KeyValueStore" (key,value_type,string_value) '
                           'SELECT ?,?,? WHERE NOT EXISTS (SELECT 1 FROM "KeyValueStore" WHERE key=?)',
                           (key, "str", payload, key))
                db.commit()
            if hasattr(self, "_missing_stages"):
                self._missing_stages.discard(stage)
            self._last_evidence_slot[marker] = slot
        except (OSError, ValueError, TypeError, OverflowError, sqlite3.Error) as error:
            self._missing_observation(stage, error)

    def populate_entry_trend(self, dataframe, metadata):
        result = super().populate_entry_trend(dataframe, metadata)
        at = getattr(self, "_paper_loop_at", None)
        if at is None or result.empty:
            return result
        try:
            row = result.iloc[-1]
            closed = pd.Timestamp(row["date"]) + pd.Timedelta(hours=1)
            # Never emit the history vector, an incomplete candle or stale input.
            if closed.tzinfo is not None and closed == pd.Timestamp(at).floor("h"):
                self._observe(metadata["pair"], at, "RAW_CLOSED_BAR", int(row["enter_long"]),
                              "long", parent_closed_at=closed.tz_convert("UTC").isoformat())
        except (KeyError, ValueError, TypeError, OverflowError, IndexError) as error:
            self._missing_observation("RAW_CLOSED_BAR", error)
        return result

    def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force,
                            current_time, entry_tag, side, **kwargs):
        allowed = super().confirm_trade_entry(pair, order_type, amount, rate, time_in_force,
                                              current_time, entry_tag, side, **kwargs)
        # The frozen parent returns True only if the consumed row closes at
        # the current hour. An explicit False can also come from stale/no data.
        self._observe(pair, current_time, "STRATEGY_CONFIRMATION", allowed, side)
        return allowed
