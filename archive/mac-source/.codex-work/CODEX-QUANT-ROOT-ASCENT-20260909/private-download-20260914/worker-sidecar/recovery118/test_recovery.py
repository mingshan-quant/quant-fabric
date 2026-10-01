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
C = HERE.parents[1]
D = C.parent
OLD = D / "live-preflight-20260913/publication117/worker-v117"
GATE = C / "source/10_scripts/worker_dispatch_gate.py"
API = C / "hub/candidate/06_services/cloud-hub-api/main.py"
API_SHA = "33952aa0463871b77777109a8055c32a35f264c60113b5743dc038848665cf10"
MONITOR = D / "integrated-20260912/monitor-fix/manifest_version_check.py"
MONITOR_SHA = "8c0ab2fa4c14e3c0387bc73cfd202e072df1e937a1dac8a3c215164baf4328c3"
CHANGED = {"local_worker_client.py", "qf_paired_worker.py", "qf_research_artifact_transport.py"}
ADDED = set()
LEGACY_RECOVERY = D / "live-preflight-20260913/worker/post-activation-recovery117"
BEHAVIOR_PROOF = []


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
        base = OLD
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
        self.assertEqual(set(self.active.members) - set(self.old.members), ADDED)
        self.assertEqual((len(self.old.members), len(self.active.members)), (26, 26))
        self.assertEqual({name for name in self.old.members
                          if self.active.members[name] != self.old.members[name]}, CHANGED)
        for name in CHANGED:
            self.assertEqual((self.packages / self.pub.NAME / name).read_bytes(), self.active.members[name])
        result = self.run_recovery()
        self.assertEqual(result["publisher_receipt"]["status"], "ROLLED_BACK_117_VERIFIED")
        self.assertEqual({p.name for p in (self.packages / self.pub.NAME).iterdir()}, set(self.old.members))
        for name, raw in self.old.members.items():
            self.assertEqual((self.packages / self.pub.NAME / name).read_bytes(), raw)
        self.assertEqual((self.state / "target118.zip").read_bytes(), self.active.archive)
        self.assertEqual((self.state / "target118_manifest.json").read_bytes(), self.active.manifest)
        self.unchanged_protected()

    def test_interrupted_shared_member_restore_resumes_without_new_preimage(self):
        operate = self.pub.operate
        restored = self.pub.NAME + "/local_worker_client.py"
        original_transaction = (self.state / "transaction.json").read_bytes()
        original_preimage = snapshot(self.state / "preimage117")

        def fail(relative):
            if relative == restored:
                raise RuntimeError("isolated-after-shared-member-restore")

        def injected(*args, **kwargs):
            return operate(*args, **kwargs, event=fail)

        with patch.object(recovery, "publisher", return_value=self.pub), patch.object(self.pub, "operate", side_effect=injected):
            with self.assertRaisesRegex(RuntimeError, "isolated-after-shared-member-restore"):
                self.run_recovery()
        self.assertEqual((self.packages / restored).read_bytes(), self.old.members["local_worker_client.py"])
        self.assertEqual((self.packages / self.pub.NAME / "qf_paired_worker.py").read_bytes(),
                         self.active.members["qf_paired_worker.py"])
        self.assertEqual({p.name for p in (self.packages / self.pub.NAME).iterdir()}, set(self.active.members))
        self.assertEqual((self.packages / self.pub.MANIFEST).read_bytes(), self.active.manifest)
        self.run_recovery()
        self.pub.current_release(self.packages, 117)
        self.assertEqual((self.state / "transaction.json").read_bytes(), original_transaction)
        self.assertEqual(snapshot(self.state / "preimage117"), original_preimage)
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
        names = {"_execute_worker_self_update", "_manifest_identity_hash",
                 "_activate_staged_release_and_handoff", "_perform_update_handoff_if_ready"}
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
        self.fixture_worker = worker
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

    def activation_fixture(self):
        handoff = self.run_recovery()
        result, work = self.consume(handoff)
        self.assertEqual(result["details"]["update_state"], "STAGED_WAITING_RESULT_ACK")
        worker = self.fixture_worker
        active118 = work / "worker_releases/V1.1.23.118"
        active118.mkdir()
        for name, raw in self.active.members.items():
            (active118 / name).write_bytes(raw)
        previous = {"release_dir": str(active118), "worker_version": "1.1.23.118",
                    "source_hash": self.pub.PINS[118]["source"], "status": "ACTIVE"}
        json_write(work / "active_worker_release.json", previous)
        worker._startup_owner = "task_scheduler_worker_host"
        worker._active_task_state_path = work / "active_task_state.json"
        json_write(worker._active_task_state_path, {"phase": "WAITING_HANDOFF",
                   "task_id": "ISOLATED-reverse-update"})
        worker.config = {"current_task": "ISOLATED-reverse-update"}
        worker._current_claim_context = {"fixture": "old-claim"}
        worker._running = True
        worker._task_outbox_pending = lambda task_id: False
        def state_write(task, phase, **kwargs):
            json_write(worker._active_task_state_path,
                       {"task_id": task["task_id"], "phase": phase, **kwargs})
        worker._write_active_task_state = state_write
        worker._write_runtime_identity = lambda status: json_write(work / "identity_status.json", {"status": status})
        return handoff, worker, work, previous

    def test_actual_handoff_waits_for_result_evidence_and_preserves_previous_118(self):
        handoff, worker, work, previous = self.activation_fixture()
        before = snapshot(work)
        worker._task_outbox_pending = lambda task_id: True
        self.assertEqual(worker._perform_update_handoff_if_ready(),
                         {"ok": False, "reason": "result_or_evidence_outbox_pending"})
        self.assertEqual(snapshot(work), before)
        self.assertTrue(worker._running)
        worker._task_outbox_pending = lambda task_id: False
        result = worker._perform_update_handoff_if_ready()
        self.assertTrue(result["ok"])
        self.assertEqual(result["restart_owner"], "task_scheduler_worker_host")
        active = json.loads((work / "active_worker_release.json").read_bytes())
        self.assertEqual(active["worker_version"], "1.1.23.117")
        self.assertEqual(active["previous_release"], previous)
        self.assertEqual(active["status"], "ACTIVATING")
        self.assertFalse(worker._running)
        self.assertEqual(worker.config["current_task"], "")
        self.assertEqual(worker._current_claim_context, {})
        self.assertEqual(json.loads(worker._active_task_state_path.read_bytes())["phase"], "HANDOFF_LAUNCHED")
        for name, raw in self.active.members.items():
            self.assertEqual((Path(previous["release_dir"]) / name).read_bytes(), raw)
        for name, raw in self.old.members.items():
            self.assertEqual((Path(active["release_dir"]) / name).read_bytes(), raw)
        post = snapshot(work)
        self.assertEqual(worker._perform_update_handoff_if_ready()["reason"], "handoff_not_pending")
        self.assertEqual(snapshot(work), post)
        BEHAVIOR_PROOF.append({"test": self.id(), "native_handoff": result,
                              "previous_release_retained": True,
                              "source_sha256": self.pub.PINS[118]["source"],
                              "target_source_sha256": self.pub.PINS[117]["source"],
                              "supervisor_process_executed": False})

    def test_actual_handoff_refuses_mutated_staged_source_without_pointer_change(self):
        _, worker, work, previous = self.activation_fixture()
        pending = json.loads((work / "pending_worker_release.json").read_bytes())
        (Path(pending["release_dir"]) / self.pub.CLIENT).write_bytes(b"foreign-post-stage-source")
        result = worker._perform_update_handoff_if_ready()
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "staged_release_source_hash_mismatch")
        self.assertEqual(json.loads((work / "active_worker_release.json").read_bytes()), previous)
        self.assertTrue(worker._running)

    def test_restored_117_actual_legacy_behavior_and_idempotent_update(self):
        handoff, worker, work, _ = self.activation_fixture()
        self.assertTrue(worker._perform_update_handoff_if_ready()["ok"])
        active = json.loads((work / "active_worker_release.json").read_bytes())
        restored_raw = (Path(active["release_dir"]) / self.pub.CLIENT).read_bytes()
        self.assertEqual(recovery.sha(restored_raw), self.pub.PINS[117]["source"])
        names = {"_execute_worker_self_update", "_manifest_identity_hash", "supported_task_types", "capabilities"}
        namespace = original_functions(restored_raw, names, {
            "datetime": datetime, "timezone": timezone, "Path": Path, "os": os,
            "uuid": uuid, "json": json, "hashlib": hashlib, "zipfile": zipfile,
            "VERSION": "1.1.23.117", "now_iso": lambda: datetime.now(timezone.utc).isoformat(),
            "normalize_worker_version": lambda v: str(v).lstrip("Vv"),
            "file_hash": lambda p: recovery.sha(Path(p).read_bytes()), "atomic_write_json": json_write}, True)
        legacy = type("Restored117", (), {name: namespace[name] for name in names})()
        legacy.__dict__.update(worker.__dict__)
        legacy._runtime_source_hash = self.pub.PINS[117]["source"]
        legacy._runtime_instance_id = "isolated-restored-117"
        legacy._local_package_identity = lambda **kwargs: {
            "package_hash": handoff["target_identity"]["package_hash"],
            "disk_source_hash": handoff["target_identity"]["source_hash"]}
        legacy._download_url_to_file = lambda *args, **kwargs: self.fail("already satisfied must not fetch archive")
        legacy._verified_release_manifest_runtime_capabilities = lambda: []
        self.assertIn("paired_live_preflight_v1", legacy.capabilities())
        self.assertIn("worker_paired_readiness", legacy.supported_task_types())
        self.assertIn("research_paired_calibration", legacy.supported_task_types())
        self.assertIn("research_paired_result_recovery", legacy.supported_task_types())
        for _ in range(2):
            result = legacy._execute_worker_self_update("ISOLATED-reverse-replay", handoff["target_identity"])
            self.assertEqual(result["details"]["update_state"], "ACTIVE_VERIFIED")
            self.assertTrue(result["details"]["update_already_satisfied"])
            self.assertFalse(result["restart_after_result"])
        BEHAVIOR_PROOF.append({"test": self.id(), "restored_117_legacy_tasks": True,
                              "native_already_satisfied_replay_count": 2,
                              "archive_downloads_on_replay": 0,
                              "source_sha256": recovery.sha(restored_raw),
                              "loaded_functions": sorted(names),
                              "local_identity_provider": "ISOLATED_VALID_IDENTITY_STUB"})

    def test_both_releases_have_identical_native_update_and_supervisor_implementation(self):
        names = {"_execute_worker_self_update", "_manifest_identity_hash",
                 "_activate_staged_release_and_handoff", "_perform_update_handoff_if_ready"}
        def bodies(raw):
            return {n.name: ast.dump(n) for cls in ast.parse(raw).body if isinstance(cls, ast.ClassDef)
                    for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names}
        self.assertEqual(set(bodies(self.active.members[self.pub.CLIENT])), names)
        self.assertEqual(bodies(self.active.members[self.pub.CLIENT]), bodies(self.old.members[self.pub.CLIENT]))
        self.assertEqual(self.active.members["WorkerHost.ps1"], self.old.members["WorkerHost.ps1"])
        for release in (self.active, self.old):
            capability = original_functions(release.members[self.pub.CLIENT], {"capabilities"},
                {"VERSION": f"1.1.23.{release.version}",
                 "normalize_worker_version": lambda v: str(v).lstrip("Vv")}, True)["capabilities"]
            probe = type("CapabilityProbe", (), {
                "capabilities": capability,
                "_verified_release_manifest_runtime_capabilities": lambda self: []})()
            self.assertIn("paired_live_preflight_v1", probe.capabilities())
        BEHAVIOR_PROOF.append({"test": self.id(), "unchanged_methods": sorted(names),
                              "worker_host_sha256": recovery.sha(self.old.members["WorkerHost.ps1"]),
                              "claim": "source/AST equality, not Windows supervisor execution"})

    def test_current_api_native_lower_target_planning_dedup_and_task_contract(self):
        handoff = self.run_recovery()
        raw = API.read_bytes()
        self.assertEqual(recovery.sha(raw), API_SHA)
        states, generation = {}, []
        observed = {"version": "1.1.23.118", "package_hash": self.pub.PINS[118]["archive"]}
        def append(ledger, task):
            self.assertEqual(ledger, "ISOLATED_TASK_LEDGER")
            states[task["task_id"]] = task
        namespace = {
            "uuid": uuid, "now_iso": lambda: datetime.now(timezone.utc).isoformat(),
            "normalize_worker_version": lambda v: str(v).removeprefix("V"),
            "ensure_failure_pattern_worker_self_update_cascade": lambda: None,
            "current_worker_manifest": lambda: json.loads(self.old.manifest),
            "current_worker_manifest_identity_hash": lambda: handoff["target_identity"]["manifest_identity_hash"],
            "worker_at_target_package": lambda node, version, digest: (
                observed == {"version": version, "package_hash": digest}, "fixture_identity_comparison"),
            "persisted_worker_upgrade_intervention": lambda *args: None,
            "self_update_admin_intervention": lambda *args: None,
            "worker_admin_recovery_proved": lambda *args: (True, "fixture_only"),
            "latest_task_states": lambda: states,
            "self_update_task_target": lambda task: (task["params"]["target_worker_version"], task["params"]["package_hash"]),
            "worker_update_retry_delay": lambda *args: None,
            "worker_supports_self_update": lambda node: True,
            "next_task_id": lambda *args: "ISOLATED-native-118-to-117",
            "append_jsonl": append, "TASKS_LEDGER": "ISOLATED_TASK_LEDGER",
            "append_task_generation": generation.append,
            "WORKER_PUBLIC_BASE_URL": "https://isolated.invalid:18080"}
        original_functions(raw, {"ensure_worker_upgrade_task"}, namespace)
        create = namespace["ensure_worker_upgrade_task"]
        tid = create("local-01", "isolated explicit recovery fixture")
        task = states[tid]
        self.assertEqual(task["params"]["target_worker_version"], "1.1.23.117")
        self.assertEqual(recovery.verify_task(task, handoff, tid)["status"], "TASK_IDENTITY_MATCH_ONLY")
        self.assertEqual(create("local-01", "isolated dedup"), tid)
        self.assertEqual(len(states), 1)
        self.assertEqual(generation[-1]["event"], "task_generation_deduped")
        observed.update(version="1.1.23.117", package_hash=self.pub.PINS[117]["archive"])
        self.assertEqual(create("local-01", "isolated after recovery"), "")
        self.assertEqual(generation[-1]["event"], "task_generation_skipped")
        self.assertEqual(len(states), 1)
        for variant in ("V1.1.23.118", "", None, "VV1.1.23.117", 117):
            with self.assertRaisesRegex(recovery.Refused, "task_version_CAS"):
                recovery.verify_task({**task, "params": {**task["params"], "target_version": variant}}, handoff, tid)
        BEHAVIOR_PROOF.append({"test": self.id(), "api_source_sha256": API_SHA,
                              "fixture_task": task, "duplicate_plans": 0,
                              "matched_target_skipped": True, "production_tasks_created": 0,
                              "transport_and_canonical_functions": "ISOLATED_STUBS"})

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


class Reverse118Tests(ReverseCases, unittest.TestCase):
    version = 118


def input_hashes():
    paths = [GATE, API, MONITOR, LEGACY_RECOVERY / "post_activation_rollback.py",
             LEGACY_RECOVERY / "test_recovery.py", LEGACY_RECOVERY / "RECOVERY_MANIFEST.json"]
    for version, (relative, _) in recovery.PUBLISHERS.items():
        pub_path = C / relative
        paths.append(pub_path)
        for release in (version - 1, version):
            folder = OLD if release == 117 else pub_path.parent / f"worker-v{release}"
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
    old_functions = funcs(LEGACY_RECOVERY / "post_activation_rollback.py")
    new_functions = funcs(HERE / "post_activation_rollback.py")
    adapted = set()
    reused = {k: v for k, v in old_functions.items() if k not in adapted} == {
        k: v for k, v in new_functions.items() if k not in adapted}
    passed = result.wasSuccessful() and unchanged and reused
    text = output.getvalue()
    print(text, end="")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output_name = "TEST_OUTPUT_" + run_id + ".txt"
    with (HERE / output_name).open("x", encoding="utf-8") as stream:
        stream.write(text)
    report = {"status": "ISOLATED_PASS" if passed else "FAIL", "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors),
              "input_hashes_unchanged": unchanged, "input_sha256": before,
              "proof": "frozen 118 publisher and current pinned gate; unmodified 118 updater/handoff and 117 legacy behavior via AST; historical monitor is an interface fixture, not current scheduler proof",
              "reverse_pair": [118, 117], "source_member_counts": [26, 26],
              "removed_current_members": sorted(ADDED), "restored_changed_members": sorted(CHANGED),
              "old_wrapper_unchanged": unchanged, "wrapper_function_bodies_reused_except_publisher_path_and_task_version_alias": reused,
              "transport_supervisor_ingestion": "ISOLATED_STUBS",
              "native_behavior_proof": BEHAVIOR_PROOF,
              "production_rollback": "NOT_RUN", "real_tasks_created": 0,
              "windows_recovery": "NOT_RUN", "formal_acceptance": False,
              "capacity_accessed_by_suite": False,
              "audit_guard": "no network/subprocess, no open-for-write outside recovery, no key paths",
              "files": {name: recovery.sha((HERE / name).read_bytes()) for name in
                        ("post_activation_rollback.py", "test_recovery.py", output_name)}}
    with (HERE / ("VERIFICATION_" + run_id + ".json")).open("xb") as stream:
        stream.write(recovery.canonical(report))
    raise SystemExit(0 if passed else 1)
