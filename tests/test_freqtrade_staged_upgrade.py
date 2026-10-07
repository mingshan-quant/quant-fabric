"""Isolated installer contract tests: no Worker imports, network, pip or services.

Run directly: python3 -B tests/test_freqtrade_staged_upgrade.py
The handler is AST-extracted to avoid executing Worker startup/module side effects.
"""

import ast
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import types
import unittest
import warnings
import zipfile
from datetime import datetime, timezone
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "runtime/worker/qf_freqtrade_staged_upgrade.py"
SPEC = importlib.util.spec_from_file_location("qf_freqtrade_staged_upgrade", SOURCE)
upgrade = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(upgrade)


def normalized_install_envelope(params):
    """Execute the real normalizer body, stubbing governance reads/validators only."""
    tree = ast.parse((ROOT / "runtime/hub/safe_task_ingestion.py").read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and
                    node.name == "normalize_task")
    namespace = {
        "classify_task_risk": lambda *args: "test-isolated",
        "active_hot_lane": lambda: {}, "RESEARCH_WORKER_NODES": {"local-01"},
        "ACTIVE_WORKER_DEFAULT": "local-01",
        "evaluate_worker_dispatch": lambda *args, **kwargs: {"dispatch_eligible": True, "blockers": []},
        "stale_bootstrap_bridge_allowed": lambda *args: False,
        "latest_status_by_id": lambda: {}, "normalize_priority": lambda *args: 30,
        "now": lambda: "test-time", "attach_research_identity": lambda record: None,
        "validate_task_semantics": lambda record: None,
    }
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
                 "isolated_real_task_normalizer", "exec"), namespace)
    return namespace["normalize_task"](
        {"task_id": "normalized-install", "task_type": "install_freqtrade_native_windows",
         "target_node": "local-01", "params": params}, "isolated-test")["params"]


class FakeRunner:
    """Materializes only tiny fixtures under a TemporaryDirectory."""
    def __init__(self):
        self.calls = []
        self.fail_step = None
        self.timeout_step = None
        self.crash_step = None
        self.bad_tag = False
        self.bad_head = False
        self.bad_tree = False
        self.bad_version = False
        self.bad_client = False
        self.bad_location = False
        self.bad_prefix = False
        self.bad_modes = False
        self.changed_freeze = False
        self.after = None
        self.secret_env = None

    def __call__(self, command, *, cwd, timeout, env, capture_full):
        self.calls.append((list(command), Path(cwd), dict(env)))
        candidate = Path(env["TEMP"]).parent
        logs = max((candidate / "logs").iterdir(), key=lambda p: p.stat().st_mtime_ns)
        records = list(logs.glob("*.json"))
        record = max(records, key=lambda p: p.stat().st_mtime_ns)
        step = json.loads(record.read_text())["step"]
        if step == self.crash_step:
            raise KeyboardInterrupt("injected hard stop")
        if step == self.timeout_step:
            return {"returncode": 124, "timeout": True, "stdout": "partial", "stderr": ""}
        if step == self.fail_step:
            return {"returncode": 1, "stdout": "", "stderr": "injected failure"}
        repo = candidate / "repo"
        venv = candidate / ".venv"
        output = ""
        if step == "init":
            repo.mkdir()
        elif step == "checkout":
            for name in upgrade.REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml",
                                               "freqtrade/__init__.py", "ft_client/freqtrade_client/__init__.py"):
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture\n")
        elif step in ("tag", "resolve-tag"):
            output = "0" * 40 if self.bad_tag else upgrade.COMMIT
        elif step == "head":
            output = "0" * 40 if self.bad_head else upgrade.COMMIT
        elif step == "origin":
            output = upgrade.OFFICIAL_REPO
        elif step == "tree":
            output = ("b" if self.bad_tree else "a") * 40
        elif step == "file-modes":
            output = ("120000" if self.bad_modes else "100644") + " a 0\tfreqtrade/__init__.py"
        elif step == "create-venv":
            (venv / "Scripts").mkdir(parents=True)
            (venv / "Scripts/python.exe").write_text("fixture")
            (venv / "Scripts/freqtrade-client.exe").write_text("fixture")
            (venv / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
        elif step == "version":
            output = "Freqtrade Version: freqtrade " + ("2026.8" if self.bad_version else "2026.9")
        elif step == "client-version":
            output = "freqtrade-client 2026.9"
        elif step == "load-location":
            output = json.dumps({
                "version": "2026.9", "module_version": "2026.9",
                "client_version": "2026.8" if self.bad_client else "2026.9",
                "module_path": str(repo / "freqtrade/__init__.py") if not self.bad_location else "/old/freqtrade/__init__.py",
                "client_path": str(repo / "ft_client/freqtrade_client/__init__.py"),
                "executable": str(venv / "Scripts/python.exe"), "prefix": str(venv),
                "base_prefix": str(venv) if self.bad_prefix else "/base/python", "python": [3, 12, 5],
            })
        elif step in ("pip-freeze", "failed-pip-freeze"):
            output = "package==" + ("2" if self.changed_freeze else "1") + "\n" + "x" * 15000
        elif step == "dependencies":
            Path(command[command.index("--log") + 1]).write_text("durable pip native log")
        if self.after:
            self.after(step, candidate)
        self.secret_env = env
        return {"returncode": 0, "timeout": False, "stdout": output[-12000:], "stderr": "",
                "_stdout_full": output, "_stderr_full": ""}


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "candidates"
        self.patch_path = self.base / "approved.patch"
        self.patch_path.write_bytes(b"controlled patch fixture\n")
        patch_pin = mock.patch.object(upgrade, "PATCH_SHA256", upgrade._sha(self.patch_path.read_bytes()))
        patch_pin.start()
        self.addCleanup(patch_pin.stop)
        self.python, self.git = self.base / "python.exe", self.base / "git.exe"
        self.python.write_text("fixture")
        self.git.write_text("fixture")
        self.request = {
            "repo": upgrade.OFFICIAL_REPO, "tag": upgrade.TAG, "commit": upgrade.COMMIT,
            "expected_version": "2026.9", "patch_source": upgrade.PATCH_SOURCE,
            "patch_sha256": upgrade._sha(self.patch_path.read_bytes()),
            "candidate_root": str(upgrade.ROOT_NAMESPACE), "volume_id": "volume-d-verified",
            "attempt_id": "first",
        }
        self.policy = {
            "candidate_root": self.request["candidate_root"], "volume_id": self.request["volume_id"],
            "python_executable": r"C:\Python312\python.exe", "git_executable": r"C:\Git\bin\git.exe",
            "approved_patches": {upgrade.PATCH_SOURCE: {
                key: self.request[key] for key in upgrade._IDENTITY_FIELDS
            }},
        }
        self.policy["approved_patches"][upgrade.PATCH_SOURCE].update(
            path=r"D:\quant-fabric\controlled\candidate.patch", sha256=self.request["patch_sha256"])
        self.volume = {"volume_id": "volume-d-verified", "drive_type": 3, "boot_volume": False,
                       "system_volume": False, "system_drive": "C:", "free_bytes": 330895028224,
                       "capacity_bytes": 500000000000, "filesystem": "NTFS", "observed_temp": r"C:\Temp"}
        self.runner = FakeRunner()
        mapping = {self.request["candidate_root"]: self.root,
                   self.policy["python_executable"]: self.python,
                   self.policy["git_executable"]: self.git,
                   self.policy["approved_patches"][upgrade.PATCH_SOURCE]["path"]: self.patch_path}
        for patcher in (
            mock.patch.object(upgrade.platform, "system", return_value="Windows"),
            mock.patch.object(upgrade, "_local_path", side_effect=lambda value: mapping[value]),
            mock.patch.object(upgrade, "_volume_probe", side_effect=lambda runner, **kwargs: dict(self.volume)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.old = self.base / "old-production"
        self.old.mkdir()
        (self.old / "state.sqlite").write_bytes(b"old state must survive")
        (self.old / "venv-marker").write_bytes(b"2026.8")

    def execute(self, request=None, policy=None):
        return upgrade.execute_staged_upgrade("test-task", {"versioned_upgrade": request or self.request},
                                              policy or self.policy, run_process=self.runner)

    def assert_failed(self, result, reason):
        self.assertFalse(result["status_ok"], result)
        self.assertIn(reason, result["failure_reason"])
        self.assertFalse(result["production_switched"])
        self.assertFalse(result["state_migrated"])

    def test_success_pins_dependencies_full_logs_and_no_production_writes(self):
        with mock.patch.dict(os.environ, {"EXCHANGE_SECRET": "not-for-child", "PYTHONPATH": "/old",
                                          "PIP_INDEX_URL": "https://user:secret@example.invalid"}):
            result = self.execute()
        self.assertTrue(result["status_ok"], result)
        candidate = Path(result["candidate_path"])
        self.assertEqual(json.loads((candidate / "state.json").read_text())["status"], "READY")
        commands = [call[0] for call in self.runner.calls]
        flattened = [part for command in commands for part in command]
        self.assertIn(upgrade.COMMIT, flattened)
        self.assertIn("refs/tags/2026.9:refs/tags/2026.9", flattened)
        for forbidden in ("stable", "develop", "pull", "trade", "webserver", "install-ui", "--no-deps"):
            self.assertNotIn(forbidden, flattened)
        install = next(command for command in commands if "install" in command and str(candidate / "repo") in command)
        self.assertEqual(upgrade.REQUIREMENTS, ("requirements.txt",))
        self.assertFalse(any("[all]" in part or "requirements-freqai" in part or
                             "requirements-hyperopt" in part or "requirements-plot" in part
                             for part in flattened))
        self.assertEqual(result["optional_capabilities"]["freqai"], "NOT_REQUESTED_NOT_VALIDATED")
        self.assertEqual(result["backtest_validation"], "NOT_RUN")
        for name in upgrade.REQUIREMENTS:
            self.assertIn(str(candidate / "repo" / name), install)
        self.assertIn(str(candidate / "repo/ft_client"), install)
        self.assertTrue(Path(result["pip_freeze_path"]).stat().st_size > 15000)
        self.assertTrue(result["dependency_manifests"])
        self.assertTrue(any(step.get("pip_log_sha256") for step in result["log_steps"]))
        self.assertEqual(result["pip_freeze_sha256"], upgrade._sha(Path(result["pip_freeze_path"]).read_bytes()))
        self.assertEqual((self.old / "state.sqlite").read_bytes(), b"old state must survive")
        self.assertEqual((self.old / "venv-marker").read_bytes(), b"2026.8")
        for _, cwd, env in self.runner.calls:
            self.assertIn(candidate, [cwd] + list(cwd.parents))
            self.assertNotIn("EXCHANGE_SECRET", env)
            self.assertNotIn("PYTHONPATH", env)
            self.assertNotIn("PIP_INDEX_URL", env)
            self.assertEqual(env["TEMP"], str(candidate / "temp"))
        self.assertFalse((self.root / ".staged-upgrade.lock").exists())

    def test_request_contract_rejects_unpinned_or_self_approved_inputs(self):
        for key, value, reason in (
            ("repo", "https://example.invalid/freqtrade.git", "repo"),
            ("tag", "stable", "tag"), ("commit", "0" * 40, "commit"),
            ("expected_version", "2026.8", "expected_version"),
            ("patch_source", "unknown", "unapproved_patch_source"),
            ("patch_sha256", "b" * 64, "binding"),
            ("volume_id", "unapproved", "volume"),
            ("attempt_id", "../escape", "attempt_id"),
            ("candidate_root", r"C:\quant-fabric\freqtrade", "d_namespace"),
            ("candidate_root", r"D:\quant-fabric\freqtrade-candidates-other", "d_namespace"),
            ("candidate_root", r"D:\quant-fabric\freqtrade-candidates\..\live", "unsafe"),
            ("candidate_root", r"\\host\share\candidate", "unc"),
            ("candidate_root", r"D:\quant-fabric\freqtrade-candidates\x:stream", "unsafe"),
            ("candidate_root", r"D:\quant-fabric\freqtrade-candidates\NUL", "unsafe"),
            ("candidate_root", r"D:\quant-fabric\freqtrade-candidates\x.", "unsafe"),
        ):
            with self.subTest(key=key, value=value):
                request = dict(self.request, **{key: value})
                self.assert_failed(self.execute(request), reason)
        for bad in (False, True, None, {}, "2026.9"):
            self.assert_failed(upgrade.execute_staged_upgrade("task", {"versioned_upgrade": bad}, self.policy,
                                                             run_process=self.runner), "versioned_upgrade" if not isinstance(bad, dict) else "fields")
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.root.exists())

    def test_missing_fields_policy_or_mixed_legacy_are_rejected(self):
        for key in upgrade._REQUIRED:
            request = dict(self.request)
            del request[key]
            self.assert_failed(self.execute(request), "fields")
        mixed = {"versioned_upgrade": self.request, "allow_pypi_fallback": True}
        self.assert_failed(upgrade.execute_staged_upgrade("task", mixed, self.policy,
                                                         run_process=self.runner), "legacy")
        policy = copy.deepcopy(self.policy)
        policy["approved_patches"][self.request["patch_source"]]["commit"] = "0" * 40
        self.assert_failed(self.execute(policy=policy), "binding")
        for key, value in (("reserve_bytes", 0), ("peak_bytes", True), ("python_executable", "python")):
            self.assertFalse(self.execute(policy=dict(self.policy, **{key: value}))["status_ok"])
        self.assertEqual(self.runner.calls, [])

    def test_live_disk_identity_system_flags_and_capacity_fail_before_writes(self):
        for key, value, reason in (
            ("volume_id", "changed", "identity"), ("boot_volume", True, "non_system"),
            ("system_volume", True, "non_system"), ("system_drive", "D:", "non_system"),
            ("system_drive", "", "non_system"), ("drive_type", 4, "non_system"),
            ("filesystem", "FAT32", "filesystem"), ("free_bytes", 1024, "space"),
            ("free_bytes", "330895028224", "space"),
        ):
            with self.subTest(key=key):
                old = self.volume[key]
                self.volume[key] = value
                self.assert_failed(self.execute(), reason)
                self.volume[key] = old
                self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_patch_bytes_and_reparse_ancestors_fail_closed(self):
        self.patch_path.write_bytes(b"tampered")
        self.assert_failed(self.execute(), "hash_mismatch")
        self.patch_path.write_bytes(b"controlled patch fixture\n")
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        self.root.symlink_to(elsewhere, target_is_directory=True)
        self.assert_failed(self.execute(), "reparse")
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_non_windows_never_installs(self):
        with mock.patch.object(upgrade.platform, "system", return_value="Darwin"):
            self.assert_failed(self.execute(), "native_windows")
        self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_read_only_observation_requires_no_policy_and_writes_no_candidate(self):
        with mock.patch.dict(os.environ, {"TEMP": r"D:\process-temp", "TMP": r"D:\process-tmp"}):
            result = upgrade.execute_staged_upgrade("observe", {"versioned_upgrade": {"observe_only": True}},
                                                    {}, run_process=self.runner)
        self.assertTrue(result["status_ok"], result)
        self.assertFalse(result["install_success"])
        self.assertEqual(result["volume_observation"]["volume_id"], self.volume["volume_id"])
        self.assertEqual(result["process_temp"]["TEMP"], r"D:\process-temp")
        self.assertEqual(result["process_temp"]["TMP"], r"D:\process-tmp")
        upgrade._volume_probe.assert_called_once_with(self.runner, capacity=True)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_real_normalized_observe_envelope_through_worker_handler(self):
        params = normalized_install_envelope({"versioned_upgrade": {"observe_only": True}})
        self.assertEqual(params, {"versioned_upgrade": {"observe_only": True},
                                  "live_forbidden": True, "deploy_forbidden": True})
        original = copy.deepcopy(params)
        handler, _ = extracted_handler()
        worker = types.SimpleNamespace(config={}, _run_process=self.runner,
                                       _finalize_light_evidence=lambda task, kind, ev, et: ev)
        with mock.patch.dict(sys.modules, {"qf_freqtrade_staged_upgrade": upgrade}), \
                mock.patch.object(upgrade, "load_packaged_policy", side_effect=AssertionError("observe needs no policy")):
            result = handler(worker, "normalized-observe", params)
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["phase"], "READ_ONLY_OBSERVED")
        self.assertEqual(params, original)
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.root.exists())

    def test_real_normalized_install_envelope_through_worker_handler(self):
        params = normalized_install_envelope({"versioned_upgrade": self.request})
        original = copy.deepcopy(params)
        self.assertIs(params["live_forbidden"], True)
        self.assertIs(params["deploy_forbidden"], True)
        self.assertEqual(upgrade.validate_request(params, self.policy),
                         upgrade.validate_request({"versioned_upgrade": self.request}, self.policy))
        handler, _ = extracted_handler()
        worker = types.SimpleNamespace(config={"freqtrade_staged_upgrade": self.policy}, _run_process=self.runner,
                                       _finalize_light_evidence=lambda task, kind, ev, et: ev)
        with mock.patch.dict(sys.modules, {"qf_freqtrade_staged_upgrade": upgrade}):
            result = handler(worker, "normalized-install", params)
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["phase"], "CANDIDATE_READY_NOT_ACTIVATED")
        self.assertEqual(params, original)

    def test_envelope_accepts_only_exact_true_guards_and_no_legacy_options(self):
        for request in ({"observe_only": True}, self.request):
            for guard in ("live_forbidden", "deploy_forbidden"):
                for bad in (False, 0, 1, "true", "True", None, [], {}):
                    with self.subTest(request=request, guard=guard, bad=bad):
                        params = normalized_install_envelope({"versioned_upgrade": request, guard: bad})
                        with mock.patch.object(upgrade, "load_packaged_policy", side_effect=AssertionError("no policy read")):
                            result = upgrade.execute_staged_upgrade("invalid", params, {},
                                                                   run_process=self.runner, worker=object())
                        self.assert_failed(result, "envelope_guards_must_be_boolean_true")
            for option in ("install_path", "allow_pypi_fallback", "policy_path", "unexpected"):
                params = normalized_install_envelope({"versioned_upgrade": request, option: True})
                self.assert_failed(upgrade.execute_staged_upgrade("invalid", params, self.policy,
                                                                  run_process=self.runner), "legacy_options")
        upgrade._volume_probe.assert_not_called()
        self.assertEqual(self.runner.calls, [])
        self.assertFalse(self.root.exists())

    def test_absent_or_single_true_guard_retains_request_identity(self):
        for guards in ({}, {"live_forbidden": True}, {"deploy_forbidden": True},
                       {"live_forbidden": True, "deploy_forbidden": True}):
            params = {"versioned_upgrade": self.request, **guards}
            self.assertEqual(upgrade.validate_request(params, self.policy)[0], self.request)

    def test_success_retry_revalidates_without_install_or_replacing_original_logs(self):
        first = self.execute()
        state_path = Path(first["candidate_path"]) / "state.json"
        before_state = state_path.read_bytes()
        freeze = Path(first["pip_freeze_path"]).read_bytes()
        self.runner.calls.clear()
        retry = self.execute()
        self.assertTrue(retry["status_ok"], retry)
        self.assertTrue(retry["install_already_satisfied"])
        self.assertEqual(before_state, state_path.read_bytes())
        self.assertEqual(freeze, Path(first["pip_freeze_path"]).read_bytes())
        commands = [part for command, _, _ in self.runner.calls for part in command]
        for forbidden in ("install", "fetch", "apply", "checkout", "venv"):
            self.assertNotIn(forbidden, commands)
        self.assertIn("check", commands)
        self.assertNotEqual(first["logs_path"], retry["logs_path"])

    def test_retry_detects_changed_source_environment_or_imports(self):
        first = self.execute()
        original = (Path(first["candidate_path"]) / "state.json").read_bytes()
        for field, reason in (("bad_head", "head"), ("bad_tree", "tree"),
                              ("bad_location", "outside_candidate"), ("bad_client", "loaded_version"),
                              ("bad_version", "cli_version"), ("bad_prefix", "python_invalid"),
                              ("changed_freeze", "freeze_changed"), ("bad_modes", "links")):
            with self.subTest(field=field):
                setattr(self.runner, field, True)
                self.assert_failed(self.execute(), reason)
                setattr(self.runner, field, False)
                self.assertEqual(original, (Path(first["candidate_path"]) / "state.json").read_bytes())

    def test_tag_mismatch_no_checkout_no_fallback(self):
        self.runner.bad_tag = True
        result = self.execute()
        self.assert_failed(result, "tag_commit")
        self.assertNotIn("checkout", [part for command, _, _ in self.runner.calls for part in command])

    def test_regular_failure_keeps_candidate_and_requires_explicit_new_attempt(self):
        self.runner.fail_step = "dependencies"
        failed = self.execute()
        self.assert_failed(failed, "dependencies")
        self.assertTrue(Path(failed["failed_pip_freeze_path"]).exists())
        path = Path(failed["candidate_path"])
        saved = {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}
        self.runner.fail_step = None
        self.runner.calls.clear()
        self.assert_failed(self.execute(), "explicit_recovery")
        self.assertEqual(self.runner.calls, [])
        recovered = self.execute(dict(self.request, attempt_id="second", recovery_from="first"))
        self.assertTrue(recovered["status_ok"], recovered)
        self.assertNotEqual(recovered["candidate_path"], failed["candidate_path"])
        self.assertEqual(recovered["preserved_failed_candidate"], failed["candidate_path"])
        self.assertEqual(saved, {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()})

    def test_timeout_retains_lock_and_blocks_recovery_without_process_reconciliation(self):
        self.runner.timeout_step = "dependencies"
        failed = self.execute()
        self.assert_failed(failed, "dependencies")
        lock = self.root / ".staged-upgrade.lock"
        self.assertTrue(lock.exists())
        self.assertEqual(json.loads((Path(failed["candidate_path"]) / "state.json").read_text())["status"], "RECOVERY_REQUIRED")
        self.runner.calls.clear()
        retry = self.execute(dict(self.request, attempt_id="new", recovery_from="first"))
        self.assert_failed(retry, "File exists")
        self.assertTrue(lock.exists())
        self.assertEqual(self.runner.calls, [])

    def test_hard_stop_retains_started_record_and_lock(self):
        self.runner.crash_step = "dependencies"
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertTrue((self.root / ".staged-upgrade.lock").exists())
        candidate = next(p for p in self.root.iterdir() if p.is_dir())
        self.assertEqual(json.loads((candidate / "state.json").read_text())["status"], "BUILDING")
        records = [json.loads(p.read_text()) for p in candidate.glob("logs/*/*dependencies.json")]
        self.assertEqual(records[0]["status"], "STARTED")

    def test_existing_unknown_candidate_is_never_deleted_or_adopted(self):
        self.runner.fail_step = "init"
        result = self.execute()
        path = Path(result["candidate_path"])
        (path / "state.json").write_text("{}")
        (path / "sole-recovery.bin").write_bytes(b"keep")
        self.assert_failed(self.execute(), "explicit_recovery")
        self.assertEqual((path / "sole-recovery.bin").read_bytes(), b"keep")

    def test_disk_pressure_after_venv_and_after_install_cannot_mark_ready(self):
        for step in ("create-venv", "pip-freeze"):
            with self.subTest(step=step):
                request = dict(self.request, attempt_id=step)
                self.volume["free_bytes"] = 330895028224
                self.runner.after = lambda current, path: self.volume.update(free_bytes=1) if current == step else None
                self.assert_failed(self.execute(request), "space")

    def test_recovery_cannot_reference_ready_or_different_identity(self):
        self.assertTrue(self.execute()["status_ok"])
        self.assert_failed(self.execute(dict(self.request, attempt_id="next", recovery_from="first")), "matching_failed")

    def test_pip_check_and_each_mandatory_step_failure_prevent_ready(self):
        for step in ("init", "remote", "fetch-tag", "checkout", "patch-check", "patch-apply",
                     "create-venv", "build-tools", "dependencies", "pip-check", "version",
                     "client-version", "load-location", "pip-freeze"):
            with self.subTest(step=step):
                self.runner.fail_step = step
                result = self.execute(dict(self.request, attempt_id="fail-" + step))
                self.assert_failed(result, "step_failed:" + step)
                self.assertEqual(json.loads((Path(result["candidate_path"]) / "state.json").read_text())["status"], "FAILED")

    def test_ready_receipt_write_failure_is_not_success(self):
        original = upgrade._write_json

        def fail_ready(path, value):
            if path.name == "state.json" and value.get("status") == "READY":
                raise OSError("injected ready receipt failure")
            return original(path, value)

        with mock.patch.object(upgrade, "_write_json", side_effect=fail_ready):
            result = self.execute()
        self.assert_failed(result, "ready receipt failure")
        self.assertEqual(json.loads((Path(result["candidate_path"]) / "state.json").read_text())["status"], "FAILED")

    def test_unrecordable_failure_retains_lock(self):
        original = upgrade._write_json
        self.runner.fail_step = "init"

        def fail_receipt(path, value):
            if path.name == "state.json" and value.get("status") == "FAILED":
                raise OSError("injected state disk failure")
            return original(path, value)

        with mock.patch.object(upgrade, "_write_json", side_effect=fail_receipt):
            result = self.execute()
        self.assertFalse(result["status_ok"])
        self.assertTrue(result["state_write_failed"])
        self.assertTrue((self.root / ".staged-upgrade.lock").exists())

    def test_lock_content_and_other_owner_are_preserved(self):
        self.root.mkdir()
        lock = self.root / ".staged-upgrade.lock"
        lock.write_bytes(b"other owner")
        self.assert_failed(self.execute(), "File exists")
        self.assertEqual(lock.read_bytes(), b"other owner")
        self.assertEqual(self.runner.calls, [])

    def test_nested_junction_and_hardlink_rejected_before_descent(self):
        plain = self.base / "plain"
        plain.mkdir()
        child = plain / "child"
        child.write_bytes(b"fixture")
        os.link(child, plain / "hardlink")
        with self.assertRaisesRegex(ValueError, "hardlink"):
            upgrade._assert_plain(plain, tree=True)
        (plain / "hardlink").unlink()
        real_lstat = Path.lstat

        def junction(path):
            result = real_lstat(path)
            if path == child:
                return types.SimpleNamespace(st_mode=result.st_mode, st_nlink=1, st_file_attributes=0x400)
            return result

        with mock.patch.object(Path, "lstat", junction), self.assertRaisesRegex(ValueError, "reparse"):
            upgrade._assert_plain(plain, tree=True)


class PreparedArchiveTests(unittest.TestCase):
    assert_failed = UpgradeTests.assert_failed

    def setUp(self):
        UpgradeTests.setUp(self)
        self.package = self.base / "release"
        (self.package / "freqtrade-staged").mkdir(parents=True)
        self.request["source_mode"] = "prepared_archive"
        self.policy["source_mode"] = "prepared_archive"
        del self.policy["git_executable"]
        self.git.unlink()
        self.bodies = {name: b"fixture\n" for name in upgrade.REQUIREMENTS + (
            "pyproject.toml", "ft_client/pyproject.toml", "freqtrade/__init__.py",
            "ft_client/freqtrade_client/__init__.py", upgrade.BOT_FILE, "LICENSE", upgrade.LICENSE_FILE)}
        self.bodies[upgrade.BOT_FILE] = b"patched bot fixture\n"
        for patcher in (mock.patch.object(upgrade, "__file__", str(self.package / SOURCE.name)),
                        mock.patch.object(upgrade, "BOT_SHA256", upgrade._sha(self.bodies[upgrade.BOT_FILE]))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.write_archive()

    def write_archive(self, *, entries=None, change=None):
        path = self.package / upgrade.SOURCE_ARCHIVE
        with warnings.catch_warnings(), zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
            warnings.simplefilter("ignore", UserWarning)
            for name, body in entries if entries is not None else self.bodies.items():
                bundle.writestr(name, body)
        manifest = {
            "schema": upgrade.SOURCE_SCHEMA, "official_repo": upgrade.OFFICIAL_REPO,
            "tag": upgrade.TAG, "commit": upgrade.COMMIT, "patch_sha256": upgrade.PATCH_SHA256,
            "bot_sha256": upgrade.BOT_SHA256, "archive": upgrade.SOURCE_ARCHIVE_NAME,
            "archive_sha256": upgrade._file_sha(path), "archive_bytes": path.stat().st_size,
            "unpacked_bytes": sum(map(len, self.bodies.values())),
            "files": [{"path": name, "size_bytes": len(body), "sha256": upgrade._sha(body)}
                      for name, body in self.bodies.items()],
            "git_metadata_included": False, "secrets_or_live_state_included": False,
            "only_patched_file": upgrade.BOT_FILE, "normalizations": [dict(upgrade.LICENSE_NORMALIZATION)],
        }
        if change:
            change(manifest)
        target = self.package / upgrade.SOURCE_MANIFEST
        target.write_bytes(upgrade._json_bytes(manifest))
        self.policy["prepared_archive"] = {"archive_sha256": upgrade._file_sha(path),
                                            "manifest_sha256": upgrade._file_sha(target)}
        return manifest

    def execute(self, request=None):
        params = normalized_install_envelope({"versioned_upgrade": request or self.request})
        handler, _ = extracted_handler()
        worker = types.SimpleNamespace(config={}, _run_process=self.runner,
                                       _finalize_light_evidence=lambda task, kind, ev, et: ev)
        with mock.patch.object(upgrade, "load_packaged_policy", return_value=copy.deepcopy(self.policy)), \
                mock.patch.dict(sys.modules, {"qf_freqtrade_staged_upgrade": upgrade}):
            return handler(worker, "archive-test", params)

    def test_normalized_handler_installs_without_git_and_preserves_full_evidence(self):
        result = self.execute()
        self.assertTrue(result["status_ok"], result)
        self.assertIsNone(result["patched_tree"])
        self.assertEqual(result["source_file_count"], len(self.bodies))
        self.assertEqual(result["prepared_archive"], self.policy["prepared_archive"])
        self.assertFalse(result["production_switched"])
        candidate = Path(result["candidate_path"])
        self.assertEqual((candidate / "repo/ft_client/LICENSE").read_bytes(), (candidate / "repo/LICENSE").read_bytes())
        self.assertFalse((candidate / "repo/.git").exists())
        self.assertEqual(upgrade._file_sha(candidate / "source-manifest.json"), self.policy["prepared_archive"]["manifest_sha256"])
        self.assertEqual(json.loads((Path(result["logs_path"]) / "source-archive.json").read_text())["status"], "VERIFIED")
        self.assertTrue(Path(result["pip_freeze_path"]).stat().st_size > 15000)
        self.assertTrue(any(step.get("pip_log_sha256") for step in result["log_steps"]))
        self.assertFalse(any(step["step"] in {"init", "fetch-tag", "patch-apply", "head"} for step in result["log_steps"]))
        for args, _, _ in self.runner.calls:
            if "-I" in args:
                self.assertIn("-B", args)
        self.assertEqual((self.old / "venv-marker").read_bytes(), b"2026.8")
        self.runner.calls.clear()
        retried = self.execute()
        self.assertTrue(retried["install_already_satisfied"], retried)
        self.assertFalse(any("install" in args or "venv" in args for args, _, _ in self.runner.calls))
        self.assertTrue((Path(result["logs_path"]) / "source-archive.json").is_file())

    def test_archive_requires_package_and_rejects_mixed_modes_or_task_paths(self):
        direct = upgrade.execute_staged_upgrade("task", {"versioned_upgrade": self.request},
                                                self.policy, run_process=self.runner)
        self.assert_failed(direct, "requires_packaged_policy")
        for key in ("archive_url", "archive_path", "manifest_path", "git_executable"):
            with self.subTest(key=key):
                self.assert_failed(self.execute(dict(self.request, **{key: "arbitrary"})), "fields_mismatch")
        self.policy["git_executable"] = r"C:\Git\git.exe"
        self.assert_failed(self.execute(), "mixed_or_invalid_archive")
        del self.policy["git_executable"]
        self.policy["prepared_archive"]["path"] = "arbitrary"
        self.assert_failed(self.execute(), "mixed_or_invalid_archive")
        del self.policy["prepared_archive"]["path"]
        self.assert_failed(self.execute(dict(self.request, source_mode="git")), "source_mode_mismatch")
        self.policy["source_mode"] = "git"
        self.assert_failed(self.execute(dict(self.request, source_mode="git")), "mixed_or_invalid_git")
        self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_archive_and_manifest_tamper_fail_before_candidate_writes(self):
        for relative in (upgrade.SOURCE_ARCHIVE, upgrade.SOURCE_MANIFEST):
            with self.subTest(relative=relative):
                self.write_archive()
                path = self.package / relative
                path.write_bytes(path.read_bytes() + b"tampered")
                self.assert_failed(self.execute(), "prepared_source_hash_mismatch")
                self.assertFalse(self.root.exists())

    def test_manifest_fixed_identities_and_only_license_normalization(self):
        cases = [("official_repo", "https://other.invalid"), ("tag", "stable"), ("commit", "0" * 40),
                 ("patch_sha256", "0" * 64), ("bot_sha256", "0" * 64), ("only_patched_file", "other.py"),
                 ("archive", "arbitrary.zip"), ("archive_bytes", 1), ("unpacked_bytes", 1),
                 ("git_metadata_included", 0), ("secrets_or_live_state_included", True),
                 ("normalizations", []), ("normalizations", [dict(upgrade.LICENSE_NORMALIZATION, target="../../secret")])]
        for key, value in cases:
            with self.subTest(key=key):
                self.write_archive(change=lambda m: m.update({key: value}))
                self.assertFalse(self.execute()["status_ok"])
                self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_manifest_path_collisions_traversal_reserved_names_and_file_parent(self):
        for bad in ("../escape", "/escape", "a\\b", "a:stream", "NUL", "x.", ".git/config", "A/../b"):
            with self.subTest(bad=bad):
                self.write_archive(change=lambda m: m["files"][0].update(path=bad))
                self.assert_failed(self.execute(), "unsafe_source_path")
        for names in (("LICENSE",), ("license",), ("freqtrade",), ("FREQTRADE/extra",),
                      ("freqtrade.egg-info/PKG-INFO",)):
            self.write_archive(change=lambda m: m["files"].extend(
                {"path": name, "size_bytes": 0, "sha256": upgrade._sha(b"")} for name in names))
            self.assertFalse(self.execute()["status_ok"])
        self.assertFalse(self.root.exists())

    def test_manifest_count_size_missing_license_and_duplicate_json_keys(self):
        self.write_archive(change=lambda m: m["files"].pop())
        self.assert_failed(self.execute(), "required_source_file_missing")
        self.write_archive(change=lambda m: m["files"][0].update(size_bytes=upgrade.MAX_SOURCE_BYTES + 1))
        self.assert_failed(self.execute(), "invalid_source_file_identity")
        self.write_archive(change=lambda m: m["files"][-1].update(sha256="0" * 64))
        self.assert_failed(self.execute(), "materialized_license_mismatch")
        self.write_archive()
        with mock.patch.object(upgrade, "MAX_SOURCE_FILES", 2):
            self.assert_failed(self.execute(), "source_file_count_limit")
        path = self.package / upgrade.SOURCE_MANIFEST
        path.write_bytes(b'{"schema":1,"schema":2}')
        self.policy["prepared_archive"]["manifest_sha256"] = upgrade._file_sha(path)
        self.assert_failed(self.execute(), "duplicate_manifest_key")
        self.assertFalse(self.root.exists())

    def test_archive_missing_extra_duplicate_symlink_and_traversal_entries(self):
        good = list(self.bodies.items())
        linked = zipfile.ZipInfo(good[0][0])
        linked.create_system = 3
        linked.external_attr = (stat.S_IFLNK | 0o777) << 16
        directory = zipfile.ZipInfo(good[0][0] + "/")
        directory.external_attr = (stat.S_IFDIR | 0o755) << 16
        variants = [good[:-1], good + [("extra.txt", b"extra")], good[:-1] + [good[0]],
                    [(linked, b"target")] + good[1:], [("../escape", b"x")] + good[1:],
                    [(directory, b"")] + good[1:]]
        for index, entries in enumerate(variants):
            with self.subTest(index=index):
                self.write_archive(entries=entries)
                result = self.execute(dict(self.request, attempt_id="badzip" + str(index)))
                self.assertFalse(result["status_ok"], result)
                self.assertFalse((Path(result["candidate_path"]) / "repo").exists())
        self.assertEqual(self.runner.calls, [])
        self.assertFalse((self.base / "escape").exists())

    def test_archive_member_hash_failure_is_preserved_without_retry(self):
        entries = [(name, b"z" * len(body) if name == "LICENSE" else body) for name, body in self.bodies.items()]
        self.write_archive(entries=entries)
        result = self.execute()
        self.assert_failed(result, "archive_file_hash_mismatch")
        candidate = Path(result["candidate_path"])
        self.assertEqual(json.loads((candidate / "state.json").read_text())["status"], "FAILED")
        self.assertEqual(json.loads((Path(result["logs_path"]) / "source-archive.json").read_text())["status"], "FAILED")
        self.assert_failed(self.execute(), "explicit_recovery")
        self.assertFalse((self.root / ".staged-upgrade.lock").exists())
        self.assertEqual(self.runner.calls, [])

    def test_dependency_failure_recovery_keeps_same_archive_identity_and_full_logs(self):
        self.runner.fail_step = "dependencies"
        first = self.execute()
        self.assert_failed(first, "dependencies")
        self.assertTrue(Path(first["failed_pip_freeze_path"]).is_file())
        self.runner.fail_step = None
        second = self.execute(dict(self.request, attempt_id="second", recovery_from="first"))
        self.assertTrue(second["status_ok"], second)
        self.assertEqual(second["preserved_failed_candidate"], first["candidate_path"])
        self.assertTrue(Path(first["source_manifest_path"]).is_file())

    def test_archive_hash_pins_are_part_of_candidate_identity(self):
        first = self.execute()
        self.assertTrue(first["status_ok"], first)
        path = self.package / upgrade.SOURCE_MANIFEST
        path.write_bytes(path.read_bytes() + b"\n")
        self.policy["prepared_archive"]["manifest_sha256"] = upgrade._file_sha(path)
        second = self.execute()
        self.assertTrue(second["status_ok"], second)
        self.assertNotEqual(first["request_identity"], second["request_identity"])
        self.assertNotEqual(first["candidate_path"], second["candidate_path"])

    def test_source_tamper_missing_extra_files_and_directories_block_ready_retry(self):
        result = self.execute()
        repo = Path(result["candidate_path"]) / "repo"
        target = repo / upgrade.BOT_FILE
        original = target.read_bytes()
        target.write_bytes(b"tampered")
        self.assert_failed(self.execute(), "installed_source_changed")
        target.unlink()
        self.assert_failed(self.execute(), "installed_source_file_missing")
        target.write_bytes(original)
        (repo / "extra.py").write_bytes(b"x")
        self.assert_failed(self.execute(), "unexpected_source_file")
        (repo / "extra.py").unlink()
        (repo / "unknown-empty").mkdir()
        self.assert_failed(self.execute(), "unexpected_source_directory")

    def test_only_known_editable_metadata_is_allowed_and_frozen_on_retry(self):
        def metadata(step, candidate):
            if step == "dependencies":
                for name in upgrade._BUILD_METADATA_ROOTS:
                    root = candidate / "repo" / name
                    root.mkdir()
                    (root / "PKG-INFO").write_bytes(b"generated metadata")
        self.runner.after = metadata
        first = self.execute()
        self.assertTrue(first["status_ok"], first)
        self.assertTrue(self.execute()["install_already_satisfied"])
        path = Path(first["candidate_path"]) / "repo/freqtrade.egg-info/PKG-INFO"
        path.write_bytes(b"changed")
        self.assert_failed(self.execute(), "generated_metadata_changed")
        path.with_name("arbitrary.py").write_bytes(b"x")
        self.assert_failed(self.execute(), "unexpected_source_file")

    def test_mutation_during_pip_and_timeout_never_mark_ready(self):
        self.runner.after = lambda step, candidate: (candidate / "repo" / upgrade.BOT_FILE).write_bytes(b"tamper") if step == "dependencies" else None
        self.assert_failed(self.execute(), "installed_source_changed")
        self.runner.after = None
        self.runner.timeout_step = "dependencies"
        result = self.execute(dict(self.request, attempt_id="timeout"))
        self.assert_failed(result, "dependencies")
        self.assertTrue((self.root / ".staged-upgrade.lock").exists())

    def test_pycache_is_not_a_blanket_source_integrity_exception(self):
        result = self.execute()
        self.assertTrue(result["status_ok"], result)
        cache = Path(result["candidate_path"]) / "repo/freqtrade/__pycache__"
        cache.mkdir()
        (cache / "__init__.cpython-311.pyc").write_bytes(b"unverified executable bytecode")
        self.assert_failed(self.execute(), "unexpected_source_directory")


class RuntimeSubsetTests(unittest.TestCase):
    assert_failed = UpgradeTests.assert_failed
    write_archive = PreparedArchiveTests.write_archive
    execute = PreparedArchiveTests.execute

    def setUp(self):
        PreparedArchiveTests.setUp(self)
        self.bodies["runtime-extra.txt"] = b"must also be retained\n"
        parent = dict(self.bodies)
        parent.update({prefix + "fixture.bin": b"excluded development fixture" for prefix in upgrade.EXCLUDED_PREFIXES})
        rows = [{"path": name, "size_bytes": len(body), "sha256": upgrade._sha(body)} for name, body in parent.items()]
        inventory_hash = upgrade._sha(upgrade._json_bytes(sorted(rows, key=lambda row: row["path"])))
        patcher = mock.patch.object(upgrade, "PARENT_INVENTORY_SHA256", inventory_hash)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.excluded = [dict(row, reason=next(reason for prefix, reason in upgrade.EXCLUDED_PREFIXES.items()
                                             if row["path"].startswith(prefix)))
                         for row in rows if row["path"] not in self.bodies]
        self.write_subset()

    def write_subset(self, change=None):
        def amend(manifest):
            manifest.update(schema=upgrade.RUNTIME_SOURCE_SCHEMA, archive=upgrade.RUNTIME_ARCHIVE_NAME,
                            source_scope="runtime_without_development_assets",
                            parent_archive_sha256=upgrade.PARENT_ARCHIVE_SHA256,
                            excluded_files=copy.deepcopy(self.excluded))
            if change:
                change(manifest)
        return self.write_archive(change=amend)

    def test_subset_install_retry_and_preserved_lineage_without_new_task_fields(self):
        result = self.execute()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["source_scope"], "runtime_without_development_assets")
        self.assertEqual(result["excluded_file_count"], 4)
        self.assertEqual(result["parent_archive_sha256"], upgrade.PARENT_ARCHIVE_SHA256)
        self.assertEqual(result["parent_inventory_sha256"], upgrade.PARENT_INVENTORY_SHA256)
        preserved = json.loads(Path(result["source_manifest_path"]).read_bytes())
        self.assertEqual(preserved["excluded_files"], self.excluded)
        for prefix in upgrade.EXCLUDED_PREFIXES:
            self.assertFalse((Path(result["candidate_path"]) / "repo" / prefix).exists())
        self.assertTrue(self.execute()["install_already_satisfied"])
        self.assertFalse(any("git.exe" in args[0] for args, _, _ in self.runner.calls))

    def test_subset_identity_schema_scope_archive_and_parent_are_strict(self):
        for key, value in (("schema", "unknown_schema"), ("schema", upgrade.SOURCE_SCHEMA),
                           ("archive", upgrade.SOURCE_ARCHIVE_NAME), ("parent_archive_sha256", "0" * 64),
                           ("source_scope", "arbitrary_subset"), ("parent_manifest_sha256", "0" * 64)):
            with self.subTest(key=key):
                self.write_subset(lambda manifest: manifest.update({key: value}))
                self.assert_failed(self.execute(), "prepared_source_identity_mismatch")
                self.assertFalse(self.root.exists())

    def test_exclusion_inventory_cannot_be_missing_duplicated_or_fabricated(self):
        changes = [lambda m: m["excluded_files"].pop(),
                   lambda m: m["excluded_files"].append(dict(m["excluded_files"][0])),
                   lambda m: m["excluded_files"][0].update(sha256="0" * 64),
                   lambda m: m["excluded_files"][0].update(size_bytes=1),
                   lambda m: m["excluded_files"][0].update(path="docs/invented.txt"),
                   lambda m: m["excluded_files"][0].update(reason="omit_anything"),
                   lambda m: m["excluded_files"][0].update(size_bytes=True),
                   lambda m: m.update(excluded_files=[])]
        for change in changes:
            with self.subTest(change=change):
                self.write_subset(change)
                self.assertFalse(self.execute()["status_ok"])
                self.assertFalse(self.root.exists())
        self.assertEqual(self.runner.calls, [])

    def test_exclusions_are_only_exact_development_prefixes_with_matching_reasons(self):
        for path in ("freqtrade/main.py", "tests-other/file", "Docs/file", "docs/../freqtrade/main.py", ".githubx/file"):
            self.write_subset(lambda m: m["excluded_files"][0].update(path=path))
            self.assertFalse(self.execute()["status_ok"])
        for index, prefix in enumerate(upgrade.EXCLUDED_PREFIXES):
            self.write_subset(lambda m: m["excluded_files"][index].update(reason="upstream_ci_not_runtime" if
                                                                        prefix != ".github/" else "upstream_documentation_not_runtime"))
            self.assert_failed(self.execute(), "excluded_inventory_mismatch")
        self.assertFalse(self.root.exists())

    def test_retained_optional_source_is_byte_exact_not_just_required_files(self):
        original = dict(self.bodies)
        del self.bodies["runtime-extra.txt"]
        self.write_subset()
        self.assert_failed(self.execute(), "parent_inventory_mismatch")
        self.bodies = dict(original, **{"runtime-extra.txt": b"changed"})
        self.write_subset()
        self.assert_failed(self.execute(), "parent_inventory_mismatch")
        self.bodies = dict(original, **{"arbitrary-new.txt": b"new"})
        self.write_subset()
        self.assert_failed(self.execute(), "parent_inventory_mismatch")
        self.assertFalse(self.root.exists())

    def test_development_files_cannot_be_retained_or_overlap_the_two_lists(self):
        self.bodies[self.excluded[0]["path"]] = b"excluded development fixture"
        self.write_subset()
        self.assert_failed(self.execute(), "contains_development_asset")
        self.assertFalse(self.root.exists())

    def test_inventory_order_is_irrelevant_but_failed_install_and_source_checks_remain(self):
        self.write_subset(lambda m: (m["files"].reverse(), m["excluded_files"].reverse()))
        self.runner.fail_step = "dependencies"
        result = self.execute()
        self.assert_failed(result, "dependencies")
        self.runner.fail_step = None
        recovered = self.execute(dict(self.request, attempt_id="next", recovery_from="first"))
        self.assertTrue(recovered["status_ok"], recovered)
        (Path(recovered["candidate_path"]) / "repo/runtime-extra.txt").write_bytes(b"changed")
        self.assert_failed(self.execute(dict(self.request, attempt_id="next")), "installed_source_changed")


class NativeAdapterTests(unittest.TestCase):
    def test_isolated_python_explicit_no_bytecode_flag_prevents_source_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "tiny_fixture.py").write_text("value = 1\n")
            result = subprocess.run([sys.executable, "-I", "-B", "-c",
                                     "import sys; sys.path.insert(0, sys.argv[1]); import tiny_fixture", str(root)],
                                    cwd=root, env={}, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((root / "__pycache__").exists())

    def test_volume_probe_is_read_only_and_checks_process_result(self):
        runner = mock.Mock(return_value={"returncode": 0, "_stdout_full": '{"volume_id":"fixture"}'})
        with mock.patch.dict(os.environ, {"SystemRoot": r"C:\Windows"}):
            self.assertEqual(upgrade._volume_probe(runner), {"volume_id": "fixture"})
            script = runner.call_args.args[0][-1]
            for fragment in ("Get-CimInstance Win32_Volume", "DeviceID", "BootVolume", "SystemVolume", "FreeSpace", "$env:TEMP"):
                self.assertIn(fragment, script)
            self.assertNotIn("Get-Partition", script)
            self.assertNotIn("Win32_VideoController", script)
            runner.return_value = {"returncode": 124, "timeout": True}
            with self.assertRaisesRegex(ValueError, "volume_probe_failed"):
                upgrade._volume_probe(runner)

    def test_capacity_metadata_is_bounded_read_only_and_reports_raw_gpu_memory(self):
        payload = {"volume_id": "D-fixture", "capacity": {
            "d_partition_disk": {"status": "OBSERVED", "disk_number": 1, "disk_unique_id": "fixture-disk"},
            "memory": {"status": "OBSERVED", "total_visible_bytes": 64 * 1024 ** 3,
                       "available_physical_bytes": 12 * 1024 ** 3},
            "gpu": {"status": "OBSERVED", "adapters": [{"name": "fixture GPU", "adapter_ram_reported_bytes": 4293918720}]},
        }}
        runner = mock.Mock(return_value={"returncode": 0, "_stdout_full": json.dumps(payload)})
        with mock.patch.dict(os.environ, {"SystemRoot": r"C:\Windows"}):
            self.assertEqual(upgrade._volume_probe(runner, capacity=True), payload)
        self.assertEqual(runner.call_args.kwargs["timeout"], 30)
        script = runner.call_args.args[0][-1]
        for fragment in ("Get-Partition -DriveLetter D", "Get-Disk -Number $p.DiskNumber", "$d.UniqueId",
                         "$d.BusType", "$d.IsBoot", "$d.IsSystem", "TotalVisibleMemorySize",
                         "FreePhysicalMemory", "Name,AdapterRAM", "-OperationTimeoutSec 5",
                         "Select-Object -First 8", "above 4 GiB", "Get-Item -LiteralPath", "ReparsePoint",
                         "REPARSE_DETECTED_NOT_FOLLOWED", "exists=$null", "status='UNAVAILABLE'"):
            self.assertIn(fragment, script)
        for forbidden in ("Set-", "New-", "Start-", "Remove-", "Get-Process", "-Recurse", "Win32_Processor", "nvidia-smi"):
            self.assertNotIn(forbidden, script)

    def test_capacity_timeout_and_invalid_output_do_not_become_success(self):
        with mock.patch.dict(os.environ, {"SystemRoot": r"C:\Windows"}):
            for response in ({"returncode": 124, "timeout": True}, {"returncode": 1},
                             {"returncode": 0, "_stdout_full": "not json"}):
                runner = mock.Mock(return_value=response)
                with self.subTest(response=response), self.assertRaises(ValueError):
                    upgrade._volume_probe(runner, capacity=True)
                runner.assert_called_once()

    @unittest.skipUnless(shutil.which("git"), "local Git required for isolated patch plumbing test")
    def test_real_git_patch_index_tree_and_dirty_detection_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "logs").mkdir()
            (root / "empty-hooks").mkdir()
            git = upgrade._git({"git_executable": shutil.which("git")}, root)

            def runner(command, *, cwd, timeout, env, capture_full):
                result = subprocess.run(command, cwd=cwd, env=env, timeout=timeout,
                                        capture_output=True, text=True, check=False)
                return {"returncode": result.returncode, "_stdout_full": result.stdout,
                        "_stderr_full": result.stderr}

            commands = upgrade._Commands(runner, root, root / "logs")
            repo = root / "repo"
            commands.run("init", git + ["init", "--template=" + str(root / "empty-hooks"), str(repo)])
            source = repo / "example.txt"
            source.write_bytes(b"old\n")
            commands.run("add", git + ["add", "example.txt"], repo)
            old_tree = commands.run("before", git + ["write-tree"], repo)
            patch = root / "source.patch"
            patch.write_bytes(b"diff --git a/example.txt b/example.txt\n--- a/example.txt\n+++ b/example.txt\n@@ -1 +1 @@\n-old\n+new\n")
            commands.run("check", git + ["apply", "--check", "--index", str(patch)], repo)
            commands.run("apply", git + ["apply", "--index", str(patch)], repo)
            new_tree = commands.run("after", git + ["write-tree"], repo)
            self.assertNotEqual(old_tree, new_tree)
            self.assertEqual(source.read_bytes(), b"new\n")
            commands.run("clean", git + ["diff", "--exit-code"], repo)
            source.write_bytes(b"tampered\n")
            with self.assertRaisesRegex(ValueError, "step_failed:dirty"):
                commands.run("dirty", git + ["diff", "--exit-code"], repo)


class PackagedPolicyTests(unittest.TestCase):
    def test_task_pinned_release_provisions_policy_without_config_edit(self):
        self.exercise_package(archive=False)

    def test_archive_files_require_active_task_pinned_release_and_each_package_hash(self):
        self.exercise_package(archive=True)

    def exercise_package(self, archive):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            package = root / "release"
            package.mkdir()
            work = root / "work"
            work.mkdir()
            patch_bytes = b"isolated controlled package patch"
            patch_hash = upgrade._sha(patch_bytes)
            patch_path = package / upgrade.PATCH_FILE
            patch_path.parent.mkdir()
            patch_path.write_bytes(patch_bytes)
            module_path = package / SOURCE.name
            module_path.write_text("module fixture")
            (package / "local_worker_client.py").write_text("worker fixture")
            policy = {
                "schema_version": "freqtrade_staged_upgrade_policy_v1", "node_id": "local-01",
                "candidate_root": str(upgrade.ROOT_NAMESPACE), "volume_id": "observed-D-guid",
                "python_executable": r"C:\Python312\python.exe", "git_executable": r"C:\Git\bin\git.exe",
                "approved_patches": {upgrade.PATCH_SOURCE: {
                    "path": upgrade.PATCH_FILE, "source_commit": upgrade.CLOUD_COMMIT,
                    "sha256": patch_hash, "repo": upgrade.OFFICIAL_REPO, "tag": upgrade.TAG,
                    "commit": upgrade.COMMIT, "expected_version": upgrade.TAG,
                }},
            }
            if archive:
                del policy["git_executable"]
                policy["source_mode"] = "prepared_archive"
                policy["prepared_archive"] = {}
                for relative, key in ((upgrade.SOURCE_ARCHIVE, "archive_sha256"),
                                      (upgrade.SOURCE_MANIFEST, "manifest_sha256")):
                    path = package / relative
                    path.write_bytes(json.dumps({"schema": upgrade.SOURCE_SCHEMA}).encode() if
                                     relative == upgrade.SOURCE_MANIFEST else b"package binding fixture")
                    policy["prepared_archive"][key] = upgrade._file_sha(path)
            (package / upgrade.POLICY_FILE).write_text(json.dumps(policy))
            manifest = {"package_hash": "a" * 64, "source_hash": "b" * 64,
                        "files": [{"path": str(p.relative_to(package)), "sha256": upgrade._file_sha(p)}
                                  for p in package.rglob("*") if p.is_file()]}
            (package / "worker_release_manifest.json").write_text(json.dumps(manifest))
            manifest_id = upgrade._sha(upgrade._json_bytes(manifest))
            pointer = {"node_id": "local-01", "release_dir": str(package), "package_hash": "a" * 64,
                       "source_hash": "b" * 64, "manifest_identity_hash": manifest_id,
                       "task_pinned_manifest_identity_hash": manifest_id}
            pointer_path = work / "active_worker_release.json"
            pointer_path.write_text(json.dumps(pointer))
            worker = types.SimpleNamespace(work_dir=work, node_id="local-01", config={},
                _manifest_identity_hash=lambda data: upgrade._sha(upgrade._json_bytes(data)),
                _identity_from_manifest=mock.Mock(return_value={"identity_proven": True,
                                                               "runtime_source_hash": "b" * 64,
                                                               "disk_source_hash": "b" * 64}))
            with mock.patch.object(upgrade, "__file__", str(module_path)), \
                    mock.patch.object(upgrade, "PATCH_SHA256", patch_hash):
                loaded = upgrade.load_packaged_policy(worker)
                self.assertEqual(loaded["volume_id"], "observed-D-guid")
                self.assertEqual(loaded["approved_patches"][upgrade.PATCH_SOURCE]["path"], str(patch_path))
                self.assertEqual(worker.config, {})
                if archive:
                    self.assertEqual(loaded["prepared_archive"], policy["prepared_archive"])
                    for relative in (upgrade.SOURCE_ARCHIVE, upgrade.SOURCE_MANIFEST):
                        path = package / relative
                        original = path.read_bytes()
                        path.write_bytes(b"tampered")
                        with self.assertRaisesRegex(ValueError, "required_package_file_unbound"):
                            upgrade.load_packaged_policy(worker)
                        path.write_bytes(original)
                pointer_path.write_text(json.dumps(dict(pointer, task_pinned_manifest_identity_hash="unbound")))
                with self.assertRaisesRegex(ValueError, "activation_binding"):
                    upgrade.load_packaged_policy(worker)
                pointer_path.write_text(json.dumps(pointer))
                patch_path.write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError, "required_package_file_unbound"):
                    upgrade.load_packaged_policy(worker)
                patch_path.write_bytes(patch_bytes)
                worker._identity_from_manifest.return_value["runtime_source_hash"] = "old-runtime"
                with self.assertRaisesRegex(ValueError, "identity_unproven"):
                    upgrade.load_packaged_policy(worker)

    def test_missing_policy_or_task_supplied_policy_path_has_no_install_side_effect(self):
        worker = types.SimpleNamespace(work_dir=Path("/nonexistent-test-fixture"))
        runner = mock.Mock(side_effect=AssertionError("must not execute"))
        result = upgrade.execute_staged_upgrade("task", {"versioned_upgrade": {"policy_path": "arbitrary"}},
                                                {}, run_process=runner, worker=worker)
        self.assertFalse(result["status_ok"])
        runner.assert_not_called()


def extracted_handler():
    tree = ast.parse((ROOT / "runtime/worker/local_worker_client.py").read_text(encoding="utf-8"))
    handler = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and
                   node.name == "_execute_install_freqtrade_native_windows")
    module = ast.Module(body=[handler], type_ignores=[])
    namespace = {"Path": Path, "datetime": datetime, "timezone": timezone, "now_iso": lambda: "test-time"}
    exec(compile(ast.fix_missing_locations(module), "isolated_worker_handler", "exec"), namespace)
    return namespace[handler.name], namespace


class ActualArchiveTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("QF_TEST_PREPARED_SOURCE_DIR"), "explicit local r3 fixture directory required")
    def test_actual_hub_r3_exact_partition_and_full_extraction(self):
        source = Path(os.environ["QF_TEST_PREPARED_SOURCE_DIR"])
        pins = {"archive_sha256": "2ec28f98ccf9260aae931f70a7696527a044bf4fac4db951f7260ddf8cf36461",
                "manifest_sha256": "a9a338696c35e692f3102aab4e86a8a5f28aac10890b6adb9bcc70b4961cf9a8"}
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp).resolve()
            (package / "freqtrade-staged").mkdir()
            for original, relative in ((upgrade.RUNTIME_ARCHIVE_NAME, upgrade.SOURCE_ARCHIVE),
                                       (upgrade.RUNTIME_ARCHIVE_NAME.replace(".zip", ".json"), upgrade.SOURCE_MANIFEST)):
                shutil.copyfile(source / original, package / relative)
            with mock.patch.object(upgrade, "__file__", str(package / SOURCE.name)):
                archive, raw, files = upgrade._archive_inputs({"prepared_archive": pins})
            self.assertEqual(len(files), 417)
            self.assertEqual(len(json.loads(raw)["excluded_files"]), 365)
            self.assertEqual(sum(row["size_bytes"] for row in files.values()), 5918664)
            self.assertEqual(archive.stat().st_size, 932023)
            repo = package / "repo"
            upgrade._extract_source(archive, repo, files)
            self.assertEqual(upgrade._archive_source_check(repo, files), {})
            self.assertEqual((repo / "ft_client/LICENSE").read_bytes(), (repo / "LICENSE").read_bytes())
            self.assertFalse(any(name.startswith(tuple(upgrade.EXCLUDED_PREFIXES)) for name in files))

    @unittest.skipUnless(os.environ.get("QF_TEST_PREPARED_SOURCE_DIR"), "explicit local r2 fixture directory required")
    def test_actual_hub_r2_hashes_full_extraction_and_license_normalization(self):
        source = Path(os.environ["QF_TEST_PREPARED_SOURCE_DIR"])
        pins = {"archive_sha256": "6c00847d491ffa648331878fd8badebde18308e0fa237764c3262583aff29ab2",
                "manifest_sha256": "f0bfca4a3c2065698aebc2f02736179434cccfe9f530da6f7b5571a1a413ef1d"}
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp).resolve()
            (package / "freqtrade-staged").mkdir()
            for original, relative in ((upgrade.SOURCE_ARCHIVE_NAME, upgrade.SOURCE_ARCHIVE),
                                       (upgrade.SOURCE_ARCHIVE_NAME.replace(".zip", ".json"), upgrade.SOURCE_MANIFEST)):
                shutil.copyfile(source / original, package / relative)
            with mock.patch.object(upgrade, "__file__", str(package / SOURCE.name)):
                archive, raw, files = upgrade._archive_inputs({"prepared_archive": pins})
            self.assertEqual(len(files), 782)
            self.assertEqual(sum(row["size_bytes"] for row in files.values()), 58597324)
            self.assertEqual(archive.stat().st_size, 42776937)
            self.assertEqual(upgrade._sha(raw), pins["manifest_sha256"])
            self.assertEqual(upgrade._sha(upgrade._json_bytes(sorted(json.loads(raw)["files"],
                                                                   key=lambda row: row["path"]))),
                             upgrade.PARENT_INVENTORY_SHA256)
            repo = package / "repo"
            upgrade._extract_source(archive, repo, files)
            self.assertEqual(upgrade._archive_source_check(repo, files), {})
            self.assertEqual((repo / "ft_client/LICENSE").read_bytes(), (repo / "LICENSE").read_bytes())
            self.assertFalse((repo / ".git").exists())


class HandlerCompatibilityTests(unittest.TestCase):
    def test_explicit_entry_uses_worker_policy_runner_and_existing_finalizer(self):
        handler, _ = extracted_handler()
        worker = types.SimpleNamespace(config={"freqtrade_staged_upgrade": {"local": "policy"}},
                                       _run_process=mock.Mock(), _finalize_light_evidence=mock.Mock(return_value={"status": "success"}))
        params = {"versioned_upgrade": {"request": True}}
        evidence = {"status_ok": True}
        with mock.patch.dict(sys.modules, {"qf_freqtrade_staged_upgrade": upgrade}), \
                mock.patch.object(upgrade, "execute_staged_upgrade", return_value=evidence) as execute:
            result = handler(worker, "task", params)
        execute.assert_called_once_with("task", params, {"local": "policy"}, run_process=worker._run_process, worker=worker)
        worker._finalize_light_evidence.assert_called_once_with("task", "freqtrade_install", evidence, "freqtrade_install")
        self.assertEqual(result, {"status": "success"})

    def test_invalid_explicit_entry_does_not_fall_through_to_legacy_installer(self):
        handler, _ = extracted_handler()
        worker = types.SimpleNamespace(config={}, _run_process=mock.Mock(),
                                       _finalize_light_evidence=lambda task, kind, ev, et: ev)
        with mock.patch.dict(sys.modules, {"qf_freqtrade_staged_upgrade": upgrade}):
            result = handler(worker, "task", {"versioned_upgrade": False})
        self.assertFalse(result["status_ok"])
        worker._run_process.assert_not_called()

    def test_absent_entry_preserves_legacy_default_and_already_satisfied_contract(self):
        handler, namespace = extracted_handler()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            defaults = []

            def legacy_path(value):
                defaults.append(str(value))
                return root / "legacy"

            namespace["Path"] = legacy_path
            checks = {key: True for key in ("dirs_ok", "no_dry_run_process", "no_live_process", "no_trade_process")}
            checks.update({key: {"returncode": 0} for key in ("python", "freqtrade", "freqtrade_client")})
            checks.update(freqtrade_version="2026.8", freqtrade_client_version="2026.8")
            layout = {key: root / key for key in ("install_base", "repo_dir", "venv_path", "user_data_path", "logs_path", "reports_path")}
            worker = types.SimpleNamespace(node_id="local-01", evidence_dir=root / "evidence",
                _freqtrade_layout=lambda params: layout, _ensure_freqtrade_dirs=lambda layout: None,
                _base_freqtrade_checks=lambda layout: checks, _freqtrade_versions_match=lambda checks, version: True,
                _finalize_light_evidence=lambda task, kind, ev, et: ev)
            result = handler(worker, "old-task", {})
            self.assertTrue(result["install_already_satisfied"])
            self.assertEqual(result["freqtrade_version"], "2026.8")
            self.assertEqual(defaults, [r"C:\quant-fabric\freqtrade"])
            self.assertEqual(result["install_method"], "already_satisfied_idempotent_check")


if __name__ == "__main__":
    unittest.main(verbosity=2)
