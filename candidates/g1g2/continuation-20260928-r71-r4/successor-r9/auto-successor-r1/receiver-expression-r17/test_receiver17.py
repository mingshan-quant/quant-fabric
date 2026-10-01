"""Local contract fixtures only. No real Hermes signature or economic grant."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(HERE / 'candidate'))
import receiver_identity17 as I
import prepare_native_intake17 as P
import render_config as RC
import receiver_entry17 as E


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def module(path, source):
    value = types.ModuleType(path.stem)
    value.__file__ = str(path)
    exec(compile(source, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        old_path=list(sys.path)
        self.addCleanup(lambda:sys.path.__setitem__(slice(None),old_path))
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        evidence = json.loads((HERE / 'evidence/hub-readonly-20260930T093053Z.json').read_bytes())
        entries = {row['path']:row for row in evidence['files']}
        self.entries = entries
        candidates = {row['name']:row for row in json.loads((HERE/'test-inputs.json').read_bytes())['files']}
        self.candidates = candidates
        self.old = module(self.root / I.OLD / 'receiver_identity21.py',
            entries[str(I.OLD/'receiver_identity21.py')]['text'].encode())
        self.base = json.loads(entries[str(I.OLD/'intake-release21.json')]['text'])
        for entry in evidence['files']:
            self.write(entry['path'], entry['text'].encode())
        for name in I.ARTIFACTS:
            self.write(str(I.HERE / name), (HERE / 'candidate' / name).read_bytes())
        self.identity = module(self.root / I.HERE / 'receiver_identity17.py',
                               (HERE / 'candidate/receiver_identity17.py').read_bytes())
        self.h, self.adapter = self.old.original(self.root)
        self.policy_ref = {k: evidence['current_pointer'][k] for k in ('path', 'sha256')}
        self.policy = json.loads((self.root / self.policy_ref['path']).read_bytes())
        self.pin_map = {}
        for name in self.base['source_pins']:
            entry = candidates.get(name) or entries['10_scripts/'+name]
            source = entry['text'].encode()
            self.assertEqual(sha(source),entry['sha256'])
            self.pin_map[name] = self.write('10_scripts/' + name, source)['sha256']
        self.manifest_rel = '04_reports/expression-fixture/manifest.json'
        old_scope = json.loads(entries[self.base['migration_scope']['path']]['text'])
        self.scope = dict(schema_version=I.EXPRESSION, policy=self.policy_ref, policy_id=self.policy['policy_id'],
            original_source_pins=self.base['source_pins'], replacement_source_pins=self.pin_map,
            original_descriptors={k:self.policy[k] for k in I.DESCRIPTORS}, replacement_descriptors={},
            effects=old_scope['effects'], renderer_revision=dict(original_template=self.policy['template'],
                historical_renderer={'path':'10_versions/research_supply/fixture/dsl.py','sha256':self.base['source_pins']['deterministic_hypothesis_dsl.py']},
                current_renderer={'path':'10_scripts/deterministic_hypothesis_dsl.py','sha256':self.pin_map['deterministic_hypothesis_dsl.py']}),
            expression_capability={'UNIT_FIXTURE_ONLY':True})
        for key in I.DESCRIPTORS:
            self.scope['replacement_descriptors'][key] = self.save('04_reports/expression-fixture/'+key+'.json',
                {'UNIT_FIXTURE_ONLY':key, 'sources':self.pin_map})
        self.binding = dict(schema_version=I.SCHEMA, authority=False, policy=self.policy_ref,
            consumer_migration={}, migration_manifest={}, migration_scope=self.save('04_reports/expression-fixture/scope.json',self.scope),
            original_publication=self.ref(Path(self.policy_ref['path']).parent/'publication.json'),
            engineering={}, successor_template={})
        template = json.loads((self.root/self.policy['template']['path']).read_bytes())
        template['materializer']['dsl_source'] = self.scope['renderer_revision']['current_renderer']
        self.binding['successor_template'] = self.save('04_reports/expression-fixture/template-v3.json',template)
        self.binding['migration_manifest'] = dict(path=self.manifest_rel,sha256='0'*64)
        self.binding['engineering'] = self.save('04_reports/expression-fixture/engineering.json',I.engineering(self.binding,self.scope))
        artifacts = {name:self.ref(I.HERE/name) for name in I.ARTIFACTS}
        self.manifest = dict(consumer_migration_scope=self.scope,
            receiver_expression_compatibility=dict(schema_version='receiver_expression_compatibility_v1',
                namespace=str(I.HERE),policy=self.policy_ref,artifacts=artifacts,engineering=self.binding['engineering'],
                successor_template=self.binding['successor_template'],retained_source_pins=I.RETAINED_SOURCE_PINS,
                authority=False),
            files=[dict(**ref,bytes=(self.root/ref['path']).stat().st_size) for ref in artifacts.values()])
        self.binding['migration_manifest'] = self.save(self.manifest_rel,self.manifest)
        self.signature = dict(manifest_path=str(self.root/self.manifest_rel),
            manifest_sha256=self.binding['migration_manifest']['sha256'], delivery_identity='fixture-id',
            active_root_sha256='1'*64, reviewed_by='cloud-hub-01 / Hermes',reviewed_at='2026-09-30T00:00:00+00:00',
            decision='ACCEPT',p0_snapshot_sha256='2'*64,p1_snapshot_sha256='3'*64,p2_snapshot_sha256='4'*64)
        signature_ref = self.save('15_hub_acceptance/fixture-id.signature.json',self.signature)
        self.event = dict(self.signature,event_id='UNIT-FIXTURE-NOT-A-GRANT',
            event_type='CANONICAL_ACCEPTED',status='CANONICAL_ACCEPTED',source='signed_hub_acceptance_v3',
            canonical_accepted=True,canonical_revalidation_required=False,canonical_decision='ACCEPT',
            acceptance_evidence_path=str(self.root/signature_ref['path']),acceptance_evidence_sha256=signature_ref['sha256'])
        self.save('14_ledgers/canonical_delivery_registry_state.json',{'deliveries':[self.event]})
        self.event_raw = (json.dumps(self.event,sort_keys=True)+'\n').encode()
        self.write('14_ledgers/canonical_delivery_registry.jsonl',self.event_raw)
        accepted_ref = self.save('04_reports/expression-fixture/accepted-receipt.json',
            dict(schema_version='research_supply_migration_acceptance_v1',signature=signature_ref,
                 registry_readback=self.save('04_reports/expression-fixture/event.json',self.event)))
        self.binding['consumer_migration'] = self.save('04_reports/expression-fixture/migration.json',
            dict(schema_version=I.EXPRESSION,scope=self.scope,acceptance=accepted_ref))
        pointer = dict(enabled=True,**self.policy_ref,consumer_migration=self.binding['consumer_migration'])
        self.save('09_configs/research_programs_v1.json',{'development_supply':pointer})
        self.release = self.root/I.HERE/'receiver-expression-binding.json'
        self.binding_ref = self.save(str(self.release.relative_to(self.root)),self.binding)
        # Explicit cryptographic test double. The real original _accepted() still
        # validates state, exact latest ledger event, manifest and signature inventory.
        self.registry = types.SimpleNamespace(ROOT=self.root,acceptance_contract_errors=lambda s:[],
            root_sha256=lambda:'1'*64,manifest_identity=lambda p,root_binding:
                {k:self.signature[k] for k in ('manifest_path','manifest_sha256','delivery_identity','active_root_sha256')})
        self.old.release = lambda *args:self.base
        self.old.authority_registry = lambda *args:self.registry
        self.old.acceptance = lambda *args:('original-verified-fixture',b'unchanged')
        self.identity.retained = lambda root:self.old

    def write(self, rel, data):
        path = self.root/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
        return dict(path=str(rel),sha256=sha(data))

    def save(self, rel, value):
        return self.write(rel,encoded(value))

    def ref(self, rel):
        return dict(path=str(rel),sha256=sha((self.root/rel).read_bytes()))

    def authenticate(self):
        return self.identity.authenticate(self.root,self.release,self.binding_ref['sha256'])

    def test_positive_and_same_binding_replay_is_readonly(self):
        before={str(p):sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}
        first=self.authenticate();second=self.authenticate()
        self.assertEqual(first['accepted'],second['accepted'])
        self.assertEqual(first['pins'],self.pin_map)
        self.assertEqual(before,{str(p):sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()})

    def test_actual_original_signature_gate_not_bypassed(self):
        self.registry.acceptance_contract_errors=lambda s:['UNIT_SIGNATURE_REJECTED']
        with self.assertRaisesRegex(ValueError,'original_signature_invalid'):self.authenticate()

    def test_revoked_latest_event_rejects_old_accepted_receipt(self):
        path=self.root/'14_ledgers/canonical_delivery_registry.jsonl'
        later=dict(self.event,event_id='revoked',status='REJECTED')
        path.write_bytes(self.event_raw+(json.dumps(later)+'\n').encode())
        with self.assertRaisesRegex(ValueError,'exact_latest_event'):self.authenticate()

    def test_duplicate_event_rejected(self):
        self.write('14_ledgers/canonical_delivery_registry.jsonl',self.event_raw*2)
        with self.assertRaisesRegex(ValueError,'exact_latest_event'):self.authenticate()

    def test_active_pointer_mismatch_and_missing_migration(self):
        for pointer in ({'enabled':False,**self.policy_ref},dict(enabled=True,**self.policy_ref)):
            self.save('09_configs/research_programs_v1.json',{'development_supply':pointer})
            with self.assertRaisesRegex(ValueError,'current_migration_pointer'):self.authenticate()

    def test_disk_drift_rejected_even_with_accepted_scope(self):
        self.write('10_scripts/deterministic_hypothesis_dsl.py',b'# unverified disk wins\n')
        with self.assertRaisesRegex(ValueError,'source_hash:'):self.authenticate()

    def test_authority_change_rejected(self):
        bad=copy.deepcopy(self.scope)
        bad['replacement_source_pins']['canonical_delivery_registry.py']='0'*64
        with self.assertRaisesRegex(ValueError,'original_authority_changed'):
            I.validate_sources(self.old,self.base,bad)

    def test_old_template_not_implicitly_promoted(self):
        with self.assertRaisesRegex(ValueError,'new_template_required'):
            I.checked_template(self.h,self.root,self.policy,self.scope,self.policy['template'])
        template=json.loads((self.root/self.binding['successor_template']['path']).read_bytes())
        template['sample_class']='WRONG'
        wrong=self.save('04_reports/expression-fixture/wrong-template.json',template)
        with self.assertRaisesRegex(ValueError,'template_only_renderer_change'):
            I.checked_template(self.h,self.root,self.policy,self.scope,wrong)

    def test_release_path_hash_and_symlink_rejected(self):
        with self.assertRaisesRegex(ValueError,'source_hash:'):
            self.identity.authenticate(self.root,self.release,'0'*64)
        with self.assertRaisesRegex(ValueError,'explicit_versioned_release'):
            self.identity.authenticate(self.root,self.root/'latest.json',self.binding_ref['sha256'])
        original=self.root/'10_scripts/deterministic_hypothesis_dsl.py'
        target=self.root/'saved-dsl.py';original.rename(target);original.symlink_to(target)
        with self.assertRaisesRegex(ValueError,'physical_bounded_source'):self.authenticate()

    def test_installed_override_never_accepts_staged_root(self):
        helper=P.retained_helper(self.root)
        with self.assertRaisesRegex(ValueError,'no_staged_fallback'):
            helper.installed(self.root,self.release,self.binding_ref['sha256'],self.root)
        self.assertEqual(helper.native_capture.__code__.co_filename,
                         str(self.root/I.OLD/'prepare_native_intake21.py'))
        self.assertEqual(helper.fill.__code__.co_filename,
                         str(self.root/I.OLD/'prepare_native_intake21.py'))

    def test_helper_explicit_template_and_relocated_descriptors(self):
        f=types.SimpleNamespace(BATCH='fixture',SCHEMA='fixture',RESOURCE_SCHEMA='fixture',
            ROLE='fixture',MISSION='fixture',DECISION_SCHEMA='fixture')
        with patch.object(P,'identity',return_value=self.identity),\
             patch.object(self.identity,'installed',return_value=(f,self.pin_map)):
            helper=P.retained_helper(self.root)
            helper.installed(self.root,self.release,self.binding_ref['sha256'])
            relocated={k:self.save('04_reports/relocated/'+k+'.json',
                self.h.decode(self.h.checked_ref(self.root,ref)))
                for k,ref in self.scope['replacement_descriptors'].items()}
            result=helper.skeletons(f,self.policy,{'UNIT_FIXTURE_ONLY':True},'5'*64,7,relocated,self.policy_ref)
            self.assertEqual(result['policy']['template'],self.binding['successor_template'])
            self.assertIs(result['decision']['policy'],result['policy'])
            self.assertEqual(result['policy']['budget'],{k:None for k in helper.BUDGET})
            observed=[]
            material=types.ModuleType('research_material_contract')
            material.verify_binding=lambda root,policy:observed.append(policy)
            with patch.dict(sys.modules,{'research_material_contract':material}):
                imports=helper.prepare.__globals__['__builtins__']['__import__']
                facade=imports('research_material_contract',fromlist=())
                facade.verify_binding(self.root,{**self.policy,**relocated})
                self.assertEqual(observed,[self.policy])
                with self.assertRaisesRegex(ValueError,'prepare_only_current_descriptor_projection'):
                    facade.verify_binding(self.root,{**self.policy,**relocated,'budget':{}})

    def test_loader_wrong_root_and_forged_tag_rejected(self):
        pins={'research_consumer_bootstrap.py':self.base['source_pins']['research_consumer_bootstrap.py'],
              'receiver_fixture_leaf.py':sha(b'answer=17\n')}
        self.write('10_scripts/research_consumer_bootstrap.py',
            self.entries['10_scripts/research_consumer_bootstrap.py']['text'].encode())
        self.write('10_scripts/receiver_fixture_leaf.py',b'answer=17\n')
        previous=list(sys.meta_path)
        try:
            self.old.install_loader(self.root,pins)
            import receiver_fixture_leaf as leaf
            self.assertEqual(leaf.answer,17)
            self.old.install_loader(self.root,pins)
            leaf.__file__=str(self.root/'wrong-root/receiver_fixture_leaf.py')
            with self.assertRaisesRegex(ValueError,'loaded_source:'):self.old.install_loader(self.root,pins)
            leaf.__file__=str(self.root/'10_scripts/receiver_fixture_leaf.py')
            leaf.__loader__=None
            with self.assertRaisesRegex(ValueError,'checked_loader_missing:'):self.old.install_loader(self.root,pins)
        finally:
            sys.meta_path[:]=previous
            sys.modules.pop('receiver_fixture_leaf',None)
            sys.modules.pop('research_consumer_bootstrap',None)

    def test_installed_calls_native_contract_and_publication_then_rechecks(self):
        context=self.authenticate();calls=[]
        f=types.SimpleNamespace(REQUIRED_SOURCES=set(self.pin_map),_LOADED_SOURCE_SHA=self.pin_map,
            verify_policy=lambda *a,**kw:calls.append(('publication',kw)))
        migration=types.SimpleNamespace(resolve=lambda *a:self.scope,
            renderer_reference=lambda *a:self.scope['renderer_revision']['current_renderer'])
        imported={'research_development_finite_allocation':f,'research_supply_migration':migration,
                  'canonical_delivery_registry':self.registry}
        with patch.object(self.old,'install_loader',side_effect=lambda *a:calls.append('loader')),\
             patch.object(self.old,'checked_loaded',side_effect=lambda *a:calls.append('loaded')),\
             patch.object(self.identity.importlib,'import_module',side_effect=imported.__getitem__):
            result=self.identity.installed(self.root,self.release,self.binding_ref['sha256'])
        self.assertEqual(result,(f,self.pin_map))
        self.assertEqual(calls,['loader','loaded','loader',('publication',{'for_admission':False})])

    def test_config_renderer_preserves_existing_budget_and_replays_deterministically(self):
        original=json.loads(self.entries['09_configs/research_settlement_receiver.json']['text'])
        before=copy.deepcopy(original)
        artifacts={name:self.ref(I.HERE/name) for name in I.ARTIFACTS}
        rendered=RC.config_delta(original,self.binding,artifacts)
        self.assertEqual(original,before)
        self.assertEqual(rendered,RC.config_delta(original,self.binding,artifacts))
        permitted={'release','runner','intake_helper','qualification_adapter','engineering_manifest','pinned_inputs'}
        self.assertEqual({k:rendered[k] for k in rendered if k not in permitted},
                         {k:original[k] for k in original if k not in permitted})
        self.assertEqual(rendered['release']['sha256'],sha(encoded(self.binding)))

    def test_entry_never_supplies_parallel_native_resource_budget(self):
        with self.assertRaisesRegex(ValueError,'Main_explicit_resource_runtime_binding_required'):
            E.main_resource_required(self.root,self.root/'unused','unused',{})


if __name__=='__main__':
    unittest.main(verbosity=2)
