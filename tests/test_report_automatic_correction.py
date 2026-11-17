"""Automatic material-change selection; no report generation or real sender."""
from pathlib import Path
import ast
import copy
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import r55_current_report_assemble as B


class AutomaticCorrection(unittest.TestCase):
    def setUp(self):
        self.ns = dict(copy=copy, closed_fact_identity=lambda v: json.dumps(v, sort_keys=True))
        exec(compile(B.AUTOMATIC_CORRECTION.read_bytes(), 'automatic-comparison', 'exec'), self.ns)
        self.changed = self.ns['_automatic_closed_fact_change']
        self.old = {'seven_dimensions': {'retrospective': {'1d': {'metrics': {
            'paired_development_receipts': dict(value=None, numerator=None, denominator=None,
                observed=0, reason='PAIRED_RECEIPT_COVERAGE_UNKNOWN',
                scope='CURRENT_REGISTERED_PAIRED_PROGRAMS_AUTHENTICATED_RECEIPT_TIME_NOT_ALL_RESEARCH')}}}}}
        self.new = copy.deepcopy(self.old)
        self.new['seven_dimensions']['retrospective']['1d']['metrics'].clear()

    def metric(self, value):
        return value['seven_dimensions']['retrospective']['1d']['metrics']['paired_development_receipts']

    def test_pure_retired_unknown_cleanup_is_not_material_and_does_not_mutate(self):
        before = copy.deepcopy((self.old, self.new))
        self.assertFalse(self.changed(self.new, self.old))
        self.assertEqual((self.old, self.new), before)

    def test_economic_cost_or_bound_g2_o1_change_remains_material(self):
        for name in ('fees', 'funding', 'net_profit', 'closed_trades', 'G2', 'O1'):
            value = copy.deepcopy(self.new)
            value[name] = {'value': '0.05', 'source': 'SYNTHETIC_BOUND_WINDOW'}
            self.assertTrue(self.changed(value, self.old), name)

    def test_known_retired_values_and_different_missing_reasons_are_not_ignored(self):
        for change in ({'value': 0}, {'numerator': 1}, {'denominator': 1}, {'observed': 1},
                       {'reason': 'MISSING_CURRENT_COST'}, {'scope': 'OTHER_SOURCE'}):
            value = copy.deepcopy(self.old)
            self.metric(value).update(change)
            self.assertTrue(self.changed(self.new, value), change)
        value = copy.deepcopy(self.old)
        self.metric(value).pop('observed')
        self.assertTrue(self.changed(self.new, value))

    def test_other_unknown_fields_still_matter(self):
        value = copy.deepcopy(self.old)
        value['seven_dimensions']['retrospective']['1d']['metrics']['fees'] = None
        self.assertTrue(self.changed(self.new, value))

    def test_builder_changes_only_comparison_not_request_validation(self):
        original = b'''import copy
def closed_fact_identity(value): return 'ORIGINAL_IDENTITY'
def _validate_request(value): return 'ORIGINAL_REQUEST'
def generate(root, *, if_changed=False, ready=None, report=None):
    if if_changed and ready and closed_fact_identity(report) == closed_fact_identity(ready[0]):
        return ready[0]
    if ready and closed_fact_identity(report) != closed_fact_identity(ready[0]):
        return 'QUEUE_EXISTING_CORRECTION'
'''
        result = B.compose_automatic_correction(original, B.AUTOMATIC_CORRECTION.read_bytes())
        functions = lambda raw: {n.name: ast.dump(n, include_attributes=False)
            for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}
        before, after = functions(original), functions(result)
        for name in ('closed_fact_identity', '_validate_request'):
            self.assertEqual(before[name], after[name])
        self.assertIn('not _automatic_closed_fact_change', result.decode())
        with self.assertRaises(ValueError):
            B.compose_automatic_correction(result, B.AUTOMATIC_CORRECTION.read_bytes())


if __name__ == '__main__':
    unittest.main()
