"""Pure grammar/reconstruction/strict materializer tests. No task publication."""
import ast
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from snapshot import HERE,sha,enc

sys.path.insert(0,str(HERE/'preimage'))
import research_development_materializer as materializer
import deterministic_hypothesis_dsl as dsl

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

old=module(HERE/'preimage/research_development_supply_contract.py','legacy_supply_contract')
new=module(HERE/'candidate/research_development_supply_contract.py','grammar_supply_contract')
fixture=module(HERE.parent/'supply-materializer/fixture_inputs.py','retained_materializer_fixture')

def case(i=3):
    p=json.loads((HERE/f'requests/{i}/policy.json').read_bytes())
    q=json.loads((HERE/f'requests/{i}/request.json').read_bytes())
    return p,q

def skeleton():
    text=new.typed_dsl_guidance_v2();start=text.index('Typed skeleton: ')+len('Typed skeleton: ')
    return json.JSONDecoder().raw_decode(text[start:])[0]

def setup_inputs(contract=None):
    proposal,template,policy,parent=fixture.inputs()
    source=HERE/'preimage/deterministic_hypothesis_dsl.py'
    template['dsl_source']={'path':str(source),'sha256':sha(source.read_bytes())}
    proposal['execution_contract']=skeleton() if contract is None else contract
    proposal['execution_key']=new.digest(new.semantic_dsl(proposal['execution_contract']))
    return proposal,template,policy,parent

def strict(contract):
    _,t,p,_=setup_inputs(contract)
    task=json.loads(Path(t['task']['path']).read_bytes())
    manifest=json.loads(Path(t['artifact_manifest']['path']).read_bytes())
    return materializer._validate_dsl(contract,dsl,task['params'],manifest,p['risk_limits'])


class GrammarTests(unittest.TestCase):
    def test_01_fresh_pins_and_actual130(self):
        snapshot=json.loads((HERE/'snapshot.json').read_bytes())
        for ref in snapshot['files']:
            self.assertEqual(sha((HERE/ref['local']).read_bytes()),ref['sha256'])
        v=json.loads((HERE/'actual130.json').read_bytes())
        self.assertEqual(sha((HERE/'actual130.json').read_bytes()),'cf0b96526b0c01297af817db1d664833af70147b44e9426af07ed44a418da072')
        self.assertTrue(v['status_ok'])
        model=v['research_artifact']['parsed_response']
        self.assertIsInstance(model['freqtrade_followup']['execution_contract']['signals'],str)
        with self.assertRaisesRegex(ValueError,'signals_missing'):
            new.normalize_proposal(model,prior_keys=set(),validate_dsl=dsl.validate_execution_contract)
        with self.assertRaisesRegex(ValueError,'signals_missing'):
            strict(model['freqtrade_followup']['execution_contract'])

    def test_02_all_real_legacy_task_bytes_reconstruct(self):
        for i in (1,2,3):
            p,q=case(i);obs=q['task']['params']['input_artifact']['observations']
            before=old.model_request(p,q['sequence'],q['context'],obs)
            after=new.model_request(p,q['sequence'],q['context'],obs)
            self.assertEqual(old.encoded(before),new.encoded(after))
            self.assertEqual(new.encoded(after),new.encoded(q['task']))
            self.assertEqual(new.digest(p),q['policy_sha256'])

    def test_03_legacy_identity_and_safety_functions_unchanged(self):
        a=ast.parse((HERE/'preimage/research_development_supply_contract.py').read_bytes())
        b=ast.parse((HERE/'candidate/research_development_supply_contract.py').read_bytes())
        functions=lambda tree:{n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,ast.FunctionDef)}
        left,right=functions(a),functions(b)
        for name,value in left.items():
            if name!='model_request':self.assertEqual(value,right[name],name)
        self.assertEqual(set(right)-set(left),{'typed_dsl_guidance_v2'})
        old_fn=next(n for n in a.body if isinstance(n,ast.FunctionDef) and n.name=='model_request')
        new_fn=copy.deepcopy(next(n for n in b.body if isinstance(n,ast.FunctionDef) and n.name=='model_request'))
        new_fn.body=[n for n in new_fn.body if not (isinstance(n,ast.If) and ast.unparse(n.test)=="'prompt_contract' in policy")]
        self.assertEqual(ast.dump(old_fn,include_attributes=False),ast.dump(new_fn,include_attributes=False))

    def test_04_optin_identity_determinism_and_transport_budget(self):
        p,q=case();obs=q['task']['params']['input_artifact']['observations']
        before=new.model_request(p,1,q['context'],obs)
        p['prompt_contract']='typed_dsl_guidance_v2'
        a=new.model_request(p,1,q['context'],obs);b=new.model_request(p,1,q['context'],obs)
        self.assertEqual(new.encoded(a),new.encoded(b))
        self.assertNotEqual(a['params']['challenge_nonce'],before['params']['challenge_nonce'])
        self.assertNotEqual(a['params']['supply_policy_sha256'],before['params']['supply_policy_sha256'])
        self.assertEqual(a['params']['input_artifact'],before['params']['input_artifact'])
        self.assertEqual(a['params']['timeout_seconds'],before['params']['timeout_seconds'])
        self.assertLessEqual(len(a['params']['research_request'])+len(json.dumps(a['params']['input_artifact'],separators=(',',':'))),6200)
        self.assertEqual(a['params']['require_research_profile'],before['params']['require_research_profile'])

    def test_05_unknown_explicit_policy_never_silent_legacy(self):
        p,q=case()
        for val in (None,'',False,'typed_dsl_guidance_v3'):
            p['prompt_contract']=val
            with self.assertRaisesRegex(ValueError,'supply_prompt_contract_unknown'):
                new.model_request(p,1,q['context'],[])

    def test_06_example_is_machine_typed_and_strictly_valid(self):
        example=skeleton();self.assertEqual(strict(example),example)
        self.assertIsInstance(example['features'],list)
        self.assertIsInstance(example['signals'],dict)
        for x in example['signals'].values():self.assertTrue(x is None or isinstance(x,dict))

    def test_07_all_supported_transform_shapes(self):
        variants=[{'op':'abs'},{'op':'log','floor':1e-12},{'op':'clip','lower':0},
                  {'op':'clip','upper':2},{'op':'clip','lower':0,'upper':2},
                  {'op':'difference','periods':1},{'op':'pct_change','periods':1},
                  {'op':'multiply','value':2},
                  *[{'op':op,'window':12,'min_periods':12,'baseline_lag':1} for op in ['rolling_mean','rolling_std','rolling_z']]]
        for row in variants:
            with self.subTest(row=row):
                x=skeleton();x['features'][0]['transforms']=[row];strict(x)
        x=skeleton();x['features'].append({'name':'y','source':{'kind':'feature','feature':'x'},'transforms':[{'op':'multiply','feature':'x'}]});strict(x)

    def test_08_all_supported_expression_shapes(self):
        rows=[{'op':op,'feature':'x','value':0} for op in ['gt','gte','lt','lte','eq']]
        rows.extend([{'op':'is_finite','feature':'x'},
                     {'op':'all','args':[rows[0],rows[1]]},
                     {'op':'any','args':[rows[0],rows[1]]},
                     {'op':'fresh_true','arg':rows[0]}])
        for expr in rows:
            x=skeleton();x['signals']['enter_long']=expr;strict(x)

    def test_09_unknown_and_absent_data_never_inferred(self):
        for field in ['funding','mark_close','basis','trade_age','cooldown','not_declared']:
            x=skeleton();x['features'][0]['source']['column']=field
            with self.assertRaises(ValueError):strict(x)
        for runtime in [{'sidecar_fields':['oi']},{'informative_columns':['mark_close']}]:
            x=skeleton();x['runtime_inputs'].update(runtime)
            with self.assertRaises(ValueError):strict(x)
        p,q=case();p['prompt_contract']='typed_dsl_guidance_v2'
        task=new.model_request(p,1,{},[])
        text=task['params']['research_request']
        self.assertIn('none declared: abstain',text)
        self.assertIn('Omitted context is UNKNOWN, not absent/invalid parent data',text)
        self.assertIn('Native mark/funding serve costs, not proposal features',text)
        self.assertNotIn('20250601',text)
        self.assertEqual(task['params']['input_artifact']['observations'],[])

    def test_10_unsupported_state_semantics_rejected_not_translated(self):
        for op in ['cooldown','hold','trade_age','since_entry','eval']:
            x=skeleton();x['signals']['enter_long']={'op':op,'feature':'x','value':1}
            with self.assertRaises(ValueError):strict(x)
        x=skeleton();x['risk']['hold_hours']=6
        with self.assertRaises(ValueError):strict(x)
        self.assertIn('naming a feature cannot add these',new.typed_dsl_guidance_v2())
        self.assertIn('ROI is profit target, not minimum hold',new.typed_dsl_guidance_v2())

    def test_11_leakage_bounds_missing_fill_and_no_not(self):
        variants=[lambda x:x['features'][0]['source'].update(lag_buckets=0),
                  lambda x:x['features'][0].update(transforms=[{'op':'rolling_z','window':240,'baseline_lag':1}]),
                  lambda x:x['features'][0].update(transforms=[{'op':'rolling_mean','window':12,'min_periods':2}]),
                  lambda x:x['runtime_inputs']['data_quality'].update(missing_value_policy='ffill'),
                  lambda x:x['signals'].update(enter_long={'op':'not','arg':x['signals']['enter_long']}),
                  lambda x:x['risk'].update(stoploss=-0.5),
                  lambda x:x['risk'].update(minimal_roi={'5000':0.5})]
        for mutate in variants:
            x=skeleton();mutate(x)
            with self.assertRaises(ValueError):strict(x)

    def test_12_no_budget_bypass_or_nonprose_fact_truncation(self):
        p,q=case();p['prompt_contract']='typed_dsl_guidance_v2'
        ctx=copy.deepcopy(q['context']);ctx['huge_required_fact']=list(range(3000))
        with self.assertRaisesRegex(ValueError,'worker_prompt_transport_budget'):
            new.model_request(p,1,ctx,[])

    def test_13_strict_package_identity_cost_and_replay(self):
        args=setup_inputs()
        with tempfile.TemporaryDirectory(dir=HERE,prefix='.fixture-') as directory:
            root=Path(directory)
            a=materializer.build_proposal_package(*args,root/'a')
            b=materializer.build_proposal_package(*args,root/'a')
            c=materializer.build_proposal_package(*args,root/'b')
            self.assertEqual(a,b);self.assertEqual(a,c)
            task=json.loads((root/'a'/a['task']['path']).read_bytes())
            old_task=json.loads(Path(args[1]['task']['path']).read_bytes())
            for key in ['cost_model','fee','slippage_assumption','stress_slippage_assumption','timerange','require_trade_cashflows','require_native_execution_contract_v1','require_cashflow_worker_identity']:
                self.assertEqual(task['params'][key],old_task['params'][key],key)
            self.assertEqual(task['params']['evidence_authority_class'],new.SAMPLE)
            self.assertFalse(task['params']['independent_mechanism_increment'])
            for row in a['files']:self.assertEqual(sha((root/'a'/row['path']).read_bytes()),row['sha256'])

    def test_14_fresh_process_reconstruction(self):
        p,q=case();p['prompt_contract']='typed_dsl_guidance_v2'
        expected=new.model_request(p,1,q['context'],q['task']['params']['input_artifact']['observations'])
        code="import json,sys;sys.path.insert(0,'candidate');import research_development_supply_contract as c;p=json.load(open('requests/3/policy.json'));q=json.load(open('requests/3/request.json'));p['prompt_contract']='typed_dsl_guidance_v2';print(c.digest(c.model_request(p,1,q['context'],q['task']['params']['input_artifact']['observations'])))"
        out=subprocess.run([sys.executable,'-B','-c',code],cwd=HERE,capture_output=True,text=True,check=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        self.assertEqual(out.stdout.strip(),new.digest(expected))

    def test_15_unchanged_normalizer_identity_dedup(self):
        model=copy.deepcopy(json.loads((HERE/'actual130.json').read_bytes())['research_artifact']['parsed_response'])
        model['freqtrade_followup']['execution_contract']=skeleton()
        a=new.normalize_proposal(model,prior_keys=set(),validate_dsl=dsl.validate_execution_contract)
        b=old.normalize_proposal(model,prior_keys=set(),validate_dsl=dsl.validate_execution_contract)
        self.assertEqual(a,b)
        with self.assertRaisesRegex(ValueError,'duplicate_executable_semantics'):
            new.normalize_proposal(model,prior_keys={a['execution_key']},validate_dsl=dsl.validate_execution_contract)


if __name__=='__main__':unittest.main(verbosity=2)
