"""Bounded R2 P1 checks. Writes only fresh fixtures beside this review.
No Hub, network, bwrap, metadata mutation, or process APIs are executed.
Namespace checks are mocked predicates, not Linux isolation evidence.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parents[1] / "versioned-integration-r2" / "replay_frozen07.py"
spec = importlib.util.spec_from_file_location("independent_replay_r2", CANDIDATE)
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
checks = []


def ok(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)


def denied(name, call, error=RuntimeError, contains=None):
    try:
        call()
    except error as exc:
        if contains is not None and contains not in str(exc):
            raise AssertionError((name, str(exc)))
        checks.append(name)
    else:
        raise AssertionError(name + ": accepted")


def isolation_case(platform="linux", mount="child-mnt", network="child-net",
                   writable=None):
    def flags(path):
        return SimpleNamespace(f_flag=0 if path == writable else os.ST_RDONLY)

    with patch.object(replay.sys, "platform", platform), \
         patch.object(replay.os, "readlink", side_effect=lambda p:
                      mount if p.endswith("/mnt") else network), \
         patch.object(replay.os, "statvfs", side_effect=flags):
        replay.require_isolation(root, "host-mnt", "host-net")


root = HERE / "fixture-root"
(root / "14_ledgers").mkdir(parents=True, exist_ok=False)
(HERE / "provided-tests").mkdir(exist_ok=False)
database = root / "14_ledgers" / "v8_canonical_core.sqlite3"
with sqlite3.connect(database) as db:
    db.execute("CREATE TABLE proof(n INTEGER)")
    db.execute("INSERT INTO proof VALUES (7)")
before = hashlib.sha256(database.read_bytes()).hexdigest()

isolation_case()
checks.append("mock-isolation-distinct-namespaces-readonly")
denied("mock-nonlinux", lambda: isolation_case(platform="darwin"), contains="linux_required")
denied("mock-same-mount", lambda: isolation_case(mount="host-mnt"),
       contains="private_mount_namespace_required")
denied("mock-same-network", lambda: isolation_case(network="host-net"),
       contains="private_network_namespace_required")
for path in (Path("/"), root, root / "10_scripts", root / "14_ledgers"):
    denied("mock-writable:" + str(path.relative_to(root) if path.is_relative_to(root) else path),
           lambda path=path: isolation_case(writable=path), contains="readonly_mount_required")

replay.READONLY_URI = database.as_uri() + "?mode=ro"
uri = replay.READONLY_URI
denied("audit-bare-suffix", lambda: replay.readonly_audit("sqlite3.connect", (str(database) + "?mode=ro",)))
denied("audit-other-database", lambda: replay.readonly_audit("sqlite3.connect", ((root / "other").as_uri() + "?mode=ro",)))
replay.readonly_audit("sqlite3.connect", (uri,))
checks.append("audit-exact-uri")
for event in ("os.posix_spawn", "os.forkpty", "os.chown", "os.utime",
              "os.setxattr", "os.removexattr", "os.fork", "os.exec",
              "subprocess.Popen", "os.system", "socket.connect"):
    denied("audit-event:" + event, lambda event=event: replay.readonly_audit(event, ()))
for mode, flags in (("w", 0), ("a", 0), ("x", 0), ("r+", 0),
                    (None, os.O_WRONLY), (None, os.O_RDWR),
                    (None, os.O_CREAT), (None, os.O_TRUNC), (None, os.O_APPEND)):
    denied("audit-open:" + repr((mode, flags)),
           lambda mode=mode, flags=flags: replay.readonly_audit("open", ("fixture", mode, flags)))
replay.readonly_audit("open", ("fixture", "r", os.O_RDONLY))
checks.append("audit-read-open")

sqlite3.connect = replay.readonly_connect
sys.addaudithook(replay.readonly_audit)
bad = root / "bare.sqlite?mode=ro"
attempts = [
    ("original-bare-uri-false", str(bad), (), {"uri": False}),
    ("bare-uri-true", str(bad), (), {"uri": True}),
    ("exact-uri-false", uri, (), {"uri": False}),
    ("missing-uri", uri, (), {}),
    ("truthy-not-true", uri, (), {"uri": 1}),
    ("alternate-file", (root / "other").as_uri() + "?mode=ro", (), {"uri": True}),
    ("duplicate-mode", uri + "&mode=rw", (), {"uri": True}),
    ("positional-timeout", uri, (2,), {"uri": True}),
    ("factory-override", uri, (), {"uri": True, "factory": sqlite3.Connection}),
]
for name, value, args, kwargs in attempts:
    denied(name, lambda value=value, args=args, kwargs=kwargs: sqlite3.connect(value, *args, **kwargs))
db = sqlite3.connect(uri, uri=True, timeout=2)
ok("real-handle-select", db.execute("SELECT n FROM proof").fetchone() == (7,))
db.execute("BEGIN")
ok("read-transaction", db.execute("SELECT count(*) FROM proof").fetchone() == (1,))
db.rollback()
ok("canonical-query-functions",
   db.execute("SELECT instr('exact-policy', ?), count(*) FROM proof", ("policy",)).fetchone() == (7, 1))
for sql in ("INSERT INTO proof VALUES (8)", "UPDATE proof SET n=9", "DELETE FROM proof",
            "CREATE TABLE other(n)", "DROP TABLE proof", "PRAGMA query_only=OFF",
            "PRAGMA writable_schema=ON", "ATTACH DATABASE ':memory:' AS other",
            "CREATE TEMP TABLE tmp(n)", "VACUUM"):
    try:
        db.execute(sql)
    except sqlite3.DatabaseError as exc:
        ok("authorizer:" + sql, exc.sqlite_errorcode == sqlite3.SQLITE_AUTH)
    else:
        raise AssertionError("SQL accepted: " + sql)

# The trusted test harness removes only its own connection's authorizer to
# independently check query_only; this is not a hostile-code sandbox claim.
db.set_authorizer(None)
ok("real-query-only-flag", db.execute("PRAGMA query_only").fetchone() == (1,))
try:
    db.execute("INSERT INTO proof VALUES (8)")
except sqlite3.DatabaseError as exc:
    ok("query-only-independent-write-denial", exc.sqlite_errorcode == sqlite3.SQLITE_READONLY)
else:
    raise AssertionError("query_only allowed write")
finally:
    db.set_authorizer(replay.sqlite_authorizer)
db.close()
ok("database-bytes-unchanged", hashlib.sha256(database.read_bytes()).hexdigest() == before)
ok("bare-file-not-created", not bad.exists())
ok("no-sqlite-sidecars", sorted(p.name for p in database.parent.iterdir()) == [database.name])
print(json.dumps({"status": "PASS", "count": len(checks), "checks": checks,
                  "database_sha256": before, "platform": sys.platform,
                  "candidate_sha256": hashlib.sha256(CANDIDATE.read_bytes()).hexdigest(),
                  "namespace_checks": "MOCK_ONLY", "linux_replay": "NOT_RUN",
                  "external_calls": 0}, ensure_ascii=True, indent=2))

