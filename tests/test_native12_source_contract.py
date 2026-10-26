"""Custody and create-only reconstruction regressions; no business imports."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_native12_source_builder',
    ROOT / 'tools/source_build/owned_v2/rebuild_native12_c298.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


class NativeSourceContract(unittest.TestCase):
    def test_exact_original_content_address_and_fourteen_outputs(self):
        plan = b.make_plan(ROOT)
        self.assertEqual(plan['summary']['source_directory'],
            '11_packages/research_supply/issuer-source-c2982e605555cb1fd6e6fec3df0bae3ea88e145929fbd28a613d97b64b537e76/runtime')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / 'new-native-source'
            b.rebuild(ROOT, output)
            actual = {str(p.relative_to(output)): p.read_bytes()
                      for p in output.rglob('*') if p.is_file()}
            self.assertEqual(actual, plan['files'])
            self.assertEqual(len(actual), 14)
            self.assertFalse(any(p.startswith(('09_configs/', '14_ledgers/', '15_hub_acceptance/'))
                                 for p in actual))
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(ROOT, output)

    def fixture(self, path):
        plan = b.make_plan(ROOT)
        for name in plan['required_paths']:
            target = path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b.required_bytes(ROOT,name))
        return plan

    def test_each_input_whole_hash_refuses_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            plan = self.fixture(root)
            for name in plan['required_paths']:
                with self.subTest(name=name):
                    path = root / name
                    raw = path.read_bytes()
                    path.write_bytes(raw + b'\n')
                    with self.assertRaisesRegex(ValueError, 'WHOLE_SOURCE'):
                        b.make_plan(root)
                    path.write_bytes(raw)

    def test_physical_parent_and_source_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            root = parent / 'source'
            root.mkdir()
            plan = self.fixture(root)
            name = plan['forward']['members']['research_daily_envelope_v1.py']['path']
            path = root / name
            raw = path.read_bytes()
            original = parent / 'external.py'
            original.write_bytes(raw)
            path.unlink()
            path.symlink_to(original)
            with self.assertRaisesRegex(ValueError, 'PHYSICAL_BOUNDED_SOURCE'):
                b.make_plan(root)
            path.unlink()
            path.write_bytes(raw)
            link = parent / 'alias'
            link.symlink_to(parent, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(root, link / 'out')
            with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_EXTERNAL_OUTPUT'):
                b.rebuild(root, root / 'out')


if __name__ == '__main__':
    unittest.main()
