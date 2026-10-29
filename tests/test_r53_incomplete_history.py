"""Small public counterexamples; no private history, signature or FT claim.

Production capsule pins remain unchanged. A tiny Snapshot is injected only at
the test dependency boundary; native input publication uses existing fixtures.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE/'core/producer'),str(BASE/'producer')]
import supply_core as S
import loop as L
import continuing_plan as C
import historical_research_v1 as Research
import incomplete_history_v1 as H
spec=importlib.util.spec_from_file_location('native_fixture',BASE/'tests/test_r53_native_input_contract.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)


class IncompleteHistory(unittest.TestCase):
    def setUp(self):
        self.fixture=F.NativeInputContracts('test_bootstrap_new_version_preserves_original_parent_and_native_paths')
        self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root;self.context=self.fixture.publish();self.calls=[]
        self.production_pins=copy.deepcopy(H.PINS)
        S.atomic(self.root/'freeze/incomplete_history_policy.json',{'schema_version':1,'scope':'HUB_R282_RESULT_HISTORY_ONLY','enabled':True})
        self.specs=S.catalogue(self.root)[0]
        self.known=[]
        for spec in self.specs:
            row=spec['row'];binding={'strategy_semantic_sha256':S.semantic_hash(S.render(row,'FrozenIdentity')),
                'stage':'IS','timerange':self.context['rules']['ranges']['in_sample'],
                'data_sha256':self.context['data_sha256'],'costs':self.context['rules']['costs'],
                'evaluation':self.context['rules']['keep_rules'],'engine':self.context['rules']['engine']['version_expected'],
                'family':spec['family']}
            key=S.digest(binding);identity=[key,S.digest(binding['data_sha256']),S.digest(self.context['rules'])]
            if identity not in [x[2] for x in self.known]:self.known.append((row,binding,identity))
        self.snapshot=self.make_snapshot(1)
    def tearDown(self):self.assertEqual(H.PINS,self.production_pins)
    def make_snapshot(self,count):
        index={}
        for n,(_,_,identity) in enumerate(self.known[:count]):
            body=S.digest({'synthetic_body':n})
            index[tuple(identity)]={'producer':'SYNTHETIC_OLD','digest':body,
                'receipt':'research-result-'+S.digest(['SYNTHETIC_OLD',body]),'first_received_at':'2026-10-01T00:00:00+00:00',
                'identity':identity,'original_decision':'TEST'}
        return H.Snapshot(index,{'scope':'SYNTHETIC_TEST_ONLY_NO_SIGNATURE_CLAIM'})
    def guard(self,root):return {'ok':True,'safe_concurrency':1,'batch_size':1}
    def fake_run(self,root,job):
        self.calls.append(job['candidate_hash'])
        S.update_job(root,job['candidate_hash'],status='FAILED',reason='SYNTHETIC_CONTRACT_NO_FT')
        return 1
    def known_pending(self):
        # Generate a real source-bound job with the seed guard disabled first.
        (self.root/'freeze/incomplete_history_policy.json').unlink()
        job=S.replenish(self.root,limit=1,include_continuing=False)[0]
        S.atomic(self.root/'freeze/incomplete_history_policy.json',{'schema_version':1,'scope':'HUB_R282_RESULT_HISTORY_ONLY','enabled':True})
        _,_,identity=next(x for x in self.known if x[2][0]==job['candidate_hash'])
        self.snapshot=self.make_snapshot(len(self.known))
        self.assertEqual(self.snapshot.classify(identity)['classification'],'RETEST')
        return job
    def test_known_reference_preserves_author_receipt_time_not_a_new_discovery(self):
        identity=self.known[0][2];v=self.snapshot.classify(identity)
        self.assertEqual(v['classification'],'RETEST');self.assertEqual(v['old_original']['producer'],'SYNTHETIC_OLD')
        self.assertEqual(v['old_original']['first_received_at'],'2026-10-01T00:00:00+00:00')
        self.assertEqual(v['known_result_documents'],1);self.assertFalse(v['first_discovery_countable'])
        with self.assertRaises(H.KnownRetest):self.snapshot.require_unseen_for_execution(identity)
        unknown=self.snapshot.classify(['0'*64,'1'*64,'2'*64])
        self.assertEqual(unknown['classification'],'UNKNOWN');self.assertFalse(unknown['first_discovery_countable'])
        self.assertEqual(unknown['old_total_trial_base'],H.UNKNOWN);self.assertEqual(unknown['old_failure_base'],H.UNKNOWN)
    def test_pre_reservation_hit_creates_reference_and_continues_without_fake_old_job(self):
        with patch.object(H,'enabled_snapshot',return_value=self.snapshot):jobs=S.replenish(self.root,limit=1,include_continuing=False)
        self.assertEqual(len(jobs),1);self.assertNotEqual(jobs[0]['candidate_hash'],self.known[0][2][0])
        refs=H.verified_retests(self.root,self.snapshot);self.assertEqual(len(refs),1);self.assertFalse(refs[0]['research_executed'])
        self.assertEqual(len(S.jobs(self.root)),1);self.assertEqual(self.calls,[])
    def test_pending_hit_restart_and_next_legal_job(self):
        job=self.known_pending()
        # Leave an unknown candidate available after this one known identity.
        chosen=next(x for x in self.known if x[2][0]==job['candidate_hash'])
        self.snapshot=H.Snapshot({tuple(chosen[2]):self.snapshot.identities[tuple(chosen[2])]}, {})
        with patch.object(H,'enabled_snapshot',return_value=self.snapshot):
            self.assertEqual(L.iteration(self.root,run=self.fake_run,guard=self.guard),'PROGRESS')
            saved=next(j for j in S.jobs(self.root) if j['candidate_hash']==job['candidate_hash'])
            self.assertEqual(saved['status'],'HISTORY_RETEST');self.assertNotIn('attempt_id',saved)
            self.assertNotIn(job['candidate_hash'],self.calls);self.assertEqual(len(self.calls),1)
            p=self.root/saved['history_retest_ref'];raw=p.read_bytes()
        # New dependency object and persisted state model a restart, with no
        # in-memory seen set and no claim of a physical OS reboot.
        restarted=H.Snapshot(copy.deepcopy(self.snapshot.identities),{})
        with patch.object(H,'enabled_snapshot',return_value=restarted):
            self.assertEqual(H.settle_pending(self.root),0)
            L.iteration(self.root,run=self.fake_run,guard=self.guard)
        self.assertEqual(p.read_bytes(),raw);self.assertNotIn(job['candidate_hash'],self.calls)
    def test_other_window_cannot_be_used_as_terminal(self):
        row,binding,identity=self.known[0]
        H.remember_candidate(self.root,self.snapshot,identity[0],binding,identity[2],row)
        _,_,basis=C._basis(self.root)
        self.assertEqual(len(H.terminal_retests(self.root,self.snapshot,basis)),1)
        self.assertEqual(H.terminal_retests(self.root,self.snapshot,dict(basis,timerange='20261026-20261028')),set())
    def test_all_known_plan_closes_and_naturally_freezes_successor_without_jobs(self):
        rows=C._grid(set());self.known=[]
        for candidate in rows:
            row=candidate['row'];binding={'strategy_semantic_sha256':S.semantic_hash(S.render(row,'FrozenIdentity')),
                'stage':'IS','timerange':self.context['rules']['ranges']['in_sample'],
                'data_sha256':self.context['data_sha256'],'costs':self.context['rules']['costs'],
                'evaluation':self.context['rules']['keep_rules'],'engine':self.context['rules']['engine']['version_expected'],
                'family':candidate['family']}
            identity=[S.digest(binding),S.digest(binding['data_sha256']),S.digest(self.context['rules'])]
            self.known.append((row,binding,identity))
        snapshot=self.make_snapshot(12);state=S.state_locked(self.root)
        with patch.object(H,'enabled_snapshot',return_value=snapshot):
            first,_,_=C.options(self.root,state);self.assertEqual(len(first),12)
            old_plan=state['continuing_research']['plan_id']
            for row,binding,identity in self.known:H.remember_candidate(self.root,snapshot,identity[0],binding,identity[2],row,old_plan)
            successor,_,_=C.options(self.root,state)
        self.assertEqual(len(successor),12);self.assertEqual(state['continuing_research']['closed_plan_count'],1)
        self.assertEqual(state['continuing_research']['parent_plan'],old_plan)
        self.assertEqual(state['supply']['jobs'],[]);self.assertEqual(self.calls,[])
    def test_changed_original_reference_rejected(self):
        row,binding,identity=self.known[0];H.remember_candidate(self.root,self.snapshot,identity[0],binding,identity[2],row)
        p=next((self.root/'records/incomplete_history_retests').glob('*.json'));v=S.load(p)
        v['old_original']['first_received_at']='2026-10-02T00:00:00+00:00';S.atomic(p,v)
        with self.assertRaisesRegex(ValueError,'history_retest_reference_changed'):H.verified_retests(self.root,self.snapshot)
    def test_missing_production_capsule_fails_instead_of_zero_or_fixture_fallback(self):
        with self.assertRaisesRegex(ValueError,'history_capsule_missing_or_bound'):L.iteration(self.root,run=self.fake_run,guard=self.guard)
        self.assertEqual(self.calls,[])
    def test_unknown_attempt_and_delivery_states_not_reclassified(self):
        job=self.known_pending()
        for status in ('RESEARCHING','PACKAGED','PACK_ERROR','RECONCILE_REQUIRED'):
            state=S.load(self.root/'state/continuation.json');j=state['supply']['jobs'][0]
            j.update(status=status,attempt_id='a'*32,unknown_upload=True);S.save_state(self.root,state)
            before=dict(S.jobs(self.root)[0])
            with patch.object(H,'enabled_snapshot',return_value=self.snapshot):self.assertEqual(H.settle_pending(self.root),0)
            self.assertEqual(S.jobs(self.root)[0],before)


if __name__=='__main__':unittest.main(verbosity=2)
