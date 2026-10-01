"""Authenticated-envelope fixtures, not model calls or real economic evidence."""
import copy
import json
from pathlib import Path
import random
import unittest

import research_development_supply as supply
import research_development_supply_contract as contract
from test_profile_proof import ProfileProofTests
from test_request_binding import RequestFixture

B = Path(__file__).resolve().parent.parent
OBSERVATIONS = {}
COMPLETION = {'contract': 'qf_structured_completion_v129', 'reasoning_effort': 'low', 'response_format': 'json_object'}
COMPLETION_SHA = contract.sha(json.dumps(COMPLETION, separators=(',', ':')).encode())
BASIS = 'CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN'


class CompletionFixture(RequestFixture):
    def setUp(self):
        super().setUp()
        self.policy['budget']['max_model_seconds']=240
        self.policy['worker_version']='1.1.23.122'
        self.policy['worker_identity']={'version':'1.1.23.122','source_hash':'a'*64,
            'package_hash':'b'*64,'manifest_identity_hash':'c'*64}
        self.policy['research_profile']={'contract':'qf_research_only_profile_v122',
            'guard_sha256':'d'*64,'pins_sha256':'e'*64,'policy':{
                'contract':'qf_research_only_profile_v122','max_requests':1,'max_tokens':8192,
                'max_output_bytes':131072,'timeout_seconds':240,'tools':[],'retries':0}}
        self.policy['research_profile'].update(completion_policy=copy.deepcopy(COMPLETION),
            completion_policy_sha256=COMPLETION_SHA, route_selection_basis=BASIS)
        self.reset_policy()

    def reset_policy(self):
        ref = self.put('policy.json', self.policy)
        registry = supply.load(self.root / supply.REGISTRY)
        registry['development_supply'].update(ref)
        self.put(str(supply.REGISTRY), registry)
        self.task = contract.model_request(self.policy, 1, self.context, [])
        self.request.update(task=self.task, policy_sha256=contract.digest(self.policy))
        self.save_request()

    def enrich(self, ev, proof, history):
        proof.update(completion_policy=copy.deepcopy(COMPLETION), completion_policy_sha256=COMPLETION_SHA,
            request_reasoning_effort='low', wire_requests=1,
            selected_provider='deepseek-official', selected_model='fixture-registered-model',
            wire_policy={'model': 'fixture-registered-model', 'max_tokens': 8192, 'thinking': 'enabled',
                         'reasoning_effort': 'low', 'response_format': 'json_object'},
            finish_kind='stop', turn_end_kind='completed', structured_output_valid=True,
            session_id='session-00000000-0000-4000-8000-000000000001',
            usage={'inputTokens': 900, 'cacheReadTokens': 100, 'outputTokens': 128,
                   'reasoningTokens': 90, 'totalTokens': 1128})
        usage = {'usage_records': 1, 'usage_accounting_contract': 'official_session_attempt_accounting_v129',
                 'usage_attribution_errors': [], 'usage_decode_errors': [],
                 'prompt_tokens': 1000, 'completion_tokens': 128, 'cache_read_tokens': 100,
                 'reasoning_tokens': 90, 'total_tokens': 1128}
        ev['usage'] = copy.deepcopy(usage)
        ev['research_artifact']['usage'] = copy.deepcopy(usage)
        ev['research_artifact']['run']['usage_guard_session_match'] = True

    def history(self, mutate=None):
        def edit(ev, proof, history):
            self.enrich(ev, proof, history)
            if mutate: mutate(ev, proof, history)
        return ProfileProofTests.profile_history(self, edit)

    def receive(self, mutate=None):
        return supply.received_proposal(self.root, self.request, self.history(mutate))


class CompletionTests(CompletionFixture):
    def test_worker129_opt_in_accepted_and_missing_identity_cannot_downgrade(self):
        self.policy['worker_version']='1.1.23.129'
        self.policy['worker_identity']['version']='1.1.23.129'
        self.reset_policy()
        self.assertEqual(self.receive()['status'],'RECEIVED')
        self.request['task']['params'].pop('require_research_worker_identity')
        with self.assertRaisesRegex(ValueError,'worker_identity_required'):self.receive()

    def test_worker129_or_later_cannot_drop_completion_binding(self):
        for version in ('1.1.23.129','V1.1.23.130','1.1.24.1'):
            self.policy['worker_version']=version
            self.policy['worker_identity']['version']=version.lstrip('V')
            for key in ('completion_policy','completion_policy_sha256','route_selection_basis'):
                self.policy['research_profile'].pop(key,None)
            self.reset_policy()
            with self.subTest(version=version),self.assertRaisesRegex(ValueError,'binding_required'):
                supply.validate_request(self.task,self.root)
            with self.subTest(version=version),self.assertRaisesRegex(ValueError,'binding_required'):
                self.receive()

    def test_old122_to128_policy_semantics_unchanged(self):
        for version in range(122,129):
            self.assertIsNone(supply.completion_requirement({},'1.1.23.'+str(version)))

    def test_valid_received_scoped_receipt_not_provider_attestation(self):
        supply.validate_request(self.task, self.root)
        out = self.receive()
        self.assertEqual(out['status'], 'RECEIVED')
        receipt = out['reference']['completion_verification']
        self.assertEqual(receipt['provider_served_identity'], 'UNVERIFIED')
        self.assertEqual(receipt['selected_route']['model'], 'fixture-registered-model')
        self.assertFalse(receipt['economic_evidence'])
        OBSERVATIONS['valid_receipt'] = receipt

    def test_completion_fields_copied_exactly_by_existing_request_builder(self):
        self.assertEqual(self.task['params']['require_research_profile'], self.policy['research_profile'])

    def test_legacy_policy_does_not_acquire_new_requirements(self):
        for key in ('completion_policy', 'completion_policy_sha256', 'route_selection_basis'):
            self.policy['research_profile'].pop(key)
        self.reset_policy()
        history = ProfileProofTests.profile_history(self)
        before = copy.deepcopy(history)
        result = supply.received_proposal(self.root, self.request, history)
        self.assertEqual(result['status'], 'RECEIVED')
        self.assertNotIn('completion_verification', result['reference'])
        self.assertEqual(history, before)

    def test_partial_unknown_or_null_policy_refuses_before_admission(self):
        original = copy.deepcopy(self.policy)
        cases = [('completion_policy', None), ('completion_policy_sha256', '0'*64),
                 ('route_selection_basis', 'OBSERVED_SERVER_MODEL'),
                 ('completion_policy', {**COMPLETION, 'contract': 'unknown'})]
        for key, value in cases:
            self.policy = copy.deepcopy(original)
            self.policy['research_profile'][key] = value
            self.reset_policy()
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                supply.validate_request(self.task, self.root)

    def test_opt_in_cannot_omit_worker_identity(self):
        self.request['task']['params'].pop('require_research_worker_identity')
        with self.assertRaisesRegex(ValueError, 'worker_identity_required'): self.receive()

    def test_missing_fields_and_duplicate_wire_rejected(self):
        keys = ('completion_policy','completion_policy_sha256','request_reasoning_effort','wire_requests',
                'wire_policy','finish_kind','turn_end_kind','structured_output_valid','session_id','usage')
        for key in keys:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.pop(key))
        for count in (0,2,True,1.0,'1'):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update(wire_requests=count))

    def test_wrong_completion_identity_or_wire_parameter_rejected(self):
        for key, value in [('completion_policy_sha256','0'*64),('request_reasoning_effort','max'),
                           ('completion_policy',{**COMPLETION,'response_format':'text'})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key:value}))
        for key,value in [('max_tokens',8193),('max_tokens',8192.0),('thinking','disabled'),
                          ('reasoning_effort','max'),('response_format','text'),('model','other')]:
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p['wire_policy'].update({key:value}))

    def test_length_incomplete_reasoning_or_tool_terminal_rejected(self):
        for key,value in [('finish_kind','max-tokens'),('turn_end_kind','incomplete'),
                          ('finish_kind','tool-calls'),('structured_output_valid',False),
                          ('structured_output_valid',1),('completed',False)]:
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key:value}))

    def test_unsupported_provider_or_missing_model_rejected(self):
        for key,value in [('selected_provider','other'),('selected_provider','deepseek'),
                          ('selected_model',''),('selected_model',None),('selected_model',' leading')]:
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                self.receive(lambda ev,p,h: p.update({key:value}))

    def test_no_hardcoded_model_but_optional_approved_route_enforced(self):
        def change(ev,p,h):
            p['selected_model']='another-registered-model';p['wire_policy']['model']=p['selected_model']
        self.assertEqual(self.receive(change)['status'],'RECEIVED')
        self.policy['research_profile']['approved_route']={'provider':'deepseek-official','model':'fixture-registered-model'}
        self.reset_policy()
        self.assertEqual(self.receive()['reference']['completion_verification']['route_approval'],'EXACT_FROZEN_ROUTE')
        with self.assertRaisesRegex(ValueError,'completion_route'):self.receive(change)

    def test_approved_route_invalid_declaration_fails(self):
        for route in (None,{}, {'provider':'other','model':'x'}, {'provider':'deepseek-official','model':''}):
            self.policy['research_profile']['approved_route']=route;self.reset_policy()
            with self.subTest(route=route),self.assertRaises(ValueError):supply.validate_request(self.task,self.root)

    def test_usage_guard_flag_and_each_counter_recomputed(self):
        with self.assertRaises(ValueError):
            self.receive(lambda ev,p,h:ev['research_artifact']['run'].update(usage_guard_session_match=False))
        for container in ('outer','helper'):
            for key in ('prompt_tokens','completion_tokens','cache_read_tokens','reasoning_tokens','total_tokens'):
                def corrupt(ev,p,h):
                    u=ev['usage'] if container=='outer' else ev['research_artifact']['usage'];u[key]+=1
                with self.subTest(container=container,key=key),self.assertRaises(ValueError):self.receive(corrupt)

    def test_duplicate_session_usage_and_decode_errors_rejected(self):
        for key,value in [('usage_records',2),('usage_records',True),('usage_decode_errors',['bad']),
                          ('usage_attribution_errors',['ambiguous']),('usage_accounting_contract','legacy')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.receive(lambda ev,p,h:ev['research_artifact']['usage'].update({key:value}))

    def test_explicit_zero_guard_total_is_not_missing(self):
        with self.assertRaisesRegex(ValueError,'conservation'):
            self.receive(lambda ev,p,h:p['usage'].update(totalTokens=0))
        self.assertEqual(self.receive(lambda ev,p,h:p['usage'].pop('totalTokens'))['status'],'RECEIVED')

    def test_missing_negative_bool_float_and_excess_reasoning_usage_rejected(self):
        for key,value in [('inputTokens',None),('inputTokens',True),('outputTokens',128.0),
                          ('cacheReadTokens',-1),('reasoningTokens',129),('outputTokens',8193)]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                self.receive(lambda ev,p,h:p['usage'].update({key:value}))
        with self.assertRaises(ValueError):self.receive(lambda ev,p,h:p['usage'].pop('inputTokens'))

    def test_guard_output_count_must_match_usage(self):
        with self.assertRaisesRegex(ValueError,'output_count'):self.receive(lambda ev,p,h:p.update(output_tokens=127))

    def test_usage_normalization_fuzz_and_bounds(self):
        rng=random.Random(129)
        for i in range(200):
            n=rng.randrange(100000);cache=rng.randrange(10000);out=rng.randrange(8193);reason=rng.randrange(out+1)
            guard={'inputTokens':n,'cacheReadTokens':cache,'outputTokens':out,'reasoningTokens':reason,'totalTokens':n+cache+out}
            normalized=supply.completion_usage(guard,guard=True)
            self.assertEqual(normalized,supply.completion_usage(normalized))
            self.assertEqual(normalized['prompt_tokens'],n+cache)
            bad={**guard,'totalTokens':n+cache+out+1}
            with self.assertRaises(ValueError):supply.completion_usage(bad,guard=True)
        OBSERVATIONS['deterministic_usage_cases']=200

    def test_replay_same_receipt_and_existing_history_unchanged(self):
        history=self.history();before=copy.deepcopy(history)
        files={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        outputs=[supply.received_proposal(self.root,self.request,history) for _ in range(10)]
        self.assertTrue(all(x==outputs[0] for x in outputs));self.assertEqual(history,before)
        self.assertEqual(files,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_failed_execution_still_settles_not_promoted(self):
        result=self.receive(lambda ev,p,h:ev.update(status_ok=False,failure_reason='QF_TOKEN_LIMIT_REACHED'))
        self.assertEqual(result['status'],'EXECUTION_FAILURE')
        self.assertNotIn('completion_verification',result['reference'])

    def test_existing_authentication_and_runtime_pins_remain_binding(self):
        for key,value in [('authenticated_scope','anonymous'),('runtime_identity_match',False)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.receive(lambda ev,p,h:h['evidence_index'][0]['producer_attestation'].update({key:value}))

    def test_official_runtime_stub_receipt_is_compatible(self):
        raw=json.loads((B/'evidence/official-runtime-fixture.json').read_bytes())
        proof=next(x['receipt'] for x in raw['results'] if x['mode']=='valid')
        normalized={'prompt_tokens':1854,'completion_tokens':200,'cache_read_tokens':100,'reasoning_tokens':0,'total_tokens':2054}
        usage={**normalized,'usage_records':1,'usage_decode_errors':[],'usage_attribution_errors':[],
               'usage_accounting_contract':'official_session_attempt_accounting_v129'}
        ev={'model_response':{},'usage':usage,'research_artifact':{'usage':copy.deepcopy(usage),
              'run':{'usage_guard_session_match':True}}}
        result=supply.verify_completion_proof(ev,self.policy['research_profile'],proof)
        self.assertEqual(result['usage'],normalized)
        self.assertEqual(result['provider_served_identity'],'UNVERIFIED')
        OBSERVATIONS['official_runtime_fixture_scope']='Stored in-memory SSE receipt, not a new model call or Windows paid-run proof'


class PreimageGapTests(CompletionFixture):
    def test_restored_r3_reproduces_receiver_gap_without_changing_history(self):
        history=self.history(lambda ev,p,h:p.update(wire_requests=2))
        before=copy.deepcopy(history)
        self.assertEqual(supply.received_proposal(self.root,self.request,history)['status'],'RECEIVED')
        self.assertEqual(history,before)
        OBSERVATIONS['preimage_gap']='R3 accepts wire_requests=2; restored legacy behavior only, not repaired safety'
