"""Actual exposed request replay plus separately disclosed legacy branch fixtures."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(ROOT/'candidate/10_scripts'),str(ROOT/'source/10_scripts')]
import research_development_material_reopen as reopen

V5='research_supply_material_reopen_v5_expression_capability'
LEGACY=('research_supply_material_reopen_v2_abstention_successor',
        'research_supply_material_reopen_v4_observed_execution_context')
CAPTURE=sorted(HERE.glob('actual-predecessor-*.json'))[-1]
DATA=json.loads(CAPTURE.read_bytes())
F=DATA['fixture']

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

OLD=module(ROOT/'candidate/10_scripts/research_development_supply.py','v5_original_supply')
NEW=module(HERE/'candidate/research_development_supply.py','v5_supplement_supply')

def clone(value):return copy.deepcopy(value)
def put(root,path,data):
    file=root/path;file.parent.mkdir(parents=True,exist_ok=True)
    file.write_bytes(data)
    return {'path':path,'sha256':OLD.sha(data)}

def proof_for(request,decision,raw,schema=V5):
    return {'prior_request':request,'prior_decision':decision,
        'descriptor':{'schema_version':schema,'prior_decision':{'sha256':OLD.sha(raw)}}}

def mutate(request,field):
    bad=clone(request)
    if field=='context':
        bad['context']['independent_positive_claim']=True
        bad['context_sha256']=OLD.digest(bad['context'])
    elif field=='nonce':bad['task']['params']['challenge_nonce']='0'*32
    elif field=='input':bad['task']['params']['input_artifact']={}
    elif field=='cost':bad['task']['params']['fabricated_cost_override']=0
    elif field=='envelope':bad['task']['target_node']='local-02'
    return bad

def local_decision(root):
    value=json.loads(F['decision_raw'])
    original='/opt/quant-fabric/'
    ref=value['source_reference']
    assert ref['path'].startswith(original)
    ref['path']=str(root/ref['path'][len(original):])
    return value

def inventory(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob('*') if p.is_file()}

class PredecessorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='fixture-',dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.policy=json.loads(F['policy_raw'])
        self.request=json.loads(F['request_raw'])
        self.original_decision_raw=F['decision_raw'].encode()
        self.decision=local_decision(self.root)
        self.base=Path('11_packages/research_supply')/self.policy['policy_id']
        self.directory=self.root/self.base/'requests/001'
        self.policy_ref=put(self.root,str(self.base/'policy.json'),F['policy_raw'].encode())
        self.request_ref=put(self.root,str(self.base/'requests/001/request.json'),F['request_raw'].encode())
        self.decision_ref=put(self.root,str(self.base/'requests/001/decision.json'),self.original_decision_raw)
        put(self.root,'03_evidence/inbox/'+F['evidence_name'],F['evidence_raw'].encode())
        ledger=self.root/'14_ledgers/v8_canonical_core.sqlite3';ledger.parent.mkdir()
        with sqlite3.connect(ledger) as db:
            db.execute('CREATE TABLE outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
            for name,rows in F['history'].items():
                for ordinal,row in enumerate(rows):
                    value=clone(row);seq=value.pop('_v8_commit_seq')
                    db.execute('INSERT INTO outbox VALUES(?,?,?,?)',
                        (str(self.root/'14_ledgers'/(name+'.jsonl')),json.dumps(value),seq,ordinal))
        self.history=NEW.canonical_request(self.root,self.request['task']['task_id'],self.policy['canonical_floor'])
        self.proof=proof_for(self.request,self.decision,self.original_decision_raw)

    def test_actual_unmodified_request_passes_both_helpers_and_full_auth(self):
        for value in (OLD,NEW):
            value.authenticate_archival_request(self.policy,self.request,self.history)
            value.verify_material_predecessor(self.root,self.policy,self.proof)
        self.assertEqual(self.history,F['history'])

    def test_actual_capture_matrix_proves_current_gap(self):
        expected={'context':True,'nonce':False,'input':False,'cost':True,'envelope':True}
        captured={x['mutation']:x for x in DATA['matrix']['current']}
        for field,allowed in expected.items():
            proof={**self.proof,'prior_request':mutate(self.request,field)}
            with self.subTest(field=field):
                self.assertEqual(captured[field]['direct_helper']['accepted'],allowed)
                self.assertFalse(captured[field]['full_archival']['accepted'])
                if allowed:OLD.verify_material_predecessor(self.root,self.policy,proof)
                else:
                    with self.assertRaises(ValueError):OLD.verify_material_predecessor(self.root,self.policy,proof)
                with self.assertRaises(ValueError):
                    OLD.authenticate_archival_request(self.policy,proof['prior_request'],self.history)

    def test_patched_helper_rejects_all_five_before_receipt_interpretation(self):
        before=inventory(self.root)
        for field in ('context','nonce','input','cost','envelope'):
            proof={**self.proof,'prior_request':mutate(self.request,field)}
            with self.subTest(field=field),patch.object(NEW,'received_proposal') as received:
                with self.assertRaisesRegex(ValueError,'supply_archival_'):
                    NEW.verify_material_predecessor(self.root,self.policy,proof)
                received.assert_not_called()
        self.assertEqual(inventory(self.root),before)

    def test_rehashed_context_with_recomputed_nonce_still_rejected(self):
        bad=mutate(self.request,'context')
        bad['task']['params']['challenge_nonce']=NEW.digest({'policy':NEW.digest(self.policy),
            'sequence':bad['sequence'],'context':bad['context']})[:32]
        with self.assertRaisesRegex(ValueError,'supply_archival_executed_params'):
            NEW.verify_material_predecessor(self.root,self.policy,{**self.proof,'prior_request':bad})

    def test_extra_envelope_field_rejected(self):
        bad=clone(self.request);bad['task']['unexpected_permission']=True
        with self.assertRaisesRegex(ValueError,'supply_archival_frozen_identity'):
            NEW.verify_material_predecessor(self.root,self.policy,{**self.proof,'prior_request':bad})

    def test_v5_direct_honest_abstain_does_not_enter_correction(self):
        self.assertEqual(self.decision['status'],'HONEST_ABSTAIN')
        with patch.object(NEW,'planning_rounds',side_effect=AssertionError('LEGACY_CORRECTION_ENTERED')):
            NEW.verify_material_predecessor(self.root,self.policy,self.proof)

    def test_v2_v4_require_original_execution_failure_unchanged(self):
        for schema in LEGACY:
            for value in (OLD,NEW):
                proof=proof_for(self.request,json.loads(F['decision_raw']),self.original_decision_raw,schema)
                with self.subTest(schema=schema,version=value.__name__):
                    with self.assertRaisesRegex(ValueError,'supply_material_original_decision_identity'):
                        value.verify_material_predecessor(self.root,self.policy,proof)

    def legacy_fixture(self,schema):
        original=clone(self.decision);original['status']='EXECUTION_FAILURE'
        raw=NEW.encoded(original);(self.directory/'decision.json').write_bytes(raw)
        proof=proof_for(self.request,original,raw,schema)
        effective=clone(original);effective.update(status='HONEST_ABSTAIN',
            planning_disposition={'version':'verified_null_execution_abstention_v1'})
        effective['source_reference']['abstention_proof']={'contract':'verified_null_execution_abstention_v1'}
        received={'status':'HONEST_ABSTAIN','reopen_if':effective['reopen_if'],
            'reference':effective['source_reference']}
        return proof,effective,received

    def test_v2_v4_correction_disposition_fixture_contract_preserved(self):
        for schema in LEGACY:
            proof,effective,received=self.legacy_fixture(schema)
            for value in (OLD,NEW):
                with self.subTest(schema=schema,version=value.__name__),\
                        patch.object(value,'planning_rounds',return_value=[{'decision':effective}]) as correction,\
                        patch.object(value,'received_proposal',return_value=received),\
                        patch.object(value,'authenticate_archival_request',wraps=value.authenticate_archival_request) as auth:
                    value.verify_material_predecessor(self.root,self.policy,proof)
                    correction.assert_called_once();auth.assert_called_once()

    def test_v2_v4_invalid_correction_disposition_still_rejected(self):
        for schema in LEGACY:
            proof,effective,_=self.legacy_fixture(schema)
            for bad in ({**effective,'status':'EXECUTION_FAILURE'},
                        {**effective,'planning_disposition':{'version':'forged'}}):
                for value in (OLD,NEW):
                    with self.subTest(schema=schema,version=value.__name__),\
                            patch.object(value,'planning_rounds',return_value=[{'decision':bad}]):
                        with self.assertRaisesRegex(ValueError,'supply_material_verified_abstention_required'):
                            value.verify_material_predecessor(self.root,self.policy,proof)

    def test_v5_descriptor_rejects_legacy_disposition_field(self):
        descriptor={'schema_version':V5,'expression_migration_reference':{},
            'prior_abstention_disposition':{}}
        with patch.object(reopen,'json_reference',return_value=descriptor):
            with self.assertRaisesRegex(ValueError,'explicit_successor_schema'):
                reopen.resolve(self.root,self.policy,{'UNIT':'NOT_ACCEPTANCE'})

    def test_v5_resolver_requires_direct_honest_abstain_not_original_failure(self):
        decision=json.loads(F['decision_raw']);decision['status']='EXECUTION_FAILURE'
        decision_ref=put(self.root,str(self.base/'requests/001/decision.json'),NEW.encoded(decision))
        descriptor={'schema_version':V5,'expression_migration_reference':{},
            'policy_sha256':NEW.digest(self.policy),'policy_reference':self.policy_ref,
            'authority_reference':self.policy['mission_source'],'expires_at':self.policy['expires_at'],
            'max_new_requests':1,'source_sequence':1,'target_sequence':2,
            'prior_request':self.request_ref,'prior_decision':decision_ref}
        descriptor_ref=put(self.root,'unit-v5-descriptor.json',NEW.encoded(descriptor))
        original_read=reopen.read_reference
        def read(root,ref):
            if ref==self.policy['mission_source']:return b'UNIT_AUTHORITY_READ_ONLY_NOT_ACCEPTANCE'
            return original_read(root,ref)
        with patch.object(reopen,'read_reference',side_effect=read):
            with self.assertRaisesRegex(ValueError,'durable_abstain_required'):
                reopen.resolve(self.root,self.policy,descriptor_ref)

    def test_only_second_auth_schema_set_changed(self):
        old=ast.parse((ROOT/'candidate/10_scripts/research_development_supply.py').read_bytes())
        new=ast.parse((HERE/'candidate/research_development_supply.py').read_bytes())
        def function(tree):return next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='verify_material_predecessor')
        before,after=function(old),function(new)
        self.assertEqual(ast.dump(before.body[2]),ast.dump(after.body[2]))
        changed=clone(after)
        conditions=[x for x in ast.walk(changed) if isinstance(x,ast.Set)
            and any(isinstance(i,ast.Constant) and i.value==V5 for i in x.elts)]
        self.assertEqual(len(conditions),1)
        conditions[0].elts=[i for i in conditions[0].elts if i.value!=V5]
        self.assertEqual(ast.dump(before),ast.dump(changed))
        new.body[new.body.index(after)]=clone(before)
        self.assertEqual(ast.dump(old),ast.dump(new))

    def test_restart_reauthenticates_persisted_request_and_rejects_mutation(self):
        before=inventory(self.root)
        result=subprocess.run([sys.executable,'-B',str(Path(__file__)),
            '--restart',str(self.root)],capture_output=True,text=True,
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),{'unchanged':'accepted','cost_mutation':'rejected','writes':0})
        self.assertEqual(inventory(self.root),before)

def restart(root):
    policy=json.loads(F['policy_raw']);request=json.loads(F['request_raw'])
    proof=proof_for(request,local_decision(root),F['decision_raw'].encode())
    NEW.verify_material_predecessor(root,policy,proof)
    proof['prior_request']=mutate(request,'cost')
    try:NEW.verify_material_predecessor(root,policy,proof)
    except ValueError as exc:assert str(exc)=='supply_archival_executed_params'
    else:raise AssertionError('RESTART_MUTATION_ACCEPTED')
    print(json.dumps({'unchanged':'accepted','cost_mutation':'rejected','writes':0}))

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--restart':restart(Path(sys.argv[2]))
    else:unittest.main(verbosity=2)
