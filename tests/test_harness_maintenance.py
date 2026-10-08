"""Synthetic local fixtures only: no Worker startup, network, model or service."""
import json
import os
from pathlib import Path, PureWindowsPath
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/worker"))
import deepseek_harness_canary as harness
import qf_harness_maintenance as maintenance
import qf_worker_lifecycle as custody

WINDOWS_PATH = maintenance._windows_path
NATIVE_WORK = WINDOWS_PATH(str(maintenance.WORK))


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.work = self.base / "work"
        self.work.mkdir()
        self.package = self.work / "worker_releases" / "Vtest"
        self.package.mkdir(parents=True)
        self.recon = self.base / "recon.md"
        self.original = "# Original CodeBuddy receipt\r\n中文原文\r\nNo chat delivery claimed.\n".encode()
        self.recon.write_bytes(self.original)
        self.destination = self.base / "handoff"
        self.params = {"maintenance_contract": maintenance.CONTRACT,
                       "read_only": True, "no_model_call": True,
                       "research_only": True, "trading_forbidden": True}
        source = b"synthetic worker source\n"
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.work,
            config={"current_task": maintenance.TASK_ID},
            _runtime_instance_id="fixture-generation", _runtime_source_hash=custody._sha(source),
            _current_claim_context={"task_id": maintenance.TASK_ID, "claim_id": "fixture-claim",
                                   "lease_token": "SYNTHETIC_PRIVATE_LEASE",
                                   "worker_generation": "fixture-generation"})
        self.manifest = {"source_hash": custody._sha(source), "package_hash": "a" * 64,
                         "harness_maintenance": dict(maintenance.SCOPE), "files": []}
        for name in maintenance.SOURCES:
            raw = source if name == "local_worker_client.py" else b"synthetic approved source\n"
            self.add_file(name, raw)
        for name in maintenance.ASSETS:
            raw = b'{"source":"official metadata fixture"}\n' if name.endswith(".json") else b"Reviewed fixed handoff\r\n"
            self.add_file(name, raw)
        self.pointer = {"node_id": "local-01", "release_dir": str(self.package),
                        "source_hash": self.manifest["source_hash"], "package_hash": "a" * 64}
        self.bind_manifest()
        patches = [mock.patch.object(maintenance.platform, "system", return_value="Windows"),
            mock.patch.object(maintenance, "WORK", self.work),
            mock.patch.object(maintenance, "RECON", self.recon),
            mock.patch.object(maintenance, "DESTINATION", self.destination),
            mock.patch.object(maintenance, "__file__", str(self.package / "qf_harness_maintenance.py")),
            mock.patch.object(custody, "__file__", str(self.package / "qf_worker_lifecycle.py")),
            mock.patch.object(harness, "__file__", str(self.package / "deepseek_harness_canary.py")),
            mock.patch.object(maintenance, "_windows_path", side_effect=self.fixture_path),
            mock.patch.object(maintenance, "_process", return_value={"cwd": r"C:\fixture", "pid": 123,
                "service_identity": "SYSTEM_TOKEN_CONFIRMED", "token_sid": "S-1-5-18"}),
            mock.patch.object(maintenance, "_routing", return_value={"status_ok": True,
                "effective_routing": "NOT_PROBED_REQUIRES_NODE_EXECUTION", "loaded_model": "NOT_BOOTED"}),
            mock.patch.object(harness.subprocess, "run", side_effect=AssertionError("execution forbidden")),
            mock.patch.object(harness.subprocess, "Popen", side_effect=AssertionError("execution forbidden")),
            mock.patch.object(harness.urllib.request, "urlopen", side_effect=AssertionError("network forbidden"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def fixture_path(self, value):
        if value == str(self.destination):
            return PureWindowsPath(maintenance.SCOPE["destination"])
        if isinstance(value, str) and value.startswith(str(self.work)):
            return NATIVE_WORK.joinpath(*Path(value).relative_to(self.work).parts)
        return WINDOWS_PATH(value)

    def add_file(self, name, raw):
        path = self.package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.manifest["files"].append({"path": name, "sha256": custody._sha(raw), "size_bytes": len(raw)})

    def bind_manifest(self):
        self.pointer.update(manifest_identity_hash=custody._sha(json.dumps(self.manifest,
            ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()))
        self.pointer["task_pinned_manifest_identity_hash"] = self.pointer["manifest_identity_hash"]
        (self.package / "worker_release_manifest.json").write_bytes(custody._encoded(self.manifest))
        (self.work / "active_worker_release.json").write_bytes(custody._encoded(self.pointer))

    def run_task(self, task_id=maintenance.TASK_ID):
        result = maintenance.run_maintenance(task_id, self.params, worker=self.worker)
        self.assertNotIn("SYNTHETIC_PRIVATE_LEASE", json.dumps(result))
        return result

    def held(self, reason=None):
        result = self.run_task()
        self.assertFalse(result["status_ok"], result)
        self.assertFalse(result["maintenance_directory_modified"], result)
        self.assertFalse(self.destination.exists())
        if reason:
            self.assertEqual(result["failure_reason"], reason, result)
        return result

    def test_original_text_and_hash_preserved_handoff_readback_and_idempotency(self):
        before = (self.work / "active_worker_release.json").read_bytes()
        first = self.run_task()
        self.assertTrue(first["status_ok"], first)
        self.assertEqual(first["recon"]["original_text"].encode(), self.original)
        self.assertEqual(first["recon"]["sha256"], custody._sha(self.original))
        self.assertEqual(first["recon"]["bytes"], len(self.original))
        self.assertFalse(first["read_only"])
        self.assertTrue(first["recon_read_only"])
        self.assertFalse(first["codebuddy_chat_awakened"])
        self.assertFalse(first["result_accepted"])
        self.assertEqual(len(first["handoff"]), 3)
        self.assertEqual(set(first["created_files"]), {"SOP.md", "SCOPE.md", "OFFICIAL.json"})
        for record in first["handoff"]:
            self.assertEqual(record["sha256"], record["readback_sha256"])
            self.assertEqual(record["bytes"], record["readback_bytes"])
        self.assertEqual(before, (self.work / "active_worker_release.json").read_bytes())
        second = self.run_task()
        self.assertTrue(second["status_ok"], second)
        self.assertFalse(second["maintenance_directory_modified"])
        self.assertTrue(all(r["state"] == "EXISTING_IDENTICAL" for r in second["handoff"]))

    def test_exact_native_node_task_and_params(self):
        for field, value in (("node_id", "local-02"),):
            old = getattr(self.worker, field)
            setattr(self.worker, field, value)
            self.held("native_original_worker_required")
            setattr(self.worker, field, old)
        with mock.patch.object(maintenance.platform, "system", return_value="Darwin"):
            self.held("native_original_worker_required")
        self.assertEqual(self.run_task(maintenance.TASK_ID + "-other")["failure_reason"], "fixed_task_required")
        original = dict(self.params)
        for params in (None, [], {}, {**original, "path": r"C:\arbitrary"},
                       {**original, "command": "arbitrary"}, {**original, "operation": "install"},
                       {**original, "maintenance_contract": "wrong"}):
            self.params = params
            self.held("fixed_params_required")
        for key in original:
            self.params = {k: v for k, v in original.items() if k != key}
            self.held("fixed_params_required")
        for key in original.keys() - {"maintenance_contract"}:
            for value in (False, 1, "true", None):
                self.params = {**original, key: value}
                self.held("true_guards_required")
        for key in maintenance._ENVELOPE:
            self.params = {**original, key: False}
            self.held("true_guards_required")
        self.params = {**original, "live_forbidden": True, "deploy_forbidden": True}
        self.assertTrue(self.run_task()["status_ok"])

    def test_claim_missing_malformed_wrong_generation_or_current_task(self):
        original = dict(self.worker._current_claim_context)
        for key in original:
            self.worker._current_claim_context = {k: v for k, v in original.items() if k != key}
            self.held("current_claim_required")
        for key in ("claim_id", "lease_token", "worker_generation"):
            for value in (None, 0, "", "x" * 257, "bad\nfield"):
                self.worker._current_claim_context = {**original, key: value}
                self.held("current_claim_required")
        self.worker._current_claim_context = {**original, "worker_generation": "old"}
        self.held("current_claim_required")
        self.worker._current_claim_context = original
        self.worker.config["current_task"] = "other"
        self.held("current_claim_required")

    def test_claim_change_before_copy_prevents_write(self):
        def change(*args):
            self.worker._current_claim_context["claim_id"] = "other"
            return {}
        with mock.patch.object(maintenance, "_routing", side_effect=change):
            self.held("claim_changed")

    def test_scope_required_exact_no_relaxation(self):
        original = dict(self.manifest["harness_maintenance"])
        for key in original:
            self.manifest["harness_maintenance"] = {k: v for k, v in original.items() if k != key}
            self.bind_manifest()
            self.held("manifest_scope_mismatch")
        for scope in ({**original, "write_scope": "arbitrary"}, {**original, "extra": True},
                      {**original, "destination": r"D:\production"},
                      {**original, "no_model_call": False}, {**original, "read_only": 1}):
            self.manifest["harness_maintenance"] = scope
            self.bind_manifest()
            self.held("manifest_scope_mismatch")

    def test_manifest_pointer_and_source_bindings(self):
        original = dict(self.pointer)
        for key in ("manifest_identity_hash", "task_pinned_manifest_identity_hash", "source_hash", "package_hash"):
            self.pointer = {**original, key: "0" * 64}
            self.bind_manifest()
            if "manifest_identity" in key:
                value = custody._json((self.work / "active_worker_release.json").read_bytes())
                value[key] = "0" * 64
                (self.work / "active_worker_release.json").write_bytes(custody._encoded(value))
            self.held("package_activation_binding_mismatch")
        self.pointer = original
        self.bind_manifest()
        for name in maintenance.SOURCES:
            path = self.package / name
            raw = path.read_bytes()
            path.write_bytes(b"modified")
            self.held("package_source_mismatch")
            path.write_bytes(raw)

    def test_manifest_duplicate_keys_and_malformed_files(self):
        path = self.package / "worker_release_manifest.json"
        path.write_bytes(b'{"files":[],"files":[]}')
        self.held("duplicate_json_key")
        original = list(self.manifest["files"])
        for files in (None, [None], original + [original[0]],
                      original + [{"path": "harness-maintenance-20261008/other.md"}],
                      original + [{"path": "../outside"}],
                      original + [{"path": "C:/outside"}],
                      original + [{"path": "harness-maintenance-20261008\\SOP.md"}]):
            self.manifest["files"] = files
            self.bind_manifest()
            self.held()
        self.manifest["files"] = original[1:]
        self.bind_manifest()
        self.held("manifest_file_unbound")

    def test_missing_recon_manifest_pointer_source_and_assets(self):
        paths = [self.recon, self.package / "worker_release_manifest.json",
                 self.work / "active_worker_release.json"]
        paths += [self.package / name for name in (*maintenance.SOURCES, *maintenance.ASSETS)]
        for path in paths:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                path.unlink()
                self.held("REQUIRED_FILE_MISSING")
                path.write_bytes(raw)

    def test_recon_size_utf8_and_type_limits(self):
        self.recon.write_bytes(b"x" * (maintenance.MAX_TEXT + 1))
        self.held("nonregular_or_oversized_file")
        self.recon.write_bytes(b"\xff\xfe")
        self.held("text_utf8_required")
        self.recon.unlink()
        self.recon.mkdir()
        self.held("nonregular_or_oversized_file")

    def test_credential_like_recon_never_returns_original_secrets(self):
        secrets = [b"api_key=private-fixture-value", b'"password": "private-fixture-value"',
            b"Authorization: Bearer private-fixture-value", b"-----BEGIN RSA PRIVATE KEY-----",
            b"https://account:private-fixture-value@host.invalid",
            b"lease_token: private-fixture-value", b"ghp_" + b"Z" * 30,
            b"sk-proj-" + b"Z" * 30, b'"api\\u005fkey": "private-fixture-value"']
        for raw in secrets:
            self.recon.write_bytes(raw)
            result = self.held("credential_like_content_redacted")
            self.assertNotIn("original_text", result["recon"])
            self.assertEqual(result["recon"]["sha256"], custody._sha(raw))
            self.assertNotIn(raw.decode(), json.dumps(result))

    def test_secret_asset_rejected_before_any_write(self):
        name = maintenance.ASSETS[0]
        raw = b"password=private-fixture-value"
        (self.package / name).write_bytes(raw)
        entry = next(i for i in self.manifest["files"] if i["path"] == name)
        entry.update(sha256=custody._sha(raw), size_bytes=len(raw))
        self.bind_manifest()
        result = self.held("credential_like_content_redacted")
        self.assertNotIn("private-fixture-value", json.dumps(result))

    def test_typed_official_cookie_metadata_is_not_a_secret(self):
        name = maintenance.ASSETS[2]
        raw = custody._encoded({"webUIauthrequirements": {"cookie": {
            "defaultLifetimeDays": 30, "HttpOnly": True, "SameSite": "Strict", "Path": "/",
            "SecureOnBuiltinHTTP": False, "bindsHostAndPort": True}},
            "credentialsIncluded": False, "token": None})
        with self.assertRaises(custody.CustodyError):
            maintenance._safe_text(raw)
        (self.package / name).write_bytes(raw)
        entry = next(i for i in self.manifest["files"] if i["path"] == name)
        entry.update(size_bytes=len(raw), sha256=custody._sha(raw))
        self.bind_manifest()
        result = self.run_task()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual((self.destination / "OFFICIAL.json").read_bytes(), raw)

    def test_official_nested_leaf_secrets_are_still_rejected(self):
        name = maintenance.ASSETS[2]
        entry = next(i for i in self.manifest["files"] if i["path"] == name)
        for value in ({"nested": {"api_key": "private-fixture-value"}},
                      {"api_key": {"encoded": "abcdef"}},
                      {"token": ["[SET]"]}, {"authorization": {}},
                      {"cookie": {"other": "session-secret-value"}},
                      {"cookie": {"value": "private-fixture-value"}},
                      {"cookie": ["private-fixture-value"]},
                      {"metadata": ["password=private-fixture-value"]},
                      {"metadata": "-----BEGIN PRIVATE KEY-----"},
                      {"metadata": "sk-proj-" + "Z" * 30}):
            raw = custody._encoded(value)
            (self.package / name).write_bytes(raw)
            entry.update(size_bytes=len(raw), sha256=custody._sha(raw))
            self.bind_manifest()
            result = self.held("credential_like_content_redacted")
            self.assertNotIn("private-fixture-value", json.dumps(result))

    def test_cookie_annotation_unknown_nested_and_wrong_types_rejected(self):
        cookie = {"defaultLifetimeDays": 30, "HttpOnly": True, "SameSite": "Strict", "Path": "/",
                  "SecureOnBuiltinHTTP": False, "bindsHostAndPort": True}
        cases = [{**cookie, "unknown": "annotation"}, {**cookie, "value": "private-fixture-value"},
                 {**cookie, "token": {"nested": "private-fixture-value"}},
                 {**cookie, "HttpOnly": 1}, {**cookie, "defaultLifetimeDays": "30"},
                 {**cookie, "Path": ["/"]}, {**cookie, "SameSite": {"name": "Strict"}}]
        cases += [{k: v for k, v in cookie.items() if k != missing} for missing in cookie]
        for value in cases:
            with self.subTest(value=value), self.assertRaises(custody.CustodyError):
                maintenance._safe_json(custody._encoded({"cookie": value}))
        with self.assertRaises(custody.CustodyError):
            maintenance._safe_json(custody._encoded({"password": "x"}))
        for key in ("api_key", "token", "authorization", "private_key", "lease_token", "password"):
            for value in ({"encoded": "abcdef"}, [], [None], {}):
                with self.subTest(key=key, value=value), self.assertRaises(custody.CustodyError):
                    maintenance._safe_json(custody._encoded({"nested": {key: value}}))
        maintenance._safe_json(custody._encoded({"api_key": "[SET]", "token": None}))

    def test_asset_hash_size_and_json_malformed(self):
        for name in maintenance.ASSETS:
            path = self.package / name
            raw = path.read_bytes()
            path.write_bytes(b"modified")
            self.held("asset_hash_or_size_mismatch")
            path.write_bytes(raw)
        entry = next(i for i in self.manifest["files"] if i["path"] == maintenance.ASSETS[0])
        entry["size_bytes"] = True
        self.bind_manifest()
        self.held("manifest_file_unbound")

    def test_symlinks_hardlinks_and_simulated_windows_reparse(self):
        for path in (self.recon, self.package / maintenance.ASSETS[0],
                     self.package / "qf_worker_lifecycle.py"):
            raw = path.read_bytes()
            backing = self.base / "backing"
            backing.write_bytes(raw)
            path.unlink()
            path.symlink_to(backing)
            self.held("reparse_path_rejected")
            path.unlink()
            os.link(backing, path)
            self.held("hardlink_rejected")
            path.unlink()
            path.write_bytes(raw)
            backing.unlink()
        original_lstat = Path.lstat
        def reparse(path, *args, **kwargs):
            if path == self.recon.parent:
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
            return original_lstat(path, *args, **kwargs)
        with mock.patch.object(Path, "lstat", reparse):
            self.held("reparse_path_rejected")

    def test_destination_symlink_and_conflict_never_overwritten(self):
        backing = self.base / "existing"
        backing.mkdir()
        self.destination.symlink_to(backing, target_is_directory=True)
        result = self.run_task()
        self.assertEqual(result["failure_reason"], "reparse_path_rejected")
        self.destination.unlink()
        self.destination.mkdir()
        target = self.destination / "OFFICIAL.json"
        target.write_bytes(b"conflicting original")
        result = self.run_task()
        self.assertEqual(result["failure_reason"], "immutable_bytes_conflict")
        self.assertEqual(target.read_bytes(), b"conflicting original")
        self.assertFalse(result["maintenance_directory_modified"])
        self.assertEqual(list(self.destination.iterdir()), [target])

    def test_exclusive_creation_collision_is_not_overwrite(self):
        original_open = maintenance.os.open
        def collide(path, flags, *args, **kwargs):
            if flags & os.O_EXCL:
                Path(path).write_bytes(b"competing writer")
                raise FileExistsError("private-fixture-value")
            return original_open(path, flags, *args, **kwargs)
        with mock.patch.object(maintenance.os, "open", side_effect=collide):
            result = self.run_task()
        self.assertEqual(result["failure_reason"], "immutable_bytes_conflict")
        self.assertEqual((self.destination / "SOP.md").read_bytes(), b"competing writer")
        self.assertNotIn("private-fixture-value", json.dumps(result))

    def test_partial_write_is_disclosed_not_retried_or_accepted(self):
        original = maintenance._copy_immutable
        def fail_second(path, raw, evidence):
            if path.name == "SCOPE.md":
                raise PermissionError("private-fixture-value")
            return original(path, raw, evidence)
        with mock.patch.object(maintenance, "_copy_immutable", side_effect=fail_second):
            result = self.run_task()
        self.assertFalse(result["status_ok"])
        self.assertTrue(result["maintenance_directory_modified"])
        self.assertEqual(result["created_files"], ["SOP.md"])
        self.assertEqual(len(result["handoff"]), 1)
        self.assertFalse(result["result_accepted"])
        self.assertNotIn("private-fixture-value", json.dumps(result))

    def test_only_fixed_custody_paths_are_read(self):
        read = custody._read
        seen = []
        def record(path, limit):
            seen.append(Path(path))
            return read(path, limit)
        with mock.patch.object(custody, "_read", side_effect=record):
            self.assertTrue(self.run_task()["status_ok"])
        allowed = {self.recon, self.work / "active_worker_release.json",
                   self.package / "worker_release_manifest.json"}
        allowed.update(self.package / name for name in (*maintenance.SOURCES, *maintenance.ASSETS))
        allowed.update(self.destination / Path(name).name for name in maintenance.ASSETS)
        self.assertTrue(set(seen) <= allowed)

    def test_package_change_after_observation_blocks_write(self):
        def change(*args):
            (self.package / "worker_release_manifest.json").write_bytes(b"changed")
            return {}
        with mock.patch.object(maintenance, "_routing", side_effect=change):
            self.held("package_changed")

    def test_official_json_malformed_or_duplicate_is_held(self):
        path = self.package / maintenance.ASSETS[2]
        entry = next(i for i in self.manifest["files"] if i["path"] == maintenance.ASSETS[2])
        for raw in (b"not-json", b"[]", b'{"source":1,"source":2}'):
            path.write_bytes(raw)
            entry.update(size_bytes=len(raw), sha256=custody._sha(raw))
            self.bind_manifest()
            self.held()

    def test_destination_file_reparse_or_hardlink_is_held(self):
        self.destination.mkdir()
        backing = self.base / "existing"
        backing.write_bytes(b"preserved")
        target = self.destination / "SOP.md"
        target.symlink_to(backing)
        self.assertEqual(self.run_task()["failure_reason"], "reparse_path_rejected")
        target.unlink()
        os.link(backing, target)
        self.assertEqual(self.run_task()["failure_reason"], "hardlink_rejected")
        self.assertEqual(backing.read_bytes(), b"preserved")


class BoundaryTests(unittest.TestCase):
    def test_windows_paths(self):
        self.assertEqual(WINDOWS_PATH(r"D:\quant-fabric\_maintenance\20261008\hub-handoff"),
                         PureWindowsPath(maintenance.SCOPE["destination"]))
        for path in (r"\\host\share", r"\\?\C:\file", r"C:\a\..\file", r"C:\a\.\file",
                     r"C:\file:stream", r"C:\NUL.txt", r"C:\tail.\file", "C:\\bad\nfile",
                     r"C:\%TEMP%\file", "relative", "C:file", None):
            with self.subTest(path=path), self.assertRaises(custody.CustodyError):
                WINDOWS_PATH(path)

    def test_nonsecret_status_and_original_line_endings(self):
        for raw in (b"api_key=[MISSING]\r\n", b"token=[REDACTED]\n", b"No credentials included.\r\n"):
            self.assertEqual(maintenance._safe_text(raw).encode(), raw)

    def test_routing_only_nonbooting_helper_and_projected_fields(self):
        path = r"C:\Program Files\nodejs\dsh.cmd"
        route = {"contract": "qf_dsh_launcher_resolution_v4", "launcher": path,
                 "anchor": r"C:\package\package.json", "node": r"C:\nodejs\node.exe",
                 "dsh_version": "0.1.5-rc.1", "launcher_grammar": "FIXTURE", "delegate_grammar": "FIXTURE",
                 "launcher_basis": "PROCESS_PATH", "node_basis": "FIXTURE",
                 "package_authenticity": "OBSERVED_NOT_SIGNATURE",
                 "environment_overrides": {"private": "private-fixture-value"},
                 "files": [{"role": role, "path": path, "sha256": "a" * 64,
                            "bytes": 100, "raw": b"private-fixture-value"}
                           for role in ("launcher", "delegate_launcher", "package", "entry", "node")]}
        with mock.patch.object(harness, "_routing_installation", return_value=route) as install, \
             mock.patch.object(harness, "effective_routing_attestation", side_effect=AssertionError), \
             mock.patch.object(harness.subprocess, "run", side_effect=AssertionError), \
             mock.patch.object(harness.subprocess, "Popen", side_effect=AssertionError):
            result = maintenance._routing(harness)
        self.assertTrue(result["status_ok"])
        self.assertEqual(len(result["files"]), 5)
        self.assertEqual(result["launcher"], path)
        self.assertEqual(result["loaded_model"], "NOT_BOOTED")
        self.assertNotIn("private-fixture-value", json.dumps(result))
        self.assertIs(install.call_args.kwargs["node_lookup"], harness._routing_node_lookup)

    def test_routing_absence_and_errors_do_not_leak(self):
        with mock.patch.object(harness, "_routing_installation",
                side_effect=harness.RoutingIdentityError("private-fixture-value")), \
             mock.patch.object(maintenance, "_user_metadata", return_value=[]) as fixed:
            result = maintenance._routing(harness)
        self.assertFalse(result["status_ok"])
        self.assertNotIn("private-fixture-value", json.dumps(result))
        self.assertEqual(result["machine_installation_absent"], "NOT_ASSERTED")
        fixed.assert_called_once()

    def test_process_uses_token_not_environment_account(self):
        with mock.patch.object(Path, "cwd", return_value=Path(r"C:\fixed")), \
             mock.patch.object(harness, "_is_system_process", return_value=True), \
             mock.patch.dict(os.environ, {"USERNAME": "private-fixture-value"}):
            result = maintenance._process(harness)
        self.assertEqual(result["token_sid"], "S-1-5-18")
        self.assertNotIn("private-fixture-value", json.dumps(result))

    def test_fixed_user_metadata_is_not_inferred_from_system_path(self):
        observed = []
        def read(path, limit):
            observed.append((str(path), limit))
            if str(path).endswith("package.json"):
                return b'{"name":"@deepseek-ai/dsh","version":"0.1.5-rc.1"}'
            raise FileNotFoundError("private-fixture-value")
        with mock.patch.object(custody, "_plain"), mock.patch.object(custody, "_read", side_effect=read):
            result = maintenance._user_metadata()
        self.assertEqual(len(observed), 4)
        self.assertTrue(all(p.startswith(r"C:\Users\v1784\AppData") for p, _ in observed))
        self.assertTrue(all(limit <= 262144 for _, limit in observed))
        self.assertEqual(sum(r.get("exists") is True for r in result), 2)
        self.assertTrue(all(r["effective_route"] == "NOT_ASSERTED" for r in result))
        self.assertNotIn("private-fixture-value", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
