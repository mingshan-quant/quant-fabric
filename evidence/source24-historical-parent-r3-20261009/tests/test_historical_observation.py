"""Actual pinned controller + synthetic readonly canonical SQLite.

Pure cost arithmetic/native capsule are doubles (covered by cashflow R1).
Controller source/claim/result checks, SQLite reader and expiry are real.
No Provider, dispatch, real original database, fake time or acceptance.
python -I -B tests/test_historical_observation.py
"""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'candidate'),str(HERE/'deps'),str(HERE)]
import research_development_supply as supply
import research_program_controller as controller
from synthetic_historical_fixture import Fixture


class HistoricalObservation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='qf-history-observation-synthetic-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.f=Fixture(self.root)
        self.f.params.update(require_native_execution_contract_v1=True,timerange='SYNTHETIC',
            require_cashflow_worker_identity={'version':'SYNTHETIC','package_hash':'1'*64,
                'source_hash':'2'*64,'manifest_identity_hash':'3'*64},
            research_input_artifact={'research_identity':'SYNTHETIC','artifact_id':'SYNTHETIC',
                'artifact_version':'SYNTHETIC','bundle_sha256':'4'*64,'manifest_sha256':'5'*64},
            execution_contract_sha256='6'*64,cashflow_evidence_contract={'synthetic':True})
        self.f.taskref=self.f.put(self.f.taskref['path'],self.f.task)
        trial=self.f.parent['trials'][0]
        trial.update(task_payload_sha256=self.f.taskref['sha256'],experiment_kind='MECHANISM',
            independent_mechanism_increment=False,research_identity={
                'mechanism':'SYNTHETIC','information_source':'SYNTHETIC',
                'intervention':'SYNTHETIC','window':'SYNTHETIC','cost_model':'SYNTHETIC'})
        self.f.parent.update(schema_version=controller.SCHEMA,owner_contract='SYNTHETIC_ONLY',
            expires_at='2000-01-01T00:00:00Z',research_only=True,no_real_funds=True,
            no_automatic_promotion=True,sample_class=supply.SAMPLE,
            budget={'max_executions':1,'max_task_seconds':60},review_consumer='SYNTHETIC')
        self.f.parentref=self.f.put(self.f.parentref['path'],self.f.parent)
        self.f.registry['programs'][1].update(self.f.parentref)
        self.f.put(str(supply.REGISTRY),self.f.registry)
        self.f.descriptor.update(parent_program=self.f.parentref,parent_task=self.f.taskref)
        self.f.refresh()
        self.params=copy.deepcopy(self.f.params)
        self.params.update(research_program_id=self.f.parent['program_id'],
            research_program_trial_id='SYNTHETIC-trial',
            research_program_sha256=controller.digest(self.f.parent),
            research_semantic_sha256=controller.digest(trial['research_identity']))
        self.claim={'task_id':'SYNTHETIC-task','params':self.params,
            'claim_id':'SYNTHETIC-claim','status':'claimed'}
        self.completed={**self.claim,'status':'completed'}
        self.native_calls=[]
        self.native=types.ModuleType('native_execution_result_custody')
        def recompute(*args):
            self.native_calls.append(args)
            return {'synthetic_only':True,'conformant':True}
        self.native.recompute_received=recompute
        self.review=types.ModuleType('research_program_review')
        self.review.reviewed_termination=lambda *args,**kwargs:None
        self.review.reviewed_context=self.f.review.reviewed_context
        self.cash={'strategy':'SyntheticParent','contract_sha256':controller.digest(
            self.params['cashflow_evidence_contract']),'valid':True,'complete':True}
        self.ev={'task_id':'SYNTHETIC-task','node_id':'local-01','status_ok':True,
            'timerange':'SYNTHETIC','external_fetch_allowed':False,
            'structured_backtest_result':{'synthetic_only':True},
            'research_input_artifact':{**self.params['research_input_artifact'],'ok':True},
            'deterministic_validator_metadata':{'runtime_audit_valid':True,
                'execution_contract_sha256':'6'*64}}
        self.row={'task_id':'SYNTHETIC-task','evidence_type':'freqtrade_min_backtest',
            'stored_as':'SYNTHETIC-evidence.json','evidence_id':'SYNTHETIC-evidence',
            'producer_attestation':{'attestation_status':'VERIFIED',
                'runtime_identity_match':True,'authenticated_scope':'node_bound','conflicts':False,
                'lineage':{'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim'},
                'runtime_identity':{'worker_version':'SYNTHETIC','package_hash':'1'*64,
                    'source_hash':'2'*64,'manifest_identity_hash':'3'*64}}}
        self.write_evidence()
        db=self.root/'14_ledgers/v8_canonical_core.sqlite3'
        self.db=db
        db.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(db) as c:
            c.execute('CREATE TABLE outbox(ledger_path TEXT,payload_json TEXT,commit_seq INTEGER,ordinal INTEGER)')
            c.execute('CREATE TABLE commits(commit_seq INTEGER,created_at TEXT)')
            for seq in (11,12,13):c.execute('INSERT INTO commits VALUES(?,?)',(seq,'SYNTHETIC'))
            for seq,value,path in [(11,self.claim,'tasks.jsonl'),(12,self.row,'evidence_index.jsonl'),
                                    (13,self.completed,'tasks.jsonl')]:
                c.execute('INSERT INTO outbox VALUES(?,?,?,0)',
                    (str(self.root/'14_ledgers'/path),json.dumps(value),seq))
        self.mocks=[
            patch.dict(sys.modules,{'native_execution_result_custody':self.native,
                                    'research_program_review':self.review}),
            patch.object(controller,'development_scope',return_value=True),
            patch.object(controller,'evidence_outcome',side_effect=lambda *args:self.cash),
            patch.object(controller,'branch_class',return_value='SYNTHETIC'),
            patch.object(controller,'interpretation',return_value=copy.deepcopy(
                self.f.evidence['SYNTHETIC-trial']['development_interpretation']))]
        for mock in self.mocks:mock.start();self.addCleanup(mock.stop)
        self.original_registry=(self.root/supply.REGISTRY).read_bytes()

    def write_evidence(self):
        self.f.evref=self.f.put('03_evidence/inbox/SYNTHETIC-evidence.json',self.ev)
        self.f.descriptor['parent_evidence']=self.f.evref
        self.f.refresh()
        self.row['content_sha256']=self.f.evref['sha256']

    def select(self):
        return supply._historical_selection(self.root,self.f.policy,self.f.registry,2)

    def update_row(self,seq,value):
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE outbox SET payload_json=? WHERE commit_seq=?',(json.dumps(value),seq))

    def test_real_installed_controller_source_is_exact(self):
        self.assertEqual(hashlib.sha256(Path(controller.__file__).read_bytes()).hexdigest(),
            '962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd')

    def test_expired_historical_evidence_uses_real_readonly_runtime(self):
        database_before=hashlib.sha256(self.db.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,'program_expired'):
            controller.program_runtime(self.f.parent,self.root)
        calls=len(self.native_calls)
        _,parent,selection,evidence,*_=self.select()
        self.assertEqual(parent['expires_at'],'2000-01-01T00:00:00Z')
        self.assertEqual(selection,{'status':'HISTORICAL_OBSERVATION_ONLY','execution_eligible':False})
        self.assertIn('SYNTHETIC-trial',evidence)
        self.assertEqual(len(self.native_calls),calls+1)
        self.assertEqual((self.root/supply.REGISTRY).read_bytes(),self.original_registry)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(),database_before)

    def test_context_retains_actual_latest_and_historical_only_parent(self):
        value=supply.selected_compact_context(self.f.latest,self.f.selection,{},self.f.rounds,
            self.root,self.f.policy,self.f.registry,2)
        self.assertEqual(value['predecessor_program'],self.f.latest['program_id'])
        self.assertEqual(value['parent_trial'],'SYNTHETIC-trial')
        self.assertEqual(value['historical_parent']['parent_program'],self.f.parentref)
        self.assertEqual(value['latest_predecessor_feedback']['predecessor_program'],self.f.latest['program_id'])
        self.assertEqual(value['independent_positive_claim'],False)

    def test_no_explicit_history_choice_keeps_old_context_path(self):
        policy=copy.deepcopy(self.f.policy);del policy['historical_parent_selection']
        with patch.object(controller,'observed_program_evidence',side_effect=AssertionError('no history read')):
            value=supply.selected_compact_context(self.f.latest,self.f.selection,{},self.f.rounds,
                self.root,policy,self.f.registry,2)
        self.assertNotIn('historical_parent',value)
        self.assertIsNone(value['parent_trial'])

    def test_current_dispatch_still_rejects_expiry_and_no_fake_now(self):
        with self.assertRaisesRegex(ValueError,'program_expired'):
            controller.select_trial(self.f.parent,[],{},datetime.now(timezone.utc))
        with self.assertRaisesRegex(ValueError,'program_expired'):
            controller.validate_program(self.f.parent,datetime.now(timezone.utc))

    def test_bad_program_contract_is_not_archived_permission(self):
        self.f.parent['no_real_funds']=False
        self.f.parentref=self.f.put(self.f.parentref['path'],self.f.parent)
        self.f.registry['programs'][1].update(self.f.parentref)
        self.f.descriptor['parent_program']=self.f.parentref
        self.f.put(str(supply.REGISTRY),self.f.registry);self.f.refresh()
        with self.assertRaisesRegex(ValueError,'program_boundary:no_real_funds'):self.select()

    def test_nonterminal_latest_claim_blocks_historical_parent(self):
        self.completed['status']='claimed';self.update_row(13,self.completed)
        with self.assertRaisesRegex(ValueError,'program_in_flight'):self.select()

    def test_unknown_or_missing_latest_status_not_terminal(self):
        for status in ('UNKNOWN',None):
            self.completed['status']=status;self.update_row(13,self.completed)
            with self.assertRaisesRegex(ValueError,'program_in_flight'):self.select()

    def test_another_program_task_in_flight_blocks(self):
        other=copy.deepcopy(self.claim);other['task_id']='SYNTHETIC-other'
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO outbox VALUES(?,?,?,0)',
                (str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(other),14))
        with self.assertRaisesRegex(ValueError,'program_in_flight'):self.select()

    def test_canonical_claim_authentication_remains_real(self):
        self.row['producer_attestation']['lineage']['claim_id']='SYNTHETIC-forged'
        self.update_row(12,self.row)
        with self.assertRaisesRegex(ValueError,'result_authenticated_claim_binding'):self.select()

    def test_canonical_worker_identity_still_checked(self):
        self.row['producer_attestation']['runtime_identity']['source_hash']='7'*64
        self.update_row(12,self.row)
        with self.assertRaisesRegex(ValueError,'result_worker_identity_mismatch:source_hash'):self.select()

    def test_body_hash_and_native_custody_failures_not_ignored(self):
        (self.root/self.f.evref['path']).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'reference_drift'):self.select()
        self.write_evidence();self.update_row(12,self.row)
        with patch.object(self.native,'recompute_received',
            side_effect=ValueError('native_execution_custody:SYNTHETIC_REJECT')):
            with self.assertRaisesRegex(ValueError,'native_execution_custody:SYNTHETIC_REJECT'):self.select()

    def test_registry_must_remain_disabled_history(self):
        self.f.registry['programs'][1]['enabled']=True
        with self.assertRaisesRegex(ValueError,'latest_predecessor_changed'):self.select()

    def test_late_selected_reference_drift_is_preserved_and_rejected(self):
        original=controller.observed_program_evidence
        def changed(*args,**kwargs):
            result=original(*args,**kwargs)
            (self.root/self.f.taskref['path']).write_bytes(b'{}')
            return result
        with patch.object(controller,'observed_program_evidence',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'reference_drift'):self.select()
        self.assertEqual((self.root/self.f.taskref['path']).read_bytes(),b'{}')


if __name__=='__main__':unittest.main(verbosity=2)
