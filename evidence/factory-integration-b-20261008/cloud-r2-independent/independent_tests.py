"""Original four findings plus directly affected ABI guards, actual40 bodies.

Successful authority callbacks are synthetic; defect assertions are not PASS
security qualification. No production receipts or consumer execution.
"""
import ast
import copy
import importlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack
from unittest.mock import patch
from review_runner import OUT, BASE, SRC, R1, ACTUAL, MATH, sha, save

sys.argv = [sys.argv[0], '--r1-fixtures', str(R1), '--dependency-fixtures', str(ACTUAL),
            '--math-fixtures', str(MATH)]
spec = importlib.util.spec_from_file_location('author_setup_only', SRC / 'tests/source_namespace_compat_r2/test_b1_successor.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
OBSERVATIONS = []

def record(case, **data):
    row = {'case': case, **data, 'real_signed_acceptance': False}
    OBSERVATIONS.append(row)
    save('INDEPENDENT_OBSERVATIONS.json', OBSERVATIONS)
    print('OBSERVATION ' + json.dumps(row, sort_keys=True), flush=True)

def snapshot(root):
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}

class IndependentTests(unittest.TestCase):
    def setUp(self):
        self.fixture = A.SuccessorTests('test_whole40_and_current20_with_real_execution_records')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.c = c = self.fixture.c
        for name in c.pins:
            raw = (ACTUAL / name).read_bytes()
            (c.sources / name).write_bytes(raw)
            c.pins[name] = sha(raw)
        prior = BASE / 'cost-hub-deployment-r1/hybrid-canonical-r1/source-snapshot'
        for name in c.names:
            expected = c.scope24['replacement_source_pins'][name]
            paths = [BASE / 'cost-hub-loader-r1/closure/10_scripts' / name, A.t.PRE / name]
            if name == 'research_program_controller.py':
                paths.insert(0, prior / 'old_controller.py')
            if name == 'research_consumer_bootstrap.py':
                paths.insert(0, prior / 'old_bootstrap.py')
            path = next((p for p in paths if p.is_file() and sha(p.read_bytes()) == expected), None)
            self.assertIsNotNone(path, 'canonical24 actual bytes missing: ' + name)
            c.write('10_scripts/' + name, path.read_bytes())
        c.current = dict(c.scope24['replacement_source_pins'])
        c.original = {n: sha((c.root / '10_scripts' / n).read_bytes() + b'# synthetic earlier epoch\n')
                      if n in c.M.INITIAL_TRANSPORT_CHANGED else pin for n, pin in c.current.items()}
        for key in c.M.DESCRIPTORS:
            c.policy[key] = c.put('old-' + key + '.json', c.desc(key, c.original))
            c.base['replacement_descriptors'][key] = c.put('base-' + key + '.json', c.desc(key, c.current))
            c.overlay['replacement_descriptors'][key] = c.put('namespace-' + key + '.json', c.desc(key, c.pins))
        c.policy_ref = c.put('policy.json', c.policy)
        c.base.update(policy=dict(c.policy_ref, bytes=len(A.t.encoded(c.policy))),
                      original_descriptors={key: c.policy[key] for key in c.M.DESCRIPTORS},
                      original_source_pins=c.original, replacement_source_pins=c.current)
        ref = c.base['prior_rejection']['request']
        request = json.loads((c.root / ref['path']).read_text())
        request['policy_sha256'] = A.t.digest(c.policy)
        c.base['prior_rejection']['request'] = c.put(ref['path'], request)
        c.base_ref = c.put('base-migration.json', {'schema_version': c.M.INITIAL_TRANSPORT_SCHEMA,
                                                'scope': c.base, 'acceptance': c.base_accept})
        c.pointer.update(c.policy_ref)
        c.pointer['consumer_migration'] = c.base_ref
        c.overlay.update(policy=c.base['policy'], base_migration=c.base_ref,
                         base_scope_sha256=sha(A.t.encoded(c.base)))
        c.overlay['loader']['sha256'] = c.pins['research_supply_migration.py']
        c.save_overlay()
        self.events = []

    def prepare(self):
        self.finder = self.fixture.prepare()
        self.seed = self.fixture.boot
        return self.finder

    def authority(self, mutation=None, seed_real=False, mapped_real=False):
        c = self.c
        stack = ExitStack()
        stack.enter_context(patch.object(c.M, 'accepted_source60', return_value=c.original))
        stack.enter_context(patch.object(c.M, 'transport_source_binding', return_value=True))
        def signed(origin):
            def callback(root, ref, scope):
                self.events.append((origin, ref['path']))
                expected = c.base if ref == c.base_accept else c.overlay if ref == c.new_accept else None
                if scope != expected:
                    raise ValueError('INDEPENDENT_SYNTHETIC_SCOPE_MISMATCH')
                if mutation:
                    mutation(origin, ref, scope)
                return {'SYNTHETIC_NOT_ACCEPTANCE': True}
            return callback
        if not mapped_real:
            stack.enter_context(patch.object(c.M, 'signed_receipt', side_effect=signed('mapped')))
        if not seed_real:
            stack.enter_context(patch.object(self.seed, 'signed_receipt', side_effect=signed('seed')))
        return stack

    def resolved(self):
        self.prepare()
        with self.authority():
            self.assertEqual(self.c.M.resolve(self.c.root, self.c.policy), self.c.base)

    def test_01_F1_actual40_cold_and_current20_unchanged(self):
        c = self.c
        before = snapshot(c.root)
        self.resolved()
        with self.authority():
            self.assertEqual(c.V.verify_current(c.root, c.policy), c.desc('consumer_version', c.pins))
        self.assertTrue(c.M.namespace_loaded(c.root, c.overlay))
        self.assertEqual(snapshot(c.root), before)
        self.assertIs(sys.modules['research_program_controller'].retry_task, sys.modules['research_program_recovery'].retry_task)
        record(self._testMethodName, actual40_executed=True, canonical24_actual=True,
               current20=True, bytes_unchanged=True, authority='SYNTHETIC_ONLY')

    def test_02_F1_support_preloads_rejected_before_prepare(self):
        c = self.c
        seed = self.fixture.seed()
        rogue = types.ModuleType('research_program_recovery')
        rogue.__file__ = str(c.sources / 'research_program_recovery.py')
        sys.modules[rogue.__name__] = rogue
        with self.assertRaisesRegex(ValueError, 'namespace_unwitnessed_module:research_program_recovery'):
            seed.prepare_namespace_loader(c.root, c.policy, c.base, c.base_ref, c.overlay)
        self.assertNotIn('research_supply_migration', sys.modules)
        self.assertIs(sys.modules[rogue.__name__], rogue)
        record(self._testMethodName, F1='REJECTED_UNKNOWN_SUPPORT_PRELOAD')

    def test_03_F2_whole_dict_clone_of_actual_ProcessScope_rejected(self):
        self.resolved()
        c = self.c
        genuine = sys.modules['qf_process_scope']
        rogue = types.ModuleType(genuine.__name__)
        rogue.__dict__.update(genuine.__dict__)
        rogue.ProcessScope = lambda: 'UNTRUSTED'
        sys.modules[genuine.__name__] = rogue
        with self.assertRaisesRegex(ValueError, 'namespace_unwitnessed_module:qf_process_scope'):
            c.M.namespace_loaded(c.root, c.overlay)
        with self.authority(), self.assertRaisesRegex(ValueError, 'namespace_unwitnessed_module:qf_process_scope'):
            c.M.resolve(c.root, c.policy)
        self.assertIs(sys.modules[genuine.__name__], rogue)
        record(self._testMethodName, F2='REJECTED_UNKNOWN_OBJECT', copied_real_metadata=True)

    def test_04_F4_late_preload_rejected_before_any_remaining_import(self):
        self.prepare()
        c = self.c
        sys.modules['qf_process_scope'] = types.ModuleType('qf_process_scope')
        seen = []
        genuine = importlib.import_module
        def observed(name, *args, **kwargs):
            seen.append(name)
            return genuine(name, *args, **kwargs)
        with self.authority(), patch.object(importlib, 'import_module', side_effect=observed):
            with self.assertRaisesRegex(ValueError, 'namespace_unwitnessed_module:qf_process_scope'):
                c.M.resolve(c.root, c.policy)
        self.assertEqual(seen, [])
        self.assertEqual(self.events, [])
        record(self._testMethodName, F4='EARLY_REJECTION', later_imports=seen, receipts=self.events)

    def test_05_F3_canonical24_drift_during_new_receipt_still_escapes(self):
        self.prepare()
        c = self.c
        target = c.root / '10_scripts/active_root_contract.py'
        raw = target.read_bytes()
        def mutation(origin, ref, scope):
            if origin == 'mapped' and ref == c.new_accept:
                target.write_bytes(raw + b'# simulated concurrent canonical24 drift\n')
        with self.authority(mutation):
            self.assertEqual(c.M.resolve(c.root, c.policy), c.base)
        self.assertNotEqual(sha(target.read_bytes()), c.current[target.name])
        self.assertTrue(c.M.namespace_loaded(c.root, c.overlay))
        record(self._testMethodName, F3='PERSISTS', resolved_despite_canonical24_drift=True,
               receipts=self.events, mutation='SYNTHETIC_CALLBACK_MODELS_CONCURRENT_FILE_CHANGE')

    def test_06_F3_final_new_receipt_drift_still_escapes_resolve(self):
        self.prepare()
        c = self.c
        target = c.sources / 'qf_process_scope.py'
        count = 0
        def mutation(origin, ref, scope):
            nonlocal count
            if origin == 'mapped' and ref == c.new_accept:
                count += 1
                if count == 2:
                    target.write_bytes(target.read_bytes() + b'# drift during final new receipt\n')
        with self.authority(mutation):
            self.assertEqual(c.M.resolve(c.root, c.policy), c.base)
        with self.assertRaisesRegex(ValueError, 'namespace_execution_source_drift:qf_process_scope'):
            c.M.namespace_loaded(c.root, c.overlay)
        record(self._testMethodName, F3='PERSISTS', resolve_returned_after_final_new_receipt_drift=True,
               subsequent_attest_rejects=True, receipts=self.events,
               mutation='SYNTHETIC_CALLBACK_NOT_REAL_SIGNATURE')

    def test_07_ABI_actor_order_and_seed_receipt_rejection(self):
        self.prepare()
        c = self.c
        with self.assertRaisesRegex(ValueError, 'namespace_acceptance_before_execution'):
            importlib.import_module('native_cost_result_custody')
        seen = []
        genuine = importlib.import_module
        def observed(name, *args, **kwargs):
            if name == 'native_cost_result_custody':
                seen.append(list(self.events))
            return genuine(name, *args, **kwargs)
        with self.authority(), patch.object(importlib, 'import_module', side_effect=observed):
            c.M.resolve(c.root, c.policy)
        expected = [('mapped', c.base_accept['path']), ('mapped', c.new_accept['path']),
                    ('seed', c.base_accept['path']), ('seed', c.new_accept['path'])]
        self.assertEqual(seen, [expected])
        record(self._testMethodName, actor_receipts_before_import=seen[0], gate='DUAL_CALLBACK_CONSUMPTION_NOT_REAL_SIGNATURE')

    def test_08_ABI_unmocked_seed_verifier_rejects_synthetic_acceptance(self):
        self.prepare()
        c = self.c
        with self.authority(seed_real=True), self.assertRaisesRegex(ValueError, 'acceptance_receipt'):
            c.M.resolve(c.root, c.policy)
        self.assertNotIn('native_cost_result_custody', sys.modules)
        record(self._testMethodName, real_seed_receipt_parser_rejects=True, real_signature_positive='NOT_TESTED')

    def test_09_ABI_unmocked_mapped_verifier_rejects_synthetic_acceptance(self):
        self.prepare()
        c = self.c
        with self.authority(mapped_real=True), self.assertRaisesRegex(ValueError, 'acceptance_receipt'):
            c.M.resolve(c.root, c.policy)
        self.assertNotIn('native_cost_result_custody', sys.modules)
        self.assertEqual(self.events, [])

    def test_10_ABI_pure_constructor_no_own_future_receipt(self):
        c = self.c
        seed = self.fixture.seed()
        before = snapshot(c.root)
        with patch.object(seed, 'signed_receipt', side_effect=AssertionError('FUTURE_RECEIPT_REQUESTED')):
            seed.prepare_namespace_loader(c.root, c.policy, c.base, c.base_ref, c.overlay)
            c.V.consumer_descriptor(c.root, source_root=c.sources)
        self.assertEqual(snapshot(c.root), before)
        self.assertNotIn('native_cost_result_custody', sys.modules)

    def test_11_ABI_missing_support_and_old_v1_scope_fail_closed(self):
        c = self.c
        seed = self.fixture.seed()
        scope = copy.deepcopy(c.overlay)
        scope['execution_source_pins'].pop('artifact_rebind_template.py')
        with self.assertRaisesRegex(ValueError, 'namespace_execution_dependencies'):
            seed.prepare_namespace_loader(c.root, c.policy, c.base, c.base_ref, scope)
        scope = copy.deepcopy(c.overlay)
        scope['schema_version'] = 'research_supply_readonly_cost_namespace_v1'
        with self.assertRaisesRegex(ValueError, 'namespace_shape_and_effects'):
            seed.prepare_namespace_loader(c.root, c.policy, c.base, c.base_ref, scope)

    def test_12_ABI_legacy_installer_cannot_supply_witness(self):
        c = self.c
        c.install()
        with c.parser_authority(), self.assertRaisesRegex(ValueError, 'namespace_execution_witness_required'):
            c.M.resolve(c.root, c.policy)
        self.assertNotIn('native_cost_result_custody', sys.modules)

    def test_13_ABI_exact_typed_effects_and_transport_closed(self):
        c = self.c
        for key in ('refund', 'refill', 'new_allocation', 'automatic_economic_retry', 'economic_promotion', 'transport_admission'):
            for value in (True, 0, None):
                scope = copy.deepcopy(c.overlay)
                scope['effects'][key] = value
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, 'namespace_shape_and_effects'):
                    c.M.validate_source_namespace(c.root, c.policy, c.base, c.base_ref, scope)
        self.prepare()
        before = snapshot(c.root)
        with self.authority():
            for sequence in (1, 2, 3):
                with self.assertRaisesRegex(ValueError, 'readonly_namespace_no_transport_admission'):
                    c.M.transport_admission(c.root, c.policy, sequence)
        self.assertEqual(snapshot(c.root), before)

    def test_14_ABI_pointer_change_in_final_receipt_rejected(self):
        self.prepare()
        c = self.c
        count = 0
        def mutation(origin, ref, scope):
            nonlocal count
            if origin == 'mapped' and ref == c.new_accept:
                count += 1
                if count == 2:
                    c.pointer['enabled'] = False
                    c.save_pointer()
        with self.authority(mutation), self.assertRaisesRegex(ValueError, 'namespace_pointer_changed'):
            c.M.resolve(c.root, c.policy)

    def test_15_ABI_shared_final_callback_drift_also_escapes(self):
        self.prepare()
        c = self.c
        target = c.sources / 'freqtrade-cost-v2/qf_native_cashflow_v2.py'
        count = 0
        def mutation(origin, ref, scope):
            nonlocal count
            if origin == 'mapped' and ref == c.new_accept:
                count += 1
                if count == 2:
                    target.write_bytes(target.read_bytes() + b'# final shared byte drift\n')
        with self.authority(mutation):
            self.assertEqual(c.M.resolve(c.root, c.policy), c.base)
        self.assertTrue(c.M.namespace_loaded(c.root, c.overlay))
        record(self._testMethodName, F3='PERSISTS_SHARED_ABI', resolve_and_attest_miss_final_shared_drift=True,
               receipts=self.events, synthetic_callback=True)

def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'sqlite3.connect'):
        raise RuntimeError('review_forbidden_effect:' + event)
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        p = Path(os.fsdecode(args[0]))
        mode, flags = args[1], args[2]
        writing = isinstance(mode, str) and any(x in mode for x in 'wax+') or isinstance(flags, int) and flags & (1 | 2 | 64 | 512 | 1024)
        if writing and not p.resolve().is_relative_to(OUT):
            raise RuntimeError('review_write_outside_root')
        if str(p).startswith(('/opt/quant-fabric', '/root/')) or p.suffix == '.key':
            raise RuntimeError('review_production_or_secret_read')

if __name__ == '__main__':
    tempfile.tempdir = str(OUT / 'tmp')
    sys.addaudithook(guard)
    result = unittest.main(argv=[sys.argv[0]], verbosity=2, exit=False).result
    save('INDEPENDENT_CASE_RESULTS.json', {'tests_run': result.testsRun, 'failures': len(result.failures),
         'errors': len(result.errors), 'scenario_assertions_satisfied': result.wasSuccessful(),
         'defect_assertions_are_not_security_pass': True, 'real_signed_acceptance': False})
    sys.exit(0 if result.wasSuccessful() else 1)
