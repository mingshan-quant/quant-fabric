"""Fixed read-only preflight fixtures; no Windows query, network or changes."""
import base64
import copy
import ctypes
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path, PureWindowsPath
import struct
import stat
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/worker"))
import deepseek_harness_canary as harness
import qf_harness_maintenance as guarded
import qf_process_scope as scope_module
import qf_windows_private_maintenance as maintenance
import qf_worker_lifecycle as custody

WINDOWS_PATH = guarded._windows_path
NATIVE_WORK = WINDOWS_PATH(str(maintenance.WORK))


def snapshot():
    return {"schema": "qf_windows_private_preflight_snapshot_v1",
        "services": [{"name": name, "state": "OBSERVED", "status": "Stopped", "startup": "Manual",
                      "executable": {"state": "MISSING", "path": maintenance.SERVICE_PATHS[name][0]}}
                     for name in ("Tailscale", "sshd")],
        "capability": {"state": "OBSERVED", "name": "OpenSSH.Server~~~~0.0.1.0", "installation_state": "NotPresent"},
        "user": {"state": "OBSERVED", "name": "v1784", "sid": "S-1-5-21-111-222-333-1001", "enabled": True,
                 "administrator_direct_member": False, "membership_state": "OBSERVED"},
        "tailscale": {"state": "MISSING", "executable": {"state": "MISSING", "path": maintenance.TS_EXE},
            "version_state": "QUERY_UNAVAILABLE", "status_state": "QUERY_UNAVAILABLE",
            "current": {"Version": None, "BackendState": None, "TailscaleIPs": [], "Online": None, "HostName": None}},
        "adapters": {"state": "OBSERVED", "rows": []}, "listeners": {"state": "OBSERVED", "rows": []}}


def job_proof(known=True):
    return {"platform": "windows_job", "tree_exit_confirmed": known, "active_processes": 0 if known else None,
            "containment_established": True, "close_succeeded": True}


@contextmanager
def executable_boundary(*, enter_error=None, check_error=None):
    """Inject custody, not its policy: native ACL/signature tests live separately."""
    fixed = maintenance.POWERSHELL
    assert str(fixed) == maintenance.system_executable.PATH
    held = mock.MagicMock()
    held.evidence = {"test_double": True, "identity_basis": "SIMULATED_HELD_HANDLE"}
    held.sha256 = "a" * 64
    held.__enter__.return_value = held
    held.__enter__.side_effect = enter_error
    held.__exit__.return_value = False
    held.check.side_effect = check_error
    original_lstat = Path.lstat
    info = os.stat_result((stat.S_IFREG | 0o555, 123, 1, 2, 0, 0, 100, 0, 0, 0))
    def lstat(path, *args, **kwargs):
        return info if path == fixed else original_lstat(path, *args, **kwargs)
    def acquire(path, deadline):
        assert path == fixed and isinstance(deadline, (int, float))
        return held
    with mock.patch.object(maintenance.system_executable, "PowerShellCustody", side_effect=acquire), \
         mock.patch.object(Path, "lstat", autospec=True, side_effect=lstat):
        yield held


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.work = self.base / "work"
        self.package = self.work / "worker_releases" / "Vfixture"
        self.package.mkdir(parents=True)
        self.profile = self.base / "profile"
        self.profile.mkdir()
        self.worker = SimpleNamespace(node_id="local-01", work_dir=self.work,
            _runtime_source_hash=custody._sha(b"worker fixture"), _runtime_instance_id="fixture-generation",
            config={"current_task": maintenance.TASK_ID}, _current_claim_context={
                "task_id": maintenance.TASK_ID, "claim_id": "fixture-claim", "lease_token": "PRIVATE_CLAIM_FIXTURE",
                "worker_generation": "fixture-generation"})
        self.params = {"maintenance_contract": maintenance.CONTRACT, "read_only": True, "no_model_call": True,
                      "research_only": True, "trading_forbidden": True, "live_forbidden": True, "deploy_forbidden": True}
        self.manifest = {"source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64,
                         "windows_private_maintenance": copy.deepcopy(maintenance.SCOPE), "files": []}
        for name in maintenance.SOURCES:
            raw = b"worker fixture" if name == "local_worker_client.py" else b"approved source fixture"
            (self.package / name).write_bytes(raw)
            self.manifest["files"].append({"path": name, "sha256": custody._sha(raw), "size_bytes": len(raw)})
        self.pointer = {"node_id": "local-01", "release_dir": str(self.package),
                        "source_hash": self.worker._runtime_source_hash, "package_hash": "a" * 64}
        self.bind()
        self.query = mock.Mock(return_value=snapshot())
        patches = [mock.patch.object(maintenance.platform, "system", return_value="Windows"),
            mock.patch.object(maintenance, "WORK", self.work), mock.patch.object(maintenance, "PROFILE", self.profile),
            mock.patch.object(maintenance, "KEY_FILES", ()),
            mock.patch.object(maintenance, "__file__", str(self.package / "qf_windows_private_maintenance.py")),
            mock.patch.object(custody, "__file__", str(self.package / "qf_worker_lifecycle.py")),
            mock.patch.object(guarded, "__file__", str(self.package / "qf_harness_maintenance.py")),
            mock.patch.object(harness, "__file__", str(self.package / "deepseek_harness_canary.py")),
            mock.patch.object(scope_module, "__file__", str(self.package / "qf_process_scope.py")),
            mock.patch.object(maintenance.system_executable, "__file__", str(self.package / "qf_system_executable_custody.py")),
            mock.patch.object(guarded, "_windows_path", side_effect=self.native),
            mock.patch.object(harness, "_is_system_process", return_value=True),
            mock.patch.object(maintenance, "_execute_query", self.query),
            mock.patch.object(maintenance, "_sessions", return_value={"state": "QUERY_UNAVAILABLE", "rows": [],
                "directory_existence_is_login": False, "local_login_verified": False}),
            mock.patch.object(maintenance.subprocess, "Popen", side_effect=AssertionError("real process forbidden")),
            mock.patch.object(harness.urllib.request, "urlopen", side_effect=AssertionError("network forbidden"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def native(self, value):
        if isinstance(value, str) and value.startswith(str(self.work)):
            return NATIVE_WORK.joinpath(*Path(value).relative_to(self.work).parts)
        return WINDOWS_PATH(value)

    def bind(self):
        identity = custody._sha(json.dumps(self.manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        self.pointer.update(manifest_identity_hash=identity, task_pinned_manifest_identity_hash=identity)
        (self.work / "active_worker_release.json").write_bytes(custody._encoded(self.pointer))
        (self.package / "worker_release_manifest.json").write_bytes(custody._encoded(self.manifest))

    def run_task(self, task_id=maintenance.TASK_ID):
        result = maintenance.run_preflight(task_id, self.params, worker=self.worker)
        self.assertNotIn("PRIVATE_CLAIM_FIXTURE", json.dumps(result))
        return result

    def test_actual_scope_does_not_infer_login_channel_or_user_privilege(self):
        before = {p: p.read_bytes() for p in self.package.iterdir()}
        result = self.run_task()
        self.assertTrue(result["status_ok"], result)
        self.assertFalse(result["scope_complete"])
        self.assertTrue(result["read_only"])
        self.assertFalse(result["windows_tailscale_login_qualified"])
        self.assertFalse(result["private_channel_qualified"])
        self.assertFalse(result["install_invoked"])
        self.assertFalse(result["own_files_written"])
        self.assertTrue(result["profile_directory"]["exists"])
        self.assertFalse(result["profile_directory"]["existence_is_local_account_or_login_proof"])
        self.assertFalse(result["interactive_sessions"]["local_login_verified"])
        self.assertFalse(result["snapshot"]["user"]["administrator_direct_member"])
        self.assertEqual(result["worker_token_sid"], "S-1-5-18")
        self.assertEqual(before, {p: p.read_bytes() for p in self.package.iterdir()})

    def test_unknown_contract_task_extra_params_or_nonliteral_guards_held_before_query(self):
        original = dict(self.params)
        for params in ({}, {**original, "maintenance_contract": "unknown"}, {**original, "command": "arbitrary"},
                       {**original, "path": r"C:\arbitrary"}, None):
            self.params = params
            result = self.run_task()
            self.assertFalse(result["status_ok"])
            self.assertFalse(result["legacy_fallthrough_allowed"])
        for key in original.keys() - {"maintenance_contract"}:
            for value in (False, 1, "true", None):
                self.params = {**original, key: value}
                self.assertEqual(self.run_task()["first_cause"], "literal_true_guards_required")
        self.params = original
        self.assertEqual(self.run_task(maintenance.TASK_ID + "other")["first_cause"], "fixed_task_required")
        self.query.assert_not_called()

    def test_unreadable_or_absent_nested_executable_keeps_scope_incomplete(self):
        for value in (None, {"state": "QUERY_UNAVAILABLE", "path": None}):
            observed = snapshot()
            observed["services"][0]["executable"] = value
            self.query.return_value = observed
            result = self.run_task()
            self.assertTrue(result["status_ok"], result)
            self.assertFalse(result["scope_complete"])

    def test_system_identity_is_token_not_environment_or_actor(self):
        with mock.patch.object(harness, "_is_system_process", return_value=False), \
             mock.patch.dict(os.environ, {"USERNAME": "SYSTEM"}):
            self.assertEqual(self.run_task()["first_cause"], "system_token_required")
        self.query.assert_not_called()
        self.worker.node_id = "local-02"
        self.assertEqual(self.run_task()["first_cause"], "native_worker_required")

    def test_missing_claim_stale_generation_and_claim_drift_held(self):
        original = dict(self.worker._current_claim_context)
        for key in original:
            self.worker._current_claim_context = {k: v for k, v in original.items() if k != key}
            self.assertEqual(self.run_task()["first_cause"], "current_claim_required")
        self.worker._current_claim_context = {**original, "worker_generation": "old"}
        self.assertEqual(self.run_task()["first_cause"], "current_claim_required")
        self.worker._current_claim_context = original
        def drift(*args):
            self.worker._current_claim_context["claim_id"] = "other"
            return snapshot()
        self.query.side_effect = drift
        self.assertEqual(self.run_task()["first_cause"], "claim_changed")

    def test_own_source_manifest_exact_scope_and_pointer_binding(self):
        original = copy.deepcopy(self.manifest)
        for scope in (None, {**maintenance.SCOPE, "install": True}, {**maintenance.SCOPE, "read_only": 1}):
            self.manifest["windows_private_maintenance"] = scope
            self.bind()
            self.assertEqual(self.run_task()["first_cause"], "manifest_scope_required")
        self.manifest = original
        self.bind()
        (self.package / "qf_windows_private_maintenance.py").write_bytes(b"changed")
        self.assertEqual(self.run_task()["first_cause"], "source_mismatch")
        self.query.assert_not_called()

    def test_package_drift_and_reparse_are_not_query_permission(self):
        path = self.package / "qf_windows_private_maintenance.py"
        raw = path.read_bytes()
        backing = self.base / "backing"
        backing.write_bytes(raw)
        path.unlink()
        path.symlink_to(backing)
        self.assertEqual(self.run_task()["first_cause"], "reparse_path_rejected")
        path.unlink()
        path.write_bytes(raw)
        def drift(*args):
            path.write_bytes(b"changed after query")
            return snapshot()
        self.query.side_effect = drift
        self.assertEqual(self.run_task()["first_cause"], "package_changed")


class ProjectionTests(unittest.TestCase):
    def test_safe_current_node_fields_and_local_22_only(self):
        data = snapshot()
        data["tailscale"]["current"].update(Version="1.104.1", BackendState="NeedsLogin",
            TailscaleIPs=["100.64.0.1", "fd7a:115c:a1e0::1"], Online=False, HostName="local-01")
        data["adapters"]["rows"] = [{"name": "Tailscale", "description": "Tailscale Tunnel", "interface_index": 3, "status": "Up"}]
        data["listeners"]["rows"] = [{"local_address": "0.0.0.0", "local_port": 22, "pid": 77, "process_name": "sshd"}]
        self.assertEqual(maintenance._snapshot(custody._encoded(data)), data)

    def test_auth_urls_users_cookies_keys_peers_and_arbitrary_fields_never_export(self):
        for field in ("AuthURL", "User", "Cookie", "PrivateKey", "Peer"):
            data = snapshot()
            data["tailscale"]["current"][field] = "PRIVATE_FIELD_FIXTURE"
            with self.subTest(field=field), self.assertRaises(custody.CustodyError):
                maintenance._snapshot(custody._encoded(data))
        data = snapshot()
        data["user"]["password"] = "PRIVATE_FIELD_FIXTURE"
        with self.assertRaises(custody.CustodyError):
            maintenance._snapshot(custody._encoded(data))

    def test_other_adapters_ports_executable_paths_and_malformed_json_held(self):
        for edit in (lambda d: d["listeners"]["rows"].append({"local_address": "127.0.0.1", "local_port": 80, "pid": 1, "process_name": "server"}),
                     lambda d: d["adapters"]["rows"].append({"name": "Ethernet", "description": "Ethernet", "interface_index": 1, "status": "Up"}),
                     lambda d: d["services"][0]["executable"].update(path=r"C:\arbitrary\file.exe"),
                     lambda d: d["tailscale"]["current"].update(TailscaleIPs=["8.8.8.8"]),
                     lambda d: d["user"].update(enabled=1)):
            data = snapshot()
            edit(data)
            with self.assertRaises((custody.CustodyError, ValueError)):
                maintenance._snapshot(custody._encoded(data))
        with self.assertRaises(custody.CustodyError):
            maintenance._snapshot(b'{"schema":1,"schema":2}')

    def test_embedded_script_fixed_queries_no_mutations_no_private_properties(self):
        script = maintenance.QUERY_SCRIPT
        for command in ("Get-Service", "Get-WindowsCapability", "Get-LocalUser", "Get-LocalGroupMember",
                        "Get-NetAdapter -Name 'Tailscale*'", "Get-NetTCPConnection -LocalPort 22"):
            self.assertIn(command, script)
        for forbidden in ("Start-Service", "Set-Service", "Add-WindowsCapability", "tailscale up", "tailscale login",
                          "New-NetFirewallRule", "Add-Type", ".AuthURL", ".User", ".Peer", ".PrivateKey", "Invoke-WebRequest"):
            self.assertNotIn(forbidden, script)
        self.assertIn("2>$null", script)
        self.assertIn("'C:\\Program Files\\Tailscale\\tailscale.exe' status --json", script)
        self.assertIn("NoServiceFoundForGivenName*", script)
        self.assertIn("UserNotFound*", script)
        self.assertNotIn("Get-LocalUser -Name 'v1784' -ErrorAction SilentlyContinue", script)

    def test_observed_user_and_membership_cannot_omit_real_sid_or_boolean(self):
        for field in ("sid", "enabled", "administrator_direct_member"):
            data = snapshot()
            data["user"][field] = None
            with self.subTest(field=field), self.assertRaises(custody.CustodyError):
                maintenance._snapshot(custody._encoded(data))


class PublicKeyTests(unittest.TestCase):
    def test_private_file_is_never_opened_and_only_canonical_public_key_exported(self):
        blob = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + b"X" * 32
        public = "ssh-ed25519 " + base64.b64encode(blob).decode()
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            pub, private = base / "authorized_keys", base / "ssh_host_ed25519_key"
            pub.write_text('restrict ' + public + ' user-comment-not-exported\n')
            private.write_bytes(b"-----BEGIN OPENSSH PRIVATE KEY-----\nPRIVATE_MATERIAL_FIXTURE")
            read = custody._read
            seen = []
            def tracked(path, limit):
                seen.append(path)
                if path == private:
                    raise AssertionError("private file read")
                return read(path, limit)
            with mock.patch.object(maintenance, "KEY_FILES", (("public", pub, True), ("private", private, False))), \
                 mock.patch.object(guarded, "_windows_path"), mock.patch.object(custody, "_read", side_effect=tracked):
                result = maintenance._key_metadata(time.monotonic() + 10)
        self.assertEqual(result[0]["public_ed25519"], [public])
        self.assertFalse(result[1]["content_read"])
        self.assertNotIn(private, seen)
        self.assertNotIn("PRIVATE_MATERIAL_FIXTURE", json.dumps(result))
        self.assertNotIn("user-comment-not-exported", json.dumps(result))

    def test_reparse_private_like_public_and_malformed_key_are_metadata_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            path = base / "authorized_keys"
            for raw in (b"-----BEGIN PRIVATE KEY-----", b"ssh-ed25519 AAAA\n"):
                path.write_bytes(raw)
                with mock.patch.object(maintenance, "KEY_FILES", (("public", path, True),)), \
                     mock.patch.object(guarded, "_windows_path"):
                    result = maintenance._key_metadata(time.monotonic() + 10)
                self.assertEqual(result[0]["state"], "QUERY_UNAVAILABLE")
                self.assertNotIn("public_ed25519", result[0])


class RunnerTests(unittest.TestCase):
    def test_unsigned_system_executable_never_starts_query(self):
        evidence = {}
        with executable_boundary(enter_error=custody.CustodyError("system_executable_offline_signature_rejected")), \
             mock.patch.object(maintenance, "ProcessScope") as scope:
            with self.assertRaisesRegex(custody.CustodyError, "system_executable_offline_signature_rejected"):
                maintenance._execute_query(time.monotonic() + 90, evidence)
            scope.assert_not_called()
        self.assertEqual(evidence["failure_stage"], "FIXED_EXECUTABLE_NATIVE_CUSTODY")
        record = evidence["query_run"]
        self.assertEqual(record["first_cause"], "system_executable_offline_signature_rejected")
        self.assertIsNone(record["pid"])
        self.assertIsNone(record["started_at_utc"])
        self.assertFalse(record["validation"]["query_process_started"])
        self.assertFalse(record["validation"]["content_validation_complete"])

    def test_private_hardlink_still_metadata_only_without_body_read(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "authorized_keys"
            path.write_bytes(b"PRIVATE_HARDLINK_FIXTURE")
            os.link(path, path.with_name("alias"))
            with mock.patch.object(maintenance, "KEY_FILES", (("public", path, True),)), \
                 mock.patch.object(guarded, "_windows_path"), \
                 mock.patch.object(custody, "_read", side_effect=AssertionError("hardlink body read")) as read:
                result = maintenance._key_metadata(time.monotonic() + 10)
            read.assert_not_called()
        self.assertEqual(result[0]["state"], "QUERY_UNAVAILABLE")
        self.assertNotIn("public_ed25519", result[0])
        self.assertNotIn("PRIVATE_HARDLINK_FIXTURE", json.dumps(result))

    def test_missing_executable_preserves_stage_without_install_inference(self):
        evidence = {}
        with executable_boundary(enter_error=FileNotFoundError()), \
             mock.patch.object(maintenance, "ProcessScope") as scope:
            with self.assertRaises(FileNotFoundError):
                maintenance._execute_query(time.monotonic() + 90, evidence)
            scope.assert_not_called()
        self.assertEqual(evidence["failure_stage"], "FIXED_EXECUTABLE_NATIVE_CUSTODY")
        self.assertEqual(evidence["query_run"]["first_cause"], "REQUIRED_FILE_MISSING")
        self.assertNotIn("snapshot", evidence)

    def test_held_identity_drift_before_query_does_not_claim_validated_content(self):
        evidence = {}
        with executable_boundary(check_error=custody.CustodyError("system_executable_identity_changed")) as held, \
             mock.patch.object(maintenance, "ProcessScope") as scope:
            with self.assertRaisesRegex(custody.CustodyError, "system_executable_identity_changed"):
                maintenance._execute_query(time.monotonic() + 90, evidence)
            scope.assert_not_called()
            held.__exit__.assert_called_once()
        validation = evidence["query_run"]["validation"]
        self.assertEqual(evidence["failure_stage"], "FIXED_EXECUTABLE_PHYSICAL_CUSTODY")
        self.assertFalse(validation["content_read_attempted"])
        self.assertFalse(validation["content_read"])
        self.assertFalse(validation["content_validation_complete"])
        self.assertIsNone(evidence["query_run"]["pid"])

    def query(self, code=0, known=True, close_error=False, raw=None, check_effect=None):
        class BadClose(io.BytesIO):
            def close(self):
                if self.closed:
                    return
                super().close()
                raise OSError("PRIVATE_CLOSE_FIXTURE")
        stdout = (BadClose if close_error else io.BytesIO)(raw if raw is not None else custody._encoded(snapshot()))
        proc = SimpleNamespace(pid=777, returncode=code, poll=lambda: code,
                               stdout=stdout, stderr=io.BytesIO(b"PRIVATE_STDERR_FIXTURE"))
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
            launch=mock.Mock(return_value=proc), finish=mock.Mock(return_value=job_proof(known)))
        evidence = {}
        with executable_boundary(check_error=check_effect) as held, \
             mock.patch.object(maintenance, "ProcessScope", return_value=scope):
            try:
                result = maintenance._execute_query(time.monotonic() + 90, evidence)
            except custody.CustodyError:
                result = None
            # Successful Job cleanup must recheck held identity before parsing stdout.
            reaches_parse = code == 0 and known and not close_error and (raw is None or len(raw) <= maintenance.MAX_OUTPUT)
            self.assertEqual(held.check.call_count, 3 if reaches_parse else 2)
            held.__exit__.assert_called_once()
        self.assertNotIn("PRIVATE_STDERR_FIXTURE", json.dumps(evidence))
        self.assertNotIn("PRIVATE_CLOSE_FIXTURE", json.dumps(evidence))
        return result, evidence, scope

    def test_exact_job_signature_no_shell_no_profile_and_projection(self):
        result, evidence, scope = self.query()
        self.assertEqual(result, snapshot())
        self.assertEqual(evidence["query_run"]["pid"], 777)
        args = scope.launch.call_args.args[0]
        self.assertEqual(args[0], maintenance.system_executable.PATH)
        self.assertTrue(evidence["query_run"]["validation"]["hardlink_exception"])
        self.assertIn("-NoProfile", args)
        self.assertEqual(base64.b64decode(args[-1]).decode("utf-16le"), maintenance.QUERY_SCRIPT)
        self.assertFalse(scope.launch.call_args.kwargs["shell"])
        self.assertEqual(scope.launch.call_args.kwargs["creationflags"], 0x08000000)
        self.assertNotIn("NODE_OPTIONS", scope.launch.call_args.kwargs["env"])
        self.assertLessEqual(scope.finish.call_args.kwargs["timeout"], 2)
        scope.finish.assert_called_once()

    def test_unknown_owned_tree_and_close_failure_cannot_pass_or_lose_firstcause(self):
        result, evidence, scope = self.query(code=1, known=False, close_error=True)
        self.assertIsNone(result)
        self.assertEqual(evidence["query_run"]["first_cause"], "query_failed")
        self.assertIn("pipe_close_failed", evidence["query_run"]["cleanup_errors"])
        scope.finish.assert_called_once()
        self.assertEqual(self.query(known=False)[1]["query_run"]["first_cause"], "whole_job_exit_unknown")
        self.assertEqual(self.query(close_error=True)[1]["query_run"]["first_cause"], "pipe_cleanup_unknown")

    def test_postjob_identity_drift_rejects_even_valid_output_and_finishes_job(self):
        result, evidence, scope = self.query(check_effect=[None, None,
            custody.CustodyError("system_executable_identity_changed")])
        self.assertIsNone(result)
        self.assertEqual(evidence["query_run"]["first_cause"], "system_executable_identity_changed")
        scope.finish.assert_called_once()

    def test_output_limit_and_secret_unapproved_fields_are_not_observations(self):
        result, evidence, _ = self.query(raw=b"x" * (maintenance.MAX_OUTPUT + 1))
        self.assertIsNone(result)
        self.assertEqual(evidence["query_run"]["first_cause"], "output_limit")
        data = snapshot()
        data["tailscale"]["current"]["AuthURL"] = "PRIVATE_AUTHURL_FIXTURE"
        result, evidence, _ = self.query(raw=custody._encoded(data))
        self.assertIsNone(result)
        self.assertNotIn("PRIVATE_AUTHURL_FIXTURE", json.dumps(evidence))

    def test_total_deadline_and_query_unavailable_sessions_are_not_login(self):
        with self.assertRaises(custody.CustodyError):
            maintenance._left(time.monotonic() - 1)
        with mock.patch.object(maintenance.ctypes, "WinDLL", create=True, side_effect=OSError("PRIVATE_API_FIXTURE")):
            result = maintenance._sessions(time.monotonic() + 5)
        self.assertEqual(result["state"], "QUERY_UNAVAILABLE")
        self.assertFalse(result["local_login_verified"])
        self.assertNotIn("PRIVATE_API_FIXTURE", json.dumps(result))

    def test_query_timeout_retains_firstcause_and_finishes_owned_job_once(self):
        proc = SimpleNamespace(pid=779, returncode=None, poll=lambda: None,
                               stdout=io.BytesIO(), stderr=io.BytesIO())
        scope = SimpleNamespace(platform="windows_job", containment_established=True,
            launch=mock.Mock(return_value=proc), finish=mock.Mock(return_value=job_proof(False)))
        tick = iter(range(0, 1000, 20))
        evidence = {}
        with executable_boundary(), \
             mock.patch.object(maintenance, "ProcessScope", return_value=scope), \
             mock.patch.object(maintenance.time, "monotonic", side_effect=lambda: next(tick)), \
             mock.patch.object(maintenance.time, "sleep"):
            with self.assertRaisesRegex(custody.CustodyError, "query_timeout"):
                maintenance._execute_query(1000, evidence)
        self.assertEqual(evidence["query_run"]["first_cause"], "query_timeout")
        self.assertFalse(evidence["query_run"]["whole_job"]["tree_exit_confirmed"])
        scope.finish.assert_called_once()
        self.assertLessEqual(scope.finish.call_args.kwargs["timeout"], 2)

    def test_WTS_uses_real_native_fields_and_local_domain_not_directory_or_environment(self):
        entries = (maintenance._SessionInfo * 4)(
            maintenance._SessionInfo(1, None, 0), maintenance._SessionInfo(2, None, 0),
            maintenance._SessionInfo(3, None, 0), maintenance._SessionInfo(4, None, 4))
        names = {1: ("v1784", "LOCALHOST"), 2: ("other", "LOCALHOST"),
                 3: ("v1784", "FOREIGN_DOMAIN"), 4: ("v1784", ".")}
        buffers, freed = [], []
        def machine(buffer, length):
            buffer.value = "LOCALHOST"
            ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = 9
            return 1
        def enumerate_rows(server, reserved, version, pointer, count):
            ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(maintenance._SessionInfo)))[0] = ctypes.cast(
                entries, ctypes.POINTER(maintenance._SessionInfo))
            ctypes.cast(count, ctypes.POINTER(ctypes.c_uint32))[0] = 4
            return 1
        def query(server, session_id, kind, pointer, count):
            raw = (names[session_id][0 if kind == 5 else 1] + "\x00").encode("utf-16le")
            buffer = ctypes.create_string_buffer(raw)
            buffers.append(buffer)
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.cast(buffer, ctypes.c_void_p)
            ctypes.cast(count, ctypes.POINTER(ctypes.c_uint32))[0] = len(raw)
            return 1
        kernel = SimpleNamespace(GetComputerNameW=mock.Mock(side_effect=machine))
        wts = SimpleNamespace(WTSEnumerateSessionsW=mock.Mock(side_effect=enumerate_rows),
            WTSQuerySessionInformationW=mock.Mock(side_effect=query), WTSFreeMemory=mock.Mock(side_effect=freed.append))
        with mock.patch.object(maintenance.ctypes, "WinDLL", create=True,
                side_effect=lambda name, **kwargs: kernel if name == "kernel32" else wts), \
             mock.patch.dict(os.environ, {"USERNAME": "other"}):
            result = maintenance._sessions(time.monotonic() + 10)
        self.assertEqual(result["state"], "OBSERVED")
        self.assertEqual([r["session_id"] for r in result["rows"]], [1, 4])
        self.assertEqual([r["state"] for r in result["rows"]], ["Active", "Disconnected"])
        self.assertTrue(result["local_login_verified"])
        self.assertFalse(result["directory_existence_is_login"])
        self.assertNotIn("FOREIGN_DOMAIN", json.dumps(result))
        self.assertEqual(wts.WTSEnumerateSessionsW.call_count, 1)
        self.assertEqual(len(freed), len(buffers) + 1)


if __name__ == "__main__":
    unittest.main()
