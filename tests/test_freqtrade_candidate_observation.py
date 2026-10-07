"""Isolated Windows-path fixtures; no Worker startup, install, engine or network.

Run only: python3 -B tests/test_freqtrade_candidate_observation.py
"""

import copy
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime/worker"))
import qf_freqtrade_candidate_observation as observation
import qf_freqtrade_runtime_binding as binding
import qf_freqtrade_staged_upgrade as staged

ORIGINAL_POLICY_LOADER = staged.load_packaged_policy


class ObservationTests(unittest.TestCase):
    def patch(self, *args, **kwargs):
        patcher = mock.patch.object(*args, **kwargs)
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def local(self, value):
        path = PureWindowsPath(value)
        return self.base / path.drive.rstrip(":") / Path(*path.parts[1:])

    def write(self, path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def save_json(self, path, value):
        self.write(path, staged._json_bytes(value))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.package = self.base / "package"
        self.package.mkdir()
        self.patch_bytes = b"reviewed patch fixture\n"
        self.files = {"requirements.txt": b"example==1\n", "pyproject.toml": b"# repo\n",
                      "ft_client/pyproject.toml": b"# client\n", "LICENSE": b"license\n",
                      "ft_client/LICENSE": b"license\n", "freqtrade/__init__.py": b"# ft\n",
                      "freqtrade/__main__.py": b"# main\n", staged.BOT_FILE: b"# patched bot\n",
                      "ft_client/freqtrade_client/__init__.py": b"# client\n"}
        for number in range(417 - len(self.files)):
            self.files["freqtrade/data/source_%03d.txt" % number] = b"tiny tracked fixture\n"
        self.patch(staged, "PATCH_SHA256", staged._sha(self.patch_bytes))
        self.patch(staged, "BOT_SHA256", staged._sha(self.files[staged.BOT_FILE]))
        for module in (staged, binding, observation):
            name = Path(module.__file__).name
            self.patch(module, "__file__", str(self.package / name))
            self.write(self.package / name, b"authenticated module fixture\n")
        self.patch(staged, "_local_path", side_effect=self.local)
        self.patch(observation.platform, "system", return_value="Windows")
        self.patch(observation.sys, "executable", r"C:\WorkerPython\python.exe")
        self.write(self.local(sys.executable), b"worker executable\n")
        archive = self.package / staged.SOURCE_ARCHIVE
        archive.parent.mkdir()
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, raw in self.files.items():
                bundle.writestr(name, raw)
        rows = [{"path": name, "size_bytes": len(raw), "sha256": staged._sha(raw)}
                for name, raw in self.files.items()]
        excluded = [{"path": "docs/not_runtime.txt", "size_bytes": 1, "sha256": staged._sha(b"x"),
                     "reason": staged.EXCLUDED_PREFIXES["docs/"]}]
        parent = rows + [{key: row[key] for key in ("path", "size_bytes", "sha256")} for row in excluded]
        self.patch(staged, "PARENT_INVENTORY_SHA256", binding._digest(sorted(parent, key=lambda row: row["path"])))
        self.manifest = {"schema": staged.RUNTIME_SOURCE_SCHEMA, "official_repo": staged.OFFICIAL_REPO,
                         "tag": staged.TAG, "commit": staged.COMMIT, "patch_sha256": staged.PATCH_SHA256,
                         "bot_sha256": staged.BOT_SHA256, "only_patched_file": staged.BOT_FILE,
                         "archive": staged.RUNTIME_ARCHIVE_NAME, "archive_sha256": staged._file_sha(archive),
                         "archive_bytes": archive.stat().st_size, "unpacked_bytes": sum(map(len, self.files.values())),
                         "git_metadata_included": False, "secrets_or_live_state_included": False,
                         "normalizations": [staged.LICENSE_NORMALIZATION], "files": rows,
                         "excluded_files": excluded, "parent_archive_sha256": staged.PARENT_ARCHIVE_SHA256,
                         "source_scope": "runtime_without_development_assets"}
        source_raw = staged._json_bytes(self.manifest)
        self.write(self.package / staged.SOURCE_MANIFEST, source_raw)
        self.request = {"repo": staged.OFFICIAL_REPO, "tag": staged.TAG, "commit": staged.COMMIT,
                        "expected_version": staged.TAG, "source_mode": "prepared_archive",
                        "patch_source": staged.PATCH_SOURCE, "patch_sha256": staged.PATCH_SHA256,
                        "candidate_root": str(staged.ROOT_NAMESPACE), "volume_id": "fixed-test-volume",
                        "attempt_id": "onsite-001"}
        self.policy = {"candidate_root": self.request["candidate_root"], "volume_id": self.request["volume_id"],
                       "python_executable": r"C:\Python311\python.exe", "source_mode": "prepared_archive",
                       "prepared_archive": {"archive_sha256": self.manifest["archive_sha256"],
                                            "manifest_sha256": staged._sha(source_raw)},
                       "package_manifest_identity": "f" * 64,
                       "approved_patches": {staged.PATCH_SOURCE: {
                           **{key: self.request[key] for key in staged._IDENTITY_FIELDS},
                           "path": r"C:\worker\release\freqtrade-staged\project.patch", "sha256": staged.PATCH_SHA256}}}
        self.policy_loader = self.patch(staged, "load_packaged_policy", return_value=self.policy)
        contract, identity, self.candidate_path = binding._identity(self.policy, self.request)
        self.patch(observation, "IDENTITY", identity)
        self.candidate = self.local(str(self.candidate_path))
        for name, raw in self.files.items():
            self.write(self.candidate / "repo" / name, raw)
        self.write(self.candidate / "source-manifest.json", source_raw)
        self.write(self.candidate / "source.patch", self.patch_bytes)
        for name in ("python.exe", "freqtrade.exe", "freqtrade-client.exe"):
            self.write(self.candidate / ".venv/Scripts" / name, b"candidate executable\n")
        self.write(self.local(self.policy["python_executable"]), b"base executable\n")
        self.write(self.candidate / ".venv/pyvenv.cfg", b"include-system-site-packages = false\n")
        self.generated = {"freqtrade.egg-info/PKG-INFO": b"fixture metadata\n",
                          "ft_client/freqtrade_client.egg-info/PKG-INFO": b"fixture client metadata\n"}
        for name, raw in self.generated.items():
            self.write(self.candidate / "repo" / name, raw)
        self.freeze_path = self.candidate_path / "logs" / ("a" * 32) / "dependencies.freeze.txt"
        self.write(self.local(str(self.freeze_path)), b"fixture==1\n")
        loaded = {"version": staged.TAG, "client_version": staged.TAG, "module_version": staged.TAG,
                  "module_path": str(self.candidate_path / "repo/freqtrade/__init__.py"),
                  "client_path": str(self.candidate_path / "repo/ft_client/freqtrade_client/__init__.py"),
                  "executable": str(self.candidate_path / ".venv/Scripts/python.exe"),
                  "prefix": str(self.candidate_path / ".venv"), "base_prefix": r"C:\Python311",
                  "python": [3, 11, 15]}
        self.state = {"status": "READY", "identity": identity, "contract": contract, "loaded": loaded,
                      "pip_freeze_path": str(self.freeze_path),
                      "pip_freeze_sha256": staged._file_sha(self.local(str(self.freeze_path))),
                      "generated_metadata_sha256": binding._digest({k: staged._sha(v) for k, v in self.generated.items()}),
                      "dependency_manifests": {key: staged._sha(self.files[key]) for key in
                                               staged.REQUIREMENTS + ("pyproject.toml", "ft_client/pyproject.toml")}}
        self.save_json(self.candidate / "state.json", self.state)
        self.receipt = {"status_ok": True, "install_success": True, "phase": "CANDIDATE_READY_NOT_ACTIVATED",
                        "request_identity": identity, "source": contract, "candidate_path": str(self.candidate_path),
                        "source_manifest_path": str(self.candidate_path / "source-manifest.json"),
                        "source_file_count": 417, "local_policy_sha256": binding._digest(self.policy),
                        "logs_path": str(self.freeze_path.parent),
                        **{key: self.state[key] for key in ("loaded", "dependency_manifests", "pip_freeze_sha256",
                                                          "pip_freeze_path", "generated_metadata_sha256")}}
        self.save_json(self.package / observation.REQUEST_FILE,
                       dict(task_id=observation.TASK_ID, task_type="install_freqtrade_native_windows",
                            target_node=observation.NODE_ID, params={"versioned_upgrade": self.request}))
        self.save_json(self.package / observation.RECEIPT_FILE, self.receipt)
        self.patch(observation, "REQUEST_SHA256", staged._file_sha(self.package / observation.REQUEST_FILE))
        self.patch(observation, "RECEIPT_SHA256", staged._file_sha(self.package / observation.RECEIPT_FILE))
        self.release = {"files": [{"path": name, "sha256": staged._file_sha(self.package / name)} for name in
                                  (Path(observation.__file__).name, Path(binding.__file__).name, Path(staged.__file__).name,
                                   observation.REQUEST_FILE, observation.RECEIPT_FILE)]}
        self.save_json(self.package / "worker_release_manifest.json", self.release)
        self.worker = SimpleNamespace(node_id=observation.NODE_ID, work_dir=self.base / "work",
                                      outbox_dir=observation.WORKER_ROOT / "outbox",
                                      result_outbox_dir=observation.WORKER_ROOT / "outbox/results", token="SECRET_WORKER_TOKEN")
        self.save_json(self.worker.work_dir / "active_worker_release.json", {"fixture": True})
        self.outbox = self.local(str(self.worker.result_outbox_dir))
        self.outbox.mkdir(parents=True)
        self.pending = self.outbox / ("pending_result_" + observation.TASK_ID + "_1791352800.json")
        self.meta = {"kind": "result", "attempts": 3, "last_error": "401 SECRET_ERROR_URL_TOKEN",
                     "payload": {"task_id": observation.TASK_ID, "node_id": observation.NODE_ID,
                                 "claim_id": observation.CLAIM_ID, "worker_generation": observation.GENERATION,
                                 "lease_token": "SECRET_LEASE_TOKEN", "summary": "SECRET_SUMMARY",
                                 "details": {"SECRET_PAYLOAD": "do not output"}}}
        self.save_json(self.pending, self.meta)
        self.volume = {"volume_id": self.request["volume_id"], "drive_type": 3, "boot_volume": False,
                       "system_volume": False, "free_bytes": 330895028224, "capacity_bytes": 366389227520,
                       "filesystem": "NTFS", "system_drive": "C:", "observed_temp": "SECRET_NOT_REQUESTED"}
        self.run_process = mock.Mock(return_value={"returncode": 0, "_stdout_full": json.dumps(self.volume)})
        env_patch = mock.patch.dict(os.environ, {"SystemRoot": r"C:\WINDOWS"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.forbidden = [self.patch(staged, "execute_staged_upgrade", side_effect=AssertionError("installer called")),
                          self.patch(binding, "read_runtime_binding", side_effect=AssertionError("fresh hash adopted")),
                          self.patch(binding, "runtime_command", side_effect=AssertionError("engine called"))]

    def collect(self, params=None):
        return observation.collect_candidate_observation(
            params if params is not None else {"candidate_observation": observation.CONTRACT,
                                              "live_forbidden": True, "deploy_forbidden": True},
            worker=self.worker, run_process=self.run_process)

    def snapshot(self):
        return {path.relative_to(self.base).as_posix(): (staged._file_sha(path), path.stat().st_mtime_ns)
                for path in self.base.rglob("*") if path.is_file()}

    def test_full_417_observation_is_read_only_and_secret_safe(self):
        before = self.snapshot()
        result = self.collect()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(result["candidate"]["verified_source_files"], 417)
        self.assertEqual(result["candidate"]["ready_sha256"], staged._file_sha(self.candidate / "state.json"))
        self.assertEqual(result["candidate"]["ready_hash_basis"], "FIRST_FRESH_OBSERVATION_NOT_INDEPENDENT_ACCEPTANCE")
        self.assertFalse(result["independent_acceptance"])
        self.assertEqual(result["runtime_binding_review"],
                         "QUALIFIED_PURE_MODULE_FOR_CONTROLLED_INTEGRATION_ONLY")
        self.assertEqual(result["candidate"]["generated_metadata_files"], 2)
        self.assertEqual(len(result["candidate"]["executables"]), 5)
        row = result["result_outbox"]["files"][0]
        self.assertEqual(row, dict(filename=self.pending.name, size_bytes=self.pending.stat().st_size,
                                   sha256=staged._file_sha(self.pending), attempts=3,
                                   error_class="AUTHENTICATION", credential_status="SET"))
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertNotIn("payload", json.dumps(result))
        self.policy_loader.assert_called_once_with(self.worker)
        self.run_process.assert_called_once()
        self.assertEqual(self.run_process.call_args.kwargs["timeout"], 30)
        self.assertIn("powershell.exe", self.run_process.call_args.args[0][0])
        for action in self.forbidden:
            action.assert_not_called()

    def test_only_fixed_params_and_real_true_envelope(self):
        for params in ({}, {"candidate_observation": "other"},
                       {"candidate_observation": observation.CONTRACT, "install_path": "D:\\other"},
                       {"candidate_observation": observation.CONTRACT, "live_forbidden": False},
                       {"candidate_observation": observation.CONTRACT, "deploy_forbidden": 1},
                       {"candidate_observation": observation.CONTRACT, "ready_sha256": "a" * 64}):
            self.assertFalse(self.collect(params)["status_ok"])
        self.policy_loader.assert_not_called()
        self.run_process.assert_not_called()

    def test_packaged_policy_failure_never_reaches_candidate(self):
        self.policy_loader.side_effect = ValueError("SECRET_POLICY_ERROR")
        result = self.collect()
        self.assertFalse(result["status_ok"])
        self.assertNotIn("SECRET", json.dumps(result))
        self.run_process.assert_not_called()

    def test_recursive_activation_history_exceeding_four_mib_uses_shared_budget(self):
        pointer = {"release_dir": "initial-synthetic-release"}
        for number in range(900):
            pointer = {"schema_version": "worker_active_release_pointer_v1",
                       "worker_version": str(number), "source_hash": "a" * 64,
                       "manifest_identity_hash": "b" * 64, "previous_release": pointer}
        raw = (json.dumps(pointer, indent=2) + "\n").replace("\n", "\r\n").encode()
        self.assertGreater(len(raw), 4 * 1024 ** 2)
        path = self.worker.work_dir / "active_worker_release.json"
        path.write_bytes(raw)
        before = self.snapshot()
        result = self.collect()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["policy_pointer_bytes_reserved"], len(raw))
        self.assertLessEqual(result["bytes_read_by_collector"] + len(raw), observation.MAX_BYTES)
        self.assertEqual(before, self.snapshot())
        self.policy_loader.assert_called_once_with(self.worker)
        self.assertNotIn("previous_release", json.dumps(result))

    def test_manifest_90519_boundary_no_longer_precedes_pointer_size_failure(self):
        # Published138: 88,944 LF bytes + 1,575 CRLF increments = 90,519.
        # Recreate the byte boundary without copying release metadata/secrets.
        manifest = dict(self.release, fixture_padding="")
        raw = staged._json_bytes(manifest)
        manifest["fixture_padding"] = "x" * (90519 - len(raw))
        self.save_json(self.package / "worker_release_manifest.json", manifest)
        self.assertEqual((self.package / "worker_release_manifest.json").stat().st_size, 90519)
        pointer = self.worker.work_dir / "active_worker_release.json"
        self.save_json(pointer, {"previous_release": {"synthetic_history": "x" * 70000}})
        result = self.collect()
        self.assertTrue(result["status_ok"], result)
        self.assertGreater(result["policy_pointer_bytes_reserved"], 65536)

    def test_pointer_nonregular_and_shared_budget_overflow_remain_rejected(self):
        pointer = self.worker.work_dir / "active_worker_release.json"
        pointer.unlink()
        pointer.mkdir()
        result = self.collect()
        self.assertEqual(result["failure_reason"], "nonregular_or_oversized_file")
        self.assertEqual(result["failed_read"]["category"], "active_worker_release_pointer")
        self.assertFalse(result["failed_read"]["regular_file"])
        pointer.rmdir()
        pointer.write_bytes(b"x" * 2048)
        manifest_size = (self.package / "worker_release_manifest.json").stat().st_size
        with mock.patch.object(observation, "MAX_BYTES", manifest_size + 2047):
            result = self.collect()
        self.assertEqual(result["failure_reason"], "nonregular_or_oversized_file")
        self.assertEqual(result["failed_read"], {"category": "active_worker_release_pointer",
                         "limit_bytes": 2047, "size_bytes": 2048, "regular_file": True})
        self.policy_loader.assert_not_called()
        self.run_process.assert_not_called()

    def test_delegated_pointer_read_counts_toward_later_total_budget(self):
        pointer = self.worker.work_dir / "active_worker_release.json"
        self.save_json(pointer, {"previous_release": {"synthetic_history": "x" * 70000}})
        manifest_size = (self.package / "worker_release_manifest.json").stat().st_size
        with mock.patch.object(observation, "MAX_BYTES", manifest_size + pointer.stat().st_size):
            result = self.collect()
        self.assertEqual(result["failure_reason"], "observation_byte_limit")
        self.policy_loader.assert_called_once_with(self.worker)
        self.run_process.assert_not_called()

    def test_pointer_mutation_during_policy_validation_is_rejected(self):
        def mutate(worker):
            path = worker.work_dir / "active_worker_release.json"
            path.write_bytes(path.read_bytes() + b" ")
            return self.policy
        self.policy_loader.side_effect = mutate
        result = self.collect()
        self.assertEqual(result["failure_reason"], "file_changed_during_read")
        self.assertEqual(result["failed_read"]["category"], "active_worker_release_pointer")
        self.run_process.assert_not_called()

    def test_original_policy_loader_still_requires_all_current_pointer_bindings(self):
        policy = copy.deepcopy(self.policy)
        policy.update(schema_version="freqtrade_staged_upgrade_policy_v1", node_id=self.worker.node_id)
        policy["approved_patches"][staged.PATCH_SOURCE].update(
            path=staged.PATCH_FILE, source_commit=staged.CLOUD_COMMIT)
        self.save_json(self.package / staged.POLICY_FILE, policy)
        self.write(self.package / staged.PATCH_FILE, self.patch_bytes)
        self.write(self.package / "local_worker_client.py", b"fixture client source\n")
        for name in (staged.POLICY_FILE, staged.PATCH_FILE, "local_worker_client.py",
                     staged.SOURCE_ARCHIVE, staged.SOURCE_MANIFEST):
            self.release["files"].append({"path": name, "sha256": staged._file_sha(self.package / name)})
        self.release.update(package_hash="a" * 64, source_hash="b" * 64)
        self.save_json(self.package / "worker_release_manifest.json", self.release)
        self.worker._manifest_identity_hash = binding._digest
        self.worker._identity_from_manifest = mock.Mock(return_value={
            "identity_proven": True, "runtime_source_hash": "b" * 64, "disk_source_hash": "b" * 64})
        def native_policy_loader(worker):
            loaded = ORIGINAL_POLICY_LOADER(worker)
            # Only translate the fixture's POSIX temp directory back to its
            # simulated Windows path AFTER the real binding checks succeed.
            loaded["approved_patches"][staged.PATCH_SOURCE]["path"] = (
                self.policy["approved_patches"][staged.PATCH_SOURCE]["path"])
            return loaded
        self.policy_loader.side_effect = native_policy_loader
        pointer = {"node_id": self.worker.node_id, "release_dir": str(self.package),
                   "task_pinned_manifest_identity_hash": binding._digest(self.release),
                   "manifest_identity_hash": binding._digest(self.release),
                   "package_hash": "a" * 64, "source_hash": "b" * 64,
                   "previous_release": {"synthetic_history": "x" * 70000}}
        path = self.worker.work_dir / "active_worker_release.json"
        self.save_json(path, pointer)
        reads = observation._Reads()
        observation._package_inputs(self.worker, reads)
        self.assertEqual(reads.policy_pointer_bytes, path.stat().st_size)
        for key in ("node_id", "release_dir", "task_pinned_manifest_identity_hash",
                    "manifest_identity_hash", "package_hash", "source_hash"):
            with self.subTest(key=key):
                self.save_json(path, dict(pointer, **{key: "SECRET_MISMATCH"}))
                result = self.collect()
                self.assertFalse(result["status_ok"])
                self.assertNotIn("SECRET", json.dumps(result))
        self.save_json(path, pointer)
        for identity in ({"identity_proven": False}, {"identity_proven": True,
                         "runtime_source_hash": "b" * 64, "disk_source_hash": "c" * 64}):
            self.worker._identity_from_manifest.return_value = identity
            self.assertFalse(self.collect()["status_ok"])
        self.run_process.assert_not_called()

    def test_unsigned_request_or_module_is_rejected(self):
        for name in (observation.REQUEST_FILE, observation.RECEIPT_FILE, Path(binding.__file__).name):
            path = self.package / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            self.assertFalse(self.collect()["status_ok"])
            path.write_bytes(original)
        self.run_process.assert_not_called()

    def test_rehashed_package_cannot_replace_fixed_original_contract(self):
        path = self.package / observation.REQUEST_FILE
        document = json.loads(path.read_bytes())
        document["params"]["versioned_upgrade"]["attempt_id"] = "different"
        self.save_json(path, document)
        for row in self.release["files"]:
            if row["path"] == observation.REQUEST_FILE:
                row["sha256"] = staged._file_sha(path)
        self.save_json(self.package / "worker_release_manifest.json", self.release)
        result = self.collect()
        self.assertEqual(result["failure_reason"], "original_contract_bytes_mismatch")

    def test_changed_identity_volume_and_retained_lock_refused(self):
        self.patch(observation, "IDENTITY", "0" * 64)
        self.assertEqual(self.collect()["failure_reason"], "original_candidate_identity_mismatch")

    def test_wrong_volume_is_rejected(self):
        self.volume["volume_id"] = "other-volume"
        self.run_process.return_value["_stdout_full"] = json.dumps(self.volume)
        result = self.collect()
        self.assertFalse(result["status_ok"])
        self.assertEqual(result["phase"], "OBSERVING_FIXED_VOLUME")

    def test_low_space_reported_without_blocking_read_only_observation(self):
        self.volume['free_bytes'] = 1
        self.run_process.return_value['_stdout_full'] = json.dumps(self.volume)
        result = self.collect()
        self.assertTrue(result['status_ok'], result)
        self.assertFalse(result['volume']['reserve_satisfied'])
        self.assertFalse(result['independent_acceptance'])

    def test_any_lock_including_dangling_symlink_refused(self):
        lock = self.candidate.parent / ".staged-upgrade.lock"
        lock.write_bytes(b"retained")
        self.assertEqual(self.collect()["failure_reason"], "candidate_lock_present")
        lock.unlink()
        lock.symlink_to(self.base / "missing")
        self.assertFalse(self.collect()["status_ok"])

    def test_ready_receipt_paths_versions_and_freeze_escape_refused(self):
        for key, value in (("status", "BUILDING"), ("identity", "wrong"),
                           ("pip_freeze_path", r"C:\secret.txt"),
                           ("loaded", dict(self.state["loaded"], version="2026.8")),
                           ("loaded", dict(self.state["loaded"], executable=r"C:\old\python.exe"))):
            state = dict(self.state, **{key: value})
            self.save_json(self.candidate / "state.json", state)
            self.assertFalse(self.collect()["status_ok"], key)
        self.save_json(self.candidate / "state.json", self.state)

    def test_changed_source_patch_freeze_or_generated_bytes_refused(self):
        paths = [self.candidate / "repo/freqtrade/data/source_100.txt", self.candidate / "source.patch",
                 self.local(str(self.freeze_path)), self.candidate / "repo/freqtrade.egg-info/PKG-INFO"]
        for path in paths:
            raw = path.read_bytes()
            path.write_bytes(raw + b"changed")
            self.assertFalse(self.collect()["status_ok"], path)
            path.write_bytes(raw)

    def test_unknown_metadata_and_pycache_are_not_implicitly_permitted(self):
        path = self.candidate / "repo/freqtrade.egg-info/unknown.txt"
        path.write_bytes(b"unexpected")
        self.assertEqual(self.collect()["failure_reason"], "unexpected_generated_metadata")
        path.unlink()
        (self.candidate / "repo/freqtrade/__pycache__").mkdir()
        self.assertEqual(self.collect()["failure_reason"], "unexpected_source_directory")

    def test_source_symlinks_and_hardlinks_refused(self):
        path = self.candidate / "repo/freqtrade/data/source_100.txt"
        raw = path.read_bytes()
        path.unlink()
        target = self.base / "outside"
        target.write_bytes(raw)
        path.symlink_to(target)
        self.assertFalse(self.collect()["status_ok"])
        path.unlink()
        os.link(target, path)
        self.assertFalse(self.collect()["status_ok"])

    def test_missing_or_changed_executable_refused_without_running_it(self):
        (self.candidate / ".venv/Scripts/python.exe").unlink()
        self.assertFalse(self.collect()["status_ok"])
        for action in self.forbidden:
            action.assert_not_called()

    def test_outbox_selects_only_original_claim_generation(self):
        for number, key in enumerate(("task_id", "claim_id", "worker_generation", "node_id")):
            meta = copy.deepcopy(self.meta)
            meta["payload"][key] = "SECRET_OTHER_ID"
            self.save_json(self.outbox / ("pending_result_" + observation.TASK_ID + "_%s.json" % number), meta)
        (self.outbox / "unrelated.json").symlink_to(self.base / "missing-secret")
        result = self.collect()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(len(result["result_outbox"]["files"]), 1)
        self.assertNotIn("SECRET", json.dumps(result))

    def test_outbox_symlink_limits_and_missing_are_not_settlement(self):
        self.pending.unlink()
        self.assertEqual(self.collect()["result_outbox"]["status"], "NO_MATCHING_PENDING_NOT_SETTLEMENT_PROOF")
        self.pending.symlink_to(self.base / "missing")
        self.assertFalse(self.collect()["status_ok"])

    def test_existing_relative_worker_outbox_config_is_supported(self):
        self.worker.outbox_dir = Path('outbox')
        self.worker.result_outbox_dir = Path('outbox/results')
        abspath = os.path.abspath
        def native_abspath(value):
            if value == 'outbox':
                return str(observation.WORKER_ROOT / 'outbox')
            if value == 'outbox/results':
                return str(observation.WORKER_ROOT / 'outbox/results')
            return abspath(value)
        with mock.patch.object(os.path, 'abspath', side_effect=native_abspath):
            result = self.collect()
        self.assertTrue(result['status_ok'], result)

    def test_windows_reparse_attribute_refused(self):
        target = self.candidate / 'repo/freqtrade/data/source_100.txt'
        lstat = Path.lstat
        def attributes(path):
            info = lstat(path)
            if path != target:
                return info
            return SimpleNamespace(st_mode=info.st_mode, st_nlink=info.st_nlink, st_file_attributes=0x400)
        with mock.patch.object(Path, 'lstat', attributes):
            result = self.collect()
        self.assertFalse(result['status_ok'])

    def test_outbox_cannot_use_task_supplied_or_outside_worker_path(self):
        self.worker.outbox_dir = PureWindowsPath(r'C:\secrets')
        self.worker.result_outbox_dir = PureWindowsPath(r'C:\secrets\results')
        result = self.collect()
        self.assertEqual(result['failure_reason'], 'outbox_outside_worker_namespace')

    def test_negative_attempts_and_raw_error_objects_never_leak(self):
        self.meta['attempts'] = -1
        self.meta['last_error'] = {'SECRET_ERROR': 'never echo'}
        self.save_json(self.pending, self.meta)
        result = self.collect()
        self.assertEqual(result['failure_reason'], 'invalid_outbox_attempts')
        self.assertNotIn('SECRET', json.dumps(result))

    def test_all_scans_reads_and_time_are_bounded(self):
        for key, value, reason in (("MAX_BYTES", 1, "observation_byte_limit"),
                                   ("MAX_SECONDS", -1, "observation_time_limit"),
                                   ("MAX_SOURCE_ENTRIES", 1, "source_entry_limit"),
                                   ("MAX_OUTBOX_ENTRIES", 0, "outbox_entry_limit"),
                                   ("MAX_OUTBOX_MATCHES", 0, "outbox_match_limit")):
            with mock.patch.object(observation, key, value):
                result = self.collect()
                self.assertEqual(result["failure_reason"], reason)
                self.assertFalse(result["status_ok"])

    def test_ready_mutation_during_outbox_read_is_detected(self):
        original = observation._outbox_inventory
        def mutate(worker, reads):
            result = original(worker, reads)
            path = self.candidate / "state.json"
            path.write_bytes(path.read_bytes() + b" ")
            return result
        self.patch(observation, "_outbox_inventory", side_effect=mutate)
        self.assertEqual(self.collect()["failure_reason"], "file_hash_mismatch")

    def test_error_classification_never_returns_raw_errors(self):
        for error, category in (("timed out SECRET", "TIMEOUT"), ("SSL SECRET", "TLS"),
                                ("IncompleteRead SECRET", "TRANSPORT"), ("403 SECRET", "AUTHORIZATION"),
                                ("409 claim SECRET", "CLAIM_OR_FENCE"), ("SECRET_UNKNOWN", "UNCLASSIFIED")):
            self.assertEqual(observation._error_class({"error": error}), category)


if __name__ == "__main__":
    unittest.main()
