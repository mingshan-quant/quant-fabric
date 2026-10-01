"""Local recovery failure injection; no service or network calls."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).with_name('run_versioned_probe_r9.py')
spec = importlib.util.spec_from_file_location('probe', PATH)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Services:
    UNITS = ['cron', 'daemon', 'api', 'tls']

    def __init__(self, mode='healthy'):
        self.mode, self.calls = mode, []

    def systemctl(self, action, *args, timeout):
        self.calls.append((action, args))
        if action == 'start':
            if self.mode in ('start_timeout', 'start_timeout_but_active'):
                raise subprocess.TimeoutExpired(['systemctl', 'start'], timeout)
            return ''
        if self.mode == 'read_error' and args[0] == 'daemon':
            raise subprocess.CalledProcessError(1, ['systemctl', 'show'])
        if self.mode == 'start_timeout' and args[0] != 'api':
            return 'ActiveState=inactive\nMainPID=0\n'
        if self.mode == 'malformed':
            return 'ActiveState=active\nMainPID=not-a-pid\n'
        return 'ActiveState=active\nMainPID=100\n'


class Recovery(unittest.TestCase):
    def run_case(self, mode='healthy', change=False, missing=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / 'source.py'
            original.write_bytes(b'original')
            protected = {str(original): probe.sha(original)}
            if change:
                original.write_bytes(b'changed')
            if missing:
                original.unlink()
            helper = Services(mode)
            record, receipt = probe.restore_baseline(helper, protected, None, root)
            self.assertEqual(json.loads((root / 'restoration.json').read_text()), record)
            self.assertIsNone(receipt['error'])
            self.assertEqual(len(helper.calls), 5)
            self.assertEqual(helper.calls[0], ('start', tuple(reversed(helper.UNITS))))
            return record

    def test_restored(self):
        self.assertEqual(self.run_case()['status'], 'BASELINE_RESTORED')

    def test_start_partial(self):
        value = self.run_case('start_timeout')
        self.assertEqual(value['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(len(value['services']), 4)
        self.assertEqual(value['restoration_errors'][0]['stage'], 'service_start')

    def test_read_error_unknown(self):
        value = self.run_case('read_error')
        self.assertEqual(value['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(value['services']['daemon']['ActiveState'], 'UNKNOWN')
        self.assertEqual(value['services']['tls']['ActiveState'], 'active')

    def test_timeout_but_readback_healthy(self):
        value = self.run_case('start_timeout_but_active')
        self.assertEqual(value['status'], 'BASELINE_RESTORED')
        self.assertEqual(len(value['restoration_errors']), 1)

    def test_malformed_state(self):
        self.assertEqual(self.run_case('malformed')['status'], 'RECOVERY_REQUIRED')

    def test_changed_identity(self):
        self.assertFalse(self.run_case(change=True)['production_bytes_unchanged'])

    def test_missing_identity(self):
        value = self.run_case(missing=True)
        self.assertEqual(value['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(value['restoration_errors'][0]['stage'], 'protected_readback')

    def test_failed_receipt_uses_existing_stderr(self):
        output = io.StringIO()
        with patch.object(probe, 'save', side_effect=OSError('disk full')):
            with contextlib.redirect_stderr(output):
                record, receipt = probe.restore_baseline(Services('read_error'), {}, None, Path('/not-written'))
        self.assertEqual(record['status'], 'RECOVERY_REQUIRED')
        self.assertEqual(receipt['error']['type'], 'OSError')
        event = json.loads(output.getvalue())
        self.assertEqual(event['value'], record)

    def test_summary_failure_is_not_printed_as_qualified(self):
        output, error_output = io.StringIO(), io.StringIO()
        with patch.object(probe, 'save', side_effect=OSError('disk full')):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error_output):
                receipt = probe.finish_summary(Path('/not-written/summary.json'),
                    {'status': 'REPLAY_QUALIFIED_NOT_DEPLOYED'})
        self.assertEqual(json.loads(output.getvalue())['status'], 'SUMMARY_RECEIPT_FAILED')
        self.assertEqual(receipt['error']['type'], 'OSError')


if __name__ == '__main__':
    unittest.main(verbosity=2)
