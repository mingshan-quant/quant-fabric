"""Source drift and fixture/authority distinction; no operator execution."""
from pathlib import Path
import hashlib
import importlib.util
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('R11_Source_contract', ROOT/'tools/validate_daemon_r11_source.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)


class SourceBoundary(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='R11-Source-input-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        value = json.loads((ROOT/V.FORWARD).read_bytes())
        names = {V.FORWARD, 'tools/validate_combined341_source.py',
                 'tools/root_ops/original_daemon/Root_original_daemon_controlled_adoption.Source.py',
                 value['old_combined341_forward']['path']}
        names.update(r['path'] for r in value['refs'].values())
        for name in names:
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, path)

    def test_finite_source_is_candidate_and_old_operator_remains_hold(self):
        result = V.validate(self.root)
        self.assertFalse(result['runtime_GO'])
        self.assertEqual(result['old_831b'], 'HISTORICAL_HOLD')
        self.assertEqual(result['fixture_methods'], 21)

    def test_operator_byte_drift_refused(self):
        path = self.root/'tools/root_ops/original_daemon/Root_R11_forward_unstarted_candidate.Source.py'
        path.write_bytes(path.read_bytes() + b'\n')
        with self.assertRaises(ValueError):
            V.validate(self.root)

    def test_history_or_runtime_go_cannot_be_relabelled_after_manifest_repin(self):
        path = self.root/V.FORWARD
        original = path.read_bytes()
        for field, data in (('runtime_GO', True), ('old_831b_disposition', 'CURRENT_ADOPTED')):
            value = json.loads(original)
            value[field] = data
            raw = json.dumps(value).encode()
            path.write_bytes(raw)
            with patch.object(V, 'FORWARD_SHA', hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(ValueError):
                    V.validate(self.root)
        path.write_bytes(original)

    def test_historical_example_cannot_become_fresh_root_proof_after_repin(self):
        path = self.root/V.FORWARD
        value = json.loads(path.read_bytes())
        ref = value['refs']['historical_unit_example']
        fixture = self.root/ref['path']
        example = json.loads(fixture.read_bytes())
        example['not_fresh_Root_authority_or_adoption'] = False
        raw = json.dumps(example).encode()
        fixture.write_bytes(raw)
        ref.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        forward = json.dumps(value).encode()
        path.write_bytes(forward)
        with patch.object(V, 'FORWARD_SHA', hashlib.sha256(forward).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'FIXTURE_NOT_ROOT_PROOF'):
                V.validate(self.root)


if __name__ == '__main__':
    unittest.main()
