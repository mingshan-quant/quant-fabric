#!/usr/bin/env python3
"""Restore only this transaction's three code preimages; never undo business state.

Same flags as deploy_material.py, except no --bundle-root. Reacquires the EXISTING
runtime lock and revalidates main's fresh bounded drain readback on every switch. All five
files must still be owned states before any rollback write. Idempotent after a
complete or interrupted rollback, including a crash between rename and reporting.
There is no '--force', no blanket restore, no registry/ledger/descriptor rollback.
After governance or research ran, code rollback does NOT rewind registrations,
reservations, published v2 materials or results; main must reconcile those separately
and retain the admission fence. A new inode with identical bytes is also foreign.

Reproducible Builder unit tests (scratch files ONLY beside these three scripts):
  python3 -B rollback_material.py --self-test --bundle-root B
This explicitly mocks the site drain receipt and Linux's empty-xattr result, NOT flock,
fsync, rename, hash or inode checks. It is not Linux/Hub deployment validation.
"""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy_material as D


def rollback(args, gate_factory=D.SiteGate):
    txn = D.locations(args)
    D.physical(txn)
    with D.held_lock(args.root) as (lock, check):
        gate = gate_factory(args, lock, check)
        plan = D.read_plan(txn, args.root)
        intent_sha = D.sha(D.read(txn / "deploy-intent.json")[0])
        saved = txn / "rollback-intent.json"
        if saved.exists():
            recovery = D.decode(D.read(saved)[0])
            D.require(recovery["deploy_intent_sha256"] == intent_sha
                      and recovery["schema_version"] == D.SCHEMA
                      and set(recovery["files"]) <= set(D.NAMES), "rollback_binding")
            for name, row in recovery["files"].items():
                D.require(row["before"] == plan["files"][name]["after"]
                          and row["after"]["sha256"] == D.BASE[name], "rollback_image_binding")
        else:
            states = D.classify(args.root, plan)
            proof = gate("prepare-rollback")
            directory = txn / "restore"
            # No intent means no restore rename was authorized. Keep abandoned
            # staging intact and build fresh files from the pinned preimages.
            if directory.exists():
                directory = txn / ("restore-" + D.secrets.token_hex(8))
            directory.mkdir(mode=0o700)
            recovery = dict(schema_version=D.SCHEMA, deploy_intent_sha256=intent_sha,
                            initial_drain=proof, stage_dir=directory.name, files={})
            for name in D.NAMES:
                if states[name] == "before":
                    continue
                row = plan["files"][name]
                raw = D.read(txn / "preimage" / name, D.BASE[name])[0]
                restored = D.write_new(directory / name, raw, row["before"])
                recovery["files"][name] = {"before": row["after"], "after": restored}
            D.classify(args.root, plan)
            D.freeze_json(saved, recovery)
        stage_name = recovery.get("stage_dir", "restore")
        D.require(stage_name == "restore" or (isinstance(stage_name, str) and stage_name.startswith("restore-")
                  and len(stage_name) == 24 and all(c in "0123456789abcdef" for c in stage_name[8:])),
                  "rollback_stage_path")
        stage = D.physical(txn / stage_name)
        D.classify(args.root, plan, recovery)
        # Persist an intent rename interrupted before its directory barrier.
        D.fsync_dir(txn)
        gate("before-rollback")
        for name, row in recovery["files"].items():
            states = D.classify(args.root, plan, recovery)
            if states[name] == "restored":
                continue
            D.require(states[name] == "after", "rollback_state_conflict:" + name)
            gate("before-rollback:" + name)
            D.classify(args.root, plan, recovery)
            D.switch(args.root, txn, name, row["before"], row["after"], stage / name)
        states = D.classify(args.root, plan, recovery)
        D.require(all(states[n] in ("before", "restored") for n in D.NAMES), "rollback_incomplete")
        proof = gate("rolled-back-fence-retained")
        D.classify(args.root, plan, recovery)
        # Required even when every restore rename happened in an earlier process.
        D.fsync_dir(args.root / "10_scripts")
        D.fsync_dir(stage)
        D.freeze_json(txn / "rolled-back.json", {"deploy_intent_sha256": intent_sha,
                      "status": "CODE_ROLLED_BACK_ONLY", "business_state_rewound": False})
        return {"status": "CODE_ROLLED_BACK_ONLY", "source_hashes": D.BASE, "final_drain": proof,
                "keep_entrypoint_fence": True, "business_state_rewound": False, "acceptance": False,
                "next": "Main reconciles v2 descriptors/registrations/custody without erasing charges or evidence; fresh-process baseline probe."}


def self_test(bundle):
    import shutil
    import tempfile
    import types
    import unittest
    from unittest.mock import patch
    import uuid
    workspace = Path(__file__).resolve().parent
    bundle = D.physical(Path(bundle))

    class Gate:
        def __init__(self, args, lock, check):
            self.check = check

        def __call__(self, phase):
            self.check()
            return {"fixture_only": True, "phase": phase}

    class Transactions(unittest.TestCase):
        def setUp(self):
            temporary = tempfile.TemporaryDirectory(prefix=".unit-", dir=workspace)
            self.addCleanup(temporary.cleanup)
            self.root = Path(temporary.name)
            (self.root / "10_scripts").mkdir()
            (self.root / "14_ledgers").mkdir()
            (self.root / D.LOCK).write_bytes(b"original-runtime-lock")
            for name, digest in (D.BASE | D.DEPS).items():
                source = bundle / ("fresh-source" if name in D.BASE else "fresh-dependencies") / "10_scripts" / name
                (self.root / "10_scripts" / name).write_bytes(D.read(source, digest)[0])
            self.txn = workspace / (".unit-txn-" + uuid.uuid4().hex)
            self.addCleanup(lambda: shutil.rmtree(self.txn) if self.txn.exists() else None)
            fixture_xattr = patch.object(D.os, "listxattr", return_value=[], create=True)
            fixture_xattr.start()
            self.addCleanup(fixture_xattr.stop)
            self.args = types.SimpleNamespace(root=str(self.root), bundle_root=str(bundle),
                transaction_dir=str(self.txn), maintenance_id="UNIT_TEST_ONLY", quiescence_check="/MISSING",
                quiescence_sha256="f" * 64)
            self.before = self.state()

        def state(self):
            return {n: D.read(self.root / "10_scripts" / n)[1] for n in D.BASE | D.DEPS}

        def install(self):
            return D.deploy(self.args, Gate)

        def restore(self):
            return rollback(self.args, Gate)

        def crash(self, operation, index=1):
            real, calls = D.switch, []
            def fail(*args):
                real(*args)
                calls.append(True)
                if len(calls) == index:
                    raise RuntimeError("after-rename")
            with patch.object(D, "switch", fail), self.assertRaisesRegex(RuntimeError, "after-rename"):
                operation()

        def test_01_install_restore_idempotence_metadata(self):
            self.install()
            after = self.state()
            self.install()
            self.assertEqual(after, self.state())
            self.restore()
            restored = self.state()
            self.restore()
            self.assertEqual(restored, self.state())
            for name in D.NAMES:
                for key in ("sha256", "mode", "uid", "gid", "mtime_ns"):
                    self.assertEqual(restored[name][key], self.before[name][key])
            for name in D.DEPS:
                self.assertEqual(restored[name], self.before[name])
            self.assertEqual((self.root / D.LOCK).read_bytes(), b"original-runtime-lock")

        def test_02_bad_preimage(self):
            (self.root / "10_scripts" / D.NAMES[1]).write_bytes(b"foreign")
            before = self.state()
            with self.assertRaisesRegex(ValueError, "hash_mismatch"):
                self.install()
            self.assertEqual(before, self.state())
            self.assertFalse(self.txn.exists())

        def test_03_dependency_changed(self):
            (self.root / "10_scripts" / next(iter(D.DEPS))).write_bytes(b"foreign")
            before = self.state()
            with self.assertRaisesRegex(ValueError, "hash_mismatch"):
                self.install()
            self.assertEqual(before, self.state())

        def test_04_missing_lock_is_not_created(self):
            (self.root / D.LOCK).unlink()
            with self.assertRaises(FileNotFoundError):
                self.install()
            self.assertFalse((self.root / D.LOCK).exists())
            self.assertEqual(self.before, self.state())

        def test_05_busy_original_lock(self):
            with D.held_lock(self.root):
                with self.assertRaises(BlockingIOError):
                    self.install()
            self.assertEqual(self.before, self.state())

        def test_06_partial_install_resumes(self):
            self.crash(self.install)
            self.install()
            self.assertEqual({n: m["sha256"] for n, m in self.state().items()}, D.SOURCE | D.DEPS)

        def test_07_partial_install_rolls_back(self):
            self.crash(self.install, 2)
            self.restore()
            self.assertEqual({n: m["sha256"] for n, m in self.state().items()}, D.BASE | D.DEPS)

        def test_08_foreign_content_preserved(self):
            self.crash(self.install)
            (self.root / "10_scripts" / D.NAMES[0]).write_bytes(b"foreign")
            before = self.state()
            with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
                self.restore()
            self.assertEqual(before, self.state())
            self.assertFalse((self.txn / "rollback-intent.json").exists())

        def test_09_same_bytes_foreign_inode_preserved(self):
            self.install()
            path = self.root / "10_scripts" / D.NAMES[1]
            temporary = path.with_suffix(".foreign")
            temporary.write_bytes(path.read_bytes())
            D.os.replace(temporary, path)
            before = self.state()
            with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
                self.restore()
            self.assertEqual(before, self.state())

        def test_10_partial_rollback_resumes(self):
            self.install()
            self.crash(self.restore)
            self.restore()
            self.assertEqual({n: m["sha256"] for n, m in self.state().items()}, D.BASE | D.DEPS)

        def test_11_symlink_rejected(self):
            path = self.root / "10_scripts" / D.NAMES[0]
            other = path.with_suffix(".foreign")
            path.rename(other)
            path.symlink_to(other)
            with self.assertRaisesRegex(ValueError, "nonphysical_path"):
                self.install()
            self.assertTrue(path.is_symlink())

        def test_12_all_preimages_durable_before_switch(self):
            real = D.switch
            def checked(*args):
                D.read_plan(self.txn, self.root)
                for name, digest in (D.BASE | D.DEPS).items():
                    D.read(self.txn / "preimage" / name, digest)
                return real(*args)
            with patch.object(D, "switch", checked):
                self.install()

        def test_13_missing_drain_blocks(self):
            class FailedGate(Gate):
                def __call__(self, phase):
                    raise ValueError("inflight")
            with self.assertRaisesRegex(ValueError, "inflight"):
                D.deploy(self.args, FailedGate)
            self.assertEqual(self.before, self.state())
            self.assertFalse(self.txn.exists())

        def test_14_backup_tamper_blocks(self):
            self.install()
            (self.txn / "preimage" / D.NAMES[0]).write_bytes(b"foreign")
            before = self.state()
            with self.assertRaisesRegex(ValueError, "hash_mismatch"):
                self.restore()
            self.assertEqual(before, self.state())

        def test_15_missing_site_readback_blocks(self):
            with self.assertRaisesRegex(ValueError, "missing_main_drain"):
                D.deploy(self.args)
            self.assertEqual(self.before, self.state())

        def test_16_replaced_original_lock_blocks(self):
            class ReplacedLock(Gate):
                def __init__(inner, args, lock, check):
                    super().__init__(args, lock, check)
                    (self.root / D.LOCK).unlink()
                    (self.root / D.LOCK).write_bytes(b"replacement")
            with self.assertRaisesRegex(ValueError, "original_lock_replaced"):
                D.deploy(self.args, ReplacedLock)
            self.assertEqual(self.before, self.state())

        def test_17_stage_tamper_blocks(self):
            self.crash(self.install)
            (self.txn / "stage" / D.NAMES[1]).write_bytes(b"foreign")
            before = self.state()
            with self.assertRaisesRegex(ValueError, "foreign_or_changed"):
                self.install()
            self.assertEqual(before, self.state())

        def test_18_redeploy_rolled_back_intent_forbidden(self):
            self.install()
            self.restore()
            before = self.state()
            with self.assertRaisesRegex(ValueError, "rollback_started"):
                self.install()
            self.assertEqual(before, self.state())

        def test_19_xattr_gate_fails_closed(self):
            with patch.object(D.os, "listxattr", return_value=["security.test"]):
                with self.assertRaisesRegex(ValueError, "extended_metadata"):
                    self.install()
            self.assertEqual(self.before, self.state())

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Transactions))
    print(D.encoded({"builder_fixture_tests": result.testsRun, "failures": len(result.failures),
          "errors": len(result.errors), "site_drain_and_empty_linux_xattrs_mocked": True,
          "real_flock_rename_fsync": True, "production_or_acceptance": False}).decode(), end="")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        import argparse
        parser = argparse.ArgumentParser(description="Local Builder unit tests only")
        parser.add_argument("--self-test", action="store_true", required=True)
        parser.add_argument("--bundle-root", required=True)
        raise SystemExit(self_test(parser.parse_args().bundle_root))
    D.cli(rollback, rollback=True)
