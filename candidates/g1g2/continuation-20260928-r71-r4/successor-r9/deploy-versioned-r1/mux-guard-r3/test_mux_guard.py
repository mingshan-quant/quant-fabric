"""Bounded scanner regressions. Positive source bytes are an explicit read double."""
from contextlib import nullcontext
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import deploy_versioned as D
import pins as P


class MuxGuardTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='fixture-', dir=HERE))
        self.root = self.base / 'root'
        self.source = self.root / '06_services/cloud-hub-api/worker_transport_mux.py'
        self.python = self.root / '06_services/cloud-hub-api/venv/bin/python'
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b'x' * 8064)
        self.proc = self.base / 'proc/831390'
        self.proc.mkdir(parents=True)
        self.argv = [str(self.python).encode(), str(self.source).encode(), b'']
        self.groups = '0::/system.slice/cloud-hub-worker-transport-mux.service\n'
        self.exe = str(self.root / '06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11')
        (self.proc / 'environ').write_bytes(b'LANG=C\0')
        (self.proc / 'stat').write_text('831390 (python) S ' + ' '.join(['0'] * 18 + ['12345']))

    def scan(self, *, traced=False, real_source=False):
        (self.proc / 'cmdline').write_bytes(b'\0'.join(self.argv))
        (self.proc / 'cgroup').write_text(self.groups)
        window = object.__new__(D.Window)
        window.names = {'research_development_supply'}
        window.H = SimpleNamespace(consumers=lambda names: [
            {'pid': 831390, 'modules': ['research_development_supply']}] if traced else [])
        def local_path(value):
            return self.base / 'proc' if str(value) == '/proc' else Path(value)
        source = nullcontext(None) if real_source else patch.object(D, 'read', return_value=b'x' * 8064)
        with patch.multiple(P, ROOT=self.root, PYTHON=self.python), patch.object(D, 'Path', side_effect=local_path), \
                patch.object(D.os, 'readlink', return_value=self.exe), source as reader:
            rows = window.consumers()
        return rows, window.consumer_exclusions, reader

    def test_exact_role_is_excluded_with_actual_identity_proof(self):
        rows, proof, reader = self.scan()
        self.assertEqual(rows, [])
        self.assertEqual(len(proof), 1)
        self.assertEqual((proof[0]['pid'], proof[0]['start_ticks']), (831390, '12345'))
        self.assertEqual(proof[0]['argv'], [str(self.python), str(self.source)])
        self.assertEqual(proof[0]['exe'], self.exe)
        self.assertTrue(proof[0]['python_startup_overrides_absent'])
        self.assertEqual(proof[0]['source']['mtime_ns'], self.source.stat().st_mtime_ns)
        reader.assert_called_once_with(self.source,
            '8c33cd0304d88151fe82326de683139a1f6cf3c0d5f986b67cbc7f97862fe7b8', limit=8064)

    def test_argv_mismatch_and_unknown_c_m_remain_consumers(self):
        for arguments in ([b'-c', b'import research_development_supply'],
                          [b'-m', b'other'], [str(self.source).encode(), b'--extra'],
                          [str(self.source.parent / 'unknown.py').encode()]):
            with self.subTest(argv=arguments):
                self.argv = [str(self.python).encode(), *arguments, b'']
                rows, proof, reader = self.scan()
                self.assertEqual([r['pid'] for r in rows], [831390])
                self.assertEqual(proof, [])
                reader.assert_not_called()

    def test_cgroup_mismatch_or_suffix_does_not_exclude(self):
        for groups in ('0::/system.slice/other.service\n', self.groups.rstrip() + '-other\n'):
            with self.subTest(groups=groups):
                self.groups = groups
                rows, proof, reader = self.scan()
                self.assertEqual([r['pid'] for r in rows], [831390])
                self.assertEqual(proof, [])
                reader.assert_not_called()

    def test_source_hash_mismatch_aborts(self):
        with self.assertRaisesRegex(RuntimeError, 'hash_drift'):
            self.scan(real_source=True)

    def test_missing_source_is_not_swallowed_as_process_exit(self):
        self.source.unlink()
        with self.assertRaisesRegex(RuntimeError, 'mux_source_missing_not_process_exit'):
            self.scan(real_source=True)

    def test_known_trace_precedes_mux_exception(self):
        rows, proof, reader = self.scan(traced=True)
        self.assertEqual(rows, [{'pid': 831390, 'modules': ['research_development_supply']}])
        self.assertEqual(proof, [])
        reader.assert_not_called()

    def test_runtime_interpreter_and_startup_override_drift_abort(self):
        self.exe += '-other'
        with self.assertRaisesRegex(RuntimeError, 'mux_interpreter_drift'):
            self.scan()
        self.exe = self.exe.removesuffix('-other')
        (self.proc / 'environ').write_bytes(b'PYTHONPATH=/unknown\0')
        with self.assertRaisesRegex(RuntimeError, 'mux_python_startup_override'):
            self.scan()


if __name__ == '__main__':
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(MuxGuardTests))
    D.create(HERE / 'raw-output.txt', stream.getvalue().encode())
    report = {'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'status': 'LOCAL_GUARD_TESTS_ONLY', 'positive_source_read': 'NAMED_TEST_DOUBLE',
              'hub_calls': 0, 'production_acceptance': False}
    D.create(HERE / 'results.json', D.encoded(report))
    print(stream.getvalue())
    print(json.dumps(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)
