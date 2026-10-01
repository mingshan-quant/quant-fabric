"""Registry-history size must not disable the sole current publication."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent / 'report-efficiency'))
import test_controller_projection as fixtures

spec = importlib.util.spec_from_file_location('projection_candidate', B / 'observer_knowledge_projection.py')
new = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new)


class CardinalityTests(fixtures.ProjectionTests):
    def history(self, count):
        path = self.root / new.REGISTRY_REL
        data = json.loads(path.read_bytes())
        data['programs'] += [dict(enabled=False, path='historical-audit-' + str(i), sha256='f'*64)
                             for i in range(count)]
        self.write(new.REGISTRY_REL, data)

    def test_nine_rows_previous_failure_current_valid(self):
        self.history(8)
        with self.assertRaisesRegex(Exception, 'REGISTRY_CONTRACT'):
            fixtures.knowledge._project_selector_status(self.root, fixtures.NOW)
        result = new._project_selector_status(self.root, fixtures.NOW)
        self.assertEqual(result['payload']['program_id'], 'paired-fixture')

    def test_many_inactive_same_current_identity(self):
        baseline = new._project_selector_status(self.root, fixtures.NOW)
        self.history(100)
        self.assertEqual(baseline, new._project_selector_status(self.root, fixtures.NOW))

    def test_second_active_still_rejected(self):
        self.history(8)
        p = self.root / new.REGISTRY_REL
        v = json.loads(p.read_bytes()); v['programs'][-1]['enabled'] = True
        self.write(new.REGISTRY_REL, v)
        with self.assertRaisesRegex(Exception, 'EXACTLY_ONE_ACTIVE_PROGRAM_REQUIRED'):
            new._project_selector_status(self.root, fixtures.NOW)

    def test_malformed_disabled_row_still_rejected(self):
        self.history(8)
        p = self.root / new.REGISTRY_REL
        v = json.loads(p.read_bytes()); v['programs'][-1]['enabled'] = 'false'
        self.write(new.REGISTRY_REL, v)
        with self.assertRaisesRegex(Exception, 'REGISTRY_ENTRY_SHAPE'):
            new._project_selector_status(self.root, fixtures.NOW)

    def test_oversize_still_rejected(self):
        self.history(1000)
        with self.assertRaises(Exception):
            new._project_selector_status(self.root, fixtures.NOW)

    def test_mutated_active_source_still_rejected(self):
        self.history(8)
        self.write(self.program_rel, dict(self.program, no_real_funds=False))
        with self.assertRaisesRegex(Exception, 'PROGRAM_SPEC_HASH_MISMATCH'):
            new._project_selector_status(self.root, fixtures.NOW)


if __name__ == '__main__':
    unittest.main()
