"""Receiver policy version and non-thinking proof, using inherited raw bindings."""
import copy
import json
import unittest
from test_completion_r4 import CompletionFixture, COMPLETION, COMPLETION_SHA
import research_development_supply as s

NEW={'contract':'qf_structured_completion_v130','reasoning_effort':'none',
     'response_format':'json_object','thinking':'disabled'}
NEW_SHA=s.sha(json.dumps(NEW,separators=(',',':')).encode())


class R5Tests(CompletionFixture):
    def setUp(self):
        super().setUp()
        self.policy['worker_version']='1.1.23.130'
        self.policy['worker_identity']['version']='1.1.23.130'
        self.policy['research_profile'].update(completion_policy=copy.deepcopy(NEW),completion_policy_sha256=NEW_SHA)
        self.reset_policy()

    def enrich(self,ev,proof,history):
        super().enrich(ev,proof,history)
        proof.update(completion_policy=copy.deepcopy(NEW),completion_policy_sha256=NEW_SHA,
                     request_reasoning_effort='none')
        proof['wire_policy'].update(thinking='disabled',reasoning_effort='none')
        proof['usage']['reasoningTokens']=0
        ev['usage']['reasoning_tokens']=0
        ev['research_artifact']['usage']['reasoning_tokens']=0

    def test_valid_130_full_authenticated_receive(self):
        s.validate_request(self.task,self.root)
        result=self.receive()
        self.assertEqual(result['status'],'RECEIVED')
        proof=result['reference']['completion_verification']
        self.assertEqual(proof['wire_policy']['thinking'],'disabled')
        self.assertEqual(proof['usage']['reasoning_tokens'],0)
        self.assertEqual(proof['provider_served_identity'],'UNVERIFIED')

    def test_worker130_cannot_select_legacy_policy(self):
        self.policy['research_profile'].update(completion_policy=copy.deepcopy(COMPLETION),completion_policy_sha256=COMPLETION_SHA)
        self.reset_policy()
        with self.assertRaisesRegex(ValueError,'binding_required_for_worker130'):
            s.validate_request(self.task,self.root)

    def test_worker129_cannot_claim_130_ability(self):
        self.policy['worker_version']='1.1.23.129'
        self.policy['worker_identity']['version']='1.1.23.129'
        self.reset_policy()
        with self.assertRaisesRegex(ValueError,'worker_too_old'):
            s.validate_request(self.task,self.root)

    def test_non_thinking_wire_no_fallback(self):
        for key,value in [('thinking','enabled'),('reasoning_effort','low'),
                          ('reasoning_effort','max'),('max_tokens',16384),
                          ('response_format','text')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                self.receive(lambda e,p,h:p['wire_policy'].update({key:value}))

    def test_observed_reasoning_conflicts_even_with_consistent_usage(self):
        def mutate(e,p,h):
            p['usage']['reasoningTokens']=1
            e['usage']['reasoning_tokens']=1
            e['research_artifact']['usage']['reasoning_tokens']=1
        with self.assertRaisesRegex(ValueError,'non_thinking_reasoning_usage'):
            self.receive(mutate)

    def test_terminal_failure_never_promoted_by_new_receiver(self):
        out=self.receive(lambda e,p,h:e.update(status_ok=False,failure_reason='QF_TOKEN_LIMIT_REACHED'))
        self.assertEqual(out['status'],'EXECUTION_FAILURE')
        self.assertNotIn('model',out)

    def test_partial_length_and_missing_fields_stay_fail_closed(self):
        for key,value in [('finish_kind','max-tokens'),('completed',False),
                          ('structured_output_valid',False),('wire_requests',2),
                          ('completion_policy_sha256','0'*64)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.receive(lambda e,p,h:p.update({key:value}))

    def test_policy_unknown_extra_and_unbound_hash_rejected(self):
        for policy in ({**NEW,'contract':'future'}, {**NEW,'extra':True},
                       {**NEW,'thinking':'enabled'}):
            self.policy['research_profile']['completion_policy']=policy
            self.policy['research_profile']['completion_policy_sha256']=s.sha(json.dumps(policy,separators=(',',':')).encode())
            self.reset_policy()
            with self.assertRaises(ValueError):s.validate_request(self.task,self.root)

    def test_valid130_replay_is_read_only(self):
        history=self.history();raw=copy.deepcopy(history)
        self.assertEqual(s.received_proposal(self.root,self.request,history),s.received_proposal(self.root,self.request,history))
        self.assertEqual(history,raw)


class PreimageTest(R5Tests):
    def test_preimage_missing130_support_reproduced(self):
        with self.assertRaisesRegex(ValueError,'proposal_completion_policy'):
            s.validate_request(self.task,self.root)
