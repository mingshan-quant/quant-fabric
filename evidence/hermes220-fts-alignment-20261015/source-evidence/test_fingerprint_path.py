"""Exact KernelReader AST, deterministic syscall fakes; no actual sysfs/SQL."""
import ast
import copy
import hashlib
import json
import os as constants
from pathlib import Path
import posixpath
import re
import stat
import sys
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
SLOT = "/sys/dev/block/253:3"
TARGET = "../../devices/pci0/virtio1/block/vda/vda3"
RESOLVED = Path("/sys/devices/pci0/virtio1/block/vda/vda3")
MOUNTS = "1 0 253:3 / / rw - ext4 /dev/vda3 rw\n42 1 0:9 / /sys rw - sysfs sysfs rw\n"

class Syscalls:
    path = posixpath
    O_RDONLY = constants.O_RDONLY
    O_DIRECTORY = constants.O_DIRECTORY
    O_NOFOLLOW = constants.O_NOFOLLOW
    O_NONBLOCK = constants.O_NONBLOCK
    def __init__(self):
        self.O_PATH = 1 << 26
        self.mounts = MOUNTS
        self.next_fd = 100
        self.live = {}
        self.opened = []
        self.closed = []
        self.links = {SLOT: TARGET, "/sys/dev/block/253:0": "../../devices/pci0/virtio1/block/vda"}
        self.nodes = {name: SimpleNamespace(st_dev=9, st_ino=ino, st_uid=0,
                         st_mode=stat.S_IFDIR | 0o755, st_mtime_ns=1)
                      for name, ino in (("/", 1), ("/sys", 2), ("/sys/dev", 3), ("/sys/dev/block", 20))}
        for name, ino in ((SLOT, 21), ("/sys/dev/block/253:0", 22)):
            self.nodes[name] = SimpleNamespace(st_dev=9, st_ino=ino, st_uid=0,
                                  st_mode=stat.S_IFLNK | 0o777, st_mtime_ns=1)
        self.mount_ids = {}
        self.after_readlink = None
        self.fd_override = None
    def major(self, value): return 0
    def minor(self, value): return 9
    def open(self, path, flags, dir_fd=None):
        path = str(path)
        if not path.startswith("/"):
            path = posixpath.join(self.live[dir_fd]["path"], path)
        if path in self.links:
            if not flags & self.O_NOFOLLOW or not flags & self.O_PATH:
                raise AssertionError("symlink O_PATH/nofollow protection skipped")
        if not path.startswith("/proc/") and path not in self.nodes:
            raise AssertionError("unapproved fake syscall path:" + path)
        fd = self.next_fd
        self.next_fd += 1
        self.live[fd] = {"path": path, "meta": copy.copy(self.nodes.get(path))}
        self.opened.append((path, flags))
        return fd
    def close(self, fd):
        self.live.pop(fd)
        self.closed.append(fd)
    def read(self, fd, maximum):
        path = self.live[fd]["path"]
        if path == "/proc/self/mountinfo":
            return self.mounts.encode()[:maximum]
        if path.startswith("/proc/self/fdinfo/"):
            target_fd = int(path.rsplit("/", 1)[1])
            source_path = self.live[target_fd]["path"]
            return ("mnt_id:\t" + str(self.mount_ids.get(source_path, 42)) + "\n").encode()[:maximum]
        raise AssertionError("unexpected data read:" + path)
    def fstat(self, fd):
        row = self.live[fd]
        item = copy.copy(row["meta"])
        if row["path"] == SLOT and self.fd_override:
            for key, value in self.fd_override.items(): setattr(item, key, value)
        return item
    def stat(self, path, dir_fd=None, follow_symlinks=False):
        if dir_fd is not None:
            path = posixpath.join(self.live[dir_fd]["path"], str(path))
        return copy.copy(self.nodes[str(path)])
    def readlink(self, path, dir_fd=None):
        path = posixpath.join(self.live[dir_fd]["path"], str(path)) if dir_fd is not None else str(path)
        target = self.links[path]
        if self.after_readlink:
            self.after_readlink()
        return target

def reader_for(fake):
    tree = ast.parse((HERE / "block_device.py").read_bytes())
    nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
    env = dict(os=fake, Path=Path, re=re, stat=stat, hashlib=hashlib)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<exact-reader-AST>", "exec"), env)
    return env["KernelReader"]()

class FingerprintPathTests(unittest.TestCase):
    def setUp(self):
        self.syscalls = Syscalls()
        self.reader = reader_for(self.syscalls)
    def tearDown(self):
        self.assertEqual(self.syscalls.live, {}, "metadata FD leaked")
    def test_stable_exact_composition_accepts_distinct_typed_evidence(self):
        self.assertEqual(self.reader.target("253:3"), RESOLVED)
        self.assertEqual(self.reader.fingerprints["fd:" + SLOT], [9, 21, 42])
        self.assertEqual(self.reader.fingerprints["link:" + SLOT], [9, 21, TARGET])
        self.assertIsInstance(self.reader.fingerprints["fd:" + SLOT][2], int)
        self.assertIsInstance(self.reader.fingerprints["link:" + SLOT][2], str)
        self.reader.finish()
    def test_repeated_target_reads_and_finish_are_stable(self):
        self.reader.target("253:3")
        first = copy.deepcopy(self.reader.fingerprints)
        for _ in range(3): self.assertEqual(self.reader.target("253:3"), RESOLVED)
        self.assertEqual(first, self.reader.fingerprints)
        self.assertEqual(self.reader.finish()["metadata_FD_identities"], first)
    def test_parent_target_composes_independently(self):
        self.reader.target("253:3")
        self.assertEqual(self.reader.target("253:0"), RESOLVED.parent)
        self.reader.target("253:0")
        self.assertIn("fd:/sys/dev/block/253:0", self.reader.fingerprints)
        self.assertIn("link:/sys/dev/block/253:0", self.reader.fingerprints)
    def test_target_change_between_calls_refused(self):
        self.reader.target("253:3")
        self.syscalls.links[SLOT] = "../../devices/pci0/virtio1/block/vdb/vdb3"
        with self.assertRaisesRegex(ValueError, "device_symlink_identity_changed"):
            self.reader.target("253:3")
    def test_inode_change_between_calls_refused_by_FD_evidence(self):
        self.reader.target("253:3")
        self.syscalls.nodes[SLOT].st_ino = 31
        with self.assertRaisesRegex(ValueError, "kernel_metadata_inode_changed"):
            self.reader.target("253:3")
    def test_mntid_change_between_calls_refused(self):
        self.reader.target("253:3")
        self.syscalls.mount_ids[SLOT] = 43
        with self.assertRaisesRegex(ValueError, "opened_FD_wrong_or_missing_mount_id"):
            self.reader.target("253:3")
    def test_same_call_lstat_inode_or_mtime_change_refused(self):
        for key in ("st_ino", "st_mtime_ns"):
            with self.subTest(field=key):
                fake = Syscalls()
                reader = reader_for(fake)
                fake.after_readlink = lambda: setattr(fake.nodes[SLOT], key, 99)
                with self.assertRaisesRegex(ValueError, "kernel_device_symlink_changed"):
                    reader.target("253:3")
                self.assertFalse(fake.live)
    def test_FD_type_uid_device_checks_not_skipped(self):
        for key, value in (("st_uid", 501), ("st_mode", stat.S_IFIFO | 0o600)):
            with self.subTest(field=key):
                fake = Syscalls()
                reader = reader_for(fake)
                fake.fd_override = {key: value}
                with self.assertRaisesRegex(ValueError, "kernel_root_owned_correct_FD_type_required"):
                    reader.target("253:3")
                self.assertFalse(fake.live)
    def test_outside_sysfs_target_refused(self):
        self.syscalls.links[SLOT] = "../../../etc"
        with self.assertRaisesRegex(ValueError, "outside_sysfs_devices"):
            self.reader.target("253:3")
    def test_O_PATH_absence_does_not_fallback(self):
        del self.syscalls.O_PATH
        with self.assertRaisesRegex(ValueError, "O_PATH_required"):
            self.reader.target("253:3")
    def test_shadow_mount_and_topology_change_refused(self):
        fake = Syscalls()
        fake.mounts += "44 42 0:10 / /sys/dev/block ro - tmpfs shadow rw\n"
        reader = reader_for(fake)
        with self.assertRaisesRegex(ValueError, "shadowed_or_non_sysfs"):
            reader.target("253:3")
        self.assertFalse(fake.live)
        self.reader.target("253:3")
        self.syscalls.mounts += "90 1 0:90 / /new rw - tmpfs added rw\n"
        with self.assertRaisesRegex(ValueError, "mount_topology_changed"):
            self.reader.finish()
    def test_directory_inode_change_still_refused(self):
        self.reader.target("253:3")
        self.syscalls.nodes["/sys/dev/block"].st_ino = 41
        with self.assertRaisesRegex(ValueError, "kernel_metadata_inode_changed"):
            self.reader.target("253:3")

if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FingerprintPathTests))
    with (HERE / "AUTHOR_FINGERPRINT_PATH_01.json").open("x") as stream:
        json.dump({"methods": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
                   "actual_KernelReader_target_evidence_AST": True,
                   "directory_small_finish_AST_also_executed": True, "syscalls": "inert deterministic fake",
                   "sqlite_imported": "sqlite3" in sys.modules, "SQL_executed": False,
                   "actual_sysfs_or_block_device_opened": False, "actual_Linux": False,
                   "children": 0, "old12_2_15_16_4_native13_rerun": False,
                   "failed": [str(test) for test, trace in result.failures + result.errors]}, stream, indent=2)
        stream.write("\n")
    sys.exit(not result.wasSuccessful())
