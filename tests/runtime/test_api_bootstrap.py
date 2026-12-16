"""Pinned launch validation with real private files; never launch a server."""
import ast
import contextlib
import hashlib
import io
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "runtime/hub/research_api_bootstrap_v1.py"
B = types.ModuleType("research_api_bootstrap_private_test")
B.__file__ = str(SOURCE)
exec(compile(SOURCE.read_bytes(), str(SOURCE), "exec"), B.__dict__)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Bootstrap(unittest.TestCase):
    def setUp(self):
        # /tmp's writable ancestor is intentionally unsuitable for protected().
        # Only this test's new private HOME directory is written or removed.
        self.temp = tempfile.TemporaryDirectory(prefix=".qf-api-bootstrap-test-", dir=Path.home())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.root.chmod(0o700)
        self.release = self.root / "11_packages/research_intake_v1/fixed-test"
        self.release.mkdir(parents=True, mode=0o700)
        for path in (self.root / "11_packages", self.release.parent): path.chmod(0o700)
        self.scope = self.release / "scope.json"
        self.self_path = self.release / "research_api_bootstrap_v1.py"
        sources = {
            "executor/__init__.py": b'"""Private fixture package."""\n',
            "executor/api_v1.py": (ROOT / "executor/api_v1.py").read_bytes(),
            "executor/api_config_v1.py": (ROOT / "executor/api_config_v1.py").read_bytes(),
            "executor/intake_v1.py": (ROOT / "executor/intake_v1.py").read_bytes(),
            "producer/__init__.py": b'"""Private fixture package."""\n',
            "producer/contract_v1.py": (ROOT / "producer/contract_v1.py").read_bytes(),
            self.self_path.name: SOURCE.read_bytes(),
        }
        members = {}
        for name, raw in sources.items():
            path = self.release / name; self.write(path, raw)
            members[str(path)] = sha(raw)
        self.document = dict(schema_version=B.SCOPE_SCHEMA, entrypoints=members, import_modules={})
        self.digest = self.write_scope(self.document)
        self.owner = os.getuid()

    def write(self, path, raw):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(raw); path.chmod(0o600)

    def write_scope(self, document):
        raw = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode()
        self.write(self.scope, raw)
        return sha(raw)

    def checked(self, digest=None):
        return B.checked_scope(self.root, self.release, self.scope, digest or self.digest,
            owner_uid=self.owner, self_path=self.self_path)

    def test_real_scope_and_source_pins_then_declared_source_drift(self):
        self.assertEqual(self.checked(), self.digest)
        path = self.release / "executor/intake_v1.py"
        raw = path.read_bytes(); changed = bytes([raw[0] ^ 1]) + raw[1:]
        self.write(path, changed)
        with self.assertRaisesRegex(RuntimeError, "source_pin"): self.checked()
        self.write(path, raw)
        self.assertEqual(self.checked(), self.digest)
        with self.assertRaisesRegex(RuntimeError, "source_pin"): self.checked("0" * 64)

    def test_feedback_scope_requires_its_round_projection_dependency(self):
        feedback = self.release / "executor/feedback_v1.py"
        self.write(feedback, (ROOT / "executor/feedback_v1.py").read_bytes())
        self.document["entrypoints"][str(feedback)] = sha(feedback.read_bytes())
        with self.assertRaisesRegex(RuntimeError, "required_api_sources"):
            self.checked(self.write_scope(self.document))
        dependency = self.release / "executor/execution_environment.py"
        self.write(dependency, (ROOT / "executor/execution_environment.py").read_bytes())
        self.document["entrypoints"][str(dependency)] = sha(dependency.read_bytes())
        digest = self.write_scope(self.document)
        self.assertEqual(self.checked(digest), digest)

    def test_old_main_import_modules_missing_required_members_and_escape_refuse(self):
        for missing in ("executor/__init__.py", "executor/api_v1.py", "executor/api_config_v1.py",
                        "producer/__init__.py", self.self_path.name):
            with self.subTest(missing=missing):
                doc = json.loads(json.dumps(self.document)); doc["entrypoints"].pop(str(self.release / missing))
                digest = self.write_scope(doc)
                with self.assertRaisesRegex(RuntimeError, "required_api_sources"): self.checked(digest)
        old = self.root / "06_services/cloud-hub-api/main.py"; self.write(old, b"raise RuntimeError('never import')\n")
        for change in ("old_main", "parent_escape", "imports"):
            with self.subTest(change=change):
                doc = json.loads(json.dumps(self.document))
                if change == "old_main": doc["entrypoints"][str(old)] = sha(old.read_bytes())
                elif change == "parent_escape": doc["entrypoints"][str(self.release / "../other.py")] = "a" * 64
                else: doc["import_modules"] = {"main": str(old)}
                digest = self.write_scope(doc)
                with self.assertRaisesRegex(RuntimeError, "release_member_only|scope_contract"): self.checked(digest)
        raw = self.scope.read_bytes().replace(b'{', b'{"schema_version":"duplicate",', 1)
        self.write(self.scope, raw)
        with self.assertRaisesRegex(RuntimeError, "duplicate_scope_field"): self.checked(sha(raw))

    def test_physical_owners_links_file_modes_and_parent_modes_are_real_guards(self):
        path = self.release / "executor/api_v1.py"; original = path.read_bytes(); digest = sha(original)
        self.assertEqual(B.protected(path, B.SOURCE_LIMIT, digest, owner_uid=self.owner), original)
        with self.assertRaisesRegex(RuntimeError, "source_parent|source_protection"):
            B.protected(path, B.SOURCE_LIMIT, digest, owner_uid=self.owner + 1)
        alias = self.release / "alias.py"; alias.symlink_to(path)
        with self.assertRaisesRegex(RuntimeError, "physical_source"):
            B.protected(alias, B.SOURCE_LIMIT, digest, owner_uid=self.owner)
        alias.unlink()
        linked = self.release / "hardlink.py"; os.link(path, linked)
        try:
            with self.assertRaisesRegex(RuntimeError, "source_protection"):
                B.protected(path, B.SOURCE_LIMIT, digest, owner_uid=self.owner)
        finally: linked.unlink()
        path.chmod(0o666)
        try:
            with self.assertRaisesRegex(RuntimeError, "source_protection"): self.checked()
        finally: path.chmod(0o600)
        path.parent.chmod(0o777)
        try:
            with self.assertRaisesRegex(RuntimeError, "source_parent"): self.checked()
        finally: path.parent.chmod(0o700)
        scope_raw = self.scope.read_bytes(); self.scope.unlink(); self.scope.symlink_to(path)
        try:
            with self.assertRaisesRegex(RuntimeError, "physical_source"): self.checked()
        finally:
            self.scope.unlink(); self.write(self.scope, scope_raw)
        self.assertEqual(self.checked(), self.digest)

    def test_fixed_file_and_scope_byte_caps(self):
        self.assertEqual(B.SOURCE_LIMIT, 524288); self.assertEqual(B.SCOPE_LIMIT, 131072)
        path = self.release / "bounded.py"; raw = b"x" * B.SOURCE_LIMIT; self.write(path, raw)
        self.assertEqual(B.protected(path, B.SOURCE_LIMIT, sha(raw), owner_uid=self.owner), raw)
        self.write(path, raw + b"x")
        with self.assertRaisesRegex(RuntimeError, "source_protection"):
            B.protected(path, B.SOURCE_LIMIT, sha(raw + b"x"), owner_uid=self.owner)
        raw = self.scope.read_bytes(); oversized = raw + b" " * (B.SCOPE_LIMIT + 1 - len(raw))
        self.write(self.scope, oversized)
        with self.assertRaisesRegex(RuntimeError, "source_protection"): self.checked(sha(oversized))

    def inherited(self):
        value = {name: "1" for name in B.FLAG_FIELDS}
        value["QF_RESEARCH_ENGINEERING_V1"] = "0"
        value.update({name: "a" * 64 for name in B.HASH_FIELDS})
        value.update(QF_RESEARCH_READ_SOURCE_COMMIT="b" * 40,
            QF_RESEARCH_CONSUMER_DB=str(self.root / "14_ledgers/research_consumer_v1/consumer.sqlite3"),
            QF_RESEARCH_SELECTION_WRITER_INVENTORY=str(self.root / "09_configs/selection.json"),
            WORKER_API_TOKEN="TEST_ONLY", FORWARDED="proto=https",
            X_FORWARDED_PROTO="https", PYTHONPATH="/untrusted", PYTHONHOME="/untrusted")
        return value

    def test_known_fourteen_fields_preserve_core_board_but_drop_bearer_proxy_and_python_env(self):
        inherited = self.inherited(); before = dict(inherited)
        self.assertEqual(len(B.ENV_FIELDS), 14)
        tls = B.environment("tls", inherited, self.root)
        self.assertEqual(tls["QF_PRODUCER_CORE_DELIVERY_V1"], "1")
        self.assertEqual(tls["QF_READONLY_BOARD_DELIVERY_V1"], "1")
        self.assertEqual({name: tls[name] for name in B.ENV_FIELDS}, {name: inherited[name] for name in B.ENV_FIELDS})
        base = {"PATH", "LANG", "HOME", "TZ", "PYTHONDONTWRITEBYTECODE", "QUANT_FABRIC_ROOT"}
        self.assertEqual(set(tls), base | B.ENV_FIELDS)
        self.assertFalse({"WORKER_API_TOKEN", "FORWARDED", "X_FORWARDED_PROTO", "PYTHONPATH", "PYTHONHOME"} & set(tls))
        health = B.environment("health", inherited, self.root)
        self.assertEqual(set(health), base)
        self.assertFalse(any(name.startswith("QF_") for name in health))
        self.assertEqual(health["HOME"], "/nonexistent")
        self.assertEqual(inherited, before)

    def test_environment_rejects_missing_fields_bad_hash_flags_roles_and_paths(self):
        original = self.inherited()
        for name in B.ENV_FIELDS:
            with self.subTest(missing=name):
                value = dict(original); value.pop(name)
                with self.assertRaisesRegex(RuntimeError, "fixed_tls_environment_required"):
                    B.environment("tls", value, self.root)
        changes = {"QF_RESEARCH_INTAKE_V1": "0", "QF_RESEARCH_ENGINEERING_V1": "1",
            "QF_PRODUCER_CORE_DELIVERY_V1": "yes", "QF_RESEARCH_RESULT_CAPACITY_SHA256": "bad",
            "QF_RESEARCH_READ_SOURCE_COMMIT": "a" * 39,
            "QF_RESEARCH_CONSUMER_DB": "/foreign/consumer.sqlite3",
            "QF_RESEARCH_SELECTION_WRITER_INVENTORY": str(self.root / "../escape.json")}
        for name, changed in changes.items():
            with self.subTest(changed=name):
                value = dict(original); value[name] = changed
                with self.assertRaises(RuntimeError): B.environment("tls", value, self.root)
        value = dict(original)
        value["QF_RESEARCH_SELECTION_WRITER_INVENTORY"] = "/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/legacy.json"
        with self.assertRaisesRegex(RuntimeError, "fixed_environment_path"):
            B.environment("tls", value, self.root)
        with self.assertRaisesRegex(RuntimeError, "fixed_tls_environment_required"):
            B.environment("foreign", original, self.root)

    def test_fixed_argv_no_legacy_main_and_tls_keys_passed_without_reading(self):
        common = [str(self.root / "06_services/cloud-hub-api/venv/bin/python"), "-I", "-B",
            str(self.root / "06_services/cloud-hub-api/venv/bin/uvicorn")]
        for role, factory, port in (("health", "health_application", "18081"), ("tls", "application", "18443")):
            command = B.argv(role, self.release, self.root)
            self.assertEqual(command[:4], common)
            self.assertEqual(command[4:8], ["executor.api_v1:" + factory, "--factory", "--app-dir", str(self.release)])
            self.assertEqual(command[8:12], ["--host", "127.0.0.1", "--port", port])
            self.assertIn("--no-proxy-headers", command); self.assertIn("--no-server-header", command)
            self.assertFalse(any("main:app" in arg or "consumer_bootstrap" in arg or "RUN" in arg for arg in command))
            if role == "tls":
                self.assertEqual(command[-4:], ["--ssl-keyfile", str(self.root / "09_configs/cloud-hub-api/tls/server.key"),
                    "--ssl-certfile", str(self.root / "09_configs/cloud-hub-api/tls/server.pem")])
            else: self.assertNotIn("--ssl-keyfile", command)
        self.assertFalse((self.root / "09_configs").exists())
        with self.assertRaisesRegex(RuntimeError, "fixed_role"): B.argv("foreign", self.release, self.root)

    def test_cli_remains_fixed_root_isolated_and_owner_zero(self):
        self.assertEqual(B.ROOT, Path("/opt/quant-fabric"))
        self.assertEqual(inspect.signature(B.protected).parameters["owner_uid"].default, 0)
        self.assertEqual(inspect.signature(B.checked_scope).parameters["owner_uid"].default, 0)
        tree = ast.parse(SOURCE.read_bytes()); main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        args = [n.args[0].value for n in ast.walk(main) if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument"]
        self.assertEqual(set(args), {"--role", "--release", "--scope", "--scope-sha256"})
        text = ast.unparse(main)
        self.assertIn("os.geteuid() == 0", text); self.assertIn("sys.flags.isolated", text)
        self.assertIn("sys.dont_write_bytecode", text)
        self.assertIn("os.execve(API_PYTHON, command, env)", text)
        self.assertEqual(sum(isinstance(n, ast.Assert) for n in ast.walk(tree)), 0)

    def test_main_checks_both_original_uvicorn_pins_before_mocked_exec(self):
        self.assertEqual(B.UVICORN_SHA256, "27e58982f23346c854871e44fb55603fea8ba60d17db3ca8fc195a96850766b2")
        self.assertEqual(B.UVICORN_PACKAGE_SHA256, "1589f969d372512541ba3173adb6e01fa8098517a42dc3ec56a3670b94cf4d2e")
        self.assertEqual(B.UVICORN_PACKAGE,
            B.ROOT / "06_services/cloud-hub-api/venv/lib/python3.11/site-packages/uvicorn/__init__.py")
        args = types.SimpleNamespace(role="tls", release=self.release, scope=self.scope,
                                     scope_sha256=self.digest)
        class NoExec(Exception): pass
        for failure in (None, "cli", "package"):
            with self.subTest(failed_pin=failure):
                seen = []
                def scope(*a, **kw):
                    seen.append("scope")
                    self.assertEqual(a, (B.ROOT, self.release, self.scope, self.digest))
                    self.assertEqual(kw, {"self_path": SOURCE})
                def protected(path, limit, expected, **kw):
                    which = "cli" if path == B.UVICORN else "package"
                    self.assertIn(path, (B.UVICORN, B.UVICORN_PACKAGE))
                    self.assertEqual(limit, 524288)
                    self.assertEqual(expected, B.UVICORN_SHA256 if which == "cli" else B.UVICORN_PACKAGE_SHA256)
                    self.assertEqual(kw, {})  # Production default owner remains Root0.
                    seen.append(which)
                    if failure == which: raise RuntimeError("FIXTURE_PIN_REJECTED:" + which)
                    return b"PINNED_FIXTURE_NOT_EXECUTABLE"
                def environment(*a): seen.append("environment"); return {"FIXTURE": "YES"}
                def argv(*a): seen.append("argv"); return ["NEVER_EXECUTE"]
                def no_exec(path, command, env):
                    seen.append("exec_intercepted")
                    self.assertEqual(path, B.API_PYTHON)
                    self.assertEqual(command, ["NEVER_EXECUTE"])
                    self.assertEqual(env, {"FIXTURE": "YES"})
                    raise NoExec()
                with patch.object(B.argparse.ArgumentParser, "parse_args", return_value=args), \
                     patch.object(B.os, "geteuid", return_value=0), \
                     patch.object(B, "checked_scope", side_effect=scope), \
                     patch.object(B, "protected", side_effect=protected), \
                     patch.object(B, "environment", side_effect=environment), \
                     patch.object(B, "argv", side_effect=argv), \
                     patch.object(B.os, "execve", side_effect=no_exec), contextlib.redirect_stdout(io.StringIO()):
                    # Model the launcher's -I and -B on this private module only.
                    def interpreter(isolated, no_bytecode):
                        return types.SimpleNamespace(flags=types.SimpleNamespace(isolated=isolated),
                                                     dont_write_bytecode=no_bytecode)
                    if failure is None:
                        for flags in ((False, True), (True, False)):
                            with patch.object(B, "sys", interpreter(*flags)):
                                with self.assertRaisesRegex(RuntimeError, "fixed_root_isolated_entry"):
                                    B.main()
                            self.assertEqual(seen, [])
                    with patch.object(B, "sys", interpreter(True, True)):
                        if failure is None:
                            with self.assertRaises(NoExec): B.main()
                            self.assertEqual(seen, ["scope", "cli", "package", "environment", "argv", "exec_intercepted"])
                        else:
                            with self.assertRaisesRegex(RuntimeError, "FIXTURE_PIN_REJECTED:" + failure): B.main()
                            self.assertEqual(seen, ["scope", "cli"] + (["package"] if failure == "package" else []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
