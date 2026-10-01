"""Acyclic final regeneration fixtures, never production or genuine signing."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock,patch

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
import qualification_adapter as A
import test_qualification_adapter as B
import regenerate as G

class RegenerationTests(unittest.TestCase):
    def setUp(self):
        factory=tempfile.TemporaryDirectory
        self.f=B.AdapterTests(methodName='runTest')
        with patch.object(tempfile,'TemporaryDirectory',side_effect=lambda:factory(dir=HERE)):
            self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root=self.f.root
        self.accept_number=0
        self.ns=G.HUB+'/auto-successor-r1/TEST-immutable-final/receiver-compat'
        self.mp=G.HUB+'/auto-successor-r1/TEST-immutable-final/manifest.json'
        scope=json.loads((HERE/'raw/migration-scope.json').read_bytes())
        self.pins={}
        for name in scope['replacement_source_pins']:
            observed=HERE/'raw/observed-current21'/name
            source=observed if observed.exists() else BASE/'finite-migration-r3/10_scripts'/name
            value=source.read_bytes()
            self.f.put(self.root/'10_scripts'/name,value)
            self.pins[name]=hashlib.sha256(value).hexdigest()
        scope['replacement_source_pins']=self.pins
        self.scope=scope
        self.scope_path=self.root/G.HUB/'auto-successor-r1/TEST-immutable-final/consumer_migration_scope.json'
        self.scope_ref=self.f.put(self.scope_path,scope)
        self.config_path=self.root/'09_configs/config-before.json'
        self.f.put(self.config_path,(HERE/'raw/receiver-config-before.json').read_bytes())
        self.f.put(self.root/'10_scripts/research_settlement_qualification.py',(BASE/'qualification_adapter.py').read_bytes())
        self.f.put(self.root/G.HUB/'deploy-versioned-r1/qualification-integration-r1/handoff.py',
                   (BASE.parent/'deploy-versioned-r1/qualification-integration-r1/handoff.py').read_bytes())
        original_modules=dict(sys.modules)
        original_meta=list(sys.meta_path)
        original_path=list(sys.path)
        def restore():
            sys.meta_path[:]=original_meta
            sys.path[:]=original_path
            for name in list(sys.modules):
                if name not in original_modules:
                    sys.modules.pop(name,None)
            for name in self.pins:
                key=name[:-3]
                if key in original_modules:
                    sys.modules[key]=original_modules[key]
        self.addCleanup(restore)
        for name in self.pins:
            sys.modules.pop(name[:-3],None)
        self.outputs,self.binding=self.plan()
        for name,value in self.outputs.items():
            self.f.put(self.root/self.ns/name,value)

    def plan(self):
        return G.plan(self.scope_path,self.scope_ref,self.mp,self.ns,self.root,self.config_path)

    def identity(self):
        path=self.root/self.ns/'receiver_identity21.py'
        module=types.ModuleType('generated_identity_fixture')
        module.__file__=str(path)
        exec(compile(path.read_bytes(),str(path),'exec'),module.__dict__)
        return module

    def accept_final(self):
        rows=[dict(path=str(Path(self.ns)/n),sha256=G.sha(v),bytes=len(v)) for n,v in self.outputs.items()]
        manifest=dict(schema_version='TEST_SCOPE_ONLY',consumer_migration_scope=self.scope,
                      receiver_compatibility=self.binding,files=rows)
        self.f.put(self.root/self.mp,manifest)
        self.accept_number+=1
        return self.f.accept(self.root/self.mp,'final-TEST-DOUBLE-'+str(self.accept_number),
                             reviewed='2026-09-29T01:00:%02d+00:00'%self.accept_number)

    def test_generation_requires_no_manifest_bytes_or_self_hash(self):
        self.assertFalse((self.root/self.mp).exists())
        release=json.loads(self.outputs['intake-release21.json'])
        self.assertEqual(release['migration_manifest_path'],self.mp)
        self.assertNotIn('migration_manifest',release)
        self.assertEqual(release['source_pins'],self.pins)
        self.assertIn(G.PLACEHOLDER,self.outputs['receiver-config21.template.json'].decode())

    def test_generated_dependency_graph_has_no_hash_cycle(self):
        graph={n:{k for k,v in self.outputs.items() if G.sha(v).encode() in value}
               for n,value in self.outputs.items()}
        def visit(name,stack):
            self.assertNotIn(name,stack,(name,stack))
            for dep in graph[name]:
                visit(dep,stack+[name])
        for name in graph:
            visit(name,[])

    def test_deterministic_plan_no_source_latest_filename_search(self):
        self.assertEqual((self.outputs,self.binding),self.plan())
        with self.assertRaisesRegex(ValueError,'stale_r3_not_final'):
            G.plan(self.scope_path,self.scope_ref,G.HUB+'/review-r3/manifest.json',
                   self.ns,self.root,self.config_path)

    def test_source_drift_rejected_not_rehashed_or_selected(self):
        (self.root/'10_scripts/research_development_supply.py').write_bytes(b'NEW_UNFROZEN_MAIN_CODE')
        with self.assertRaisesRegex(ValueError,'file_hash'):
            self.plan()

    def test_emit_patch_only_new_local_scope_no_overwrite(self):
        with self.assertRaisesRegex(ValueError,'new_local_output_only'):
            G.emit_patch(self.outputs,HERE.parent/'outside')
        target=HERE/'TEST-not-created-output'
        patch_text=G.emit_patch(self.outputs,target)
        self.assertTrue(patch_text.startswith('*** Begin Patch'))
        self.assertIn(str(target/'intake-release21.json'),patch_text)
        self.assertFalse(target.exists())

    def test_signature_gate_precedes_any_candidate_loader(self):
        ID=self.identity()
        with patch.object(ID,'authority_registry',return_value=self.f.R),\
             patch.object(ID,'install_loader',side_effect=AssertionError('NO_CANDIDATE_IMPORT')) as loader:
            with self.assertRaises((ValueError,KeyError)):
                ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        loader.assert_not_called()
        self.assertNotIn('research_development_finite_allocation',sys.modules)

    def test_final_actual_signed_bytes_resolve_only_two_config_self_refs(self):
        self.accept_final()
        with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
            result=G.resolve_config(self.root,self.ns,self.mp)
        template=json.loads(self.outputs['receiver-config21.template.json'])
        ref=self.f.h.reference(self.root,self.root/self.mp)
        expected=copy.deepcopy(template)
        expected['engineering_manifest']=ref
        expected['pinned_inputs']=[ref if v.get('sha256')==G.PLACEHOLDER else v
                                   for v in expected['pinned_inputs']]
        self.assertEqual(result,expected)
        before=json.loads(self.config_path.read_bytes())
        for key in ('authorization','expires_at','max_events','governance_invocation','acceptor_invocation',
                    'repair_instructions'):
            self.assertEqual(result[key],before[key])
        self.assertEqual(result['eligible_predecessors'],before['eligible_predecessors']+[self.scope['policy']])
        self.f.F.register.assert_not_called()

    def test_same_registered_policy_added_once_with_preserved_config_proof(self):
        before=json.loads(self.config_path.read_bytes())
        config=json.loads(self.outputs['receiver-config21.template.json'])
        semantic=self.binding['config_semantics']
        self.assertEqual(semantic['reason'],'REGISTERED_SAME_POLICY_RESUME_NOT_NEW_AUTHORITY')
        self.assertEqual(semantic['policy'],self.scope['policy'])
        self.assertEqual(config['eligible_predecessors'].count(self.scope['policy']),1)
        self.assertEqual(G.preserved_config(before),G.preserved_config(config))
        self.assertEqual(semantic['config_before_sha256'],G.sha(self.config_path.read_bytes()))
        self.assertEqual(config['pinned_inputs'][:len(before['pinned_inputs'])],before['pinned_inputs'])
        for key in ('allocation_authority_changed','event_history_changed','consumed_claims_changed'):
            self.assertIs(semantic[key],False)
        self.assertEqual(semantic['prerequisite'],'MAIN_ORIGINAL_F_VALIDATE_PLAN_AND_CURRENT09_AUTHENTICATION')

    def test_already_eligible_exact_policy_not_duplicated(self):
        before=json.loads(self.config_path.read_bytes())
        before['eligible_predecessors'].append(self.scope['policy'])
        self.f.put(self.config_path,before)
        outputs,binding=self.plan()
        config=json.loads(outputs['receiver-config21.template.json'])
        self.assertEqual(config['eligible_predecessors'],before['eligible_predecessors'])
        self.assertEqual(config['eligible_predecessors'].count(self.scope['policy']),1)
        self.assertEqual(binding['config_semantics']['eligible_predecessors_before'],before['eligible_predecessors'])

    def test_ambiguous_or_conflicting_existing_policy_rejected(self):
        original=json.loads(self.config_path.read_bytes())
        for refs in (original['eligible_predecessors']*2,
                     [dict(self.scope['policy'],sha256='0'*64)],
                     [self.scope['policy'],self.scope['policy']]):
            with self.subTest(refs=refs):
                self.f.put(self.config_path,dict(original,eligible_predecessors=refs))
                with self.assertRaisesRegex(ValueError,'ambiguous_eligible_predecessors|conflicting_current_policy'):
                    self.plan()

    def test_no_policy_selector_or_missing_scope_fallback(self):
        original=copy.deepcopy(self.scope)
        variants=[dict(original,policy=dict(original['policy'],path=G.CURRENT_POLICY.replace('-09/','-10/'))),
                  dict(original,policy=dict(original['policy'],sha256='UNPINNED')),
                  {key:value for key,value in original.items() if key!='policy'}]
        for scope in variants:
            with self.subTest(scope=scope.get('policy')):
                self.scope_ref=self.f.put(self.scope_path,scope)
                with self.assertRaises((ValueError,KeyError)):
                    self.plan()

    def resign_template(self,template):
        ref=self.f.put(self.root/self.ns/'receiver-config21.template.json',template)
        manifest=json.loads((self.root/self.mp).read_bytes())
        manifest['receiver_compatibility']['artifacts']['receiver-config21.template.json']=ref
        for row in manifest['files']:
            if row['path']==ref['path']:
                row.update(sha256=ref['sha256'],bytes=len(G.encoded(template)))
        self.f.put(self.root/self.mp,manifest)
        self.accept_number+=1
        self.f.accept(self.root/self.mp,'changed-template-TEST-DOUBLE-'+str(self.accept_number),
                      reviewed='2026-09-29T01:00:%02d+00:00'%self.accept_number)

    def test_signed_template_cannot_expand_caps_authority_or_change_history_config(self):
        for key,value in (('max_events',3),('authorization',{'automatic_paid_retries':1}),
                          ('expires_at','2099-01-01T00:00:00+00:00'),('repair_instructions',[]),
                          ('include_registered_descendants',False)):
            with self.subTest(key=key):
                self.accept_final()
                template=json.loads(self.outputs['receiver-config21.template.json'])
                template[key]=value
                self.resign_template(template)
                with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
                    with self.assertRaisesRegex(ValueError,'preserved_receiver_config'):
                        G.resolve_config(self.root,self.ns,self.mp)
                self.f.F.register.assert_not_called()

    def test_signed_template_must_contain_exact_once_scoped_policy(self):
        before=json.loads(self.config_path.read_bytes())
        for refs in (before['eligible_predecessors'],
                     before['eligible_predecessors']+[self.scope['policy']]*2,
                     before['eligible_predecessors']+[dict(self.scope['policy'],sha256='0'*64)]):
            with self.subTest(refs=refs):
                self.accept_final()
                template=json.loads(self.outputs['receiver-config21.template.json'])
                template['eligible_predecessors']=refs
                self.resign_template(template)
                with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
                    with self.assertRaisesRegex(ValueError,'preserved_receiver_config'):
                        G.resolve_config(self.root,self.ns,self.mp)

    def test_signed_template_original_pins_and_mechanical_refs_are_exact(self):
        for key,value in (('pinned_inputs',[]),('runner',{'path':'UNSIGNED','sha256':'0'*64})):
            with self.subTest(key=key):
                self.accept_final()
                template=json.loads(self.outputs['receiver-config21.template.json'])
                template[key]=value
                self.resign_template(template)
                with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
                    with self.assertRaisesRegex(ValueError,'exact_original_and_mechanical_pins|exact_mechanical_config_reference'):
                        G.resolve_config(self.root,self.ns,self.mp)

    def test_r6_fixed_path_regeneration_binds_new_scope_not_previous_manifest(self):
        ns=G.HUB+'/auto-successor-r1/finite-migration-r6/review-r6/receiver-compat'
        mp=G.HUB+'/auto-successor-r1/finite-migration-r6/review-r6/manifest.json'
        scope_path=self.root/G.HUB/'auto-successor-r1/finite-migration-r6/review-r6/consumer_migration_scope.json'
        scope_ref=self.f.put(scope_path,self.scope)
        outputs,binding=G.plan(scope_path,scope_ref,mp,ns,self.root,self.config_path)
        self.assertEqual(binding['migration_manifest_path'],mp)
        self.assertEqual(binding['migration_scope'],scope_ref)
        self.assertEqual(json.loads(outputs['intake-release21.json'])['source_pins'],self.pins)
        self.assertNotEqual(outputs['receiver_identity21.py'],self.outputs['receiver_identity21.py'])
        self.assertFalse((self.root/mp).exists())
        self.f.F.register.assert_not_called()

    def test_generation_and_resolution_do_not_reset_event_or_consumed_reservations(self):
        paths=[self.root/'09_configs/research_settlement_receiver_state/TEST/launch-intent.json',
               self.root/'09_configs/research_settlement_receiver_state/TEST/completion.json',
               self.root/'14_ledgers/TEST-decision-consumed.json',
               self.root/'14_ledgers/TEST-resource-consumed.json']
        for path in paths:
            self.f.put(path,dict(TEST_ONLY=True,status='ORIGINAL_FAILURE_OR_CONSUMED_PRESERVED'))
        before={path:path.read_bytes() for path in paths}
        self.assertEqual((self.outputs,self.binding),self.plan())
        self.accept_final()
        with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
            result=G.resolve_config(self.root,self.ns,self.mp)
        self.assertEqual(before,{path:path.read_bytes() for path in paths})
        self.assertEqual(result['authorization'],json.loads(self.config_path.read_bytes())['authorization'])
        self.assertEqual(result['max_events'],2)
        self.f.F.register.assert_not_called()

    def test_unsigned_config_resolution_rejected_original_verifier(self):
        self.accept_final()
        self.f.R.acceptance_contract_errors.return_value=['TEST_BAD_HMAC']
        with patch.object(G,'original_authority',return_value=(self.f.h,A,self.f.R)):
            with self.assertRaisesRegex(ValueError,'original_signature_invalid'):
                G.resolve_config(self.root,self.ns,self.mp)

    def test_generated_helpers_use_exact_new_scope_and_artifact_hashes(self):
        self.accept_final()
        ID=self.identity()
        value=ID.release(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        accepted=ID.acceptance(self.root,value,self.f.R)
        self.assertEqual(accepted[0],self.f.h.reference(self.root,Path(self.f.obj(
            self.f.h.reference(self.root,self.f.state))['deliveries'][-1]['acceptance_evidence_path'])))
        # Changed config-template bytes cannot be accepted as the signed helper set.
        (self.root/self.ns/'receiver-config21.template.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'source_hash'):
            ID.acceptance(self.root,value,self.f.R)

    def test_template_generated_identity_accepts_exact_semantics_and_rejects_drift_before_loader(self):
        self.assertIn('config_semantics=__CONFIG_SEMANTICS__,',
                      (HERE/'templates/receiver_identity21.py.in').read_text())
        self.assertNotIn('__CONFIG_SEMANTICS__',self.outputs['receiver_identity21.py'].decode())
        signature,event=self.accept_final()
        ID=self.identity()
        release=ID.release(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        accepted=ID.acceptance(self.root,release,self.f.R)
        self.assertEqual(accepted[0],self.f.h.reference(self.root,signature))
        self.assertEqual(json.loads(accepted[1])['event_id'],event)
        original=json.loads((self.root/self.mp).read_bytes())
        variants=[]
        missing=copy.deepcopy(original)
        missing['receiver_compatibility'].pop('config_semantics')
        variants.append(missing)
        for key,value in (('reason','NEW_ALLOCATION_AUTHORITY'),
                          ('policy',dict(self.scope['policy'],sha256='0'*64)),
                          ('eligible_predecessors_after',[]),
                          ('preserved_config_sha256','0'*64),
                          ('consumed_claims_changed',True)):
            altered=copy.deepcopy(original)
            altered['receiver_compatibility']['config_semantics'][key]=value
            variants.append(altered)
        for manifest in variants:
            with self.subTest(semantic=manifest['receiver_compatibility'].get('config_semantics')):
                self.f.put(self.root/self.mp,manifest)
                self.accept_number+=1
                self.f.accept(self.root/self.mp,'semantic-drift-TEST-DOUBLE-'+str(self.accept_number),
                              reviewed='2026-09-29T01:00:%02d+00:00'%self.accept_number)
                with patch.object(ID,'authority_registry',return_value=self.f.R),\
                     patch.object(ID,'install_loader',side_effect=AssertionError('NO_CONSUMER_IMPORT')) as loader:
                    with self.assertRaisesRegex(ValueError,'signed_receiver_semantic_binding'):
                        ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
                loader.assert_not_called()
        self.f.F.register.assert_not_called()

    def test_generated_real_full21_load_after_original_acceptance(self):
        self.accept_final()
        ID=self.identity()
        deps={'research_program_recovery':('pre_execution_transport_failure','economic_execution_identity',
            'retry_task','pre_execution_local_materialization_failure','validate_materialization_repair'),
            'strategy_compatibility':('legacy_indicator_failure','legacy_custody','prove_intent','V5','V6','V5_SHA','FAILURE_SHA'),
            'development_economic_interpretation':('cashflow_branch','development_scope','interpretation','validated_cashflow'),
            'artifact_rebind_template':('canonical','digest','rebind','require','sha')}
        doubles={n:types.SimpleNamespace(**{k:Mock(side_effect=AssertionError('NO_DEPENDENCY_CALL')) for k in keys})
                 for n,keys in deps.items()}
        with patch.dict(sys.modules,doubles),patch.object(ID,'authority_registry',return_value=self.f.R),\
             patch.object(ID,'acceptance',wraps=ID.acceptance) as accepted:
            F,pins=ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        self.assertEqual(F._LOADED_SOURCE_SHA,self.pins)
        self.assertEqual(pins,self.pins)
        self.assertEqual(accepted.call_count,2)
        self.f.F.register.assert_not_called()

    def test_generated_adapter21_prepares_and_hands_off_to_original_register(self):
        self.accept_final()
        f=self.f
        def generated(name):
            return G.module(self.root/self.ns/name,G.sha(self.outputs[name]),'test_generated_'+name[:-3])
        h=generated('handoff21.py')
        prep=generated('prepare_native_intake21.py')
        adapter=generated('qualification_adapter21.py')
        h.PINS['signer']=f.h.PINS['signer']  # Explicit signer-byte fixture, never real signing.
        f.intake.update(source_pins=self.pins,helper_sha256=G.sha(self.outputs['prepare_native_intake21.py']))
        intake_ref=f.put(f.intake_path,f.intake)
        capture=f.capture(f.h.read(f.root/f.packed['native_choices']['path']),intake_ref['sha256'])
        f.packed.update(source_pins=self.pins,intake=intake_ref,native_capture=capture)
        f.put(f.packed_path,f.packed)
        with patch.object(adapter,'_runtime',return_value=(h,prep,f.F,f.R,self.pins)),\
             patch.object(prep,'current'),\
             patch.dict(sys.modules,canonical_delivery_registry=f.R),\
             patch.object(adapter,'_module',side_effect=lambda p,pin:f.site if p.name=='site_window_checked.py' else f.fence):
            result=adapter.prepare(self.root,f.out,f.packed_path,self.root/self.mp)
            self.assertEqual(result['bindings']['source_pins'],self.pins)
            signature,event=f.accept(f.out/'manifest.json','new21-TEST-DOUBLE')
            receipt=adapter.register(self.root,f.out/'manifest.json',signature,event)
        self.assertEqual(receipt['status'],'REGISTERED_READ_BACK_NOT_ACCEPTANCE')
        f.F.register.assert_called_once()

    def test_changed_scope_or_artifact_signed_binding_rejected(self):
        self.accept_final()
        ID=self.identity()
        value=ID.release(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        path=self.root/self.mp
        manifest=json.loads(path.read_bytes())
        manifest['receiver_compatibility']['new_allocation']=True
        self.f.put(path,manifest)
        # Even a crypto-double signed altered manifest must fail exact mechanical semantics.
        self.f.accept(path,'altered-TEST-DOUBLE')
        with self.assertRaisesRegex(ValueError,'signed_receiver_semantic_binding'):
            ID.acceptance(self.root,value,self.f.R)

if __name__=='__main__':
    unittest.main(verbosity=2)
