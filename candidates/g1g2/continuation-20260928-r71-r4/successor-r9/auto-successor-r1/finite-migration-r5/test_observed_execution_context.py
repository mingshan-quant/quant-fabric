import copy
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/'10_scripts'))
import research_development_material_reopen as M
from research_development_supply_contract import digest,encoded,sha


class ObservedContext(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.dsl={'research_only':True,'features':[],
            'signals':{'enter_long':{'op':'gt','value':0}},
            'risk':{'stoploss':-0.05,'minimal_roi':{'0':0.05}}}
        self.contract=self.save('contract.json',{'execution_contract':self.dsl})
        self.program=self.save('program.json',{'program_id':'observed-parent',
            'sample_class':M.SAMPLE,'trials':[{'trial_id':'trial',
            'strategy_contract_path':self.contract['path'],
            'strategy_contract_sha256':self.contract['sha256']}]})
        self.save('09_configs/research_programs_v1.json',{'programs':[self.program]})
        ctx={'predecessor_program':'observed-parent','parent_trial':'trial',
            'development_results':[{'trial':'trial','evidence_sha256':'e'*64,'observed_input':{}}]}
        self.prior={'context':ctx,'context_sha256':digest(ctx)}
        self.delta={'schema_version':'observed_execution_context_delta_v1','program':self.program,
            'trial_id':'trial','contract':self.contract,'original_context_sha256':digest(ctx)}

    def save(self,path,value):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(encoded(value));return {'path':path,'sha256':sha(p.read_bytes())}

    def verify(self):
        ref=self.save('delta.json',self.delta)
        controller=types.ModuleType('research_program_controller')
        controller.observed_program_evidence=lambda *_:{'trial':{'sha256':'e'*64}}
        with patch.dict(sys.modules,{'research_program_controller':controller}):
            return M.observed_execution_context(self.root,self.prior,ref)

    def test_full_observed_spec_is_visible_not_new_economic_evidence(self):
        value=self.verify()
        self.assertEqual(value['execution_contract'],self.dsl)
        self.assertEqual(value['execution_contract']['risk']['stoploss'],-0.05)
        self.assertFalse(value['independent_economic_evidence'])

    def test_protected_or_unknown_sample_cannot_enter_context(self):
        p=json.loads((self.root/self.program['path']).read_bytes());p['sample_class']='PROTECTED_OOS'
        new=self.save(self.program['path'],p);self.delta['program']=new
        self.save('09_configs/research_programs_v1.json',{'programs':[new]})
        with self.assertRaisesRegex(ValueError,'exposed_parent_only'):self.verify()

    def test_missing_consumption_is_not_knowledge(self):
        ref=self.save('delta.json',self.delta)
        controller=types.ModuleType('research_program_controller')
        controller.observed_program_evidence=lambda *_:{}
        with patch.dict(sys.modules,{'research_program_controller':controller}):
            with self.assertRaisesRegex(ValueError,'consumed_evidence'):
                M.observed_execution_context(self.root,self.prior,ref)

    def test_already_visible_spec_is_not_a_reopen_reason(self):
        self.prior['context']['development_results'][0]['observed_input']['execution_contract']=copy.deepcopy(self.dsl)
        self.prior['context_sha256']=digest(self.prior['context'])
        self.delta['original_context_sha256']=self.prior['context_sha256']
        with self.assertRaisesRegex(ValueError,'already_visible'):self.verify()

    def test_changed_parent_or_hash_fails_closed(self):
        self.delta['trial_id']='other'
        with self.assertRaisesRegex(ValueError,'exposed_parent_only'):self.verify()
        self.delta['trial_id']='trial';self.delta['contract']['sha256']='0'*64
        with self.assertRaises(ValueError):self.verify()
