"""Opt-in protected observer storage for one finite v2 quote experiment.

No request, service, cron, order, v1 result or research mutation. The existing
observer supplies its SAME HTTP response and verified native snapshot. Missing
units stay UNKNOWN unless separate protected native/source evidence verifies
price-only authority. Config cannot assert units. Amount remains UNKNOWN.
All writes are inside the fixed control branch, after the original risk gate.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat
from producer import cost_quote_window_v2 as Q

CONFIG = "cost_quote_v2_config.json"
STORE = "cost_quote_v2"
MAX_CONFIG = 8192
MAX_RAW = 50000
MAX_SAMPLE = 4096
MAX_EVENT = 50000  # Full bounded selection inventory remains in this original.
MAX_LATEST = 32768
MAX_TOTAL = 14 * 1024 * 1024
MAX_WINDOWS, MAX_SAMPLES, MAX_EVENTS = 2, 256, 32
HEX = re.compile(r"[0-9a-f]{64}\Z")
PARTS = {"raw": (MAX_RAW, MAX_SAMPLES, ".bin"),
         "samples": (MAX_SAMPLE, MAX_SAMPLES, ".json"),
         "events": (MAX_EVENT, MAX_EVENTS, ".json"),
         "conflicts": (MAX_EVENT, MAX_EVENTS, ".json"),
         "latest": (MAX_LATEST, MAX_EVENTS, ".json")}

class CostError(ValueError):
    pass

def need(ok, reason):
    if not ok:
        raise CostError("cost_quote_store_" + reason)

def utc_epoch_ns(value):
    """Exact UTC microseconds to nanoseconds; never float timestamp math."""
    delta = value.astimezone(timezone.utc) - datetime(1970,1,1,tzinfo=timezone.utc)
    return ((delta.days*86400 + delta.seconds)*1_000_000 + delta.microseconds)*1000


def encoded(value):
    return Q.canonical(value) + b"\n"

def checked(path, uid, *, directory=False):
    need(not path.is_symlink(), "symlink")
    s = path.lstat()
    need(s.st_uid == uid and not s.st_mode & 0o022
         and (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1),
         "owner_or_type")
    return s

def read_raw(path, uid, limit):
    before = checked(path, uid)
    need(0 < before.st_size <= limit, "read_bound")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        opened = os.fstat(fd)
        need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) ==
             (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns), "read_changed")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        after = checked(path, uid)
        need(len(raw) == opened.st_size and len(raw) <= limit
             and (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns) ==
                 (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)
             and os.fstat(fd).st_mtime_ns == opened.st_mtime_ns, "read_changed")
        return raw
    finally:
        os.close(fd)

def read_json(path, uid, limit):
    raw = read_raw(path, uid, limit)
    def pairs(items):
        out = {}
        for k,v in items:
            need(k not in out, "duplicate_key")
            out[k] = v
        return out
    value = json.loads(raw, object_pairs_hook=pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(CostError("cost_quote_store_nonfinite")))
    need(encoded(value) == raw, "canonical")
    return value, raw

def read_event(path,uid):
    event,raw = read_json(path,uid,MAX_EVENT)
    need(type(event) is dict and set(event)=={"schema_version","kind","window","selection","reference","source_body_sha256"},"event_shape")
    body={k:v for k,v in event.items() if k!="source_body_sha256"}
    need(event["source_body_sha256"]==Q.raw_hash(Q.canonical(body)),"event_checksum")
    return event,raw

def _mkdir(path, uid):
    if not path.exists():
        path.mkdir(mode=0o700)
    checked(path, uid, directory=True)

def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def configuration(base, run, *, require_pairs=True):
    base = Path(base).resolve(strict=True)
    control = base / "control"
    uid = control.lstat().st_uid
    checked(control, uid, directory=True)
    cfg = control / CONFIG
    if not cfg.exists():
        need(not cfg.is_symlink(), "config_symlink")
        return None
    value, raw = read_json(cfg, uid, MAX_CONFIG)
    original_keys = {"schema_version","enabled","window","units"}
    need(type(value) is dict and set(value) in (original_keys, original_keys | {"decision_rule_sha256"})
         and type(value["schema_version"]) is int and value["schema_version"] == 2
         and type(value["enabled"]) is bool and value["units"] is None, "config")
    if "decision_rule_sha256" in value:
        need(type(value["decision_rule_sha256"]) is str and HEX.fullmatch(value["decision_rule_sha256"]),"config_rule_hash")
    if not value["enabled"]:
        return None
    w = Q._window(value["window"])
    # Filesystem witness is local protected-config evidence, not a market clock
    # or a signed source. A late-created policy cannot authorize old fills.
    if "decision_rule_sha256" in value:
        # Only the new Rule experiment adds physical creation/change custody;
        # original four-key configurations retain their exact prior semantics.
        custody = cfg.stat()
        frozen_ns = utc_epoch_ns(Q.stamp(w["frozen_at"]))
        start_ns = utc_epoch_ns(Q.stamp(w["starts_at"]))
        need(frozen_ns <= custody.st_mtime_ns < start_ns
             and frozen_ns <= custody.st_ctime_ns < start_ns,"config_rule_not_physically_pre_window")
    else:
        written = datetime.fromtimestamp(cfg.stat().st_mtime, timezone.utc)
        need(Q.stamp(w["frozen_at"]) <= written <= Q.stamp(w["starts_at"]), "config_not_future_frozen")
    need(run.get("mode") == "DRYRUN" and all(w[k] == run.get(k) for k in
        ("run_id","package_sha256","strategy_class")), "run_binding")
    if require_pairs:
        need(type(run.get("pairs")) is list and w["pair"] in run["pairs"], "run_pair_binding")
    return base, uid, value, raw

class Observer:
    def __init__(self, base, run, clock=None, *, projection=False):
        cfg = configuration(base, run, require_pairs=not projection)
        need(cfg is not None, "not_enabled")
        self.base,self.uid,self.config,self.config_raw = cfg
        self.run = dict(run)
        self.projection = projection
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.root = self.base / "control" / STORE
        self.policy = self.config["window"]["policy_sha256"]
        self.window_dir = self.root / self.policy

    @contextmanager
    def locked(self):
        need(not self.projection and os.geteuid() == self.uid, "writer_owner")
        path = self.base / "control/cost_quote_v2.lock"
        fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os,"O_NOFOLLOW",0), 0o600)
        try:
            st = os.fstat(fd)
            need(stat.S_ISREG(st.st_mode) and st.st_uid == self.uid and st.st_nlink == 1
                 and not st.st_mode & 0o077, "lock_boundary")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # The config is immutable for this observer object and checked again
            # before every transaction, not silently rebound to a new window.
            current = configuration(self.base, self.run)
            need(current is not None and current[3] == self.config_raw, "config_changed")
            _mkdir(self.root,self.uid)
            self.inventory()
            if not self.window_dir.exists():
                need(len(list(self.root.iterdir())) < MAX_WINDOWS, "window_capacity")
            _mkdir(self.window_dir,self.uid)
            for name in PARTS:
                _mkdir(self.window_dir/name,self.uid)
            self.write(self.window_dir/"policy.json",self.config_raw,MAX_CONFIG,immutable=True)
            yield
        finally:
            os.close(fd)

    def inventory(self):
        if not self.root.exists():
            return 0, {name:0 for name in PARTS}
        checked(self.root,self.uid,directory=True)
        windows = list(self.root.iterdir())
        need(len(windows) <= MAX_WINDOWS, "window_capacity")
        total, counts = 0, {name:0 for name in PARTS}
        for window in windows:
            need(HEX.fullmatch(window.name), "window_name")
            checked(window,self.uid,directory=True)
            for path in window.iterdir():
                if path.name in ("policy.json", "policy.json.tmp"):
                    s = checked(path,self.uid); need(s.st_size <= MAX_CONFIG,"policy_bound");total += s.st_size
                    continue
                if path.name in ("seal.json", "seal.json.tmp"):
                    from executor.cost_window_seal_v1 import MAX_SEAL
                    s = checked(path,self.uid); need(0 < s.st_size <= MAX_SEAL,"seal_bound");total += s.st_size
                    continue
                need(path.name in PARTS,"partition")
                checked(path,self.uid,directory=True)
                limit,count,suffix = PARTS[path.name]
                files = list(path.iterdir())
                # Temporary+published forms are one logical target slot; BOTH
                # byte lengths below still count toward the physical peak.
                slots = {item.name[:-4] if item.name.endswith(".tmp") else item.name for item in files}
                counts[path.name] += len(slots)
                need(counts[path.name] <= count,"partition_capacity")
                for item in files:
                    name = item.name[:-4] if item.name.endswith(".tmp") else item.name
                    need(name.endswith(suffix) and HEX.fullmatch(name[:-len(suffix)]),"file_name")
                    s = checked(item,self.uid);need(0 < s.st_size <= limit,"file_bound");total += s.st_size
        need(total <= MAX_TOTAL,"total_capacity")
        return total,counts

    def write(self,path,raw,limit,*,immutable):
        need(type(raw) is bytes and 0 < len(raw) <= limit,"write_bound")
        if path.exists():
            old = read_raw(path,self.uid,limit)
            if immutable:
                need(old == raw,"immutable_conflict")
                return
            if old == raw:
                return
        # Identical immutable reads above may resume normal observation;
        # a seal permits no changed/new cost bytes, including pending writes.
        need(not (self.window_dir/"seal.json").exists(),"sealed_window_no_writes")
        total,counts = self.inventory()
        target = path.with_name(path.name+".tmp")
        pending = target.exists()
        if pending:
            need(read_raw(target,self.uid,limit) == raw,"interrupted_temporary_mismatch")
        # A complete same-target temporary is already physically present AND
        # owns its logical slot. Resume only its exact bytes; no second budget.
        need(total + (0 if pending else len(raw)) <= MAX_TOTAL,"total_capacity")
        if path.parent.name in PARTS and not path.exists() and not pending:
            need(counts[path.parent.name] < PARTS[path.parent.name][1],"partition_capacity")
            if path.parent.name in ("events","conflicts"):
                need(counts["events"] + counts["conflicts"] < MAX_EVENTS,"reference_capacity")
        # A complete inode is published only by rename under the SAME writer
        # flock. Unpublished .tmp bytes remain counted and never become evidence.
        if not pending:
            fd = os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
            try:
                with os.fdopen(fd,"wb",closefd=False) as stream:
                    stream.write(raw);stream.flush();os.fsync(fd)
            finally: os.close(fd)
        if immutable: need(not path.exists(),"immutable_race")
        os.replace(target,path)
        _sync_dir(path.parent)

    def capture(self,pair,raw,request_started_at,received_at):
        if pair != self.config["window"]["body"]["pair"]:
            return
        sample = Q.capture_existing_response(raw=raw,window=self.config["window"],
            request_started_at=request_started_at,received_at=received_at)
        with self.locked():
            need(not (self.window_dir/"seal.json").exists(),"sealed_window_no_capture")
            self.write(self.window_dir/"raw"/(Q.raw_hash(raw)+".bin"),raw,MAX_RAW,immutable=True)
            self.write(self.window_dir/"samples"/(sample["sample_sha256"]+".json"),
                       encoded(sample),MAX_SAMPLE,immutable=True)

    def samples(self):
        rows = []
        for p in sorted((self.window_dir/"samples").iterdir()):
            if p.name.endswith(".tmp"): continue  # Unpublished, counted, never ACKed.
            sample,_ = read_json(p,self.uid,MAX_SAMPLE)
            need(sample["sample_sha256"] == p.stem,"sample_name")
            raw = read_raw(self.window_dir/"raw"/(sample["body"]["raw_sha256"]+".bin"),self.uid,MAX_RAW)
            Q._sample(sample,raw,self.config["window"])
            rows.append({"sample":sample,"raw":raw})
        return rows

    def observe(self,snapshot,snapshot_at):
        if Q.stamp(snapshot_at) > Q.stamp(self.config["window"]["body"]["ends_at"]) + timedelta(seconds=20):
            # The new source seal is explicitly opted in by the fixed Rule.
            # Existing ended windows without one retain their exact old path.
            if "decision_rule_sha256" in self.config:
                from executor.cost_window_seal_v1 import finalize
                return finalize(self,snapshot,snapshot_at)
            return {"state":"WAIT_WINDOW_ENDED_IMMUTABLE_SOURCES_RETAINED","received":0}
        tables = {k:snapshot[k] for k in ("trades","orders")}
        need(all(type(tables[k]) is list and len(tables[k]) <= 256 for k in tables),"native_bound")
        need(snapshot.get("snapshot_sha256") == Q.raw_hash(Q.canonical(tables)),"native_hash")
        received,conflicts,failed = 0,0,0
        with self.locked():
            need(not (self.window_dir/"seal.json").exists(),"sealed_window_no_observe")
            from producer import cost_quote_units_v2 as U
            unit_source = U.load_price_only_units(self.base,self.run,self.config["window"])
            units = None if unit_source is None else unit_source["units"]
            unit_evidence = None if unit_source is None else unit_source["provenance"]
            if unit_evidence is not None:
                need(U.validate_summary(unit_evidence,self.run,self.config["window"]) == units,
                     "unit_evidence")
            rows = self.samples()
            if not rows: return {"state":"WAIT_NO_CAUSAL_SAMPLE","received":0}
            by_trade = {t["id"]:t for t in tables["trades"]}
            need(len(by_trade) == len(tables["trades"]),"native_duplicate")
            for order in tables["orders"]:
                try:
                    trade = by_trade[order["ft_trade_id"]]
                    selection = Q.freeze_asof_selection(window=self.config["window"],samples=rows,
                        order=order,trade=trade,units=units)
                    chosen = selection["body"]["selected_quote"]
                    matched = next(r for r in rows if Q._selected_quote(r["sample"]["body"]) == chosen)
                    ref = Q.bind_fill(window=self.config["window"],sample=matched["sample"],raw=matched["raw"],
                        selection=selection,order=order,trade=trade,units=units,
                        native_snapshot_sha256=snapshot["snapshot_sha256"],snapshot_at=snapshot_at)
                    if unit_evidence is not None:
                        ref["evidence"]["unit_evidence"] = unit_evidence
                    key = ref["cost_sample_key"].removeprefix("cost-order-")
                    path = self.window_dir/"events"/(key+".json")
                    event = {"schema_version":2,"kind":"ROOT_COST_REFERENCE_SOURCE_V2",
                        "window":self.config["window"],"selection":selection,"reference":ref}
                    event["source_body_sha256"] = Q.raw_hash(Q.canonical(event))
                    if path.exists():
                        first,_ = read_event(path,self.uid)
                        classified = Q.classify_reference(first["reference"],ref)
                        if classified["state"] != "SAME_ECONOMIC_SAMPLE":
                            self.write(self.window_dir/"conflicts"/(ref["reference_id"].removeprefix("cost-ref-")+".json"),
                                       encoded(event),MAX_EVENT,immutable=True)
                            conflicts += 1
                        else:
                            self.write(self.window_dir/"latest"/(key+".json"),encoded(ref["evidence"]),MAX_LATEST,immutable=False)
                    else:
                        self.write(path,encoded(event),MAX_EVENT,immutable=True)
                        received += 1
                except (ValueError,KeyError,TypeError,StopIteration,OSError):
                    failed += 1  # One malformed/capped cost must not starve another.
        return {"state":"SOURCE_ONLY_NOT_APPLIED","received":received,"conflicts":conflicts,"failed":failed}

def open_observer(base,run,clock=None):
    return None if configuration(base,run) is None else Observer(base,run,clock)

