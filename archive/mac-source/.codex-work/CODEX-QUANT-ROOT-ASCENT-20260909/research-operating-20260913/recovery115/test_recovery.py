"""Isolated real publisher/gate/updater behavior. No production import or I/O."""
import ast
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

import post_activation_rollback as recovery


HERE = Path(__file__).resolve().parent
C = HERE.parent
D = C.parent
GATE = C / "hub-paired/worker_dispatch_gate.py"
MONITOR = D / "integrated-20260912/monitor-fix/manifest_version_check.py"
MONITOR_SHA = "8c0ab2fa4c14e3c0387bc73cfd202e072df1e937a1dac8a3c215164baf4328c3"
CHANGED = {"deepseek_harness_canary.py", "local_worker_client.py",
           "qf_paired_worker.py", "qf_research_artifact_transport.py"}
LEGACY_RECOVERY = C / "recovery114"


def json_write(path, value):
    Path(path).write_bytes(recovery.canonical(value))


def snapshot(path):
    return {str(p.relative_to(path)): (recovery.sha(p.read_bytes()), stat.S_IMODE(p.stat().st_mode))
            for p in path.rglob("*") if p.is_file()}


def original_functions(raw, names, namespace, class_methods=False):
    tree = ast.parse(raw)
    candidates = ([node for cls in tree.body if isinstance(cls, ast.ClassDef) for node in cls.body]
                  if class_methods else tree.body)
    nodes = [node for node in candidates if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<frozen-unmodified-functions>", "exec"), namespace)
    return namespace


class ReverseCases:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".isolated-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / "root"
        self.pub = recovery.publisher(self.version)
        self.stage = C / recovery.PUBLISHERS[self.version][0].split("/")[0] / f"worker-v{self.version}"
        base = self.stage.parent / f"worker-v{self.version - 1}"
        self.old = self.pub.decode_release(
            (base / f"{self.pub.NAME}_v{self.version - 1}.zip").read_bytes(),
            (base / f"{self.pub.NAME}_v{self.version - 1}_manifest.json").read_bytes(),
            self.version - 1, self.pub.PINS[self.version - 1])
        self.active = self.pub.staged_release(self.stage)
        self.packages = self.root / "11_packages"
        (self.packages / self.pub.NAME).mkdir(parents=True)
        (self.packages / self.pub.LOCK).touch()
        for relative, raw in self.old.files().items():
            path = self.packages / relative
            path.write_bytes(raw)
            path.chmod(0o640)
        for name in ("00_root_seed", "14_ledgers", "09_configs", "10_scripts"):
            (self.root / name).mkdir()
        (self.root / self.pub.ROOT_POINTER).write_bytes(b'{"isolated_root":true}\n')
        self.root_sha = recovery.sha((self.root / self.pub.ROOT_POINTER).read_bytes())
        self.tasks = self.root / "14_ledgers/tasks.jsonl"
        self.tasks.write_bytes(b'{"fixture":"existing_task_do_not_rewrite"}\n')
        self.economics = self.root / "14_ledgers/economic.jsonl"
        self.economics.write_bytes(b'{"fixture":"economic_history_do_not_rollback"}\n')
        self.protected = {p: p.read_bytes() for p in
                          (self.tasks, self.economics, self.root / self.pub.ROOT_POINTER)}
        shutil.copyfile(GATE, self.root / "10_scripts/worker_dispatch_gate.py")
        json_write(self.root / "09_configs/quant_fabric_topology_v1.json", {"retired_worker_nodes": []})
        json_write(self.root / "14_ledgers/worker_upgrade_intervention_state.json", {})
        json_write(self.root / "14_ledgers/durable_worker_autonomy_state.json", {"status": "DURABLE_AUTONOMY_PROVEN"})
        self.state = self.home / "original-publication-transaction"
        self.pub.operate(self.root, self.stage, self.state, self.root_sha, "publish",
                         gate=lambda: {"dispatch_eligible": True})
        self.transaction_sha = recovery.sha((self.state / "transaction.json").read_bytes())
        self.instance = "isolated-activated-" + str(self.version)
        self.worker = {"canonical_authoritative": True, "worker_version": f"1.1.23.{self.version}",
                       "package_hash": self.pub.PINS[self.version]["archive"],
                       "runtime_source_hash": self.pub.PINS[self.version]["source"],
                       "manifest_identity_hash": recovery.sha(recovery.canonical(json.loads(self.active.manifest))),
                       "runtime_instance_id": self.instance, "capabilities": ["worker_self_update"],
                       "startup_owner": "task_scheduler_worker_host",
                       "canonical_runtime_observed_at": datetime.now(timezone.utc).isoformat()}
        self.write_worker()

    def write_worker(self):
        json_write(self.root / "14_ledgers/latest_node_state.json", {"workers": {"local-01": self.worker}})

    def run_recovery(self, apply=True, **kwargs):
        return recovery.recover(self.root, self.state, self.version,
                                kwargs.pop("root_sha256", self.root_sha),
                                kwargs.pop("transaction_sha256", self.transaction_sha),
                                kwargs.pop("runtime_instance", self.instance), apply=apply, **kwargs)

    def unchanged_protected(self):
        for path, raw in self.protected.items():
            self.assertEqual(path.read_bytes(), raw)

    def refused_unchanged(self, reason):
        before = snapshot(self.home)
        with self.assertRaisesRegex((recovery.Refused, self.pub.Refused), reason):
            with patch.object(recovery, "publisher", return_value=self.pub):
                self.run_recovery()
        self.assertEqual(snapshot(self.home), before)

    def test_dry_run_readonly_and_default_cli_not_apply(self):
        before = snapshot(self.home)
        result = self.run_recovery(apply=False)
        self.assertEqual(result["status"], "DRY_RUN_ELIGIBLE")
        self.assertEqual(snapshot(self.home), before)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(recovery.main(["--root", str(self.root), "--state-dir", str(self.state),
                "--from-version", str(self.version), "--expected-root-sha256", self.root_sha,
                "--expected-transaction-sha256", self.transaction_sha,
                "--expected-runtime-instance-id", self.instance]), 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "DRY_RUN_ELIGIBLE")
        self.assertEqual(snapshot(self.home), before)

    def test_apply_exact_restore_modes_manifest_last_idempotent(self):
        events = []
        operate = self.pub.operate
        def traced(*args, **kwargs):
            self.assertEqual(args[4], "rollback")
            return operate(*args, **kwargs, event=events.append)
        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=traced):
            result = self.run_recovery()
        self.pub.current_release(self.packages, self.version - 1)
        claim = json.loads((self.state / "transaction.json").read_bytes())
        self.assertEqual(self.pub.inventory(self.packages, self.old), claim["preimage"])
        self.assertEqual(events[-2:], [self.pub.ARCHIVE, self.pub.MANIFEST])
        before = snapshot(self.home)
        self.run_recovery()
        self.assertEqual(snapshot(self.home), before)
        self.assertFalse(result["task_created"])
        self.assertEqual(result["windows_recovery"], "NOT_RUN")
        self.unchanged_protected()

    def test_reverse_restores_same_inventory_and_retains_frozen_target(self):
        self.assertEqual(set(self.active.members), set(self.old.members))
        self.assertEqual((len(self.old.members), len(self.active.members)), (24, 24))
        self.assertEqual({name for name in self.active.members
                          if self.active.members[name] != self.old.members[name]}, CHANGED)
        for name in CHANGED:
            self.assertEqual((self.packages / self.pub.NAME / name).read_bytes(), self.active.members[name])
        result = self.run_recovery()
        self.assertEqual(result["publisher_receipt"]["status"], "ROLLED_BACK_114_VERIFIED")
        self.assertEqual({p.name for p in (self.packages / self.pub.NAME).iterdir()}, set(self.old.members))
        for name, raw in self.old.members.items():
            self.assertEqual((self.packages / self.pub.NAME / name).read_bytes(), raw)
        self.assertEqual((self.state / "target115.zip").read_bytes(), self.active.archive)
        self.assertEqual((self.state / "target115_manifest.json").read_bytes(), self.active.manifest)
        self.unchanged_protected()

    def test_interrupted_shared_member_restore_resumes_without_new_preimage(self):
        operate = self.pub.operate
        restored = self.pub.NAME + "/deepseek_harness_canary.py"
        original_transaction = (self.state / "transaction.json").read_bytes()
        original_preimage = snapshot(self.state / "preimage114")

        def fail(relative):
            if relative == restored:
                raise RuntimeError("isolated-after-shared-member-restore")

        def injected(*args, **kwargs):
            return operate(*args, **kwargs, event=fail)

        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=injected):
            with self.assertRaisesRegex(RuntimeError, "isolated-after-shared-member-restore"):
                self.run_recovery()
        self.assertEqual((self.packages / restored).read_bytes(), self.old.members["deepseek_harness_canary.py"])
        self.assertEqual((self.packages / self.pub.NAME / "qf_paired_worker.py").read_bytes(),
                         self.active.members["qf_paired_worker.py"])
        self.assertEqual({p.name for p in (self.packages / self.pub.NAME).iterdir()}, set(self.old.members))
        self.assertEqual((self.packages / self.pub.MANIFEST).read_bytes(), self.active.manifest)
        self.run_recovery()
        self.pub.current_release(self.packages, 114)
        self.assertEqual((self.state / "transaction.json").read_bytes(), original_transaction)
        self.assertEqual(snapshot(self.state / "preimage114"), original_preimage)
        self.unchanged_protected()

    def test_original_pre_activation_gate_still_rejects_active_source(self):
        module = recovery.pinned_module(GATE, recovery.GATE_SHA256, "worker_dispatch_gate")
        with patch.dict(sys.modules, {"worker_dispatch_gate": module}):
            before = snapshot(self.home)
            with self.assertRaisesRegex(self.pub.Refused, "worker_not_idle"):
                self.pub.operate(self.root, self.stage, self.state, self.root_sha, "rollback")
            self.assertEqual(snapshot(self.home), before)

    def test_runtime_wrong_version_package_source_manifest_instance_and_authority(self):
        original = dict(self.worker)
        for key, value in (("worker_version", f"1.1.23.{self.version-1}"),
                           ("package_hash", "0" * 64), ("runtime_source_hash", "0" * 64),
                           ("manifest_identity_hash", "0" * 64), ("runtime_instance_id", "foreign"),
                           ("canonical_authoritative", False), ("startup_owner", "manual"),
                           ("identity_conflict", True), ("capabilities", [])):
            with self.subTest(key=key):
                self.worker = {**original, key: value}
                self.write_worker()
                self.refused_unchanged("CAS|not_eligible")

    def test_busy_claim_and_task_refused(self):
        for key in ("current_task", "current_claim_id"):
            self.worker[key] = "existing-busy-owner"
            self.write_worker()
            self.refused_unchanged("worker_busy")
            del self.worker[key]

    def test_stale_missing_and_future_heartbeat_refused(self):
        for age in (181, -60, None):
            self.worker["canonical_runtime_observed_at"] = (
                (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat() if age is not None else "")
            self.write_worker()
            self.refused_unchanged("stale_or_future")

    def test_wrong_root_and_transaction_hash_refused(self):
        for field in ("root_sha256", "transaction_sha256"):
            before = snapshot(self.home)
            with self.assertRaises((recovery.Refused, self.pub.Refused)), patch.object(recovery, "publisher", return_value=self.pub):
                self.run_recovery(**{field: "0" * 64})
            self.assertEqual(snapshot(self.home), before)

    def test_foreign_bytes_mode_inventory_and_manifest_refused(self):
        client = self.packages / self.pub.NAME / self.pub.CLIENT
        original = client.read_bytes()
        client.write_bytes(b"foreign-write-do-not-overwrite")
        self.refused_unchanged("foreign_bytes")
        client.write_bytes(original)
        client.chmod(0o600)
        self.refused_unchanged("foreign_mode")
        client.chmod(0o640)
        extra = client.parent / "foreign.py"
        extra.write_bytes(b"foreign")
        self.refused_unchanged("foreign_inventory")
        extra.unlink()
        (self.packages / self.pub.MANIFEST).write_bytes(b"{}")
        self.refused_unchanged("foreign_bytes")

    def test_missing_corrupt_preimage_or_retained_target_refused(self):
        path = self.state / f"preimage{self.version-1}" / self.pub.ARCHIVE
        raw = path.read_bytes()
        path.write_bytes(b"corrupt")
        self.refused_unchanged("archive_CAS")
        path.write_bytes(raw)
        target = self.state / f"target{self.version}.zip"
        target.write_bytes(b"corrupt")
        self.refused_unchanged("archive_CAS")

    def test_gate_dependency_hash_and_unreadable_sources_refused(self):
        gate = self.root / "10_scripts/worker_dispatch_gate.py"
        gate.write_bytes(gate.read_bytes() + b"\n")
        self.refused_unchanged("dependency_hash")
        shutil.copyfile(GATE, gate)
        (self.root / "14_ledgers/worker_upgrade_intervention_state.json").unlink()
        self.refused_unchanged("unreadable_governance")

    def test_shared_lock_prevents_gate_and_writes(self):
        before = snapshot(self.home)
        with (self.packages / self.pub.LOCK).open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(recovery, "post_activation_gate", side_effect=AssertionError("gate_before_lock")):
                with self.assertRaises(BlockingIOError):
                    self.run_recovery()
        self.assertEqual(snapshot(self.home), before)

    def test_reacquired_lock_rechecks_busy_before_first_write(self):
        original = recovery.post_activation_gate
        calls = []
        def gate(*args):
            with (self.packages / self.pub.LOCK).open("rb") as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = original(*args)
            calls.append(result)
            if len(calls) == 1:
                self.worker["current_claim_id"] = "new-claim-between-locks"
                self.write_worker()
            return result
        before_packages = snapshot(self.packages)
        before_state = snapshot(self.state)
        with patch.object(recovery, "post_activation_gate", side_effect=gate):
            with self.assertRaisesRegex(recovery.Refused, "worker_busy"):
                self.run_recovery()
        self.assertEqual(snapshot(self.packages), before_packages)
        self.assertEqual(snapshot(self.state), before_state)

    def test_interrupted_reverse_mixed_state_resumes_from_original_preimage(self):
        operate = self.pub.operate
        def fail(relative):
            if relative == self.pub.ARCHIVE:
                raise RuntimeError("isolated-after-archive")
        def injected(*args, **kwargs):
            return operate(*args, **kwargs, event=fail)
        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=injected):
            with self.assertRaisesRegex(RuntimeError, "isolated-after-archive"):
                self.run_recovery()
        self.assertEqual((self.packages / self.pub.ARCHIVE).read_bytes(), self.old.archive)
        self.assertEqual((self.packages / self.pub.MANIFEST).read_bytes(), self.active.manifest)
        self.run_recovery()
        self.pub.current_release(self.packages, self.version - 1)
        self.unchanged_protected()

    def test_mid_reverse_root_change_stops_without_overwriting_foreign_root(self):
        operate = self.pub.operate
        def change(relative):
            if relative == self.pub.ARCHIVE:
                (self.root / self.pub.ROOT_POINTER).write_bytes(b"foreign-root")
        def injected(*args, **kwargs):
            return operate(*args, **kwargs, event=change)
        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=injected):
            with self.assertRaisesRegex(self.pub.Refused, "current_root_changed"):
                self.run_recovery()
        self.assertEqual((self.root / self.pub.ROOT_POINTER).read_bytes(), b"foreign-root")
        self.assertEqual((self.packages / self.pub.MANIFEST).read_bytes(), self.active.manifest)
        self.assertEqual(self.tasks.read_bytes(), self.protected[self.tasks])

    def test_mid_reverse_foreign_write_stops_and_is_not_replaced_on_retry(self):
        operate = self.pub.operate
        client = self.packages / self.pub.NAME / self.pub.CLIENT
        def change(relative):
            if relative == self.pub.ARCHIVE:
                client.write_bytes(b"foreign-mid-transition")
        def injected(*args, **kwargs):
            return operate(*args, **kwargs, event=change)
        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=injected):
            with self.assertRaisesRegex(self.pub.Refused, "foreign_bytes"):
                self.run_recovery()
        self.refused_unchanged("foreign_bytes")
        self.assertEqual(client.read_bytes(), b"foreign-mid-transition")
        self.unchanged_protected()

    def consume(self, handoff, mutate=None, existing=False):
        raw = self.active.members[self.pub.CLIENT]
        self.assertEqual(recovery.sha(raw), self.pub.PINS[self.version]["source"])
        names = {"_execute_worker_self_update", "_manifest_identity_hash"}
        namespace = original_functions(raw, names, {
            "datetime": datetime, "timezone": timezone, "Path": Path, "os": os,
            "uuid": uuid, "json": json, "hashlib": hashlib, "zipfile": zipfile,
            "VERSION": f"1.1.23.{self.version}", "now_iso": lambda: datetime.now(timezone.utc).isoformat(),
            "normalize_worker_version": lambda v: str(v).lstrip("Vv"),
            "file_hash": lambda p: recovery.sha(Path(p).read_bytes()), "atomic_write_json": json_write}, True)
        worker = type("FrozenUpdater", (), {name: namespace[name] for name in names})()
        worker.work_dir = self.home / ("updater-" + uuid.uuid4().hex)
        worker.evidence_dir = worker.work_dir / "evidence"
        worker.evidence_dir.mkdir(parents=True)
        worker.node_id, worker._runtime_instance_id = "local-01", self.instance
        worker._runtime_source_hash = self.pub.PINS[self.version]["source"]
        worker._manifest_url = lambda: "fixture://manifest"
        worker._fetch_worker_manifest = lambda *a, **k: json.loads((self.packages / self.pub.MANIFEST).read_bytes())
        worker._local_package_identity = lambda **k: {}
        worker._download_url_to_file = lambda url, dest, **k: dest.write_bytes((self.packages / self.pub.ARCHIVE).read_bytes())
        worker._safe_write_json = json_write
        worker.upload_evidence = lambda *a: {"status": "stored", "file_id": "ISOLATED_ONLY"}
        worker._ensure_persistent_supervisor_contract = lambda **k: {"status": "installed"}
        if existing:
            release = worker.work_dir / "worker_releases" / f"V1.1.23.{self.version-1}"
            release.mkdir(parents=True)
            for name, content in self.old.members.items():
                (release / name).write_bytes(content)
        params = {key: handoff["target_identity"][key] for key in
                  ("package_hash", "source_hash", "manifest_identity_hash")}
        if mutate:
            params[mutate] = "0" * 64
        result = worker._execute_worker_self_update("ISOLATED-reverse-update", params)
        return result, worker.work_dir

    def test_actual_source_updater_stages_reverse_with_new_or_existing_old_release(self):
        handoff = self.run_recovery()
        for existing in (False, True):
            result, work = self.consume(handoff, existing=existing)
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["details"]["update_state"], "STAGED_WAITING_RESULT_ACK")
            pending = json.loads((work / "pending_worker_release.json").read_bytes())
            self.assertEqual(pending["task_id"], "ISOLATED-reverse-update")
            self.assertEqual(pending["previous_runtime_instance_id"], self.instance)
            for key in ("package_hash", "source_hash", "manifest_identity_hash"):
                self.assertEqual(pending[key], handoff["target_identity"][key])
            for name, raw in self.old.members.items():
                self.assertEqual((Path(pending["release_dir"]) / name).read_bytes(), raw)
            self.assertEqual({p.name for p in Path(pending["release_dir"]).iterdir()},
                             set(self.old.members) | {"worker_release_manifest.json"})
        self.unchanged_protected()

    def test_actual_updater_rejects_wrong_task_package_source_or_manifest_pin(self):
        handoff = self.run_recovery()
        for key in ("package_hash", "source_hash", "manifest_identity_hash"):
            result, work = self.consume(handoff, mutate=key)
            self.assertEqual(result["details"]["update_state"], "STAGE_FAILED")
            self.assertFalse(result["restart_after_result"])
            self.assertFalse((work / "pending_worker_release.json").exists())

    def test_official_monitor_body_plans_exact_reverse_task_in_memory_only(self):
        handoff = self.run_recovery()
        raw = MONITOR.read_bytes()
        self.assertEqual(recovery.sha(raw), MONITOR_SHA)
        planned = []
        def ingestion(tasks, **kwargs):
            planned.extend(tasks)
            return {"manifest": {"ingested": [{"task_id": t["task_id"]} for t in tasks]}}
        namespace = {"datetime": datetime, "timezone": timezone, "hashlib": hashlib,
            "json": json, "re": __import__("re"), "Path": Path,
            "MANIFEST": str(self.packages / self.pub.MANIFEST),
            "NODE_STATE": str(self.root / "14_ledgers/latest_node_state.json"),
            "TASKS_14": str(self.tasks), "UPGRADE_INTERVENTION_STATE": str(self.root / "14_ledgers/worker_upgrade_intervention_state.json"),
            "UPDATE_MANIFEST_URL": "fixture://manifest", "PACKAGE_DOWNLOAD_URL": "fixture://archive",
            "ACTIVE_TASK_STATUSES": {"pending", "claimed", "running", "pending_activation"},
            "MAX_DAILY_SELF_UPDATE_RETRIES": 4,
            "active_worker_nodes": lambda root: ["local-01"], "ingest_tasks": ingestion,
            "append_jsonl": lambda *a: self.fail("unexpected lifecycle write")}
        names = {node.name for node in ast.parse(raw).body if isinstance(node, ast.FunctionDef)}
        original_functions(raw, names, namespace)
        with redirect_stdout(io.StringIO()):
            namespace["main"]()
        self.assertEqual(len(planned), 1)
        task = planned[0]
        result = recovery.verify_task(task, handoff, task["task_id"])
        self.assertEqual(result["status"], "TASK_IDENTITY_MATCH_ONLY")
        self.assertIn(f"-v1123{self.version-1}-", task["task_id"])
        for key, value in (("task_id", "foreign"), ("task_type", "economic"), ("target_node", "other")):
            with self.assertRaises(recovery.Refused):
                recovery.verify_task({**task, key: value}, handoff, task["task_id"])
        for key in ("target_version", "package_hash", "source_hash", "manifest_identity_hash", "package_sha256"):
            with self.assertRaises(recovery.Refused):
                recovery.verify_task({**task, "params": {**task["params"], key: "foreign"}}, handoff, task["task_id"])
        handoff_path, task_path = self.home / "handoff.json", self.home / "official-task-fixture.json"
        json_write(handoff_path, handoff)
        json_write(task_path, task)
        args = ["--action", "verify-task", "--handoff", str(handoff_path),
                "--task-record", str(task_path), "--expected-task-id", task["task_id"],
                "--expected-handoff-sha256"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(recovery.main(args + [recovery.sha(handoff_path.read_bytes())]), 0)
            self.assertEqual(recovery.main(args + ["0" * 64]), 1)
        self.unchanged_protected()


class Reverse115Tests(ReverseCases, unittest.TestCase):
    version = 115


def input_hashes():
    paths = [GATE, MONITOR, LEGACY_RECOVERY / "post_activation_rollback.py",
             LEGACY_RECOVERY / "test_recovery.py", LEGACY_RECOVERY / "RECOVERY_MANIFEST.json"]
    for version, (relative, _) in recovery.PUBLISHERS.items():
        pub_path = C / relative
        paths.append(pub_path)
        for release in (version - 1, version):
            folder = pub_path.parent / f"worker-v{release}"
            paths.extend(folder / ("local-worker-client_windows_v1" + suffix) for suffix in
                         (f"_v{release}.zip", f"_v{release}_manifest.json"))
        paths.append(pub_path.parent / f"worker-v{version}" / "CAS_RECEIPT.json")
        paths.append(pub_path.parent / "build-receipt.json")
    return {str(p.relative_to(D)): recovery.sha(p.read_bytes()) for p in paths}


def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
        raise AssertionError("isolated suite forbids network/subprocess")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0])).resolve()
        mode, flags = args[1:3]
        writes = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if writes and not path.is_relative_to(HERE):
            raise AssertionError("isolated suite forbids writes outside recovery")
        if "keys" in path.parts or path.name in {"google_token.json", "worker_config.json"}:
            raise AssertionError("isolated suite forbids secret inputs")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.addaudithook(audit)
    before = input_hashes()
    output = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    unchanged = before == input_hashes()
    funcs = lambda path: {n.name: ast.dump(n) for n in ast.parse(path.read_bytes()).body
                          if isinstance(n, ast.FunctionDef)}
    reused = funcs(LEGACY_RECOVERY / "post_activation_rollback.py") == funcs(HERE / "post_activation_rollback.py")
    passed = result.wasSuccessful() and unchanged and reused
    text = output.getvalue()
    print(text, end="")
    with (HERE / "TEST_OUTPUT.txt").open("x", encoding="utf-8") as stream:
        stream.write(text)
    report = {"status": "ISOLATED_PASS" if passed else "FAIL", "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors),
              "input_hashes_unchanged": unchanged, "input_sha256": before,
              "proof": "frozen 115 publisher and unchanged pinned gate; unmodified 115 updater and existing monitor functions via AST",
              "reverse_pair": [115, 114], "source_member_counts": [24, 24],
              "removed_current_members": [], "restored_changed_members": sorted(CHANGED),
              "old_wrapper_unchanged": unchanged, "wrapper_function_bodies_reused_unchanged": reused,
              "transport_supervisor_ingestion": "ISOLATED_STUBS",
              "production_rollback": "NOT_RUN", "real_tasks_created": 0,
              "windows_recovery": "NOT_RUN", "formal_acceptance": False,
              "capacity_accessed_by_suite": False,
              "audit_guard": "no network/subprocess, no open-for-write outside recovery, no key paths",
              "files": {name: recovery.sha((HERE / name).read_bytes()) for name in
                        ("post_activation_rollback.py", "test_recovery.py", "TEST_OUTPUT.txt")}}
    with (HERE / "VERIFICATION.json").open("xb") as stream:
        stream.write(recovery.canonical(report))
    raise SystemExit(0 if passed else 1)
