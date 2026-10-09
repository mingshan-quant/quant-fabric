"""Synthetic source/claim fixtures only; no real acceptance or economic result.

Run: python -I -B tests/test_historical_parent.py
All dependencies are packaged. Controller/review are explicit doubles; compact
context, selected-callsite functions, proposal interface and transport are real.
"""
import ast
import copy
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'candidate'),str(HERE/'deps')]
import research_development_supply as supply
import research_material_projection as projection
import research_proposal_interface as interface
import research_development_publication as legacy_publication


class Fixture:
    def __init__(self,root):
        self.root=root
        self.params={'semantic_lineage_sha256':'c'*64,'parent_lineage':'d'*64,
            'strategy_class':'SyntheticParent','strategy_file_sha256':'e'*64,
            'candidate_id':'synthetic-parent','cost_model':{'fee_per_side':0.0005,
                'slippage_per_side':0.0005,'funding':'native_actual_settlements_signed'}}
        self.task={'task_id':'SYNTHETIC-task','params':self.params}
        self.taskref=self.put('11_packages/research_programs/history/task.json',self.task)
        self.contract={'economic_mechanism':'SYNTHETIC fixture prior only',
                       'fresh_reason':'explicitly synthetic fixture; never a grant'}
        self.contractref=self.put('11_packages/research_programs/history/contract.json',self.contract)
        self.parent={'program_id':'SYNTHETIC-history','trials':[{'trial_id':'SYNTHETIC-trial',
            'task_payload_path':self.taskref['path'],'task_payload_sha256':self.taskref['sha256'],
            'strategy_contract_path':self.contractref['path'],
            'strategy_contract_sha256':self.contractref['sha256']}]}
        self.parentref=self.put('11_packages/research_programs/history/program.json',self.parent)
        self.latest={'program_id':'SYNTHETIC-latest-reviewed','trials':[]}
        self.latestref=self.put('11_packages/research_programs/latest/program.json',self.latest)
        self.evref=self.put('03_evidence/inbox/SYNTHETIC-evidence.json',{'synthetic':True})
        self.evidence={'SYNTHETIC-trial':{**self.evref,'path':str(root/self.evref['path']),
            'kernel_commit_seq':12,'evidence_id':'SYNTHETIC-evidence',
            'development_interpretation':{'classification':'DEVELOPMENT_ONLY_SYNTHETIC',
                'cashflow':{'count':242,'totals':{'fees':10.0,'funding_pnl':-2.0,'stress_net':-4.0}}}}}
        self.selection={'status':next(iter(supply.QUIESCENT))}
        self.registry={'programs':[{**self.latestref,'enabled':True},{**self.parentref,'enabled':False}]}
        self.put(str(supply.REGISTRY),self.registry)
        self.descriptor={'schema_version':supply.HISTORICAL_PARENT,'policy_id':'SYNTHETIC-policy',
            'target_sequence':2,'latest_predecessor':self.latestref,'parent_program':self.parentref,
            'parent_trial':'SYNTHETIC-trial','parent_task':self.taskref,'parent_evidence':self.evref,
            'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim','claim_commit_seq':11,
            'evidence_id':'SYNTHETIC-evidence','evidence_commit_seq':12,
            'semantic_lineage_sha256':'c'*64,'sample_class':supply.SAMPLE,
            'experiment_kind':'MECHANISM_IMPROVEMENT','cashflow_count':242}
        self.policy={'policy_id':'SYNTHETIC-policy','sample_class':supply.SAMPLE,
            'budget':{'max_economic_executions':0,'max_proposals':2,'max_model_seconds':240},
            'worker_version':'1.1.23.132','worker_identity':{'version':'1.1.23.132'},
            'research_profile':{'policy':{'max_requests':1,'max_tokens':8192,'timeout_seconds':240,
                                        'tools':[],'retries':0}},
            'asset':'BTC/USDT:USDT','not_before':'2026-10-09T00:00:00Z'}
        self.refresh()
        self.rounds=[{'decision':{'status':'EXECUTION_FAILURE','reason':'SYNTHETIC retained failure'}}]
        self.controller=types.ModuleType('research_program_controller')
        self.controller.program_runtime=self.runtime
        self.controller.canonical_program_rows=self.rows
        self.review=types.ModuleType('research_program_review')
        self.review.reviewed_context=lambda *args:({'covered_trials':[]},{'sha256':'f'*64})

    def put(self,path,value):
        raw=supply.encoded(value);p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        return {'path':path,'sha256':supply.sha(raw)}

    def refresh(self):
        self.policy['historical_parent_selection']=self.put('11_packages/research_supply/new/historical-parent.json',self.descriptor)

    def runtime(self,program,root):
        return self.selection,copy.deepcopy(self.evidence if program['program_id']==self.parent['program_id'] else {})

    def rows(self,program,root):
        return ([{'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim','_v8_commit_seq':11}],
            [{'task_id':'SYNTHETIC-task','evidence_id':'SYNTHETIC-evidence','kernel_commit_seq':12,
              'producer_attestation':{'attestation_status':'VERIFIED','runtime_identity_match':True,
                 'authenticated_scope':'node_bound','conflicts':False,
                 'lineage':{'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim'}}}])

    def context(self):
        return supply.selected_compact_context(self.latest,self.selection,{},self.rounds,
            self.root,self.policy,self.registry,2)

    def material(self,context):
        context=copy.deepcopy(context)
        authority={'path':'synthetic-owner-only.json','sha256':'0'*64}
        self.policy['mission_source']=authority
        rows=[[1700000000000+i*3600000,100,102,99,101,1] for i in range(48)]
        parent={'strategy_class':self.params['strategy_class'],'source_sha256':self.params['strategy_file_sha256'],
            'template_candidate_id':self.params['candidate_id'],'lineage':self.params['parent_lineage'],
            'cost_model':self.params['cost_model'],'informative_pairs':[],
            'excerpts':[{'semantic_ast':'SYNTHETIC AST only','code':'return dataframe','method':'populate_indicators'}]}
        p={'contract':projection.FEATURE_CONTRACT,'authority_reference':authority,'sample_class':supply.SAMPLE,
            'market':{'pair':self.policy['asset'],'timeframe':'1h','research_timerange':'20260901-20261001',
                      'market_type':'futures','exchange':'binance'},
            'time_semantics':{'fill':'forbidden'},'selector':{'bars':48},
            'ohlcv':{'columns':['timestamp_ms','open','high','low','close','volume'],'rows':rows},
            'parent':parent,'feature_scope':{'candle':['open','high','low','close','volume'],
                'informative':['mark_close'],'sidecars':[],'informative_pairs':[],
                'native_mark_and_funding':'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'},
            'feature_materials':[{'binding':{'kind':'informative','component':'mark','pair':self.policy['asset'],
                'timeframe':'1h','candle_type':'mark','columns':['close']},
                'columns':['timestamp_ms','mark_close'],'rows':[[r[0],r[4]] for r in rows],
                'time_semantics':{'fill':'forbidden'},'sample_class':supply.SAMPLE}]}
        p['material_fingerprint']=projection.material_fingerprint(p)
        pref={'path':'synthetic-projection.json','sha256':projection.sha(projection.encoded(p))}
        context['material_projection']=p
        context['material_initial']={'schema_version':'research_supply_initial_material_v1',
            'descriptor_reference':{'path':'synthetic-initial.json','sha256':'1'*64},
            'projection_reference':pref,'authority_reference':authority,
            'material_fingerprint':p['material_fingerprint'],'material_role':'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
        return context


class HistoricalParent(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-historical-synthetic-')
        self.addCleanup(self.tmp.cleanup)
        self.f=Fixture(Path(self.tmp.name).resolve())
        self.mock=patch.dict(sys.modules,{'research_program_controller':self.f.controller,
                                       'research_program_review':self.f.review})
        self.mock.start();self.addCleanup(self.mock.stop)

    def reject(self,pattern):
        with self.assertRaisesRegex(ValueError,pattern):self.f.context()

    def test_explicit_history_and_latest_are_distinct(self):
        c=self.f.context()
        self.assertEqual(c['parent_lineage'],'c'*64)
        self.assertEqual(c['predecessor_program'],self.f.latest['program_id'])
        self.assertIsNone(c['latest_predecessor_feedback']['parent_trial'])
        self.assertTrue(c['latest_predecessor_feedback']['review_settled']['parentless'])
        self.assertEqual(c['development_results'][0]['cashflow_count'],242)
        self.assertEqual(c['previous_proposals'],c['latest_predecessor_feedback']['previous_proposals'])
        self.assertFalse(c['independent_positive_claim'])
        self.assertEqual(supply.load(self.f.root/supply.REGISTRY),self.f.registry)

    def test_no_selection_exact_old_context_and_no_controller(self):
        self.f.policy.pop('historical_parent_selection')
        with patch.object(self.f.controller,'program_runtime',side_effect=AssertionError('unused')):
            self.assertEqual(self.f.context(),supply.compact_context(self.f.latest,self.f.selection,{},self.f.rounds,self.f.root))

    def test_no_selection_actual_build_request_bytes_unchanged(self):
        self.f.policy.pop('historical_parent_selection')
        current=self.f.material(self.f.context())
        original=self.f.material(supply.compact_context(self.f.latest,self.f.selection,{},self.f.rounds,self.f.root))
        self.assertEqual(supply.encoded(interface.build_request(self.f.root,self.f.policy,2,current,[])),
                         supply.encoded(interface.build_request(self.f.root,self.f.policy,2,original,[])))

    def test_malformed_present_selection_does_not_fallback(self):
        self.f.policy['historical_parent_selection']=None;self.reject('reference_shape')

    def test_wrong_claim_rejected(self):
        self.f.descriptor['claim_id']='other';self.f.refresh();self.reject('canonical_claim')

    def test_wrong_lineage_rejected(self):
        self.f.descriptor['semantic_lineage_sha256']='9'*64;self.f.refresh();self.reject('task_lineage')

    def test_unregistered_history_rejected(self):
        self.f.registry['programs'].pop();self.reject('registered_history')

    def test_latest_pointer_change_rejected(self):
        self.f.descriptor['latest_predecessor']=self.f.parentref;self.f.refresh();self.reject('latest_predecessor_changed')

    def test_evidence_not_consumed_rejected(self):
        self.f.evidence={};self.reject('consumed_result_required')

    def test_evidence_hash_drift_rejected(self):
        (self.f.root/self.f.evref['path']).write_bytes(b'{}');self.reject('reference_drift')

    def test_mapped_late_task_drift_rejected(self):
        original=self.f.controller.canonical_program_rows
        def late(*args):
            result=original(*args)
            (self.f.root/self.f.taskref['path']).write_bytes(b'{}')
            return result
        self.f.controller.canonical_program_rows=late;self.reject('reference_drift')

    def test_policy_sequence_and_sample_are_bound(self):
        for key,value in [('policy_id','other'),('target_sequence',3),('sample_class','BLIND_OOS'),('cashflow_count',True)]:
            with self.subTest(key=key):
                saved=self.f.descriptor[key];self.f.descriptor[key]=value;self.f.refresh()
                self.reject('descriptor_scope|count_or_commit')
                self.f.descriptor[key]=saved;self.f.refresh()

    def test_optional_bytes_is_checked_not_dropped(self):
        ref=self.f.policy['historical_parent_selection']
        ref['bytes']=(self.f.root/ref['path']).stat().st_size
        self.f.context()
        ref['bytes']+=1;self.reject('reference_bytes')

    def test_symlink_reference_rejected(self):
        source=self.f.root/self.f.evref['path'];target=source.with_name('real.json');source.rename(target);source.symlink_to(target.name)
        self.reject('reference_symlink')

    def test_material_different_parent_rejected(self):
        c=self.f.material(self.f.context());c['material_projection']['parent']['source_sha256']='8'*64
        with self.assertRaisesRegex(ValueError,'material_parent_mismatch'):
            supply.validate_historical_parent_context(self.f.root,self.f.policy,self.f.registry,2,c)

    def test_latest_failure_facts_cannot_be_replaced(self):
        c=self.f.material(self.f.context());c['latest_predecessor_feedback']['review_settled']['disposition_sha256']='8'*64
        with self.assertRaisesRegex(ValueError,'context_identity'):
            supply.validate_historical_parent_context(self.f.root,self.f.policy,self.f.registry,2,c)

    def test_actual_build_request_keeps_48_ohlcv_and_features(self):
        c=self.f.material(self.f.context())
        supply.validate_historical_parent_context(self.f.root,self.f.policy,self.f.registry,2,c)
        task=interface.build_request(self.f.root,self.f.policy,2,c,[])
        shown=task['params']['input_artifact']['observations'][-1]['projection']
        if shown.get('transport_view',{}).get('mode')=='lossless_uniform_timestamp_grid_v1':
            clock=shown['transport_view']['timestamp_ms']
            restored=[[clock['start_ms']+i*clock['cadence_ms']]+r for i,r in enumerate(shown['ohlcv']['rows'])]
        else:restored=shown['ohlcv']['rows']
        self.assertEqual(restored,c['material_projection']['ohlcv']['rows'])
        self.assertEqual(shown['feature_materials'][0]['rows'],c['material_projection']['feature_materials'][0]['rows'])
        self.assertEqual(len(shown['ohlcv']['rows']),48)
        self.assertEqual(len(shown['feature_materials'][0]['rows']),48)
        proof=projection.request_transport_proof(task)
        self.assertLessEqual(proof['prompt_utf8_bytes'],27000)
        self.assertLess(proof['conservative_argv_utf16_units'],30000)
        self.assertIn('SYNTHETIC-latest-reviewed',task['params']['research_request'])
        self.assertIn('SYNTHETIC-history',task['params']['research_request'])

    def test_multibyte_oversize_real_builder_rejects(self):
        c=self.f.material(self.f.context());c['new_fact']='界😀'*10000
        with self.assertRaisesRegex(ValueError,'prompt_resource_or_utf16_bound'):
            interface.build_request(self.f.root,self.f.policy,2,c,[])

    def test_relation_and_lineage_mismatch_rejected(self):
        c=self.f.context()
        for p in [{'experiment_kind':'MECHANISM','parent_lineage':'c'*64},
                  {'experiment_kind':'MECHANISM_IMPROVEMENT','parent_lineage':'0'*64}]:
            with self.assertRaisesRegex(ValueError,'proposal_relation'):supply.validate_historical_parent_proposal(c,p)
        supply.validate_historical_parent_proposal(c,{'experiment_kind':'MECHANISM_IMPROVEMENT','parent_lineage':'c'*64})
        supply.validate_historical_parent_proposal(c,{'abstain':True})

    def test_old_publication_alias_is_reproducible_and_predispatch_held(self):
        c=self.f.context()
        template_task=self.f.put('synthetic-template.json',{'params':{}})
        request={'context':c,'predecessor_program':{**self.f.latestref,'enabled':True}}
        with self.assertRaisesRegex(ValueError,'parent_trial_missing_or_ambiguous'):
            legacy_publication.parent_context(self.f.root,request,{},
                {'task':{'path':str(self.f.root/template_task['path'])}})
        self.f.policy['budget']['max_economic_executions']=1
        with self.assertRaisesRegex(ValueError,'publication_consumer_contract_required'):
            supply.historical_parent_publication_preflight(self.f.policy,c)
        self.f.policy['budget']['max_economic_executions']=0
        supply.historical_parent_publication_preflight(self.f.policy,c)

    def test_callsite_hooks_are_in_actual_functions(self):
        tree=ast.parse((HERE.parent/'candidate/research_development_supply.py').read_text())
        functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
        names=lambda f:{n.func.id for n in ast.walk(functions[f]) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)}
        self.assertIn('selected_compact_context',names('observer_candidate'))
        self.assertIn('validate_historical_parent_context',names('observer_candidate'))
        self.assertIn('validate_historical_parent_context',names('validate_request'))
        self.assertIn('historical_parent_publication_preflight',names('observer_candidate'))


if __name__=='__main__':unittest.main(verbosity=2)
