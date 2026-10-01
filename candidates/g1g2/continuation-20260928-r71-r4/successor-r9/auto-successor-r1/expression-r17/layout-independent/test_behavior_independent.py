"""Bounded structural identity checks; no execution/economic computations."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fresh_behavior_identity_candidate import behavior_dsl, fresh_duplicate, _key
from fresh_behavior_identity_preimage import behavior_dsl as old
from test_behavior_arithmetic_candidate import contract

spec = importlib.util.spec_from_file_location('behavior_validator', ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py')
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
BASE = json.loads((ROOT/'layout-independent/actual_capture.json').read_bytes())['derived_contract']

def legal(version, transform):
    c = copy.deepcopy(BASE)
    c['schema_version'] = version
    c['features'] = [{'name': 'a', 'source': {'kind': 'candle', 'column': 'close', 'lag_buckets': 1}, 'transforms': [transform]}]
    c['signals'] = {k: {'op': 'gt', 'feature': 'a', 'value': 0} for k in c['signals']}
    return D.validate_execution_contract(c)

class Independent(unittest.TestCase):
    def test_legal_legacy_numeric_outputs_and_upgrade(self):
        transforms = [{'op': 'abs'}, {'op': 'clip', 'lower': 0}, {'op': 'log'},
            {'op': 'difference', 'periods': 2}, {'op': 'pct_change', 'periods': 2},
            {'op': 'rolling_mean', 'window': 4}, {'op': 'rolling_std', 'window': 4},
            {'op': 'rolling_z', 'window': 4}, {'op': 'multiply', 'value': 2.5}]
        for version in ('deterministic_hypothesis_dsl_v1', 'deterministic_hypothesis_dsl_v2'):
            for t in transforms:
                with self.subTest(version=version, transform=t):
                    c = legal(version, t)
                    self.assertEqual(_key(old(c)), _key(behavior_dsl(c)))
                    if version.endswith('v2'):
                        upgraded = copy.deepcopy(c)
                        upgraded['schema_version'] = 'deterministic_hypothesis_dsl_v3'
                        D.validate_execution_contract(upgraded)
                        self.assertTrue(fresh_duplicate(upgraded, {_key(old(c))}, visible_publication=False))

    def test_legal_legacy_numeric_string_preserved(self):
        for version in ('deterministic_hypothesis_dsl_v1', 'deterministic_hypothesis_dsl_v2'):
            with self.subTest(version=version):
                c = legal(version, {'op': 'multiply', 'value': '2.5'})
                expected = old(c)
                self.assertEqual(expected, behavior_dsl(c))

    def test_feature_binding_renaming_and_formula_distinctions(self):
        c = contract()
        identities = set()
        for op in ('add', 'subtract', 'multiply', 'divide'):
            for operand in ('a', 'b'):
                v = copy.deepcopy(c)
                v['features'][2]['transforms'] = [{'op': op, 'feature': operand}]
                if op == 'divide':
                    v['features'][2]['transforms'][0]['zero_denominator_policy'] = 'propagate_missing_no_fill'
                key = _key(behavior_dsl(v))
                self.assertNotIn(key, identities)
                identities.add(key)
                renamed = copy.deepcopy(v)
                mapping = {'a': 'x', 'b': 'y', 'c': 'z'}
                for row in renamed['features']:
                    row['name'] = mapping[row['name']]
                    if 'feature' in row['source']:
                        row['source']['feature'] = mapping[row['source']['feature']]
                    for t in row['transforms']:
                        if 'feature' in t:
                            t['feature'] = mapping[t['feature']]
                renamed['signals']['enter_long']['feature'] = 'z'
                self.assertEqual(key, _key(behavior_dsl(renamed)))

    def test_fail_closed_operand_policy_unknown_future(self):
        variants = [({'op': 'power', 'value': 2}, 'unsupported_transform'),
            ({'op': 'add'}, 'ambiguous'),
            ({'op': 'subtract', 'feature': 'b', 'value': 2}, 'ambiguous'),
            ({'op': 'add', 'feature': 'c'}, 'not_prior'),
            ({'op': 'divide', 'feature': 'b'}, 'division_policy'),
            ({'op': 'divide', 'feature': 'b', 'zero_denominator_policy': 'fill_zero'}, 'division_policy'),
            ({'op': 'add', 'value': float('inf')}, 'nonfinite'),
            ({'op': 'add', 'value': True}, 'nonfinite')]
        for t, error in variants:
            with self.subTest(transform=t):
                c = contract()
                c['features'][2]['transforms'] = [t]
                with self.assertRaisesRegex(ValueError, error):
                    behavior_dsl(c)
        c = contract('deterministic_hypothesis_dsl_v4')
        with self.assertRaisesRegex(ValueError, 'unsupported_dsl_version'):
            behavior_dsl(c)

    def test_dead_arithmetic_cannot_escape_old_behavior(self):
        c = legal('deterministic_hypothesis_dsl_v2', {'op': 'abs'})
        v = copy.deepcopy(c)
        v['schema_version'] = 'deterministic_hypothesis_dsl_v3'
        v['features'].append({'name': 'unused', 'source': {'kind': 'feature', 'feature': 'a'},
            'transforms': [{'op': 'add', 'value': 1}]})
        D.validate_execution_contract(v)
        self.assertTrue(fresh_duplicate(v, {_key(old(c))}, visible_publication=False))

if __name__ == '__main__':
    unittest.main(verbosity=2)
