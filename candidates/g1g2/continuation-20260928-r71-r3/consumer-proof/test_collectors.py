"""F1-F4: real collector code, real fixtures, fault injection at OS boundaries.

This is Builder regression coverage, not independent or native Linux validation.
"""
import contextlib
import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pre_mutation_consumer_proof as g

BASE = Path(__file__).resolve().parent


class CollectorRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="collector-fixture-", dir=BASE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.target = self.root / "cache" / "a"
        self.target.mkdir(parents=True)
        self.data = self.target / "data"
        self.data.write_bytes(b"x" * 4096)
        self.proc = self.root / "proc"
        self.proc.mkdir()
        self.current = self.proc / str(os.getpid())
        self.current.mkdir()
        (self.current / "stat").write_text("%s (fixture with spaces) S 0 0 0 0 0 0\n" % os.getpid())
        (self.current / "fd").mkdir()
        self.live = self.proc / "900000001"
        self.live.mkdir()
        (self.live / "fd").mkdir()
        (self.live / "cmdline").write_bytes(b"unrelated\0")
        (self.live / "exe").symlink_to(Path(sys.executable).resolve())
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(g, "PROC_ROOT", self.proc))
        self.stack.enter_context(patch.object(g, "LSOF_PATH", None))
        self.stack.enter_context(patch.object(g, "EXTRA_SYMLINK_ROOTS", ()))
        # Only control-graph inputs are synthetic. All three collectors run.
        self.surface = {"files": [], "unknowns": [], "generation": "isolated-control-fixture"}
        self.stack.enter_context(patch.object(g, "_control_surface", return_value=self.surface))

    def proof(self, path=None):
        return g.prove_before_mutate(path or self.target, "retire_cache", self.root, "CACHE")

    def blocked(self, result, origin=None):
        self.assertFalse(result["safe"], result)
        if origin:
            self.assertTrue(any(x.get("origin") == origin for x in result["unknowns"]), result)

    def fault(self, cls, method, selected, exception):
        original = getattr(cls, method)
        def wrapped(path, *args, **kwargs):
            if Path(path) == Path(selected):
                raise exception
            return original(path, *args, **kwargs)
        return patch.object(cls, method, wrapped)

    def test_clean_fixture_is_positive_control(self):
        self.assertTrue(self.proof()["safe"])

    def test_F1_real_external_symlink_blocks_proof_and_revalidation(self):
        before = self.proof()
        alias = self.root / "06_services" / "active-cache"
        alias.parent.mkdir()
        alias.symlink_to(self.target, target_is_directory=True)
        hits, unknowns = g._symlink_references(self.target, self.root)
        self.assertEqual(hits, [str(alias)])
        self.assertFalse(unknowns)
        self.blocked(self.proof())
        self.blocked(g.revalidate_before_mutate(before, self.root))

    def test_F1_real_internal_link_is_not_an_external_consumer(self):
        internal = self.root / "06_services" / "candidate"
        internal.mkdir(parents=True)
        (internal / "bytes").write_text("fixture")
        (internal / "link").symlink_to(internal / "bytes")
        self.assertEqual(g._symlink_references(internal, self.root), ([], []))

    def test_F1_parent_alias_does_not_hide_external_entry(self):
        physical = self.root / "physical-services"
        physical.mkdir()
        (self.root / "06_services").symlink_to(physical, target_is_directory=True)
        alias = physical / "active-cache"
        alias.symlink_to(self.target)
        hits, unknowns = g._symlink_references(self.target, self.root)
        self.assertEqual(len(hits), 1)
        self.assertFalse(unknowns)

    def test_F2_cmdline_permission_and_io_errors_become_unknown(self):
        for error in (PermissionError(errno.EACCES, "denied"), OSError(errno.EIO, "I/O")):
            with self.subTest(error=error), self.fault(Path, "read_bytes", self.live / "cmdline", error):
                refs, unknowns = g._process_references(self.target)
                self.assertFalse(refs)
                self.assertTrue(unknowns)
                self.blocked(self.proof(), "proc")

    def test_F2_real_os_cmdline_permission_denial(self):
        path = self.live / "cmdline"
        path.chmod(0)
        try:
            try:
                path.read_bytes()
            except PermissionError:
                self.blocked(self.proof(), "proc")
            else:
                self.skipTest("runner can bypass filesystem permissions")
        finally:
            path.chmod(0o600)

    def test_F2_exe_readlink_denied_is_unknown(self):
        with self.fault(g.os, "readlink", self.live / "exe", PermissionError(errno.EACCES, "denied")):
            self.blocked(self.proof(), "proc")

    def test_F2_fd_directory_denied_blocks_revalidation(self):
        before = self.proof()
        with self.fault(Path, "iterdir", self.live / "fd", PermissionError(errno.EACCES, "denied")):
            refs, unknowns = g._open_references(self.target)
            self.assertFalse(refs)
            self.assertTrue(unknowns)
            self.blocked(self.proof(), "proc_fd")
            self.blocked(g.revalidate_before_mutate(before, self.root))

    def test_F2_real_os_fd_directory_permission_denial(self):
        path = self.live / "fd"
        path.chmod(0)
        try:
            try:
                list(path.iterdir())
            except PermissionError:
                self.blocked(self.proof(), "proc_fd")
            else:
                self.skipTest("runner can bypass filesystem permissions")
        finally:
            path.chmod(0o700)

    def test_F2_individual_fd_readlink_denied_is_unknown(self):
        fd = self.live / "fd" / "3"
        fd.symlink_to(self.data)
        with self.fault(g.os, "readlink", fd, PermissionError(errno.EACCES, "denied")):
            self.blocked(self.proof(), "proc_fd")

    def test_F2_proc_referent_resolution_failure_is_unknown(self):
        fd = self.live / "fd" / "5"
        fd.symlink_to(self.data)
        with self.fault(Path, "resolve", self.data, PermissionError(errno.EACCES, "denied")):
            self.blocked(self.proof(), "proc_fd")

    def test_F2_kernel_marked_deleted_leaf_keeps_target_reference(self):
        fd = self.live / "fd" / "6"
        fd.symlink_to(str(self.target / "already-unlinked") + " (deleted)")
        hits, unknowns = g._open_references(self.target)
        self.assertTrue(hits)
        self.assertFalse(unknowns)
        self.blocked(self.proof())

    def test_F2_unavailable_empty_and_denied_proc_surface_block(self):
        empty = self.root / "empty-proc"
        empty.mkdir()
        for root in (self.root / "missing-proc", empty):
            with self.subTest(root=root), patch.object(g, "PROC_ROOT", root):
                self.blocked(self.proof(), "proc")
                self.assertTrue(g._open_references(self.target)[1])
        with self.fault(Path, "iterdir", self.proc, PermissionError(errno.EACCES, "denied")):
            self.blocked(self.proof(), "proc")

    def test_F2_missing_file_on_still_live_pid_is_not_disappearance(self):
        (self.live / "cmdline").unlink()
        self.blocked(self.proof(), "proc")

    def test_F2_only_confirmed_enoent_disappearance_is_ignored(self):
        gone = self.root / "gone"
        self.assertTrue(g._verified_disappearance(gone, FileNotFoundError(errno.ENOENT, "gone")))
        self.assertFalse(g._verified_disappearance(gone, PermissionError(errno.EACCES, "denied")))
        self.assertFalse(g._verified_disappearance(self.live, FileNotFoundError(errno.ENOENT, "missing leaf")))
        # A directory listing can retain a process that disappeared before read.
        old = self.proc / "900000002"
        original = Path.iterdir
        def listing(path):
            values = list(original(path))
            return iter(values + [old]) if Path(path) == self.proc else iter(values)
        with patch.object(Path, "iterdir", listing):
            self.assertEqual(g._process_references(self.target), ([], []))
            self.assertEqual(g._open_references(self.target), ([], []))

    def test_F2_real_process_exe_and_nested_fd_consumers_are_kept(self):
        (self.live / "exe").unlink()
        (self.live / "exe").symlink_to(self.data)
        self.assertTrue(g._process_references(self.target)[0])
        (self.live / "fd" / "4").symlink_to(self.data)
        self.assertTrue(g._open_references(self.target)[0])
        self.blocked(self.proof())

    def test_F2_lsof_warnings_and_success_do_not_hide_proc_failure(self):
        fake_lsof = self.root / "lsof"
        fake_lsof.write_text("not executed")
        with patch.object(g, "LSOF_PATH", fake_lsof), patch.object(g.subprocess, "run", return_value=
                subprocess.CompletedProcess([], 0, "", "permission warning")):
            self.blocked(self.proof(), "lsof")
        with patch.object(g, "LSOF_PATH", fake_lsof), patch.object(g.subprocess, "run", return_value=
                subprocess.CompletedProcess([], 1, "", "")), self.fault(
                    Path, "iterdir", self.live / "fd", PermissionError(errno.EACCES, "denied")):
            self.blocked(self.proof(), "proc_fd")

    def test_F3_root_and_nested_scandir_denial_never_produce_empty_snapshot(self):
        nested = self.target / "nested"
        nested.mkdir()
        (nested / "keep").write_text("unreadable fixture")
        for directory in (self.target, nested):
            with self.subTest(directory=directory), self.fault(g.os, "scandir", directory,
                    PermissionError(errno.EACCES, "denied", str(directory))):
                with self.assertRaises(g.ProofError):
                    g.snapshot(self.target)
                first = self.proof()
                self.blocked(first, "target_snapshot")
                self.blocked(g.revalidate_before_mutate(first, self.root))

    def test_F3_symlink_tree_scandir_failure_is_unknown(self):
        directory = self.root / "06_services"
        directory.mkdir()
        with self.fault(g.os, "scandir", directory, PermissionError(errno.EACCES, "denied")):
            refs, unknowns = g._symlink_references(self.target, self.root)
            self.assertFalse(refs)
            self.assertTrue(unknowns)
            self.blocked(self.proof())

    def test_F3_real_os_unreadable_subtree_is_unknown(self):
        nested = self.target / "denied"
        nested.mkdir()
        (nested / "keep").write_text("retained")
        nested.chmod(0)
        try:
            try:
                list(nested.iterdir())
            except PermissionError:
                self.blocked(self.proof(), "target_snapshot")
            else:
                self.skipTest("runner can bypass filesystem permissions")
        finally:
            nested.chmod(0o700)

    def required_surface(self, target):
        required = self.root / "required.json"
        if not required.exists():
            required.write_text("required bytes")
        surface = dict(self.surface, read_required=[str(required)], semantic_binding={"allowed_mutations": [
            {"target": str(target), "operation": "retire_cache", "classification": "CACHE"}]})
        return required, surface

    def test_F4_hardlink_distinct_inode_and_identity_failure(self):
        required, surface = self.required_surface(self.data)
        with patch.object(g, "_control_surface", return_value=surface):
            self.assertTrue(self.proof(self.data)["safe"])
            before = self.proof(self.data)
            with self.fault(Path, "samefile", required, PermissionError(errno.EACCES, "denied")):
                self.blocked(self.proof(self.data), "read_required_identity")
                self.blocked(g.revalidate_before_mutate(before, self.root))
        self.data.unlink()
        os.link(required, self.data)
        with patch.object(g, "_control_surface", return_value=surface):
            result = self.proof(self.data)
            self.blocked(result)
            self.assertEqual(result["consumers"]["read_required"], [str(required)])

    def test_F4_required_or_target_stat_failure_is_unknown(self):
        required, surface = self.required_surface(self.data)
        with patch.object(g, "_control_surface", return_value=surface):
            for path, origin in ((required, "read_required_identity"), (self.data, "read_required_target_identity")):
                with self.subTest(path=path), self.fault(Path, "stat", path, PermissionError(errno.EACCES, "denied")):
                    self.blocked(self.proof(self.data), origin)

    def test_identity_fields_and_hardlink_allocation_are_estimates_only(self):
        os.link(self.data, self.target / "second-name")
        before = g.snapshot(self.target)
        entry = g.snapshot(self.data)
        actual = self.data.stat()
        self.assertEqual(entry["nlink"], actual.st_nlink)
        self.assertEqual(entry["allocated_blocks"], actual.st_blocks)
        self.assertEqual(entry["ctime_ns"], actual.st_ctime_ns)
        self.assertEqual(before["bytes"], 8192)
        self.assertEqual(before["unique_file_allocated_bytes_estimate"], actual.st_blocks * 512)
        self.assertIn("NOT_ACTUAL_RELEASE", before["allocation_scope"])
        os.link(self.data, self.root / "retained-name")
        after = g.snapshot(self.target)
        self.assertNotEqual(before["tree_sha256"], after["tree_sha256"])
        self.assertEqual(after["unique_file_allocated_bytes_estimate"], before["unique_file_allocated_bytes_estimate"])

    def test_external_hardlink_change_invalidates_mutation_identity(self):
        before = self.proof()
        self.assertTrue(before["safe"])
        os.link(self.data, self.root / "outside-retained-link")
        checked = g.revalidate_before_mutate(before, self.root)
        self.blocked(checked)
        self.assertFalse(checked["target_unchanged"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
