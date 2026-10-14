"""Extract only hash-pinned official definitions; never import SessionDB."""
import ast
import contextlib
import errno
import hashlib
import json
import logging
import os
from pathlib import Path
import stat
import sys
import time
import types

PINS = {
    "hermes_state_common.py": "b0f89a8b208f178a97057c820df8fa57689826e006fb9345a38320587b0b2bde",
    "hermes_state_holders.py": "709dfc7414eb5f2146fab3e19723827126b94be7e21499c9f1c55b05d323d567",
    "hermes_state_lockguard.py": "8c980c34ec221c1e4a63f122ff021b70b0a3704d4492ed8f22c84042fab0fa76",
}

def read_source(root, name):
    path = Path(root) / name
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        item = os.fstat(fd)
        if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_size > 262144:
            raise ValueError("source_file_not_small_plain_single_link:" + name)
        raw = os.read(fd, 262145)
        if hashlib.sha256(raw).hexdigest() != PINS[name]:
            raise ValueError("official_source_hash_mismatch:" + name)
        return raw
    finally:
        os.close(fd)

def definitions(raw, names, namespace):
    tree = ast.parse(raw)
    selected = []
    found = set()
    for node in tree.body:
        name = getattr(node, "name", None)
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", None)
        if name in names:
            selected.append(node)
            found.add(name)
    if found != set(names):
        raise ValueError("official_definition_missing:" + repr(sorted(set(names) - found)))
    exec(compile(ast.Module(body=selected, type_ignores=[]), "<pinned-official>", "exec"), namespace)
    return namespace

def fts_sql(root):
    env = definitions(read_source(root, "hermes_state_common.py"), {
        "FTS_TOOL_CONTENT_PREFIX_CHARS", "FTS_STORAGE_VERSION", "_fts_indexed_content_sql",
        "_FTS_NEW_INDEXED_CONTENT_SQL", "_FTS_OLD_INDEXED_CONTENT_SQL", "FTS_SQL",
    }, {})
    return env["FTS_SQL"]

def admission(root, db_path):
    import fcntl
    lock_path = str(db_path) + ".fts_rebuild.lock"
    def safe_open(path, mode):
        if str(path) == lock_path and mode == "a+b":
            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            item = os.fstat(fd)
            if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_uid != os.geteuid():
                os.close(fd)
                raise ValueError("unsafe_original_admission_lock")
            return os.fdopen(fd, mode)
        if mode == "rb" and str(path).startswith("/proc/") and str(path).endswith("/stat"):
            return open(path, mode)
        raise ValueError("unapproved_admission_file_access")
    def pidns():
        if sys.platform != "linux":
            return None
        return str(os.stat("/proc/self/ns/pid").st_ino)
    names = {
        "_FTS_REBUILD_LOCK_TIMEOUT_SECONDS", "_FTS_REBUILD_LOCK_POLL_SECONDS",
        "_LOCK_BREAK_REACQUIRE_SECONDS", "_LOCK_CONTENTION_ERRNOS", "is_advisory_lock_contention",
        "_proc_start_ticks", "_read_lock_holder_record", "_rewrite_lock_file",
        "_write_lock_holder_record", "_clear_lock_holder_record", "_describe_lock_holder",
        "_acquire_db_flock", "fts_rebuild_admission",
    }
    env = dict(contextlib=contextlib, errno=errno, json=json, os=os, sys=sys, time=time,
               logger=logging.getLogger("fts_recovery"), open=safe_open, pid_namespace_id=pidns,
               _IS_WINDOWS=False, _lock_holder_provably_dead=lambda record: False)
    definitions(read_source(root, "hermes_state_common.py"), names, env)
    return env["fts_rebuild_admission"](db_path, timeout_seconds=0.5)

class BoundedOS:
    def __init__(self, deadline):
        self.deadline = deadline
        self.entries = 0
        self.path = os.path
    def __getattr__(self, name):
        return getattr(os, name)
    def check(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError("original_holder_scan_deadline")
    def listdir(self, path):
        self.check()
        rows = []
        with os.scandir(path) as stream:
            for item in stream:
                self.check()
                self.entries += 1
                if len(rows) >= 4096 or self.entries > 65536:
                    raise ValueError("original_holder_scan_entry_limit")
                rows.append(item.name)
        return rows
    def stat(self, path):
        self.check()
        return os.stat(path)
    def readlink(self, path):
        self.check()
        return os.readlink(path)

def foreign_holders(root, path, seconds=2.0):
    def forbidden_argv(pid):
        raise PermissionError("argv_read_disabled_unknown_holder_refused")
    env = dict(os=BoundedOS(time.monotonic() + seconds), sys=sys, errno=errno,
               Path=Path, _IS_WINDOWS=False, psutil=None, _read_proc_argv=forbidden_argv,
               logger=logging.getLogger("fts_recovery"))
    definitions(read_source(root, "hermes_state_holders.py"), {
        "canonical_sqlite_path", "_sqlite_family", "foreign_state_db_holders",
    }, env)
    rows = env["foreign_state_db_holders"](Path(path))
    if rows:
        raise ValueError("foreign_or_unknown_DB_WAL_SHM_holder_refused:" + repr(sorted({r[0] for r in rows})))
    return {"complete": True, "foreign_holders": 0, "argv_or_environ_read": False}

def lockguard(root):
    module = types.ModuleType("pinned_lockguard")
    exec(compile(read_source(root, "hermes_state_lockguard.py"), "<pinned-lockguard>", "exec"), module.__dict__)
    return module
