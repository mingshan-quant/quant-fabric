"""Actual symlink fixtures + AST-selected original PM functions; never import SDK/report."""
import ast
import atexit
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
import uuid
from unittest import mock

HERE = Path(__file__).absolute().parent
gspec = importlib.util.spec_from_file_location('r3_generator', HERE / 'generate_release.py')
g = importlib.util.module_from_spec(gspec)
gspec.loader.exec_module(g)
OLD, OLDLOADER, BINDING, EVIDENCE, ACTUAL, SID, SPEC, NEW, LOADER = g.load()


def definitions(raw, names, namespace):
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    module = ast.Module(body=[future, *nodes], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, '<ast-selected-source-only>', 'exec', dont_inherit=True), namespace)


class StateLinkTests(unittest.TestCase):
    def setUp(self):
        fixtures = HERE / 'fixtures'
        fixtures.mkdir(mode=0o700, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=fixtures)
        self.root = Path(self.temp.name).resolve()
        self.logical = self.root / 'home/installs/f6f3f8b09786d752'
        self.physical = self.root / 'legacy/installs/f6f3f8b09786d752'
        self.logical.parent.mkdir(mode=0o700, parents=True)
        self.physical.mkdir(mode=0o700, parents=True)
        self.logical.symlink_to(self.physical, target_is_directory=True)
        self.environment = self.physical / 'environments/g-current/venv'
        self.environment.mkdir(mode=0o700, parents=True)
        self.site = self.environment / 'lib/site-packages'
        self.site.mkdir(mode=0o700, parents=True)
        (self.environment / 'pyvenv.cfg').write_bytes(b'version = fixture\n')
        (self.environment.parent / '.lease-managed').touch(mode=0o600)
        (self.physical / '.install.lock').touch(mode=0o600)
        self.facts = self.physical / 'facts.json'
        self.facts.write_bytes(g.encoded({'packages': {'venv': {'environment': str(self.environment)}}}))
        self.facts.chmod(0o600)
        fields = ('dev', 'ino', 'mode', 'uid', 'gid', 'size')
        pins = {}
        for path in (self.logical, self.physical, self.facts, self.physical / '.install.lock'):
            st = path.lstat()
            pins[str(path)] = {k: getattr(st, 'st_' + k) for k in fields}
            pins[str(path)]['symlink'] = os.readlink(path) if path.is_symlink() else None
        self.contract = {'schema': ACTUAL['schema'], 'owner_uid': os.getuid(),
                         'logical_state': str(self.logical), 'physical_state': str(self.physical),
                         'identities': pins, 'facts_sha256': g.sha(self.facts.read_bytes())}
        self.ns = dict(contextlib=contextlib, hashlib=hashlib, json=json, os=os, Path=Path, sys=sys)
        definitions(NEW['operating_report.py'], ['ReportNativeFailure', '_native_need',
                    '_report_pm_state_scope', '_report_pm_no_bootstrap'], self.ns)
        self.ns['_REPORT_PM_STATE_LINK_BINDING'] = self.contract

    def tearDown(self):
        self.temp.cleanup()

    def guard(self, state=True, stage='DEPENDENCY_ACTIVATION'):
        return self.ns['_report_pm_no_bootstrap'](stage, self.logical if state else None)

    def scope(self):return self.ns['_report_pm_state_scope'](self.logical)

    def refused(self, call, predicate=None):
        with self.assertRaises(self.ns['ReportNativeFailure']) as caught:call()
        if predicate:self.assertEqual(caught.exception.predicate, predicate)
        return caught.exception

    def originals(self):
        def lock(fd, **unused):
            try:fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); return True
            except BlockingIOError:return False
        ns = dict(Path=Path, os=os, contextmanager=contextlib.contextmanager, suppress=contextlib.suppress,
                  atexit=atexit, uuid=uuid, hashlib=hashlib, json=json, _lock=lock,
                  install_state_dir=lambda _: self.logical, dependency_home_root=lambda: self.root / 'home',
                  runtime_facts_path=lambda _: self.logical / 'facts.json', INSTALL_LOCK_TIMEOUT_SECONDS=10.,
                  LOG=types.SimpleNamespace(warning=lambda *a: None))
        ns['_bytes'] = lambda p: p.read_bytes() if p.exists() else None
        ns['_digest'] = lambda p: g.sha(p.read_bytes()) if p.exists() else None
        ns['_atomic_bytes'] = lambda *a: self.fail('publication recovery must never write')
        definitions(g.read(g.SOURCE / 'sdk-originals/hermes_cli/runtime_state.py'),
                    ['runtime_lock', 'recover_publication', 'lease_generation', 'lease_directory', '_prune_unlocked_leases'], ns)
        return ns

    def test_r2_first_mkdir_reproduced_real_link_then_r3_original_lock_and_lease(self):
        old = dict(self.ns)
        definitions(OLD['operating_report.py'], ['_report_pm_no_bootstrap'], old)
        runtime = self.originals()
        def r2():
            with old['_report_pm_no_bootstrap'](dependency_state=self.logical):
                with runtime['runtime_lock'](self.root):pass
        self.refused(r2, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        lock = self.physical / '.install.lock'
        original_lock = (lock.stat().st_dev, lock.stat().st_ino, lock.read_bytes())
        with self.guard():
            with runtime['runtime_lock'](self.root) as held:
                self.assertTrue(held)
                runtime['recover_publication'](self.root)
                release = runtime['lease_generation'](self.environment)
                self.assertEqual(len(list((self.environment.parent / '.leases').iterdir())), 1)
                release()
                self.assertEqual(list((self.environment.parent / '.leases').iterdir()), [])
        self.assertEqual(original_lock, (lock.stat().st_dev, lock.stat().st_ino, lock.read_bytes()))

    def test_original_activate_with_real_link_pth_first_failure_not_erased(self):
        runtime = self.originals()
        module = types.ModuleType('hermes_cli.runtime_state')
        releases = []
        module.runtime_lock, module.recover_publication = runtime['runtime_lock'], runtime['recover_publication']
        def lease(env):
            release = runtime['lease_generation'](env); releases.append(release); return release
        module.lease_generation = lease
        pkg = types.ModuleType('hermes_cli'); pkg.__path__ = []
        pm = dict(Path=Path, os=os, install_state_dir=lambda _: self.logical,
                  committed_venv=lambda _: self.environment, runtime_facts_path=lambda _: self.logical / 'facts.json',
                  site_packages=lambda _: self.site, payload_command_dir=lambda _: None,
                  venv_bin_dir=lambda _: self.environment / 'bin', _payload_manifest=lambda _: None)
        definitions(g.read(g.SOURCE / 'sdk-originals/pm/environments.py'), ['activate_dependencies'], pm)
        oldpath, oldenv = list(sys.path), dict(os.environ)
        modules = {'hermes_cli': pkg, 'hermes_cli.runtime_state': module}
        outside = self.root / 'outside'
        try:
            with mock.patch.dict(sys.modules, modules):
                with self.guard():pm['activate_dependencies'](self.root / 'sdk')
                self.assertIn(str(self.site), sys.path)
                for release in releases:release()
                releases.clear()
                pth = self.site / 'counterexample.pth'
                pth.write_text('import pathlib; pathlib.Path(' + repr(str(outside)) + ').write_text("denied")\n')
                def attempt():
                    with self.guard(), contextlib.redirect_stderr(io.StringIO()):
                        pm['activate_dependencies'](self.root / 'sdk')
                self.refused(attempt, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
                self.assertFalse(outside.exists())
        finally:
            for release in releases:release()
            sys.path[:] = oldpath; os.environ.clear(); os.environ.update(oldenv)

    def test_only_selected_generation_both_aliases_and_stale_prune(self):
        runtime = self.originals()
        leases = self.environment.parent / '.leases'
        leases.mkdir(mode=0o700)
        stale = leases / ('a' * 32); stale.touch(mode=0o600)
        other = self.physical / 'environments/g-other'; other.mkdir(mode=0o700)
        with self.guard():
            self.logical.mkdir(parents=True, exist_ok=True)
            self.physical.mkdir(exist_ok=True)
            self.assertFalse(runtime['_prune_unlocked_leases'](leases))
        self.assertFalse(stale.exists())
        def other_generation():
            with self.guard():(other / '.leases').mkdir()
        self.refused(other_generation, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        self.assertFalse((other / '.leases').exists())

    def test_pending_publication_preserved_before_any_read(self):
        journal = self.physical / 'publication.json'; journal.write_bytes(b'not JSON: do not recover\n')
        before = journal.read_bytes()
        with mock.patch.object(os, 'open', wraps=os.open) as opened:
            self.refused(lambda: self.guard().__enter__(), 'PM_PUBLICATION_PENDING')
            self.assertFalse(opened.called)
        self.assertEqual(journal.read_bytes(), before)
        journal.unlink(); journal.symlink_to(self.root / 'missing-journal')
        self.refused(lambda: self.guard().__enter__(), 'PM_PUBLICATION_PENDING')

    def test_link_target_and_same_target_replaced_inode_refused(self):
        scope = self.scope()
        self.logical.unlink(); self.logical.symlink_to(self.physical)
        self.refused(scope['recheck'], 'ORIGINAL_PM_STATE_SCOPE')
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_unexpected_link_and_parent_alias_refused(self):
        self.logical.unlink(); self.logical.symlink_to(self.environment)
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_logical_parent_alias_even_same_target_refused(self):
        parent = self.logical.parent
        retained = parent.with_name('retained-installs')
        parent.rename(retained); parent.symlink_to(retained, target_is_directory=True)
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_directory_identity_drift_refused(self):
        scope = self.scope()
        old = self.physical.with_name('retained-original')
        self.physical.rename(old); self.physical.mkdir(mode=0o700)
        self.refused(scope['recheck'], 'ORIGINAL_PM_STATE_SCOPE')

    def test_facts_same_size_byte_drift_and_inode_drift_refused(self):
        scope = self.scope()
        raw = self.facts.read_bytes()
        self.facts.write_bytes(raw.replace(b'g-current', b'g-changed'))
        self.refused(scope['recheck'], 'ORIGINAL_PM_STATE_SCOPE')
        self.facts.write_bytes(raw)
        self.facts.rename(self.physical / 'retained-facts')
        self.facts.write_bytes(raw); self.facts.chmod(0o600)
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_nested_generation_symlink_and_hardlinked_lease_refused(self):
        scope = self.scope()
        generation = self.environment.parent
        retained = generation.with_name('retained-generation')
        generation.rename(retained); generation.symlink_to(retained, target_is_directory=True)
        self.refused(scope['recheck'], 'ORIGINAL_PM_STATE_SCOPE')

    def test_nested_lease_symlink_hardlink_and_truncation_refused(self):
        leases = self.environment.parent / '.leases'; leases.mkdir(mode=0o700)
        outside = self.root / 'outside'; outside.write_bytes(b'preserved')
        path = leases / ('a' * 32); path.symlink_to(outside)
        def opening():
            with self.guard():os.open(path, os.O_RDWR)
        self.refused(opening, 'ORIGINAL_PM_STATE_SCOPE')
        path.unlink(); os.link(outside, path)
        self.refused(opening, 'ORIGINAL_PM_STATE_SCOPE')
        path.unlink(); path.touch(mode=0o600)
        def truncating():
            with self.guard():os.open(path, os.O_WRONLY | os.O_TRUNC)
        self.refused(truncating, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        self.assertEqual(outside.read_bytes(), b'preserved')

    def test_reparse_attribute_refused(self):
        scope = self.scope()
        original = Path.lstat
        marker = self.environment.parent / '.lease-managed'
        def tagged(path, *args, **kwargs):
            st = original(path, *args, **kwargs)
            if path == marker:
                fields = {k: getattr(st, k) for k in dir(st) if k.startswith('st_')}
                return types.SimpleNamespace(**fields, st_file_attributes=1024)
            return st
        with mock.patch.object(Path, 'lstat', tagged):
            self.refused(scope['recheck'], 'ORIGINAL_PM_STATE_SCOPE')

    def test_leases_directory_symlink_refused_before_creation(self):
        leases = self.environment.parent / '.leases'
        outside = self.root / 'outside-dir'; outside.mkdir(mode=0o700)
        leases.symlink_to(outside, target_is_directory=True)
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')
        self.assertEqual(list(outside.iterdir()), [])

    def test_generation_escape_and_nested_layout_refused_even_with_rebuilt_fixture_pin(self):
        for value in (str(self.root / 'outside/venv'), str(self.logical / '../other/venv'),
                      str(self.physical / 'environments/nested/generation/venv')):
            with self.subTest(value=value):
                self.facts.write_bytes(g.encoded({'packages': {'venv': {'environment': value}}}))
                self.contract['facts_sha256'] = g.sha(self.facts.read_bytes())
                self.contract['identities'][str(self.facts)]['size'] = self.facts.stat().st_size
                self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_network_process_and_write_denials_keep_first_failure(self):
        outside = self.root / 'outside'
        first = None
        def attempt():
            nonlocal first
            with self.guard():
                try:outside.write_bytes(b'forbidden')
                except self.ns['ReportNativeFailure'] as exc:first = exc
                try:sys.audit('subprocess.Popen', 'forbidden', [], None, None)
                except self.ns['ReportNativeFailure'] as exc:self.assertIs(first, exc)
        final = self.refused(attempt, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        self.assertIs(first, final); self.assertFalse(outside.exists())
        for event in ('socket.connect', 'socket.getaddrinfo', 'subprocess.Popen', 'os.posix_spawn', 'os.fork'):
            with self.subTest(event=event):
                def effect():
                    with self.guard():sys.audit(event, 'never-executed')
                self.refused(effect, 'REPORT_DEPENDENCY_BOOTSTRAP_FORBIDDEN')

    def test_no_pm_scope_in_sdk_import_all_writes_still_refused(self):
        def effect():
            with self.guard(state=False, stage='SDK_IMPORT'):(self.root / 'outside').write_bytes(b'no')
        self.refused(effect, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        def network():
            with self.guard(state=False, stage='SDK_IMPORT'):sys.audit('socket.connect', 'never-executed')
        self.refused(network, 'REPORT_SDK_PREFLIGHT_EFFECT_FORBIDDEN')

    def test_install_lock_same_inode_required_and_never_truncated(self):
        lock = self.physical / '.install.lock'
        def truncating():
            with self.guard():os.open(lock, os.O_RDWR | os.O_TRUNC)
        self.refused(truncating, 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        lock.rename(self.physical / 'retained-lock'); lock.touch(mode=0o600)
        self.refused(lambda: self.guard().__enter__(), 'ORIGINAL_PM_STATE_SCOPE')

    def test_close_five_sdk_home_python_business_and_diagnostics_unchanged(self):
        self.assertNotEqual(SID, g.OLD_SPEC)
        self.assertEqual(SPEC['old']['operating_report.py']['sha256'], g.OLD_REPORT)
        self.assertEqual(set(SPEC['old']), set(g.FILES)); self.assertEqual(set(SPEC['new']), set(g.FILES))
        self.assertEqual(g.assignment(NEW['operating_report.py'], '_REPORT_NATIVE_BINDING'), BINDING)
        for name in g.FILES[1:]:self.assertEqual(OLD[name], NEW[name])
        self.assertEqual(g.assignment(LOADER, '_SPEC_ID'), SID)
        self.assertEqual(g.assignment(LOADER, '_SPEC'), SPEC)
        self.assertEqual(g.assignment(NEW['operating_report.py'], '_REPORT_PM_STATE_LINK_BINDING'), ACTUAL)
        for name in ('run_delivery', 'native_sender', '_native_report_child', '_native_record_child_failure',
                     '_native_failure', '_native_dependencies'):
            before = next(n for n in ast.parse(OLD['operating_report.py']).body if isinstance(n, ast.FunctionDef) and n.name == name)
            after = next(n for n in ast.parse(NEW['operating_report.py']).body if isinstance(n, ast.FunctionDef) and n.name == name)
            self.assertEqual(ast.dump(before, include_attributes=False), ast.dump(after, include_attributes=False))

    def test_source_assembly_is_exact_reproducible_without_imports(self):
        out = g.outputs()
        self.assertEqual(out, g.outputs())
        self.assertEqual(sum(k.startswith('release/generations/') for k in out), 10)
        self.assertEqual(sum(k.startswith('release/') for k in out), 15)
        self.assertNotIn('operating_report', sys.modules)
        for name in ('pm.environments', 'hermes_cli.runtime_state', 'hermes_cli.send_cmd'):
            self.assertNotIn(name, sys.modules)


if __name__ == '__main__':unittest.main(verbosity=2)
