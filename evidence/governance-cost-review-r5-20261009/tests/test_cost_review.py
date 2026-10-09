"""Zero-network/source-pinned stage and consumer seam tests; no real grant/signature."""
import ast
import copy
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import sys
import types
from unittest.mock import patch
import unittest
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/'runtime'),str(HERE)]
from state_fixture import Fixture,put
import task_authority as a
import shared_peak_send as g
import cost_review_scope as review


class Review(Fixture):
    def setUp(self):
        super().setUp()
        modules={name:put(self.d,name,(HERE/'sources'/name).read_bytes(),True)
                 for name in review.SOURCES}
        evidence=put(self.d,'evidence.fixture',{'synthetic_only':True,'formal_acceptance':False})
        manifest=put(self.d,'manifest.fixture',{'synthetic_only':True,'manifest_id':'SYNTHETIC'})
        now=datetime.now(timezone.utc)
        permission=put(self.d,'permission.fixture',{
            'schema':'qf_existing_hermes_acceptor_qualification_v1','actor':'Hermes',
            'purpose':'INDEPENDENT_SOURCE_QUALIFICATION','owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'root_sha256':'f'*64,
            'target_manifest_sha256':manifest['sha256'],'independent_of_implementation':True,
            'not_before':now.isoformat(),'expires_at':self.v['deadline_utc'],
            'original_authority_record':evidence,'original_consumer_verification':evidence})
        self.scope={'schema':'qf_cost_four_source_independent_review_scope_v1',
            'complete_task_id':a.COMPLETE_TASK,'owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'actor':'Hermes',
            'independent_of_implementation':True,'modules':modules,'evidence':[evidence],
            'acceptance_manifest':manifest,'criteria':evidence,
            'judge_runtime_attestation':evidence,'active_root_sha256':'f'*64,
            'reviewer_permission':permission}
        self.scope_ref=put(self.d,'scope.fixture',self.scope)

    def prepare(self):return review.prepare(self.d,self.scope_ref)

    def proof(self):
        from ledger_recovery import continuation
        request=review.prepared_request(self.d)
        binding={'schema':'main_governance_qualification_shared_cap100_v1',
            'authorization_scope':'QUALIFIED_COMPLETE_TASK_NEXT_STAGE_ONLY',
            'receiver_task_id':a.RECEIVER,'currency':'CNY','provider':'deepseek','model':'deepseek-flash',
            'main_verdict':'VERIFIED_APPLICABLE_OWNER_SOURCE_CNY_RUNTIME_RESOURCE',
            'automatic_retry':False,'auto_recovery':0,'concurrency':1,
            'request_sha256':review.h(request),'registration_sha256':self.r['raw_sha256'],
            'runtime':self.v['governance_source_qualification'],'resource_binding':self.v['resource_binding'],
            'final_wire_sha256':None}
        binding_ref=put(self.d,a.REVIEW_STAGE+'.qualification.json',binding)
        value={'schema':'qf_explicit_next_stage_financial_v1','complete_task_id':a.COMPLETE_TASK,
            'receiver_task_id':a.RECEIVER,'owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'journal_sha256':self.l.rows()[-1]['sha256'],
            'stage':a.REVIEW_STAGE,'request_sha256':review.h(request),'actor':'Hermes',
            'max_potential_provider_requests':2,'local_concurrency':1,'physical_sends_max':1,
            'timeout_seconds':300,'automatic_retry':False,'qualification':binding_ref,
            'resource_binding':self.v['resource_binding']}
        ref=put(self.d,'review-stage.fixture',value)
        return ref,request,a.ref(self.d,binding_ref)

    def guard(self):
        ref,request,binding=self.proof()
        guard=g.BudgetGuard(self.d,request,binding,continuation_ref=ref)
        guard.policy_check=lambda:True
        return guard

    def wire_request(self,guard,**changes):
        request=super().wire_request(guard,**changes)
        request.extensions['timeout']={k:min(v,guard.max_seconds)
                                      for k,v in request.extensions['timeout'].items()}
        return request

    def decision(self):
        scope,_,raw=review.load_scope(self.d,self.scope_ref)
        value={'schema':'qf_cost_independent_review_decision_v1','scope_sha256':review.h(raw),
            'active_root_sha256':'f'*64,'source_hashes':review.SOURCES,
            'decision':'ACCEPTED',**{k:{'status':'PASS','findings':[]} for k in ('p0','p1','p2')}}
        return value,scope,raw

    def test_full_four_source_material_prepared_without_sdk_or_reservation(self):
        result=self.prepare();request=review.prepared_request(self.d)
        self.assertGreater(len(request),65536);self.assertLessEqual(len(request),262144)
        self.assertEqual(result['per_request_upper_micro_cny'],2228224)
        self.assertLess(2228224*6,review.MAX_REVIEW_RISK)
        self.assertEqual(len(self.l.rows()),1)
        for name in review.SOURCES:
            self.assertIn((HERE/'sources'/name).read_bytes(),request)

    def test_unknown_source_and_body_drift_fail_before_prepare(self):
        self.scope['modules']['SYNTHETIC_EXTRA']=next(iter(self.scope['modules'].values()))
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_exact_four_sources'):self.prepare()
        del self.scope['modules']['SYNTHETIC_EXTRA']
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        put(self.d,'qf_research_cashflow.py',b'# changed',True)
        with self.assertRaisesRegex(ValueError,'ref_drift'):self.prepare()

    def test_builder_and_nonindependent_scope_rejected(self):
        for actor,independent in [('Builder',True),('Hermes',False)]:
            self.scope.update(actor=actor,independent_of_implementation=independent)
            self.scope_ref=put(self.d,'scope.fixture',self.scope)
            with self.assertRaisesRegex(ValueError,'review_actor_independence'):self.prepare()

    def test_expired_permission_and_extended_task_expiry_rejected(self):
        permission=a.strict(a.ref(self.d,self.scope['reviewer_permission']))
        permission['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        self.scope['reviewer_permission']=put(self.d,'permission.fixture',permission)
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_original_expiry'):self.prepare()
        permission['expires_at']=(a.stamp(self.v['deadline_utc'])+timedelta(seconds=1)).isoformat()
        self.scope['reviewer_permission']=put(self.d,'permission.fixture',permission)
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_original_expiry'):self.prepare()

    def test_direct_unqualified_review_reservation_rejected(self):
        with self.assertRaisesRegex(ValueError,'review_requires_fixed_continuation'):
            self.l.reserve_session(a.REVIEW_STAGE,'1'*64,'Hermes')

    def test_same_ledger_retains_old_unknown_risk_and_one_send(self):
        self.reserve();self.l.physical('governance','1'*64)
        self.l.terminal('governance','UNKNOWN',local_sdk_closed=True)
        old_rows=copy.deepcopy(self.l.rows())
        self.prepare();guard=self.guard();guard.start_execution()
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],
            a.PER_SEND+a.REVIEW_SEND)
        self.assertEqual(self.l.status()['unknown_provider_stages'],['governance'])
        guard.reserve(self.wire_request(guard,max_tokens=16384))
        with self.assertRaisesRegex(RuntimeError,'second_send'):
            guard.reserve(self.wire_request(guard,max_tokens=16384))
        self.assertEqual(self.l.rows()[:len(old_rows)],old_rows)
        self.assertEqual(sum(r['kind']=='PHYSICAL' and r['stage']==a.REVIEW_STAGE for r in self.l.rows()),1)

    def test_review_replay_and_second_stage_do_not_reset_risk(self):
        self.prepare();guard=self.guard();guard.start_execution()
        with self.assertRaisesRegex(RuntimeError,'business_session_consumed_or_unknown'):
            guard.start_execution()
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.REVIEW_SEND)

    def test_late_source_drift_refuses_wire_before_physical(self):
        self.prepare();guard=self.guard();guard.start_execution()
        put(self.d,'qf_research_cashflow.py',b'# late changed',True)
        with self.assertRaisesRegex(ValueError,'ref_drift'):
            guard.reserve(self.wire_request(guard,max_tokens=16384))
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),0)

    def test_wide_material_only_review_wire_bound_tools_and_output_still_guarded(self):
        self.prepare();guard=self.guard()
        request=self.wire_request(guard,max_tokens=16384)
        self.assertGreater(len(request.read()),131072)
        g.wire(request.read(),guard.expected_user,16384,524288)
        with self.assertRaisesRegex(RuntimeError,'wire_bound'):
            g.wire(request.read(),guard.expected_user)
        for changes in ({'tools':[{'type':'function'}]},{'max_tokens':16385},{'stream':True}):
            guard.start_execution() if not guard.business_session_reserved else None
            with self.assertRaises(RuntimeError):guard.reserve(self.wire_request(guard,**changes))
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),0)

    def test_decision_source_root_hash_and_unresolved_findings_reject(self):
        value,scope,raw=self.decision()
        review.validate_decision(json.dumps(value).encode(),scope,raw)
        for key in ('source_hashes','active_root_sha256','scope_sha256'):
            bad=copy.deepcopy(value);bad[key]={} if key=='source_hashes' else '0'*64
            with self.assertRaises(ValueError):review.validate_decision(json.dumps(bad).encode(),scope,raw)
        value['p2']['findings']=['SYNTHETIC unresolved']
        with self.assertRaisesRegex(ValueError,'unresolved_findings'):
            review.validate_decision(json.dumps(value).encode(),scope,raw)

    def test_length_or_incomplete_native_result_cannot_be_signed(self):
        value={'completed':True,'failed':False,'turn_exit_reason':'max_iterations_reached(1/1)',
            'final_response':'{}'}
        observation={'complete_provider_stop':False,'final_content_sha256':review.h(b'{}')}
        self.assertFalse(g.terminal_qualified(value,observation))
        self.prepare()
        with patch.object(review,'run_original',side_effect=AssertionError('must never reach acceptor')):
            with self.assertRaises((ValueError,FileNotFoundError)):review.consume(self.d)

    def test_signature_stdout_without_matching_registry_row_not_acceptance(self):
        value,scope,_=self.decision()
        accepted={'delivery_identity':'SYNTHETIC','acceptance_path':'SYNTHETIC',
            'acceptance_sha256':'a'*64}
        registry={'active_root_sha256':'f'*64,'canonical_accepted':[]}
        with self.assertRaisesRegex(ValueError,'not_consumed'):review.verify_registry_consumption(registry,accepted,scope)
        row={'delivery_identity':'SYNTHETIC','acceptance_evidence_path':'SYNTHETIC',
            'acceptance_evidence_sha256':'a'*64,'manifest_sha256':scope['acceptance_manifest']['sha256'],
            'active_root_sha256':'f'*64,'canonical_decision':'ACCEPTED','canonical_accepted':True,
            'status':'CANONICAL_ACCEPTED','source':'signed_hub_acceptance_v3'}
        registry['canonical_accepted']=[row]
        self.assertEqual(review.verify_registry_consumption(registry,accepted,scope),row)
        row['canonical_accepted']=False
        with self.assertRaises(ValueError):review.verify_registry_consumption(registry,accepted,scope)

    def test_consumer_exception_preserves_primary_and_exclusive_no_retry(self):
        primary=KeyboardInterrupt('SYNTHETIC_PRIMARY')
        attempt=self.d/a.REVIEW_STAGE
        attempt.mkdir(mode=0o700)
        with patch.object(review,'_consume',side_effect=primary):
            with self.assertRaises(KeyboardInterrupt) as caught:review.consume(self.d)
        self.assertIs(caught.exception,primary)
        terminal=a.strict(a.read(attempt/'review-consumption-terminal.json'))
        self.assertEqual(terminal['status'],'HELD_OR_UNKNOWN')
        self.assertFalse(terminal['acceptance_claimed'])
        with patch.object(review,'_consume',side_effect=AssertionError('no retry')):
            with self.assertRaises(FileExistsError):review.consume(self.d)

    def test_actual_entry_closure_and_adjacent_drift_fail_before_sdk(self):
        import native_cost_review as entry
        runtime=HERE.parent/'runtime'
        for name,pin in entry.ENTRY_PINS.items():
            self.assertEqual(review.h((runtime/name).read_bytes()),pin)
        import native_governance_shared as native
        for name,pin in native.PINS.items():
            self.assertEqual(review.h((runtime/name).read_bytes()),pin)
        first=next(iter(entry.ENTRY_PINS))
        with patch.dict(entry.ENTRY_PINS,{first:'0'*64}):
            with self.assertRaisesRegex(RuntimeError,'adjacent_pin'):
                entry.main(['--prepare-review','--directory',str(self.d)])


    def test_original_consumer_sources_and_cli_are_exact_supported_interfaces(self):
        for name,pin in review.CONSUMERS.items():
            p=HERE/'consumer-sources'/name
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),pin)
            ast.parse(p.read_text())
        self.assertIn('--decision',(HERE/'consumer-sources/hub_canonical_accept.py').read_text())
        self.assertIn('--refresh',(HERE/'consumer-sources/canonical_delivery_registry.py').read_text())


if __name__=='__main__':unittest.main(verbosity=2)
