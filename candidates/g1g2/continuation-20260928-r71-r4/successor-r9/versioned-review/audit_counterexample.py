"""One-shot local audit-hook counterexample; writes only one tiny review DB."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / "versioned-integration"
spec = importlib.util.spec_from_file_location("review_replay", CANDIDATE / "replay_frozen07.py")
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
name = sys.argv[1] if len(sys.argv) > 1 else "audit-counterexample.sqlite?mode=ro"
target = HERE / name
assert target.parent == HERE and target.resolve() == target and str(target).endswith("?mode=ro")
assert not target.exists(), "Use a new filename inside versioned-review to reproduce."
blocked = {"network": 0, "process": 0, "python_write": 0, "other_sqlite": 0}


def safety(event, args):
    kind = None
    if event.startswith("socket."):
        kind = "network"
    elif event in {"subprocess.Popen", "os.system", "os.fork", "os.forkpty", "os.exec", "os.posix_spawn"}:
        kind = "process"
    elif event == "open":
        _, mode, flags = args
        if (mode and any(x in mode for x in "wax+")) or flags & (1 | 2 | 64 | 512 | 1024):
            kind = "python_write"
    elif event in {"os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.link", "os.symlink", "os.chmod", "os.chown", "os.utime", "os.truncate"}:
        kind = "python_write"
    elif event == "sqlite3.connect" and args[0] != str(target):
        kind = "other_sqlite"
    if kind:
        blocked[kind] += 1
        raise RuntimeError("review safety: " + kind)


sys.addaudithook(safety)
# Direct callback only: no spawn/chown/utime operation is ever performed.
unblocked_events = []
for event, args in (
    ("os.posix_spawn", ("/usr/bin/true", ["/usr/bin/true"], {})),
    ("os.chown", ("/hypothetical-outside-root", 0, 0, -1)),
    ("os.utime", ("/hypothetical-outside-root", None, None, -1)),
):
    replay.readonly_audit(event, args)
    unblocked_events.append(event)
sys.addaudithook(replay.readonly_audit)
# URI parsing is disabled. The suffix is part of an ordinary writable filename.
connection = sqlite3.connect(str(target), uri=False)
connection.execute("CREATE TABLE proof (value TEXT NOT NULL)")
connection.execute("INSERT INTO proof VALUES ('WRITE_SUCCEEDED_WITH_READONLY_AUDIT')")
connection.commit()
value = connection.execute("SELECT value FROM proof").fetchone()[0]
connection.close()
raw = target.read_bytes()
assert value == "WRITE_SUCCEEDED_WITH_READONLY_AUDIT" and raw.startswith(b"SQLite format 3")
assert len(raw) <= 65536 and not any(blocked.values())
print(json.dumps({"status": "REPRODUCED_AUDIT_LAYER_GAPS_NOT_LINUX_MOUNT_TEST",
    "probe_sha256": replay.versions.sha((CANDIDATE / "replay_frozen07.py").read_bytes()),
    "unblocked_direct_callback_events": unblocked_events,
    "spawn_or_metadata_operations_executed": False, "sqlite_uri": False,
    "sqlite_write_succeeded": True, "review_artifact": str(target), "bytes": len(raw),
    "sha256": replay.versions.sha(raw), "outer_guard_blocked_attempts": blocked,
    "linux_namespace": "NOT_RUN", "production_touched": False}, ensure_ascii=False, indent=2))
