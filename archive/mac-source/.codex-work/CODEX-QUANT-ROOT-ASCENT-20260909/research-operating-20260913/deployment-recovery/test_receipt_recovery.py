"""Real temporary-filesystem injection; never imports remote context or deploys Hub."""
import errno
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import deploy_hub_delta as D

HERE = Path(__file__).resolve().parent
ORIGINAL_TEST = HERE / "preimage/test_deploy_hub_delta.py"
spec = importlib.util.spec_from_file_location("original_deployment_tests", ORIGINAL_TEST)
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)
assert original.D is D and Path(D.__file__).resolve() == HERE / "deploy_hub_delta.py"
PROOF = []


class ReceiptRecoveryTests(unittest.TestCase):
    def setUp(self):
        original.DeploymentTests.setUp(self)
        self.current = self.root / "10_scripts/current.py"
        self.old = b"def evaluate(x):\n    return x + 1\n"
        self.new = b"def evaluate(x):\n    return x + 2\n"
        self.current.write_bytes(self.old)
        (self.stage / "current.py").write_bytes(self.new)
        self.plan["files"][1].update(before_sha256=D.sha(self.old), after_sha256=D.sha(self.new))
        self.current.chmod(0o640)

    def behavior(self):
        result = subprocess.run([sys.executable, "-B", "-c",
            "import runpy,sys; print(runpy.run_path(sys.argv[1])['evaluate'](7))",
            str(self.current)], text=True, capture_output=True, check=True)
        return result.stdout.strip()

    def inject(self, kind, mode="apply", foreign_target=False):
        if mode == "restore-before-first-new-seal":
            D.apply(self.root, self.stage, self.plan, "apply")
        start = {self.root / row["target"]:
                 (self.root / row["target"]).read_bytes() if (self.root / row["target"]).exists() else None
                 for row in self.plan["files"]}
        expected = dict(start) if mode == "dry-run" else {
            self.root / row["target"]: ((self.stage / row["source"]).read_bytes() if mode == "apply"
                else (self.stage / "preimage" / row["target"]).read_bytes() if row["before_sha256"] else None)
            for row in self.plan["files"]}
        receipt = self.stage / (self.plan["batch"] + "-" + mode + "-receipt.json")
        actual_open, actual_fsync, actual_link = Path.open, D.os.fsync, D.os.link
        events = []
        foreign = b"def evaluate(x):\n    return x + 100\n"
        test = self

        def observe(phase):
            for path, raw in expected.items():
                test.assertEqual(path.read_bytes() if path.exists() else None, raw)
            test.assertFalse(receipt.exists())
            events.append({"phase": phase, "all_target_bytes_at_receipt_boundary": True,
                           "behavior": test.behavior(), "receipt_absent": True})

        class ReceiptHandle:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *args):
                result = self.handle.__exit__(*args)
                if kind == "close" and args[0] is None:
                    raise OSError(errno.EIO, "injected receipt close")
                return result

            def fileno(self):
                return self.handle.fileno()

            def write(self, raw):
                if kind in {"write", "short-write"}:
                    observe(kind)
                    self.handle.write(raw[:17])
                    self.handle.flush()
                    events[-1]["partial_bytes_on_private_temp"] = 17
                    if kind == "write":
                        raise OSError(errno.ENOSPC, "injected receipt write")
                    return 17
                return self.handle.write(raw)

            def flush(self):
                self.handle.flush()
                if kind == "flush":
                    observe(kind)
                    raise OSError(errno.EIO, "injected receipt flush")

        def open_file(path, mode="r", *args, **kwargs):
            if path.parent == self.stage and path.name.startswith(".scoped-receipt-") and mode == "xb":
                test.assertEqual(mode, "xb")
                observe("exclusive-open")
                if kind == "open":
                    raise PermissionError(errno.EACCES, "injected receipt open")
                return ReceiptHandle(actual_open(path, mode, *args, **kwargs))
            return actual_open(path, mode, *args, **kwargs)

        def fsync(fd):
            inode = os.fstat(fd)
            owned = [p for p in self.stage.glob(".scoped-receipt-*")
                     if (p.stat().st_dev, p.stat().st_ino) == (inode.st_dev, inode.st_ino)]
            if owned and kind == "fsync":
                observe(kind)
                events[-1]["complete_json_flushed"] = json.loads(owned[0].read_bytes())["mode"] == mode
                if foreign_target:
                    self.current.write_bytes(foreign)
                raise OSError(errno.EIO, "injected receipt fsync")
            return actual_fsync(fd)

        def link(source, target, *args, **kwargs):
            if Path(target) == receipt and kind == "publish-race":
                observe(kind)
                with actual_open(receipt, "xb") as handle:
                    handle.write(b"foreign complete receipt")
            return actual_link(source, target, *args, **kwargs)

        failure_type = RuntimeError if foreign_target else OSError
        with patch.object(Path, "open", open_file), patch.object(D.os, "fsync", fsync), \
                patch.object(D.os, "link", link), self.assertRaises(failure_type) as raised:
            D.apply(self.root, self.stage, self.plan, mode)
        for path, raw in start.items():
            self.assertEqual(path.read_bytes() if path.exists() else None,
                             foreign if foreign_target and path == self.current else raw)
        self.assertEqual(self.current.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.behavior(), "107" if foreign_target else
                         "9" if mode == "restore-before-first-new-seal" else "8")
        self.assertEqual(list(self.stage.glob(".scoped-receipt-*")), [])
        if kind == "publish-race":
            self.assertEqual(receipt.read_bytes(), b"foreign complete receipt")
        else:
            self.assertFalse(receipt.exists())
        if foreign_target:
            self.assertIn("rollback incomplete", str(raised.exception))
            self.assertIsInstance(raised.exception.__cause__, OSError)
        if mode == "dry-run":
            self.assertFalse((self.stage / "preimage").exists())
        elif mode == "apply":
            self.assertEqual((self.stage / "preimage/10_scripts/current.py").read_bytes(), self.old)
        PROOF.append({"case": self.id(), "mode": mode, "injection": kind, "events": events,
                      "error": repr(raised.exception), "cause": repr(raised.exception.__cause__),
                      "restored_behavior": self.behavior(), "owned_partial_receipt_absent": True,
                      "foreign_target_preserved": foreign_target, "raw_old_sha256": D.sha(self.old),
                      "raw_new_sha256": D.sha(self.new), "temporary_root": str(self.root)})

    def test_receipt_exclusive_open_failure_after_all_changes(self):
        self.inject("open")

    def test_receipt_partial_write_failure_after_all_changes(self):
        self.inject("write")

    def test_receipt_flush_failure_after_all_changes(self):
        self.inject("flush")

    def test_receipt_fsync_failure_after_all_changes(self):
        self.inject("fsync")

    def test_short_write_is_failure_and_restores_behavior(self):
        self.inject("short-write")

    def test_close_failure_is_not_success(self):
        self.inject("close")

    def test_exclusive_publish_preserves_foreign_receipt(self):
        self.inject("publish-race")

    def test_rollback_conflict_preserves_foreign_target_and_restores_other(self):
        self.inject("fsync", foreign_target=True)

    def test_dry_run_receipt_failure_does_not_mutate_targets(self):
        self.inject("fsync", mode="dry-run")

    def test_failed_restore_receipt_restores_prior_deployed_behavior(self):
        self.inject("fsync", mode="restore-before-first-new-seal")

    def publication_cleanup_failure(self, foreign=False):
        receipt = self.stage / "synthetic-apply-receipt.json"
        original_remove = D.remove_owned
        fired = []
        def cleanup(path, identity, expected=None):
            if path.name.startswith(".scoped-receipt-") and receipt.exists() and not fired:
                self.assertEqual(self.current.read_bytes(), self.new)
                self.assertEqual(self.behavior(), "9")
                self.assertEqual(json.loads(receipt.read_bytes())["mode"], "apply")
                fired.append(True)
                if foreign:
                    receipt.unlink()
                    receipt.write_bytes(b"foreign replacement")
                raise OSError(errno.EIO, "injected post-publication cleanup")
            return original_remove(path, identity, expected)
        with patch.object(D, "remove_owned", cleanup), self.assertRaises(RuntimeError if foreign else OSError) as raised:
            D.apply(self.root, self.stage, self.plan, "apply")
        self.assertTrue(fired)
        self.assertEqual(self.current.read_bytes(), self.old)
        self.assertEqual(self.behavior(), "8")
        self.assertFalse((self.root / "10_scripts/helper.py").exists())
        self.assertEqual(list(self.stage.glob(".scoped-receipt-*")), [])
        if foreign:
            self.assertEqual(receipt.read_bytes(), b"foreign replacement")
            self.assertIn("receipt cleanup incomplete", str(raised.exception))
        else:
            self.assertFalse(receipt.exists())
        PROOF.append({"case": self.id(), "failure_after_complete_publication": True,
                      "foreign_receipt_preserved": foreign, "restored_behavior": "8",
                      "error": repr(raised.exception)})

    def test_post_publication_cleanup_failure_removes_only_own_receipt(self):
        self.publication_cleanup_failure()

    def test_post_publication_foreign_replacement_is_preserved(self):
        self.publication_cleanup_failure(foreign=True)

    def test_successful_receipt_compatible_and_dry_run_stable(self):
        result = D.apply(self.root, self.stage, self.plan, "dry-run")
        self.assertEqual(self.current.read_bytes(), self.old)
        self.assertEqual(self.behavior(), "8")
        self.assertFalse((self.stage / "preimage").exists())
        expected_keys = {"at", "mode", "files", "root_pointer_sha256", "plan_sha256",
                         "independent_acceptance", "task_dispatched", "report_generated", "notification_sent"}
        self.assertEqual(set(result), expected_keys)
        for mode in ("apply", "restore-before-first-new-seal"):
            result = D.apply(self.root, self.stage, self.plan, mode)
            raw = (self.stage / ("synthetic-" + mode + "-receipt.json")).read_bytes()
            self.assertEqual(raw, json.dumps(result, ensure_ascii=False, indent=2).encode())
            self.assertEqual(json.loads(raw), result)
            self.assertEqual(set(result), expected_keys)
            self.assertEqual(self.behavior(), "9" if mode == "apply" else "8")
            self.assertEqual(list(self.stage.glob(".scoped-receipt-*")), [])
        PROOF.append({"case": self.id(), "old_behavior": "8", "deployed_behavior": "9",
                      "restored_behavior": "8", "receipt_schema_and_serialization_unchanged": True})
