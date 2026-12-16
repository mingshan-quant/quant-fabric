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

from producer.historical_return_strategy import QFHistoricalReturn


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
        if (frozen.get("schema") != "generated_return_forward/v1"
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
        self._pair = frozen["pair"]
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
        if (pair != self._pair or side != "long" or current_time.tzinfo is None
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
