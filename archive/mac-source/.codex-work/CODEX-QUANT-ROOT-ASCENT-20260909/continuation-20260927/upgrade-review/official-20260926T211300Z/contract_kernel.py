"""Pinned-source unit contracts, not a Hermes launch or production acceptance."""
import argparse
import ast
import contextlib
import errno
import hashlib
import json
import logging
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tomllib
import types
import typing
import unittest

B = Path(__file__).resolve().parent
S = B / "sources"


def tree(version, name):
    return ast.parse((S / version / name).read_text(), filename=name)


def exports(version, name, names, namespace=None, cls=None):
    """Execute only selected reviewed definitions; never module imports/top-level startup."""
    parsed = tree(version, name)
    nodes = parsed.body if cls is None else next(n.body for n in parsed.body if isinstance(n, ast.ClassDef) and n.name == cls)
    selected = []
    found = set()
    for node in nodes:
        ids = {t.id for t in node.targets if isinstance(t, ast.Name)} if isinstance(node, ast.Assign) else {getattr(node, "name", "")}
        if ids & set(names):
            selected.append(node)
            found.update(ids & set(names))
    if found != set(names):
        raise AssertionError("Unresolved exports: " + str(set(names) - found))
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), *selected], type_ignores=[])
    env = {} if namespace is None else namespace
    exec(compile(ast.fix_missing_locations(module), name, "exec"), env)
    return env


def common(version):
    names = {"SCHEMA_VERSION", "FTS_STORAGE_VERSION", "FTS_TOOL_CONTENT_PREFIX_CHARS",
             "_fts_indexed_content_sql", "_FTS_NEW_INDEXED_CONTENT_SQL", "_FTS_OLD_INDEXED_CONTENT_SQL",
             "_FTS_TRIGGERS", "SCHEMA_SQL", "FTS_SQL", "FTS_STALE_KEY"}
    if version == "old":
        names.add("FTS_TOOL_FULL_CONTENT_HIGH_WATER_KEY")
    return exports(version, "hermes_state_common.py", names)


class FakePath:
    def __init__(self, value, files):
        self.value, self.files = value, files

    def __truediv__(self, value):
        return FakePath(self.value.rstrip("/") + "/" + value, self.files)

    def read_text(self, **kwargs):
        if self.value not in self.files:
            raise FileNotFoundError(self.value)
        return self.files[self.value]


def process_contract(overrides=None, ram=3649000 * 1024, cgroup="max"):
    fake_os = types.SimpleNamespace(
        getenv=lambda name, default="": (overrides or {}).get(name, default),
        sysconf=lambda key: ram // 4096 if key == "SC_PHYS_PAGES" else 4096,
        environ={"INVOCATION_ID": "fixture"}, getuid=lambda: 0)
    paths = {"/proc/self/cgroup": "0::/fixture\n", "/sys/fs/cgroup/fixture/memory.max": cgroup}
    env = {"os": fake_os, "Path": lambda value: FakePath(value, paths),
           "suppress": contextlib.suppress, "logger": logging.getLogger("offline"),
           "NamedTuple": typing.NamedTuple, "_IS_LINUX": True,
           "time": types.SimpleNamespace(monotonic=lambda: 100.0)}
    return exports("new", "tools/process_registry.py", {
        "_MIN_WORKER_MEMORY_MAX_BYTES", "_DEFAULT_WORKER_MEMORY_MAX_BYTES", "_WORKER_MEMORY_MAX_CAP_BYTES",
        "_worker_memory_max_bytes", "_systemd_scope_argv", "_systemd_scope_cached", "_SYSTEMD_SCOPE_PROBE_TTL_SECONDS",
        "RestartSafeScopeUnavailable", "GatewayChildDispatch", "restart_safe_gateway_child_argv",
        "_CRON_DEGRADED_CONSEQUENCE", "_UNIT_DEGRADED_CONSEQUENCE"}, env)


class Contracts(unittest.TestCase):
    def test_source_hashes_and_python311_syntax(self):
        total = 0
        for manifest in ("official-evidence.json", "contract-sources-evidence.json"):
            for name, row in json.loads((B / manifest).read_text())["files"].items():
                for version in ("old", "new"):
                    if row[version] is None:
                        continue
                    raw = (S / version / name).read_bytes()
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), row[version]["sha256"], name)
                    if name.endswith(".py"):
                        ast.parse(raw, filename=name, feature_version=(3, 11))
                    total += 1
        self.assertEqual(total, 81)

    def test_packaging_and_entrypoint_changes_are_explicit(self):
        old = tomllib.loads((S / "old/pyproject.toml").read_text())["project"]
        new = tomllib.loads((S / "new/pyproject.toml").read_text())["project"]
        self.assertEqual(new["version"], "0.21.5")
        self.assertEqual(new["requires-python"], ">=3.11,<3.14")
        self.assertEqual(set(old["dependencies"]) - set(new["dependencies"]), {"uvicorn[standard]>=0.31.0,<1"})
        self.assertEqual(set(new["dependencies"]) - set(old["dependencies"]), {
            "uvicorn>=0.31.0,<1", "httptools>=0.6.3,<0.9", "watchfiles>=0.20,<2"})
        self.assertEqual(new["scripts"]["hermes"], old["scripts"]["hermes"])
        self.assertEqual(new["scripts"]["hermes-agent"], "agent.legacy_cli:main")

    def test_gateway_wrapper_arguments_parse_without_starting(self):
        env = exports("new", "hermes_cli/subcommands/_shared.py", {"add_accept_hooks_flag"}, {"argparse": argparse})
        env = exports("new", "hermes_cli/subcommands/gateway.py", {
            "_FORCE_SERVED_PROFILE_HELP", "_flag", "_add_compat_platform_flag", "_add_system_flag", "build_gateway_parser"}, env)
        parser = argparse.ArgumentParser()
        env["build_gateway_parser"](parser.add_subparsers(dest="command"),
                                    cmd_gateway=None, cmd_proxy=None, cmd_gateway_enroll=None)
        args = parser.parse_args(["gateway", "run", "--accept-hooks", "--replace"])
        self.assertEqual(args.gateway_command, "run")
        self.assertTrue(args.accept_hooks and args.replace)

    def test_qq_changed_methods_only_stt(self):
        def methods(version):
            cls = next(n for n in tree(version, "gateway/platforms/qqbot/adapter.py").body
                       if isinstance(n, ast.ClassDef) and n.name == "QQAdapter")
            return {n.name: ast.dump(n, include_attributes=False) for n in cls.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        old, new = methods("old"), methods("new")
        self.assertEqual(set(old), set(new))
        self.assertEqual({name for name in old if old[name] != new[name]}, {"_resolve_stt_config", "_call_stt"})
        for name in ("__init__.py", "constants.py", "utils.py"):
            self.assertEqual((S / "old/gateway/platforms/qqbot" / name).read_bytes(),
                             (S / "new/gateway/platforms/qqbot" / name).read_bytes())

    def test_worker_memory_bound_preserved(self):
        for override, ram, cgroup, expected in (
            (None, 3649000 * 1024, "max", 3649000 * 1024 // 2),
            ("999999", 3649000 * 1024, "max", 3649000 * 1024 // 2),
            ("512", 3649000 * 1024, "max", 512 * 1024**2),
            ("invalid", 3649000 * 1024, "max", 3649000 * 1024 // 2),
            (None, 32 * 1024**3, "max", 4 * 1024**3),
            (None, 32 * 1024**3, str(256 * 1024**2), 256 * 1024**2),
        ):
            with self.subTest(override=override, ram=ram, cgroup=cgroup):
                env = process_contract({"TERMINAL_LOCAL_MEMORY_MAX_MB": override} if override else {}, ram, cgroup)
                self.assertEqual(env["_worker_memory_max_bytes"](), expected)

    def test_worker_scope_argv_keeps_memory_accounting(self):
        env = process_contract()
        argv = env["_systemd_scope_argv"]("systemd-run", "fixture.scope", "python", "fixture.py")
        self.assertIn("--scope", argv)
        self.assertIn("MemoryAccounting=yes", argv)
        self.assertIn("MemoryMax=" + str(3649000 * 1024 // 2), argv)
        self.assertFalse(any("OOMPolicy=" in arg for arg in argv))

    def test_scope_cache_true_and_false_expire(self):
        env = process_contract()
        for verdict in (True, False):
            env.update(_SYSTEMD_SCOPE_AVAILABLE=verdict, _SYSTEMD_SCOPE_PROBED_AT=99.0)
            self.assertIs(env["_systemd_scope_cached"](), verdict)
            env["_SYSTEMD_SCOPE_PROBED_AT"] = 39.0
            self.assertIsNone(env["_systemd_scope_cached"]())

    def test_required_scope_refuses_missing_bus(self):
        env = process_contract()
        env.update(_is_supervised_gateway_process=lambda: True,
                   _systemd_run_user_scope_available=lambda: False,
                   _warn_scope_degraded_once=lambda *args, **kwargs: None)
        with self.assertRaises(env["RestartSafeScopeUnavailable"]):
            env["restart_safe_gateway_child_argv"](["fixture"], unit_suffix="fixture", require_restart_safe_scope=True)
        self.assertEqual(env["restart_safe_gateway_child_argv"](["fixture"], unit_suffix="fixture", require_restart_safe_scope=False).mode, "degraded")

    def test_cron_env_factory_changed_without_executing_job(self):
        fn = next(n for n in tree("new", "cron/scheduler_script.py").body
                  if isinstance(n, ast.FunctionDef) and n.name == "_run_job_script")
        call = next(n for n in ast.walk(fn) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == "build_subprocess_env")
        self.assertEqual([(k.arg, ast.literal_eval(k.value)) for k in call.keywords], [("strip_launch_profile", True)])
        local = next(n for n in tree("new", "tools/environments/local.py").body
                     if isinstance(n, ast.FunctionDef) and n.name == "build_subprocess_env")
        self.assertIn("strip_launch_profile", [x.arg for x in local.args.kwonlyargs])

    def test_schema_number_is_not_storage_identity(self):
        old, new = common("old"), common("new")
        self.assertEqual((old["SCHEMA_VERSION"], new["SCHEMA_VERSION"]), (30, 30))
        self.assertEqual((old["FTS_STORAGE_VERSION"], new["FTS_STORAGE_VERSION"]), (2, 3))
        self.assertIn("transport_profile TEXT", new["SCHEMA_SQL"])
        self.assertNotIn("transport_profile TEXT", old["SCHEMA_SQL"])

    def migration_fixture(self, admitted=True):
        old, new = common("old"), common("new")
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.executescript(old["SCHEMA_SQL"])
        conn.executescript(old["FTS_SQL"])
        conn.execute("INSERT INTO state_meta(key,value) VALUES('fts_storage_version','2')")
        conn.execute("INSERT INTO sessions(id,source,started_at) VALUES('fixture','cli',1)")
        for role, content in (("user", "alpha userfixture"), ("tool", "prefix " + "a " * 6000 + "tailfixture")):
            conn.execute("INSERT INTO messages(session_id,role,content,timestamp) VALUES('fixture',?,?,1)", (role, content))
        conn.commit()
        env = exports("new", "hermes_state_schema.py", {"_STATE_META_UPSERT_SQL", "_CLEAR_REBUILD_MARKERS_SQL",
            "_DROP_RETIRED_TOOL_HIGH_WATER_SQL", "_STALE_KEY_UPSERT_SQL"}, {**new, "sqlite3": sqlite3,
            "_FTS_BASE_TRIGGERS": tuple(n for n in new["_FTS_TRIGGERS"] if "_trigram_" not in n),
            "logger": logging.getLogger("offline"), "fts_rebuild_admission": lambda path: contextlib.nullcontext(admitted)})
        env = exports("new", "hermes_state_schema.py", {"_fts_index_is_misaligned_source", "_execute_ddl_script_transactional",
            "_migrate_misaligned_fts_source", "_run_admitted_startup_rebuild"}, env, cls="SessionSchemaMixin")
        methods = {name: env[name] for name in ("_fts_index_is_misaligned_source", "_execute_ddl_script_transactional",
            "_migrate_misaligned_fts_source", "_run_admitted_startup_rebuild")}
        shim = type("SourceMigrationShim", (), methods)()
        shim.db_path = ":memory:"
        shim._sqlite_table_exists = lambda cursor, name: bool(cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())
        shim._ensure_fts_schema = lambda cursor, name, sql: shim._execute_ddl_script_transactional(cursor, sql)
        def drop(cursor):
            for name in new["_FTS_TRIGGERS"]:
                cursor.execute("DROP TRIGGER IF EXISTS " + name)
        shim._drop_all_fts_triggers = drop
        return conn, shim

    def test_real_sqlite_fts_migration_preserves_messages_and_integrity(self):
        conn, shim = self.migration_fixture()
        before = conn.execute("SELECT id,role,content FROM messages ORDER BY id").fetchall()
        self.assertTrue(shim._fts_index_is_misaligned_source(conn.cursor()))
        shim._migrate_misaligned_fts_source(conn.cursor(), legacy=False)
        self.assertFalse(shim._fts_index_is_misaligned_source(conn.cursor()))
        self.assertEqual(conn.execute("SELECT id,role,content FROM messages ORDER BY id").fetchall(), before)
        self.assertEqual(conn.execute("SELECT value FROM state_meta WHERE key='fts_storage_version'").fetchone(), ("3",))
        conn.execute("INSERT INTO messages_fts(messages_fts,rank) VALUES('integrity-check',1)")
        self.assertEqual(conn.execute("SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'tailfixture'").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'userfixture'").fetchone()[0], 1)
        conn.execute("UPDATE messages SET content=? WHERE role='tool'", ("updated " + "b " * 6000,))
        conn.execute("INSERT INTO messages_fts(messages_fts,rank) VALUES('integrity-check',1)")
        conn.execute("DELETE FROM messages WHERE role='tool'")
        conn.execute("INSERT INTO messages_fts(messages_fts,rank) VALUES('integrity-check',1)")

    def test_busy_fts_admission_defers_and_marks_stale(self):
        conn, shim = self.migration_fixture(admitted=False)
        shim._migrate_misaligned_fts_source(conn.cursor(), legacy=False)
        self.assertTrue(shim._fts_index_is_misaligned_source(conn.cursor()))
        self.assertEqual(conn.execute("SELECT value FROM state_meta WHERE key='fts_storage_version'").fetchone(), ("2",))
        self.assertTrue(shim._fts_stale)
        self.assertFalse(shim._fts_enabled)
        self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'messages_fts_%'").fetchone()[0], 0)


def enforce_isolation():
    if os.environ.get("QF_OFFLINE_CONTRACT_SANDBOX") != "1":
        raise SystemExit("Run through run_offline.py; OS network isolation is mandatory")
    # This probe precedes the Python audit hook, so EPERM proves the OS sandbox, not a mock.
    if sys.platform == "darwin":
        with socket.socket() as sock:
            code = sock.connect_ex(("127.0.0.1", 9))
        if code not in (errno.EPERM, errno.EACCES):
            raise SystemExit("OS did not deny socket connect: " + str(code))
    elif sys.platform.startswith("linux"):
        if os.readlink("/proc/self/ns/net") == os.environ.get("QF_PARENT_NETNS"):
            raise SystemExit("Network namespace isolation missing")
    else:
        raise SystemExit("Unsupported OS isolation")
    def audit(event, args):
        if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.posix_spawn"):
            raise PermissionError("Network/process creation denied in offline tests")
    sys.addaudithook(audit)


def main():
    enforce_isolation()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
    print(json.dumps({"tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "network_isolation": "macOS sandbox-exec" if sys.platform == "darwin" else "Linux network namespace",
        "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
        "hermes_started": False, "production_read_or_written": False,
        "full_native_startup_tested": False, "custom_qq_tested": False}))
    raise SystemExit(not result.wasSuccessful())


if __name__ == "__main__":
    main()
