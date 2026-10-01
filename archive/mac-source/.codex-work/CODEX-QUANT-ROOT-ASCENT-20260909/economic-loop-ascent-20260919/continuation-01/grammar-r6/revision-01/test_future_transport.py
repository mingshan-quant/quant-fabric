"""Two remaining proposals only. Simulated successor contexts, never economic facts."""
import ast
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
import test_grammar as prior_tests

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

first=prior_tests.new
revised=load(HERE/'candidate/research_development_supply_contract.py','revised_grammar')
prior_tests.new=revised


def contexts():
    policy,request=prior_tests.case()
    policy['prompt_contract']='typed_dsl_guidance_v2'
    observations=request['task']['params']['input_artifact']['observations']
    initial=copy.deepcopy(request['context'])
    rejected=copy.deepcopy(initial)
    rejected['previous_proposals']=[{'status':'PROPOSAL_REJECTED','reason':'signals_missing',
                                    'hypothesis':None,'execution_key':None}]
    published=copy.deepcopy(initial)
    program=policy['policy_id']+'-run-01'
    published.update(predecessor_program=program,predecessor_state='PROGRAM_COMPLETE',
                     parent_trial='proposal01',parent_lineage=program+'-proposal01')
    # Exactly the current producer's context shape. No such result is claimed to exist.
    result=copy.deepcopy(initial['development_results'][0])
    result.update(trial='proposal01',evidence_sha256='f'*64,
                  mechanism='fixture_only_successor_mechanism',
                  intervention='Fixture for the size of one result-driven successor; not an admitted experiment.')
    published['development_results']=[result]
    published['parent_evidence_refs']=[{'path':'FIXTURE_ONLY_NEVER_PUBLISH/successor-evidence.json','sha256':'f'*64}]
    published['previous_proposals']=[{'status':'PROGRAM_PUBLISHED','reason':None,'execution_key':'a'*64,
                                     'hypothesis':'Fixture-only result-driven hypothesis for transport; no new research result is asserted.'}]
    rejected_long=copy.deepcopy(rejected)
    rejected_long['previous_proposals'][0]['reason']='x'*500
    published_long=copy.deepcopy(published)
    published_long['previous_proposals'][0]['hypothesis']='h'*4000
    published_long['development_results'][0].update(mechanism='m'*4000,intervention='i'*4000)
    return policy,observations,{'initial':initial,'after_rejection':rejected,'after_publication':published,
                                'after_rejection_reason500':rejected_long,'after_publication_prose4000':published_long}


def observe(module,context):
    policy,observations,_=contexts()
    try:
        task=module.model_request(policy,2,context,observations)
    except ValueError as exc:
        return {'status':'REJECTED','reason':str(exc)}
    request=task['params']['research_request']
    prefix=module.typed_dsl_guidance_v2()+('Hash markers omit whole text, not mechanism summaries or novelty evidence. '
                                        'If essential context is omitted, abstain with a specific limitation. ')
    assert request.startswith(prefix)
    projection=json.loads(request[len(prefix):])
    total=len(request)+len(json.dumps(task['params']['input_artifact'],separators=(',',':')))
    return {'status':'READY','combined_characters':total,'headroom':6200-total,
            'projection':projection,'task_sha256':module.digest(task)}


class FutureTransport(unittest.TestCase):
    def test_01_first_frozen_failure_is_reproduced(self):
        _,_,ctx=contexts()
        self.assertEqual(observe(first,ctx['initial'])['combined_characters'],6188)
        self.assertEqual(observe(first,ctx['after_rejection']),{'status':'REJECTED','reason':'worker_prompt_transport_budget_nonprose'})

    def check_projection(self,name):
        _,_,all_contexts=contexts();context=all_contexts[name]
        a=observe(revised,context);b=observe(revised,context)
        self.assertEqual(a,b)
        self.assertEqual(a['status'],'READY',a)
        self.assertLessEqual(a['combined_characters'],6200)
        out=a['projection']
        self.assertEqual(out['feedback_projection']['full_context_sha256'],revised.digest(context))
        self.assertEqual(out['parent_lineage'],context['parent_lineage'])
        self.assertEqual(out['predecessor_program'],context['predecessor_program'])
        for expected,actual in zip(context['development_results'],out['development_results']):
            for key in ('cashflow','cashflow_count','classification','evidence_sha256','trial'):
                self.assertEqual(expected[key],actual[key])
        for expected,actual in zip(context['previous_proposals'],out['previous_proposals']):
            for key in ('status','execution_key'):
                self.assertEqual(expected[key],actual[key])
        return a

    def test_02_same_two_results_plus_rejection(self):
        a=self.check_projection('after_rejection')
        self.assertEqual(a['projection']['previous_proposals'][0]['reason'],'signals_missing')

    def test_03_one_new_program_result_plus_publication(self):
        a=self.check_projection('after_publication')
        self.assertEqual(a['projection']['previous_proposals'][0]['execution_key'],'a'*64)

    def test_04_full_producer_rejection_reason_bound(self):
        self.check_projection('after_rejection_reason500')

    def test_05_max_normalizer_prose_fields(self):
        self.check_projection('after_publication_prose4000')

    def test_06_only_guidance_text_changes_and_skeleton_is_identical(self):
        before=ast.parse((BASE/'candidate/research_development_supply_contract.py').read_bytes())
        after=ast.parse((HERE/'candidate/research_development_supply_contract.py').read_bytes())
        funcs=lambda x:{n.name:n for n in x.body if isinstance(n,ast.FunctionDef)}
        a,b=funcs(before),funcs(after)
        self.assertEqual(set(a),set(b))
        for name,node in a.items():
            if name!='typed_dsl_guidance_v2':self.assertEqual(ast.dump(node),ast.dump(b[name]),name)
        skeleton=lambda module:json.JSONDecoder().raw_decode(module.typed_dsl_guidance_v2().split('Typed skeleton: ',1)[1])[0]
        self.assertEqual(skeleton(first),skeleton(revised))
        text=revised.typed_dsl_guidance_v2()
        for required in ['abs','log','clip','difference','pct_change','multiply','rolling_mean','rolling_std','rolling_z',
                         'gt|gte|lt|lte|eq','is_finite','all|any','fresh_true','cooldown','NOT trade age',
                         'Composed lookback<=240','full windows','Max96 nodes/depth12','stoploss[-0.1,-0.000001]',
                         'minutes0..4320,roi0..0.2','fee0.0005+slippage0.0005 EACH','no parent defect',
                         'UNKNOWN, not absent/invalid parent data','not blind OOS/independent evidence']:
            self.assertIn(required,text)

    def test_07_every_producer_reason_length_and_unicode(self):
        _,_,cs=contexts()
        for text in ['x'*n for n in range(501)]+['\u754c'*500,'"\\\n'*166]:
            context=copy.deepcopy(cs['after_rejection'])
            context['previous_proposals'][0]['reason']=text
            out=observe(revised,context)
            self.assertEqual(out['status'],'READY',(len(text),out))
            self.assertLessEqual(out['combined_characters'],6200)


class RevisionRegression(prior_tests.GrammarTests):
    def test_14_fresh_process_reconstruction(self):
        policy,observations,ctx=contexts()
        expected=revised.model_request(policy,2,ctx['after_rejection'],observations)
        code="import test_future_transport as t;p,o,c=t.contexts();print(t.revised.digest(t.revised.model_request(p,2,c['after_rejection'],o)))"
        out=subprocess.run([sys.executable,'-B','-c',code],cwd=HERE,capture_output=True,text=True,check=True,
                           env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        self.assertEqual(out.stdout.strip(),revised.digest(expected))


def suite():
    return unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(RevisionRegression),
                              unittest.defaultTestLoader.loadTestsFromTestCase(FutureTransport)])


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(suite())
    raise SystemExit(0 if result.wasSuccessful() else 1)
