"""Focused local tests. No Worker startup, network, pip, trading or deployment.

Run: python3 -B tests/test_freqtrade_runtime_binding.py
Windows filesystem reads are mapped to temporary fixtures. Subprocess tests
use a real local venv with tiny synthetic packages, not installed Freqtrade.
"""

import ast
import copy
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime/worker"))
import qf_freqtrade_runtime_binding as routing
import qf_freqtrade_staged_upgrade as staged


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.package = self.base / "package"
        self.package.mkdir()
        self.files = {
            "requirements.txt": b"fixture==1\n", "pyproject.toml": b"# fixture\n",
            "ft_client/pyproject.toml": b"# client\n", "LICENSE": b"license\n",
            "ft_client/LICENSE": b"license\n", "freqtrade/__init__.py": b"__version__ = '2026.9'\n",
            "freqtrade/__main__.py": b"print('NEW_SOURCE')\n", staged.BOT_FILE: b"# patched bot\n",
            "ft_client/freqtrade_client/__init__.py": b"# client\n",
        }
        self.patch_bytes = b"approved patch fixture\n"
        for patcher in (
            mock.patch.object(staged, "PATCH_SHA256", staged._sha(self.patch_bytes)),
            mock.patch.object(staged, "BOT_SHA256", staged._sha(self.files[staged.BOT_FILE])),
            mock.patch.object(staged, "__file__", str(self.package / "qf_freqtrade_staged_upgrade.py")),
            mock.patch.object(routing.platform, "system", return_value="Windows"),
            mock.patch.object(staged, "_local_path", side_effect=self.local),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        archive = self.package / staged.SOURCE_ARCHIVE
        archive.parent.mkdir()
        with zipfile.ZipFile(archive, "w") as bundle:
            for name, raw in self.files.items():
                bundle.writestr(name, raw)
        self.manifest = {
            "schema": staged.SOURCE_SCHEMA, "official_repo": staged.OFFICIAL_REPO,
            "tag": staged.TAG, "commit": staged.COMMIT, "patch_sha256": staged.PATCH_SHA256,
            "bot_sha256": staged.BOT_SHA256, "only_patched_file": staged.BOT_FILE,
            "archive": staged.SOURCE_ARCHIVE_NAME, "archive_sha256": staged._file_sha(archive),
            "archive_bytes": archive.stat().st_size, "unpacked_bytes": sum(map(len, self.files.values())),
            "git_metadata_included": False, "secrets_or_live_state_included": False,
            "normalizations": [staged.LICENSE_NORMALIZATION],
            "files": [{"path": name, "sha256": staged._sha(raw), "size_bytes": len(raw)}
                      for name, raw in self.files.items()],
        }
        raw = staged._json_bytes(self.manifest)
        (self.package / staged.SOURCE_MANIFEST).write_bytes(raw)
        self.request = {
            "repo": staged.OFFICIAL_REPO, "tag": staged.TAG, "commit": staged.COMMIT,
            "expected_version": staged.TAG, "source_mode": "prepared_archive",
            "patch_source": staged.PATCH_SOURCE, "patch_sha256": staged.PATCH_SHA256,
            "candidate_root": str(staged.ROOT_NAMESPACE), "volume_id": "known-volume-d",
            "attempt_id": "onsite-001",
        }
        self.policy = {
            "candidate_root": self.request["candidate_root"], "volume_id": self.request["volume_id"],
            "python_executable": r"C:\Python312\python.exe", "source_mode": "prepared_archive",
            "prepared_archive": {"archive_sha256": self.manifest["archive_sha256"],
                                 "manifest_sha256": staged._sha(raw)},
            "package_manifest_identity": "f" * 64,
            "approved_patches": {staged.PATCH_SOURCE: {
                **{key: self.request[key] for key in staged._IDENTITY_FIELDS},
                "path": r"C:\worker\release\freqtrade-staged\project.patch", "sha256": staged.PATCH_SHA256}},
        }
        contract, identity, candidate_path = routing._identity(self.policy, self.request)
        self.candidate_path = candidate_path
        self.candidate = self.local(str(candidate_path))
        for name, content in self.files.items():
            target = self.candidate / "repo" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        (self.candidate / "source.patch").write_bytes(self.patch_bytes)
        (self.candidate / "source-manifest.json").write_bytes(raw)
        (self.candidate / ".venv/Scripts").mkdir(parents=True)
        (self.candidate / ".venv/Scripts/python.exe").write_bytes(b"fixture executable")
        (self.candidate / ".venv/pyvenv.cfg").write_text("include-system-site-packages = false\n")
        freeze = self.candidate / "logs" / ("a" * 32) / "dependencies.freeze.txt"
        freeze.parent.mkdir(parents=True)
        freeze.write_bytes(b"fixture==1\n")
        loaded = {"version": staged.TAG, "module_version": staged.TAG, "client_version": staged.TAG,
                  "module_path": str(candidate_path / "repo/freqtrade/__init__.py"),
                  "client_path": str(candidate_path / "repo/ft_client/freqtrade_client/__init__.py"),
                  "executable": str(candidate_path / ".venv/Scripts/python.exe"),
                  "prefix": str(candidate_path / ".venv"), "base_prefix": r"C:\Python312",
                  "python": [3, 12, 5]}
        self.state = {"status": "READY", "identity": identity, "contract": contract, "loaded": loaded,
                      "dependency_manifests": {key: staged._sha(self.files[key]) for key in
                                               staged.REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml")},
                      "pip_freeze_sha256": staged._file_sha(freeze),
                      "pip_freeze_path": str(candidate_path / "logs" / ("a" * 32) / freeze.name),
                      "generated_metadata_sha256": routing._digest({})}
        self.receipt = {"status_ok": True, "install_success": True, "phase": "CANDIDATE_READY_NOT_ACTIVATED",
                        "request_identity": identity, "source": contract, "candidate_path": str(candidate_path),
                        "local_policy_sha256": routing._digest(self.policy),
                        **{key: self.state[key] for key in ("loaded", "dependency_manifests",
                                                          "pip_freeze_sha256", "generated_metadata_sha256")}}
        self.save_state()

    def local(self, value):
        path = PureWindowsPath(value)
        return self.base / path.drive.rstrip(":") / Path(*path.parts[1:])

    def save_state(self):
        raw = staged._json_bytes(self.state)
        (self.candidate / "state.json").write_bytes(raw)
        self.ready_hash = staged._sha(raw)

    def pure(self, **kwargs):
        options = dict(policy=self.policy, request=self.request, receipt=self.receipt,
                       ready_state=self.state, task_id="engineering-001")
        options.update(kwargs)
        return routing.resolve_runtime_binding(routing.PROFILE, **options)

    def read(self, **kwargs):
        options = dict(policy=self.policy, request=self.request, receipt=self.receipt,
                       ready_sha256=self.ready_hash, task_id="engineering-001",
                       observed_volume_id=self.request["volume_id"])
        options.update(kwargs)
        return routing.read_runtime_binding(routing.PROFILE, **options)

    def test_pure_deterministic_pair_and_separate_task_workspace(self):
        before = copy.deepcopy((self.policy, self.request, self.receipt, self.state))
        with mock.patch.object(Path, "open", side_effect=AssertionError("pure resolver did IO")):
            result = self.pure()
            self.assertEqual(result, self.pure())
        self.assertEqual(before, (self.policy, self.request, self.receipt, self.state))
        self.assertEqual(PureWindowsPath(result["layout"]["repo_dir"]), self.candidate_path / "repo")
        self.assertEqual(PureWindowsPath(result["layout"]["venv_path"]), self.candidate_path / ".venv")
        self.assertNotIn(result["candidate_path"], result["workspace"])
        self.assertEqual(result["cwd"], result["workspace"])
        self.assertNotEqual(result["workspace"], self.pure(task_id="ENGINEERING-001")["workspace"])

    def test_legacy_delegates_without_io_and_explicit_bad_profiles_reject(self):
        self.assertIsNone(routing.task_profile({"venv_path": "legacy override"}))
        self.assertIsNone(routing.resolve_runtime_binding(None))
        self.assertIsNone(routing.read_runtime_binding(None))
        for value in ("", False, "2026.8", "latest", {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                routing.task_profile({"runtime_profile": value})
        with self.assertRaises(ValueError):
            routing.task_profile({"runtime_profile": None})

    def test_task_paths_cannot_override_versioned_route(self):
        for key in routing.PATH_OPTIONS:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "task_path_override"):
                routing.task_profile({"runtime_profile": routing.PROFILE, key: r"C:\old"})

    def test_wrong_version_commit_identity_candidate_and_ready_rejected(self):
        for key, value in (("expected_version", "2026.8"), ("commit", "0" * 40),
                           ("candidate_root", r"D:\quant-fabric\freqtrade-candidates\..\escape"),
                           ("attempt_id", "../escape"), ("candidate_root", r"C:\old")):
            request = dict(self.request, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.pure(request=request)
        for state in (None, {}, dict(self.state, status="BUILDING"), dict(self.state, identity="a" * 64)):
            with self.subTest(state=str(state)[:30]), self.assertRaises(ValueError):
                self.pure(ready_state=state)
        for key, value in (("status_ok", False), ("install_success", 1), ("phase", "FAILED_CLOSED"),
                           ("candidate_path", str(self.candidate_path) + "-wrong"),
                           ("request_identity", "b" * 64), ("source", {}), ("recovery_lock_retained", "yes")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.pure(receipt=dict(self.receipt, **{key: value}))

    def test_loaded_mixed_pair_or_version_rejected_even_in_matching_receipt(self):
        for key, value in (("module_path", r"C:\old\freqtrade\__init__.py"),
                           ("client_path", r"C:\old\freqtrade_client\__init__.py"),
                           ("executable", r"C:\old\.venv\Scripts\python.exe"),
                           ("prefix", r"C:\old\.venv"), ("version", "2026.8"),
                           ("client_version", "2026.8"), ("python", [3, 10, 0])):
            loaded = dict(self.state["loaded"], **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.pure(ready_state=dict(self.state, loaded=loaded), receipt=dict(self.receipt, loaded=loaded))

    def test_success_reads_all_source_and_leaves_tree_unchanged(self):
        def inventory():
            return {str(p): staged._file_sha(p) for p in self.base.rglob("*") if p.is_file()}
        before = inventory()
        binding = self.read()
        self.assertEqual(binding["verified_files"], len(self.files))
        self.assertEqual(before, inventory())
        self.assertFalse(self.local(binding["workspace"]).exists())
        self.assertEqual(routing.runtime_command(binding, "--version")[1:4], ["-I", "-B", "-c"])

    def test_policy_pins_manifest_or_archive_change_rejected(self):
        for relative in (staged.SOURCE_ARCHIVE, staged.SOURCE_MANIFEST):
            path = self.package / relative
            original = path.read_bytes()
            path.write_bytes(original + b"tampered")
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                self.read()
            path.write_bytes(original)

    def test_missing_ready_wrong_hash_volume_or_lock(self):
        with self.assertRaisesRegex(ValueError, "trusted_ready_hash"):
            self.read(ready_sha256=None)
        with self.assertRaisesRegex(ValueError, "ready_hash"):
            self.read(ready_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "volume_identity"):
            self.read(observed_volume_id="other-d-drive")
        lock = self.candidate.parent / ".staged-upgrade.lock"
        lock.write_text("retained")
        with self.assertRaisesRegex(ValueError, "retained_lock"):
            self.read()
        lock.unlink()
        (self.candidate / "state.json").unlink()
        with self.assertRaisesRegex(ValueError, "missing_or_oversized"):
            self.read()

    def test_source_patch_metadata_freeze_and_venv_tampering(self):
        for name in ("source.patch", "source-manifest.json", "repo/freqtrade/__init__.py",
                     "repo/" + staged.BOT_FILE, "repo/requirements.txt",
                     "logs/" + "a" * 32 + "/dependencies.freeze.txt"):
            path = self.candidate / name
            raw = path.read_bytes()
            path.write_bytes(raw + b"tampered")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.read()
            path.write_bytes(raw)
        extra = self.candidate / "repo/freqtrade/shadow.py"
        extra.write_text("untracked injection")
        with self.assertRaisesRegex(ValueError, "unexpected_source_file"):
            self.read()
        extra.unlink()
        metadata = self.candidate / "repo/freqtrade.egg-info/PKG-INFO"
        metadata.parent.mkdir()
        metadata.write_text("changed metadata")
        with self.assertRaisesRegex(ValueError, "generated_metadata_changed"):
            self.read()
        metadata.unlink()
        metadata.parent.rmdir()
        cfg = self.candidate / ".venv/pyvenv.cfg"
        cfg.write_text("include-system-site-packages = true\n")
        with self.assertRaisesRegex(ValueError, "system_site"):
            self.read()

    def test_freeze_path_escape_rejected(self):
        self.state["pip_freeze_path"] = r"C:\old\dependencies.freeze.txt"
        self.save_state()
        with self.assertRaisesRegex(ValueError, "freeze_path_escape"):
            self.read()

    def test_symlink_hardlink_and_workspace_alias_rejected(self):
        path = self.candidate / "repo/freqtrade/__init__.py"
        raw = path.read_bytes()
        external = self.base / "outside.py"
        external.write_bytes(raw)
        path.unlink()
        path.symlink_to(external)
        with self.assertRaisesRegex(ValueError, "reparse"):
            self.read()
        path.unlink()
        os.link(external, path)
        with self.assertRaisesRegex(ValueError, "hardlink"):
            self.read()
        path.unlink()
        path.write_bytes(raw)
        workspace = self.local(self.pure()["workspace"])
        workspace.parent.mkdir(parents=True)
        workspace.symlink_to(self.base, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "reparse"):
            self.read()

    def test_candidate_directory_alias_rejected(self):
        moved = self.candidate.with_name("outside-candidate")
        self.candidate.rename(moved)
        self.candidate.symlink_to(moved, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "reparse"):
            self.read()

    def test_windows_junction_attribute_rejected(self):
        original = Path.lstat
        def junction(path, *args, **kwargs):
            info = original(path, *args, **kwargs)
            if path == self.candidate:
                return types.SimpleNamespace(st_mode=info.st_mode, st_nlink=info.st_nlink,
                                             st_file_attributes=0x400)
            return info
        with mock.patch.object(Path, "lstat", junction), self.assertRaisesRegex(ValueError, "reparse"):
            self.read()

    def test_real_metadata_workspace_path_budget(self):
        tree = ast.parse((ROOT / "runtime/worker/local_worker_client.py").read_text())
        method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                      and node.name == "_metadata_compact_workspace")
        method.decorator_list = []
        namespace = {"Path": PureWindowsPath, "hashlib": hashlib}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])),
                     "isolated_metadata_paths", "exec"), namespace)
        binding = self.pure()
        _, bundle, audit = namespace["_metadata_compact_workspace"](
            binding["layout"], "run-dir", "a" * 64, "b" * 64)
        self.assertLessEqual(max(len(str(bundle)), len(str(audit))), 200)

    def test_fixed_recovery_does_not_depend_on_ready_or_current_default(self):
        binding = self.pure()
        (self.candidate / "state.json").unlink()
        options = dict(original_task_id="engineering-001", policy=self.policy, request=self.request,
                       request_identity=binding["request_identity"])
        self.assertEqual(routing.recovery_results_root(routing.PROFILE, **options),
                         binding["layout"]["backtest_results_path"])
        self.assertEqual(routing.recovery_results_root(None), str(routing.LEGACY_RESULTS_ROOT))
        with self.assertRaisesRegex(ValueError, "recovery_identity"):
            routing.recovery_results_root(routing.PROFILE, **dict(options, request_identity="0" * 64))
        with self.assertRaises(ValueError):
            routing.recovery_results_root(routing.PROFILE, **dict(options, original_task_id="../old"))
        with self.assertRaises(ValueError):
            routing.recovery_results_root(None, request_identity=binding["request_identity"])

    def test_different_active_package_can_reauthorize_same_source_identity(self):
        policy = copy.deepcopy(self.policy)
        policy["package_manifest_identity"] = "a" * 64
        policy["approved_patches"][staged.PATCH_SOURCE]["path"] = r"C:\worker\new-release\project.patch"
        binding = self.pure(policy=policy)
        self.assertEqual(binding["request_identity"], self.state["identity"])
        self.assertNotEqual(binding["install_policy_sha256"], binding["current_policy_sha256"])

    def test_git_candidate_and_unpinned_policy_are_not_silently_accepted(self):
        policy = dict(self.policy)
        policy.pop("package_manifest_identity")
        with self.assertRaisesRegex(ValueError, "packaged_policy"):
            self.pure(policy=policy)
        policy = dict(self.policy, source_mode="git", git_executable=r"C:\Git\git.exe")
        policy.pop("prepared_archive")
        with self.assertRaisesRegex(ValueError, "git_route_not_supported"):
            self.pure(policy=policy, request=dict(self.request, source_mode="git"))

    def test_environment_and_command_scope(self):
        binding = self.read()
        env = routing.runtime_environment(binding, {"SystemRoot": r"C:\Windows", "API_SECRET": "secret",
            "PYTHONPATH": r"C:\old", "HTTP_PROXY": "not-inherited", "PATH": r"C:\old"},
            {"QF_FREQTRADE_OFFLINE_METADATA_BUNDLE": "validated-by-client"})
        self.assertNotIn("API_SECRET", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("HTTP_PROXY", env)
        self.assertIn(binding["workspace"], env["TEMP"])
        with self.assertRaises(ValueError):
            routing.runtime_environment(binding, {}, {"PYTHONPATH": "bad"})
        for command in ("trade", "webserver", "download-data", "install-ui"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                routing.runtime_command(binding, command)
        with self.assertRaisesRegex(ValueError, "offline_helper_unbound"):
            routing.runtime_command(binding, "backtesting", offline=True)
        path = ROOT / "runtime/worker/qf_freqtrade_offline_metadata.py"
        command = routing.runtime_command(binding, "backtesting", offline=True,
            package_manifest={"files": [{"path": path.name, "sha256": staged._file_sha(path)}]})
        self.assertEqual(command[-2:], ["offline", "backtesting"])
        self.assertEqual(json.loads(command[5])["metadata_path"], str(path))


class ShadowProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name).resolve()
        cls.venv = cls.base / "D-candidate/.venv"
        subprocess.run([sys.executable, "-I", "-B", "-m", "venv", "--without-pip", "--copies", str(cls.venv)],
                       check=True, capture_output=True, timeout=60)
        cls.python = cls.venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        result = subprocess.run([str(cls.python), "-I", "-B", "-c",
            "import json,sys,sysconfig;print(json.dumps([sysconfig.get_path('purelib'),sys.base_prefix]))"],
            check=True, capture_output=True, text=True, timeout=30)
        site, cls.base_prefix = json.loads(result.stdout)
        cls.site = Path(site)
        cls.repo = cls.base / "D-candidate/repo"
        cls.old = cls.base / "C-legacy/repo"
        for root, marker in ((cls.repo, "NEW_SOURCE"), (cls.old, "OLD_SOURCE")):
            (root / "freqtrade").mkdir(parents=True)
            (root / "freqtrade/__init__.py").write_text("__version__ = '2026.9'\n")
            (root / "freqtrade/__main__.py").write_text("print(" + repr(marker) + ")\n")
        (cls.repo / "ft_client/freqtrade_client").mkdir(parents=True)
        (cls.repo / "ft_client/freqtrade_client/__init__.py").write_text("# synthetic client\n")
        (cls.site / "fixture.pth").write_text(str(cls.repo) + "\n" + str(cls.repo / "ft_client") + "\n")
        for name in ("freqtrade", "freqtrade_client"):
            metadata = cls.site / (name + "-2026.9.dist-info")
            metadata.mkdir()
            (metadata / "METADATA").write_text("Name: " + name.replace("_", "-") + "\nVersion: 2026.9\n")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def binding(self):
        loaded = {"module_path": str(self.repo / "freqtrade/__init__.py"),
                  "client_path": str(self.repo / "ft_client/freqtrade_client/__init__.py"),
                  "executable": str(self.python), "prefix": str(self.venv), "base_prefix": self.base_prefix,
                  "python": list(sys.version_info[:3]), "module_version": "2026.9",
                  "version": "2026.9", "client_version": "2026.9"}
        return {"runtime_profile": routing.PROFILE, "layout": {"python_exe": str(self.python)},
                "cwd": str(self.old), "expected_loaded": loaded,
                "launch_checks": {loaded["module_path"]: staged._file_sha(Path(loaded["module_path"]))}}

    def run_command(self, command, cwd=None):
        env = dict(os.environ, PYTHONPATH=str(self.old), PYTHONHOME="/invalid-ignored-under-I")
        return subprocess.run(command, cwd=cwd or self.old, env=env, capture_output=True, text=True, timeout=30)

    def test_actual_legacy_command_shape_reproduces_c_shadow_and_new_route_defeats_it(self):
        tree = ast.parse((ROOT / "runtime/worker/local_worker_client.py").read_text())
        method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                      and node.name == "_freqtrade_command")
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])),
                     "isolated_command", "exec"), namespace)
        # With no profile this remains the client's historical python -m shape.
        command = namespace["_freqtrade_command"](None, {"python_exe": self.python})
        old_env = dict(os.environ, PYTHONPATH=str(self.repo))
        old_env.pop("PYTHONHOME", None)
        result = subprocess.run(command, cwd=self.old, env=old_env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OLD_SOURCE")
        before = {str(p): staged._file_sha(p) for p in self.repo.rglob("*") if p.is_file()}
        result = self.run_command(routing.runtime_command(self.binding(), "--version"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "NEW_SOURCE")
        self.assertEqual(before, {str(p): staged._file_sha(p) for p in self.repo.rglob("*") if p.is_file()})
        self.assertFalse(list(self.repo.rglob("*.pyc")))

    def test_actual_import_mismatch_version_prefix_cwd_and_hash_stop_engine(self):
        for field, value in (("module_path", str(self.old / "freqtrade/__init__.py")),
                             ("client_path", str(self.old / "client.py")), ("prefix", str(self.old)),
                             ("version", "2026.8"), ("client_version", "2026.8")):
            binding = self.binding()
            binding["expected_loaded"][field] = value
            result = self.run_command(routing.runtime_command(binding, "--version"))
            with self.subTest(field=field):
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("NEW_SOURCE", result.stdout)
        binding = self.binding()
        binding["cwd"] = str(self.repo)
        self.assertNotEqual(self.run_command(routing.runtime_command(binding, "--version")).returncode, 0)
        binding = self.binding()
        binding["launch_checks"] = {str(self.repo / "freqtrade/__init__.py"): "0" * 64}
        result = self.run_command(routing.runtime_command(binding, "--version"))
        self.assertIn("launch_file_changed", result.stderr)

    def test_probe_returns_actual_checked_identity_and_offline_failure_does_not_run_engine(self):
        result = self.run_command(routing.runtime_command(self.binding(), probe=True))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.binding()["expected_loaded"])
        path = ROOT / "runtime/worker/qf_freqtrade_offline_metadata.py"
        command = routing.runtime_command(self.binding(), "backtesting", offline=True,
            package_manifest={"files": [{"path": path.name, "sha256": staged._file_sha(path)}]})
        result = self.run_command(command)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("NEW_SOURCE", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
