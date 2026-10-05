"""Narrow R8 counterexamples; synthetic modules/files only, no installed SDK."""
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from isolation_boundary import Boundary, BoundedOutput, BoundaryViolation, preserve_output
from qualify_isolated_import import WarningEvidence, check_loaded_sources, software_passed

class SourceStages(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.required = 'r9_synthetic_required.py'
        self.lazy = 'agent/process_bootstrap.py'
        self.pins = {}
        for name in (self.required, self.lazy):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'# explicitly synthetic source\n')
            self.pins[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.module = ModuleType('r9_synthetic_required')
        self.module.__file__ = str(self.root / self.required)
        self.modules = patch.dict(sys.modules, {'r9_synthetic_required': self.module})
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.assertNotIn('agent.process_bootstrap', sys.modules)

    def check(self):
        rows = []
        check_loaded_sources(self.root, self.pins, rows)
        return rows

    def test_lazy_absence_is_explicit_static_pin_not_constructor_acceptance(self):
        rows = self.check()
        self.assertEqual(rows[0]['status'], 'LOADED_PATH_AND_PIN_VERIFIED')
        self.assertEqual(rows[1]['status'], 'STATIC_PINNED_NOT_LOADED_AT_IMPORT')
        self.assertEqual(rows[1]['stage'], 'CONSTRUCTION')

    def test_missing_required_module_fails(self):
        del sys.modules['r9_synthetic_required']
        with self.assertRaisesRegex(ValueError, 'required_source_not_loaded'):
            self.check()

    def test_unloaded_lazy_source_drift_fails(self):
        (self.root / self.lazy).write_bytes(b'# drift\n')
        with self.assertRaisesRegex(ValueError, 'installed_source_after_import'):
            self.check()

    def test_loaded_lazy_wrong_origin_fails_even_with_equal_bytes(self):
        other = self.root / 'duplicate.py'
        other.write_bytes((self.root / self.lazy).read_bytes())
        module = ModuleType('agent.process_bootstrap'); module.__file__ = str(other)
        with patch.dict(sys.modules, {'agent.process_bootstrap': module}):
            with self.assertRaisesRegex(ValueError, 'loaded_source_path'):
                self.check()

    def test_loaded_lazy_exact_path_and_pin_pass(self):
        module = ModuleType('agent.process_bootstrap'); module.__file__ = str(self.root / self.lazy)
        with patch.dict(sys.modules, {'agent.process_bootstrap': module}):
            self.assertEqual(self.check()[1]['status'], 'LOADED_PATH_AND_PIN_VERIFIED')

    def test_loaded_required_same_path_drift_fails(self):
        (self.root / self.required).write_bytes(b'# drift\n')
        with self.assertRaisesRegex(ValueError, 'installed_source_after_import'):
            self.check()

class OriginalOutput(unittest.TestCase):
    def gate(self, *, stdout=None, stderr=None, warning=None, boundary=None, error=None, caught=()):
        return software_passed(error, boundary or Boundary('/tmp', ()), warning or WarningEvidence(),
                               caught, stdout or BoundedOutput(), stderr or BoundedOutput())

    def test_empty_stdout_stderr_with_warning_still_held_and_raw_preserved(self):
        warning = WarningEvidence()
        record = logging.LogRecord('tools.approval', logging.WARNING, 'synthetic.py', 1,
                                   'Failed to load permanent allowlist: %s',
                                   ('qualification_boundary:file_read_outside_bound_roots',), None)
        warning.emit(record)
        self.assertFalse(self.gate(warning=warning))
        with tempfile.TemporaryDirectory() as home:
            identity = preserve_output(home, 'logging-warnings.log', warning.output)
            data = Path(identity['path']).read_bytes()
            self.assertEqual(data, b'WARNING:tools.approval:Failed to load permanent allowlist: qualification_boundary:file_read_outside_bound_roots\n')
            self.assertEqual(warning.rows[0]['message_sha256'], 'b016ad655b51a917279226dcbb4ddffc42eed9ab37fda0ee15cf71b9f36edf7a')
            self.assertEqual(identity['sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(os.stat(identity['path']).st_mode & 0o777, 0o600)

    def test_exact_multibyte_prefix_survives_overflow_and_stays_held(self):
        stream = BoundedOutput(5)
        with self.assertRaises(BoundaryViolation):
            stream.write('中中')
        with tempfile.TemporaryDirectory() as home:
            identity = preserve_output(home, 'sdk-import.stdout', stream)
            self.assertEqual(Path(identity['path']).read_bytes(), '中中'.encode()[:5])
            self.assertEqual(identity['attempted_bytes'], 6)
            self.assertTrue(identity['limit_exceeded'])
        self.assertFalse(self.gate(stdout=stream))

    def test_stdout_stderr_originals_exclusive_and_no_path_escape(self):
        stdout, stderr = BoundedOutput(), BoundedOutput()
        stdout.write('synthetic stdout\n'); stderr.write('synthetic stderr\n')
        with tempfile.TemporaryDirectory() as home:
            for name, output in (('sdk-import.stdout', stdout), ('sdk-import.stderr', stderr)):
                preserve_output(home, name, output)
                self.assertEqual((Path(home) / name).read_bytes(), output.getvalue().encode())
                with self.assertRaises(FileExistsError): preserve_output(home, name, output)
            with self.assertRaises(BoundaryViolation): preserve_output(home, '../escape', stdout)
        self.assertFalse(self.gate(stderr=stderr))

    def test_symlink_artifact_cannot_overwrite_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); home = root / 'new-home'; home.mkdir()
            outside = root / 'outside'; outside.write_bytes(b'synthetic original')
            (home / 'sdk-import.stdout').symlink_to(outside)
            with self.assertRaises(FileExistsError): preserve_output(home, 'sdk-import.stdout', BoundedOutput())
            self.assertEqual(outside.read_bytes(), b'synthetic original')

    def test_warning_overflow_is_bounded_latched_and_held(self):
        warning = WarningEvidence(limit=5)
        warning.emit(logging.LogRecord('synthetic', logging.WARNING, '', 1, 'long warning', (), None))
        self.assertEqual(len(warning.output.raw), 5)
        self.assertTrue(warning.output.exceeded)
        self.assertFalse(self.gate(warning=warning))

    def test_success_positive_and_error_python_warning_denial_negatives(self):
        self.assertTrue(self.gate())
        self.assertFalse(self.gate(error='original_output_preservation:OSError'))
        self.assertFalse(self.gate(caught=('synthetic Python warning',)))
        boundary = Boundary('/tmp', ()); boundary.record_denial('synthetic caught refusal')
        self.assertFalse(self.gate(boundary=boundary))

class DiagnosticEvents(unittest.TestCase):
    def test_real_open_refusals_include_paths_without_reading_bodies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); home = root / 'home'; home.mkdir()
            outside = root / 'outside.txt'; outside.write_text('SYNTHETIC_BODY_NOT_TO_READ')
            credential = home / '.env'; credential.write_text('SYNTHETIC_SECRET_NOT_TO_READ')
            script = '''
import json,os,sys
from pathlib import Path
from isolation_boundary import Boundary,BoundaryViolation
home=Path(sys.argv[1]);outside=Path(sys.argv[2]);credential=home/'.env'
b=Boundary(home,(Path(sys.argv[3]),));b.install()
for path in (outside,credential,'ambiguous.txt'):
 try:open(path).read();raise AssertionError('refusal bypassed')
 except BoundaryViolation:pass
print(json.dumps({'denied':b.denied,'details':b.denial_details}))
'''
            r = subprocess.run([sys.executable, '-B', '-c', script, str(home), str(outside),
                                str(Path(__file__).parent.resolve())], capture_output=True, text=True, timeout=5)
            self.assertEqual(r.returncode, 0, r.stderr)
            result = json.loads(r.stdout)
            self.assertEqual(result['denied'], ['file_read_outside_bound_roots', 'credential_file_access',
                                                'relative_open_base_unobservable'])
            self.assertEqual(result['details'][0]['resolved_path'], str(outside))
            self.assertEqual(result['details'][1]['requested_path'], str(credential))
            self.assertEqual(result['details'][2]['base'], 'UNKNOWN_AUDIT_OMITS_DIR_FD')
            self.assertNotIn('SYNTHETIC_BODY_NOT_TO_READ', r.stdout)
            self.assertNotIn('SYNTHETIC_SECRET_NOT_TO_READ', r.stdout)

    def test_diagnostic_limits_and_network_arguments_are_omitted(self):
        boundary = Boundary('/tmp', ())
        with self.assertRaises(BoundaryViolation):
            boundary.audit('socket.connect', ('SYNTHETIC_UNEXPORTED_NETWORK_BODY',))
        self.assertEqual(boundary.denial_details[0], {'reason': 'socket.connect', 'audit_event': 'socket.connect'})
        for _ in range(300): boundary.record_denial('synthetic refusal', requested='x' * 5000)
        self.assertEqual(len(boundary.denial_details), 256)
        self.assertTrue(boundary.diagnostics_truncated)
        self.assertLessEqual(len(boundary.denial_details[1]['requested_path']), 4096)

if __name__ == '__main__': unittest.main()
