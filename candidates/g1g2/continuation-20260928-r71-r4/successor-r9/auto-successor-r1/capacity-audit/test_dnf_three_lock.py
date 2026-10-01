#!/usr/bin/env python3
"""Exercise the entire retained DNF method; cache operations never delete files."""
import ast
from contextlib import contextmanager
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import signal
import sys
import textwrap
import time
from types import SimpleNamespace
import unittest
import uuid

HERE = Path(__file__).resolve().parent
BINDING = json.loads((HERE / "dnf-source-binding.json").read_text())
SOURCE_PATH = Path(BINDING["retained_source_path"])
SOURCE_BYTES = SOURCE_PATH.read_bytes()
SOURCE = json.loads(SOURCE_BYTES)
ORIGINAL_RAW = SOURCE["native_source"]["run"]
ORIGINAL = textwrap.dedent(ORIGINAL_RAW)
CANDIDATE = (HERE / BINDING["candidate_file"]).read_text()
LOCK_NAMES = ("metadata", "download", "rpmdb")
FOREIGN_CASES = []
RUN = HERE / "dnf-lock-fixtures" / ("run-" + uuid.uuid4().hex)


def audit_boundary(event, args):
    if event == "open":
        mode, flags = args[1], args[2]
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if writing and (isinstance(args[0], int) or
                        HERE not in Path(args[0]).resolve().parents):
            raise PermissionError("test write outside owned directory")
    if event == "os.mkdir" and HERE not in Path(args[0]).resolve().parents:
        raise PermissionError("test directory outside owned directory")
    if event in {"os.remove", "os.rmdir", "os.rename", "os.symlink", "os.link",
                 "os.system"} or event.startswith(("socket.", "subprocess.")):
        raise PermissionError("no deletion, rename, external command or network")


sys.addaudithook(audit_boundary)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class LockError(Exception):
    def __init__(self, pid=4242):
        self.pid = pid
        super().__init__("fixture lock contention")


class FixtureLock:
    def __init__(self, scenario, name):
        self.scenario = scenario
        self.name = name
        self.fd = None

    def __enter__(self):
        s = self.scenario
        s.trace.append(("enter", self.name))
        s.raise_pending("enter:" + self.name)
        if s.directory is not None:
            self.fd = os.open(s.directory / (self.name + ".lock"),
                              os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(self.fd)
                self.fd = None
                raise LockError(s.foreign_pid) from None
        s.held.add(self.name)
        return self

    def __exit__(self, *exc):
        s = self.scenario
        s.trace.append(("exit", self.name))
        s.held.remove(self.name)
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


class Scenario:
    def __init__(self, *, errors=None, exit_on_lock=True, types=("dbcache",),
                 directory=None, foreign_pid=None, files=None):
        self.errors = {k: list(v) for k, v in (errors or {}).items()}
        self.trace, self.calls, self.sleeps = [], [], []
        self.held = set()
        self.directory = directory
        self.foreign_pid = foreign_pid
        self.files = ["fixture.solv", "fixture.solvx", "repodata/repomd.xml"] if files is None else files
        self.expired = set()
        self.command = SimpleNamespace(
            base=SimpleNamespace(
                conf=SimpleNamespace(cachedir="FIXTURE_CACHE", persistdir="FIXTURE_PERSIST",
                                     exit_on_lock=exit_on_lock),
                _repo_persistor=SimpleNamespace(expired_to_add=self.expired)),
            opts=SimpleNamespace(type=list(types)))
        locks = {
            "build_" + name + "_lock":
            (lambda directory, exclusive, name=name: self.make_lock(name, directory, exclusive))
            for name in LOCK_NAMES
        }
        self.namespace = {
            "dnf": SimpleNamespace(
                lock=SimpleNamespace(**locks),
                exceptions=SimpleNamespace(LockError=LockError),
                repo=SimpleNamespace(CACHE_FILES={"dbcache": "^.+(solv|solvx)$"})),
            "_CACHE_TYPES": {"dbcache": ["dbcache"], "expire-cache": ["expire-cache"]},
            "_tree": self.tree, "_filter": self.filter, "_clean": self.clean,
            "_cached_repos": self.cached_repos,
            "logger": SimpleNamespace(debug=lambda *a: None, info=lambda *a: None),
            "_": lambda value: value,
            "P_": lambda singular, plural, count: singular if count == 1 else plural,
            "time": SimpleNamespace(sleep=self.sleep),
        }

    def make_lock(self, name, directory, exclusive):
        assert exclusive is True
        assert directory == ("FIXTURE_PERSIST" if name == "rpmdb" else "FIXTURE_CACHE")
        return FixtureLock(self, name)

    def raise_pending(self, key):
        errors = self.errors.get(key)
        if errors:
            raise errors.pop(0)

    def record(self, stage):
        self.calls.append((stage, tuple(sorted(self.held))))
        self.raise_pending(stage)

    def tree(self, directory):
        self.record("tree")
        return list(self.files)

    def filter(self, files, patterns):
        self.record("filter")
        return (f for f in files for p in patterns if re.match(p, f))

    def clean(self, directory, files):
        self.record("clean")
        self.selected = list(files)
        return len(self.selected)

    def cached_repos(self, files):
        self.record("expire-cache")
        return ["fixture-repo"]

    def sleep(self, seconds):
        assert not self.held, "retry while retaining a native lock"
        self.sleeps.append(seconds)
        if len(self.sleeps) > 3:
            raise AssertionError("unbounded fixture retry")

    def run(self, original=False):
        namespace = dict(self.namespace)
        exec(compile(ORIGINAL if original else CANDIDATE, "<retained-dnf-method>", "exec"),
             namespace)
        return namespace["run"](self.command)


@contextmanager
def foreign_lock(directory, name):
    read_ready, write_ready = os.pipe()
    read_release, write_release = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_ready)
        os.close(write_release)
        code = 1
        fd = None
        try:
            fd = os.open(directory / (name + ".lock"),
                         os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.write(write_ready, b"R")
            ready, _, _ = select.select([read_release], [], [], 10)
            if ready and os.read(read_release, 1) == b"X":
                code = 0
        finally:
            if fd is not None:
                os.close(fd)
            os.close(write_ready)
            os.close(read_release)
            os._exit(code)
    os.close(write_ready)
    os.close(read_release)
    try:
        ready, _, _ = select.select([read_ready], [], [], 3)
        if not ready or os.read(read_ready, 1) != b"R":
            raise AssertionError("fixture child failed to acquire lock")
        yield pid
    finally:
        try:
            os.write(write_release, b"X")
        except BrokenPipeError:
            pass
        os.close(write_release)
        os.close(read_ready)
        deadline = time.monotonic() + 3
        while True:
            child, status = os.waitpid(pid, os.WNOHANG)
            if child:
                assert os.waitstatus_to_exitcode(status) == 0, "fixture child failed"
                break
            if time.monotonic() > deadline:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                raise AssertionError("fixture child failed to exit")
            time.sleep(0.01)


class RegressionTests(unittest.TestCase):
    def assert_all_held(self, scenario):
        self.assertTrue(scenario.calls)
        self.assertTrue(all(set(held) == set(LOCK_NAMES) for _, held in scenario.calls))
        self.assertEqual(scenario.held, set())

    def test_exact_source_pin_and_single_line_change(self):
        self.assertEqual(sha(SOURCE_BYTES), BINDING["retained_source_sha256"])
        self.assertEqual(SOURCE["clean_source_sha256"], BINDING["original_module_sha256"])
        self.assertEqual(SOURCE["lock_source_sha256"], BINDING["original_lock_module_sha256"])
        self.assertEqual(sha(ORIGINAL_RAW.encode()), BINDING["retained_raw_method_sha256"])
        self.assertEqual(sha(ORIGINAL.encode()), BINDING["dedented_original_method_sha256"])
        before, after = (BINDING["allowed_change"][key] for key in ("before", "after"))
        self.assertEqual(ORIGINAL.count(before), 1)
        self.assertEqual(CANDIDATE, ORIGINAL.replace(before, after))
        delta = list(difflib.ndiff(ORIGINAL.splitlines(), CANDIDATE.splitlines()))
        self.assertEqual(sum(line.startswith('- ') for line in delta), 1)
        self.assertEqual(sum(line.startswith('+ ') for line in delta), 1)
        ast.parse(CANDIDATE, feature_version=(3, 6))

    def test_patch_is_exact_diff_of_retained_method(self):
        updated = textwrap.indent(CANDIDATE, "    ")
        expected = "".join(difflib.unified_diff(
            ORIGINAL_RAW.splitlines(keepends=True), updated.splitlines(keepends=True),
            fromfile="a/dnf/cli/commands/clean.py", tofile="b/dnf/cli/commands/clean.py"))
        self.assertEqual((HERE / BINDING["patch_file"]).read_text(), expected)

    def test_original_true_positive_only_enters_rpmdb(self):
        s = Scenario()
        s.run(original=True)
        self.assertEqual(s.trace, [("enter", "rpmdb"), ("exit", "rpmdb")])
        self.assertTrue(all(held == ("rpmdb",) for _, held in s.calls))

    def test_candidate_all_locks_cover_tree_filter_and_clean(self):
        s = Scenario()
        self.assertIsNone(s.run())
        self.assert_all_held(s)
        self.assertEqual([stage for stage, _ in s.calls], ["tree", "filter", "clean"])
        self.assertEqual(s.trace, [("enter", n) for n in LOCK_NAMES]
                         + [("exit", n) for n in reversed(LOCK_NAMES)])
        self.assertEqual(s.selected, ["fixture.solv", "fixture.solvx"])

    def test_each_enter_lockerror_aborts_and_unwinds_without_retry(self):
        for index, name in enumerate(LOCK_NAMES):
            with self.subTest(lock=name):
                error = LockError(123)
                s = Scenario(errors={"enter:" + name: [error]})
                with self.assertRaises(LockError) as caught:
                    s.run()
                self.assertIs(caught.exception, error)
                self.assertEqual(s.calls, [])
                self.assertEqual(s.sleeps, [])
                self.assertEqual(s.held, set())
                self.assertEqual(s.trace,
                                 [("enter", n) for n in LOCK_NAMES[:index + 1]]
                                 + [("exit", n) for n in reversed(LOCK_NAMES[:index])])

    def test_non_lockerror_on_second_enter_unwinds_without_retry(self):
        s = Scenario(errors={"enter:download": [PermissionError("fixture")]})
        with self.assertRaises(PermissionError):
            s.run()
        self.assertEqual(s.trace, [("enter", "metadata"), ("enter", "download"),
                                  ("exit", "metadata")])
        self.assertEqual((s.calls, s.sleeps, s.held), ([], [], set()))

    def test_non_lockerror_on_third_enter_unwinds_without_retry(self):
        s = Scenario(errors={"enter:rpmdb": [OSError("fixture")]})
        with self.assertRaises(OSError):
            s.run()
        self.assertEqual(s.trace[-2:], [("exit", "download"), ("exit", "metadata")])
        self.assertEqual((s.calls, s.sleeps, s.held), ([], [], set()))

    def test_each_transient_contention_preserves_retry_and_reacquires(self):
        for name in LOCK_NAMES:
            with self.subTest(lock=name):
                s = Scenario(errors={"enter:" + name: [LockError()]}, exit_on_lock=False)
                s.run()
                self.assertEqual(s.sleeps, [3])
                self.assert_all_held(s)
                self.assertEqual(s.trace[-6:], [("enter", n) for n in LOCK_NAMES]
                                 + [("exit", n) for n in reversed(LOCK_NAMES)])

    def test_tree_failure_releases_all(self):
        s = Scenario(errors={"tree": [ValueError("fixture")]})
        with self.assertRaises(ValueError):
            s.run()
        self.assert_all_held(s)
        self.assertEqual([c[0] for c in s.calls], ["tree"])

    def test_filter_failure_releases_all(self):
        s = Scenario(errors={"filter": [ValueError("fixture")]})
        with self.assertRaises(ValueError):
            s.run()
        self.assert_all_held(s)
        self.assertEqual([c[0] for c in s.calls], ["tree", "filter"])

    def test_clean_failure_releases_all(self):
        s = Scenario(errors={"clean": [ValueError("fixture")]})
        with self.assertRaises(ValueError):
            s.run()
        self.assert_all_held(s)
        self.assertEqual(s.trace[-3:], [("exit", n) for n in reversed(LOCK_NAMES)])

    def test_body_lockerror_keeps_original_retry_semantics(self):
        s = Scenario(errors={"clean": [LockError()]}, exit_on_lock=False)
        s.run()
        self.assertEqual(s.sleeps, [3])
        self.assertEqual([c[0] for c in s.calls].count("clean"), 2)
        self.assert_all_held(s)

    def test_expire_cache_branch_runs_under_all_locks(self):
        s = Scenario(types=("dbcache", "expire-cache"))
        s.run()
        self.assert_all_held(s)
        self.assertEqual(s.expired, {"fixture-repo"})
        self.assertEqual(s.selected, ["fixture.solv", "fixture.solvx"])

    def test_empty_selection_preserves_return_and_lock_lifetime(self):
        s = Scenario(files=[])
        self.assertIsNone(s.run())
        self.assertEqual(s.selected, [])
        self.assert_all_held(s)

    def test_repeat_call_has_no_leaked_locks(self):
        s = Scenario()
        s.run()
        s.run()
        self.assert_all_held(s)
        self.assertEqual(sum(event == "enter" for event, _ in s.trace), 6)
        self.assertEqual(sum(event == "exit" for event, _ in s.trace), 6)

    def test_foreign_process_contention_reproduces_original_bug_and_blocks_fix(self):
        for name in LOCK_NAMES:
            with self.subTest(lock=name):
                directory = RUN / name
                directory.mkdir(parents=True)
                with foreign_lock(directory, name) as pid:
                    old = Scenario(directory=directory, foreign_pid=pid)
                    if name == "rpmdb":
                        with self.assertRaises(LockError):
                            old.run(original=True)
                        self.assertEqual(old.calls, [])
                    else:
                        old.run(original=True)
                        self.assertTrue(any(stage == "clean" for stage, _ in old.calls))
                    fixed = Scenario(directory=directory, foreign_pid=pid)
                    with self.assertRaises(LockError):
                        fixed.run()
                    self.assertEqual(fixed.calls, [])
                    self.assertEqual(fixed.held, set())
                    FOREIGN_CASES.append({
                        "lock": name,
                        "old_reached_recording_clean": any(s == "clean" for s, _ in old.calls),
                        "candidate_blocked_before_tree": fixed.calls == [],
                        "backend": "local_fcntl_fixture_not_dnf_ProcessLock",
                    })
                fresh = Scenario(directory=directory)
                fresh.run()
                self.assert_all_held(fresh)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RegressionTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    source_unchanged = SOURCE_PATH.read_bytes() == SOURCE_BYTES
    fixture_files = [p for p in RUN.rglob("*") if p.is_file()] if RUN.exists() else []
    report = {
        "schema": "dnf_three_lock_regression_receipt_v1",
        "passed": result.wasSuccessful() and source_unchanged,
        "test_methods": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors),
        "foreign_process_cases": FOREIGN_CASES,
        "candidate_sha256": sha(CANDIDATE.encode()),
        "patch_sha256": sha((HERE / BINDING["patch_file"]).read_bytes()),
        "test_source_sha256": sha(Path(__file__).read_bytes()),
        "retained_original_unchanged": source_unchanged,
        "original_module_sha256_from_retained_evidence": BINDING["original_module_sha256"],
        "fixture_root": str(RUN),
        "fixture_files_retained": len(fixture_files),
        "fixture_allocated_bytes": sum(p.stat().st_blocks * 512 for p in fixture_files),
        "fixture_directory_blocks_excluded": True,
        "deletes": 0, "hub_actions": 0, "real_cache_operations": 0,
        "native_installed_dnf_tested": False,
        "scope": "whole_retained_method_with_recording_backend_and_local_flock_adapter",
        "python": sys.version.split()[0],
    }
    with (HERE / "dnf-regression-result.json").open("w") as output:
        json.dump(report, output, indent=2, sort_keys=True)
        output.write("\n")
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["passed"] else 1)
