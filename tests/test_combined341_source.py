"""Current Source reconstruction and drift negatives; no production invocation."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class Combined341(unittest.TestCase):
    def setUp(self):
        self.contract = load(ROOT/'tools/validate_combined341_source.py', 'combined341_contract_test')
        self.builder = load(ROOT/'tools/source_build/owned_v2/rebuild_combined341_RUN101.py', 'combined341_builder_test')
        self.temp = tempfile.TemporaryDirectory(prefix='combined341-Source-test-')
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name).resolve()

    def snapshot(self, root):
        return {str(p.relative_to(root)): (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
                for p in root.rglob('*') if p.is_file()}

    def fixture(self):
        current = self.contract.forward_map(ROOT)
        names = {self.contract.FORWARD, 'tools/validate_combined341_source.py',
            'tools/source_build/owned_v2/rebuild_A3_RUN101.py',
            'tools/source_build/owned_v2/original/prepare_final197_shared95_Source_only_r1.py',
            'runtime/api/main.py', 'runtime/hub/OWNED_V2_STRATEGY_BUILD_FACTS.json'}
        names.update('runtime/hub/' + n for n in current['run']['files'])
        names.update(self.contract.runtime_member(n) for n in current['run']['files'])
        names.update(v['path'] for v in current['refs'].values())
        names.update(v['target'] for v in current['value']['programs'] + current['value']['operational_Source'])
        names.add('tools/root_ops/original_daemon/historical/R10_hook_unadopted.Source.py')
        names.add(current['value']['parent_A3_forward']['path'])
        a3 = json.loads((ROOT/current['value']['parent_A3_forward']['path']).read_bytes())
        names.add(a3['refs']['root_build']['path'])
        target = self.work/'input'
        for name in names:
            path = target/name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, path)
        return target

    def test_actual_two_rebuilds_have_identical118_outputs(self):
        first, second = self.work/'first', self.work/'second'
        value = self.builder.rebuild(ROOT, first)
        self.assertEqual(value, self.builder.rebuild(ROOT, second))
        self.assertEqual(self.snapshot(first), self.snapshot(second))
        self.assertEqual(len(self.snapshot(first)), 118)
        self.assertEqual(value['RUN_sources'], 101)
        self.assertEqual(value['Native_sources'], 10)
        self.assertFalse(value['runtime_GO'])

    def test_current_source_profile_API_or_index_drift_refuses_before_output(self):
        fixture = self.fixture()
        for i, name in enumerate((self.contract.runtime_member('research_deterministic_grant.py'),
            'runtime/api/main.py', 'evidence/owned-v2-combined341/RUN-profile.original.json',
            'evidence/owned-v2-combined341/RUN-index.original.json')):
            path = fixture/name
            raw = path.read_bytes()
            path.write_bytes(raw + b'\n')
            output = self.work/('refused' + str(i))
            try:
                with self.assertRaises(ValueError):
                    self.builder.rebuild(fixture, output)
                self.assertFalse(output.exists())
            finally:
                path.write_bytes(raw)

    def test_source_map_rejects_authority_or_parent_relabelling(self):
        value = json.loads((ROOT/self.contract.FORWARD).read_bytes())
        changes = (lambda d: d.__setitem__('runtime_GO', True),
                   lambda d: d.__setitem__('changed_Root_vs_A3', 3),
                   lambda d: d['programs'][0]['parent'].__setitem__('sha256', '0'*64),
                   lambda d: d['programs'].append(d['programs'][0]))
        old = self.contract.checked
        for change in changes:
            current = json.loads(json.dumps(value))
            change(current)
            raw = json.dumps(current).encode()
            def reader(root, name, expected=None):
                return raw if name == self.contract.FORWARD else old(root, name, expected)
            with patch.object(self.contract, 'checked', side_effect=reader), \
                 patch.object(self.contract, 'FORWARD_SHA', hashlib.sha256(raw).hexdigest()):
                with self.assertRaises((ValueError, KeyError)):
                    self.contract.forward_map(ROOT)

    def test_create_only_and_no_repository_output(self):
        existing = self.work/'existing'
        existing.mkdir()
        marker = existing/'retain'
        marker.write_bytes(b'unchanged')
        with self.assertRaisesRegex(ValueError, 'CREATE_ONLY_OUTPUT'):
            self.builder.rebuild(ROOT, existing)
        self.assertEqual(marker.read_bytes(), b'unchanged')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_OUTSIDE_REPOSITORY'):
            self.builder.rebuild(ROOT, ROOT/'must-not-create-combined341')
        self.assertFalse((ROOT/'must-not-create-combined341').exists())


if __name__ == '__main__':
    unittest.main()
