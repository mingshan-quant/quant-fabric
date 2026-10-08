"""Exact CRT-C1 and adjacent controls only; synthetic roots, no runtime actors."""
import argparse
import errno
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = None


class Cases(unittest.TestCase):
    def setUp(self):
        self.n = SPEC
        self.temp = tempfile.TemporaryDirectory(prefix='qf-crt-c1-offline-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.parent = self.root / self.n.PARENT
        self.parent.mkdir(parents=True, mode=0o700)
        self.members = {'source/synthetic.py': b'# isolated CRT-C1 fixture\n'}
        self.pins = {k: self.n.sha(v) for k, v in self.members.items()}
        self.expected = self.n.parent_identity(self.parent)

    def stage(self):
        return self.n.stage(self.root, self.members, self.pins, self.expected)

    def journal(self):
        journals = list(self.parent.glob('.cost-ns-journal-*'))
        self.assertEqual(len(journals), 1)
        return journals[0]

    def terminal(self):
        return self.n.decode((self.journal() / 'HELD.json').read_bytes())

    def assert_unknown_preserved(self, error_type, target_present):
        journal = self.journal()
        record = self.terminal()
        self.assertEqual(record['state'], 'UNKNOWN')
        self.assertEqual(record['error_type'], error_type)
        self.assertFalse(record['automatic_retry'])
        self.assertEqual((self.parent / self.n.TARGET).exists(), target_present)
        observed = self.n.inspect(self.root, journal.name)
        self.assertEqual(observed['state'], 'UNKNOWN')
        self.assertFalse(observed['automatic_retry'])
        if target_present:
            self.assertEqual((self.parent / self.n.TARGET / 'source/synthetic.py').read_bytes(), self.members['source/synthetic.py'])

    def test_exact_postrename_pre_return_preserves_primary_unknown(self):
        n = self.n; original = n.no_replace
        cancel = KeyboardInterrupt('CRT_C1_POST_RENAME_PRE_RETURN')
        def interrupt(source, target):
            original(source, target)
            raise cancel
        with patch.object(n, 'no_replace', side_effect=interrupt) as rename:
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.stage()
            self.assertIs(caught.exception, cancel)
            self.assertEqual(rename.call_count, 1)
        self.assert_unknown_preserved('KeyboardInterrupt', True)
        self.assertFalse((self.journal() / 'body').exists())
        self.assertFalse((self.journal() / 'COMMITTED.json').exists())

    def test_prepublication_validation_is_held_without_rename(self):
        failure = ValueError('SYNTHETIC_PREPUBLICATION_VALIDATION')
        with patch.object(self.n, 'inventory', side_effect=failure), patch.object(self.n, 'no_replace') as rename:
            with self.assertRaises(ValueError) as caught:
                self.stage()
            self.assertIs(caught.exception, failure)
            rename.assert_not_called()
        self.assertEqual(self.terminal()['state'], 'HELD')
        self.assertFalse((self.parent / self.n.TARGET).exists())
        self.assertTrue((self.journal() / 'body/source/synthetic.py').exists())
        self.assertEqual(self.n.inspect(self.root, self.journal().name)['state'], 'HELD')

    def test_existing_target_refused_before_journal(self):
        target = self.parent / self.n.TARGET; target.mkdir()
        before = target.stat()
        with patch.object(self.n, 'no_replace') as rename:
            with self.assertRaisesRegex(ValueError, 'target_not_absent'):
                self.stage()
            rename.assert_not_called()
        self.assertEqual(target.stat().st_ino, before.st_ino)
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(list(self.parent.glob('.cost-ns-journal-*')), [])

    def test_postpublication_commit_failure_unknown(self):
        n = self.n; original = n.durable
        failure = OSError('SYNTHETIC_COMMIT_WRITE_FAILURE')
        def fail(path, raw):
            if path.name == 'COMMITTED.json':
                raise failure
            return original(path, raw)
        with patch.object(n, 'durable', side_effect=fail):
            with self.assertRaises(OSError) as caught:
                self.stage()
            self.assertIs(caught.exception, failure)
        self.assert_unknown_preserved('OSError', True)

    def test_ambiguous_attempt_without_target_stays_unknown(self):
        failure = OSError(errno.EIO, 'SYNTHETIC_AMBIGUOUS_RENAME')
        with patch.object(self.n, 'no_replace', side_effect=failure) as rename:
            with self.assertRaises(OSError) as caught:
                self.stage()
            self.assertIs(caught.exception, failure)
            self.assertEqual(rename.call_count, 1)
        self.assert_unknown_preserved('OSError', False)
        self.assertTrue((self.journal() / 'body/source/synthetic.py').exists())

    def test_commit_record_and_exception_terminal_remain_unknown(self):
        n = self.n; original = n.durable
        cancel = SystemExit(73)
        def fail_after_write(path, raw):
            original(path, raw)
            if path.name == 'COMMITTED.json':
                raise cancel
        with patch.object(n, 'durable', side_effect=fail_after_write):
            with self.assertRaises(SystemExit) as caught:
                self.stage()
            self.assertIs(caught.exception, cancel)
        self.assertTrue((self.journal() / 'COMMITTED.json').exists())
        self.assert_unknown_preserved('SystemExit', True)

    def test_secondary_terminal_failure_keeps_target_and_primary(self):
        n = self.n; rename = n.no_replace; durable = n.durable
        primary = KeyboardInterrupt('CRT_C1_PRIMARY')
        def interrupt(source, target):
            rename(source, target); raise primary
        def secondary(path, raw):
            if path.name == 'HELD.json':
                raise OSError('SYNTHETIC_SECONDARY_TERMINAL_FAILURE')
            return durable(path, raw)
        with patch.object(n, 'no_replace', side_effect=interrupt), patch.object(n, 'durable', side_effect=secondary):
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.stage()
            self.assertIs(caught.exception, primary)
        self.assertFalse((self.journal() / 'HELD.json').exists())
        self.assertEqual(self.n.inspect(self.root, self.journal().name)['state'], 'UNKNOWN')
        self.assertEqual((self.parent / n.TARGET / 'source/synthetic.py').read_bytes(), self.members['source/synthetic.py'])

    def test_normal_custody_success_unchanged(self):
        result = self.stage()
        self.assertEqual(result['state'], 'STAGED_NOT_ACCEPTED')
        self.assertFalse(result['activation'])
        self.assertEqual(self.n.inspect(self.root, result['journal']), result)
        self.assertFalse((self.journal() / 'HELD.json').exists())

    def test_uncertain_commit_cannot_retire(self):
        n = self.n; original = n.durable
        def fail_after_write(path, raw):
            original(path, raw)
            if path.name == 'COMMITTED.json':
                raise KeyboardInterrupt('SYNTHETIC_UNCONFIRMED_COMMIT')
        with patch.object(n, 'durable', side_effect=fail_after_write):
            with self.assertRaises(KeyboardInterrupt):
                self.stage()
        journal = self.journal()
        with self.assertRaisesRegex(ValueError, 'terminal_uncertainty_no_retirement'):
            n.retire(self.root, journal.name)
        self.assertFalse((journal / 'RETIRE_INTENT.json').exists())
        self.assertFalse((journal / 'retired').exists())
        self.assertTrue((self.parent / n.TARGET / 'source/synthetic.py').exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--installer', required=True, type=Path)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('bounded_crt_c1_candidate', args.installer)
    SPEC = importlib.util.module_from_spec(spec); spec.loader.exec_module(SPEC)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Cases)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
