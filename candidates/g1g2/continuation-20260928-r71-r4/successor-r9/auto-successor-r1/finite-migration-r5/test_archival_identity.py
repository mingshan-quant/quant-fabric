import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent/'10_scripts'))
import research_development_supply as S


class ArchivalIdentity(unittest.TestCase):
    def setUp(self):
        self.policy={'policy_id':'finite-test-01','budget':{'max_proposals':2}}
        ctx={'actual_observed_fact':19}
        params={'supply_sequence':1,'supply_policy_sha256':S.digest(self.policy),
            'challenge_nonce':S.digest({'policy':S.digest(self.policy),'sequence':1,'context':ctx})[:32],
            'timeout_seconds':300}
        self.request={'sequence':1,'policy_sha256':S.digest(self.policy),
            'context':ctx,'context_sha256':S.digest(ctx),
            'task':{'task_id':'finite-test-01-idea-01','target_node':'local-01','params':params,
                    'priority':50,'require_worker_version':'1.1.1','required_capabilities':[],
                    'source_metric':'research_development_supply','task_type':'research'}}
        self.history={'tasks':[copy.deepcopy(self.request['task'])]}

    def test_complete_executed_request_matches(self):
        S.authenticate_archival_request(self.policy,self.request,self.history)

    def test_frozen_timeout_mutation_rejected(self):
        self.request['task']['params']['timeout_seconds']=999
        with self.assertRaisesRegex(ValueError,'executed_params'):
            S.authenticate_archival_request(self.policy,self.request,self.history)

    def test_context_rehash_cannot_replace_executed_nonce(self):
        self.request['context']['actual_observed_fact']=20
        self.request['context_sha256']=S.digest(self.request['context'])
        with self.assertRaisesRegex(ValueError,'frozen_identity'):
            S.authenticate_archival_request(self.policy,self.request,self.history)

    def test_renonce_with_changed_context_still_rejected(self):
        self.request['context']['actual_observed_fact']=20
        self.request['context_sha256']=S.digest(self.request['context'])
        self.request['task']['params']['challenge_nonce']=S.digest({'policy':S.digest(self.policy),
            'sequence':1,'context':self.request['context']})[:32]
        with self.assertRaisesRegex(ValueError,'executed_params'):
            S.authenticate_archival_request(self.policy,self.request,self.history)

    def test_only_ingestion_annotations_permitted(self):
        self.history['tasks'][0]['params']['compute_profile']='observed'
        S.authenticate_archival_request(self.policy,self.request,self.history)
        self.history['tasks'][0]['params']['silent_override']=True
        with self.assertRaisesRegex(ValueError,'executed_params'):
            S.authenticate_archival_request(self.policy,self.request,self.history)

    def test_deleted_envelope_fields_rejected(self):
        for key in ('target_node','task_type','required_capabilities','require_worker_version'):
            value=copy.deepcopy(self.request)
            del value['task'][key]
            with self.assertRaisesRegex(ValueError,'frozen_identity'):
                S.authenticate_archival_request(self.policy,value,self.history)

    def test_deleted_parameter_with_null_value_rejected(self):
        self.history['tasks'][0]['params']['nullable_required']=None
        with self.assertRaisesRegex(ValueError,'executed_params'):
            S.authenticate_archival_request(self.policy,self.request,self.history)
