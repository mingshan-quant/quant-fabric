"""Offline path-layout fixtures only. Never calls the real service or metadata."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

B = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, B / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load('runtime_path_probe')


class PathContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'root'
        self.releases = self.root / '06_services/hermes'
        self.releases.mkdir(parents=True)
        self.link = self.releases / 'hermes-agent'
        self.proc = Path(self.tmp.name) / 'proc'
        self.proc.mkdir()

    def observe(self, service=None):
        return probe.collect(self.root, self.proc, service or (lambda: {'MainPID': '0', 'ActiveState': 'active'}))

    def test_dangling_active_link_is_metadata_not_crash(self):
        self.link.symlink_to(self.releases / 'missing-release')
        result = self.observe()
        state = next(row for row in result['paths'] if row['path'] == str(self.link))
        self.assertTrue(state['lexical_exists'])
        self.assertFalse(state['target_exists'])
        self.assertTrue(result['stable_identity_sample'])
        self.assertFalse(result['deployment_admission'])

    def test_dotvenv_is_not_assumed_to_be_venv(self):
        release = self.releases / 'fixture-release'
        binary = release / '.venv/bin/python'
        binary.parent.mkdir(parents=True)
        binary.write_text('inert fixture, never executable')
        self.link.symlink_to(release)
        found = {row['path']: row for row in self.observe()['paths']}
        self.assertFalse(found[str(self.link / 'venv/bin/python')]['target_exists'])
        self.assertTrue(found[str(self.link / '.venv/bin/python')]['target_exists'])

    def test_dangling_interpreter_target_is_distinguished(self):
        release = self.releases / 'fixture-release'
        binary = release / 'venv/bin/python'
        binary.parent.mkdir(parents=True)
        binary.symlink_to(self.root / 'missing-base-python')
        self.link.symlink_to(release)
        found = {row['path']: row for row in self.observe()['paths']}
        state = found[str(self.link / 'venv/bin/python')]
        self.assertTrue(state['lexical_exists'])
        self.assertFalse(state['target_exists'])

    def test_deleted_exe_and_process_root_view(self):
        p = self.proc / '123'
        p.mkdir()
        (p / 'exe').symlink_to('/fixture/python (deleted)')
        (p / 'cwd').symlink_to(self.releases / 'running-release')
        (p / 'root').symlink_to(self.root)
        (p / 'stat').write_text('123 (python) S ' + ' '.join(['0'] * 18 + ['4242']) + '\n')
        result = self.observe(lambda: {'MainPID': '123', 'ActiveState': 'active'})
        self.assertTrue(result['process']['exe_deleted'])
        self.assertEqual(result['process']['start_ticks'], '4242')
        self.assertTrue(result['process_root_view_paths'])
        self.assertFalse(result['hermes_started'])

    def test_service_race_is_not_stable_identity(self):
        snapshots = iter([{'MainPID': '0'}, {'MainPID': '123'}])
        result = self.observe(lambda: next(snapshots))
        self.assertFalse(result['stable_identity_sample'])

    def test_directory_read_is_bounded(self):
        for n in range(70):
            (self.releases / ('entry-' + str(n))).touch()
        result = probe.bounded_names(self.releases)
        self.assertEqual(len(result['entries']), 64)
        self.assertTrue(result['truncated'])

    def test_hostguard_mismatches_fail_closed(self):
        def no_fetch(key):
            self.fail('Hostname mismatch must precede metadata reads')
        with self.assertRaises(RuntimeError):
            probe.hostguard(hostname='wrong-host', fetch=no_fetch)
        for field in probe.EXPECTED:
            values = dict(probe.EXPECTED, **{field: 'wrong'})
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                probe.hostguard(hostname='cloud-hub-01', fetch=values.get)
        self.assertEqual(probe.hostguard(hostname='cloud-hub-01', fetch=probe.EXPECTED.get)['hostname'], 'cloud-hub-01')

    def test_old_enabling_flag_cannot_reenable_ssh(self):
        old = load('inspect_runtime')
        with patch.object(sys, 'argv', ['inspect_runtime.py', '--main-confirmed-connectivity']):
            with self.assertRaisesRegex(SystemExit, 'RETIRED_MISSING_INTERPRETER'):
                old.main()

    def test_payload_emission_is_local_and_site_disabled(self):
        payload = probe.workbench_payload()
        self.assertIn('PY=/usr/bin/python3', payload)
        self.assertNotIn('command -v', payload)
        self.assertIn('"$PY" -I -S -B - --main-workbench-readonly', payload)
        self.assertNotIn('context.run(', payload)
        self.assertNotIn('ssh ', payload)
        ast.parse((B / 'runtime_path_probe.py').read_text(), feature_version=(3, 6))


if __name__ == '__main__':
    load('offline_contracts').enforce_isolation()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PathContracts))
    print(json.dumps({'suite': 'runtime-paths', 'tests': result.testsRun, 'failures': len(result.failures),
                      'errors': len(result.errors), 'real_metadata_requests': 0, 'ssh_attempts': 0,
                      'real_service_commands': 0, 'production_writes': False}))
    raise SystemExit(not result.wasSuccessful())
