"""Actual R37 protocol, synthetic original authority/source, scratch only in R36."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'relay-continuation-r37'))
import test_relay37 as T
from test_runner36 import load, RUNNER

TEMPORARY_DIRECTORY = T.tempfile.TemporaryDirectory


class RunnerProtocolTests(T.ReceivingTests):
    def setUp(self):
        # Keep read-only source paths intact and relocate scratch writes only.
        def scratch(*args, **kwargs):
            kwargs['dir'] = HERE
            return TEMPORARY_DIRECTORY(*args, **kwargs)
        redirect = patch.object(T.tempfile, 'TemporaryDirectory', side_effect=scratch)
        redirect.start()
        self.addCleanup(redirect.stop)
        super().setUp()
        runner_path = self.root / '04_reports/research_settlement_runner_r36.py'
        old = self.snapshot['runner']
        ref = self.save(str(runner_path.relative_to(self.root)), RUNNER.read_bytes())
        self.snapshot['runner'] = ref
        self.snapshot['pinned_inputs'] = [ref if value == old else value
                                          for value in self.snapshot['pinned_inputs']]
        self.manifest['files'] = [ref if value == old else value for value in self.manifest['files']]
        self.freeze_snapshot()
        self.S = load(runner_path, 'actual_runner36_protocol')
        self.S.R = T.R

    def test_actual_r37_new_context_and_runner_version_report_binding(self):
        self.receive()
        report = self.root / self.config['reports'] / self.event['event_id'] / T.R.CONTINUATION
        original, ref = self.S.phase_context(self.root, self.directory, self.config, self.event, report)
        self.assertEqual(original, self.original)
        self.assertEqual(ref, self.config['runner'])
        self.assert_old_unchanged()
        self.assertFalse((self.directory / 'event.json').exists())

    def test_actual_r37_unsigned_manifest_cannot_execute_runner_helpers(self):
        self.receive()
        self.sign_fixture(valid=False)
        report = self.root / self.config['reports'] / self.event['event_id'] / T.R.CONTINUATION
        with patch.object(self.S, 'module', side_effect=AssertionError('no helper exec')):
            with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
                self.S.phase_context(self.root, self.directory, self.config, self.event, report)


if __name__ == '__main__':
    unittest.main(defaultTest='RunnerProtocolTests', verbosity=2)
