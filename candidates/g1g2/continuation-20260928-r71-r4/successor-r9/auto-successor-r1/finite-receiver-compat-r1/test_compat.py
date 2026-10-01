"""Offline compatibility boundaries; no signing, native calls or remote writes."""
import ast
import copy
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
import qualification_adapter as ORIGINAL
import test_qualification_adapter as OLD_TEST
import receiver_identity21 as ID
import prepare_native_intake21 as PREP
import qualification_adapter21 as ADAPTER
import receiver_runner21 as ENTRY

def encoded(value):
    return (json.dumps(value, indent=2) + '\n').encode()

def functions(path):
    return {n.name:ast.dump(n) for n in ast.parse(path.read_bytes()).body if isinstance(n,ast.FunctionDef)}

class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.pins = json.loads((HERE/'intake-release21.json').read_bytes())['source_pins']
        self.env = patch.dict('os.environ', QF_ROOT=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.original_meta = list(sys.meta_path)
        self.original_path = list(sys.path)
        original_modules = dict(sys.modules)
        def restore():
            sys.meta_path[:] = self.original_meta
            sys.path[:] = self.original_path
            for name in list(sys.modules):
                if name not in original_modules:
                    sys.modules.pop(name,None)
            for name in self.pins:
                key = name[:-3]
                if key in original_modules:
                    sys.modules[key] = original_modules[key]
        self.addCleanup(restore)
        self.signed_pins = dict(self.pins)
        for name in self.pins:
            sys.modules.pop(name[:-3],None)
            snapshot = HERE/'raw/observed-current21'/name
            self.copy(snapshot if snapshot.exists() else BASE/'finite-migration-r3/10_scripts'/name,
                      self.root/'10_scripts'/name)
            self.pins[name] = hashlib.sha256((self.root/'10_scripts'/name).read_bytes()).hexdigest()
        self.copy(BASE/'qualification_adapter.py',self.root/ID.ORIGINAL_ADAPTER)
        self.copy(BASE.parent/'deploy-versioned-r1/qualification-integration-r1/handoff.py',
                  self.root/ID.ORIGINAL_HANDOFF)
        for name in ('intake-release21.json','receiver-engineering21.json','receiver_identity21.py',
                     'handoff21.py','prepare_native_intake21.py','qualification_adapter21.py'):
            self.copy(HERE/name,self.root/ID.HERE_REL/name)
        self.release = json.loads((HERE/'intake-release21.json').read_bytes())
        for ref,local in [(self.release['migration_manifest'],'raw/migration-manifest.json'),
                          (self.release['migration_scope'],'raw/migration-scope.json')]:
            self.copy(HERE/local,self.root/ref['path'])

    def copy(self,src,dest):
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dest)

    def test_exact_release_only_not_selector(self):
        self.assertEqual(ID.release(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA),self.release)
        for path,pin in [(self.root/'other.json',ID.RELEASE_SHA),(self.root/ID.RELEASE,'0'*64)]:
            with self.assertRaisesRegex(ValueError,'fixed_release_only'):
                ID.release(self.root,path,pin)

    def test_fixed_release_cannot_relabel17_or_unsigned_other_closure(self):
        path = self.root/ID.RELEASE
        value = copy.deepcopy(self.release)
        value['source_pins'].pop('research_consumer_bootstrap.py')
        path.write_bytes(encoded(value))
        with self.assertRaisesRegex(ValueError,'source_hash'):
            ID.release(self.root,path,ID.RELEASE_SHA)

    def test_missing_or_changed_source_before_import_no_fallback(self):
        path = self.root/'10_scripts/research_proposal_abstention.py'
        raw = path.read_bytes()
        for data in (None,b'raise AssertionError("MUST_NOT_EXECUTE")'):
            if data is None:
                path.unlink()
            else:
                path.write_bytes(data)
            with self.assertRaises(ValueError):
                ID.install_loader(self.root,self.pins)
            self.assertNotIn('research_proposal_abstention',sys.modules)
            path.write_bytes(raw)

    def test_loaded_unverified_shadow_source_rejected(self):
        value = types.ModuleType('research_development_finite_allocation')
        value.__file__ = str(self.root/'10_scripts/research_development_finite_allocation.py')
        sys.modules[value.__name__] = value
        with self.assertRaisesRegex(ValueError,'loaded_source'):
            ID.install_loader(self.root,self.pins)

    def test_real_checked_loader_marks_source_and_detects_changed_bytes(self):
        ID.install_loader(self.root,self.pins)
        module = importlib.import_module('research_proposal_rejection')
        self.assertEqual(module._QF_VERIFIED_SOURCE_SHA,self.pins['research_proposal_rejection.py'])
        ID.install_loader(self.root,self.pins)
        (self.root/'10_scripts/research_proposal_rejection.py').write_bytes(b'MUTATED')
        with self.assertRaisesRegex(ValueError,'source_hash'):
            ID.install_loader(self.root,self.pins)

    def test_forged_loaded_marker_without_checked_loader_rejected(self):
        value = types.ModuleType('research_development_finite_allocation')
        value.__file__ = str(self.root/'10_scripts/research_development_finite_allocation.py')
        value._QF_VERIFIED_SOURCE_SHA = self.pins['research_development_finite_allocation.py']
        sys.modules[value.__name__] = value
        with self.assertRaisesRegex(ValueError,'checked_loader_missing'):
            ID.install_loader(self.root,self.pins)

    def test_original_utilities_pin_cannot_be_substituted(self):
        (self.root/ID.ORIGINAL_HANDOFF).write_bytes(b'raise AssertionError("UNTRUSTED")')
        with self.assertRaisesRegex(ValueError,'source_hash'):
            ID.release(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)

    def test_versioned_handoff_has_new_prep_release_pins_not_old17_alias(self):
        value = ID.module(self.root/ID.HERE_REL/'handoff21.py',
                hashlib.sha256((HERE/'handoff21.py').read_bytes()).hexdigest(),'test_handoff21')
        self.assertEqual(value.PINS['release'],ID.RELEASE_SHA)
        self.assertNotEqual(value.PINS['intake_helper'],'c4bce2b00bb51e1b237882a42987a77b4b08bad4554b55e93081bcba3803d01a')
        self.assertFalse(hasattr(value,'validate'))

    def test_real_full21_loaded_before_return_with_explicit_nonclosure_dependency_doubles(self):
        # These retained dependencies lie outside the signed 21-source closure.
        deps = {'research_program_recovery':('pre_execution_transport_failure','economic_execution_identity',
                    'retry_task','pre_execution_local_materialization_failure','validate_materialization_repair'),
                'strategy_compatibility':('legacy_indicator_failure','legacy_custody','prove_intent',
                    'V5','V6','V5_SHA','FAILURE_SHA'),
                'development_economic_interpretation':('cashflow_branch','development_scope','interpretation',
                    'validated_cashflow'),
                'artifact_rebind_template':('canonical','digest','rebind','require','sha')}
        doubles = {n:types.SimpleNamespace(**{k:Mock(side_effect=AssertionError('NO_DEPENDENCY_CALL')) for k in keys})
                   for n,keys in deps.items()}
        fixture_release = dict(self.release,source_pins=self.pins)
        with patch.dict(sys.modules,doubles), patch.object(ID,'release',return_value=fixture_release), \
                patch.object(ID,'acceptance',return_value=('TEST_CRYPTO_DOUBLE',b'event')) as accepted:
            F,pins = ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
            self.assertEqual(pins,self.pins)
            self.assertEqual(F._LOADED_SOURCE_SHA,pins)
            self.assertEqual(accepted.call_count,2)
            self.assertEqual(F.REQUIRED_SOURCES,set(pins))
            for name,pin in pins.items():
                self.assertEqual(sys.modules[name[:-3]]._QF_VERIFIED_SOURCE_SHA,pin)

    def test_unsigned_migration_cannot_import_new_finite_consumer(self):
        fixture_release = dict(self.release,source_pins=self.pins)
        with patch.object(ID,'release',return_value=fixture_release), \
                patch.object(ID,'acceptance',side_effect=ValueError('TEST_UNSIGNED')) as accepted:
            with self.assertRaisesRegex(ValueError,'TEST_UNSIGNED'):
                ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        accepted.assert_called_once()
        self.assertNotIn('research_development_finite_allocation',sys.modules)

    def test_observed_main_revision_cannot_use_fixed_prior_migration_release(self):
        self.assertNotEqual(self.signed_pins,self.pins)
        with self.assertRaisesRegex(ValueError,'source_hash'):
            ID.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA)
        self.assertNotIn('research_development_finite_allocation',sys.modules)

    def test_different_migration_manifest_or_engineering_projection_denied(self):
        for ref in (self.release['migration_manifest'],self.release['engineering_qualification']):
            path = self.root/ref['path']
            raw = path.read_bytes()
            path.write_bytes(b'{}')
            with self.assertRaises(ValueError):
                ID.acceptance(self.root,self.release,types.SimpleNamespace(ROOT=self.root))
            path.write_bytes(raw)

    def test_prep_has_no_staged_code_or17_fallback(self):
        with patch.object(PREP,'identity21',side_effect=AssertionError('NO_SOURCE_FALLBACK')):
            with self.assertRaisesRegex(ValueError,'no_staged_or_17_source_fallback'):
                PREP.installed(self.root,self.root/ID.RELEASE,ID.RELEASE_SHA,self.root)

    def test_runner_entry_requires_identity_before_original_logic(self):
        order = []
        helper = types.SimpleNamespace(RELEASE=ID.RELEASE,RELEASE_SHA=ID.RELEASE_SHA,
            raw=lambda *a: order.append('runner_read') or b'import builtins\nbuiltins.TEST_RECEIVER_LOG.append("entry")\n',
            installed=lambda *a:order.append('accepted21'))
        import builtins
        with patch.object(ENTRY,'identity',return_value=helper),patch.object(builtins,'TEST_RECEIVER_LOG',order,create=True):
            ENTRY.execute(self.root)
        self.assertEqual(order,['runner_read','accepted21','entry'])
        helper.installed = Mock(side_effect=ValueError('NO_ACCEPTANCE'))
        order.clear()
        with patch.object(ENTRY,'identity',return_value=helper):
            with self.assertRaisesRegex(ValueError,'NO_ACCEPTANCE'):
                ENTRY.execute(self.root)
        self.assertEqual(order,['runner_read'])

class AdapterTests(unittest.TestCase):
    def setUp(self):
        factory = tempfile.TemporaryDirectory
        self.f = OLD_TEST.AdapterTests(methodName='runTest')
        with patch.object(tempfile,'TemporaryDirectory',side_effect=lambda:factory(dir=HERE)):
            self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        # Explicit 21-source fixture transition; original signature and native custody doubles.
        added = {n:f.put(f.root/'10_scripts'/n,b'TEST_SOURCE21:'+n.encode())['sha256'] for n in ID.ADDED}
        self.pins = dict(f.pins,**added)
        f.pins = self.pins
        f.h.PINS['intake_helper'] = hashlib.sha256((HERE/'prepare_native_intake21.py').read_bytes()).hexdigest()
        f.intake.update(source_pins=self.pins,helper_sha256=f.h.PINS['intake_helper'])
        intake_ref = f.put(f.intake_path,f.intake)
        capture = f.capture(f.h.read(f.root/f.packed['native_choices']['path']),intake_ref['sha256'])
        f.packed.update(source_pins=self.pins,intake=intake_ref,native_capture=capture)
        f.put(f.packed_path,f.packed)
        f.engineering = f.event/'migration/manifest.json'
        scope = dict(replacement_source_pins=self.pins,original_source_pins={k:v for k,v in self.pins.items() if k not in ID.ADDED})
        f.h.MIGRATION_SCOPE = f.put(f.event/'migration/scope.json',scope)
        f.h.MIGRATION_MANIFEST = f.put(f.engineering,dict(consumer_migration_scope=scope))
        f.accept(f.engineering,'migration21')
        release = dict(source_pins=self.pins,migration_manifest=f.h.MIGRATION_MANIFEST,migration_scope=f.h.MIGRATION_SCOPE)
        f.h.ENGINEERING = f.put(f.event/'engineering21.json',ID.engineering(release))
        identity = types.SimpleNamespace(RELEASE=ID.RELEASE,engineering=ID.engineering,release=lambda *a:release)
        self.enterContext(patch.object(f.p,'identity21',return_value=identity,create=True))
        adapter_path = f.root/ID.HERE_REL/'qualification_adapter21.py'
        f.put(adapter_path,(HERE/'qualification_adapter21.py').read_bytes())
        self.enterContext(patch.object(ADAPTER,'__file__',str(adapter_path)))
        self.enterContext(patch.object(ADAPTER,'_runtime',return_value=(f.h,f.p,f.F,f.R,self.pins)))
        self.enterContext(patch.object(ADAPTER,'_module',side_effect=lambda path,pin:
                            f.site if path.name=='site_window_checked.py' else f.fence))

    def test_new_preparation21_scope_and_original_registration_consumer(self):
        f = self.f
        result = ADAPTER.prepare(f.root,f.out,f.packed_path,f.engineering)
        self.assertEqual(result['bindings']['source_pins'],self.pins)
        self.assertEqual(len(result['bindings']['source_pins']),21)
        signature,event = f.accept(f.out/'manifest.json','new21')
        receipt = ADAPTER.register(f.root,f.out/'manifest.json',signature,event)
        self.assertEqual(receipt['status'],'REGISTERED_READ_BACK_NOT_ACCEPTANCE')
        f.F.register.assert_called_once()
        q = f.obj(f.h.reference(f.root,f.out/'registration/registration-qualification.json'))
        expected = copy.deepcopy(q)
        self.assertEqual(f.original_verify(f.root,f.h.reference(f.root,f.out/'registration/registration-qualification.json'),
                                         expected=expected),expected)

    def test_old17_engineering_manifest_rejected_without_selection(self):
        f = self.f
        with self.assertRaisesRegex(ValueError,'fixed_migration_manifest'):
            ADAPTER.prepare(f.root,f.out,f.packed_path,f.event/'engineering/manifest.json')
        f.F.register.assert_not_called()

    def test_unsigned_migration_original_hmac_verifier_rejects(self):
        f = self.f
        f.R.acceptance_contract_errors.return_value = ['BAD_HMAC']
        with self.assertRaisesRegex(ValueError,'original_signature_invalid'):
            ADAPTER.prepare(f.root,f.out,f.packed_path,f.engineering)
        f.F.register.assert_not_called()

    def test_21_pack_cannot_reuse17_intake_identity(self):
        f = self.f
        f.intake['helper_sha256'] = 'c4bce2b00bb51e1b237882a42987a77b4b08bad4554b55e93081bcba3803d01a'
        f.packed['intake'] = f.put(f.intake_path,f.intake)
        f.put(f.packed_path,f.packed)
        with self.assertRaisesRegex(ValueError,'intake_identity'):
            ADAPTER.prepare(f.root,f.out,f.packed_path,f.engineering)

    def test_historical_original_signed_receipt_remains_readonly_original_verifier(self):
        f = self.f
        manifest = f.event/'engineering/manifest.json'
        signature,event = f.accept(manifest,'historic17',reviewed='2026-09-29T02:00:00+00:00')
        before = {str(p):p.read_bytes() for p in f.root.rglob('*') if p.is_file()}
        release = json.loads((HERE/'intake-release21.json').read_bytes())
        with patch.object(ID,'release',return_value=release),patch.object(ID,'install_loader'),\
             patch.object(ID,'original',return_value=(f.h,ORIGINAL)),\
             patch.object(ID.importlib,'import_module',return_value=f.R):
            result = ID.historical_acceptance(f.root,manifest,signature,event)
        self.assertEqual(result,ORIGINAL._accepted(f.h,f.R,f.root,manifest,signature,event))
        self.assertEqual(before,{str(p):p.read_bytes() for p in f.root.rglob('*') if p.is_file()})
        f.F.register.assert_not_called()

    def test_registry_event_order_and_signature_inventory_not_weakened(self):
        f = self.f
        row = dict(next(r for r in f.obj(f.h.reference(f.root,f.state))['deliveries'] if r['event_id']=='migration21'),event_id='later')
        f.put(f.ledger,f.ledger.read_bytes()+OLD_TEST.line(row))
        with self.assertRaisesRegex(ValueError,'exact_latest_event'):
            ADAPTER.prepare(f.root,f.out,f.packed_path,f.engineering)
        f.F.register.assert_not_called()

class ScopeTests(unittest.TestCase):
    def test_only_intake_loader_changes_no_budget_or_pack_semantics(self):
        before = functions(BASE.parent/'allocation-integration-r1/prepare_native_intake.py')
        after = functions(HERE/'prepare_native_intake21.py')
        for name in before.keys()-{'installed'}:
            self.assertEqual(before[name],after[name],name)

    def test_original_acceptance_and_registration_functions_unchanged(self):
        before = functions(BASE/'qualification_adapter.py')
        after = functions(HERE/'qualification_adapter21.py')
        for name in before.keys()-{'_runtime','_validate','prepare'}:
            self.assertEqual(before[name],after[name],name)

    def test_active_config_only_explicit_mechanical_refs_change(self):
        before = json.loads((HERE/'raw/receiver-config-before.json').read_bytes())
        after = json.loads((HERE/'receiver-config21.proposal.json').read_bytes())
        allowed = {'intake_helper','release','qualification_adapter','engineering_manifest','runner','pinned_inputs'}
        self.assertEqual(set(before),set(after))
        self.assertTrue({k for k in before if before[k]!=after[k]} <= allowed)
        for ref in before['pinned_inputs']:
            self.assertIn(ref,after['pinned_inputs'])
        for key in ('intake_helper','release','qualification_adapter','engineering_manifest','runner'):
            self.assertIn(after[key],after['pinned_inputs'])

if __name__ == '__main__':
    unittest.main(verbosity=2)
