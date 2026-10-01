import copy
import unittest
from fresh_behavior_identity_candidate import behavior_dsl, fresh_duplicate, _key
from fresh_behavior_identity_preimage import behavior_dsl as old_behavior

def contract(version='deterministic_hypothesis_dsl_v3'):
    return {'schema_version':version, 'research_only':True, 'timeframe':'1h',
        'features':[
            {'name':'a','source':{'kind':'candle','column':'close','lag_buckets':1},'transforms':[]},
            {'name':'b','source':{'kind':'informative','column':'mark_close','lag_buckets':1},'transforms':[]},
            {'name':'c','source':{'kind':'feature','feature':'a'},'transforms':[
                {'op':'divide','feature':'b','zero_denominator_policy':'propagate_missing_no_fill'},
                {'op':'subtract','value':1}]}],
        'signals':{'enter_long':{'op':'lt','feature':'c','value':0}},
        'risk':{'stoploss':-0.05}}

class Tests(unittest.TestCase):
    def test_actual_arithmetic_aliases_are_names_not_identity(self):
        a=contract(); b=copy.deepcopy(a)
        renames={'a':'mark_alias','b':'close_alias','c':'signal_alias'}
        for row in b['features']:
            row['name']=renames[row['name']]
            if 'feature' in row['source']: row['source']['feature']=renames[row['source']['feature']]
            for op in row['transforms']:
                if 'feature' in op: op['feature']=renames[op['feature']]
        b['signals']['enter_long']['feature']=renames['c']
        self.assertEqual(behavior_dsl(a),behavior_dsl(b))
        self.assertTrue(fresh_duplicate(b,{_key(behavior_dsl(a))},visible_publication=False))

    def test_constant_and_direction_are_material(self):
        a=contract(); b=copy.deepcopy(a); b['features'][2]['transforms'][1]['value']=2
        self.assertNotEqual(behavior_dsl(a),behavior_dsl(b))
        b=copy.deepcopy(a); b['features'][2]['transforms'][1]['op']='add'
        self.assertNotEqual(behavior_dsl(a),behavior_dsl(b))

    def test_wrong_division_policy(self):
        a=contract();a['features'][2]['transforms'][0]['zero_denominator_policy']='fill_zero'
        with self.assertRaisesRegex(ValueError,'division_policy'):behavior_dsl(a)

    def test_future_feature_and_ambiguous_operand(self):
        a=contract();a['features'][2]['transforms'][0]['feature']='missing'
        with self.assertRaisesRegex(ValueError,'feature_not_prior'):behavior_dsl(a)
        a=contract();a['features'][2]['transforms'][0]['value']=0
        with self.assertRaisesRegex(ValueError,'ambiguous_arithmetic_operand'):behavior_dsl(a)

    def test_nonfinite_constant(self):
        a=contract();a['features'][2]['transforms'][1]['value']=float('nan')
        with self.assertRaisesRegex(ValueError,'nonfinite'):behavior_dsl(a)

    def test_v1_v2_supported_contracts_unchanged(self):
        for version in ('deterministic_hypothesis_dsl_v1','deterministic_hypothesis_dsl_v2'):
            a=contract(version);a['features'][2]['transforms']=[{'op':'multiply','feature':'b'}]
            self.assertEqual(old_behavior(a),behavior_dsl(a))

    def test_new_ops_do_not_silently_extend_old_versions(self):
        with self.assertRaisesRegex(ValueError,'unsupported_transform'):behavior_dsl(contract('deterministic_hypothesis_dsl_v2'))

    def test_schema_only_upgrade_does_not_escape_old_behavior(self):
        a=contract('deterministic_hypothesis_dsl_v2')
        a['features'][2]['transforms']=[{'op':'multiply','feature':'b'}]
        b=copy.deepcopy(a);b['schema_version']='deterministic_hypothesis_dsl_v3'
        self.assertEqual(behavior_dsl(a),behavior_dsl(b))
        self.assertTrue(fresh_duplicate(b,{_key(old_behavior(a))},visible_publication=False))

    def test_legacy_string_multiply_preserved(self):
        for version in ('deterministic_hypothesis_dsl_v1','deterministic_hypothesis_dsl_v2'):
            a=contract(version);a['features'][2]['transforms']=[{'op':'multiply','value':'2.5'}]
            self.assertEqual(old_behavior(a),behavior_dsl(a))

    def test_dead_new_arithmetic_does_not_escape_old_behavior(self):
        a=contract('deterministic_hypothesis_dsl_v2')
        a['features'][2]['transforms']=[{'op':'abs'}]
        b=copy.deepcopy(a);b['schema_version']='deterministic_hypothesis_dsl_v3'
        b['features'].append({'name':'unused','source':{'kind':'feature','feature':'a'},
            'transforms':[{'op':'add','value':1}]})
        self.assertEqual(behavior_dsl(a),behavior_dsl(b))
        self.assertTrue(fresh_duplicate(b,{_key(old_behavior(a))},visible_publication=False))

    def test_lag_risk_and_window_change_remain_distinct(self):
        a=contract()
        b=copy.deepcopy(a);b['features'][0]['source']['lag_buckets']=2
        self.assertNotEqual(behavior_dsl(a),behavior_dsl(b))
        b=copy.deepcopy(a);b['risk']['stoploss']=-0.1
        self.assertNotEqual(behavior_dsl(a),behavior_dsl(b))
        b=copy.deepcopy(a);b['features'][2]['transforms'].append({'op':'rolling_mean','window':90,'min_periods':90,'baseline_lag':1})
        self.assertNotEqual(behavior_dsl(a),behavior_dsl(b))

    def test_visible_publication_recovery_not_new_admission(self):
        a=contract();self.assertFalse(fresh_duplicate(a,{_key(behavior_dsl(a))},visible_publication=True))

if __name__=='__main__': unittest.main()
