"""Whole Source reconstruction and refusal before output; no production import."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_RUN73_Source_only',
    ROOT / 'tools/source_build/owned_v2/rebuild_RUN73.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class SourceContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = b.make_plan(ROOT)

    def fixture(self, parent):
        clone = parent / 'public-Source-only'
        clone.mkdir()
        for name in self.plan['required_paths']:
            target = clone / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        return clone

    def test_full_original_profile_native_and_R7_identities(self):
        summary = self.plan['summary']
        self.assertEqual(summary['profile']['sha256'],
            '806d09bedacb331b88c26691317b6170e2d7c2c9725e15572685798a143ba127')
        self.assertEqual(summary['index']['sha256'],
            '5341349e4c6d45acaa9ed9d82d5b4de97213e6ad4de3d682319c07c2ef34dc9b')
        self.assertEqual((summary['source_count'], summary['override_sources'],
                          summary['same_Git_sources']), (101, 5, 96))
        self.assertFalse(summary['runtime_GO'])
        self.assertFalse(summary['new_grant'])

    def test_create_only_reconstruction_and_original_loaded_false(self):
        with tempfile.TemporaryDirectory(prefix='qf-RUN73-contract-') as directory:
            output = Path(directory).resolve() / 'absent'
            result = b.rebuild(ROOT, output)
            self.assertTrue(result['original_profile_verify_loaded_false'])
            for name, raw in self.plan['files'].items():
                self.assertEqual((output / name).read_bytes(), raw)
            self.assertFalse((output / '09_configs').exists())
            self.assertFalse((output / '14_ledgers').exists())

    def test_existing_output_is_preserved(self):
        with tempfile.TemporaryDirectory(prefix='qf-RUN73-existing-') as directory:
            output = Path(directory).resolve()
            marker = output / 'preserve'
            marker.write_bytes(b'held original')
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, output)
            self.assertEqual(marker.read_bytes(), b'held original')
            self.assertEqual(list(output.iterdir()), [marker])

    def mutate_then_refuse(self, member, mutation):
        with tempfile.TemporaryDirectory(prefix='qf-RUN73-negative-') as directory:
            parent = Path(directory).resolve()
            clone = self.fixture(parent)
            mutation(clone / member)
            output = parent / 'must-not-exist'
            with self.assertRaises((ValueError, FileNotFoundError)):
                b.rebuild(clone, output)
            self.assertFalse(output.exists())

    def test_changed_override_refuses_before_output(self):
        member = self.plan['forward']['overrides']['research_deterministic_grant.py']['path']
        self.mutate_then_refuse(member, lambda p: p.write_bytes(p.read_bytes() + b'\n'))

    def test_changed_historical_baseline_refuses_before_output(self):
        self.mutate_then_refuse('runtime/hub/research_deterministic_grant.py',
                               lambda p: p.write_bytes(p.read_bytes() + b'\n'))

    def test_profile_drift_refuses_before_output(self):
        self.mutate_then_refuse('evidence/run73/RUN-profile.original.json',
                               lambda p: p.write_bytes(p.read_bytes() + b' '))

    def test_missing_native_owner_refuses_before_output(self):
        self.mutate_then_refuse('evidence/run73/Native-owners.original.json', lambda p: p.unlink())

    def test_equal_bytes_symlink_refuses_before_output(self):
        def replace_with_alias(path):
            alias = path.with_name('equal-bytes-public-fixture')
            alias.write_bytes(path.read_bytes())
            path.unlink()
            path.symlink_to(alias)
        member = self.plan['forward']['overrides']['research_deterministic_grant.py']['path']
        self.mutate_then_refuse(member, replace_with_alias)


if __name__ == '__main__':
    unittest.main()
