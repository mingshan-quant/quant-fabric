"""R40: finite supply inside the existing producer loop; no service or database.

Only the original IS interval and existing B1..B9 coordinates/subintervals are
used. Reserved OOS is never selected for tuning. State is an added namespace in
the original continuation.json; batch intent precedes exclusive publication.
"""
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time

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
    return json.loads(path.read_bytes())

def atomic(path, value):
    path = Path(path)
    raw = canonical(value) + b"\n"
    if len(raw) > MAX_STATE or path.is_symlink():
        raise ValueError("control_state_bound")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".core-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def append_once(path, value, identity_key, identity):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row.get(identity_key) == identity:
                    return False
    with path.open("ab") as out:
        out.write(canonical(value) + b"\n"); out.flush(); os.fsync(out.fileno())
    return True

def exclusive(path, raw):
    """Existing identical intent output is recovery, never overwrite B8/B9."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("exclusive_output_conflict:" + path.name)
        return
    # Atomic no-replace publication: a complete temporary inode is linked.
    fd, tmp = tempfile.mkstemp(prefix=".core-freeze-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError("exclusive_output_conflict:" + path.name)
    finally:
        os.unlink(tmp)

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
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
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
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            node.name = "FrozenStrategy"
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
                node.body = node.body[1:]
    return digest(ast.dump(tree, annotate_fields=True, include_attributes=False).encode())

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

def state_locked(root):
    state = load(Path(root) / "state/continuation.json", {})
    state.setdefault("supply", {"version": VERSION, "jobs": [], "last_batch": None})
    if state["supply"].get("version") != VERSION:
        raise ValueError("supply_state_version")
    return state

def save_state(root, state):
    atomic(Path(root) / "state/continuation.json", state)

def _finish_intent(root, state):
    supply = state["supply"]
    intent = supply.get("pending_batch")
    if not intent:
        return
    for c in intent["batch"]["candidates"]:
        text = render(c["frozen_row"], c["param_id"]).encode()
        if digest(text) != c["strategy_sha256"]:
            raise ValueError("intent_template_changed")
        exclusive(Path(root) / ("strategies/qfthin_%s.py" % c["param_id"].lower()), text)
    exclusive(Path(root) / ("freeze/batch%d.json" % intent["number"]), canonical(intent["batch"]) + b"\n")
    known = {j["candidate_hash"] for j in supply["jobs"]}
    for job in intent["jobs"]:
        if job["candidate_hash"] not in known:
            supply["jobs"].append(job)
    supply["last_batch"] = intent["batch"]["batch_id"]
    supply.pop("pending_batch")
    save_state(root, state)

def replenish(root, *, parent_feedback=None, limit=3, identity=None):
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
        options = {}
        for spec in specs:
            row, interval = spec["row"], spec["timerange"]
            if (spec["legacy_param_id"], "IS", interval) in attempted:
                continue
            sem = semantic_hash(render(row, "FrozenIdentity"))
            binding = {"strategy_semantic_sha256": sem, "stage": "IS", "timerange": interval,
                       "data_sha256": data, "costs": rules["costs"], "evaluation": rules["keep_rules"],
                       "engine": rules["engine"]["version_expected"], "family": spec["family"]}
            key = digest(binding)
            if key in seen or key in options:
                continue
            options[key] = (spec, binding)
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
            state.update(action="IDLE_FROZEN_RANGE_EXHAUSTED", checked_at=now(),
                wait_reason="Frozen IS coordinates/intervals already tried or reserved; no OOS tuning.",
                release_condition="Verified new frozen input/range version, or resource guard release",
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
            param = "R40" + {"trend":"T", "mean_reversion":"M", "breakout":"B"}[spec["family"]] + key[:12]
            text = render(spec["row"], param).encode()
            candidate = {"param_id": param, "strategy": "QFThin" + param, "family": spec["family"],
                "timerange": spec["timerange"], "candidate_hash": key, "binding": binding,
                "frozen_row": spec["row"], "strategy_sha256": digest(text),
                "legacy_coordinate_source": spec["legacy_param_id"]}
            candidates.append(candidate)
            jobs.append({"item": str(start+offset), "param_id": param, "stage": "IS",
                "timerange": spec["timerange"], "candidate_hash": key, "batch_id": "B"+str(number),
                "status": "RESERVED", "reserved_at": now(), "strategy_sha256": digest(text),
                "data_sha256": binding["data_sha256"], "evaluation_sha256": digest(rules),
                "config_sha256": file_hash(root / "config/qfthin_bt.json"),
                "parent_feedback": parent_feedback})
        batch = {"batch_id": "B"+str(number), "declared_before_execution": True,
                 "declared_at_utc": now(), "generator": VERSION, "parent_batch": supply["last_batch"] or "B9",
                 "parent_feedback": parent_feedback, "baseline_sources": sources,
                 "frozen_range": rules["ranges"]["in_sample"], "candidates": candidates,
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

