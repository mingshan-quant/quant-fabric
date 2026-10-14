"""Main-only fixed-target CLI. Source tests do not qualify actual Linux execution."""
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import stat
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
STAGE = Path("/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep/fts-recovery-r2/fingerprint-r2")
SOURCE = STAGE.parents[2] / "prepare-linux-v1-r3/candidate-linux-r1/source"
CAPS_SOURCE = STAGE.parents[1] / "repair-r4/cgroup_v1.py"
DB = Path("/opt/quant-fabric/09_configs/hermes/state.db")
EXPECTED_INODE = (64771, 2780840)
SERVICE = "hermes-gateway-cloud-hub.service"

def trusted_path(path, expected=None):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("plain_absolute_path_required")
    for parent in [*reversed(path.parents), path]:
        item = parent.lstat()
        if stat.S_ISLNK(item.st_mode) or item.st_uid != 0 or item.st_mode & 0o022:
            raise ValueError("root_owned_nonsymlink_nonwritable_target_required")
    item = path.lstat()
    if expected is not None and (item.st_dev, item.st_ino) != expected:
        raise ValueError("current_DB_inode64771_2780840_required")
    return item

def stopped():
    result = subprocess.run(["/usr/bin/systemctl", "show", SERVICE, "--no-pager",
                             "--property=Id,MainPID,ActiveState,SubState,Result"],
                            capture_output=True, timeout=3, stdin=subprocess.DEVNULL,
                            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    if result.returncode or len(result.stdout) + len(result.stderr) > 4096:
        raise ValueError("original_unit_stop_read_unavailable")
    data = dict(row.split("=", 1) for row in result.stdout.decode().splitlines())
    if data != {"Id": SERVICE, "MainPID": "0", "ActiveState": "inactive",
                "SubState": "dead", "Result": "success"}:
        raise ValueError("original_Gateway_normal_stopped_required_no_stop_by_this_tool")

def verify_runtime():
    path = HERE / "RUNTIME_PINS.json"
    trusted_path(path)
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        raw = os.read(fd, 65537)
        if len(raw) > 65536:
            raise ValueError("runtime_pins_too_large")
        pins = json.loads(raw)
    finally:
        os.close(fd)
    names = {"recover_fts.py", "recovery_core.py", "official_source.py", "runtime_limits.py", "block_device.py", "commit_outcome.py"}
    if set(pins["runtime_files"]) != names:
        raise ValueError("exact_six_runtime_pins_required")
    for name in names:
        trusted_path(HERE / name)
        fd = os.open(str(HERE / name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            raw = os.read(fd, 65537)
            row = pins["runtime_files"][name]
            if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError("frozen_runtime_mismatch:" + name)
        finally:
            os.close(fd)

def main(outcome):
    if sys.argv[1:] != ["recover"]:
        raise ValueError("only_explicit_recover_action_supported")
    if sys.platform != "linux" or os.geteuid() != 0 or HERE != STAGE:
        raise ValueError("Main_exact_new_Hub_stage_root_Linux_only")
    trusted_path(HERE)
    trusted_path(SOURCE)
    trusted_path(CAPS_SOURCE)
    item = trusted_path(DB, EXPECTED_INODE)
    if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_size > 51539607552:
        raise ValueError("current_DB_plain_single_link_size_limit")
    if os.stat("/proc/self/ns/pid").st_ino != 4026531836 or os.stat("/proc/1/ns/pid").st_ino != 4026531836:
        raise ValueError("original_host_PID_namespace_required_no_container_scan")
    allowed = {"PATH", "LC_ALL", "HOME", "TMPDIR", "PWD", "PYTHONDONTWRITEBYTECODE"}
    if set(os.environ) - allowed:
        raise ValueError("explicit_secret_free_environment_allowlist_required")
    if os.environ.get("HOME") != str(HERE / "synthetic-home") or os.environ.get("TMPDIR") != str(HERE / "temporary"):
        raise ValueError("synthetic_HOME_TMPDIR_binding_required")
    verify_runtime()
    for name in ("synthetic-home", "temporary"):
        trusted_path(HERE / name)
    if sqlite3.sqlite_version != "3.53.1" or not hasattr(sqlite3.Connection, "setconfig"):
        raise ValueError("native_SQLite3531_NO_CKPT_ON_CLOSE_API_required")
    stopped()
    sys.path.insert(0, str(HERE))
    from official_source import fts_sql, admission, foreign_holders, lockguard
    from runtime_limits import kernel_caps, process_limits, Budget
    from recovery_core import align
    process_limits()
    caps = kernel_caps(CAPS_SOURCE, DB)
    recheck = caps.pop("recheck")
    free = os.statvfs(DB.parent)
    if free.f_bavail * free.f_frsize < 8589934592:
        raise ValueError("fresh8GiB_free_required_not_a_quota")
    budget = Budget()
    done = threading.Event()
    def emergency():
        if not done.wait(190):
            os.write(2, outcome.emergency_bytes())
            os._exit(124)
    threading.Thread(target=emergency, daemon=True).start()
    sql = fts_sql(SOURCE)
    db = None
    guarded = {}
    guard_module = lockguard(SOURCE)
    if not guard_module.supported():
        raise ValueError("original_OFD_guard_unavailable_no_fallback")
    def guard():
        budget.check()
        trusted_path(DB, EXPECTED_INODE)
        for path, expected in sidecars.items():
            current = trusted_path(path)
            if (current.st_dev, current.st_ino) != expected:
                raise ValueError("current_WAL_SHM_identity_changed")
    sidecars = {}
    for suffix in ("-wal", "-shm"):
        path = Path(str(DB) + suffix)
        try:
            entry = trusted_path(path)
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1:
            raise ValueError("plain_current_WAL_SHM_required")
        sidecars[path] = (entry.st_dev, entry.st_ino)
    try:
        foreign_holders(SOURCE, DB)
        with admission(SOURCE, DB) as admitted:
            if not admitted:
                raise ValueError("original_FTS_admission_busy_no_break_no_retry")
            stopped()
            guard()
            foreign_holders(SOURCE, DB)
            db = sqlite3.connect(DB.as_uri() + "?mode=rw", uri=True, timeout=0.5, isolation_level=None)
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
            if not db.getconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE):
                raise ValueError("NO_CKPT_ON_CLOSE_readback_failed")
            if db.execute("PRAGMA journal_mode").fetchone() != ("wal",):
                raise ValueError("current_WAL_required_no_mode_change")
            db.execute("PRAGMA busy_timeout=500")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("PRAGMA mmap_size=0")
            db.execute("PRAGMA cache_size=-32768")
            db.execute("PRAGMA temp_store=FILE")
            db.execute("PRAGMA foreign_keys=ON")
            guarded = guard_module.hold(DB)
            if EXPECTED_INODE not in guarded:
                raise ValueError("original_DB_OFD_guard_not_held")
            db.set_progress_handler(budget.progress, 1000)
            def terminated(signum, frame):
                budget.reason = "actual_termination_signal"
                budget.end = 0
                db.interrupt()
            signal.signal(signal.SIGTERM, terminated)
            signal.signal(signal.SIGINT, terminated)
            def phase(name):
                outcome.core_phase(name)
                if name in ("commit_attempt", "commit_returned", "rollback_confirmed"):
                    return
                guard()
                if name in ("after_begin", "before_commit"):
                    for suffix in ("-wal", "-shm"):
                        path = Path(str(DB) + suffix)
                        if path not in sidecars and path.exists():
                            entry = trusted_path(path)
                            if not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1:
                                raise ValueError("plain_own_created_WAL_SHM_required")
                            sidecars[path] = (entry.st_dev, entry.st_ino)
                    stopped()
                    foreign_holders(SOURCE, DB)
                    recheck()
            receipt = align(db, sql, guard=guard, phase=phase)
            outcome.core_phase("commit_returned")
            receipt.update(kernel_limits=caps, sqlite_version=sqlite3.sqlite_version,
                           DB_identity=list(EXPECTED_INODE), actual_write_attempt=True,
                           production_adopted=False, acceptance_signed=False)
            outcome.receipt = receipt
            budget.check()
    finally:
        try:
            outcome.cleanup(db, lambda: guard_module.release(guarded))
        finally:
            done.set()
    budget.check()
    return receipt

if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    from commit_outcome import Outcome, run_cli
    sys.exit(run_cli(main, Outcome()))
