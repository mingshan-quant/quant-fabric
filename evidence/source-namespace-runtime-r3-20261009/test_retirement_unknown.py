"""CRT-R2-F1 exact retirement boundary and nearby controls; retain fixtures."""
import argparse
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

N = None
FIXTURE_ROOT = None


class Cases(unittest.TestCase):
    def setUp(self):
        self.n = N
        if FIXTURE_ROOT is None:
            temporary = tempfile.TemporaryDirectory(prefix='qf-retire-unknown-')
            self.addCleanup(temporary.cleanup)
            self.root = Path(temporary.name)
        else:
            self.root = FIXTURE_ROOT / self._testMethodName
            self.root.mkdir(exist_ok=False)
        self.parent = self.root / self.n.PARENT
        self.parent.mkdir(parents=True, mode=0o700)
        (self.root / '09_configs').mkdir()
        (self.root / '09_configs/research_programs_v1.json').write_bytes(b'{"development_supply":{}}\n')
        self.members = {'source/synthetic.py': b'# synthetic CRT-R2-F1 only\n'}
        self.pins = {k: self.n.sha(v) for k, v in self.members.items()}
        result = self.n.stage(self.root, self.members, self.pins, self.n.parent_identity(self.parent))
        self.journal = self.parent / result['journal']

    def inspect(self):
        return self.n.inspect(self.root, self.journal.name)

    def originals(self):
        return {p.relative_to(self.journal).as_posix(): (self.n.sha(p.read_bytes()), self.n.file_state(p.stat()))
                for p in self.journal.rglob('*') if p.is_file()}

    def assert_quarantine_preserved(self):
        self.assertFalse((self.parent / self.n.TARGET).exists())
        self.assertEqual((self.journal / 'retired/source/synthetic.py').read_bytes(), self.members['source/synthetic.py'])

    def test_exact_after_retired_write_exception_is_unknown(self):
        n = self.n; original = n.durable
        primary = OSError('SYNTHETIC_AFTER_RETIRED_WRITE')
        def fault(path, raw):
            original(path, raw)
            if path.name == 'RETIRED.json':
                raise primary
        with patch.object(n, 'durable', side_effect=fault), patch.object(n, 'no_replace', wraps=n.no_replace) as rename:
            with self.assertRaises(OSError) as caught:
                n.retire(self.root, self.journal.name)
            self.assertIs(caught.exception, primary)
            self.assertEqual(rename.call_count, 1)
        self.assertTrue((self.journal / 'RETIRED.json').exists())
        self.assertEqual(n.decode((self.journal / 'RETIRE_UNKNOWN.json').read_bytes())['state'], 'UNKNOWN')
        before = self.originals()
        with patch.object(n, 'no_replace') as rename:
            result = self.inspect()
            rename.assert_not_called()
        self.assertEqual(result['state'], 'UNKNOWN')
        self.assertFalse(result['automatic_retry'])
        self.assertFalse(result['activation'])
        self.assertEqual(self.originals(), before)
        self.assert_quarantine_preserved()

    def test_before_retired_write_unknown_without_success_record(self):
        n = self.n; original = n.durable
        primary = KeyboardInterrupt('SYNTHETIC_BEFORE_RETIRED_WRITE')
        def fault(path, raw):
            if path.name == 'RETIRED.json':
                raise primary
            return original(path, raw)
        with patch.object(n, 'durable', side_effect=fault):
            with self.assertRaises(KeyboardInterrupt) as caught:
                n.retire(self.root, self.journal.name)
            self.assertIs(caught.exception, primary)
        self.assertFalse((self.journal / 'RETIRED.json').exists())
        before = self.originals()
        self.assertEqual(self.inspect()['state'], 'UNKNOWN')
        self.assertEqual(self.originals(), before)
        self.assert_quarantine_preserved()

    def test_normal_retirement_without_unknown_unchanged(self):
        result = self.n.retire(self.root, self.journal.name)
        self.assertEqual(result['state'], 'RETIRED_CUSTODY_ONLY')
        self.assertFalse((self.journal / 'RETIRE_UNKNOWN.json').exists())
        before = self.originals()
        self.assertEqual(self.inspect(), result)
        self.assertEqual(self.originals(), before)
        self.assert_quarantine_preserved()

    def test_malformed_unknown_record_fails_closed_before_retired(self):
        self.n.retire(self.root, self.journal.name)
        raw = b'{"state":UNFINISHED'
        (self.journal / 'RETIRE_UNKNOWN.json').write_bytes(raw)
        before = self.originals()
        with self.assertRaises(ValueError):
            self.inspect()
        self.assertEqual((self.journal / 'RETIRE_UNKNOWN.json').read_bytes(), raw)
        self.assertEqual(self.originals(), before)
        self.assert_quarantine_preserved()

    def test_wrong_shape_unknown_record_fails_closed(self):
        self.n.retire(self.root, self.journal.name)
        for raw in (b'[]', b'{"state":"RETIRED_CUSTODY_ONLY"}'):
            (self.journal / 'RETIRE_UNKNOWN.json').write_bytes(raw)
            before = self.originals()
            with self.assertRaises(ValueError):
                self.inspect()
            self.assertEqual(self.originals(), before)
        self.assert_quarantine_preserved()

    def test_dangling_unknown_symlink_cannot_hide_uncertainty(self):
        self.n.retire(self.root, self.journal.name)
        link = self.journal / 'RETIRE_UNKNOWN.json'
        link.symlink_to(self.root / 'NONEXISTENT_SYNTHETIC_RECORD')
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.inspect()
        self.assertTrue(link.is_symlink())
        self.assertTrue((self.journal / 'RETIRED.json').exists())
        self.assert_quarantine_preserved()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--installer', required=True, type=Path)
    parser.add_argument('--fixtures', type=Path)
    args = parser.parse_args()
    if args.fixtures is not None:
        if not args.fixtures.is_absolute():
            raise ValueError('absolute_synthetic_fixture_directory_required')
        args.fixtures.mkdir(parents=True, exist_ok=False)
        FIXTURE_ROOT = args.fixtures
    spec = importlib.util.spec_from_file_location('fixed_retirement_candidate', args.installer)
    N = importlib.util.module_from_spec(spec); spec.loader.exec_module(N)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    raise SystemExit(0 if result.wasSuccessful() else 1)
