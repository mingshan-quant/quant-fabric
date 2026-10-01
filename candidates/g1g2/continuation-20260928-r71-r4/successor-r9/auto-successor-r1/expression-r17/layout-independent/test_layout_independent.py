"""Three bounded layout tests; no feature/economic computations."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT))
from proposal_layout_candidate import derive,digest
DATA=json.loads((HERE/'actual_capture.json').read_bytes())

class LayoutTests(unittest.TestCase):
    @unittest.expectedFailure
    def test_already_valid_independent_branch_order_preserved(self):
        value=copy.deepcopy(DATA['derived_contract'])
        value['features']=[
            {'name':'a','source':{'kind':'candle','column':'close','lag_buckets':1},'transforms':[]},
            {'name':'b','source':{'kind':'feature','feature':'a'},'transforms':[]},
            {'name':'c','source':{'kind':'candle','column':'open','lag_buckets':1},'transforms':[]}]
        value['signals']={k:{'op':'gt','feature':'b','value':0} for k in value['signals']}
        out,receipt=derive(value)
        self.assertEqual([f['name'] for f in out['features']],['a','b','c'])
        self.assertFalse(receipt['changed'])

    def test_fail_closed_graph_edges_and_duplicate(self):
        original=DATA['original_contract']
        edits=[
            (lambda v:v['features'].append(copy.deepcopy(v['features'][0])),'duplicate'),
            (lambda v:v['features'][0]['source'].update(kind='feature',feature='basis_dev'),'cyclic'),
            (lambda v:v['features'][2]['transforms'][0].update(feature='basis_dev'),'cyclic'),
            (lambda v:v['features'][3]['source'].update(feature='missing'),'unknown_dependency'),
            (lambda v:v['features'][2]['transforms'][0].update(feature='missing'),'unknown_dependency')]
        for edit,error in edits:
            value=copy.deepcopy(original);edit(value)
            with self.subTest(error=error),self.assertRaisesRegex(ValueError,error):derive(value)

    def test_actual_layout_exact_field_preservation_and_native_schema(self):
        original=copy.deepcopy(DATA['original_contract']);saved=copy.deepcopy(original)
        derived,receipt=derive(original)
        self.assertEqual(original,saved)
        self.assertEqual(derived,DATA['derived_contract'])
        self.assertEqual(receipt,DATA['probe']['derivation'])
        self.assertEqual({k:v for k,v in original.items() if k!='features'},
            {k:v for k,v in derived.items() if k!='features'})
        self.assertEqual({f['name']:f for f in original['features']},
            {f['name']:f for f in derived['features']})
        self.assertEqual(derive(derived),(derived,{**receipt,
            'raw_contract_sha256':digest(derived),'original_order':receipt['derived_order'],'changed':False}))
        path=ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py'
        import hashlib
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),DATA['probe']['production_dsl_sha256'])
        spec=importlib.util.spec_from_file_location('layout_schema_validator_only',path)
        validator=importlib.util.module_from_spec(spec);spec.loader.exec_module(validator)
        with self.assertRaisesRegex(ValueError,'feature_not_prior:ratio_mean'):
            validator.validate_execution_contract(original)
        validator.validate_execution_contract(derived)

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(LayoutTests))
    for test,error in result.expectedFailures:
        print('CONFIRMED_COUNTEREXAMPLE',test.id(),error)
    sys.exit(0 if result.wasSuccessful() else 1)
