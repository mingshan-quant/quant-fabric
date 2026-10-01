"""Captured exposed development packet replay; no call, admission or signature."""
import copy
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'candidate/10_scripts'),str(HERE/'source/10_scripts')]
import research_material_contract as C
import research_material_projection as P
from research_development_supply_contract import digest

class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        capture=json.loads(sorted((HERE/'evidence').glob('context-*.json'))[-1].read_bytes())
        cls.files={x['path']:x['value'] for x in capture['files']}
        cls.policy=next(v for k,v in cls.files.items() if k.endswith('successor-10/policy.json'))
        cls.prior=next(v for k,v in cls.files.items() if k.endswith('/001/request.json'))
        cls.initial=next(v for k,v in cls.files.items() if k.endswith('/initial-material.json'))
        cls.decision=next(v for k,v in cls.files.items() if k.endswith('/001/decision.json'))
        manifest=cls.files[cls.initial['source_inputs']['manifest']['path']]
        task=cls.files[cls.initial['source_inputs']['task']['path']]
        proof={'projection':cls.prior['context']['material_projection'],'descriptor':cls.initial}
        cls.summary=C._summary(proof,manifest,task,cls.policy['risk_limits'],True)
        cls.scope=proof['projection']['feature_scope']
    def packet(self):
        context=copy.deepcopy(self.prior['context']);old=context.pop('material_initial')
        context['previous_proposals']=[{'status':self.decision['status'],
            'projection':'advisory_excerpts_v1_not_full_decision','scope':'proposal_or_engineering_not_economic_reject'}]
        context['expression_previous_abstention']={'schema_version':'expression_previous_abstention_v1',
            'task_id':self.prior['task']['task_id'],'prior_decision_sha256':digest(self.decision),
            'source_evidence_sha256':self.decision['source_reference']['sha256'],
            'limitations':self.decision['reopen_if'],'addressed_limitation_sha256':'5'*64,
            'role':'HISTORICAL_PLANNING_LIMITATIONS_NOT_ECONOMIC_REJECTION'}
        context['material_reopen']={'schema_version':'supply_material_reopen_context_v1',
            'request_contract':'typed_material_guidance_v3','descriptor_reference':{'path':'TEST_NOT_REGISTERED/reopen.json','sha256':'1'*64},
            'projection_reference':old['projection_reference'],'authority_reference':old['authority_reference'],
            'material_fingerprint':old['material_fingerprint'],'prior_decision_sha256':digest(self.decision),
            'source_sequence':1,'target_sequence':2,
            'expression_migration_reference':{'path':'TEST_NOT_REGISTERED/migration.json','sha256':'2'*64}}
        context['expression_capability']={'schema_version':'research_expression_context_v1',
            'capability':{'schema_version':'research_expression_capability_v1','execution_schema':'deterministic_hypothesis_dsl_v3',
                'operators':['add','subtract','divide'],'missing_value_policy':'propagate_missing_no_fill',
                'prior_feature_operands_only':True,'economic_or_resource_effect':'NONE'},
            'renderer':{'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':'3'*64},'migration_scope_sha256':'4'*64}
        template=self.files[self.policy['template']['path']]
        return P.build_material_request(self.policy,2,context,template['model_observations'],
            C.grammar(self.scope,self.summary,True,True))
    def test_exact_captured_packet_transport_capacity(self):
        task=self.packet();proof=P.request_transport_proof(task)
        self.assertLessEqual(proof['conservative_argv_utf16_units'],P.MAX_ARGV_UTF16)
        self.assertEqual(task['task_id'],self.policy['policy_id']+'-idea-02')
        print(json.dumps({'transport':proof,'evidence_class':'BUILDER_CAPTURED_EXPOSED_PACKET_REPLAY_NOT_AUTHORIZATION'}))
    def test_explicit_v3_advertised_not_v2_skeleton(self):
        request=self.packet()['params']['research_request']
        self.assertIn('"schema_version":"deterministic_hypothesis_dsl_v3"',request)
        self.assertNotIn('No cross-feature divide/ratio/subtract/add operator',request)
        self.assertIn('zero_denominator_policy',request)
    def test_same_preview_and_full_coverage_distinct(self):
        self.assertEqual(self.summary['model_preview']['projection_rows'],48)
        self.assertGreater(self.summary['verified_archive_coverage']['total_member_bars'],48)
        self.assertTrue(self.summary['preview_rows_are_not_a_lookback_cap'])
        self.assertIn('NOT_PROVEN',self.summary['historical_as_of_revision_availability'])
    def test_replay_is_identical(self):self.assertEqual(self.packet(),self.packet())
    def test_all_abstention_reasons_remain_visible(self):
        request=self.packet()['params']['research_request']
        for limitation in self.decision['reopen_if']:
            self.assertIn(json.dumps(limitation,ensure_ascii=True)[1:-1],request)
    def test_lossless_rows_keep_every_value(self):
        original=self.prior['context']['material_projection']
        observations=self.packet()['params']['input_artifact']['observations']
        visible=next(x['projection'] for x in observations if x.get('kind')=='frozen_material_projection')
        self.assertEqual(visible['ohlcv']['rows'],[row[1:] for row in original['ohlcv']['rows']])
        self.assertEqual(visible['feature_materials'][0]['rows'],[row[1:] for row in original['feature_materials'][0]['rows']])
        self.assertEqual(visible['transport_view']['timestamp_ms']['start_ms'],original['ohlcv']['rows'][0][0])
    def test_frozen_policy_and_old_packet_unchanged(self):
        before=copy.deepcopy((self.policy,self.prior,self.initial,self.decision));self.packet()
        self.assertEqual(before,(self.policy,self.prior,self.initial,self.decision))
    def test_unsupported_fill_not_advertised(self):
        request=self.packet()['params']['research_request']
        self.assertIn('never fill/clamp',request)
        self.assertIn('lag>=1',request)

if __name__=='__main__':unittest.main(verbosity=2)
