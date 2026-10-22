"""R25 frozen Source reconstruction and negative custody checks; no business IO."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_R25_Source',
    ROOT / 'tools/source_build/owned_v2/rebuild_RUN102_R25.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class R25Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = b.make_plan(ROOT)

    def fixture(self, parent):
        clone = parent / 'Source-only-fixture'
        clone.mkdir()
        for name in self.plan['required_paths']:
            p = clone / name
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, p)
        return clone

    def test_exact_original102_profile_index_and_sources(self):
        s = self.plan['summary']
        self.assertEqual((s['source_count'], s['replacements'], s['new_helpers'],
                          s['same_RUN73_sources']), (102, 6, 1, 95))
        self.assertEqual(s['profile']['sha256'],
            'a194925f4e51f49d7ecb12670e7c95c39f7c2afaee39ece4def7c89fbfe13349')
        self.assertEqual(s['index']['sha256'],
            'b3797936ee1911f986abcd0d98d7598eacb87910c9d3dda800d4ffa9ed9b6716')
        self.assertEqual(s['source_bytes'], 2144769)
        self.assertFalse(s['runtime_GO'])
        self.assertFalse(s['new_grant'])

    def test_two_independent_outputs_equal_every_frozen_byte(self):
        with tempfile.TemporaryDirectory(prefix='qf-R25-build-') as directory:
            parent = Path(directory).resolve()
            left, right = parent / 'first', parent / 'second'
            a, z = b.rebuild(ROOT, left), b.rebuild(ROOT, right)
            self.assertEqual(a, z)
            self.assertTrue(a['original_profile_verify_loaded_false'])
            for name, frozen in self.plan['files'].items():
                self.assertEqual((left / name).read_bytes(), frozen)
                self.assertEqual((right / name).read_bytes(), frozen)
            self.assertEqual({str(p.relative_to(left)) for p in left.rglob('*') if p.is_file()},
                             {str(p.relative_to(right)) for p in right.rglob('*') if p.is_file()})

    def test_original121_file_RUN73_rebuild_is_preserved(self):
        ref = self.plan['forward']['base73_builder']
        spec = importlib.util.spec_from_file_location('_old_RUN73_Source', ROOT / ref['path'])
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        plan = old.make_plan(ROOT)
        with tempfile.TemporaryDirectory(prefix='qf-R25-old-') as directory:
            output = Path(directory).resolve() / 'old-RUN73'
            result = old.rebuild(ROOT, output)
            self.assertTrue(result['original_profile_verify_loaded_false'])
            self.assertEqual(sum(p.is_file() for p in output.rglob('*')), 121)
            for name, raw in plan['files'].items():
                self.assertEqual((output / name).read_bytes(), raw)

    def mutate_and_refuse(self, member, mutation):
        with tempfile.TemporaryDirectory(prefix='qf-R25-negative-') as directory:
            parent = Path(directory).resolve()
            clone = self.fixture(parent)
            mutation(clone / member)
            output = parent / 'not-created'
            with self.assertRaises((ValueError, FileNotFoundError)):
                b.rebuild(clone, output)
            self.assertFalse(output.exists())

    def test_delta_drift_refuses_before_output(self):
        member = self.plan['forward']['deltas']['safe_task_ingestion.py']['path']
        self.mutate_and_refuse(member, lambda p: p.write_bytes(p.read_bytes() + b'\n'))

    def test_new_helper_missing_refuses_before_output(self):
        member = self.plan['forward']['deltas']['research_expired_unemitted.py']['path']
        self.mutate_and_refuse(member, lambda p: p.unlink())

    def test_native_owner_drift_refuses_before_output(self):
        self.mutate_and_refuse('evidence/R25/Native-owners.original.json',
                               lambda p: p.write_bytes(p.read_bytes() + b' '))

    def test_no_task_scope_or_ledger_outputs(self):
        self.assertFalse(any(n.startswith(('09_configs/', '14_ledgers/', '15_hub_acceptance/'))
                             for n in self.plan['files']))
        self.assertTrue(self.plan['forward']['Task_Scope_or_ledger_copied'] is False)

    def test_existing_output_is_not_changed(self):
        with tempfile.TemporaryDirectory(prefix='qf-R25-existing-') as directory:
            output = Path(directory).resolve()
            marker = output / 'held'
            marker.write_bytes(b'preserve')
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, output)
            self.assertEqual(list(output.iterdir()), [marker])
            self.assertEqual(marker.read_bytes(), b'preserve')


if __name__ == '__main__':
    unittest.main()
