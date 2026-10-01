"""Full published Worker handler + helper, with only process/usage I/O stubbed.

Synthetic responses are isolated builder fixtures, never economic Evidence.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import uuid

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B/'source/10_scripts'))
import blind_hypothesis_admission as contract
PUBLISHED=B.parent/'research/claim-no-result-20260911/worker-v111'
RAW=json.loads((B/'research-context.json').read_text())
VALID=RAW['precommit']['pending_candidate']['task_params']
ORIGINAL=json.loads((B.parent/'continuation-20260912/discovery-003.json').read_text())['tasks']['hermes-cross-asset-blind-hypothesis-20260912-003']['tasks.jsonl'][0]['record']['params']


def load_helper():
    path=PUBLISHED/'deepseek_harness_canary.py'
    assert hashlib.sha256(path.read_bytes()).hexdigest()=='90376094ea1fd09127d80dff3f6b2926730ad01a651afe2cf0e0997b1518f175'
    spec=importlib.util.spec_from_file_location('published_helper',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def worker_method():
    path=PUBLISHED/'local_worker_client.py'
    assert hashlib.sha256(path.read_bytes()).hexdigest()=='c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51'
    tree=ast.parse(path.read_text())
    fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_execute_deepseek_harness_blind_hypothesis')
    # Extract the complete method without modifying its AST or return paths.
    namespace={'json':json,'hashlib':hashlib,'uuid':uuid}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),namespace)
    return namespace[fn.name]


def full_consumer(params, outcome='valid'):
    helper=load_helper();invoke=worker_method();calls=[]
    with tempfile.TemporaryDirectory(prefix='builder-blind-parity-') as tmp:
        class Worker:
            work_dir=Path(tmp)
            def _safe_write_json(self,path,value):
                path.write_text(json.dumps(value,ensure_ascii=True,sort_keys=True))
            def _finalize_light_evidence(self,task,kind,evidence,evtype):
                return evidence
            def _deepseek_harness_probe(self,mode,timeout,extra_args):
                request=json.loads(Path(extra_args[1]).read_text())
                response={k:[] for k in ('falsifiers','independent_test_requirements','data_requirements','evidence_used')}
                response.update(mechanism_class='isolated_fixture_not_economic',economic_rationale='test',
                    operator_id=request['allowed_operators'][0]['operator_id'],response='continuation',horizon_hours=1,
                    direction=1,hypothesis='isolated fixture',minimum_events=60,abstain=outcome=='abstain',uncertainty='test',
                    challenge_nonce=request['challenge_nonce'],non_fixture_guard=True,outcome_blind_guard=True)
                if outcome=='wrong_operator':response['operator_id']='unregistered'
                if outcome=='wrong_nonce':response['challenge_nonce']='wrong'
                if outcome=='wrong_response':response['response']='hypothesis'
                if outcome=='wrong_horizon':response['horizon_hours']=999
                def process(command,**kwargs):
                    calls.append({'mode':mode,'argv_sha256':contract.digest(command)})
                    if outcome=='timeout':raise subprocess.TimeoutExpired(command,240)
                    return types.SimpleNamespace(returncode=1 if outcome=='exit_failure' else 0,
                                                  stdout=json.dumps(response),stderr='normal reasoning')
                def overlay(root,sessions):
                    p=root/'fixture-overlay.json';p.write_text('{}');return p
                with patch.object(helper,'resolve_dsh',return_value=Path('/fixture/dsh')), \
                     patch.object(helper,'write_session_overlay',side_effect=overlay), \
                     patch.object(helper,'session_inventory',return_value={}), \
                     patch.object(helper,'usage_from_sessions',return_value={'usage_records':0 if outcome=='no_usage' else 1}), \
                     patch.object(helper.subprocess,'run',side_effect=process):
                    result=helper.blind_hypothesis(extra_args[1])
                # Serialize the helper's full CLI envelope exactly as the published main.
                return {'returncode':0,'timeout':False,'stderr':'','_stdout_full':json.dumps(result,ensure_ascii=True,sort_keys=True)}
        evidence=invoke(Worker(),'isolated-builder-parity',json.loads(json.dumps(params)))
        return evidence,calls


class ContractTests(unittest.TestCase):
    def setUp(self):self.params=copy.deepcopy(VALID)
    def rehash(self):
        a=self.params['input_artifact'];a['source_artifact_sha256']=contract.digest({k:v for k,v in a.items() if k!='source_artifact_sha256'})
    def test_real_public_precommit_structure(self):self.assertEqual(contract.request_errors(self.params),[])
    def test_original_003_rejected_before_call(self):
        e,calls=full_consumer(ORIGINAL)
        self.assertFalse(e['status_ok']);self.assertEqual(calls,[])
        errors=contract.request_errors(ORIGINAL)
        for value in ('visible_summary_required','allowed_operator_contract_invalid','source_content_identity_mismatch','response_space_incompatible_with_evaluator'):
            self.assertIn(value,errors)
    def test_entire_consumer_serialization_success_and_failure(self):
        for mode in ('valid','abstain','wrong_operator','wrong_nonce','wrong_response','wrong_horizon','timeout','exit_failure','no_usage'):
            with self.subTest(mode=mode):
                evidence,calls=full_consumer(self.params,mode)
                self.assertEqual(evidence['status_ok'],mode in ('valid','abstain'))
                self.assertEqual(len(calls),1)
    def test_identity_and_summary_mutations(self):
        transforms=[lambda p:p['input_artifact'].pop('visible_summary'),
            lambda p:p['input_artifact'].__setitem__('visible_summary',{}),
            lambda p:p['input_artifact']['visible_summary'].__setitem__('operators',{}),
            lambda p:p['allowed_operators'].__setitem__(0,'cross_asset_deleveraging'),
            lambda p:p.__setitem__('allowed_responses',['hypothesis','abstain']),
            lambda p:p.__setitem__('allowed_horizons_hours',[0]),
            lambda p:p['input_artifact'].__setitem__('observed_at_utc','2026-09-07T23:00:00'),
            lambda p:p['input_artifact'].__setitem__('source_artifact_sha256','f'*64),
            lambda p:p['input_artifact'].__setitem__('future_return',1)]
        for transform in transforms:
            self.params=copy.deepcopy(VALID);transform(self.params)
            self.assertTrue(contract.request_errors(self.params))
    def test_blacklist_and_nonconflicting_parent(self):
        self.params['input_artifact']['observed_lineage_blacklist_mechanism_level']=['unrelated_parent']
        self.rehash();self.assertEqual(contract.request_errors(self.params),[])
        self.params['input_artifact']['observed_lineage_blacklist_mechanism_level']=[self.params['allowed_operators'][0]['operator_id']]
        self.rehash();self.assertIn('observed_operator_requires_governed_reopen',contract.request_errors(self.params))
    def test_producer_count_summary_no_empty_operator_crash(self):
        source=(B/'source/10_scripts/v81_information_gain_controller.py').read_text()
        tree=ast.parse(source);functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('compact_visible_summary','mean','percentile')]
        namespace={'math':__import__('math'),'ALLOWED_OPERATORS':[{'operator_id':'present'},{'operator_id':'absent'}]}
        exec(compile(ast.Module(body=functions,type_ignores=[]),'producer-summary','exec'),namespace)
        row=dict(timestamp_ms=3600000,event_sign=1,operator_candidates=['present'],**{k:1.0 for k in contract.FIELDS})
        summary=namespace['compact_visible_summary']([row]);self.assertEqual(set(summary['operators']),{'present'})
    def test_pending_binding_terminal_replay_and_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'14_ledgers').mkdir();path=root/'14_ledgers/v81_information_gain_state.json'
            state=copy.deepcopy(RAW['precommit']);state['phase']='HYPOTHESIS_PENDING'
            task={'task_id':state['pending_candidate']['task_id'],'params':self.params}
            path.write_text(json.dumps(state));contract.validate_admission(task,root)
            for field,value in [('phase','ORTHOGONAL_FRONTIER_EXHAUSTED'),('pending_candidate_sha256','0'*64),('validation_escrow_sha256','0'*64)]:
                changed=copy.deepcopy(state);changed[field]=value;path.write_text(json.dumps(changed))
                with self.assertRaises(ValueError):contract.validate_admission(task,root)
            path.write_text(json.dumps(state))
            task['params']['research_request']='change the sealed research question'
            with self.assertRaises(ValueError):contract.validate_admission(task,root)
            task['params']=copy.deepcopy(VALID);task['task_id']='renamed-replay'
            with self.assertRaises(ValueError):contract.validate_admission(task,root)
    def test_seeded_invalid_count_and_time_fuzz(self):
        rng=random.Random(912)
        for _ in range(150):
            self.params=copy.deepcopy(VALID)
            summary=self.params['input_artifact']['visible_summary']
            member=summary['operators'][self.params['allowed_operators'][0]['operator_id']]
            member[rng.choice(['event_count','first_timestamp_ms','last_timestamp_ms'])]=rng.choice([None,False,'1',-1,0,[],{}])
            self.rehash();self.assertTrue(contract.request_errors(self.params))


if __name__=='__main__':unittest.main(verbosity=2)
