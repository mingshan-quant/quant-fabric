#!/usr/bin/env python3
"""Local real-filesystem transaction tests, never Hub qualification."""
import ast
from contextlib import ExitStack
import copy
import errno
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch
import uuid

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_delta as X

D = X.primitives(X.DEFAULT_PRIMITIVES)
B = X.HERE.parent.parent


class DeltaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix=".delta-fixture-", dir=X.HERE)
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name)
        if sys.platform == "darwin":
            # macOS attaches non-removable provenance even to newly created scratch
            # files. Model Linux's absence of ONLY that attribute, not arbitrary xattrs.
            def fixture_metadata(path):
                path = Path(path)
                self.assertTrue(self.scratch in path.parents or path.parent.parent.name.startswith(".delta-test-txn-"))
                names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, check=True).stdout.splitlines()
                D.require(set(names) <= {b"com.apple.provenance"}, "extended_metadata_requires_separate_review")
            metadata = patch.object(D, "no_extended_metadata", fixture_metadata)
            metadata.start()
            self.addCleanup(metadata.stop)
        self.root = self.scratch / "root"
        for directory in ("10_scripts", "14_ledgers", "09_configs", "03_evidence", "11_packages"):
            (self.root / directory).mkdir(parents=True)
        (self.root / D.LOCK).write_bytes(b"original-lock-fixture")
        for name, digest in X.BEFORE.items():
            source = (B / "continuation-20260927-r71/hub-governance/10_scripts" / name if name == X.GOV
                      else B / "research/candidate" / name)
            (self.root / "10_scripts" / name).write_bytes(D.read(source, digest)[0])
        for name, digest in X.PROTECTED.items():
            (self.root / "10_scripts" / name).write_bytes(D.read(B / "research/candidate" / name, digest)[0])
        for directory in ("14_ledgers", "09_configs", "03_evidence", "11_packages"):
            (self.root / directory / "business-sentinel.json").write_bytes(b'{"fixture_only":true,"do_not_rewind":2}\n')
        self.sentinels = {p: D.read(p)[1] for p in self.root.glob("*/business-sentinel.json")}
        self.protected = {n: D.read(self.root / "10_scripts" / n)[1] for n in X.PROTECTED}
        self.lock_before = D.read(self.root / D.LOCK)[1]
        self.before = self.state()
        self.qual = self.scratch / "qualification.json"
        self.qual.write_bytes(b'{"LOCAL_TEST_FIXTURE_ONLY":true,"not_Hub_qualification":true}\n')
        self.log = self.scratch / "qualification.log"
        self.log.write_bytes(b"LOCAL TEST FIXTURE ONLY\n")
        child = subprocess.Popen([sys.executable, "-B", "-c", "pass"])
        child.wait(timeout=10)
        self.exited = child.pid
        self.evidence = {}
        for key in D.EVIDENCE:
            path = self.scratch / (key + ".log")
            path.write_bytes(("LOCAL TEST FIXTURE ONLY: " + key + "\n").encode())
            self.evidence[key] = {"path": str(path), "sha256": D.read(path)[1]["sha256"]}
        self.args = types.SimpleNamespace(root=str(self.root), operation="deploy", primitives=str(X.DEFAULT_PRIMITIVES),
            candidate_dir=str(X.HERE / "candidate/10_scripts"), maintenance_id="LOCAL_TEST_ONLY",
            quiescence_proof=str(self.scratch / "proof.json"), proof_sha256=None,
            qualification=str(self.qual), qualification_sha256=D.read(self.qual)[1]["sha256"],
            qualification_logs=[(str(self.log), D.read(self.log)[1]["sha256"])])
        self.new_transaction()

    def new_transaction(self):
        self.txn = X.HERE / (".delta-test-txn-" + uuid.uuid4().hex)
        self.addCleanup(lambda path=self.txn: shutil.rmtree(path) if path.exists() else None)
        self.args.transaction_dir = str(self.txn)

    def state(self):
        return {n: D.read(self.root / "10_scripts" / n)[1] if X.present(self.root / "10_scripts" / n) else None
                for n in X.AFTER | X.PROTECTED}

    def proof(self, operation="deploy", **overrides):
        self.args.operation = operation
        info = (self.root / D.LOCK).stat()
        now = time.time_ns()
        value = dict(schema_version=X.RECEIPT, root=str(self.root), transaction_dir=str(self.txn), operation=operation,
            maintenance_id=self.args.maintenance_id, lock={"path": str(self.root / D.LOCK), "dev": info.st_dev, "ino": info.st_ino},
            source_paths={n: str(self.root / "10_scripts" / n) for n in X.AFTER | X.PROTECTED},
            source_hashes={n: row["sha256"] if row else None for n, row in self.state().items()},
            qualification_refs=X.qualification_refs(D, self.args), observed_at_ns=now, valid_until_ns=now + 120_000_000_000,
            consumer_scope=["LOCAL FIXTURE consumer only"], entrypoints_paused=True, cached_consumers_drained=True,
            pause_release="EXPLICIT_MAIN_ONLY_INCLUDING_FAILURE", inflight=[], exited_pids=[self.exited], evidence=self.evidence)
        value.update(overrides)
        Path(self.args.quiescence_proof).write_bytes(D.encoded(value))
        self.args.proof_sha256 = D.sha(D.encoded(value))

    def run_delta(self, operation="deploy"):
        self.proof(operation)
        return X.run(self.args, D)

    def unchanged_business(self):
        for path, meta in self.sentinels.items():
            self.assertEqual(D.read(path)[1], meta)
        for name, meta in self.protected.items():
            self.assertEqual(D.read(self.root / "10_scripts" / name)[1], meta)
        self.assertEqual(D.read(self.root / D.LOCK)[1], self.lock_before)

    def fault_after(self, operation, index):
        real_switch, real_move = D.switch, X.move_new
        calls = []
        def wrapped(real):
            def invoke(*args):
                real(*args)
                calls.append(True)
                if len(calls) == index:
                    raise RuntimeError("INJECTED_AFTER_ATOMIC_MOVE")
            return invoke
        self.proof(operation)
        with patch.object(D, "switch", wrapped(real_switch)), patch.object(X, "move_new", wrapped(real_move)):
            with self.assertRaisesRegex(RuntimeError, "INJECTED_AFTER_ATOMIC_MOVE"):
                X.run(self.args, D)

    def test_01_install_replay_restore_replay_metadata_and_business_state(self):
        self.assertEqual(self.run_delta()["status"], "CODE_INSTALLED_NOT_QUALIFIED_NOT_REGISTERED")
        installed = self.state()
        self.assertEqual({n: installed[n]["sha256"] for n in X.AFTER}, X.AFTER)
        self.run_delta()
        self.assertEqual(self.state(), installed)
        self.assertEqual(self.run_delta("rollback")["status"], "CODE_ROLLED_BACK_ONLY")
        restored = self.state()
        self.run_delta("rollback")
        self.assertEqual(self.state(), restored)
        for name in X.BEFORE:
            for key in ("sha256", "mode", "uid", "gid", "mtime_ns", "size"):
                self.assertEqual(restored[name][key], self.before[name][key])
        self.assertIsNone(restored[X.NEW])
        self.assertEqual(D.read(self.txn / "quarantine" / X.NEW)[1], installed[X.NEW])
        for original in (self.qual, self.log):
            raw = D.read(original)[0]
            self.assertEqual(D.read(self.txn / "evidence" / (D.sha(raw) + ".raw"))[0], raw)
        self.assertTrue(list(self.txn.glob("attempt-*.log")))
        self.unchanged_business()

    def test_02_wrong_baseline_blocks_before_preparation(self):
        (self.root / "10_scripts" / X.SUPPLY).write_bytes(b"not material 522b")
        before = self.state()
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.run_delta()
        self.assertEqual(self.state(), before)
        self.assertFalse(self.txn.exists())

    def test_03_existing_allocation_even_same_bytes_is_not_adopted(self):
        raw = D.read(X.HERE / "candidate/10_scripts" / X.NEW)[0]
        (self.root / "10_scripts" / X.NEW).write_bytes(raw)
        before = self.state()
        with self.assertRaisesRegex(ValueError, "initially_absent"):
            self.run_delta()
        self.assertEqual(self.state(), before)
        self.assertFalse(self.txn.exists())

    def test_04_atomic_noreplace_preserves_foreign_destination(self):
        source, target = self.scratch / "source", self.scratch / "target"
        source.write_bytes(b"ours")
        target.write_bytes(b"foreign")
        with self.assertRaises(FileExistsError):
            X.rename_exclusive(source, target)
        self.assertEqual(source.read_bytes(), b"ours")
        self.assertEqual(target.read_bytes(), b"foreign")

    def test_05_every_partial_install_resumes(self):
        for index in (1, 2, 3):
            with self.subTest(index=index):
                self.fault_after("deploy", index)
                self.run_delta()
                self.assertEqual({n: self.state()[n]["sha256"] for n in X.AFTER}, X.AFTER)
                self.run_delta("rollback")
                self.unchanged_business()
                self.new_transaction()

    def test_06_every_partial_install_can_rollback(self):
        for index in (1, 2, 3):
            with self.subTest(index=index):
                self.fault_after("deploy", index)
                self.run_delta("rollback")
                self.assertIsNone(self.state()[X.NEW])
                self.assertEqual({n: self.state()[n]["sha256"] for n in X.BEFORE}, X.BEFORE)
                self.unchanged_business()
                self.new_transaction()

    def test_07_every_partial_rollback_resumes(self):
        for index in (1, 2, 3):
            with self.subTest(index=index):
                self.run_delta()
                self.fault_after("rollback", index)
                self.run_delta("rollback")
                self.assertIsNone(self.state()[X.NEW])
                self.assertEqual({n: self.state()[n]["sha256"] for n in X.BEFORE}, X.BEFORE)
                self.unchanged_business()
                self.new_transaction()

    def test_08_foreign_new_content_blocks_all_rollback_writes(self):
        self.run_delta()
        (self.root / "10_scripts" / X.NEW).write_bytes(b"foreign content")
        before = self.state()
        with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
            self.run_delta("rollback")
        self.assertEqual(self.state(), before)
        self.assertFalse((self.txn / "rollback-intent.json").exists())

    def test_09_same_bytes_foreign_new_inode_is_preserved(self):
        self.run_delta()
        target = self.root / "10_scripts" / X.NEW
        other = self.scratch / "foreign.py"
        other.write_bytes(target.read_bytes())
        os.replace(other, target)
        before = self.state()
        with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
            self.run_delta("rollback")
        self.assertEqual(self.state(), before)

    def test_10_deleted_installed_new_module_is_not_initial_absence(self):
        self.run_delta()
        (self.root / "10_scripts" / X.NEW).unlink()
        before = self.state()
        with self.assertRaises(FileNotFoundError):
            self.run_delta("rollback")
        self.assertEqual(self.state(), before)

    def test_11_protected_material_change_blocks_rollback(self):
        self.run_delta()
        (self.root / "10_scripts" / next(iter(X.PROTECTED))).write_bytes(b"foreign material")
        before = self.state()
        with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
            self.run_delta("rollback")
        self.assertEqual(self.state(), before)

    def test_12_original_lock_missing_or_busy_not_created_or_replaced(self):
        self.proof()
        with D.held_lock(self.root):
            with self.assertRaises(BlockingIOError):
                X.run(self.args, D)
        (self.root / D.LOCK).unlink()
        with self.assertRaises(FileNotFoundError):
            X.run(self.args, D)
        self.assertFalse((self.root / D.LOCK).exists())
        self.assertEqual(self.state(), self.before)

    def test_13_stale_unsafe_or_live_pid_receipts_block_without_code_writes(self):
        for values in ({"observed_at_ns": 1, "valid_until_ns": 2}, {"inflight": ["fixture-pending"]},
                       {"entrypoints_paused": False}, {"exited_pids": [os.getpid()]}, {"exited_pids": []}):
            with self.subTest(values=values):
                self.proof(**values)
                with self.assertRaises(ValueError):
                    X.run(self.args, D)
                self.assertEqual(self.state(), self.before)
                self.assertFalse(self.txn.exists())

    def test_14_all_preimages_and_absence_intent_durable_before_first_install(self):
        real = X.move_new
        def checked(*args):
            plan = D.decode(D.read(self.txn / "deploy-intent.json")[0])
            self.assertIsNone(plan["files"][X.NEW]["before"])
            self.assertTrue(plan["absence_preimage"]["absent"])
            for name, digest in X.BEFORE.items():
                D.read(self.txn / "preimage" / name, digest)
            for name in X.AFTER:
                D.matches(self.txn / "stage" / name, plan["files"][name]["after"])
            for digest in plan["qualification_hashes"].values():
                D.read(self.txn / "evidence" / (digest + ".raw"), digest)
            return real(*args)
        with patch.object(X, "move_new", checked):
            self.run_delta()

    def test_15_backup_or_pending_stage_tamper_blocks_before_next_switch(self):
        self.fault_after("deploy", 1)
        (self.txn / "stage" / X.SUPPLY).write_bytes(b"foreign")
        before = self.state()
        with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
            self.run_delta()
        self.assertEqual(self.state(), before)
        (self.txn / "preimage" / X.GOV).write_bytes(b"foreign")
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.run_delta("rollback")
        self.assertEqual(self.state(), before)

    def test_16_new_target_symlink_and_hardlink_are_rejected(self):
        self.run_delta()
        target = self.root / "10_scripts" / X.NEW
        original = self.scratch / "original.py"
        target.rename(original)
        target.symlink_to(original)
        with self.assertRaisesRegex(ValueError, "nonphysical_path"):
            self.run_delta("rollback")
        self.assertTrue(target.is_symlink())
        target.unlink()
        os.link(original, target)
        with self.assertRaisesRegex(ValueError, "single_link"):
            self.run_delta("rollback")
        self.assertEqual(target.stat().st_nlink, 2)

    def test_17_native_rename_interruption_before_fsync_recovers(self):
        real = X.rename_exclusive
        def crash(*args):
            real(*args)
            raise RuntimeError("AFTER_NATIVE_RENAME_BEFORE_FSYNC")
        with patch.object(X, "rename_exclusive", crash):
            with self.assertRaisesRegex(RuntimeError, "BEFORE_FSYNC"):
                self.run_delta()
        self.run_delta()
        self.run_delta("rollback")
        self.unchanged_business()

    def test_18_old_proof_cannot_replay_mixed_state_or_rollback(self):
        self.run_delta()
        before = self.state()
        with self.assertRaisesRegex(ValueError, "drain_readback_binding"):
            X.run(self.args, D)
        self.args.operation = "rollback"
        with self.assertRaisesRegex(ValueError, "drain_readback_binding"):
            X.run(self.args, D)
        self.assertEqual(self.state(), before)

    def test_19_completed_rollback_cannot_redeploy_old_transaction(self):
        self.run_delta()
        self.run_delta("rollback")
        before = self.state()
        with self.assertRaisesRegex(ValueError, "rollback_started"):
            self.run_delta()
        self.assertEqual(self.state(), before)

    def test_20_frozen_candidate_and_D74_pins_are_mandatory(self):
        candidate = self.scratch / "candidate"
        candidate.mkdir()
        for name in X.AFTER:
            (candidate / name).write_bytes(D.read(X.HERE / "candidate/10_scripts" / name)[0])
        (candidate / X.NEW).write_bytes(b"unreviewed")
        self.args.candidate_dir = str(candidate)
        with self.assertRaisesRegex(ValueError, "hash_mismatch"):
            self.run_delta()
        fake = self.scratch / "unreviewed-primitives.py"
        fake.write_bytes(b"raise RuntimeError('MUST NOT EXECUTE')\n")
        with self.assertRaisesRegex(ValueError, "primitives_hash_mismatch"):
            X.primitives(fake)
        self.assertEqual(self.state(), self.before)

    def test_21_real_cli_requirements_and_fail_closed_receipt(self):
        command = [sys.executable, "-B", str(X.HERE / "deploy_delta.py")]
        result = subprocess.run(command + ["--requirements"], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["after"], X.AFTER)
        self.proof(observed_at_ns=1, valid_until_ns=2)
        flags = ["deploy"]
        for key in ("root", "transaction_dir", "maintenance_id", "quiescence_proof", "proof_sha256",
                    "primitives", "candidate_dir", "qualification", "qualification_sha256"):
            flags.extend(["--" + key.replace("_", "-"), str(getattr(self.args, key))])
        for path, digest in self.args.qualification_logs:
            flags.extend(["--qualification-log", path, digest])
        result = subprocess.run(command + flags, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"], "stale_drain_proof")
        self.assertTrue(json.loads(result.stdout)["keep_entrypoint_fence"])
        self.assertEqual(self.state(), self.before)
        self.assertFalse(self.txn.exists())

    def test_22_selective_D74_provenance_and_no_material_orchestration(self):
        self.assertEqual(X.DEFAULT_PRIMITIVES, X.HERE.parent / "material-deployment/deploy_material.py")
        source = D.read(Path(X.__file__).resolve())[0]
        attributes = {node.attr for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Attribute)
                      and isinstance(node.value, ast.Name) and node.value.id == "D"}
        self.assertEqual(attributes, set(X.PRIMITIVE_FUNCTIONS) | {"EVIDENCE", "secrets"})
        legacy = B / "continuation-20260928-r71-r3/material-deployment/deploy_material.py"
        with self.assertRaisesRegex(ValueError, "D74_primitives_hash_mismatch"):
            X.primitives(legacy)
        with ExitStack() as stack:
            for name in ("deploy", "prepare", "SiteGate", "classify", "read_plan", "locations", "cli", "parser", "requirements"):
                stack.enter_context(patch.object(D, name, side_effect=AssertionError("material orchestration invoked: " + name)))
            stack.enter_context(patch.object(D.os, "link", side_effect=AssertionError("F2 hardlink publication invoked")))
            self.run_delta()
            self.run_delta("rollback")

    def test_23_transaction_must_be_direct_child_beside_script(self):
        self.assertEqual(X.locations(D, self.args), self.txn)
        for bad in (str(self.scratch / "nested-txn"), ".relative-txn", str(self.root / "10_scripts/txn")):
            with self.subTest(path=bad):
                self.args.transaction_dir = bad
                with self.assertRaisesRegex(ValueError, "beside_deploy_delta"):
                    X.locations(D, self.args)
        self.assertEqual(self.state(), self.before)
        self.assertFalse(self.txn.exists())

    def test_24_F2_intent_rename_interruption_is_single_link_and_recoverable(self):
        real = D.os.rename
        def crash(source, target, *args, **kwargs):
            real(source, target, *args, **kwargs)
            if Path(target).name == "deploy-intent.json":
                raise RuntimeError("AFTER_INTENT_RENAME_BEFORE_FSYNC")
        with patch.object(D.os, "rename", crash):
            with self.assertRaisesRegex(RuntimeError, "AFTER_INTENT_RENAME"):
                self.run_delta()
        self.assertEqual(self.state(), self.before)
        intent = self.txn / "deploy-intent.json"
        self.assertEqual(intent.stat().st_nlink, 1)
        D.read(intent)
        real_sync = D.fsync_dir
        def blocked(path):
            if Path(path) in (self.txn, self.txn.parent):
                raise OSError(errno.EIO, "INJECTED_INTENT_DIRECTORY_EIO")
            return real_sync(path)
        with patch.object(D, "fsync_dir", blocked):
            with self.assertRaisesRegex(OSError, "INTENT_DIRECTORY_EIO"):
                self.run_delta()
        self.assertEqual(self.state(), self.before)
        self.run_delta()
        self.run_delta("rollback")
        self.unchanged_business()

    def test_25_F2_unpublished_intent_retains_temp_without_source_changes(self):
        real = D.os.rename
        def crash(source, target, *args, **kwargs):
            if Path(target).name == "deploy-intent.json":
                self.assertEqual(Path(source).stat().st_nlink, 1)
                raise RuntimeError("BEFORE_INTENT_RENAME")
            return real(source, target, *args, **kwargs)
        with patch.object(D.os, "rename", crash):
            with self.assertRaisesRegex(RuntimeError, "BEFORE_INTENT_RENAME"):
                self.run_delta()
        self.assertEqual(self.state(), self.before)
        self.assertFalse((self.txn / "deploy-intent.json").exists())
        self.assertEqual(len(list(self.txn.glob(".deploy-intent.json.*"))), 1)
        with self.assertRaisesRegex(ValueError, "incomplete_prepare"):
            self.run_delta()
        self.assertEqual(self.state(), self.before)

    def test_26_F1_persistent_final_barriers_fail_closed_even_with_marker(self):
        for operation in ("deploy", "rollback"):
            if operation == "rollback":
                self.run_delta()
            self.fault_after(operation, 3)
            owned = self.state()
            complete = self.txn / (operation + "-complete.json")
            self.assertFalse(complete.exists())
            directories = [self.root / "10_scripts", self.txn / "stage", self.txn / "quarantine"]
            if operation == "rollback":
                recovery = D.decode(D.read(self.txn / "rollback-intent.json")[0])
                directories.append(self.txn / recovery["stage_dir"])
            real_sync = D.fsync_dir
            for has_marker in (False, True):
                if has_marker:
                    self.run_delta(operation)
                    self.assertTrue(complete.exists())
                for directory in directories:
                    for repeat in range(2):
                        with self.subTest(operation=operation, marker=has_marker, directory=directory.name, repeat=repeat):
                            def fail(path):
                                if Path(path) == directory:
                                    raise OSError(errno.EIO, "INJECTED_FINAL_BARRIER_EIO")
                                return real_sync(path)
                            with patch.object(D, "fsync_dir", fail):
                                with self.assertRaisesRegex(OSError, "FINAL_BARRIER_EIO"):
                                    self.run_delta(operation)
                            self.assertEqual(self.state(), owned)
                            self.assertEqual(complete.exists(), has_marker)
            self.run_delta(operation)
            self.unchanged_business()
            if operation == "deploy":
                self.run_delta("rollback")
                self.new_transaction()

    def test_27_F2_rollback_and_completion_publication_interruptions(self):
        self.run_delta()
        real = D.os.rename
        for marker in ("rollback-intent.json", "rollback-complete.json"):
            with self.subTest(marker=marker):
                def crash(source, target, *args, **kwargs):
                    real(source, target, *args, **kwargs)
                    if Path(target).name == marker:
                        raise RuntimeError("AFTER_ROLLBACK_PUBLICATION")
                with patch.object(D.os, "rename", crash):
                    with self.assertRaisesRegex(RuntimeError, "AFTER_ROLLBACK_PUBLICATION"):
                        self.run_delta("rollback")
                self.assertEqual((self.txn / marker).stat().st_nlink, 1)
                D.read(self.txn / marker)
        self.run_delta("rollback")
        self.assertIsNone(self.state()[X.NEW])
        self.unchanged_business()


def main():
    provenance = {
        "D73_excluded": (B / "continuation-20260928-r71-r3/material-deployment/deploy_material.py", "7f8bba726ddbfb9ca53953eeffc4aba8ba1edfa51b23f41c171a6ce3b3e7e724"),
        "D74_selected": (X.DEFAULT_PRIMITIVES, X.PRIMITIVES_SHA),
    }
    dependency_before = {k: D.read(path, digest)[1] for k, (path, digest) in provenance.items()}
    frozen_before = {n: D.read(X.HERE / "candidate/10_scripts" / n, h)[1] for n, h in X.AFTER.items()}
    original_material_profile = copy.deepcopy((D.BASE, D.SOURCE, D.DEPS, D.SCHEMA))
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DeltaTests))
    text = output.getvalue()
    print(text, end="")
    frozen_after = {n: D.read(X.HERE / "candidate/10_scripts" / n, h)[1] for n, h in X.AFTER.items()}
    unchanged = frozen_before == frozen_after and original_material_profile == (D.BASE, D.SOURCE, D.DEPS, D.SCHEMA)
    unchanged = unchanged and dependency_before == {k: D.read(path, digest)[1] for k, (path, digest) in provenance.items()}
    report = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        success=result.wasSuccessful() and unchanged, platform=sys.platform,
        real_flock_fsync_rename_hash_inode_metadata=True, native_no_replace_tested=sys.platform,
        linux_Hub_execution=False, main_receipts_and_qualification="LOCAL_FIXTURES_ONLY",
        filesystem_data_operations_mocked=False, fault_injection="exceptions around real renames; targeted directory fsync EIO",
        darwin_fixture_metadata_only="ignore OS-imposed com.apple.provenance; reject any other xattr" if sys.platform == "darwin" else "none",
        frozen_candidate_and_original_D74_profile_unchanged=unchanged, frozen_candidate_sha256=X.AFTER,
        D73_and_D74_files_unchanged=unchanged, primitive_functions=X.PRIMITIVE_FUNCTIONS,
        deploy_delta_sha256=D.read(Path(X.__file__))[1]["sha256"],
        test_source_sha256=D.read(Path(__file__).resolve())[1]["sha256"], primitives_sha256=X.PRIMITIVES_SHA,
        production_operations=0, model_calls=0, external_messages=0)
    for suffix in ("json", "log"):
        previous = X.HERE / ("deploy-delta-test-results." + suffix)
        if previous.exists():
            raw = D.read(previous)[0]
            archive = X.HERE / "deploy-delta-test-runs"
            archive.mkdir(exist_ok=True)
            retained = archive / (D.sha(raw) + "." + suffix)
            if not retained.exists():
                retained.write_bytes(raw)
    (X.HERE / "deploy-delta-test-results.log").write_text(text)
    (X.HERE / "deploy-delta-test-results.json").write_bytes(D.encoded(report))
    artifacts = ["deploy_delta.py", "test_deploy_delta.py", "DEPLOY-DELTA.md",
                 "deploy-delta-test-results.json", "deploy-delta-test-results.log"]
    artifacts += ["candidate/10_scripts/" + n for n in X.AFTER]
    manifest = dict(schema_version="governance_deploy_delta_delivery_v1",
        status="LOCAL_TESTED_NOT_HUB_QUALIFIED" if report["success"] else "LOCAL_TEST_FAILED",
        artifacts={name: D.read(X.HERE / name)[1]["sha256"] for name in artifacts},
        dependency={"path_relative_to_governance": "../material-deployment/deploy_material.py",
                    "sha256": X.PRIMITIVES_SHA, "direct_functions": X.PRIMITIVE_FUNCTIONS,
                    "indirect_helpers": ["identity"], "data_exports": ["EVIDENCE", "secrets.token_hex"],
                    "material_deploy_rollback_orchestration_invoked": False},
        excluded_legacy={"path_relative_to_governance": "../../continuation-20260928-r71-r3/material-deployment/deploy_material.py",
                         "sha256": provenance["D73_excluded"][1], "accepted_as_dependency": False},
        before=X.BEFORE | {X.NEW: None}, after=X.AFTER, protected_material_files=X.PROTECTED,
        transaction_directory="absolute direct child of deploy_delta.py physical parent; same filesystem; initially absent",
        tests_passed=report["success"], production_operations=0, model_calls=0, external_messages=0)
    (X.HERE / "deploy-delta-manifest.json").write_bytes(D.encoded(manifest))
    print(json.dumps(report, sort_keys=True))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
