"""Affected install/binding fixtures only. Audit blocks network/process/native dispatch."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import uuid
import zipfile

HERE = Path(__file__).resolve().parents[1]
PREP = HERE.parent
PACKAGE = HERE / "prepared/local-worker-client_windows_v1.1.23.164.zip"
MANIFEST = json.loads((HERE / "prepared/local-worker-client_windows_v1.1.23.164_manifest.json").read_bytes())
TASK = json.loads((HERE / "DIAGNOSTIC_TASK.NOT_ISSUED.json").read_bytes())
NOW = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)
REAL_PATH = Path
TEST_WORK = HERE / "test-work"
TEST_WORK.mkdir(exist_ok=True)
OBSERVED = {}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def atomic_fixture_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.posix_spawn"}:
        raise AssertionError("network_or_subprocess_forbidden_in_fixture")
    targets = []
    if event == "open" and not isinstance(args[0], int):
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            targets.append(args[0])
    if event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime"}:
        targets.append(args[0])
    if event in {"os.rename", "os.link", "os.symlink"}:
        targets.append(args[1])
        if event == "os.rename":
            targets.append(args[0])
    for target in targets:
        if isinstance(target, int):
            continue
        path = Path(target)
        # shutil.rmtree uses descriptor-relative names; the temp tree is its only caller.
        if not path.is_absolute():
            continue
        if not path.absolute().is_relative_to(TEST_WORK):
            raise AssertionError("write_outside_isolated_test_tree")


sys.addaudithook(audit)


def extract_worker_methods(source, names):
    tree = ast.parse(source.read_bytes())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LocalWorker")
    chosen = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in chosen} == set(names)
    body = ast.ClassDef(name="FixtureWorker", bases=[], keywords=[], body=chosen, decorator_list=[])
    namespace = {"Path": Path, "datetime": datetime, "timezone": timezone, "os": os,
        "zipfile": zipfile, "uuid": uuid, "json": json, "hashlib": hashlib,
        "VERSION": "1.1.23.164", "now_iso": lambda: NOW.isoformat(),
        "file_hash": lambda p: sha(Path(p).read_bytes()),
        "normalize_worker_version": lambda v: str(v).removeprefix("V"),
        "atomic_write_json": atomic_fixture_json,
        "retry_request": lambda fn, logger, **kwargs: fn()}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[body], type_ignores=[])),
                 str(source), "exec"), namespace)
    return namespace["FixtureWorker"]


class BindingDelivery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=TEST_WORK)
        self.root = Path(self.temp.name)
        self.release = self.root / "release"
        self.release.mkdir()
        with zipfile.ZipFile(PACKAGE) as archive:
            archive.extractall(self.release)
        self.manifest = copy.deepcopy(MANIFEST)
        atomic_fixture_json(self.release / "worker_release_manifest.json", self.manifest)
        self.saved_path = list(sys.path)
        self.saved_modules = {k: v for k, v in sys.modules.items()
                              if k.startswith(("qf_d_storage", "qf_d_readonly_bootstrap", "qf_d_process_observation", "qf_worker_lifecycle"))}
        for name in self.saved_modules:
            del sys.modules[name]
        sys.path.insert(0, str(self.release))
        spec = importlib.util.spec_from_file_location("qf_d_readonly_bootstrap", self.release / "qf_d_readonly_bootstrap.py")
        self.b = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = self.b
        spec.loader.exec_module(self.b)
        from qf_d_storage import consumer, sampler
        import qf_d_process_observation
        self.consumer, self.sampler, self.pids = consumer, sampler, qf_d_process_observation
        cls = extract_worker_methods(self.release / "local_worker_client.py",
            {"execute_task", "_execute_worker_self_update", "_manifest_identity_hash", "submit_result",
             "_ensure_autonomy_result_fields", "_autonomy_fields", "_five_dimension_score"})
        self.worker = cls()
        self.task = {k: copy.deepcopy(v) for k, v in TASK.items() if k != "status"}
        self.task.update(task_id="fixture-task", claim_id="fixture-claim",
            worker_generation="fixture-generation", lease_token="fixture-not-a-real-token",
            lease_expires_at="2026-10-09T14:02:00+00:00")
        self.now = NOW
        self.work = self.root / "original-work"
        self.work.mkdir()
        self.worker.work_dir, self.worker.node_id = self.work, "local-01"
        self.worker.config = {"node_id": "local-01", "research_d_io_required": True,
                              "current_task": self.task["task_id"]}
        self.worker._runtime_source_hash = MANIFEST["source_hash"]
        self.worker._runtime_instance_id = self.task["worker_generation"]
        self.worker._active_task_state_path = self.work / "active_task_state.json"
        self.worker._instance_lock_handle = (self.work / "original-instance-lock").open("a+b")
        self.addCleanup(self.worker._instance_lock_handle.close)
        context = {k: self.task[k] for k in ("task_id", "claim_id", "worker_generation", "lease_token")}
        self.worker._claim_context_for_task = lambda task_id: copy.deepcopy(context)
        self.worker._write_active_task_state = lambda task, phase: self.write_state(task, phase)
        self.worker._write_runtime_identity = lambda state: None  # Existing control API is not under test.
        self.worker.logger = types.SimpleNamespace(info=lambda *a: None)
        self.worker.load_valve = types.SimpleNamespace(current_mode=types.SimpleNamespace(value="fixture"))
        self.write_state()
        self.policy = json.loads((self.release / self.b.POLICY_MEMBER).read_bytes())
        self.native_temp = self.map_path(self.policy["rules"]["L01_roots"]["temp"])
        self.native_temp.mkdir(parents=True)
        self.sample_calls = 0
        fake_os = types.SimpleNamespace(name="nt", fstat=os.fstat, getpid=os.getpid,
                                        environ={"SystemRoot": "fixture-system-root"})
        fake_date = types.SimpleNamespace(now=lambda zone=None: self.now,
                                          fromisoformat=datetime.fromisoformat)
        self.patches = [patch.object(self.b, "os", fake_os), patch.object(self.b, "Path", self.map_path),
            patch.object(self.b, "datetime", fake_date),
            patch.object(sampler, "bounded_native_sample", side_effect=self.sample),
            patch.object(self.pids, "bounded_process_observation", return_value={
                "status": "COMPLETE_PID_ENUMERATION", "observed_at": NOW.isoformat(),
                "worker_pid": os.getpid(), "records": [], "external_writer_coverage": "UNKNOWN"}),
            patch.object(self.b, "bounded_runtime_observation", return_value={
                "status": "NOT_EXECUTED_FIXTURE_RUNTIME_OPTIONAL", "records": []})]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        for name in list(sys.modules):
            if name.startswith(("qf_d_storage", "qf_d_readonly_bootstrap", "qf_d_process_observation", "qf_worker_lifecycle")):
                del sys.modules[name]
        sys.modules.update(self.saved_modules)
        sys.path[:] = self.saved_path
        self.temp.cleanup()

    def map_path(self, value):
        text = str(value)
        virtual = PureWindowsPath(text)
        if virtual.drive.upper() in ("C:", "D:"):
            return self.root.joinpath("mapped", virtual.drive[0], *virtual.parts[1:])
        return REAL_PATH(value)

    def write_state(self, task=None, phase="RUNNING"):
        atomic_fixture_json(self.worker._active_task_state_path, {"phase": phase, "task": task or self.task})

    def sample(self, scope, **kwargs):
        self.sample_calls += 1
        self.assertEqual(scope["persistent_roots"],
            [self.policy["rules"]["L01_roots"][k] for k in self.b.ROOT_KEYS])
        self.assertEqual(kwargs["temp_directory"], self.policy["rules"]["L01_roots"]["temp"])
        return {"sample_id": "unsigned-fixture-not-Windows", "scope_sha256": self.consumer.scope_identity(scope),
            "status": "COMPLETE", "started_at": NOW.isoformat(), "observed_at": self.now.isoformat(),
            "allocated_bytes": 1_000_000, "volume": {"volume_id": "fixture-only"}, "records": [], "gaps": []}

    def ref(self):
        return self.task["params"]["D_readonly_bundle_ref"]

    def manifest_changed(self):
        atomic_fixture_json(self.release / "worker_release_manifest.json", self.manifest)
        self.ref()["manifest_identity_hash"] = self.b.manifest_identity(self.manifest)
        self.write_state()

    def rejects_before_sample(self, pattern=None):
        with self.assertRaises((ValueError, OSError)) as error:
            self.b.run(self.worker, self.task)
        if pattern:
            self.assertRegex(str(error.exception), pattern)
        self.assertEqual(self.sample_calls, 0)

    def test_original_dispatch_without_config_ref_or_workdir_materials(self):
        before = copy.deepcopy(self.worker.config)
        result = self.worker.execute_task(self.task)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.worker.config, before)
        self.assertFalse((self.work / "D_readonly_binding.json").exists())
        self.assertFalse((self.work / "d_drive_storage_policy.json").exists())
        self.assertEqual(self.sample_calls, 1)
        details = result["details"]
        self.assertFalse(details["engine_started"])
        self.assertFalse(details["SDK_or_model_construct"])
        self.assertFalse(details["admission_issued"])
        self.assertEqual(details["first_window_status"], "FIRST_WINDOW_UNPROVEN")
        self.assertEqual(details["installed_material_binding"]["descriptor"], self.ref()["descriptor"])
        self.assertNotIn("lease_token", json.dumps(details))

    def test_stale_config_ref_is_not_read_or_updated(self):
        self.worker.config["D_readonly_binding_ref"] = {"path": r"C:\Users\fixture\.env", "sha256": "0" * 64}
        result = self.worker.execute_task(self.task)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.worker.config["D_readonly_binding_ref"]["path"], r"C:\Users\fixture\.env")
        self.assertFalse(result["details"]["installed_material_binding"]["global_config_ref_used"])

    def test_missing_claimed_ref_does_not_fallback_to_old_config(self):
        self.worker.config["D_readonly_binding_ref"] = {"path": "fixture-unused"}
        del self.task["params"]["D_readonly_bundle_ref"]
        self.write_state()
        self.rejects_before_sample("claimed_package_binding_required")

    def test_missing_each_installed_material_or_manifest(self):
        for name in (self.b.DESCRIPTOR_MEMBER, self.b.POLICY_MEMBER, "worker_release_manifest.json"):
            path = self.release / name
            raw = path.read_bytes()
            path.unlink()
            self.rejects_before_sample()
            path.write_bytes(raw)

    def test_wrong_task_pins_are_rejected(self):
        original = copy.deepcopy(self.ref())
        for key in ("package_hash", "source_hash", "manifest_identity_hash", "worker_version"):
            self.task["params"]["D_readonly_bundle_ref"] = copy.deepcopy(original)
            self.ref()[key] = "1.1.23.999" if key == "worker_version" else "0" * 64
            self.write_state()
            self.rejects_before_sample()

    def test_wrong_descriptor_policy_hash_and_arbitrary_path_not_consumed(self):
        original = copy.deepcopy(self.ref())
        for field in ("descriptor", "policy"):
            for wrong in ({"member": "../secret", "sha256": "0" * 64},
                          {"member": r"C:\Users\fixture\.env", "sha256": "0" * 64},
                          {**original[field], "sha256": "0" * 64}):
                self.task["params"]["D_readonly_bundle_ref"] = copy.deepcopy(original)
                self.ref()[field] = wrong
                self.write_state()
                self.rejects_before_sample("claimed_material_reference_mismatch")

    def test_descriptor_or_helper_or_dependency_tamper(self):
        for name in (self.b.DESCRIPTOR_MEMBER, "qf_d_readonly_bootstrap.py", "qf_d_storage/sampler.py"):
            path = self.release / name
            raw = path.read_bytes()
            path.write_bytes(raw + b"\n")
            self.rejects_before_sample("byte_bound|hash_changed")
            path.write_bytes(raw)

    def test_symlink_hardlink_and_reparse_material_rejected(self):
        path = self.release / self.b.DESCRIPTOR_MEMBER
        raw = path.read_bytes()
        other = self.root / "duplicate-fixture.json"
        other.write_bytes(raw)
        path.unlink()
        path.symlink_to(other)
        self.rejects_before_sample("reparse")
        path.unlink()
        os.link(other, path)
        self.rejects_before_sample("hardlink")
        path.unlink()
        path.write_bytes(raw)
        real_lstat = Path.lstat
        def reparse(p, *args, **kwargs):
            value = real_lstat(p, *args, **kwargs)
            if p == path:
                return types.SimpleNamespace(st_mode=value.st_mode, st_file_attributes=0x400, st_nlink=1)
            return value
        with patch.object(Path, "lstat", reparse):
            self.rejects_before_sample("reparse")

    def test_duplicate_json_and_duplicate_manifest_members_rejected(self):
        path = self.release / "worker_release_manifest.json"
        original = path.read_bytes()
        path.write_bytes(b'{"files":[],"files":[]}')
        self.rejects_before_sample("duplicate")
        path.write_bytes(original)
        self.manifest["files"].append(copy.deepcopy(self.manifest["files"][0]))
        self.manifest_changed()
        self.rejects_before_sample("duplicate")

    def test_wrong_executing_release_or_generation_rejected(self):
        other = extract_worker_methods(PREP / "bootstrap-next-candidate/runtime/local_worker_client.py", {"execute_task"})
        original = self.worker.execute_task
        self.worker.execute_task = types.MethodType(other.execute_task, self.worker)
        self.rejects_before_sample("executing_release_mismatch")
        self.worker.execute_task = original
        self.worker._runtime_instance_id = "fixture-other-generation"
        self.rejects_before_sample("generation")

    def test_missing_required_closure_and_oversize_allocation(self):
        original = copy.deepcopy(self.manifest)
        self.manifest["files"] = [r for r in self.manifest["files"] if r["path"] != "qf_d_storage/sampler.py"]
        self.manifest_changed()
        self.rejects_before_sample("closure_missing_or_bound")
        self.manifest = original
        for row in self.manifest["files"]:
            if row["path"] == self.b.DESCRIPTOR_MEMBER:
                row["size_bytes"] = 3 * 1024 * 1024
        self.manifest_changed()
        self.rejects_before_sample("closure_missing_or_bound")

    def test_claim_mismatch_body_change_expiry_rechecked(self):
        self.task["lease_expires_at"] = "2026-10-09T13:59:00+00:00"
        self.write_state()
        self.rejects_before_sample("lease_expired")
        self.task["lease_expires_at"] = "2026-10-09T14:02:00+00:00"
        self.write_state()
        self.task["params"]["extra"] = "not-original-body"
        self.rejects_before_sample("body_changed")
        del self.task["params"]["extra"]
        self.task["claim_id"] = "fixture-wrong-claim"
        self.write_state()
        self.rejects_before_sample("claim_and_instance")

    def test_expiry_after_observation_does_not_return_success(self):
        original = self.sample
        def later(scope, **kwargs):
            result = original(scope, **kwargs)
            self.now = datetime(2026, 10, 9, 14, 3, tzinfo=timezone.utc)
            return result
        with patch.object(self.sampler, "bounded_native_sample", side_effect=later):
            with self.assertRaisesRegex(ValueError, "lease_expired"):
                self.b.run(self.worker, self.task)

    def test_absent_D_temp_no_mkdir_no_C_fallback(self):
        self.native_temp.rmdir()
        self.rejects_before_sample("no_C_fallback")
        self.assertFalse(self.native_temp.exists())

    def test_claim_envelope_preserves_binding_params(self):
        path = PREP.parents[1].parent / "r72-research-continuation-20261002/main-docs/runtime/api/main.py"
        tree = ast.parse(path.read_bytes())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "worker_claim_task_envelope")
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])), str(path), "exec"), namespace)
        envelope = namespace[fn.name](self.task, "worker_system_observability", "fixture-readonly")
        self.assertEqual(envelope["params"]["D_readonly_bundle_ref"], self.ref())
        self.assertNotIn("lease_token", envelope)

    def self_update(self, damage=False):
        work = self.root / ("updater-damaged" if damage else "updater")
        work.mkdir()
        cls = extract_worker_methods(self.release / "local_worker_client.py",
                                     {"_execute_worker_self_update", "_manifest_identity_hash"})
        worker = cls()
        worker.node_id, worker.work_dir, worker.evidence_dir = "local-01", work, work
        worker._runtime_source_hash, worker._runtime_instance_id = "fixture-old-source", "fixture-old-generation"
        config_path = work / "worker_config.local-01.json"
        config_path.write_bytes(b'{"node_id":"local-01","fixture_preserve":true}\n')
        before = config_path.read_bytes()
        worker._manifest_url = lambda: "fixture://no-network"
        worker._fetch_worker_manifest = lambda *a, **k: copy.deepcopy(self.manifest)
        worker._local_package_identity = lambda **k: {}
        worker._safe_write_json = atomic_fixture_json
        worker.upload_evidence = lambda *a: {"status": "stored", "file_id": "fixture-no-upload"}
        worker._ensure_persistent_supervisor_contract = lambda **k: {"status": "installed", "fixture_only": True}
        def download(url, target, **kwargs):
            shutil.copyfile(PACKAGE, target)
        worker._download_url_to_file = download
        if damage:
            worker._fetch_worker_manifest = lambda *a, **k: copy.deepcopy(self.manifest)
            row = next(r for r in self.manifest["files"] if r["path"] == self.b.DESCRIPTOR_MEMBER)
            row["sha256"] = "0" * 64
        params = {"package_hash": MANIFEST["package_hash"], "source_hash": MANIFEST["source_hash"],
                  "manifest_identity_hash": worker._manifest_identity_hash(self.manifest)}
        result = worker._execute_worker_self_update("fixture-update-not-issued", params)
        self.assertEqual(config_path.read_bytes(), before)
        return result, work

    def test_original_selfupdate_installs_two_members_preserves_config_and_stages_ACK(self):
        result, work = self.self_update()
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["details"]["update_state"], "STAGED_WAITING_RESULT_ACK")
        self.assertTrue(result["activation_pending"])
        release = work / "worker_releases/V1.1.23.164"
        self.assertEqual((release / self.b.POLICY_MEMBER).read_bytes(), (HERE / "materials" / self.b.POLICY_MEMBER).read_bytes())
        self.assertEqual((release / self.b.DESCRIPTOR_MEMBER).read_bytes(), (HERE / "materials" / self.b.DESCRIPTOR_MEMBER).read_bytes())
        installed = json.loads((release / "worker_release_manifest.json").read_bytes())
        self.assertEqual(self.b.manifest_identity(installed), self.ref()["manifest_identity_hash"])
        self.assertFalse((work / "D_readonly_binding.json").exists())
        # Model an activated source path only; no real supervisor/ACK was run.
        cls = extract_worker_methods(release / "local_worker_client.py", {"execute_task"})
        self.worker.execute_task = types.MethodType(cls.execute_task, self.worker)
        with patch.object(self.b, "__file__", str(release / "qf_d_readonly_bootstrap.py")):
            result = self.worker.execute_task(self.task)
        self.assertEqual(result["status"], "success")

    def test_original_selfupdate_bad_material_hash_fails_no_pending_activation(self):
        result, work = self.self_update(damage=True)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["details"]["update_state"], "STAGE_FAILED")
        self.assertFalse(result["activation_pending"])
        self.assertFalse((work / "pending_worker_release.json").exists())

    def test_readonly_contract_flags_remain_required(self):
        self.task["params"]["no_model_call"] = False
        self.write_state()
        self.rejects_before_sample("readonly_no_model_contract")

    def submit_to_memory(self, result):
        bodies = []
        def capture(request, **kwargs):
            bodies.append(request.data)
            return io.BytesIO(json.dumps({"status": "received", "task_id": self.task["task_id"]}).encode())
        self.worker.client = types.SimpleNamespace(base_url="https://fixture.invalid", token="fixture-only",
                                                    default_timeout=1, open=capture)
        self.worker._research_note_ack = lambda *a: None
        self.worker._record_hub_http_success = lambda *a: None
        self.worker._record_hub_http_failure = lambda *a: None
        self.worker._queue_pending_result = lambda *a: self.fail("unexpected fixture queue")
        self.worker.logger.error = lambda *a: None
        reply = self.worker.submit_result(self.task["task_id"], result["status"], result["summary"],
                                          result["details"], task=self.task)
        self.assertEqual(reply["status"], "received")
        self.assertEqual(len(bodies), 1)
        wire = bodies[0]
        payload = json.loads(wire)
        self.assertIn("five_dimension_score", payload["details"])
        self.assertEqual(payload["claim_id"], self.task["claim_id"])
        self.assertEqual(payload["lease_token"], self.task["lease_token"])
        self.assertLessEqual(len(wire), self.b.MAX_RECORD)
        return len(wire)

    def test_Faraday_1200_record_counterexample_complete_original_submit_is_bounded(self):
        scope = {"project_id": self.b.PROJECT_ID,
            "persistent_roots": [self.policy["rules"]["L01_roots"][k] for k in self.b.ROOT_KEYS],
            "source": "unsigned-fixture-original-policy"}
        sample = self.sample(scope, temp_directory=self.policy["rules"]["L01_roots"]["temp"])
        sample["records"] = [{"path": "D:\\fixture\\data\\f%04d-" % i,
            "volume_serial": 1, "file_id": "%032x" % i, "directory": False,
            "links": 1, "reparse": False, "delete_pending": False, "allocated_bytes": 4096,
            "logical_bytes": 100, "write_time": 1, "change_time": 1, "volume_id": "fixture-D"}
            for i in range(1200)]
        with patch.object(self.sampler, "bounded_native_sample", return_value=sample):
            initial = self.b.run(self.worker, self.task)
            remaining = self.b.MAX_RECORD - len(json.dumps(initial["details"], ensure_ascii=True).encode("ascii"))
            for row in sample["records"]:
                add = min(220 - len(row["path"]), remaining)
                row["path"] += "x" * add
                remaining -= add
            self.assertEqual(remaining, 0)
            compact_bytes = len(self.consumer.encoded(sample))
            self.assertLess(compact_bytes, self.sampler.MAX_OUTPUT)
            result = self.b.run(self.worker, self.task)
        observation = result["details"]["D_allocated_observation"]
        self.assertFalse(observation["full_metadata_records_returned"])
        self.assertEqual(observation["full_observation_sha256"], self.consumer.digest(sample))
        self.assertNotIn("records", observation)
        wire_bytes = self.submit_to_memory(result)
        OBSERVED["Faraday_P2_regression"] = {"records": 1200, "max_path_chars": 220,
            "sampler_compact_bytes": compact_bytes, "complete_return_bytes": len(json.dumps(result).encode()),
            "original_lifecycle_wire_bytes": wire_bytes, "limit_bytes": self.b.MAX_RECORD,
            "metadata_summarized_with_hash": True, "network_calls": 0}

    def test_reserve_boundary_and_real_autonomy_fields_at_full_result_limit(self):
        result = self.b.run(self.worker, self.task)
        result["details"]["fixture_padding"] = ""
        bound = self.b.MAX_RECORD - self.b.SUBMIT_RESERVE
        initial = len(json.dumps(result, ensure_ascii=True).encode("ascii"))
        result["details"]["fixture_padding"] = "x" * (bound - initial)
        self.assertTrue(self.b.result_fits_submission(self.worker, self.task, result))
        wire = self.submit_to_memory(result)
        result["details"]["fixture_padding"] += "x"
        self.assertFalse(self.b.result_fits_submission(self.worker, self.task, result))
        OBSERVED["reserve_boundary"] = {"complete_return_bytes": bound, "wire_bytes": wire,
            "reserved_bytes": self.b.SUBMIT_RESERVE, "one_byte_over_summarizes": True}

    def test_actual_oversized_submit_fields_rejected_without_truncation(self):
        result = self.b.run(self.worker, self.task)
        larger_task = {**self.task, "lease_token": "x" * self.b.MAX_RECORD}
        self.assertFalse(self.b.result_fits_submission(self.worker, larger_task, result))
        self.assertNotIn("lease_token", json.dumps(result))


if __name__ == "__main__":
    program = unittest.main(verbosity=2, exit=False)
    print("OBSERVED=" + json.dumps(OBSERVED, sort_keys=True))
    raise SystemExit(0 if program.result.wasSuccessful() else 1)

