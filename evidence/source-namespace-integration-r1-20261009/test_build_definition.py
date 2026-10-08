"""Isolated construction tests; real source pins, synthetic installation context."""
import argparse
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r3_definition',HERE/'build_definition.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
parser=argparse.ArgumentParser()
parser.add_argument('--scope24',default='/workspace/source-namespace-compat-r1-20261008/inputs/LIVE-SCOPE24.json')
parser.add_argument('--refs40',default='/workspace/source-namespace-compat-r2-20261008/delivery/ACTUAL_REFERENCE_PINS.json')
parser.add_argument('--runtime',default='/workspace/source-namespace-compat-r3-20261008/delivery/runtime/hub')
parser.add_argument('--descriptors',default='/workspace/source24-pr4-offline/candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12/transport-qualified-r1/review-v2')
args,_=parser.parse_known_args()

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.inputs=[Path(args.scope24).read_bytes(),Path(args.refs40).read_bytes(),
            (Path(args.runtime)/'research_supply_migration.py').read_bytes(),
            (Path(args.runtime)/'research_supply_versions.py').read_bytes()]
        self.base=b.decode(self.inputs[0])
        self.desc={k:(Path(args.descriptors)/(k+'.json')).read_bytes() for k in self.base['replacement_descriptors']}
        self.owner=b.encoded({'schema_version':'research_consumer_owner_scope_v1',
            'entrypoints':{'/opt/SYNTHETIC/10_scripts/observer.py':'1'*64},
            'import_modules':{'main':{'path':'/opt/SYNTHETIC/06_services/main.py','sha256':'2'*64}}})
        self.context={'schema':'qf_r3_integration_context_v1','root':'/opt/SYNTHETIC',
            'source_root':'/opt/SYNTHETIC/04_reports/EXPLICIT_FIXTURE/source',
            'base_migration':{'path':'04_reports/EXPLICIT_FIXTURE/unchanged-base-wrapper.json','sha256':'3'*64},
            'pointer':{'path':'09_configs/research_programs_v1.json','sha256':'4'*64},
            'original_owner_scope':{'path':'04_reports/EXPLICIT_FIXTURE/original-owner.json','sha256':b.sha(self.owner)},
            'active_root':{'path':'02_architecture/SYNTHETIC_ONLY.json','sha256':'5'*64},
            'installer':{'path':'04_reports/EXPLICIT_FIXTURE/install.py','sha256':'6'*64},
            'readonly_entry':{'path':'04_reports/EXPLICIT_FIXTURE/entry.py','sha256':'7'*64},
            'lock_contract':{'path':'04_reports/EXPLICIT_FIXTURE/lock-contract.json','sha256':'8'*64}}

    def build(self):
        return b.build_definition(*self.inputs,context_raw=b.encoded(self.context),
                                  owner_scope_raw=self.owner,descriptor_raws=self.desc)

    def test_actual_source_graph_exact_and_deterministic(self):
        result=b.build_definition(*self.inputs)
        self.assertEqual(len(result['source_rows']),42)
        self.assertEqual(len(result['primary36']),36)
        self.assertEqual(len(result['canonical24']),24)
        self.assertEqual(len(result['execution_support4']),4)
        self.assertEqual(result['exact_affected_canonical_names'],sorted(['research_supply_migration.py','research_supply_versions.py','research_consumer_bootstrap.py','research_program_controller.py']))
        self.assertEqual(b.encoded(result),b.encoded(b.build_definition(*self.inputs)))
        self.assertIsNone(result['consumer_migration_scope'])
        self.assertFalse(result['runtime_trust_qualified'])

    def test_descriptor_graph_without_live_context_or_future_receipt(self):
        result=b.build_definition(*self.inputs,descriptor_raws=self.desc)
        self.assertEqual(result['stage'],'SOURCE_AND_DESCRIPTOR_GRAPH_READY_LIVE_BINDINGS_REQUIRED')
        self.assertEqual(set(result['generated_descriptors']),set(self.desc))
        self.assertIsNone(result['consumer_migration_scope'])
        self.assertIsNone(result['cas_preconditions'])
        self.assertIsNone(result['new_owner_scope'])

    def test_real_descriptors_preserve_all_non_source_semantics(self):
        result=self.build();scope=result['consumer_migration_scope']
        self.assertEqual(scope['policy'],self.base['policy'])
        self.assertEqual(scope['base_scope_sha256'],b.sha(b.encoded(self.base)))
        self.assertEqual(scope['loader']['sha256'],b.MIGRATION_SHA)
        for key,raw in self.desc.items():
            original=b.decode(raw);new=result['generated_descriptors'][key]
            self.assertEqual({k:v for k,v in original.items() if k!='sources'},
                             {k:v for k,v in new.items() if k!='sources'})
            self.assertEqual([r['path'] for r in original['sources']],[r['path'] for r in new['sources']])
            self.assertEqual(scope['replacement_descriptors'][key]['sha256'],b.sha(b.encoded(new)))
        self.assertEqual(len(result['generated_descriptors']['consumer_version']['sources']),20)
        for key in ('material_contract','proposal_interface'):
            self.assertEqual(scope['replacement_descriptors'][key],self.base['replacement_descriptors'][key])
            self.assertFalse(result['descriptor_delta'][key]['byte_changed'])
        self.assertTrue(result['descriptor_delta']['consumer_version']['byte_changed'])
        self.assertEqual(result['new_owner_scope']['import_modules'],{})
        self.assertEqual(result['new_owner_scope']['entrypoints'],{'/opt/SYNTHETIC/04_reports/EXPLICIT_FIXTURE/entry.py':'7'*64})
        self.assertEqual(result['original_owner_scope_preserved'],self.context['original_owner_scope'])

    def test_review_requires_no_future_receipt_or_signature(self):
        result=self.build()
        self.assertFalse(result['future_acceptance_required_for_construction'])
        self.assertIsNone(result['pointer_change']['runtime_wrapper_reference'])
        self.assertFalse(result['production_execution'])
        self.assertFalse(result['new_grant'])
        self.assertEqual(result['installer_adapter_status'],'PENDING_REAL_INSTALLER_INTERFACE_VERIFICATION')

    def test_legacy_loader_pin_not_substituted_for_r3_factory(self):
        raw=self.inputs[2];self.inputs[2]=raw+b'\n'
        with self.assertRaisesRegex(ValueError,'fixed_input_pin'):self.build()

    def test_shared_or_support_pin_drift_is_rejected(self):
        values=b.decode(self.inputs[1]);values['files'][-1]['sha256']='9'*64
        self.inputs[1]=b.encoded(values)
        with self.assertRaisesRegex(ValueError,'fixed_input_pin'):self.build()

    def test_owner_pin_drift_is_rejected(self):
        self.owner+=b'\n'
        with self.assertRaisesRegex(ValueError,'owner_scope_pin'):self.build()

    def test_descriptor_drift_is_rejected(self):
        self.desc['consumer_version']+=b'\n'
        with self.assertRaisesRegex(ValueError,'original_descriptor_pin'):self.build()

    def test_cross_root_namespace_is_rejected(self):
        self.context['source_root']='/opt/OTHER/04_reports/source'
        with self.assertRaisesRegex(ValueError,'same_root_namespace'):self.build()

    def test_dotdot_and_backslash_are_rejected(self):
        for invalid in ('04_reports/../outside.py','04_reports\\outside.py'):
            with self.subTest(path=invalid):
                self.context['readonly_entry']['path']=invalid
                with self.assertRaisesRegex(ValueError,'relative_path'):self.build()

    def test_entry_cannot_pollute_flat40_source_directory(self):
        self.context['readonly_entry']['path']='04_reports/EXPLICIT_FIXTURE/source/entry.py'
        with self.assertRaisesRegex(ValueError,'entry_must_be_outside_exact_source_directory'):self.build()

    def test_unknown_context_fields_and_duplicate_json_are_rejected(self):
        self.context['signature']='SYNTHETIC_MUST_NOT_BE_USED'
        with self.assertRaisesRegex(ValueError,'context_shape'):self.build()
        with self.assertRaisesRegex(ValueError,'duplicate_json_key'):b.decode(b'{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError,'nonfinite_json'):b.decode(b'{"a":NaN}')

    def test_preimage_drift_canonical_owner_pointer_root_installer(self):
        result=self.build();before=result['cas_preconditions']
        self.assertFalse(b.check_preimage(result,copy.deepcopy(before))['installation_authorized'])
        for key in before:
            changed=copy.deepcopy(before)
            if key=='canonical24':changed[key]['research_supply_migration.py']='a'*64
            else:changed[key]['sha256']='a'*64
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'cas_preimage_changed'):
                b.check_preimage(result,changed)

if __name__=='__main__':
    unittest.main(argv=[sys.argv[0]],verbosity=2)
