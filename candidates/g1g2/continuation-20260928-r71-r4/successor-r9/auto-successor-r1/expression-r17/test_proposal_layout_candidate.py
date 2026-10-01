import copy
import unittest
from proposal_layout_candidate import derive

def contract():
    return dict(schema_version='deterministic_hypothesis_dsl_v3',signals={'unchanged':'original'},
        features=[
            dict(name='m',source=dict(kind='informative',column='mark_close',lag_buckets=1),transforms=[]),
            dict(name='ratio',source=dict(kind='candle',column='close',lag_buckets=1),transforms=[dict(op='divide',feature='m',zero_denominator_policy='propagate_missing_no_fill')]),
            dict(name='dev',source=dict(kind='feature',feature='ratio'),transforms=[dict(op='subtract',feature='mean')]),
            dict(name='mean',source=dict(kind='feature',feature='ratio'),transforms=[dict(op='rolling_mean',window=90,min_periods=90,baseline_lag=1)])])
class Tests(unittest.TestCase):
    def test_only_declared_order_changes(self):
        original=contract();saved=copy.deepcopy(original);out,receipt=derive(original)
        self.assertEqual(original,saved);self.assertEqual([r['name']for r in out['features']],['m','ratio','mean','dev'])
        self.assertFalse(receipt['formula_changed']);self.assertFalse(receipt['automatic_dispatch'])
    def test_replay_identical(self):
        self.assertEqual(derive(contract()),derive(contract()))
    def test_valid_order_kept(self):
        out,_=derive(contract());again,receipt=derive(out)
        self.assertEqual(again,out);self.assertFalse(receipt['changed'])
    def test_valid_order_with_independent_later_node_kept(self):
        value=contract();value['features']=[value['features'][0],value['features'][1],
            dict(name='independent',source=dict(kind='candle',column='close',lag_buckets=1),transforms=[])]
        out,receipt=derive(value);self.assertEqual(out,value);self.assertFalse(receipt['changed'])
    def test_unknown_operand(self):
        value=contract();value['features'][2]['transforms'][0]['feature']='unknown'
        with self.assertRaisesRegex(ValueError,'unknown_dependency'):derive(value)
    def test_cycle(self):
        value=contract();value['features'][3]['source']['feature']='dev'
        with self.assertRaisesRegex(ValueError,'cyclic_dependency'):derive(value)
    def test_duplicate_name(self):
        value=contract();value['features'][3]['name']='dev'
        with self.assertRaisesRegex(ValueError,'duplicate'):derive(value)
    def test_no_legacy_silent_semantic_change(self):
        value=contract();value['schema_version']='deterministic_hypothesis_dsl_v2'
        with self.assertRaisesRegex(ValueError,'explicit_v3_only'):derive(value)
    def test_nonfinite_not_silently_normalized(self):
        value=contract();value['features'][2]['transforms'][0]['value']=float('nan')
        with self.assertRaises(ValueError):derive(value)
    def test_lag_and_full_window_retained(self):
        value=contract();out,_=derive(value)
        self.assertEqual(out['features'][2]['transforms'],value['features'][3]['transforms'])
        self.assertEqual(out['features'][0]['source']['lag_buckets'],1)
if __name__=='__main__':unittest.main()
