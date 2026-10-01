"""Offline independent probe. Never run a launcher, API, signer or production writer."""
import ast
from contextlib import ExitStack
import copy
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

HERE = Path(__file__).resolve().parent
if '--historical-grammar' not in sys.argv:
    sys.path.insert(0,str(HERE))
    import latest_driver_checks
    raise SystemExit(latest_driver_checks.main())
G = HERE.parent
EXPR = G.parents[1]
T = G / 'transition/candidate/10_scripts'
sys.path[:0] = [str(G / 'candidate/10_scripts'), str(T),
               str(EXPR / 'candidate/10_scripts'), str(EXPR / 'source/10_scripts')]

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value

INPUTS = [G / 'INTEGRATION.md', G / 'candidate-evidence.json',
          G / 'test_grammar_propagation.py', G / 'transition/test_transition.py',
          G / 'qualification/scoped_review_r4.py', G.parent / 'installed_sources34.py']
INPUTS += sorted((G / 'candidate/10_scripts').glob('*.py')) + sorted(T.glob('*.py'))
INPUTS += [G/'qualification/resource-readback.json',
    G.parent/'remaining-review-r3/worker-proposal-evidence.json',
    G.parent/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/requests/001/request.json',
    G.parent/'remaining-review-r3/economic-loop-c01-finite-governed-successor-11/policy.json',
    G/'transition/baseline/decision001.json', G.parent/'template-current34.json']
BEFORE = {str(p): sha(p.read_bytes()) for p in INPUTS}
builder = module('independent_builder', G / 'test_grammar_propagation.py')
DEPENDENCIES = {str(Path(m.__file__).resolve()):sha(Path(m.__file__).read_bytes())
    for name,m in sys.modules.copy().items()
    if (name.startswith(('research_','deterministic_','baseline_')) or name=='historical_renderer')
    and getattr(m,'__file__',None)}
builder_log = io.StringIO()
# Author tests create only temporary scratch. Use /tmp, not read-only 04_reports.
import tempfile
original_tempdir = tempfile.TemporaryDirectory
def scratch(*args, **kwargs):
    kwargs['dir'] = str(Path('/tmp').resolve())
    return original_tempdir(*args, **kwargs)
with patch.object(tempfile, 'TemporaryDirectory', scratch):
    builder_result = unittest.TextTestRunner(stream=builder_log, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(builder.GrammarTests))

migration = module('research_supply_migration', T / 'research_supply_migration.py')
reopen = module('research_development_material_reopen', T / 'research_development_material_reopen.py')
supply = module('research_development_supply', T / 'research_development_supply.py')
abstention = module('research_proposal_abstention', T / 'research_proposal_abstention.py')
driver = module('independent_driver', G / 'qualification/scoped_review_r4.py')
v2_cases = module('independent_driver_v2_cases', HERE / 'driver_v2_cases.py')
interface = builder.interface
builder.material.reopen = reopen
REQUEST, POLICY, PARAMS = builder.REQUEST, builder.POLICY, builder.REQUEST['task']['params']
R3 = G.parent / 'remaining-review-r3'
EPATH = R3 / 'worker-proposal-evidence.json'
ERAW = EPATH.read_bytes()
assert sha(ERAW) == '282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87'
EVIDENCE = json.loads(ERAW)
EVIDENCE = EVIDENCE.get('evidence', EVIDENCE)
DPATH = G / 'transition/baseline/decision001.json'
DECISION = json.loads(DPATH.read_bytes())
OBS = {}

def scope():
    directory = '11_packages/research_supply/' + POLICY['policy_id'] + '/requests/001'
    return {'schema_version': migration.PROMPT_CAPABILITY_SCHEMA,
        'policy': {'path': '11_packages/research_supply/' + POLICY['policy_id'] + '/policy.json',
                  'sha256': '58efa9477c40b52b94fd9dd6ea684a65bd27eda726c2fd76a27302b2a3134863'},
        'expression_capability': copy.deepcopy(migration.EXPRESSION_CAPABILITY),
        'renderer_projection': {'template': POLICY['template'],
            'renderer': copy.deepcopy(builder.TEMPLATE['materializer']['dsl_source']),
            'baseline_interface': 'research_proposal_interface_v2',
            'baseline_material': 'research_material_contract_v2', 'renderer_math_changed': False},
        'original_source_pins': {'deterministic_hypothesis_dsl.py': builder.RENDERER_SHA},
        'replacement_source_pins': {'deterministic_hypothesis_dsl.py': builder.RENDERER_SHA},
        'reopen_basis': {
            'prior_request': {'path': directory + '/request.json', 'sha256': builder.REQUEST_SHA},
            'prior_decision': {'path': directory + '/decision.json', 'sha256': sha(DPATH.read_bytes())},
            'prior_evidence': {'path': str(Path(DECISION['source_reference']['path']).relative_to('/opt/quant-fabric')), 'sha256': sha(ERAW)},
            'addressed_limitation_sha256': sha(EVIDENCE['model_response']['data_limitations'][0].encode()),
            'negative_interpretation_reference': {'path': directory + '/negative-unit.json', 'sha256': '4' * 64}}}

def negative(ev=EVIDENCE, params=PARAMS, changed_scope=None):
    s = scope()
    binding = {key: s['policy'] if key == 'policy' else s['reopen_basis'][key]
               for key in ('policy', 'prior_request', 'prior_decision', 'prior_evidence')}
    binding.update(task_id=EVIDENCE['task_id'],
                   params_sha256=abstention._sha(abstention._json(PARAMS, sort_keys=True)))
    return abstention.verified_format_rejected_semantic_abstention_v2(
        ev, params, changed_scope or s, binding=binding)

MARKER = json.loads((G / 'prospective-context-projection.json').read_bytes())
SPEC = {'request_grammar': copy.deepcopy(migration.REQUEST_GRAMMAR)}

def grammar_seams():
    import research_supply_versions as versions
    stack = ExitStack()
    stack.enter_context(patch.object(migration, 'descriptor', return_value=SPEC))
    stack.enter_context(patch.object(migration, 'renderer_reference', return_value=MARKER['renderer']))
    stack.enter_context(patch.object(versions, 'verify_current'))
    stack.enter_context(patch.object(interface, 'verify_interface', return_value=SPEC))
    stack.enter_context(patch.object(reopen, 'read_reference', return_value=b'unit renderer'))
    proof = material_proof()
    stack.enter_context(patch.object(reopen, 'initial_material', return_value=proof))
    stack.enter_context(patch.object(reopen, 'json_reference', side_effect=lambda root, ref:
        {'params': builder.INPUTS[1]} if ref['path']=='unit-task' else builder.INPUTS[2]))
    import research_development_materializer as materializer
    stack.enter_context(patch.object(materializer, '_dsl_module', return_value=builder.dsl))
    # Deliberately NOT mocking the actual renderer behavior probe or routing.
    return stack

def material_proof():
    return {'context': REQUEST['context']['material_initial'],
        'projection': REQUEST['context']['material_projection'],
        'descriptor': {'source_inputs': {'task': {'path':'unit-task','sha256':'a'*64},
            'manifest': {'path':'unit-manifest','sha256':'b'*64}}}}

class GrammarTests(unittest.TestCase):
    def test_real_original_and_negative_do_not_rewrite_failure(self):
        before = copy.deepcopy(EVIDENCE)
        with self.assertRaisesRegex(ValueError, 'unverified_malformed_proposal'):
            abstention._classify(EVIDENCE, PARAMS)
        proof = negative()
        self.assertEqual(proof['status'], 'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION')
        self.assertEqual(proof['original_status'], 'EXECUTION_FAILURE')
        self.assertFalse(proof['original_format_valid'])
        self.assertFalse(proof['positive_admission'])
        self.assertFalse(proof['retry_authorized'])
        self.assertEqual(EVIDENCE, before)
        self.assertEqual(len(EVIDENCE['model_response']), 13)
        OBS['real_negative'] = proof

    def test_negative_mutations_and_foreign_scope_reject(self):
        mutations = [(('helper_execution_valid',), True), (('probe','timeout'), True),
            (('model_response','type'), 'other'), (('model_response','abstain'), False),
            (('model_response','challenge_nonce'), 'wrong'), (('usage','total_tokens'), 0),
            (('research_artifact','run','profile_proof','wire_requests'), 2),
            (('input_request_sha256',), '0' * 64)]
        for keys, value in mutations:
            with self.subTest(keys=keys):
                ev = copy.deepcopy(EVIDENCE)
                target = ev
                for key in keys[:-1]: target = target[key]
                target[keys[-1]] = value
                self.assertIs(negative(ev), False)
        for key in ('policy','prior_request','prior_decision','prior_evidence'):
            for field in ('path', 'sha256'):
                s = scope()
                ref = s['policy'] if key == 'policy' else s['reopen_basis'][key]
                ref[field] = 'foreign/path' if field == 'path' else 'f' * 64
                self.assertIs(negative(changed_scope=s), False)
        changed = copy.deepcopy(PARAMS)
        changed['research_request'] += 'Prospective v3 only.'
        self.assertIs(negative(params=changed), False)
        OBS['negative_rejected_variants'] = 17

    def test_historical_canonical_adapter_cannot_rehash_a_marker_into_task(self):
        history = {'tasks': [copy.deepcopy(REQUEST['task'])]}
        supply.authenticate_archival_request(POLICY, REQUEST, history)
        changed = copy.deepcopy(REQUEST)
        changed['context']['request_grammar_projection'] = MARKER
        changed['context_sha256'] = supply.digest(changed['context'])
        changed['task']['params']['challenge_nonce'] = supply.digest({
            'policy': supply.digest(POLICY), 'sequence': 1, 'context': changed['context']})[:32]
        with self.assertRaisesRegex(ValueError, 'supply_archival_executed_params'):
            supply.authenticate_archival_request(POLICY, changed, history)

    def test_actual_call_chain_missing_material_binding_rejects(self):
        context = {'material_projection': REQUEST['context']['material_projection'],
                   'expression_capability': migration.expression_context(scope())}
        with grammar_seams(), self.assertRaisesRegex(ValueError, 'request_grammar_material_binding'):
            reopen.prospective_request_grammar(HERE, POLICY, context, material_proof())
        OBS['reopen_missing_binding'] = 'Updated four-argument proof helper rejects absent binding; previous resolve missing-binding issue corrected.'

    def test_actual_initial_marker_verification_no_recursion(self):
        context = copy.deepcopy(REQUEST['context'])
        context['request_grammar_projection'] = MARKER
        with grammar_seams():
            self.assertEqual(reopen.verify_initial_context(HERE, POLICY, context, for_admission=True), material_proof())
            changed=copy.deepcopy(context)
            changed['request_grammar_projection']['renderer']['sha256']='f'*64
            with self.assertRaisesRegex(ValueError,'initial_request_grammar_binding'):
                reopen.verify_initial_context(HERE,POLICY,changed,for_admission=True)
        OBS['initial_recursion'] = 'Updated helper uses already-reconstructed proof and real renderer behavior; marked initial verification succeeds, drift rejects without recursion.'

    def test_signed_basis_comparator_now_has_evidence(self):
        tree = ast.parse((T / 'research_development_material_reopen.py').read_bytes())
        assign = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and
            any(isinstance(t, ast.Name) and t.id == 'expected_basis' for t in n.targets))
        self.assertIn('prior_evidence', ast.unparse(assign))
        self.assertTrue(hasattr(supply, 'verify_governance_format_negative'))
        self.assertIn('request_grammar_projection', (T / 'research_development_supply.py').read_text())
        OBS['superseded'] = ['missing prior_evidence comparator', 'missing negative verifier', 'missing marker emission']

    def test_reconstruct_rejects_unbound_marker(self):
        proof = {'context': {'schema_version': reopen.CONTEXT, 'descriptor_reference': {'path':'unit','sha256':'a'*64}},
            'projection': REQUEST['context']['material_projection'], 'descriptor': {'target_sequence': 2},
            'feedback_correction': None, 'observed_execution_context': None,
            'expression_capability': None, 'expression_previous_abstention': None}
        context = {'material_reopen': proof['context'], 'material_projection': proof['projection'],
                   'request_grammar_projection': {'arbitrary': 'unbound'}}
        with patch.object(reopen, 'resolve', return_value=proof), self.assertRaisesRegex(ValueError, 'request_grammar_reopen_binding'):
            reopen.reconstruct(HERE, POLICY, {'context': context, 'sequence': 2})

    def test_causality_residual_limits_retained(self):
        limitations = EVIDENCE['model_response']['data_limitations']
        self.assertIn('cross-feature divide/ratio/subtract', limitations[0])
        self.assertTrue(any('NOT_PROVEN' in x for x in limitations[1:]))
        self.assertEqual(negative()['reopen_if'], limitations)
        OBS['causality'] = {'addressable_grammar_limitation': limitations[0],
            'residual_limitations': limitations[1:], 'paid_counterfactual_success_proven': False}

def driver_fixture(phase='qualification'):
    """Synthetic hashed-reader/custody seams only; never actual Root acceptance."""
    guard, relay, runner, original = (Mock() for _ in range(4))
    guard.MISSION = 'unit-mission'
    guard.OWNER_REF = {'path':'04_reports/unit-owner', 'sha256':'a'*64}
    now = datetime.datetime.now(datetime.timezone.utc)
    refs = [{'path':'09_configs/unit-history/' + str(i), 'sha256':'b'*64} for i in range(56)]
    resource_ref = {'path':str(driver.RESOURCE.relative_to(driver.ROOT)), 'sha256':'c'*64}
    request_ref = {'path':str((driver.HERE / (phase + '-request.txt')).relative_to(driver.ROOT)), 'sha256':'d'*64}
    runtime_ref = {'path':'04_reports/unit-driver.py', 'sha256':'e'*64}
    source_ref = {'path':'04_reports/old-source35/manifest.json', 'sha256':'f'*64}
    value = dict(schema_version='same_mission_delta_review_resource_v1', mission=guard.MISSION,
        limits=copy.deepcopy(driver.LIMITS), runtime=runtime_ref, owner_source=guard.OWNER_REF,
        upper_config={'path':str(driver.UPPER.relative_to(driver.ROOT)), 'sha256':driver.UPPER_PIN},
        native_sandbox_unchanged=True, historical_charges_retained=True,
        automatic_retry=False, economic_allocation=False, refund=False, refill=False,
        created_at=(now-datetime.timedelta(minutes=1)).isoformat(),
        expires_at=(now+datetime.timedelta(hours=1)).isoformat(), historical_intents=refs,
        purposes={key:dict(run_id=run, target_path=str(path.relative_to(driver.ROOT)),
            request_path=str((driver.HERE/(key+'-request.txt')).relative_to(driver.ROOT)))
            for key,(run,path) in driver.PHASES.items()})
    manifest = dict(registry_role='CURRENT_FROZEN_DELIVERY', scoped_review_resource=value,
        scoped_review_resource_reference=resource_ref,
        files=[dict(request_ref, bytes=1)], prior_manifest=source_ref,
        qualification_manifest=source_ref, qualification={'path':'04_reports/unit-receipt.json','sha256':'1'*64})
    receipt = dict(schema_version='NOT_A_QUALIFICATION', signature={'forged':'not verified'}, registry_readback={'forged':True})
    def reference(root, path):
        if path == driver.RESOURCE: return resource_ref
        if path.name == phase+'-request.txt': return request_ref
        if path == Path(driver.__file__).resolve(): return runtime_ref
        return {'path':str(path.relative_to(root)), 'sha256':'2'*64}
    def checked(root, ref):
        if ref == value['upper_config']: return {'expires_at':(now+datetime.timedelta(hours=2)).isoformat()}
        if ref == manifest['qualification']: return receipt
        if ref['path'] == str(driver.PHASES[phase][1].relative_to(root)): return manifest
        return b'x'
    guard.reference.side_effect = reference
    guard.decode.side_effect = lambda x:x
    guard.raw.return_value = value
    guard.checked.side_effect = checked
    original.inventory.return_value = {ref['path']:{} for ref in refs}
    return guard, relay, runner, original, value, manifest, receipt

class DriverTests(unittest.TestCase):
    def setUp(self):
        self.old_here = driver.HERE
        self.old_phases = driver.PHASES
        self.old_upper = driver.UPPER
        driver.HERE = driver.ROOT / '04_reports/unit-grammar/qualification'
        driver.UPPER = driver.ROOT / '04_reports/unit-upper'
        driver.PHASES = {phase:(run,driver.HERE.parent/('deployment-'+phase)/'manifest.json')
                        for phase,(run,_) in self.old_phases.items()}
        driver._SOURCE_PROOF = None

    def tearDown(self):
        driver.HERE, driver.PHASES = self.old_here, self.old_phases
        driver.UPPER = self.old_upper
        driver._SOURCE_PROOF = None

    def test_factory_fresh_then_same_source_recheck_once(self):
        factory = Mock()
        path = driver.ROOT / '04_reports/source/manifest.json'
        proof = {'source_manifest':{'path':str(path.relative_to(driver.ROOT)), 'sha256':'a'*64}}
        factory.installed.return_value = (Mock(), proof)
        factory.recheck.return_value = proof
        with patch.object(driver, 'module', return_value=factory):
            self.assertEqual(driver.authenticate_current_source(path,'a'*64), proof)
            self.assertEqual(driver.authenticate_current_source(path,'a'*64), proof)
            self.assertEqual(factory.installed.call_count, 1)
            factory.recheck.assert_called_once_with(driver.ROOT, proof)
            with self.assertRaisesRegex(ValueError, 'same_process_source_binding'):
                driver.authenticate_current_source(path,'b'*64)
            with self.assertRaisesRegex(ValueError, 'same_process_source_binding'):
                driver.authenticate_current_source(path.with_name('foreign.json'),'a'*64)

    def test_fresh_rejection_does_not_cache_and_drift_recheck_rejects(self):
        factory = Mock()
        path = driver.ROOT / '04_reports/source/manifest.json'
        proof = {'source_manifest':{'path':str(path.relative_to(driver.ROOT)), 'sha256':'a'*64}}
        factory.installed.side_effect = ValueError('source not accepted')
        with patch.object(driver, 'module', return_value=factory):
            with self.assertRaisesRegex(ValueError, 'source not accepted'):
                driver.authenticate_current_source(path,'a'*64)
            self.assertIsNone(driver._SOURCE_PROOF)
            factory.installed.side_effect = None
            factory.installed.return_value = (Mock(), proof)
            driver.authenticate_current_source(path,'a'*64)
            factory.recheck.side_effect = ValueError('source drift')
            with self.assertRaisesRegex(ValueError, 'source drift'):
                driver.authenticate_current_source(path,'a'*64)
        OBS['factory_cache'] = 'Fresh -> installed once; same source -> original recheck; failed fresh uncached; path/hash mismatch and drift rejected.'

    def validate_fixture(self, fixture, phase='qualification', observe=False):
        guard, relay, runner, original = fixture[:4]
        with patch.object(driver,'helpers',return_value=(guard,relay,runner,original)), patch.object(driver,'authenticate_current_source',return_value={'signature':'REAL_SOURCE_ONLY'}) as auth, patch.object(driver,'intent',side_effect=lambda key:Mock(exists=lambda:True, relative_to=lambda root:Path('09_configs/unit-planned/'+key))):
            result = driver.validate(phase, observe)
        return result, auth

    def test_56_history_58_global_and_two_purposes_reject_drift(self):
        f = driver_fixture()
        self.validate_fixture(f)
        for edit in ('duplicate','foreign_inventory','missing_history','extra_purpose','limit'):
            f = driver_fixture()
            if edit=='duplicate':f[4]['historical_intents'][-1]=f[4]['historical_intents'][0]
            if edit=='foreign_inventory':f[3].inventory.return_value['09_configs/foreign-call']={}
            if edit=='missing_history':f[3].inventory.return_value.pop(next(iter(f[3].inventory.return_value)))
            if edit=='extra_purpose':f[4]['purposes']['third']={}
            if edit=='limit':f[4]['limits']['global_total']=59
            with self.subTest(edit=edit), self.assertRaises(ValueError):self.validate_fixture(f)
        f = driver_fixture()
        for phase in driver.PHASES:f[3].inventory.return_value['09_configs/unit-planned/'+phase]={}
        self.validate_fixture(f)
        OBS['bounded_resource'] = 'Synthetic 56 preserved + exactly two planned paths = 58 passes; duplicate/missing/foreign/third-purpose/59 reject.'

    def test_four_hour_upper_expiry_and_observation_only(self):
        for edit in ('over_four_hours','upper_expired','expired_resource'):
            f = driver_fixture()
            now=datetime.datetime.now(datetime.timezone.utc)
            if edit=='over_four_hours': f[4]['expires_at']=(now+datetime.timedelta(hours=5)).isoformat()
            if edit=='upper_expired':
                old=f[0].checked.side_effect
                f[0].checked.side_effect=lambda root,ref: {'expires_at':(now-datetime.timedelta(seconds=1)).isoformat()} if ref==f[4]['upper_config'] else old(root,ref)
            if edit=='expired_resource': f[4]['expires_at']=(now-datetime.timedelta(seconds=1)).isoformat()
            with self.subTest(edit=edit),self.assertRaisesRegex(ValueError,'finite_time_window'): self.validate_fixture(f)
        f=driver_fixture()
        f[4]['expires_at']=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=1)).isoformat()
        self.validate_fixture(f,observe=True)

    def test_runtime_accepts_shape_only_receipt_and_old_source(self):
        f=driver_fixture('runtime')
        _,auth=self.validate_fixture(f,'runtime')
        auth.assert_called_once_with(driver.ROOT/f[5]['qualification_manifest']['path'], 'f'*64)
        OBS['runtime_receipt_gap']={'accepted_unit_receipt':f[6],
            'source_manifest':f[5]['qualification_manifest'],
            'scope':'All source/custody seams mocked; demonstrates absence of receipt/proof comparison, not a live authority bypass.'}

    def test_prequalification_prior_not_fixed_to_source35(self):
        f=driver_fixture()
        f[5]['prior_manifest']={'path':'04_reports/foreign-accepted/manifest.json','sha256':'9'*64}
        _,auth=self.validate_fixture(f)
        auth.assert_called_once_with(driver.ROOT/'04_reports/foreign-accepted/manifest.json','9'*64)
        OBS['prequalification_source_gap']='validate accepts any factory-accepted source_ref; SOURCE35 exact af48... checked in prepare only.'

    def test_manifest_and_driver_scope_not_restricted_to_reports(self):
        driver.HERE=driver.ROOT/'02_arbitrary/unit-grammar/qualification'
        driver.PHASES={p:(run,driver.HERE.parent/('deployment-'+p)/'manifest.json') for p,(run,_) in driver.PHASES.items()}
        f=driver_fixture()
        f[4]['runtime']={'path':'02_arbitrary/driver.py','sha256':'e'*64}
        old=f[0].reference.side_effect
        f[0].reference.side_effect=lambda root,path:f[4]['runtime'] if path==Path(driver.__file__).resolve() else old(root,path)
        self.validate_fixture(f)
        OBS['reports_scope_gap']='No current-target/own-script 04_reports predicate; physical hash-reader alone is not namespace custody.'

    def test_locked_second_validation_discards_changed_target_and_request(self):
        tree=ast.parse(Path(driver.__file__).read_bytes())
        run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
        locked=next(n for n in ast.walk(run) if isinstance(n,ast.With))
        stop=next(i for i,n in enumerate(locked.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='submitted' for t in n.targets))
        guard=Mock()
        old_target={'path':'04_reports/target','sha256':'a'*64}
        new_target={**old_target,'sha256':'b'*64}
        old_request='old request text'
        changed_validate=Mock(return_value=(Mock(),Mock(),Mock(),{},new_target,{'path':'04_reports/new-request','sha256':'c'*64}))
        folder=MagicMock()
        fake_intent=types.SimpleNamespace(exists=lambda:False,parent=Path('/tmp/unit-no-write'))
        namespace=dict(validate=changed_validate,phase='qualification',require=driver.require,
            intent=lambda phase:fake_intent,guard=guard,folder=folder,invocation={'request':'old'},
            request=old_request,authorization='manifest-sha256:'+old_target['sha256'],
            unit='unit',relay=Mock(now=lambda:'unit-time'),ROOT=driver.ROOT,RESOURCE=driver.RESOURCE)
        exec(compile(ast.Module(body=locked.body[:stop],type_ignores=[]),'<exact-driver-pre-submit>','exec'),namespace)
        frozen=guard.freeze.call_args_list[-1].args[1]
        self.assertEqual(frozen['authorization_ref'],'manifest-sha256:'+old_target['sha256'])
        self.assertEqual(guard.freeze.call_count,4)
        OBS['locked_recheck_gap']='Exact current pre-submit block ignored changed target/request from second validate; freezes old authorization. All freeze/quiet calls mocks, no launch.'

    def test_existing_intent_stops_before_any_second_debit(self):
        tree=ast.parse(Path(driver.__file__).read_bytes())
        run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
        block=next(n for n in ast.walk(run) if isinstance(n,ast.With))
        guard=Mock()
        ns={'validate':Mock(), 'phase':'qualification', 'require':driver.require,
            'intent':lambda phase:Mock(exists=lambda:True), 'guard':guard}
        with self.assertRaisesRegex(ValueError,'never_repeat_paid_delta_review'):
            exec(compile(ast.Module(body=block.body[:2],type_ignores=[]),'<exact-existing-debit>','exec'),ns)
        guard.freeze.assert_not_called()
        OBS['no_paid_retry']='Existing intent rejects before quiet/freeze/submission; submission failure retains already-frozen intent.'

    def test_prepared_resource_mirror_has_56_and_frozen_driver_identity(self):
        path=G/'qualification/resource-readback.json'
        raw=path.read_bytes()
        value=json.loads(raw)
        self.assertEqual(value['limits'],driver.LIMITS)
        self.assertEqual(len(value['historical_intents']),56)
        self.assertEqual(len({r['path'] for r in value['historical_intents']}),56)
        self.assertEqual(set(value['purposes']),{'qualification','runtime'})
        self.assertEqual(value['runtime']['sha256'],sha(Path(driver.__file__).read_bytes()))
        OBS['prepared_resource']={'path':str(path),'sha256':sha(raw),
            'driver_sha256':value['runtime']['sha256'], 'created_at':value['created_at'],
            'expires_at':value['expires_at'], 'historical_debits':56,
            'scope':'Local parent mirror only; live no-call/inventory state is parent-reported, not independently queried.'}

log=io.StringIO()
suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (GrammarTests,v2_cases.DriverV2Tests)])
result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
OBS['driver_v2_review']=v2_cases.OBS
AFTER={str(p):sha(p.read_bytes()) for p in INPUTS}
DEPENDENCIES_AFTER={p:sha(Path(p).read_bytes()) for p in DEPENDENCIES}
out=dict(schema_version='independent_grammar_readonly_probe_v2',
    at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), interpreter=sys.executable,
    inputs_before=BEFORE,inputs_after=AFTER,
    loaded_dependency_pins=DEPENDENCIES,loaded_dependency_pins_after=DEPENDENCIES_AFTER,
    inputs_unchanged=BEFORE==AFTER and DEPENDENCIES==DEPENDENCIES_AFTER,
    python_version=sys.version,numpy_version=builder.np.__version__,pandas_version=builder.pd.__version__,
    frozen_references={'request':{'path':str(builder.ACTUAL_REQUEST) if hasattr(builder,'ACTUAL_REQUEST') else str(R3/'economic-loop-c01-finite-governed-successor-11/requests/001/request.json'),'sha256':builder.REQUEST_SHA},
        'evidence':{'path':str(EPATH),'sha256':sha(ERAW)},'decision':{'path':str(DPATH),'sha256':sha(DPATH.read_bytes())}},
    builder_tests={'run':builder_result.testsRun,'failures':len(builder_result.failures),'errors':len(builder_result.errors),'raw':builder_log.getvalue()},
    independent_tests={'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'raw':log.getvalue()},
    observations=OBS, qualified=False,signed=False,paid_calls=0,production_actions=False,
    authority_seams='UNIT MOCKS ONLY; no real acceptance, live Registry, SOURCE installation or owner grant tested.',
    scratch='/tmp temporary directories only; -B disables bytecode writes.',
    driver_v2_prepared=False, driver_v2_tests='New rejection assertions; historical DriverTests class is not executed.')
print(json.dumps(out,indent=2,sort_keys=True))
sys.exit(not(builder_result.wasSuccessful() and result.wasSuccessful() and BEFORE==AFTER and DEPENDENCIES==DEPENDENCIES_AFTER))
