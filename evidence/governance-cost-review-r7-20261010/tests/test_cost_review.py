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
        root=put(self.d,'root.fixture',{'synthetic_only':True,'roles':{
            'formal_task_issuer':'Hermes','decision_owner':'Hermes'}})
        self.root_sha=root['sha256']
        now=datetime.now(timezone.utc)
        authority=put(self.d,'authority.fixture',{
            'schema':'qf_existing_hermes_review_authority_binding_v1','actor':'Hermes',
            'complete_task_id':a.COMPLETE_TASK,'owner_sha256':a.OWNER_SHA,'active_root':root,
            'role_bindings':{'format':'JSON_POINTERS','issuer':['roles','formal_task_issuer'],
                'decision_owner':['roles','decision_owner']},
            'resource_binding':self.v['resource_binding'],
            'runtime_binding':self.v['governance_source_qualification'],
            'observed_utc':now.isoformat(),'expires_at':self.v['deadline_utc']})
        targets=[]
        for role,expected in review.TARGET_SOURCES.items():
            criteria=put(self.d,role+'.criteria.fixture',{
                'schema':'qf_affected_source_review_criteria_v1',
                'criteria_id':'SYNTHETIC_CURRENT_'+role,
                'contract':'SOURCE24_PARENT_FIRST_TRANSPORT_CASHFLOW_QUALIFICATION_V1',
                'freeze_boundary':'BEFORE_INDEPENDENT_REVIEW_PREPARATION',
                'frozen_at':(now-timedelta(seconds=1)).isoformat(),
                'active_root_sha256':self.root_sha,'complete_task_id':a.COMPLETE_TASK,
                'owner_sha256':a.OWNER_SHA,'target_role':role,
                'reviewed_source_hashes':review.SOURCES,'target_source_hashes':expected,
                'checks':{key:'SYNTHETIC parser assertion; never actual qualification'
                          for key in review.CRITERIA_CHECKS}})
            if role=='historical-cashflow-replay':
                value={'cashflow_replay_scope':{'schema':'qf_historical_cashflow_replay_scope_v1',
                    'source_pins':expected,'cost_math_changed':False}}
            else:
                pins={**{('synthetic-'+str(i)+'.py'):'a'*64 for i in range(24-len(expected))},**expected}
                first=role=='first-initial-transport'
                value={'consumer_migration_scope':{'schema_version':
                    'research_supply_consumer_migration_v5_first_initial_transport' if first else
                    'research_source24_historical_parent_epoch_v1',
                    'replacement_source_pins' if first else 'source_pins':pins}}
            value['frozen_review_criteria_required']=False
            value['affected_source_review_controls']={
                'schema':'qf_affected_source_review_controls_v1','mode':review.CURRENT_CRITERIA_MODE,
                'criteria_sha256':criteria['sha256'],'criteria_id':'SYNTHETIC_CURRENT_'+role,
                'target_role':role,'reviewed_source_hashes':review.SOURCES,'target_source_hashes':expected}
            manifest=put(self.d,role+'.manifest.fixture',value)
            attestation=put(self.d,role+'.attestation.fixture',{
                'schema':'qf_actual_hermes_affected_review_runtime_attestation_v1','actor':'Hermes',
                'independent_of_implementation':True,'active_root_sha256':self.root_sha,
                'complete_task_id':a.COMPLETE_TASK,'target_role':role,'manifest_sha256':manifest['sha256'],
                'source_hashes':review.SOURCES,'runtime_source_qualification':self.v['governance_source_qualification'],
                'observed_utc':now.isoformat(),'expires_at':self.v['deadline_utc'],'sdk_version':'0.21.5',
                'sdk_source_commit':'f97608f178d1ffeca59860195ab7da295f7c8e5f',
                'original_signer_criteria_mode':'LEGACY_ACCEPTANCE_CONTRACT'})
            targets.append({'role':role,'manifest':manifest,'criteria':criteria,
                'judge_runtime_attestation':attestation})
        verification=put(self.d,'verification.fixture',{
            'schema':'qf_original_affected_review_consumer_verification_v1','verified_by':'Main',
            'onsite_thread':'019e40ff-ce83-7791-9a83-5768cfa08586','actor':'Hermes',
            'complete_task_id':a.COMPLETE_TASK,'owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'active_root_sha256':self.root_sha,
            'authority_sha256':authority['sha256'],
            'role_binding_sha256':review.h(json.dumps({'format':'JSON_POINTERS',
                'issuer':['roles','formal_task_issuer'],'decision_owner':['roles','decision_owner']},
                sort_keys=True,separators=(',',':')).encode()),
            'target_manifest_sha256s':{t['role']:t['manifest']['sha256'] for t in targets},
            'source_hashes':review.SOURCES,
            'criteria_sha256s':{t['role']:t['criteria']['sha256'] for t in targets},
            'runtime_attestation_sha256s':{t['role']:t['judge_runtime_attestation']['sha256'] for t in targets},
            'original_consumer_source_hashes':review.CONSUMERS,
            'outcome':'VERIFIED_EXISTING_ROOT_ROLE_RESOURCE_RUNTIME_CURRENT_SCOPE',
            'original_signer_criteria_mode':'LEGACY_ACCEPTANCE_CONTRACT',
            'current_batch_criteria_adopted_by':'PINNED_AFFECTED_REVIEW_ENTRY','observed_utc':now.isoformat()})
        permission=put(self.d,'permission.fixture',{
            'schema':'qf_existing_hermes_acceptor_targets_qualification_v2','actor':'Hermes',
            'purpose':'INDEPENDENT_SOURCE_QUALIFICATION','owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'root_sha256':self.root_sha,
            'target_manifest_sha256s':{t['role']:t['manifest']['sha256'] for t in targets},
            'independent_of_implementation':True,'not_before':now.isoformat(),
            'expires_at':self.v['deadline_utc'],'original_authority_record':authority,
            'original_consumer_verification':verification})
        self.scope={'schema':'qf_cost_affected_source_independent_review_scope_v2',
            'complete_task_id':a.COMPLETE_TASK,'owner_sha256':a.OWNER_SHA,
            'registration_sha256':self.r['raw_sha256'],'actor':'Hermes',
            'independent_of_implementation':True,'modules':modules,'evidence':[evidence],
            'acceptance_targets':targets,'active_root_sha256':self.root_sha,
            'reviewer_permission':permission}
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        root_patch=patch.object(review,'verify_live_root',return_value={'synthetic_only':True})
        self.patches.append(root_patch);root_patch.start()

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
        value={'schema':'qf_cost_independent_review_decision_v2','scope_sha256':review.h(raw),
            'active_root_sha256':self.root_sha,'source_hashes':review.SOURCES,
            'decision':'ACCEPTED',**{k:{'status':'PASS','findings':[]} for k in ('p0','p1','p2')}}
        return value,scope,raw

    def test_full_affected_source_material_prepared_without_sdk_or_reservation(self):
        result=self.prepare();request=review.prepared_request(self.d)
        self.assertGreater(len(request),65536);self.assertLessEqual(len(request),614400)
        self.assertEqual(result['per_request_upper_micro_cny'],2228224)
        self.assertLess(2228224*6,review.MAX_REVIEW_RISK)
        self.assertEqual(len(self.l.rows()),1)
        for name in review.SOURCES:
            self.assertIn((HERE/'sources'/name).read_bytes(),request)

    def test_unknown_source_and_body_drift_fail_before_prepare(self):
        self.scope['modules']['SYNTHETIC_EXTRA']=next(iter(self.scope['modules'].values()))
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_exact_affected_sources'):self.prepare()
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
        g.wire(request.read(),guard.expected_user,16384,1048576)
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
        registry={'active_root_sha256':self.root_sha,'canonical_accepted':[]}
        with self.assertRaisesRegex(ValueError,'not_consumed'):review.verify_registry_consumption(registry,accepted,scope,scope['acceptance_targets'][0])
        row={'delivery_identity':'SYNTHETIC','acceptance_evidence_path':'SYNTHETIC',
            'acceptance_evidence_sha256':'a'*64,'manifest_sha256':scope['acceptance_targets'][0]['manifest']['sha256'],
            'active_root_sha256':self.root_sha,'canonical_decision':'ACCEPTED','canonical_accepted':True,
            'status':'CANONICAL_ACCEPTED','source':'signed_hub_acceptance_v3'}
        registry['canonical_accepted']=[row]
        self.assertEqual(review.verify_registry_consumption(registry,accepted,scope,scope['acceptance_targets'][0]),row)
        row['canonical_accepted']=False
        with self.assertRaises(ValueError):review.verify_registry_consumption(registry,accepted,scope,scope['acceptance_targets'][0])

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


    def test_full_new_source_set_old_r3_and_missing_material_rejected(self):
        self.assertEqual(len(review.SOURCES),7)
        self.assertEqual(review.SOURCES['research_development_supply.parent-r4.py'],
            '55c22ba3c7cb01b392252cce676e00c20e34c0108af9dd989faa26d7272556d0')
        self.assertEqual(review.SOURCES['research_development_supply.py'],
            'cefda6c8299efec43559830347bf575eb9969b7e825d6479716260c9bc86df79')
        del self.scope['modules']['research_supply_migration.py']
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_exact_affected_sources'):self.prepare()

    def test_legacy_prepared_review_is_not_overwritten_or_business_reused(self):
        old=put(self.d,'cost-review-scope-reference.json',{'synthetic_legacy_r5':True})
        old_request=put(self.d,a.REVIEW_STAGE+'.request.md',b'OLD SYNTHETIC R5 MATERIAL',True)
        before=copy.deepcopy(self.l.rows())
        self.prepare()
        self.assertTrue(a.strict(a.ref(self.d,old))['synthetic_legacy_r5'])
        self.assertEqual(a.ref(self.d,old_request),b'OLD SYNTHETIC R5 MATERIAL')
        self.assertEqual(self.l.rows(),before)
        with self.assertRaises(FileExistsError):self.prepare()

    def test_distinct_targets_scope_pins_and_original_qualification_required(self):
        self.prepare()
        self.assertEqual(len(self.scope['acceptance_targets']),3)
        bad=copy.deepcopy(self.scope)
        bad['acceptance_targets'].append(bad['acceptance_targets'][0])
        ref=put(self.d,'bad-scope.fixture',bad)
        with self.assertRaisesRegex(ValueError,'review_target_bound'):review.load_scope(self.d,ref)
        bad=copy.deepcopy(self.scope);bad['acceptance_targets'][1]=bad['acceptance_targets'][0]
        ref=put(self.d,'bad-scope.fixture',bad)
        with self.assertRaisesRegex(ValueError,'review_unique_target_role'):review.load_scope(self.d,ref)
        target=self.scope['acceptance_targets'][0]
        manifest=a.strict(a.ref(self.d,target['manifest']))
        manifest['consumer_migration_scope']['source_pins']['research_development_supply.py']='0'*64
        target['manifest']=put(self.d,'wrong-parent-manifest.fixture',manifest)
        ref=put(self.d,'bad-scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_epoch_source_subset'):review.load_scope(self.d,ref)

    def test_one_manifest_registry_row_cannot_stand_in_for_another_scope(self):
        _,scope,_=self.decision()
        target=scope['acceptance_targets'][0]
        accepted={'delivery_identity':'SYNTHETIC','acceptance_path':'SYNTHETIC','acceptance_sha256':'a'*64}
        row={'delivery_identity':'SYNTHETIC','acceptance_evidence_path':'SYNTHETIC',
            'acceptance_evidence_sha256':'a'*64,'manifest_sha256':target['manifest']['sha256'],
            'active_root_sha256':self.root_sha,'canonical_decision':'ACCEPTED','canonical_accepted':True,
            'status':'CANONICAL_ACCEPTED','source':'signed_hub_acceptance_v3'}
        registry={'active_root_sha256':self.root_sha,'canonical_accepted':[row]}
        review.verify_registry_consumption(registry,accepted,scope,target)
        with self.assertRaisesRegex(ValueError,'not_consumed'):
            review.verify_registry_consumption(registry,accepted,scope,scope['acceptance_targets'][1])

    def test_whole_request_bound_rejects_extra_material_before_session_or_send(self):
        self.scope['evidence']=[put(self.d,'large-evidence-'+str(i)+'.fixture',b'x'*120000,True)
            for i in range(3)]
        self.scope_ref=put(self.d,'scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_full_material_request_bound'):self.prepare()
        self.assertEqual(len(self.l.rows()),1)
        self.assertFalse((self.d/review.REQUEST_NAME).exists())


    def test_hash_presence_without_current_criteria_semantics_rejected(self):
        target=self.scope['acceptance_targets'][0]
        target['criteria']=put(self.d,'empty-current-criteria.fixture',{'synthetic_only':True})
        self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_current_criteria_schema'):self.prepare()

    def test_historical_v9_criteria_and_wrong_source_or_root_rejected(self):
        target=self.scope['acceptance_targets'][0]
        original=a.strict(a.ref(self.d,target['criteria']))
        for key,value,error in [
            ('criteria_id','v9-r2-compatibility-repair-20260825','not_historical_or_future'),
            ('active_root_sha256','0'*64,'review_current_criteria_scope'),
            ('reviewed_source_hashes',{},'review_current_criteria_scope'),
            ('frozen_at',(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),'not_historical_or_future')]:
            bad={**original,key:value};target['criteria']=put(self.d,'bad-criteria.fixture',bad)
            self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
            with self.assertRaisesRegex(ValueError,error):self.prepare()

    def test_original_legacy_mode_not_claimed_as_new_v9_validation(self):
        target=self.scope['acceptance_targets'][0]
        manifest=a.strict(a.ref(self.d,target['manifest']))
        manifest['frozen_review_criteria_required']=True
        target['manifest']=put(self.d,'wrong-consumer-mode.fixture',manifest)
        self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'explicit_legacy'):self.prepare()

    def test_permission_body_semantics_and_actual_root_role_not_builder_boolean(self):
        permission=a.strict(a.ref(self.d,self.scope['reviewer_permission']))
        permission['original_consumer_verification']=put(self.d,'empty-verification.fixture',
            {'synthetic_only':True,'verified':True})
        self.scope['reviewer_permission']=put(self.d,'bad-permission.fixture',permission)
        self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_original_consumer_semantic_verification'):self.prepare()
        authority=a.strict(a.ref(self.d,permission['original_authority_record']))
        authority['role_bindings']['issuer']=['synthetic_only']
        permission['original_authority_record']=put(self.d,'bad-authority.fixture',authority)
        self.scope['reviewer_permission']=put(self.d,'bad-permission.fixture',permission)
        self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
        with self.assertRaisesRegex(ValueError,'review_original_root_role'):self.prepare()

    def test_runtime_attestation_wrong_sdk_source_or_target_rejected(self):
        target=self.scope['acceptance_targets'][0]
        original=a.strict(a.ref(self.d,target['judge_runtime_attestation']))
        for key,value in [('sdk_source_commit','0'*40),('manifest_sha256','0'*64),
                          ('source_hashes',{}),('original_signer_criteria_mode','V9_R2_CURRENT')]:
            target['judge_runtime_attestation']=put(self.d,'bad-attestation.fixture',{**original,key:value})
            self.scope_ref=put(self.d,'bad-scope.fixture',self.scope)
            with self.assertRaisesRegex(ValueError,'review_actual_runtime_attestation_scope'):self.prepare()

    def synthetic_native_completed(self):
        self.prepare();guard=self.guard();guard.start_execution()
        guard.reserve(self.wire_request(guard,max_tokens=16384))
        self.l.terminal(a.REVIEW_STAGE,'COMPLETE',local_sdk_closed=True,provider_terminal_observed=True)
        decision,_,_=self.decision()
        content=json.dumps(decision,separators=(',',':'))
        attempt=self.d/a.REVIEW_STAGE
        native={'completed':True,'failed':False,'turn_exit_reason':'text_response(finish_reason=stop)',
                'final_response':content}
        native_ref=put(attempt,'execution-native-result.private.json',native)
        put(attempt,'execution-terminal-cap100.json',{
            'status':'GOVERNANCE_CAPTURE_COMPLETE_NOT_ACCEPTANCE','local_sdk_closed':True,
            'native_result_sha256':native_ref['sha256']})
        raw=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':content}}],
                        'model':'deepseek-flash'}).encode()
        put(attempt,'provider-response.private',raw,True)
        put(attempt,'provider-response-metadata.json',{
            'schema':'qf_response_representation_v1','headers':{'content-type':'application/json'},
            'http_status':200,'http_complete':True,'raw_sha256':review.h(raw),'raw_bytes':len(raw)})
        put(attempt,'provider-observation.json',g.provider_observation(raw,http_complete=True,
            http_status=200,headers={'content-type':'application/json'}))
        return attempt

    def test_actual_consumer_target_loop_reads_each_result_and_registry_with_doubles_only(self):
        self.synthetic_native_completed()
        root=self.d/'synthetic-root';root.mkdir()
        python=root/'06_services/hermes/hermes-agent/venv/bin/python'
        python.parent.mkdir(parents=True);python.write_bytes(b'SYNTHETIC_NOT_EXECUTED')
        paths={name:HERE/'consumer-sources'/name for name in review.CONSUMERS}
        original_root=types.ModuleType('active_root_contract')
        original_root.__file__=str(paths['active_root_contract.py'])
        original_root.load_active_root=lambda *_:{'sha256':self.root_sha}
        calls=[];acceptances={}
        registry={'active_root_sha256':self.root_sha,'canonical_accepted':[]}
        def original_double(argv,directory,name):
            calls.append(name)
            if name=='original-registry':return registry
            role=name.removeprefix('original-acceptor-')
            target=next(t for t in self.scope['acceptance_targets'] if t['role']==role)
            self.assertEqual(argv[argv.index('--manifest')+1],str(self.d/target['manifest']['file']))
            self.assertEqual(argv[argv.index('--criteria')+1],str(self.d/target['criteria']['file']))
            raw=('SYNTHETIC_SIGNED_RECORD_NOT_A_SIGNATURE_'+role).encode()
            path=str(root/'15_hub_acceptance'/role);acceptances[path]=raw
            accepted={'status':'HUB_ACCEPTANCE_RECORDED','delivery_identity':'SYNTHETIC_'+role,
                'acceptance_path':path,'acceptance_sha256':review.h(raw)}
            registry['canonical_accepted'].append({
                'delivery_identity':accepted['delivery_identity'],'acceptance_evidence_path':path,
                'acceptance_evidence_sha256':accepted['acceptance_sha256'],
                'manifest_sha256':target['manifest']['sha256'],'active_root_sha256':self.root_sha,
                'canonical_decision':'ACCEPTED','canonical_accepted':True,'status':'CANONICAL_ACCEPTED',
                'source':'signed_hub_acceptance_v3'})
            return accepted
        def record_double(path,parent):
            return json.dumps(registry).encode() if 'registry_state' in str(path) else acceptances[str(path)]
        with patch.object(review,'ROOT',root),patch.object(review,'consumer_paths',return_value=paths),\
                patch.object(review,'require_original_acceptor_authority'),\
                patch.dict(sys.modules,{'active_root_contract':original_root}),\
                patch.object(review,'run_original',side_effect=original_double),\
                patch.object(review,'original_record',side_effect=record_double):
            result=review.consume(self.d)
        self.assertEqual(calls,['original-acceptor-'+role for role in review.TARGET_SOURCES]+['original-registry'])
        self.assertEqual(len(result['acceptor_results']),3)
        self.assertTrue(result['registry_matching_acceptance_verified'])
        self.assertEqual(result['original_signer_criteria_mode'],'LEGACY_ACCEPTANCE_CONTRACT')
        self.assertFalse(result['original_V9_R2_compatibility_branch_verified_current_batch'])
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),1)
        self.assertEqual(self.l.status()['reserved_or_committed_risk_micro_cny'],a.REVIEW_SEND)

    def test_second_target_failure_preserves_partial_intent_and_never_retries(self):
        attempt=self.synthetic_native_completed()
        root=self.d/'synthetic-root';root.mkdir()
        python=root/'06_services/hermes/hermes-agent/venv/bin/python'
        python.parent.mkdir(parents=True);python.write_bytes(b'SYNTHETIC_NOT_EXECUTED')
        paths={name:HERE/'consumer-sources'/name for name in review.CONSUMERS}
        original_root=types.ModuleType('active_root_contract');original_root.__file__=str(paths['active_root_contract.py'])
        original_root.load_active_root=lambda *_:{'sha256':self.root_sha}
        primary=KeyboardInterrupt('SYNTHETIC_SECOND_TARGET')
        calls=[]
        def original_double(argv,directory,name):
            calls.append(name)
            if len(calls)==2:raise primary
            put(directory,'preserved-first-acceptor.fixture',{'synthetic_only':True})
            return {'status':'HUB_ACCEPTANCE_RECORDED'}
        with patch.object(review,'ROOT',root),patch.object(review,'consumer_paths',return_value=paths),\
                patch.object(review,'require_original_acceptor_authority'),\
                patch.dict(sys.modules,{'active_root_contract':original_root}),\
                patch.object(review,'run_original',side_effect=original_double):
            with self.assertRaises(KeyboardInterrupt) as caught:review.consume(self.d)
        self.assertIs(caught.exception,primary)
        self.assertEqual(len(calls),2)
        self.assertTrue((attempt/'preserved-first-acceptor.fixture').exists())
        self.assertFalse(a.strict(a.read(attempt/'review-consumption-terminal.json'))['acceptance_claimed'])
        with patch.object(review,'run_original',side_effect=AssertionError('must never retry')):
            with self.assertRaises(FileExistsError):review.consume(self.d)
        self.assertEqual(sum(r['kind']=='PHYSICAL' for r in self.l.rows()),1)

    def test_original_root_text_roles_and_byte_span_identity(self):
        # The observed actual Root path is a .txt. This literal is deliberately
        # synthetic; it is not copied or attributed to the real Root authority.
        raw=b'SYNTHETIC ROOT ONLY\nHermes formal task issuer.\nHermes governance decision owner.\n'
        a1=raw.index(b'Hermes');a2=raw.index(b'Hermes',a1+1)
        binding={'format':'ORIGINAL_ROOT_TEXT_SPANS',
            'issuer':{'start_byte':a1,'end_byte':a2,'sha256':review.h(raw[a1:a2]),
                'normalized_actor':'Hermes','semantic':'FORMAL_TASK_ISSUER'},
            'decision_owner':{'start_byte':a2,'end_byte':len(raw),'sha256':review.h(raw[a2:]),
                'normalized_actor':'Hermes','semantic':'GOVERNANCE_DECISION_OWNER'}}
        review.root_roles(raw,binding)
        for change in [('sha256','0'*64),('normalized_actor','Builder'),('semantic','ARBITRARY'),('start_byte',True)]:
            bad=copy.deepcopy(binding);bad['issuer'][change[0]]=change[1]
            with self.assertRaises(ValueError):review.root_roles(raw,bad)
        with self.assertRaisesRegex(ValueError,'text_identity'):
            review.root_roles(raw.replace(b'Hermes',b'NONAME'),binding)

    def test_original_readonly_root_getter_before_reservation_current_and_drift(self):
        self.prepare()
        # This controlled root uses exact three original source bytes and the
        # real stock readonly getter, without executing signer or Registry.
        root=self.d/'synthetic-root-getter';(root/'10_scripts').mkdir(parents=True)
        for name in review.CONSUMERS:
            (root/'10_scripts'/name).write_bytes((HERE/'consumer-sources'/name).read_bytes())
        seed=root/'00_root_seed';seed.mkdir()
        authority=a.strict(a.ref(self.d,a.strict(a.ref(self.d,self.scope['reviewer_permission']))[
            'original_authority_record']))
        root_body=a.ref(self.d,authority['active_root'])
        (seed/'synthetic-root.txt').write_bytes(root_body)
        pointer={'path':str(seed/'synthetic-root.txt'),'sha256':self.root_sha}
        (seed/'current_root_package.json').write_text(json.dumps(pointer))
        self.patches[-1].stop()  # Restore exact getter under the controlled root.
        with patch.object(review,'ROOT',root):
            value=review.verify_live_root(self.d)
            self.assertEqual(value['sha256'],self.root_sha)
            pointer['sha256']='0'*64
            (seed/'current_root_package.json').write_text(json.dumps(pointer))
            with self.assertRaises(ValueError):review.verify_live_root(self.d)
        self.assertEqual(len(self.l.rows()),1)  # No SESSION/PHYSICAL or fee action.
        self.patches[-1].start()

if __name__=='__main__':unittest.main(verbosity=2)
