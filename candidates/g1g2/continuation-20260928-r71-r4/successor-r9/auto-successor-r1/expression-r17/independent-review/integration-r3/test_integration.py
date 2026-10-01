"""Bounded synthetic integration guards plus explicitly identified real snapshot data."""
import copy
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import probe_transport as probe

HERE = Path(__file__).resolve().parent
ROOT = probe.ROOT
migration = probe.migration
material = probe.material
projection = probe.projection
interface = probe.interface
supply = probe.supply
import research_supply_versions as versions
import research_development_material_reopen as reopen
import research_development_publication as publication


def clone(value):
    return copy.deepcopy(value)


def put(root, path, value=None, raw=None):
    file = root/path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(raw if raw is not None else supply.encoded(value))
    return {'path': path, 'sha256': supply.sha(file.read_bytes())}


def old_module(name):
    spec = importlib.util.spec_from_file_location('integration_old_' + name, ROOT/'source/10_scripts'/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class SnapshotTests(unittest.TestCase):
    def test_old_full_task_and_grammar_equal(self):
        task = probe.build(probe.old_context,1)
        self.assertEqual(task, probe.request['task'])
        old = old_module('research_material_contract')
        old_interface = old_module('research_proposal_interface')
        with patch.object(old, 'legacy', old_interface):
            self.assertEqual(material.grammar(probe.scope, probe.summary), old.grammar(probe.scope, probe.summary))
        self.assertEqual(interface.grammar(probe.scope), old_interface.grammar(probe.scope))

    def test_next_expression_request_transport(self):
        new = probe.build(probe.new_context,2)
        self.assertIn('deterministic_hypothesis_dsl_v3', new['params']['research_request'])
        projection.request_transport_proof(new)

    def test_expression_lossless_reconstructs_every_value_and_preserves_context(self):
        before=clone(probe.new_context)
        task=probe.build(probe.new_context,2)
        self.assertEqual(probe.new_context,before)
        observation=task['params']['input_artifact']['observations'][-1]
        visible=observation['projection']
        frozen=probe.new_context['material_projection']
        self.assertEqual(visible['contract'],'development_model_material_lossless_grid_v3_expression')
        transport=visible['transport_view']
        self.assertEqual(transport['omitted_rows'],0)
        self.assertEqual(transport['omitted_values'],0)
        grid=transport['timestamp_ms']
        for original,encoded in zip([frozen['ohlcv']]+frozen['feature_materials'],
                [visible['ohlcv']]+visible['feature_materials']):
            decoded=[[grid['start_ms']+i*grid['cadence_ms'],*row] for i,row in enumerate(encoded['rows'])]
            self.assertEqual(decoded,original['rows'])
            self.assertEqual(encoded['columns'],original['columns'][1:])
        marker='Do not assert advantage from the slice; abstain if material is still insufficient. '
        feedback=json.loads(task['params']['research_request'].split(marker,1)[1])
        self.assertEqual(feedback['expression_capability']['capability'],before['expression_capability']['capability'])
        self.assertEqual(feedback['previous_proposals'],before['previous_proposals'])
        self.assertEqual(feedback['development_results'],before['development_results'])
        self.assertEqual(feedback['material_feedback_projection']['full_context_sha256'],supply.digest(before))
        relocated=feedback['material_feedback_projection']['relocated_control_fields']
        self.assertIn('/expression_capability/renderer',relocated)
        self.assertIn('/expression_capability/migration_scope_sha256',relocated)
        self.assertIn('/parent_evidence_refs',relocated)
        original_feedback=before['expression_previous_abstention']
        visible_feedback=feedback['expression_previous_abstention']
        self.assertEqual(len(original_feedback['limitations']),8)
        self.assertEqual(visible_feedback['limitations'],original_feedback['limitations'])
        for key in ('schema_version','task_id','role'):
            self.assertEqual(visible_feedback[key],original_feedback[key])
        for key in ('prior_decision_sha256','source_evidence_sha256','addressed_limitation_sha256'):
            self.assertIn('/expression_previous_abstention/'+key,relocated)
            self.assertNotIn(key,visible_feedback)

    def test_archive_authentication_rejects_rehashed_context(self):
        original = clone(probe.request)
        history = {'tasks':[clone(original['task'])]}
        supply.authenticate_archival_request(probe.policy, original, history)
        bad = clone(original)
        bad['context']['expression_capability'] = migration.expression_context(probe.expression_scope)
        bad['context_sha256'] = supply.digest(bad['context'])
        with self.assertRaisesRegex(ValueError,'archival_frozen_identity'):
            supply.authenticate_archival_request(probe.policy, bad, history)
        bad['task']['params']['challenge_nonce'] = supply.digest({'policy': supply.digest(probe.policy),
            'sequence': bad['sequence'], 'context': bad['context']})[:32]
        with self.assertRaisesRegex(ValueError,'archival_executed_params'):
            supply.authenticate_archival_request(probe.policy, bad, history)

    def test_projection_guards_budget_and_projection_tamper(self):
        for edit, reason in (
            (lambda p,c: c['material_reopen'].update(target_sequence=3), 'reopen_sequence'),
            (lambda p,c: p['research_profile']['policy'].update(max_requests=2), 'unchanged_model_bounds'),
            (lambda p,c: c['material_projection']['ohlcv']['rows'][0].__setitem__(4, -999), 'context_projection_hash'),
        ):
            policy, context = clone(probe.policy), clone(probe.new_context)
            edit(policy,context)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError,reason):
                projection.build_material_request(policy,2,context,probe.template['model_observations'],'unused')


class MigrationFixture(unittest.TestCase):
    """Physical test-only mirror; no real receipt is made or accepted."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='unit-migration-',dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.policy = clone(probe.policy)
        self.policy_ref = put(self.root, next(p for p in probe.files if p.endswith('/policy.json')), self.policy)
        for key in migration.DESCRIPTORS:
            old = probe.files[self.policy[key]['path']]['value']
            actual = put(self.root,self.policy[key]['path'],old)
            self.assertEqual(actual, self.policy[key])
        put(self.root,self.policy['template']['path'],probe.template)
        # Snapshot carries parsed template and original hash, not its original
        # formatting bytes; do not invent a successful template byte readback.
        original_reference=migration.reference
        self.addCleanup(patch.stopall)
        patch.object(migration,'reference',side_effect=lambda root,ref:
            clone(probe.template) if ref==self.policy['template'] else original_reference(root,ref)).start()
        old_pins = {Path(r['path']).name:r['sha256'] for r in probe.files[self.policy['consumer_version']['path']]['value']['sources']}
        new_pins = {}
        for name in old_pins:
            source = ROOT/'candidate/10_scripts'/name
            if not source.exists():
                source = ROOT/'source/10_scripts'/name
            new_pins[name] = put(self.root,'10_scripts/'+name,raw=source.read_bytes())['sha256']
        historical = put(self.root,'10_versions/research_supply/unit-fixture/dsl.py',
            raw=(ROOT/'source/10_scripts/deterministic_hypothesis_dsl.py').read_bytes())
        self.scope = {'schema_version': migration.EXPRESSION_SCHEMA, 'policy': self.policy_ref,
            'policy_id':self.policy['policy_id'],
            'original_descriptors':{k:self.policy[k] for k in migration.DESCRIPTORS},
            'replacement_descriptors':{}, 'original_source_pins':old_pins,
            'replacement_source_pins':new_pins,'effects':clone(migration.EFFECTS),
            'expression_capability':clone(migration.EXPRESSION_CAPABILITY),
            'renderer_revision':{'original_template':self.policy['template'],'historical_renderer':historical,
                'current_renderer':{'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':new_pins['deterministic_hypothesis_dsl.py']}}}
        for key in migration.DESCRIPTORS:
            value=clone(probe.files[self.policy[key]['path']]['value'])
            for row in value['sources']:
                row['sha256']=new_pins[Path(row['path']).name]
            if key=='consumer_version':value['version']=versions.VERSION
            if key=='material_contract':value['schema_version']=material.SCHEMA
            if key=='proposal_interface':
                value['schema_version']=interface.SCHEMA
                value['rules']=clone(interface.RULES)
            self.scope['replacement_descriptors'][key]=put(self.root,'unit-descriptors/'+key+'.json',value)
        self.persist()
        self.signature_checks=[]

    def persist(self):
        value={'schema_version':migration.EXPRESSION_SCHEMA,'scope':self.scope,
            'acceptance':probe.ref('UNIT_FIXTURE_NOT_AN_ACCEPTANCE.json')}
        self.ref=put(self.root,'unit-migration.json',value)
        self.pointer={'development_supply':{**self.policy_ref,'enabled':True,'consumer_migration':self.ref}}
        put(self.root,'09_configs/research_programs_v1.json',self.pointer)

    def resolve(self):
        def modules(name):
            pin=self.scope['replacement_source_pins'][name+'.py']
            return types.SimpleNamespace(__file__=str(self.root/'10_scripts'/(name+'.py')),
                _QF_VERIFIED_SOURCE_SHA=pin)
        def receipt(root,ref,scope):
            self.signature_checks.append(clone(scope))
            return {'UNIT_TEST_ONLY_NOT_REAL_SIGNATURE':True}
        with patch.object(migration,'signed_receipt',side_effect=receipt), \
                patch.object(migration.importlib,'import_module',side_effect=modules):
            return migration.resolve(self.root,self.policy)

    def test_migration_acceptance_dependency_and_no_policy_write(self):
        raw=(self.root/self.policy_ref['path']).read_bytes()
        self.assertEqual(self.resolve(),self.scope)
        self.assertEqual(self.signature_checks,[self.scope])
        self.assertEqual((self.root/self.policy_ref['path']).read_bytes(),raw)
        self.assertEqual(self.policy['budget'],probe.policy['budget'])

    def test_migration_refuses_missing_or_failed_acceptance(self):
        with patch.object(migration,'signed_receipt',side_effect=ValueError('UNIT_REJECTED_ACCEPTANCE')):
            with self.assertRaisesRegex(ValueError,'UNIT_REJECTED_ACCEPTANCE'):
                migration.resolve(self.root,self.policy)

    def test_migration_capability_effects_and_schema_tamper(self):
        original=clone(self.scope)
        for edit,reason in (
            (lambda s:s['effects'].update(refill=True),'policy_and_effects'),
            (lambda s:s['expression_capability'].update(execution_schema='deterministic_hypothesis_dsl_v2'),'expression_capability'),
            (lambda s:s['renderer_revision']['current_renderer'].update(sha256='0'*64),'renderer_identity'),
            (lambda s:s['renderer_revision'].update(original_template=probe.ref('another-template.json')),'renderer_revision'),
            (lambda s:s.update(policy_id='foreign-policy'),'policy_and_effects')):
            self.scope=clone(original);edit(self.scope);self.persist()
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):self.resolve()

    def test_old_v1_schema_does_not_allow_new_fields(self):
        self.scope['schema_version']=migration.SCHEMA
        value={'schema_version':migration.SCHEMA,'scope':self.scope,'acceptance':probe.ref('unit.json')}
        self.ref=put(self.root,'unit-migration.json',value)
        self.pointer['development_supply']['consumer_migration']=self.ref
        put(self.root,'09_configs/research_programs_v1.json',self.pointer)
        with self.assertRaisesRegex(ValueError,'policy_and_effects'):self.resolve()

    def test_closure_and_historical_renderer_drift_reject(self):
        for path,reason in (
                ('10_scripts/research_development_supply.py','source_before_import'),
                (self.scope['renderer_revision']['historical_renderer']['path'],'historical_renderer_custody')):
            file=self.root/path;raw=file.read_bytes();file.write_bytes(raw+b'\n')
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,reason):self.resolve()
            file.write_bytes(raw)

    def test_renderer_selection_exact_scope_and_old_history(self):
        with patch.object(migration,'resolve',return_value=self.scope):
            self.assertEqual(migration.renderer_reference(self.root,self.policy,probe.old_context),
                self.scope['renderer_revision']['historical_renderer'])
            context=clone(probe.new_context)
            context['expression_capability']=migration.expression_context(self.scope)
            self.assertEqual(migration.renderer_reference(self.root,self.policy,context),
                self.scope['renderer_revision']['current_renderer'])
            for key in ('renderer','migration_scope_sha256','capability'):
                bad=clone(context);bad['expression_capability'][key]={} if key!='migration_scope_sha256' else '0'*64
                with self.subTest(key=key),self.assertRaisesRegex(ValueError,'expression_context_identity'):
                    migration.renderer_reference(self.root,self.policy,bad)
        with patch.object(migration,'resolve',return_value=None):
            with self.assertRaisesRegex(ValueError,'unqualified_expression'):
                migration.renderer_reference(self.root,self.policy,probe.new_context)


class ReopenTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='unit-reopen-',dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.descriptor={**clone(probe.initial),'schema_version':reopen.EXPRESSION_SCHEMA,
            'max_new_requests':1,'source_sequence':1,'target_sequence':2,
            'prior_request':next({'path':p,'sha256':f['sha256']} for p,f in probe.files.items() if p.endswith('/requests/001/request.json')),
            'prior_decision':next({'path':p,'sha256':f['sha256']} for p,f in probe.files.items() if p.endswith('/requests/001/decision.json')),
            'prior_evidence_sha256':probe.decision['source_reference']['sha256'],
            'addressed_limitation_sha256':reopen.limitation_digest(probe.decision['reopen_if'][0]),
            'relevance_basis':'NEW_INDEPENDENTLY_ACCEPTED_EXPRESSION_CAPABILITY',
            'request_contract':projection.PROMPT_CONTRACT,
            'previous_material_fingerprint':probe.initial['material_fingerprint'],
            'expression_migration_reference':probe.migration_ref}
        self.ref=probe.ref('unit-expression-reopen.json')
        self.values={p:clone(f['value']) for p,f in probe.files.items()}
        self.values[self.ref['path']]=self.descriptor
        pointer=clone(probe.get('09_configs/research_programs_v1.json'))
        pointer['development_supply']['consumer_migration']=probe.migration_ref
        self.values['09_configs/research_programs_v1.json']=pointer
        put(self.root,'09_configs/research_programs_v1.json',pointer)
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(reopen,'json_reference',side_effect=lambda root,ref:clone(self.values[ref['path']])))
        self.stack.enter_context(patch.object(reopen,'read_reference',return_value=b'UNIT_MISSING_ARCHIVE_BOUNDARY'))
        self.stack.enter_context(patch.object(projection,'verify_material_projection',return_value=clone(probe.old_context['material_projection'])))
        self.scope=clone(probe.expression_scope)
        self.stack.enter_context(patch.object(migration,'resolve',side_effect=lambda root,policy:clone(self.scope)))

    def resolve(self):return reopen.resolve(self.root,probe.policy,self.ref)

    def test_expression_reopen_same_material_actual_context(self):
        proof=self.resolve()
        self.assertEqual(proof['prior_request'],probe.request)
        self.assertEqual(proof['prior_decision'],probe.decision)
        self.assertEqual(proof['expression_capability'],migration.expression_context(self.scope))
        context=clone(probe.old_context);context.pop('material_initial')
        context.update(material_reopen=proof['context'],material_projection=proof['projection'],
            expression_capability=proof['expression_capability'],
            expression_previous_abstention=proof['expression_previous_abstention'])
        self.assertEqual(proof['expression_previous_abstention']['limitations'],probe.decision['reopen_if'])
        self.assertEqual(reopen.reconstruct(self.root,probe.policy,{'sequence':2,'context':context}),proof)
        for edit,reason in (
                (lambda c:c['expression_capability'].update(migration_scope_sha256='0'*64),'expression_capability_binding'),
                (lambda c:c.pop('expression_capability'),'expression_capability_binding'),
                (lambda c:c.pop('expression_previous_abstention'),'expression_abstention_feedback_binding'),
                (lambda c:c['expression_previous_abstention']['limitations'].pop(),'expression_abstention_feedback_binding'),
                (lambda c:c['expression_previous_abstention']['limitations'].reverse(),'expression_abstention_feedback_binding'),
                (lambda c:c['expression_previous_abstention'].update(prior_decision_sha256='0'*64),'expression_abstention_feedback_binding'),
                (lambda c:c['material_reopen'].update(target_sequence=1),'frozen_request_context_changed'),
                (lambda c:c['material_projection']['ohlcv']['rows'][0].__setitem__(4,-1),'frozen_request_context_changed')):
            bad=clone(context);edit(bad)
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                reopen.reconstruct(self.root,probe.policy,{'sequence':2,'context':bad})

    def test_expression_schema_and_authority_tamper_reject(self):
        old=clone(self.descriptor)
        for edit,reason in (
                (lambda d:d.update(schema_version=reopen.SCHEMA),'explicit_expression_schema'),
                (lambda d:d.pop('expression_migration_reference'),'explicit_expression_schema'),
                (lambda d:d.update(max_new_requests=2),'authority_bounds'),
                (lambda d:d.update(target_sequence=3),'sequence_bounds'),
                (lambda d:d.update(policy_sha256='0'*64),'immutable_policy_binding'),
                (lambda d:d.update(addressed_limitation_sha256='0'*64),'stored_limitation_binding')):
            self.values[self.ref['path']]=clone(old);edit(self.values[self.ref['path']])
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):self.resolve()

    def test_expression_reopen_no_accepted_migration_reject(self):
        self.scope=None
        with self.assertRaisesRegex(ValueError,'expression_independent_acceptance'):self.resolve()

    def test_eligible_budget_expiry_current_predecessor_and_dedup(self):
        proof=self.resolve()
        choose={'status':'WAIT_MATERIAL_INPUT_OR_GOVERNANCE'}
        registry={'development_supply':{'material_reopen':self.ref}}
        row={'request':clone(probe.request),'decision':clone(probe.decision),'directory':self.root/'001','sequence':1}
        now=datetime(2026,9,30,12,tzinfo=timezone.utc)
        self.assertEqual(reopen.eligible(self.root,probe.policy,registry,[row],choose,now),proof)
        for policy,rows,at,reason in (
                ({**probe.policy,'budget':{**probe.policy['budget'],'max_proposals':1}},[row],now,'budget_consumed'),
                (probe.policy,[row],datetime(2026,10,7,tzinfo=timezone.utc),'expired'),
                (probe.policy,[{**row,'request':{**probe.request,'created_at':'changed'}}],now,'current_predecessor_changed')):
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):
                reopen.eligible(self.root,policy,registry,rows,choose,at)
        reserved=clone(row)
        reserved['request']['context']['material_reopen']=clone(proof['context'])
        reserved['request']['context']['expression_capability']=clone(proof['expression_capability'])
        repeated=clone(proof);repeated['prior_request']=reserved['request']
        with patch.object(reopen,'resolve',return_value=repeated):
            with self.assertRaisesRegex(ValueError,'material_already_reserved'):
                reopen.eligible(self.root,probe.policy,registry,[reserved],choose,now)


class PublicationTests(unittest.TestCase):
    def test_uncached_publication_requests_same_renderer_scope(self):
        with tempfile.TemporaryDirectory(prefix='unit-pub-',dir=HERE) as name:
            root=Path(name);directory=root/'request2';directory.mkdir()
            request={'context':{**clone(probe.new_context),'parent_trial':'trial'},'predecessor_program':probe.request['predecessor_program']}
            def stop(root_arg,policy_arg,context_arg):
                self.assertEqual(context_arg,request['context'])
                raise RuntimeError('UNIT_SELECTED_RENDERER_STOP_BEFORE_WRITES')
            with patch.object(publication,'checked',return_value=root/'template.json'), \
                    patch.object(publication,'load',return_value=clone(probe.template)), \
                    patch.object(migration,'renderer_reference',side_effect=stop):
                with self.assertRaisesRegex(RuntimeError,'UNIT_SELECTED_RENDERER'):
                    publication.template_for_parent(root,probe.policy,request,directory,None)

    def test_cached_publication_rechecks_renderer_scope(self):
        with tempfile.TemporaryDirectory(prefix='unit-cache-',dir=HERE) as name:
            root=Path(name);directory=root/'request2';directory.mkdir()
            old=put(root,'10_versions/research_supply/unit-history/dsl.py',
                raw=(ROOT/'source/10_scripts/deterministic_hypothesis_dsl.py').read_bytes())
            new=put(root,'10_scripts/deterministic_hypothesis_dsl.py',
                raw=(ROOT/'candidate/10_scripts/deterministic_hypothesis_dsl.py').read_bytes())
            cached={'dsl_source':old}
            put(root,'request2/materializer-template.json',cached)
            request={'context':{**clone(probe.new_context),'parent_trial':'trial'}}
            with patch.object(migration,'renderer_reference',return_value=new) as selection:
                before=(directory/'materializer-template.json').read_bytes()
                with self.assertRaisesRegex(ValueError,'supply_cached_renderer_revision_mismatch'):
                    publication.template_for_parent(root,probe.policy,request,directory,None)
                selection.assert_called_once_with(root,probe.policy,request['context'])
                self.assertEqual((directory/'materializer-template.json').read_bytes(),before)
            with patch.object(migration,'renderer_reference',return_value=old) as selection:
                result=publication.template_for_parent(root,probe.policy,request,directory,None)
                self.assertEqual(result['dsl_source']['sha256'],old['sha256'])
                selection.assert_called_once_with(root,probe.policy,request['context'])


class SignedReceiptTests(unittest.TestCase):
    """Exercise real receipt guard, stubbing unavailable official validator only.

    Ephemeral fictional fixture data is NOT signed, NOT an acceptance receipt,
    NOT saved as an operational resource, and is deleted after each test.
    """
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='UNIT_NOT_ACCEPTANCE-',dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.scope={'UNIT_FIXTURE_NOT_AN_ACCEPTED_SCOPE':True}
        manifest=put(self.root,'unit-manifest.json',{'consumer_migration_scope':self.scope})
        self.signature={'reviewed_by':'cloud-hub-01 / Hermes','active_root_sha256':'a'*64,
            'manifest_path':str(self.root/manifest['path']),'manifest_sha256':manifest['sha256'],
            'decision':'ACCEPTED','reviewed_at':'UNIT_TIMESTAMP',
            'p0_snapshot_sha256':'0'*64,'p1_snapshot_sha256':'1'*64,'p2_snapshot_sha256':'2'*64}
        self.signature_ref=put(self.root,'15_hub_acceptance/UNIT_FICTIONAL_NO_SIGNATURE.json',self.signature)
        self.identity={'manifest_sha256':manifest['sha256'],'active_root_sha256':'a'*64}
        self.row={**self.signature,**self.identity,'canonical_accepted':True,'canonical_revalidation_required':False,
            'canonical_decision':'ACCEPTED','event_type':'CANONICAL_ACCEPTED','status':'CANONICAL_ACCEPTED',
            'source':'signed_hub_acceptance_v3','acceptance_evidence_path':str(self.root/self.signature_ref['path']),
            'acceptance_evidence_sha256':self.signature_ref['sha256'],'event_id':'UNIT_FICTIONAL_EVENT'}
        self.event=clone(self.row)
        self.registry=types.ModuleType('canonical_delivery_registry')
        self.registry.ROOT=self.root
        self.registry.root_sha256=lambda:'a'*64
        self.registry.acceptance_contract_errors=lambda value:[]
        self.registry.manifest_identity=lambda *a,**k:clone(self.identity)
        self.patch=patch.dict(sys.modules,{'canonical_delivery_registry':self.registry})
        self.patch.start();self.addCleanup(self.patch.stop)
        self.persist()

    def persist(self):
        self.signature_ref=put(self.root,'15_hub_acceptance/UNIT_FICTIONAL_NO_SIGNATURE.json',self.signature)
        self.row['acceptance_evidence_sha256']=self.signature_ref['sha256']
        rowref=put(self.root,'UNIT_READBACK_NOT_REGISTRY_ACCEPTANCE.json',self.row)
        self.accepted_ref=put(self.root,'UNIT_FIXTURE_RECEIPT.json',
            {'schema_version':'research_supply_migration_acceptance_v1','signature':self.signature_ref,'registry_readback':rowref})
        if self.event is not None:
            put(self.root,'14_ledgers/canonical_delivery_registry.jsonl',
                raw=(json.dumps(self.event,sort_keys=True,separators=(',',':'))+'\n').encode())

    def call(self):return migration.signed_receipt(self.root,self.accepted_ref,self.scope)

    def test_guard_traversal_without_real_signature_claim(self):
        self.assertEqual(self.call(),self.signature)

    def test_official_validator_failure_wrong_actor_or_root_reject(self):
        cases=(('signature_invalid',lambda:self.registry.__dict__.update(acceptance_contract_errors=lambda s:['UNIT_INVALID'])),
            ('signature_root',lambda:self.registry.__dict__.update(ROOT=self.root/'foreign')),
            ('independent_actor',lambda:self.signature.update(reviewed_by='Codex / self')),
            ('active_root_changed',lambda:self.signature.update(active_root_sha256='b'*64)))
        baseline=clone(self.signature)
        for reason,edit in cases:
            self.signature=clone(baseline);self.registry.ROOT=self.root
            self.registry.acceptance_contract_errors=lambda s:[]
            edit();self.persist()
            with self.subTest(reason=reason),self.assertRaisesRegex(ValueError,reason):self.call()

    def test_signed_scope_and_readback_alone_not_enough(self):
        with self.assertRaisesRegex(ValueError,'signed_scope'):
            migration.signed_receipt(self.root,self.accepted_ref,{'different_scope':True})
        self.event={'event_id':'UNIT_DIFFERENT_EVENT'};self.persist()
        with self.assertRaisesRegex(ValueError,'registry_event_absent'):self.call()
        self.event={**self.row,'canonical_accepted':False};self.persist()
        with self.assertRaisesRegex(ValueError,'registry_event_conflict'):self.call()

    def test_registry_actor_identity_and_acceptance_flags(self):
        original=clone(self.row)
        for key,value,reason in (
                ('canonical_accepted',False,'registry_receipt'),
                ('canonical_revalidation_required',True,'registry_receipt'),
                ('source','UNIT_UNSIGNED','registry_receipt'),
                ('active_root_sha256','0'*64,'registry_identity'),
                ('reviewed_by','Codex / self','registry_actor'),
                ('p2_snapshot_sha256','0'*64,'registry_actor')):
            self.row=clone(original);self.row[key]=value;self.persist()
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,reason):self.call()


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    for test,trace in result.expectedFailures:
        print('CONFIRMED_COUNTEREXAMPLE',test.id());print(trace)
    sys.exit(not result.wasSuccessful())
