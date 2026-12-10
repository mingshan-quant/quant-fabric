"""R40: finite supply inside the existing producer loop; no service or database.

Only the original IS interval and existing B1..B9 coordinates/subintervals are
used for search. Frozen IS KEEP may advance once to unchanged-parameter OOS
validation under the original rule; OOS never selects parameters. State is an added namespace in
the original continuation.json; batch intent precedes exclusive publication.
"""
import ast
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import sys

VERSION = "R40-existing-is-cross-v1"
MAX_STATE = 524288
DATA_NAMES = ("BTC_USDT_USDT-1h-futures.json", "BTC_USDT_USDT-1h-mark.json",
              "BTC_USDT_USDT-1h-funding_rate.json")
TEMPLATES = {'TEMPLATE': '"""QF_THIN frozen regression strategy (generated {ts}).\n\nDerived from the existing Strategy005.py sample (read-only source):\n    ema_fast / ema_slow crossover, long only, no shorting.\n    The sample\'s `rsi` column is a placeholder constant (50) and is NOT used\n    by entry/exit signals, so it carries no signal weight.\nVariant {pid}: ema_fast={fast}, ema_slow={slow}, minimal_roi={roi}, stoploss={sl}\n"""\nfrom freqtrade.strategy import IStrategy\nfrom pandas import DataFrame\n\n\nclass {cls}(IStrategy):\n    INTERFACE_VERSION = 3\n    timeframe = "1h"\n    can_short = False\n    minimal_roi = {{"0": {roi}}}\n    stoploss = {sl}\n    startup_candle_count = 30\n    process_only_new_candles = True\n\n    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n        dataframe["ema_fast"] = dataframe["close"].ewm(span={fast}, adjust=False).mean()\n        dataframe["ema_slow"] = dataframe["close"].ewm(span={slow}, adjust=False).mean()\n        return dataframe\n\n    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n        dataframe.loc[\n            (dataframe["ema_fast"] > dataframe["ema_slow"]) & (dataframe["volume"] > 0),\n            "enter_long",\n        ] = 1\n        return dataframe\n\n    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:\n        dataframe.loc[\n            (dataframe["ema_fast"] < dataframe["ema_slow"]) & (dataframe["volume"] > 0),\n            "exit_long",\n        ] = 1\n        return dataframe\n', 'MR': '"""Mean-reversion candidate (family: mean_reversion)."""\n\nimport talib.abstract as ta\nfrom freqtrade.strategy import IStrategy\n\n\nclass QFThinMR1(IStrategy):\n    INTERFACE_VERSION = 3\n    timeframe = "1h"\n    can_short = False\n    startup_candle_count = 40\n    minimal_roi = {"0": 0.015}\n    stoploss = -0.030\n\n    rsi_buy = 30\n    rsi_exit = 55\n\n    def populate_indicators(self, dataframe, metadata):\n        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)\n        bb = ta.BBANDS(dataframe, timeperiod=20, nbdevup=2.0, nbdevdn=2.0)\n        dataframe["bb_lower"] = bb["lowerband"]\n        dataframe["bb_mid"] = bb["middleband"]\n        return dataframe\n\n    def populate_entry_trend(self, dataframe, metadata):\n        dataframe.loc[:, "enter_long"] = 0\n        cond = (dataframe["rsi"] < self.rsi_buy) & (dataframe["close"] < dataframe["bb_lower"])\n        dataframe.loc[cond, "enter_long"] = 1\n        dataframe.loc[cond, "enter_tag"] = "rsi_bb"\n        return dataframe\n\n    def populate_exit_trend(self, dataframe, metadata):\n        dataframe.loc[:, "exit_long"] = 0\n        cond = dataframe["rsi"] > self.rsi_exit\n        dataframe.loc[cond, "exit_long"] = 1\n        return dataframe\n', 'BO': '"""Breakout candidate (family: breakout)."""\n\nimport talib.abstract as ta\nfrom freqtrade.strategy import IStrategy\n\n\nclass QFThinBO1(IStrategy):\n    INTERFACE_VERSION = 3\n    timeframe = "1h"\n    can_short = False\n    startup_candle_count = 40\n    minimal_roi = {"0": 0.020}\n    stoploss = -0.035\n\n    donchian_entry = 20\n    donchian_exit = 10\n\n    def populate_indicators(self, dataframe, metadata):\n        dataframe["high_n"] = dataframe["high"].rolling(self.donchian_entry).max()\n        dataframe["low_n"] = dataframe["low"].rolling(self.donchian_exit).min()\n        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)\n        return dataframe\n\n    def populate_entry_trend(self, dataframe, metadata):\n        dataframe.loc[:, "enter_long"] = 0\n        cond = dataframe["close"] > dataframe["high_n"].shift(1)\n        dataframe.loc[cond, "enter_long"] = 1\n        dataframe.loc[cond, "enter_tag"] = "donchian_break"\n        return dataframe\n\n    def populate_exit_trend(self, dataframe, metadata):\n        dataframe.loc[:, "exit_long"] = 0\n        cond = dataframe["close"] < dataframe["low_n"].shift(1)\n        dataframe.loc[cond, "exit_long"] = 1\n        return dataframe\n'}

def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else canonical(value)).hexdigest()

def load(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    if path.is_symlink() or path.stat().st_size > MAX_STATE:
        raise ValueError("control_file_boundary")
    raw = path.read_bytes()
    if path.name == "continuation.json" and path.parent.name == "state":
        return _job_store().load(path.parent.parent, raw)
    value = json.loads(raw)
    if (path.name == "feedback_consumed.json" and type(value) is dict
            and value.get("feedback_layout") == "QF_FEEDBACK_RECORDS_V1"):
        from feedback_state import load as load_feedback_state
        return load_feedback_state(path.parent.parent, value)
    return value

def atomic(path, value):
    atomic_bytes(path, canonical(value) + b"\n")

def sync_directory(path):
    """Flush publication and any newly-created writable ancestors.

    The source above a data mount can be read-only; it cannot contain a
    directory entry created by this publisher. Never suppress an fsync error.
    """
    current = Path(path).resolve(strict=True)
    while True:
        fd = os.open(current, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        parent = current.parent
        if parent == current or os.statvfs(parent).f_flag & os.ST_RDONLY:
            return
        current = parent

def sync_file(path, expected=None):
    """Re-establish durability of an already-visible original, without rewriting."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('durable_original_boundary')
    with path.open('rb') as stream:
        if expected is not None and stream.read(len(expected) + 1) != expected:
            raise ValueError('durable_original_changed')
        os.fsync(stream.fileno())
    sync_directory(path.parent)

def atomic_bytes(path, raw, maximum=MAX_STATE):
    """Preserve bounded raw transport bytes with the existing fsync/replace path."""
    path = Path(path)
    if type(raw) is not bytes or len(raw) > min(MAX_STATE, maximum) or path.is_symlink():
        raise ValueError("control_state_bound")
    path.parent.mkdir(parents=True, exist_ok=True)
    sync_directory(path.parent)
    fd, tmp = tempfile.mkstemp(prefix=".core-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
        os.replace(tmp, path)
        sync_directory(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def journal_rows(path, *, decode=None):
    """Stream an append-only journal with the existing per-record bound."""
    decode = json.loads if decode is None else decode
    with Path(path).open('rb') as stream:
        while raw := stream.readline(MAX_STATE + 1):
            if len(raw) > MAX_STATE:
                raise ValueError('journal_record_bound')
            value = decode(raw)
            if type(value) is not dict:
                raise ValueError('journal_record_object')
            yield value


def journal_signature(path):
    try:
        current = Path(path).stat()
    except FileNotFoundError:
        return None
    return current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns


def append_once(path, value, identity_key, identity, *, prescan=None):
    """Append once, or reuse an exact complete scan under the same writer lock."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sync_directory(path.parent)
    identity_present = None
    if prescan is not None and journal_signature(path) == prescan[0]:
        identity_present = prescan[1]
    if identity_present is None:
        identity_present = path.exists() and any(
            row.get(identity_key) == identity for row in journal_rows(path))
    if identity_present:
        sync_file(path)
        return False
    with path.open("ab") as out:
        out.write(canonical(value) + b"\n"); out.flush(); os.fsync(out.fileno())
    sync_directory(path.parent)
    return True

def _rename_noreplace(source, target):
    """Move a complete inode without a second name or replacing an original."""
    import ctypes
    import errno

    libc = ctypes.CDLL(None, use_errno=True)
    symbol = {"linux": "renameat2", "darwin": "renamex_np"}.get(sys.platform)
    rename = getattr(libc, symbol, None) if symbol else None
    if rename is None:
        raise OSError(errno.ENOSYS, "exclusive_rename_unavailable", target)

    old, new = os.fsencode(source), os.fsencode(target)
    if sys.platform == "linux":
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        at_fdcwd, rename_noreplace = -100, 1
        status = rename(at_fdcwd, old, at_fdcwd, new, rename_noreplace)
    else:
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        rename_excl = 0x00000004
        status = rename(old, new, rename_excl)
    if status:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), target)


def exclusive(path, raw, *, single_link=False):
    """Existing identical intent output is recovery, never overwrite B8/B9."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sync_directory(path.parent)
    if path.exists():
        if path.is_symlink() or (single_link and path.stat().st_nlink != 1) or path.read_bytes() != raw:
            raise ValueError("exclusive_output_conflict:" + path.name)
        sync_file(path, raw)
        return
    # Readers of sealed coarse evidence reject multiple links, even if the
    # publisher dies between publication and temporary-name cleanup.
    fd, tmp = tempfile.mkstemp(prefix=".core-freeze-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
        try:
            if single_link:
                _rename_noreplace(tmp, path)
            else:
                os.link(tmp, path)
        except FileExistsError:
            if (single_link and (path.is_symlink() or path.stat().st_nlink != 1)) or path.read_bytes() != raw:
                raise ValueError("exclusive_output_conflict:" + path.name)
    finally:
        if single_link:
            Path(tmp).unlink(missing_ok=True)
        else:
            os.unlink(tmp)
    sync_file(path, raw)

class LockBusy(BlockingIOError):
    """A nonblocking local acquisition failed before its body ran."""
    def __init__(self, name, number):
        self.lock_name = name
        super().__init__(number, "core_lock_busy", name)


_snapshot_scopes=threading.local()


@contextmanager
def snapshot_writes(root, *, wait=True):
    """Nested writes in the same thread reuse their already-held reader fence.

    Reacquiring the gate under a reader fence can deadlock a waiting backup.
    A different thread or root must still acquire its own original fence.
    Optional observations may use wait=False and leave a busy interval unknown.
    """
    key=str(Path(root).resolve())
    active=getattr(_snapshot_scopes,'active',None)
    if active is None:active=_snapshot_scopes.active=set()
    if key in active:
        yield
        return
    with _snapshot_write_fence(root, wait=wait):
        active.add(key)
        try:yield
        finally:active.remove(key)


@contextmanager
def _snapshot_write_fence(root, *, wait=True):
    """Research and transport share a fence; the existing backup takes it alone."""
    import fcntl
    import stat
    with ExitStack() as files:
        descriptors = []
        for name in (".core-snapshot-gate.lock", ".core-snapshot.lock"):
            path = Path(root)/"state"/name
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            files.callback(os.close, fd)
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
                raise OSError("snapshot_fence_owner_or_type")
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError as error:
                if wait: raise
                raise LockBusy(path.name, error.errno) from None
            if (st.st_dev, st.st_ino) != (path.stat().st_dev, path.stat().st_ino):
                raise OSError("snapshot_fence_changed")
            descriptors.append(fd)
        # A waiting backup owns the gate while current write cycles finish;
        # the next research/transport cycle then waits without changing control.
        fcntl.flock(descriptors[0], fcntl.LOCK_UN)
        yield


@contextmanager
def lock(path, wait=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = path.open("a+b")
    f.seek(0, os.SEEK_END)
    if f.tell() == 0:
        f.write(b"0"); f.flush()
    f.seek(0)
    acquired = False
    try:
        if os.name == "nt":
            import msvcrt
            # Never use lock-file existence as proof of a live owner.
            deadline = time.monotonic() + (30 if wait else 0)
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if not wait or time.monotonic() >= deadline:
                        raise BlockingIOError("core_lock_held")
                    time.sleep(0.05)
        else:
            import fcntl
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError as error:
                if wait: raise
                raise LockBusy(path.name, error.errno) from None
        acquired = True
        yield
    finally:
        if acquired:
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        f.close()

def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def family(param):
    return "mean_reversion" if param.startswith("MR") else "breakout" if param.startswith("BO") else "trend"

def semantic_hash(text):
    from semantic_ast_v1 import semantic_hash as legacy_semantic_hash
    return legacy_semantic_hash(text)

def render(row, param):
    fam = family(row["param_id"])
    cls = "QFThin" + param
    fast, slow = int(row["ema_fast"]), int(row["ema_slow"])
    roi, stop = str(row["minimal_roi"]), str(row["stoploss"])
    if not (0 < fast < slow < 1000 and re.fullmatch(r"0\.\d+", roi)
            and re.fullmatch(r"-0\.\d+", stop)):
        # Breakout entry lookback is normally larger than its exit lookback.
        if not (fam == "breakout" and 0 < slow < fast < 1000
                and re.fullmatch(r"0\.\d+", roi) and re.fullmatch(r"-0\.\d+", stop)):
            raise ValueError("frozen_coordinate")
    if fam == "trend":
        text = TEMPLATES["TEMPLATE"].format(ts=VERSION, pid=param, cls=cls,
             fast=fast, slow=slow, roi=roi, sl=stop)
    else:
        text = TEMPLATES["MR" if fam == "mean_reversion" else "BO"]
        text = text.replace("QFThinMR1" if fam == "mean_reversion" else "QFThinBO1", cls)
        fields = {"rsi_buy": fast, "rsi_exit": slow} if fam == "mean_reversion" else {"donchian_entry": fast, "donchian_exit": slow}
        fields["stoploss"] = stop
        for name, value in fields.items():
            text, count = re.subn(r"(?m)^(    " + name + r"\s*=\s*)[-\d.]+\s*$",
                                 lambda m: m[1] + str(value), text)
            if count != 1:
                raise ValueError("template_binding")
        text, count = re.subn(r'(?m)^    minimal_roi\s*=.*$', '    minimal_roi = {"0": ' + roi + '}', text)
        if count != 1:
            raise ValueError("template_binding")
    ast.parse(text)
    return text

def catalogue(root):
    root = Path(root)
    rules_raw = (root / "freeze/rules.json").read_bytes()
    rules = json.loads(rules_raw)
    is_range = rules["ranges"]["in_sample"]
    a, b = is_range.split("-")
    if not re.fullmatch(r"\d{8}-\d{8}", is_range) or a >= b:
        raise ValueError("frozen_is_range")
    rows = list(load(root / "freeze/freeze_manifest.json")["variants"])
    ranges = {is_range}
    sources = {"freeze/rules.json": digest(rules_raw),
               "freeze/freeze_manifest.json": file_hash(root / "freeze/freeze_manifest.json")}
    for n in range(2, 10):
        path = root / ("freeze/batch%d.json" % n)
        if not path.exists():
            continue
        raw = path.read_bytes()
        sources[str(path.relative_to(root))] = digest(raw)
        batch = json.loads(raw)
        for row in batch["candidates"]:
            rows.append(row)
            interval = row.get("timerange", is_range)
            left, right = interval.split("-")
            if a <= left < right <= b:
                ranges.add(interval)
    # Coordinate catalogue is frozen from existing B1..B9, not their declarations' dates.
    unique = {}
    for row in rows:
        coordinate = (family(row["param_id"]), str(row["ema_fast"]), str(row["ema_slow"]),
                      str(row["minimal_roi"]), str(row["stoploss"]))
        unique.setdefault(coordinate, row)
    result = []
    for coordinate, row in sorted(unique.items()):
        for interval in sorted(ranges):
            result.append({"legacy_param_id": row["param_id"], "family": coordinate[0],
                "coordinate": list(coordinate), "timerange": interval, "stage": "IS",
                "row": row})
    return result, rules, sources

def legacy_attempts(root):
    attempted = set()
    for path in sorted((Path(root) / "items").glob("*/result.json")):
        row = load(path)
        if row:
            attempted.add((row.get("param_id"), row.get("stage"), row.get("timerange")))
    # Ledger records survive quarantine/migration of old item directories.
    ledger = Path(root) / "records/qfthin_research.jsonl"
    if ledger.exists():
        with ledger.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get("classification") == "RESEARCH_ITEM":
                    attempted.add((row.get("param_id"), row.get("stage"), row.get("timerange")))
    return attempted

def data_identity(root, rules):
    cfg = load(Path(root) / "config/qfthin_bt.json")
    base = Path(cfg["datadir"]) / "futures"
    return {name: file_hash(base / name) for name in DATA_NAMES}

def unresolved_feedback(root):
    """Read the existing atomically replaced state; never invert feedback/core locks."""
    state = load(Path(root) / "state/feedback_consumed.json", {})
    if type(state) is dict and state.get("_feedback_record_errors"):
        return True
    if type(state) is not dict:
        return True
    followups = state.get("successor_followups", {})
    if type(followups) is not dict or any(type(f) is not dict for f in followups.values()):
        return True
    pending = state.get("pending_result")
    if pending:
        if type(pending) is not dict:
            return True
        event = pending.get("event", {})
        if type(event) is not dict:
            return True
        key = digest([event.get("run_id"), "ROUND_CLOSED", event.get("trade_id")])
        if followups.get(key, {}).get("status") not in {"SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC"}:
            return True
    if any(type(f) is not dict or f.get("status") in {"RESERVATION_INTENT", "WAITING_LEGAL_CANDIDATE", "WAITING_READY_CAPACITY"}
           for f in followups.values()):
        return True
    events = state.get("result_events", {})
    if type(events) is not dict or any(type(e) is not dict for e in events.values()):
        return True
    return any(e.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE"
               and followups.get(k, {}).get("status") not in {"SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC"}
               for k, e in events.items())

def keep_validation_options(root, state, rules, data):
    """Original frozen KEEP -> same-parameter reserved OOS, once. Never tune OOS."""
    root = Path(root)
    if "KEEP -> same param promoted to reserved out-of-sample" not in rules.get("params", {}).get("consumption", ""):
        return []
    interval = rules["ranges"]["out_of_sample_reserved"]
    left, right = interval.split("-")
    is_end = rules["ranges"]["in_sample"].split("-")[1]
    if not re.fullmatch(r"\d{8}-\d{8}", interval) or not is_end <= left < right:
        raise ValueError("reserved_oos_range")
    keep, config_hash = rules["keep_rules"], file_hash(root / "config/qfthin_bt.json")
    current = {"data_sha256": data, "config_sha256": config_hash, "evaluation_sha256": digest(rules)}
    options = []
    for job in sorted(state["supply"]["jobs"], key=lambda j: int(j["item"])):
        # Continuing development feedback may not select against the original
        # final holdout. Qualification needs its own untouched validation.
        if job.get("cost_context") or job.get("continuing_plan_id") or job.get("research_purpose") == "DEVELOPMENT_ONLY":
            continue
        if job.get("input_version") or job.get("stage") != "IS" or job.get("status") != "PACKAGED":
            continue
        path = root / "items" / job["item"] / "result.json"
        result = load(path)
        if (not result or result.get("research_status") != "COMPLETE" or result.get("replay")
                or result.get("stage") != "IS" or result.get("item") != job["item"]
                or result.get("param_id") != job["param_id"] or result.get("timerange") != job["timerange"]
                or result.get("candidate_hash") != job["candidate_hash"]
                or result.get("strategy_class") != "QFThin" + job["param_id"]
                or result.get("engine_version") != rules["engine"]["version_expected"]):
            continue
        bound = result.get("input_binding", {})
        if any(bound.get(k) != v or job.get(k) != v for k, v in current.items()):
            continue
        stages = [result.get("main", {}), result.get("cost2x", {})] + result.get("walk_forward", [])
        if len(stages) != 4 or any(s.get("exit_code") != 0 or s.get("timed_out") or s.get("resource_stop") for s in stages):
            continue
        m = result["main"].get("metrics", {})
        values = [m.get(k) for k in ("trades", "Absolute profit", "Profit factor", "Absolute drawdown")]
        if type(values[0]) is not int or not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            continue
        trades, profit, pf, dd = values
        if not (trades >= keep.get("min_trades", 20) and profit > keep.get("min_profit_total_abs_usdt", 0)
                and pf >= keep.get("min_profit_factor", 1.05) and dd <= keep.get("max_drawdown_abs_usdt", 50)):
            continue
        if not re.fullmatch(r"B\d+", job.get("batch_id", "")):
            raise ValueError("keep_source_batch_identity")
        batch = load(root / "freeze" / (job["batch_id"].lower().replace("b", "batch", 1) + ".json"))
        candidates = [c for c in batch["candidates"] if c.get("param_id") == job["param_id"]
                      and c.get("candidate_hash") == job["candidate_hash"]]
        if len(candidates) != 1:
            raise ValueError("keep_frozen_candidate_identity")
        source = candidates[0]
        text = render(source["frozen_row"], job["param_id"]).encode()
        strategy = root / ("strategies/qfthin_%s.py" % job["param_id"].lower())
        identity = digest(text)
        if (identity != file_hash(strategy) or identity != bound.get("strategy_sha256")
                or identity != job["strategy_sha256"] or identity != source["strategy_sha256"]):
            raise ValueError("keep_strategy_changed")
        options.append({"legacy_param_id": job["param_id"], "reuse_param_id": job["param_id"],
            "family": source["family"], "timerange": interval, "stage": "OOS",
            "row": source["frozen_row"], "source_is_item": job["item"],
            "source_is_result_sha256": file_hash(path), "source_is_candidate_hash": job["candidate_hash"],
            "timed_out_coverage": [s.get("timed_out", "UNKNOWN") for s in stages]})
    return options

def attempted_oos_semantics(root, attempted, jobs, interval):
    """A changed alias or whole-file tail must not replay the same OOS test."""
    params = {param for param, stage, window in attempted if stage == "OOS" and window == interval}
    params.update(j["param_id"] for j in jobs if j.get("stage") == "OOS" and j.get("timerange") == interval)
    result = set()
    for param in params:
        if not isinstance(param, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", param):
            raise ValueError("prior_oos_identity_unknown")
        path = Path(root) / ("strategies/qfthin_%s.py" % param.lower())
        if not path.is_file() or path.is_symlink():
            raise ValueError("prior_oos_strategy_unknown")
        result.add(semantic_hash(path.read_text(encoding="utf-8")))
    return result

def state_locked(root):
    state = load(Path(root) / "state/continuation.json", {})
    state.setdefault("supply", {"version": VERSION, "jobs": [], "last_batch": None})
    if state["supply"].get("version") != VERSION:
        raise ValueError("supply_state_version")
    return state

def _job_store():
    try:
        import closed_jobs_v1 as store
    except ModuleNotFoundError as error:
        if error.name != "closed_jobs_v1":
            raise
        from producer import closed_jobs_v1 as store
    return store


def save_state(root, state, *, allow_unsigned_queued=False):
    """Caller retains original core-write ownership; upload lock is try-only."""
    store = _job_store()
    with ExitStack() as stack:
        try:
            stack.enter_context(lock(Path(root)/"state/.core-result-upload.lock", wait=False))
        except BlockingIOError:
            eligible = None
        else:
            # The transport is written before the outbox attempt counter. Only
            # the research-only volume without a transport store proves this
            # is local queued work, even after an interrupted send elsewhere.
            if allow_unsigned_queued:
                try:
                    (Path(root) / "outbox/result_transports").lstat()
                except FileNotFoundError:
                    pass
                else:
                    allow_unsigned_queued = False

            def eligible(job):
                import result_delivery as delivery
                import contract_v1 as contract
                def receipt_validator(receipt, row):
                    policy = load(Path(root)/"freeze/result_delivery.json", {})
                    if type(policy) is not dict:
                        raise ValueError("receipt_producer_scope")
                    allowed = delivery._allowed_receipt_producers(policy.get("allowed_receipt_producers", []))
                    delivery.validate_receipt(receipt, row, allowed_receipt_producers=allowed)
                return store.accepted_light_result(root, job, process_alive=process_alive,
                    receipt_validator=receipt_validator, canonical_bytes=contract.canonical_bytes,
                    allow_unsigned_queued=allow_unsigned_queued)
        return store.save(root, state, atomic=atomic, exclusive=exclusive, eligible=eligible)

def _finish_intent(root, state):
    supply = state["supply"]
    intent = supply.get("pending_batch")
    if not intent:
        return
    held_cost = None
    for c in intent["batch"]["candidates"]:
        if c.get("cost_context"):
            import cost_application_runtime_v1 as Cost
            try:
                text = Cost.emit(root, c)
            except Cost.OriginalSourceUnavailable as exc:
                # Commit only the existing data-only, single-job intent as a
                # held reservation. Its exact original batch preserves the full
                # freeze; no execution, result, receipt or context re-key occurs.
                if (intent["batch"].get("generator") != "COST_ONLY_REEVALUATION_ORIGINAL_WRITER"
                        or intent["batch"].get("selection_rule") != "EXACT_FROZEN_TARGET_SENSITIVITY_NO_NEW_STRATEGY_NO_OOS"
                        or len(intent["batch"]["candidates"]) != 1 or len(intent["jobs"]) != 1
                        or {k:v for k,v in c.items() if k != "cost_freeze"} != intent["jobs"][0]
                        or c.get("status") != "RESERVED" or c.get("source_protocol") != "ROOT_SEAL_CONTROL_PIN_V3"
                        or c.get("batch_id") != "B%d" % intent["number"]
                        or c.get("batch_id") != intent["batch"].get("batch_id")
                        or any(j["candidate_hash"] == c["candidate_hash"] for j in supply["jobs"])):
                    raise ValueError("cost_hold_original_intent_required") from exc
                held_cost = dict(intent["jobs"][0], status="WAIT_HISTORY_BINDING",
                    cost_wait=Cost.source_wait(exc), observed_at=now())
                continue
            if digest(text) != c["strategy_sha256"]:
                raise ValueError("cost_original_strategy_changed")
            continue
        if "pair_context_id" in c or "pair_context_manifest_sha256" in c:
            import input_versions as I
            I.resolve(root, dict(c, stage="IS"))
        if c.get("historical_version"):
            import history_runtime as H
            text = H.source(root, c["historical_version"], c["candidate_hash"])
        else:
            text = render(c["frozen_row"], c["param_id"]).encode()
        if digest(text) != c["strategy_sha256"]:
            raise ValueError("intent_template_changed")
        exclusive(Path(root) / ("strategies/qfthin_%s.py" % c["param_id"].lower()), text)
    exclusive(Path(root) / ("freeze/batch%d.json" % intent["number"]), canonical(intent["batch"]) + b"\n")
    known = {j["candidate_hash"] for j in supply["jobs"]}
    for job in intent["jobs"]:
        if job["candidate_hash"] not in known:
            supply["jobs"].append(held_cost if held_cost is not None else job)
    supply["last_batch"] = intent["batch"]["batch_id"]
    supply.pop("pending_batch")
    save_state(root, state)

def replenish(root, *, parent_feedback=None, limit=3, identity=None, include_continuing=True):
    """Called by original loop; locked intent → frozen batch → original jobs."""
    root = Path(root)
    with lock(root / "state/.core-write.lock"):
        state = state_locked(root)
        _finish_intent(root, state)
        supply = state["supply"]
        if parent_feedback is not None:
            matched = [j for j in supply["jobs"] if j.get("parent_feedback") == parent_feedback]
            if matched:
                return matched
        pending = [j for j in supply["jobs"] if j["status"] in ("RESERVED", "STARTING", "RESEARCHING", "RESULT_READY")]
        if len(pending) >= 6:
            raise BlockingIOError("bounded_ready_queue_full")
        if len(pending) >= 1 and parent_feedback is None:
            return []
        specs, rules, sources = catalogue(root)
        data = data_identity(root, rules) if identity is None else identity
        attempted = legacy_attempts(root)
        seen = {j["candidate_hash"] for j in supply["jobs"]}
        oos_seen = None
        oos_unknown = False
        pair_options = {}
        def untried(catalog):
            options = {}
            for spec in catalog:
                row, interval, stage = spec["row"], spec["timerange"], spec["stage"]
                if stage == "OOS" and oos_unknown:
                    continue
                if "pair_context_id" in spec or "pair_context_manifest_sha256" in spec:
                    import input_versions as I
                    import historical_research_v1 as H
                    import pair_context_v1 as P
                    try:
                        context = I.resolve(root, spec)
                    except (ValueError, OSError, KeyError, TypeError) as error:
                        pair = spec.get("pair")
                        waits = state.setdefault("pair_context_wait", {})
                        if pair not in H.PAIRS[1:] or type(waits) is not dict or set(waits)-set(H.PAIRS[1:]):
                            raise ValueError("pair_context_wait_identity") from None
                        reason = str(error)
                        waits[pair] = {"state":"WAIT_PAIR_CONTEXT", "reason":reason if
                            re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", reason) else "PAIR_INPUT_CONTEXT_INVALID",
                            "error_type":type(error).__name__, "checked_at":now(), "owner":"producer.loop",
                            "release_condition":"restore this pair's exact frozen input context"}
                        continue
                    state.get("pair_context_wait", {}).pop(context["pair"], None)
                    param = spec.get("reuse_param_id") or spec["legacy_param_id"]
                    raw = render(row, param).encode()
                    meta = P.candidate_binding(spec, context, raw, supply=sys.modules[__name__], history=H)
                    prior = set()
                    for job in supply["jobs"]:
                        recorded = job.get("candidate_identity_key")
                        if recorded is not None:
                            if type(recorded) is not str or not re.fullmatch(r"[0-9a-f]{64}", recorded):
                                raise ValueError("pair_prior_candidate_identity_unknown")
                            prior.add(recorded)
                        semantic = job.get("mechanism_semantic_sha256")
                        if semantic is not None:
                            if type(semantic) is not str or not re.fullmatch(r"[0-9a-f]{64}", semantic):
                                raise ValueError("pair_prior_mechanism_unknown")
                            prior.add(H.candidate_identity_key(job.get("pair", H.PAIRS[0]), semantic))
                    key = meta["candidate_hash"]
                    if meta["candidate_identity_key"] not in prior and key not in seen and key not in options:
                        pair_options[key] = meta
                        options[key] = (spec, meta["binding"])
                    continue
                if spec.get("source_sha256") is not None:
                    param = spec.get("reuse_param_id") or spec["legacy_param_id"]
                    if digest(render(row, param).encode()) != spec["source_sha256"]:
                        raise ValueError("frozen_candidate_source_changed")
                if (spec["legacy_param_id"], stage, interval) in attempted:
                    continue
                sem = semantic_hash(render(row, "FrozenIdentity"))
                if stage == "OOS" and sem in (oos_seen or set()):
                    continue
                binding = {"strategy_semantic_sha256": sem, "stage": stage, "timerange": interval,
                           "data_sha256": data, "costs": rules["costs"], "evaluation": rules["keep_rules"],
                           "engine": rules["engine"]["version_expected"], "family": spec["family"]}
                key = digest(binding)
                if key in seen or key in options:
                    continue
                options[key] = (spec, binding)
            return options
        options = untried(specs)
        validation = False
        new_input = None
        config_hash = file_hash(root / "config/qfthin_bt.json")
        if not options:
            try:
                oos_seen = attempted_oos_semantics(root, attempted, supply["jobs"], rules["ranges"]["out_of_sample_reserved"])
            except (ValueError, OSError) as exc:
                # Unavailable/unsupported old syntax is unknown history, never
                # an empty identity set or a raw-file-hash replacement.
                oos_unknown = True
                reason = str(exc)
                state["oos_semantic_wait"] = {"state":"WAIT_OOS_SEMANTIC_EVIDENCE","source":"UNKNOWN",
                    "reason":reason if re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",reason) else "PRIOR_OOS_SEMANTIC_SOURCE_UNAVAILABLE",
                    "error_type":type(exc).__name__,"checked_at":now(),"next_check_seconds":60,
                    "release_condition":"restore supported exact prior OOS sources or review the legacy identity protocol"}
            else:
                state.pop("oos_semantic_wait", None)
                options = untried(keep_validation_options(root, state, rules, data))
            validation = bool(options)
            if validation and parent_feedback is None and unresolved_feedback(root):
                state.update(action="WAITING_FEEDBACK_BINDING", checked_at=now(),
                    wait_reason="An unresolved actual result owns the first legal OOS successor.",
                    release_condition="Original feedback poll reserves the unchanged-parameter OOS job",
                    next_check_utc=datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                    waiting_owner="producer.loop.SideWork")
                save_state(root, state)
                return []
        if not options:
            import input_versions as I
            new_input = I.current(root)
            if new_input:
                rules, data = new_input["rules"], new_input["data_sha256"]
                config_hash = file_hash(new_input["config_path"])
                interval = new_input["manifest"]["identity"]["timerange"]
                # The coordinate set remains B1..B9; only a verified unused input range is new.
                fresh_specs = [dict(spec, timerange=interval, input_version=new_input["input_version"])
                               for spec in specs]
                options = untried(fresh_specs)
                sources = dict(sources, new_input_manifest=file_hash(new_input["config_path"].parent/"MANIFEST.json"))
        # One coordinate from each family first; deterministic remainder thereafter.
        ordered = sorted(options, key=lambda key: (options[key][0]["family"], key))
        selected, families = [], set()
        for key in ordered:
            fam = options[key][0]["family"]
            if fam not in families:
                selected.append(key); families.add(fam)
        selected.extend(k for k in ordered if k not in selected)
        selected = selected[:max(1, min(limit, 3))]
        if not selected:
            try:
                import history_runtime as H
                historical = H.replenish_locked(root, state, parent_feedback=parent_feedback, limit=limit)
            except (ValueError, OSError, KeyError, ImportError) as exc:
                # One invalid historical branch must not stop original I/O or
                # silently clear its evidence. The existing loop retries later.
                state["historical_wait"] = {"state":"WAIT_HISTORY_BINDING","reason":str(exc),
                    "checked_at":now(),"next_check_seconds":60,"owner":"producer.loop"}
                historical = []
            if historical:
                return historical
            if not pending and parent_feedback is None and include_continuing:
                # A sealed historical experiment is not a permanent factory
                # budget. The continuing Owner scope permits the next distinct,
                # finite, predeclared development plan under this original lock.
                import continuing_plan as C
                try:
                    continuing_specs, continuing_rules, continuing_sources = C.options(root, state)
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    state["continuing_wait"] = {"reason": str(exc), "error": type(exc).__name__,
                        "checked_at": now(), "next_check_seconds": 30, "owner": "producer.loop"}
                    continuing_specs, continuing_rules, continuing_sources = [], {}, {}
                if continuing_specs:
                    rules = continuing_rules
                    data = data_identity(root, rules)
                    config_hash = file_hash(root / "config/qfthin_bt.json")
                    sources = continuing_sources
                    validation, new_input = False, None
                    options = untried(continuing_specs)
                    ordered = sorted(options, key=lambda key: (options[key][0]["family"], key))
                    selected, families = [], set()
                    for key in ordered:
                        fam = options[key][0]["family"]
                        if fam not in families:
                            selected.append(key); families.add(fam)
                    selected.extend(k for k in ordered if k not in selected)
                    selected = selected[:max(1, min(limit, 3))]
            if pending:
                # A feedback-specific wait is not a factory-wide idle event.
                # Existing jobs remain owned by the original loop; their RUN
                # projection must survive SideWork checking another lineage.
                save_state(root, state)
                return []
            if not selected:
                state.update(action="IDLE_FROZEN_RANGE_EXHAUSTED", checked_at=now(),
                    wait_reason="No untried frozen development mechanism or qualified unchanged holdout candidate.",
                    release_condition="New predeclared unseen mechanism or independently verified new input",
                    next_check_utc=datetime.fromtimestamp(time.time()+60, timezone.utc).isoformat().replace("+00:00", "Z"),
                    waiting_owner="producer.loop")
                save_state(root, state)
                return []
        numbers = [int(m[1]) for p in (root / "freeze").glob("batch*.json")
                   if (m := re.fullmatch(r"batch(\d+)\.json", p.name))]
        number = max(numbers + [9]) + 1
        item_numbers = [int(p.name) for p in (root / "items").iterdir() if p.is_dir() and p.name.isdigit()] if (root / "items").exists() else []
        item_numbers += [int(j["item"]) for j in supply["jobs"]]
        start = max(item_numbers + [0]) + 1
        candidates, jobs = [], []
        for offset, key in enumerate(selected):
            spec, binding = options[key]
            param = spec.get("reuse_param_id") or "R40" + {"trend":"T", "mean_reversion":"M", "breakout":"B"}[spec["family"]] + key[:12]
            text = render(spec["row"], param).encode()
            candidate = {"param_id": param, "strategy": "QFThin" + param, "family": spec["family"],
                "timerange": spec["timerange"], "candidate_hash": key, "binding": binding,
                "frozen_row": spec["row"], "strategy_sha256": digest(text),
                "legacy_coordinate_source": spec["legacy_param_id"]}
            lineage = {k: spec[k] for k in ("source_is_item", "source_is_result_sha256",
                       "source_is_candidate_hash", "timed_out_coverage", "input_version",
                       "continuing_plan_id", "research_purpose", "mechanism_semantic_sha256") if k in spec}
            if key in pair_options:
                meta = pair_options[key]
                lineage.update({k: meta["job_fields"][k] for k in
                    ("pair", "pair_context_id", "pair_context_manifest_sha256")})
                lineage["candidate_identity_key"] = meta["candidate_identity_key"]
            candidate.update(lineage)
            candidates.append(candidate)
            job = {"item": str(start+offset), "param_id": param, "stage": spec["stage"],
                "timerange": spec["timerange"], "candidate_hash": key, "batch_id": "B"+str(number),
                "status": "RESERVED", "reserved_at": now(), "strategy_sha256": digest(text),
                "data_sha256": binding["data_sha256"], "evaluation_sha256": digest(rules),
                "config_sha256": config_hash,
                "parent_feedback": parent_feedback, **lineage}
            if key in pair_options:
                job.update(pair_options[key]["job_fields"])
            jobs.append(job)
        batch = {"batch_id": "B"+str(number), "declared_before_execution": True,
                 "declared_at_utc": now(), "generator": VERSION, "parent_batch": supply["last_batch"] or "B9",
                 "parent_feedback": parent_feedback, "baseline_sources": sources,
                 "frozen_range": rules["ranges"]["out_of_sample_reserved" if validation else "in_sample"],
                 "selection_rule": "ORIGINAL_KEEP_TO_UNCHANGED_OOS" if validation else
                                   "R40_NEW_UNUSED_CLOSED_IS" if new_input else
                                   "R41_CONTINUING_PREDECLARED_DEVELOPMENT" if any(c.get("continuing_plan_id") for c in candidates)
                                   else "FROZEN_IS_UNTRIED",
                 "candidates": candidates,
                 "budget": {"single_job": True, "max_items_per_batch": len(candidates)}}
        supply["pending_batch"] = {"number": number, "batch": batch, "jobs": jobs}
        save_state(root, state)  # durable reservation before any emitted batch
        _finish_intent(root, state)
        return jobs

def update_job(root, key, **changes):
    with lock(Path(root) / "state/.core-write.lock"):
        state = state_locked(root)
        job = next(j for j in state["supply"]["jobs"] if j["candidate_hash"] == key)
        job.update(changes)
        save_state(root, state)
        return dict(job)

def jobs(root):
    with lock(Path(root) / "state/.core-write.lock"):
        state = state_locked(root); _finish_intent(root, state)
        return [dict(j) for j in state["supply"]["jobs"]]

def observe(root, **fields):
    with lock(Path(root) / "state/.core-write.lock"):
        state = state_locked(root); state.update(fields); save_state(root, state)

def observe_changed(root, **fields):
    """Persist a diagnostic change under the original writer lock."""
    with lock(Path(root) / "state/.core-write.lock"):
        state = state_locked(root)
        if any(k not in state or state[k] != value for k, value in fields.items()):
            state.update(fields)
            save_state(root, state)

def process_alive(pid, born):
    try:
        import psutil
        p = psutil.Process(pid)
        return abs(p.create_time() - born) < 0.01 and p.status() != psutil.STATUS_ZOMBIE
    except ImportError:
        return None
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        return None

# A dead unknown child isolates only its own candidate, but repeated deaths mean
# something systemic: at the third isolation inside 24 h every unknown job blocks
# again, so the queue stops for a human instead of burning candidates.
ISOLATION_WINDOW_S = 86400
ISOLATION_LIMIT = 3

def _child_gone(job):
    return (job.get("status") == "RECONCILE_REQUIRED" and bool(job.get("pid")) and bool(job.get("born"))
            and process_alive(job["pid"], job["born"]) is False)

def _isolation_book(state):
    book = state.get("research_isolations", [])
    if type(book) is not list or any(type(e) is not dict or type(e.get("candidate_hash")) is not str
                                     or type(e.get("at")) not in (int, float) for e in book):
        raise ValueError("research_isolation_book")
    return book

def isolation_stopped(state, now=None):
    now = time.time() if now is None else now
    return sum(now - e["at"] < ISOLATION_WINDOW_S for e in _isolation_book(state)) >= ISOLATION_LIMIT

def record_isolation(state, job, now=None):
    """Record a newly provable dead unknown job; return True when state changed."""
    if not _child_gone(job) or isolation_stopped(state, now):
        return False
    book = _isolation_book(state)
    if any(e["candidate_hash"] == job.get("candidate_hash") for e in book):
        return False
    state["research_isolations"] = book + [{"candidate_hash": job["candidate_hash"], "item": job.get("item"),
        "attempt_id": job.get("attempt_id"), "pid": job["pid"], "born": job["born"],
        "at": time.time() if now is None else now, "outcome": "UNKNOWN_UNCONFIRMED_NOT_RECOMPUTED"}]
    return True

def isolation_event(state, job):
    """The isolation recorded for this exact attempt (candidate, item, attempt, pid, born), or None.

    Attribution written on it stays tied to the event: a result for the same
    attempt that arrives later is appended to the ledger, not used to redo it."""
    for e in _isolation_book(state):
        if e["candidate_hash"] == job.get("candidate_hash") and all(
                e.get(k) == job.get(k) for k in ("item", "attempt_id", "pid", "born")):
            return e
    return None

def isolated(state, job, now=None, *, honor_stop=True):
    """True only for a recorded isolation whose child is still provably gone.

    honor_stop=False is for attribution that must stay stable once written."""
    if not _child_gone(job) or isolation_event(state, job) is None:
        return False
    return not (honor_stop and isolation_stopped(state, now))

def control(root):
    """A local finite pause configuration, not an executable command channel."""
    path = Path(root) / "state/research_control.json"
    try:
        value = load(path, {"schema_version": 1, "pause_new": False, "pause_upload": False})
    except (ValueError, OSError):
        value = None
    valid = (type(value) is dict and set(value) == {"schema_version", "pause_new", "pause_upload"}
             and type(value["schema_version"]) is int and value["schema_version"] == 1
             and type(value["pause_new"]) is bool and type(value["pause_upload"]) is bool)
    return value if valid else {"schema_version": 1, "pause_new": True, "pause_upload": True, "error": "invalid_control"}

def event_identity(row):
    if isinstance(row.get("event_id"), str) and row["event_id"]:
        return row["event_id"]
    if row.get("run_id") and row.get("result_type") and isinstance(row.get("sequence"), int):
        return digest([row["run_id"], row["result_type"], row["sequence"], row.get("revision", 0)])
    return None

