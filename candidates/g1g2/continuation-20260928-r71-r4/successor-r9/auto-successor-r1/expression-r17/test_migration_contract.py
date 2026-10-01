"""Synthetic binding tests, explicitly not a signature or production acceptance."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'candidate/10_scripts'),str(HERE/'source/10_scripts')]
import research_supply_migration as M
from research_development_supply_contract import encoded,sha
import research_proposal_interface as I
import research_material_contract as C

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve()
        self.names=['research_supply_migration.py','research_proposal_interface.py',
                    'research_material_contract.py','research_supply_versions.py','deterministic_hypothesis_dsl.py']
        self.original={n:sha(b'#old\n') for n in self.names}
        self.new={n:sha(b'#new\n') for n in self.names}
        for n in self.names:
            p=self.root/'10_scripts'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'#new\n')
        p=self.root/'10_versions/research_supply/expression-r17/old.py';p.parent.mkdir(parents=True);p.write_bytes(b'#old\n')
        self.template=self.save('11_packages/template.json',{'materializer':{'dsl_source':{'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':self.original['deterministic_hypothesis_dsl.py']}}})
        rules=copy.deepcopy(I.RULES);rules['lookback'].pop('v3_arithmetic_feature')
        def sources(pins):return [{'path':'10_scripts/'+n,'sha256':pins[n]} for n in self.names]
        self.old={
            'consumer_version':{'schema_version':'research_supply_consumer_version_v1','version':'old','sources':sources(self.original)},
            'proposal_interface':{'schema_version':I.LEGACY_SCHEMA,'rules':rules,'sources':sources(self.original),'does_not_guarantee_valid_model_output':True,'changes_old_requests':False},
            'material_contract':{'schema_version':C.LEGACY_SCHEMA,'sources':sources(self.original)}}
        self.updated=copy.deepcopy(self.old)
        self.updated['consumer_version']['version']='new'
        self.updated['proposal_interface'].update(schema_version=I.SCHEMA,rules=copy.deepcopy(I.RULES))
        self.updated['material_contract']['schema_version']=C.SCHEMA
        for value in self.updated.values():value['sources']=sources(self.new)
        self.policy={'policy_id':'same-finite-policy','template':self.template}
        for k,v in self.old.items():self.policy[k]=self.save('old/'+k+'.json',v)
        policy_ref=self.save('11_packages/policy.json',self.policy)
        self.scope=dict(schema_version=M.EXPRESSION_SCHEMA,policy=policy_ref,policy_id=self.policy['policy_id'],
            original_descriptors={k:self.policy[k] for k in M.DESCRIPTORS},
            replacement_descriptors={k:self.save('new/'+k+'.json',v) for k,v in self.updated.items()},
            original_source_pins=self.original,replacement_source_pins=self.new,effects=copy.deepcopy(M.EFFECTS),
            expression_capability=copy.deepcopy(M.EXPRESSION_CAPABILITY),renderer_revision=dict(original_template=self.template,
                historical_renderer={'path':'10_versions/research_supply/expression-r17/old.py','sha256':sha(b'#old\n')},
                current_renderer={'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':self.new['deterministic_hypothesis_dsl.py']}))
        self.policy_ref=policy_ref
        self.update_scope()
    def tearDown(self):self.temp.cleanup()
    def save(self,path,value):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(encoded(value))
        return {'path':path,'sha256':sha(p.read_bytes())}
    def update_scope(self):
        migration=self.save('new/migration.json',{'schema_version':M.EXPRESSION_SCHEMA,'scope':self.scope,
            'acceptance':{'path':'TEST_STUB_ONLY','sha256':'0'*64}})
        self.save('09_configs/research_programs_v1.json',{'development_supply':{'enabled':True,**self.policy_ref,'consumer_migration':migration}})
    def resolve(self, signed=True):
        def module(name):return types.SimpleNamespace(__file__=str(self.root/'10_scripts'/(name+'.py')),_QF_VERIFIED_SOURCE_SHA=self.new[name+'.py'])
        def signature(root,reference,scope):
            if not signed:raise ValueError('TEST_STUB_ONLY:acceptance_rejected')
            self.assertEqual(scope,self.scope);return {'TEST_STUB_ONLY':True}
        with patch.object(M,'signed_receipt',signature),patch.object(M.importlib,'import_module',module):
            return M.resolve(self.root,self.policy)
    def test_explicit_same_policy_revision(self):self.assertEqual(self.resolve(),self.scope)
    def test_unsigned_rejected(self):
        with self.assertRaisesRegex(ValueError,'acceptance_rejected'):self.resolve(False)
    def test_refund_rejected(self):
        self.scope['effects']['refund']=True;self.update_scope()
        with self.assertRaisesRegex(ValueError,'policy_and_effects'):self.resolve()
    def test_capability_silent_fill_rejected(self):
        self.scope['expression_capability']['missing_value_policy']='ffill';self.update_scope()
        with self.assertRaisesRegex(ValueError,'expression_capability'):self.resolve()
    def test_original_template_change_rejected(self):
        self.scope['renderer_revision']['original_template']={'path':'other','sha256':'0'*64};self.update_scope()
        with self.assertRaisesRegex(ValueError,'renderer_revision'):self.resolve()
    def test_wrong_historical_renderer_rejected(self):
        (self.root/'10_versions/research_supply/expression-r17/old.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'historical_renderer_custody'):self.resolve()
    def test_changed_policy_rejected(self):
        bad={**self.policy,'budget':{'max_proposals':999}}
        with self.assertRaisesRegex(ValueError,'current_policy_identity'):M.resolve(self.root,bad)
    def test_wrong_descriptor_semantics_rejected(self):
        value=copy.deepcopy(self.updated['proposal_interface']);value['rules']['lookback']['raw_source']='lag>=0'
        self.scope['replacement_descriptors']['proposal_interface']=self.save('new/interface-bad.json',value);self.update_scope()
        with self.assertRaisesRegex(ValueError,'descriptor_semantics'):self.resolve()
    def test_authority_source_change_rejected(self):
        self.new['canonical_delivery_registry.py']=sha(b'#attack');self.original['canonical_delivery_registry.py']=sha(b'#old')
        self.update_scope()
        with self.assertRaisesRegex(ValueError,'change_scope'):self.resolve()
    def test_mutated_current_source_rejected(self):
        (self.root/'10_scripts/deterministic_hypothesis_dsl.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'source_before_import'):self.resolve()
    def test_old_new_renderer_selection(self):
        with patch.object(M,'resolve',return_value=self.scope):
            self.assertEqual(M.renderer_reference(self.root,self.policy,{}),self.scope['renderer_revision']['historical_renderer'])
            ctx={'expression_capability':M.expression_context(self.scope)}
            self.assertEqual(M.renderer_reference(self.root,self.policy,ctx),self.scope['renderer_revision']['current_renderer'])
    def test_wrong_expression_context_rejected(self):
        with patch.object(M,'resolve',return_value=self.scope):
            with self.assertRaisesRegex(ValueError,'expression_context_identity'):
                M.renderer_reference(self.root,self.policy,{'expression_capability':{}})
    def test_no_unsigned_opt_in(self):
        with patch.object(M,'resolve',return_value=None):
            with self.assertRaisesRegex(ValueError,'unqualified_expression'):
                M.renderer_reference(self.root,self.policy,{'expression_capability':{'fake':True}})
    def test_replay_is_readonly_and_stable(self):
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(self.resolve(),self.resolve())
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
    def test_legacy_grammar_equal(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('original_interface_r17',HERE/'source/10_scripts/research_proposal_interface.py')
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        scope={'informative_pairs':[],'informative':[],'sidecars':[],
               'native_mark_and_funding':'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'}
        self.assertEqual(I.grammar(scope),old.grammar(scope))
        new=I.grammar(scope,True)
        self.assertIn('deterministic_hypothesis_dsl_v3',new)
        self.assertIn('zero_denominator_policy:propagate_missing_no_fill',new)

if __name__=='__main__':unittest.main(verbosity=2)
