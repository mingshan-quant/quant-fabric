"""Read-only live probe for a dedicated three-minute Hermes no_agent job.

Only the separate, pre-provisioned continuity directory is writable. No job
installation, trading calls, direct sends, or implicit reset on ledger loss.
"""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import time

BASE = Path("/opt/quant-fabric")
SWITCH = BASE / "09_configs/research_executor_v1/live_switch.json"
LIVE = BASE / "14_ledgers/research_live_consumer_v1"
PRIVATE = BASE / "14_ledgers/live_continuity_v1"
HERMES = BASE / "09_configs/hermes"
CPU = Path("/sys/fs/cgroup/cpu/system.slice")
PROC = Path("/proc")
SUPERVISOR = "qf-native-supervisor.service"


def require(value):
    if not value:
        raise ValueError("unverified continuity evidence")


def stamp(value):
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(at.tzinfo is not None)
    return at.timestamp()


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def read(path, uid=0, mode=0o600):
    # Do not follow worker-controlled directory links, including swaps
    # between validation and open. Only the final descriptor is trusted.
    require(path.is_absolute() and ".." not in path.parts)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open("/", flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == uid
                and stat.S_IMODE(info.st_mode) == mode and info.st_nlink == 1)
        data = stream.read(262145)
        require(len(data) <= 262144 and info.st_size == len(data))
        return json.loads(data, object_pairs_hook=unique)


def ticks(pid):
    fields = (PROC / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
    require(fields[0] not in ("Z", "X"))
    return int(fields[19])


def unit(name):
    fields = "MainPID,ActiveState,SubState,LoadState,ControlGroup,InvocationID,Job"
    raw = subprocess.check_output(
        ["/usr/bin/systemctl", "show", name, "-p", fields], text=True,
        timeout=3, stderr=subprocess.DEVNULL, env={"LC_ALL": "C", "PATH": "/usr/bin"})
    data = unique([line.split("=", 1) for line in raw.splitlines()])
    require(set(data) == set(fields.split(",")) and not data["Job"])
    pid = int(data["MainPID"])
    if data["ActiveState"] in ("inactive", "failed"):
        require(pid == 0 and data["LoadState"] in ("loaded", "not-found")
                and data["SubState"] in ("dead", "failed"))
        return [False, data["ActiveState"], data["InvocationID"]]
    require(data["LoadState"] == "loaded" and data["ActiveState"] == "active"
            and data["SubState"] == "running" and pid > 0
            and data["ControlGroup"] == "/system.slice/" + name
            and re.fullmatch("[0-9a-f]{32}", data["InvocationID"]))
    return [True, data["InvocationID"], pid, ticks(pid)]


def worker(name, pid, start):
    members = (CPU / name / "cgroup.procs").read_text().split()
    found = []
    for host in members:
        try:
            if ticks(host) != start:
                continue
            lines = (PROC / host / "status").read_text().splitlines()
            ids = [line.split()[1:] for line in lines if line.startswith("Uid:")]
            ns = [int(line.split()[-1]) for line in lines if line.startswith("NSpid:")]
            if ns == [pid] and ids == [["65532"] * 4] and ticks(host) == start:
                found.append(host)
        except FileNotFoundError:
            continue
    require(len(found) == 1)
    return found[0]


def sample():
    sw = read(SWITCH)
    require(sw["schema_version"] == 1 and type(sw["enabled"]) is bool
            and type(sw["manage_existing"]) is bool)
    mode = (sw["phase"], sw["enabled"], sw["manage_existing"])
    if mode == ("OFF", False, False):
        require(read(SWITCH) == sw)
        return {"state": "PAUSED"}
    require(mode in (("ON", True, True), ("OFF_MANAGING", False, True)))
    run, package = sw["run_id"], sw["package_sha256"]
    require(re.fullmatch("live-[0-9a-f]{32}", run) and re.fullmatch("[0-9a-f]{64}", package))
    root = LIVE / package
    child = "qf-native-" + run + ".service"
    before = [unit(SUPERVISOR), unit(child)]
    gate = read(root / "control/entry_gate.json", mode=0o444)
    require(gate["run_id"] == run and gate["package_sha256"] == package
            and gate["schema_version"] == 1)
    issued, expires = stamp(gate["observed_at"]), stamp(gate["valid_until"])
    require(0 < expires - issued <= 15)
    generation = [digest(sw), before]
    version = [issued]
    if all(item[0] for item in before):
        loaded = read(root / "state/loaded_runtime.json", 65532)
        beat = read(root / "state/guardian_heartbeat.json", 65532)
        require(loaded["package_sha256"] == package and loaded["dry_run"] is False
                and loaded["run_id"] == beat["run_id"] == run)
        for key in ("pid", "process_start_ticks"):
            require(type(loaded[key]) is type(beat[key]) is int and loaded[key] == beat[key] > 0)
        host = worker(child, loaded["pid"], loaded["process_start_ticks"])
        generation.extend([host, digest(loaded)])
        version.append(stamp(beat["at"]))
    require(before == [unit(SUPERVISOR), unit(child)] and read(SWITCH) == sw)
    now = time.time()
    require(issued <= now)
    if len(version) == 2:
        require(version[1] <= now)
        stale = []
        if now >= expires:
            stale.append("gate expired")
        if now - version[1] > 30:
            stale.append("heartbeat stale")
        if stale:
            return {"state": "UNKNOWN", "problem": ", ".join(stale)}
        state = "UP"
    else:
        # Only assert a service interruption, never infer that all positions
        # are flat, or that the child has stopped, from a missing supervisor.
        require(expires <= now and read(root / "control/entry_gate.json", mode=0o444) == gate)
        state = "DOWN"
    return dict(state=state, scope=digest([run, package]), identity=digest(generation),
                version=version, missing=sum(1 << i for i, item in enumerate(before) if not item[0]))


def observe():
    try:
        point = sample()
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError,
            OverflowError, RuntimeError, subprocess.SubprocessError):
        point = {"state": "UNKNOWN"}
    return dict(point, at=time.time(), mono=time.monotonic(),
                boot=(PROC / "sys/kernel/random/boot_id").read_text().strip())


def transition(previous, point, opened):
    if not previous or point["state"] not in ("DOWN", "UP"):
        return None
    if any(previous.get(k) != point[k] for k in ("boot", "state", "scope", "identity")):
        return None
    elapsed = point["mono"] - previous["mono"]
    if not (120 <= elapsed <= 240 and abs(point["at"] - previous["at"] - elapsed) <= 5):
        return None
    if point["state"] == "DOWN" and not opened:
        return "OPEN"
    if point["state"] == "DOWN" and opened and point["missing"] == 3 and opened[0][1] != 3:
        return "WORSENED"
    if point["state"] == "UP" and opened and all(
            a < b for a, b in zip(previous["version"], point["version"], strict=True)):
        return "RECOVERY"
    return None


def reader(name, *, timeout=2):
    path = HERMES / "cron" / name
    info = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
            and info.st_uid == 0 and not info.st_mode & 0o022)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=timeout)
    db.execute("PRAGMA query_only=ON")
    return db


def execution(job):
    parent = os.getppid()
    with closing(reader("executions.db")) as db:
        rows = db.execute(
            """SELECT id,pid,process_started_at,started_at,scheduled_instant FROM executions
               WHERE job_id=? AND source='builtin' AND status='running'
               AND finished_at IS NULL AND handoff_pending=0""", (job,)).fetchall()
    require(len(rows) == 1)
    eid, pid, start, started, slot = rows[0]
    require(re.fullmatch("[0-9a-f]{32}", eid) and pid == parent and ticks(pid) == start
            and stamp(slot) <= stamp(started) <= time.time() < stamp(slot) + 60)
    return eid


RECEIPT_BATCH = 16


def receipts(job, eids):
    """Read each shared store once. No lock wait or per-incident timeout."""
    require(0 < len(eids) <= RECEIPT_BATCH)
    marks = ",".join("?" for _ in eids)
    deadline = time.monotonic() + 0.25

    def grouped(name, sql, args):
        # Cooperative VM budget for both indexed reads together, not a bound
        # on OS I/O. Keep execution()'s separate ownership check unchanged.
        require(time.monotonic() < deadline)
        with closing(reader(name, timeout=0)) as db:
            db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            grouped_rows = {row[0]: row[1:] for row in db.execute(sql, args)}
        require(time.monotonic() < deadline)
        return grouped_rows

    executions = grouped("executions.db",
        f"""SELECT id,count(*),min(delivery_outcome) FROM executions
            WHERE job_id=? AND id IN ({marks}) AND source='builtin'
            AND status='completed' AND finished_at IS NOT NULL GROUP BY id""", (job, *eids))
    deliveries = grouped("deliveries.db",
        f"""SELECT execution_id,count(*),min(status),min(for_failure),min(finished_at IS NOT NULL)
            FROM deliveries WHERE execution_id IN ({marks}) GROUP BY execution_id""", eids)
    outcomes = {}
    for eid in eids:
        result, sends = executions.get(eid), deliveries.get(eid)
        if result == (1, "delivered") and sends == (1, "delivered", 0, 1):
            outcomes[eid] = "ACK"
        elif (result == (1, "failed") and sends == (1, "failed", 0, 1)) or (
                result == (1, "not_configured") and sends is None):
            outcomes[eid] = "RETRY"
        else:
            outcomes[eid] = "UNRESOLVED"
    return outcomes


# Provision this schema once, offline, before enabling a reviewed job. An
# absent or damaged database must not silently create a second event history.
LEGACY_PENDING = "CREATE UNIQUE INDEX pending ON attempts((1)) WHERE outcome IS NULL"
INCIDENT_PENDING = "CREATE UNIQUE INDEX pending ON attempts(incident) WHERE outcome IS NULL"
SCAN = """CREATE TABLE IF NOT EXISTS receipt_scan(
          singleton INTEGER PRIMARY KEY CHECK(singleton=1), after_incident TEXT NOT NULL)"""
HISTORY = "CREATE INDEX IF NOT EXISTS event_attempts ON attempts(incident,kind)"
SCHEMA = """
CREATE TABLE observations(eid TEXT PRIMARY KEY, point TEXT NOT NULL);
CREATE TABLE events(incident TEXT, kind TEXT, scope TEXT, at REAL, missing INTEGER,
                    delivered INTEGER DEFAULT 0,
                    PRIMARY KEY (incident,kind));
CREATE TABLE attempts(eid TEXT PRIMARY KEY, incident TEXT, kind TEXT, outcome TEXT);
""" + INCIDENT_PENDING + ";" + SCAN + ";" + HISTORY + ";"


def set_pending_index(db, *, legacy):
    """Offline only, with the job paused. Never rewrite events or attempts.

    If several receipts are outstanding, restoring the singleton index raises
    IntegrityError and rolls back the swap. Resolve receipts before downgrading.
    """
    require(not db.in_transaction and type(legacy) is bool)
    target = LEGACY_PENDING if legacy else INCIDENT_PENDING
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name='pending'").fetchone()
        require(current and current[0] in (LEGACY_PENDING, INCIDENT_PENDING))
        if current[0] != target:
            db.execute("DROP INDEX pending")
            db.execute(target)
        if not legacy:
            # Also provision an existing incident-index ledger from the first
            # candidate. A rollback leaves the cursor intact for a later resume.
            db.execute(SCAN)
            db.execute(HISTORY)


def record(db, eid, point):
    prior = db.execute("SELECT point FROM observations ORDER BY rowid DESC LIMIT 1").fetchone()
    db.execute("INSERT INTO observations VALUES(?,?)", (eid, json.dumps(point)))
    if point["state"] not in ("DOWN", "UP"):
        return
    scope = point["scope"]
    opened = db.execute(
        """SELECT incident,max(missing) FROM events WHERE scope=?
           GROUP BY incident HAVING sum(kind='RECOVERY')=0""", (scope,)).fetchall()
    require(len(opened) <= 1)
    kind = transition(json.loads(prior[0]) if prior else None, point, opened)
    if kind:
        incident = opened[0][0] if opened else digest([scope, eid])
        db.execute("INSERT INTO events(incident,kind,scope,at,missing) VALUES(?,?,?,?,?)",
                   (incident, kind, scope, point["at"], point["missing"]))


def recheck_pending(db, job):
    """One rotating batch in the caller's transaction, without any new sends."""
    require(db.in_transaction)
    cursor = db.execute("SELECT after_incident FROM receipt_scan WHERE singleton=1").fetchone()
    after = cursor[0] if cursor else ""
    # Seek on the unique per-incident index. Wrap at most once. Even while
    # every tick adds one new attempt, each sweep advances by up to 16.
    query = "SELECT eid,incident,kind FROM attempts WHERE outcome IS NULL AND incident"
    pending = db.execute(query + ">? ORDER BY incident LIMIT ?", (after, RECEIPT_BATCH)).fetchall()
    if cursor and len(pending) < RECEIPT_BATCH:
        pending += db.execute(query + "<=? ORDER BY incident LIMIT ?",
                              (after, RECEIPT_BATCH - len(pending))).fetchall()
    if not pending:
        return
    db.execute("INSERT OR REPLACE INTO receipt_scan VALUES(1,?)", (pending[-1][1],))
    try:
        outcomes = receipts(job, [row[0] for row in pending])
    except (OSError, ValueError, sqlite3.Error):
        # Advance the scan even during a shared outage. Keep all ambiguous
        # attempts pending, and still allow an independent incident to open.
        return
    for last, incident, kind in pending:
        outcome = outcomes.get(last)
        if outcome not in ("ACK", "RETRY"):
            continue
        db.execute("UPDATE attempts SET outcome=? WHERE eid=?", (outcome, last))
        if outcome == "ACK":
            db.execute("UPDATE events SET delivered=1 WHERE incident=? AND kind=?", (incident, kind))


def dispatch(db, job, eid):
    recheck_pending(db, job)
    # Only each incident's oldest undelivered event can run. An ambiguous
    # attempt holds that incident. First sends precede retries, then rotate
    # confirmed failures by oldest attempt, still returning one message per job.
    row = db.execute(
        """SELECT e.incident,e.kind,e.at,e.missing FROM events e
           WHERE e.delivered=0
             AND NOT EXISTS (SELECT 1 FROM attempts a
                             WHERE a.incident=e.incident AND a.outcome IS NULL)
             AND NOT EXISTS (SELECT 1 FROM events prior WHERE prior.incident=e.incident
                             AND prior.delivered=0 AND prior.rowid<e.rowid)
           ORDER BY (SELECT max(a.rowid) FROM attempts a
                     WHERE a.incident=e.incident AND a.kind=e.kind), e.rowid
           LIMIT 1""").fetchone()
    if not row:
        return None if db.execute("SELECT 1 FROM attempts WHERE outcome IS NULL LIMIT 1").fetchone() else ""
    incident, kind, at, missing = row
    db.execute("INSERT INTO attempts(eid,incident,kind) VALUES(?,?,?)", (eid, incident, kind))
    label = "连续两次运行正常且门禁与心跳推进"
    if kind != "RECOVERY":
        unit_name = {1: "主管", 2: "执行", 3: "主管和执行"}[missing]
        label = f"连续两次{unit_name}服务中断且门禁过期"
    when = datetime.fromtimestamp(at, timezone.utc).isoformat()
    return f"QF #1167 {kind} {when} {label}，事件 {incident}"


class ProbeFailure(RuntimeError):
    """Stable, non-sensitive reasons for Hermes incident grouping."""


def step(db, job, eid):
    # Commit the attempt before returning any stdout to Hermes. Across a
    # crash with ambiguous delivery, retain that incident's pending attempt.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM observations WHERE eid=?", (eid,)).fetchone():
            return ""
        point = observe()
        record(db, eid, point)
        message = dispatch(db, job, eid)
    # Raise only after the observation and pending attempt have committed.
    # Hermes groups equal error prefixes. Never include timestamps or raw exceptions.
    if not message:
        problems = []
        if point["state"] == "UNKNOWN":
            problems.append(point.get("problem", "observation unverified"))
        if message is None:
            problems.append("delivery unverified")
        if problems:
            raise ProbeFailure("QF #1167 " + ", ".join(problems))
    return message


def check_binding(config, jobs, script):
    """Check the proposed enabled jobs before activation and again at execution."""
    job = config["job_id"]
    require(re.fullmatch("[0-9a-f]{12}", job))
    matches = [j for j in jobs if j["id"] == job]
    require(len(matches) == 1)
    spec = matches[0]
    script = script.resolve(strict=True)
    scripts = HERMES / "scripts"
    relative = str(script.relative_to(scripts))
    # Hermes expands and resolves both absolute and relative script names.
    active = [(scripts / Path(j["script"]).expanduser()).resolve() for j in jobs
              if j.get("enabled") and j.get("script")]
    # A failure override takes precedence over deliver. A missing or non-push
    # origin can silently select a different home channel in Hermes.
    origin = spec.get("origin")
    require(spec.get("deliver") == "origin" and spec.get("failure_deliver") is None
            and isinstance(origin, dict))
    platform, chat = origin.get("platform"), origin.get("chat_id")
    require(isinstance(platform, str) and platform.strip().lower() not in ("", "api_server", "local")
            and type(chat) in (str, int) and chat and str(chat).strip())
    require(spec["script"] == relative and spec["no_agent"] is True and spec["enabled"] is True
            and active.count(script) == 1
            and spec["schedule"]["kind"] == "cron" and spec["schedule"]["expr"] == "*/3 * * * *"
            and digest([relative, "origin", origin]) == config["route_sha256"]
            and sha256(script.read_bytes()).hexdigest() == config["script_sha256"])
    return job


def binding():
    return check_binding(read(PRIVATE / "binding.json"), read(HERMES / "cron/jobs.json")["jobs"],
                         Path(__file__))


def main():
    os.umask(0o077)
    ledger = PRIVATE / "events.db"
    for path, mode in ((PRIVATE, stat.S_IFDIR | 0o700), (ledger, stat.S_IFREG | 0o600)):
        info = path.lstat()
        require(path.resolve(strict=True) == path and info.st_uid == os.geteuid() == 0
                and info.st_mode == mode)
    require(ledger.stat().st_nlink == 1)
    job = binding()
    eid = execution(job)
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=rw", uri=True, timeout=2)) as db:
        db.execute("PRAGMA synchronous=FULL")
        message = step(db, job, eid)
    if message:
        print(message, flush=True)


def cli():
    try:
        main()
    except ProbeFailure as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit("QF #1167 continuity observation or delivery unverified")


if __name__ == "__main__":
    cli()
