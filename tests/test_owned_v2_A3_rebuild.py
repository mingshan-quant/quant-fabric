"""Offline exact-output and fail-closed tests; input paths stay under repo root."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = 'tools/source_build/owned_v2/rebuild_A3_RUN101.py'


def module(root):
    spec = importlib.util.spec_from_file_location('A3_Source_rebuilder_fixture', root / BUILDER)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class A3RebuildTests(unittest.TestCase):
    def setUp(self):
        self.root = ROOT.resolve(strict=True)
        self.builder = module(self.root)
        self.temp = tempfile.TemporaryDirectory(prefix='A3-source-rebuild-')
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name).resolve()

    def snapshot(self, root):
        return {str(p.relative_to(root)): (len(p.read_bytes()), hashlib.sha256(p.read_bytes()).hexdigest())
                for p in root.rglob('*') if p.is_file()}

    def input_fixture(self):
        fixture = self.work / 'input'
        parent = json.loads((self.root / 'evidence/root101-owned-v2-local10-build.original.json').read_bytes())
        names = list(self.builder.SUPPORTS) + [self.builder.ALGORITHM, 'runtime/api/main.py',
                'runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json']
        names += ['runtime/hub/' + name for name in parent['files']]
        for name in names:
            target = fixture / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / name, target)
        return fixture

    def test_two_rebuilds_match_every_frozen_A3_byte(self):
        first, second = self.work / 'first', self.work / 'second'
        receipt = self.builder.rebuild(self.root, first)
        self.assertEqual(receipt, self.builder.rebuild(self.root, second))
        self.assertEqual(self.snapshot(first), self.snapshot(second))
        self.assertEqual(receipt['source_files'], 101)
        self.assertEqual(len(self.snapshot(first)), 105)
        manifest = json.loads((first / 'SOURCE_BUILD_MANIFEST.json').read_bytes())
        self.assertEqual(receipt, manifest)
        directory = first / manifest['source_directory']
        self.assertEqual(manifest['unchanged_sources'], 98)
        self.assertEqual(set(manifest['changed']), set(self.builder.CHANGED))
        for name, expected in manifest['files'].items():
            self.assertEqual(self.builder.pin((directory / name).read_bytes()),
                             (expected['bytes'], expected['sha256']))
            self.assertEqual((directory / name).read_bytes(),
                             (self.root / 'runtime/hub' / name).read_bytes())
        self.assertEqual(self.builder.pin((first / 'SOURCE_BUILD_MANIFEST.json').read_bytes()),
                         self.builder.EXPECTED['manifest'])
        self.assertEqual(self.builder.pin((first / 'profile.json').read_bytes()),
                         self.builder.EXPECTED['profile'])
        self.assertEqual(self.builder.pin((directory.parent / 'TYPED_IMPLEMENTATION_PINS.json').read_bytes()),
                         self.builder.EXPECTED['index'])
        self.assertFalse(any(p.name == '__pycache__' for p in first.rglob('*')))

    def test_frozen_support_algorithm_API_data_and_source_drift_refused_before_output(self):
        fixture = self.input_fixture()
        cases = [self.builder.ALGORITHM,
                 'evidence/root101-owned-v2-local10-profile.original.json',
                 'runtime/hub/qf_current_eligible_p_r8.py',
                 'runtime/api/main.py', 'runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json']
        for index, name in enumerate(cases):
            with self.subTest(name=name):
                path = fixture / name
                original = path.read_bytes()
                path.write_bytes(original + b'\n')
                output = self.work / ('refused-' + str(index))
                try:
                    with self.assertRaisesRegex(ValueError, 'INPUT_WHOLE:'):
                        self.builder.rebuild(fixture, output)
                    self.assertFalse(output.exists())
                finally:
                    path.write_bytes(original)

    def test_existing_output_preserved_and_repository_output_refused(self):
        output = self.work / 'exists'
        output.mkdir()
        marker = output / 'keep'
        marker.write_bytes(b'unchanged')
        with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_OUTPUT'):
            self.builder.rebuild(self.root, output)
        self.assertEqual(marker.read_bytes(), b'unchanged')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_OUTSIDE_REPOSITORY'):
            self.builder.rebuild(self.root, self.root / 'must-not-be-created-A3-test-output')
        self.assertFalse((self.root / 'must-not-be-created-A3-test-output').exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    args, remaining = parser.parse_known_args()
    ROOT = args.root
    unittest.main(argv=[__file__] + remaining)
