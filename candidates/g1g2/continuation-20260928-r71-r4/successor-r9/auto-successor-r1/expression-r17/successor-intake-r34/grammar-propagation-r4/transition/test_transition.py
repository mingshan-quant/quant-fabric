"""Bounded offline tests; authority seams are mocked, never called accepted."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import replay_real as replay

HERE = replay.HERE
CLASSIFIER = replay.setup()
EV, EXPECTED, ORIGINAL_DECISION = replay.inputs()
RAW_REQUEST = json.loads((replay.R34 / 'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/requests/001/request.json').read_bytes())
CONTRACT = sys.modules['research_development_supply_contract']
MIGRATION = replay.module('research_supply_migration', HERE / 'candidate/10_scripts/research_supply_migration.py')
REOPEN = replay.module('research_development_material_reopen', HERE / 'candidate/10_scripts/research_development_material_reopen.py')
SUPPLY = replay.module('research_development_supply', HERE / 'candidate/10_scripts/research_development_supply.py')
sys.modules['research_proposal_abstention'] = CLASSIFIER
POLICY = json.loads((HERE / 'baseline/policy11.json').read_bytes())
INTERFACE = replay.module('research_proposal_interface', HERE.parent / 'candidate/10_scripts/research_proposal_interface.py')

def ref(path, sha):
    return {'path':path, 'sha256':sha}

REQUEST_REF = ref('11_packages/research_supply/'+POLICY['policy_id']+'/requests/001/request.json', 'b62d76ebb243ed502ff43d1841d4a2129285218cc47c8a7cb6837aaa8c684b99')
DECISION_REF = {**REQUEST_REF, 'path': REQUEST_REF['path'].replace('request.json','decision.json'),
                'sha256':'3619a904a97e330acebf6de16fe862899f7f7573e36373a5857e66146ac5f1d4'}
EVIDENCE_REF = ref(str(Path(ORIGINAL_DECISION['source_reference']['path']).relative_to('/opt/quant-fabric')), '282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87')
POLICY_REF = ref('11_packages/research_supply/'+POLICY['policy_id']+'/policy.json', '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863')
SCOPE = {'schema_version':MIGRATION.PROMPT_CAPABILITY_SCHEMA, 'policy':POLICY_REF,
    'reopen_basis':{'prior_request':REQUEST_REF,'prior_decision':DECISION_REF,'prior_evidence':EVIDENCE_REF,
                    'negative_interpretation_reference':ref('04_reports/prospective-negative.json','a'*64)}}
BINDING = {'policy':POLICY_REF, 'prior_request':REQUEST_REF, 'prior_decision':DECISION_REF,
           'prior_evidence':EVIDENCE_REF, 'task_id':EV['task_id'],
           'params_sha256':CLASSIFIER._sha(CLASSIFIER._json(EXPECTED,sort_keys=True))}
MARKER = {'schema_version':MIGRATION.REQUEST_GRAMMAR['schema_version'],
          'execution_schema':'deterministic_hypothesis_dsl_v3',
          'renderer':ref('10_scripts/deterministic_hypothesis_dsl.py', MIGRATION.EXISTING_V3_RENDERER_SHA)}

class RealNegativeTests(unittest.TestCase):
    def test_original_v1_rejects_real_13_key_response(self):
        self.assertFalse(CLASSIFIER.verified_null_execution_abstention(EV, EXPECTED))
        result=replay.diagnose(CLASSIFIER._classify,EV,EXPECTED)
        self.assertEqual(result['first_failure']['line'],89)

    def test_all_v2_guards_execute_on_untouched_real_case(self):
        before=copy.deepcopy(EV)
        value=CLASSIFIER.verified_format_rejected_semantic_abstention_v2(EV,EXPECTED,SCOPE,binding=BINDING)
        self.assertEqual(value['status'],'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION')
        self.assertEqual(value['original_model_sha256'],'b1de65aed03a663088a619e0933f987fdd7929480a0533a2996a592fafd52caf')
        self.assertEqual(value['completion_verification']['usage']['total_tokens'],9463)
        self.assertFalse(value['original_format_valid'])
        self.assertFalse(value['positive_admission'])
        self.assertEqual(before,EV)
        self.assertEqual(len(EV['model_response']),13)

    def test_foreign_policy_evidence_decision_request_substitutions(self):
        for key in ('policy','prior_request','prior_decision','prior_evidence'):
            for field,value in (('sha256','f'*64),('path','foreign/'+key+'.json')):
                with self.subTest(key=key,field=field):
                    scope=copy.deepcopy(SCOPE)
                    target=scope['policy'] if key=='policy' else scope['reopen_basis'][key]
                    target[field]=value
                    self.assertFalse(CLASSIFIER.verified_format_rejected_semantic_abstention_v2(EV,EXPECTED,scope,binding=BINDING))

    def test_foreign_task_or_expected_params_rejected(self):
        for key,value in (('dedup_key','other-policy-idea-01'),('challenge_nonce','other')):
            expected=copy.deepcopy(EXPECTED);expected[key]=value
            self.assertFalse(CLASSIFIER.verified_format_rejected_semantic_abstention_v2(EV,expected,SCOPE,binding=BINDING))

    def test_v1_scope_never_activates_v2(self):
        scope=copy.deepcopy(SCOPE);scope['schema_version']=MIGRATION.SCHEMA
        self.assertFalse(CLASSIFIER.verified_format_rejected_semantic_abstention_v2(EV,EXPECTED,scope,binding=BINDING))

    def test_real_mutations_fail_closed(self):
        changes=[(('model_response','type'),'json_schema'),(('model_response','abstain'),False),
                 (('model_response','freqtrade_followup','execution_contract'),{}),
                 (('model_response','freqtrade_followup','parent_lineage'),'foreign'),
                 (('model_response','challenge_nonce'),'foreign'),
                 (('model_output_sha256',),'f'*64),(('output_envelope_sha256',),'f'*64),
                 (('research_artifact','parsed_response','type'),'other'),
                 (('research_artifact','run','profile_proof','wire_requests'),2),
                 (('research_artifact','run','profile_proof','completed'),False),
                 (('research_artifact','run','profile_preflight','credentials_read_or_copied'),True),
                 (('research_artifact','run','profile_preflight','model_calls'),1),
                 (('research_artifact','run','usage_guard_session_match'),False),
                 (('research_artifact','run','stdout_sha256'),'f'*64),
                 (('usage','total_tokens'),0),(('task_id',),'foreign-idea-01'),
                 (('input_binding_valid',),False),(('response_schema_errors',),['other']),
                 (('helper_execution_valid',),True),(('status_ok',),True),
                 (('probe','timeout'),True),(('research_artifact','prompt_transport','shell'),True)]
        for path,value in changes:
            with self.subTest(path=path):
                ev=copy.deepcopy(EV);target=ev
                for key in path[:-1]:target=target[key]
                target[path[-1]]=value
                self.assertFalse(CLASSIFIER.verified_format_rejected_semantic_abstention_v2(ev,EXPECTED,SCOPE,binding=BINDING))

    def test_extra_other_field_and_missing_marker_reject(self):
        for action in ('extra','missing'):
            ev=copy.deepcopy(EV)
            if action=='extra':ev['model_response']['other']='field'
            else:del ev['model_response']['type']
            self.assertFalse(CLASSIFIER.verified_format_rejected_semantic_abstention_v2(ev,EXPECTED,SCOPE,binding=BINDING))

class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.context=copy.deepcopy(RAW_REQUEST['context'])
        self.spec={'request_grammar':copy.deepcopy(MIGRATION.REQUEST_GRAMMAR)}
        self.versions=types.ModuleType('research_supply_versions')
        self.versions.verify_current=lambda *a: None
        self.materializer=types.ModuleType('research_development_materializer')
        self.materializer._dsl_module=lambda *a: 'authenticated renderer'

    def seams(self):
        return [patch.dict(sys.modules,{'research_supply_versions':self.versions,
                                       'research_development_materializer':self.materializer}),
                patch.object(MIGRATION,'descriptor',return_value=self.spec),
                patch.object(MIGRATION,'renderer_reference',return_value=MARKER['renderer']),
                patch.object(REOPEN,'read_reference',return_value=b'verified renderer'),
                patch.object(INTERFACE,'verify_interface',return_value=self.spec),
                patch.object(REOPEN,'json_reference',return_value={'params':{}}),
                patch.object(INTERFACE,'request_expression_v3',return_value=True)]

    def run_seams(self, operation):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for p in self.seams():stack.enter_context(p)
            return operation()

    def test_new_initial_context_emits_exact_interface_projection(self):
        self.run_seams(lambda:SUPPLY.bind_prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof()))
        self.assertEqual(self.context['request_grammar_projection'],MARKER)
        self.assertEqual(MIGRATION.REQUEST_GRAMMAR,INTERFACE.REQUEST_GRAMMAR)

    def test_future_policy_uses_own_verified_descriptor_not_policy11_constant(self):
        future={**POLICY,'policy_id':'future-successor-12'}
        self.run_seams(lambda:SUPPLY.bind_prospective_request_grammar(Path('/offline'),future,self.context,self.proof()))
        self.assertEqual(self.context['request_grammar_projection'],MARKER)

    def test_old_metadata_has_no_marker(self):
        self.spec={}
        self.run_seams(lambda:SUPPLY.bind_prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof()))
        self.assertNotIn('request_grammar_projection',self.context)

    def test_unbound_policy_without_interface_keeps_old_route(self):
        self.assertIsNone(REOPEN.prospective_request_grammar(Path('/offline'),{},self.context,self.proof()))

    def test_spoofed_metadata_fails_before_renderer(self):
        self.spec['request_grammar']['changes_old_requests']=True
        with self.assertRaises(ValueError):self.run_seams(lambda:REOPEN.prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof()))

    def test_source_verification_failure_prevents_context_mutation(self):
        def failed(*a):raise ValueError('source pin mismatch')
        self.versions.verify_current=failed
        with self.assertRaises(ValueError):self.run_seams(lambda:SUPPLY.bind_prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof()))
        self.assertNotIn('request_grammar_projection',self.context)

    def test_renderer_no_capability_rejected(self):
        with patch.object(REOPEN,'prospective_request_grammar',side_effect=ValueError('renderer behavior')):
            with self.assertRaises(ValueError):SUPPLY.bind_prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof())
        self.assertNotIn('request_grammar_projection',self.context)

    def test_preexisting_marker_not_reused_by_new_constructor(self):
        self.context['request_grammar_projection']=MARKER
        with self.assertRaises(ValueError):SUPPLY.bind_prospective_request_grammar(Path('/offline'),POLICY,self.context,self.proof())

    def proof(self):
        return {'context':self.context['material_initial'],'projection':self.context['material_projection'],
                'descriptor':{'source_inputs':{'task':ref('task.json','a'*64),'manifest':ref('manifest.json','b'*64)}}}

    def test_archived_no_marker_replay_never_derives_one(self):
        before=copy.deepcopy(self.context)
        with patch.object(REOPEN,'initial_material',return_value=self.proof()), patch.object(REOPEN,'prospective_request_grammar',side_effect=AssertionError('retrospective derivation')):
            REOPEN.verify_initial_context(Path('/offline'),POLICY,self.context)
        self.assertEqual(before,self.context)

    def test_new_admission_requires_marker_when_metadata_authorizes_it(self):
        with patch.object(REOPEN,'initial_material',return_value=self.proof()),patch.object(REOPEN,'prospective_request_grammar',return_value=MARKER):
            with self.assertRaises(ValueError):REOPEN.verify_initial_context(Path('/offline'),POLICY,self.context,for_admission=True)
            self.context['request_grammar_projection']=copy.deepcopy(MARKER)
            REOPEN.verify_initial_context(Path('/offline'),POLICY,self.context,for_admission=True)

    def test_marker_replay_requires_exact_authenticated_projection(self):
        self.context['request_grammar_projection']={**MARKER,'renderer':ref('10_scripts/deterministic_hypothesis_dsl.py','f'*64)}
        with patch.object(REOPEN,'initial_material',return_value=self.proof()),patch.object(REOPEN,'prospective_request_grammar',return_value=MARKER):
            with self.assertRaises(ValueError):REOPEN.verify_initial_context(Path('/offline'),POLICY,self.context)

    def test_marker_cannot_activate_old_descriptor(self):
        self.context['request_grammar_projection']=MARKER
        with patch.object(REOPEN,'initial_material',return_value=self.proof()),patch.object(REOPEN,'prospective_request_grammar',return_value=None):
            with self.assertRaises(ValueError):REOPEN.verify_initial_context(Path('/offline'),POLICY,self.context)

class BindingTests(unittest.TestCase):
    def test_effects_version_is_scoped_and_v1_unchanged(self):
        self.assertEqual(MIGRATION.scope_effects({'schema_version':MIGRATION.SCHEMA}),MIGRATION.EFFECTS)
        self.assertEqual(MIGRATION.scope_effects(SCOPE)['historical_negative_interpretation'],
                         'verified_format_rejected_semantic_abstention_v2')
        self.assertFalse(MIGRATION.scope_effects(SCOPE)['automatic_economic_retry'])

    def test_frozen_prototype_reference_bytes_and_six_source_delta(self):
        folder=HERE/'prototypes'
        scope=json.loads((folder/'migration-scope.prototype.json').read_bytes())
        refs=list(scope['replacement_descriptors'].values())+[scope['reopen_basis']['negative_interpretation_reference']]
        for reference in refs:
            self.assertEqual(CONTRACT.sha((folder/Path(reference['path']).name).read_bytes()),reference['sha256'])
        self.assertEqual(len(scope['original_source_pins']),24)
        self.assertEqual(len(scope['replacement_source_pins']),24)
        changed={name for name,pin in scope['original_source_pins'].items() if scope['replacement_source_pins'][name]!=pin}
        self.assertEqual(len(changed),6)
        for name in changed:
            path=HERE/'candidate/10_scripts'/name
            if not path.exists():path=HERE.parent/'candidate/10_scripts'/name
            self.assertEqual(CONTRACT.sha(path.read_bytes()),scope['replacement_source_pins'][name])
        value=json.loads((folder/'material-reopen.prototype.json').read_bytes())
        self.assertIsNone(value['expression_migration_reference']['sha256'])
        self.assertEqual(value['previous_material_fingerprint'],value['material_fingerprint'])
        self.assertNotEqual(value['previous_capability_fingerprint'],value['capability_fingerprint'])

    def test_original_received_canonical_and_completion_functions_unchanged(self):
        def functions(path):
            return {x.name:ast.dump(x,include_attributes=False) for x in ast.parse(path.read_bytes()).body if isinstance(x,ast.FunctionDef)}
        old=functions(HERE/'baseline/research_development_supply.py')
        new=functions(HERE/'candidate/10_scripts/research_development_supply.py')
        for name in ('canonical_request','received_proposal','authenticate_archival_request','verify_completion_proof','completion_requirement','completion_usage'):
            self.assertEqual(old[name],new[name],name)
        old=functions(HERE/'baseline/research_proposal_abstention.py')
        new=functions(HERE/'candidate/10_scripts/research_proposal_abstention.py')
        self.assertEqual(old['_classify'],new['_classify'])
        self.assertEqual(old['verified_null_execution_abstention'],new['verified_null_execution_abstention'])
        self.assertEqual(functions(HERE/'baseline/research_development_material_reopen.py')['initial_material'],functions(HERE/'candidate/10_scripts/research_development_material_reopen.py')['initial_material'])

    def test_same_capability_requalification_does_not_change_fingerprint(self):
        scope={'schema_version':MIGRATION.PROMPT_CAPABILITY_SCHEMA,'expression_capability':MIGRATION.EXPRESSION_CAPABILITY,'renderer_projection':{'renderer':MARKER['renderer']}}
        first=MIGRATION.expression_context(scope)
        second=copy.deepcopy(first);second['migration_scope_sha256']='f'*64
        self.assertEqual(MIGRATION.prompt_capability_fingerprint(first),MIGRATION.prompt_capability_fingerprint(second))
        self.assertNotEqual(REOPEN.capability_material_fingerprint('a'*64),REOPEN.capability_material_fingerprint('a'*64,first))
        self.assertTrue(REOPEN.same_prompt_capability(first,second))

    def test_unsigned_v2_path_does_not_read_canonical(self):
        with patch.object(MIGRATION,'resolve',return_value=None),patch.object(SUPPLY,'canonical_request',side_effect=AssertionError('should not read DB')):
            self.assertIsNone(SUPPLY.verify_governance_format_negative(Path('/offline'),POLICY,RAW_REQUEST,ORIGINAL_DECISION))
        with patch.object(MIGRATION,'resolve',side_effect=ValueError('signature invalid')),patch.object(SUPPLY,'canonical_request',side_effect=AssertionError('should not read DB')):
            with self.assertRaises(ValueError):SUPPLY.verify_governance_format_negative(Path('/offline'),POLICY,RAW_REQUEST,ORIGINAL_DECISION)

    def test_all_candidates_compile_without_writes(self):
        for path in (HERE/'candidate/10_scripts').glob('*.py'):
            compile(path.read_bytes(),str(path),'exec')

class CallerNegativeTests(unittest.TestCase):
    """Actual raw guards/authenticate function; synthetic canonical custody seam."""
    def setUp(self):
        self.proof=replay.prototype_negative()
        # setup() selects the AST completion module; restore actual caller module.
        sys.modules['research_development_supply']=SUPPLY
        self.original_read=Path.read_bytes
        self.raw={Path('/opt/quant-fabric')/REQUEST_REF['path']:
                  (replay.R34/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/requests/001/request.json').read_bytes(),
                  Path('/opt/quant-fabric')/DECISION_REF['path']:
                  (HERE/'baseline/decision001.json').read_bytes(),
                  Path('/opt/quant-fabric')/EVIDENCE_REF['path']:
                  (replay.R34/'remaining-review-r3/worker-proposal-evidence.json').read_bytes(),
                  Path('/opt/quant-fabric')/SCOPE['reopen_basis']['negative_interpretation_reference']['path']:
                  CONTRACT.encoded(self.proof)}
        self.scope=copy.deepcopy(SCOPE)
        nref=self.scope['reopen_basis']['negative_interpretation_reference']
        nref['sha256']=CONTRACT.sha(self.raw[Path('/opt/quant-fabric')/nref['path']])
        source=ORIGINAL_DECISION['source_reference']
        pinned=EXPECTED['require_research_worker_identity']
        runtime={'worker_version':pinned['version'], **{k:pinned[k] for k in ('source_hash','package_hash','manifest_identity_hash')}}
        claim={**copy.deepcopy(RAW_REQUEST['task']),'claim_id':source['claim_id'],'status':'running','_v8_commit_seq':source['commit_seq']-1}
        terminal={**copy.deepcopy(claim),'status':'failed'}
        self.history={'tasks':[claim,terminal], 'evidence_index':[
            {'evidence_type':'deepseek_harness_real_research', 'stored_as':Path(source['path']).name,
             'content_sha256':EVIDENCE_REF['sha256'],'_v8_commit_seq':source['commit_seq'],
             'producer_attestation':{'attestation_status':'VERIFIED','runtime_identity_match':True,
                'authenticated_scope':'node_bound','conflicts':[], 'runtime_identity':runtime,
                'lineage':{'task_id':EV['task_id'],'claim_id':source['claim_id']}}}]}

    def verify(self):
        def read(path):return self.raw[path] if path in self.raw else self.original_read(path)
        def checked(root, reference):
            path=root/reference['path']
            if CONTRACT.sha(read(path))!=reference['sha256']:raise ValueError('test_custody_hash_mismatch')
            return path
        with patch.object(MIGRATION,'resolve',return_value=self.scope),patch.object(Path,'read_bytes',read),patch.object(SUPPLY,'checked',side_effect=checked),patch.object(SUPPLY,'canonical_request',return_value=self.history):
            return SUPPLY.verify_governance_format_negative(Path('/opt/quant-fabric'),POLICY,RAW_REQUEST,ORIGINAL_DECISION)

    def test_caller_replays_all_existing_archival_received_and_raw_guards(self):
        before=copy.deepcopy(self.raw)
        self.assertEqual(self.verify(),self.proof)
        self.assertEqual(self.raw,before)
        self.assertEqual(ORIGINAL_DECISION['status'],'EXECUTION_FAILURE')

    def test_duplicate_identical_replay_does_not_reclassify_original(self):
        self.history['evidence_index'].append(copy.deepcopy(self.history['evidence_index'][0]))
        first=self.verify();second=self.verify()
        self.assertEqual(first,second)
        self.assertFalse(first['automatic_retry'])

    def test_conflicting_evidence_is_rejected(self):
        other=copy.deepcopy(self.history['evidence_index'][0]);other['content_sha256']='f'*64
        self.history['evidence_index'].append(other)
        with self.assertRaisesRegex(ValueError,'conflicting_proposal_evidence'):self.verify()

    def test_runtime_identity_mismatch_stays_failure_not_negative(self):
        self.history['evidence_index'][0]['producer_attestation']['runtime_identity']['source_hash']='f'*64
        with self.assertRaisesRegex(ValueError,'supply_negative_runtime_identity'):self.verify()

    def test_foreign_claim_and_archive_params_are_rejected(self):
        self.history['tasks'][-1]['params']['research_request']='foreign prompt'
        with self.assertRaisesRegex(ValueError,'supply_archival_executed_params'):self.verify()

    def test_hash_substituted_evidence_scope_rejected(self):
        self.scope['reopen_basis']['prior_evidence']['sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'supply_negative_evidence_identity'):self.verify()

    def test_model_stripping_cannot_pass_full_original_hash(self):
        raw=copy.deepcopy(EV);del raw['model_response']['type']
        self.raw[Path('/opt/quant-fabric')/EVIDENCE_REF['path']]=CONTRACT.encoded(raw)
        with self.assertRaisesRegex(ValueError,'proposal_evidence_hash'):self.verify()

    def test_saved_positive_or_refund_claim_rejected_even_with_its_hash(self):
        for field in ('refund','automatic_retry','positive_admission'):
            with self.subTest(field=field):
                altered=copy.deepcopy(self.proof);altered[field]=True
                nref=self.scope['reopen_basis']['negative_interpretation_reference']
                self.raw[Path('/opt/quant-fabric')/nref['path']]=CONTRACT.encoded(altered)
                nref['sha256']=CONTRACT.sha(CONTRACT.encoded(altered))
                with self.assertRaisesRegex(ValueError,'supply_negative_signed_proof_changed'):self.verify()

    def test_foreign_request_policy_scope_does_not_activate(self):
        self.scope['reopen_basis']['prior_request']['path']='11_packages/research_supply/foreign/requests/001/request.json'
        self.assertIsNone(self.verify())

class ActualRendererTests(unittest.TestCase):
    def test_prospective_marker_uses_real_pinned_renderer_strict_probe(self):
        root=replay.EXPR/'candidate'
        script=root/'10_scripts/research_development_materializer.py'
        replay.pinned(script,'037686db3f351f63272e09f0ef0701d3a64745041a94463f32e5379c25e1d14f')
        replay.pinned(root/MARKER['renderer']['path'],MARKER['renderer']['sha256'])
        sys.path.insert(0,str(replay.EXPR/'source/10_scripts'))
        try:materializer=replay.module('offline_actual_materializer',script)
        finally:sys.path.pop(0)
        context=copy.deepcopy(RAW_REQUEST['context'])
        proof={'context':context['material_initial'],'projection':context['material_projection'],
               'descriptor':{'source_inputs':{'task':ref('task.json','a'*64),'manifest':ref('manifest.json','b'*64)}}}
        params={'pair':'BTC/USDT:USDT','timerange':'20250111-20250115',
                'strategy_file_content':'@informative("1h", candle_type="mark", fmt="mark_{column}")\ndef x(): pass',
                'informative_pairs':[{'pair':'BTC/USDT:USDT','timeframe':'1h','candle_type':'mark'}]}
        manifest={'requested_window':{'start_inclusive_ms':1735689600000}}
        spec={'request_grammar':MIGRATION.REQUEST_GRAMMAR}
        versions=types.ModuleType('research_supply_versions');versions.verify_current=lambda *a:None
        def reference(root,ref):return {'params':params} if ref['path']=='task.json' else manifest
        with patch.dict(sys.modules,{'research_supply_versions':versions,'research_development_materializer':materializer}),patch.object(MIGRATION,'descriptor',return_value=spec),patch.object(INTERFACE,'verify_interface',return_value=spec),patch.object(MIGRATION,'renderer_reference',return_value=MARKER['renderer']),patch.object(REOPEN,'json_reference',side_effect=reference):
            SUPPLY.bind_prospective_request_grammar(root,POLICY,context,proof)
            self.assertEqual(context['request_grammar_projection'],MARKER)
        projection=root/'10_scripts/research_material_projection.py'
        replay.pinned(projection,'dd29b6cedc7094ada7533e32d40c73810dc9736feeb607d8e04d5c9b8b0dfdc5')
        replay.module('research_material_projection',projection)
        self.assertIn('Explicit arithmetic v3',INTERFACE.grammar(context['material_projection']['feature_scope'],True,prospective=True))

if __name__=='__main__':
    unittest.main(verbosity=2)
