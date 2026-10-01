"""Synthetic deployment/failure tests; no Hub/service/network/signing operations.

Native-only tests use temporary /tmp trees, never the strict report surface.
"""
import ast
import importlib.util
from contextlib import ExitStack, redirect_stdout
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import contracts as C
import prepare as P
import deploy as D
import activation as Activation
import runtime_probe as Probe


class FakeU:
    def __init__(self, root):
        self.root = root
    def raw(self, path):
        return path.read_bytes()
    def ref(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': C.sha(self.raw(path))}
    def checked(self, ref):
        body = self.raw(self.root / ref['path'])
        C.require(C.sha(body) == ref['sha256'], 'mock_checked_pin')
        return body
    def owner_observation(self, retained):
        return {'synthetic_only': True}


class FakeR:
    def __init__(self, U):
        self.U, self.events = U, []
    def atomic(self, path, body, mode=0o644):
        self.events.append(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    def restore_files(self, old, registry, before, after):
        for path, (body, mode) in old.items():
            self.atomic(path, body, mode)
        self.atomic(registry, before)
    def recover_after_failure(self, old, registry, before, after, started, error):
        if started:
            self.restore_files(old, registry, before, after)
        return {'database_restored': False, 'synthetic_only': True}


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='grammar-r4-', dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.here = self.root / 'deployment'
        (self.here / 'review').mkdir(parents=True)
        self.U = FakeU(self.root)
        self.R = FakeR(self.U)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        for module, name, value in ((P, 'HERE', self.here), (D, 'HERE', self.here), (D, 'ROOT', self.root)):
            self.stack.enter_context(patch.object(module, name, value))

    def test_exact_effect_v1_to_v2_only_and_negative_authority_changes(self):
        base = Path(__file__).resolve().parents[1]
        scope = json.loads((base / 'transition/prototypes/migration-scope.prototype.json').read_bytes())
        policy = json.loads((base / 'transition/baseline/policy11.json').read_bytes())
        before, after = scope['original_source_pins'], scope['replacement_source_pins']
        effects = dict(scope['effects'], historical_negative_interpretation='verified_null_execution_abstention_v1')
        C.validate_scope(scope, policy, before, after, effects)
        for field, bad in [('refund', True), ('new_allocation', True), ('economic_promotion', True),
            ('automatic_economic_retry', True), ('refill', True), ('original_policy_unchanged', 1),
            ('historical_negative_interpretation', 'HONEST_ABSTAIN')]:
            altered = copy.deepcopy(scope); altered['effects'][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                C.validate_scope(altered, policy, before, after, effects)
        altered = copy.deepcopy(scope); altered['effects']['extra_permission'] = False
        with self.assertRaises(ValueError): C.validate_scope(altered, policy, before, after, effects)
        with self.assertRaises(ValueError): C.prompt_effects(scope['effects'])

    def test_Pasteur_actual_probe_schema_no_fake_package_inputs(self):
        base = Path(__file__).resolve().parents[1] / 'transition'
        probe = json.loads((base / 'probe-inputs.json').read_bytes())
        scope = json.loads((base / 'prototypes/migration-scope.prototype.json').read_bytes())
        self.assertEqual(C.transition_probe_inputs(probe, scope), probe)
        self.assertNotIn('materializer_template', probe)
        for field, bad in [('original_status', 'HONEST_ABSTAIN'), ('proposal_cap', 3), ('authority_scope', 'ECONOMIC')]:
            altered = copy.deepcopy(probe); altered['expected'][field] = bad
            with self.assertRaises(ValueError): C.transition_probe_inputs(altered, scope)

    def test_final_v3_resource_namespace_pin_body_and_consumer_refs(self):
        qualification = self.root / 'qualification'; qualification.mkdir()
        for name in ('scoped_review_r4.py', 'consume_review_r4.py', 'qualification-request.txt', 'runtime-request.txt'):
            (qualification / name).write_bytes(b'SYNTHETIC_ONLY')
        resource_path = self.root / 'protected/resource-v3.json'; resource_path.parent.mkdir()
        resource = {'schema_version': 'same_mission_delta_review_resource_v2',
            'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'created_at': 'synthetic', 'expires_at': 'synthetic',
            'revised_at': 'synthetic', 'prior_prepared_resource': {}, 'owner_source': {}, 'upper_config': {},
            'historical_intents': [], 'quantity_basis': 'synthetic',
            'limits': {'historical_debits': 56, 'additional_calls': 2, 'global_total': 58, 'parallel': 1,
                'paid_retries': 0, 'max_turns': 40, 'run_seconds': 450, 'timeout': 480},
            'runtime': self.U.ref(qualification / 'scoped_review_r4.py'),
            'purposes': {phase: {'run_id': 'grammar-propagation-r4-' + phase + '-qual',
                'target_path': str((self.here / folder / 'manifest.json').relative_to(self.root)),
                'request_path': str((qualification / (phase + '-request.txt')).relative_to(self.root))}
                for phase, folder in (('qualification', 'review'), ('runtime', 'runtime-review'))},
            'native_sandbox_unchanged': True, 'historical_charges_retained': True,
            'automatic_retry': False, 'economic_allocation': False, 'refund': False, 'refill': False}
        body = C.encoded(resource); resource_path.write_bytes(body)
        (qualification / 'resource-v3-readback.json').write_bytes(body)
        refs = {'resource': self.U.ref(resource_path), 'runtime': resource['runtime'],
            'request': self.U.ref(qualification / 'qualification-request.txt')}
        with patch.object(P, 'ROOT', self.root), patch.object(P, 'QUALIFICATION', qualification), patch.object(P, 'RESOURCE', resource_path), patch.object(P, 'DRIVER_PIN', resource['runtime']['sha256']), patch.object(P, 'RESOURCE_PIN', refs['resource']['sha256']):
            result, files = P.qualification_inputs(self.U, refs, refs['resource']['sha256'])
            self.assertEqual(result, resource)
            self.assertIn(qualification / 'consume_review_r4.py', files)
            self.assertIn(qualification / 'runtime-request.txt', files)
            for altered in (refs | {'resource': refs['resource'] | {'path': 'protected/resource-v2.json'}},
                refs | {'request': refs['request'] | {'path': 'qualification-request.txt'}}):
                with self.assertRaises(ValueError): P.qualification_inputs(self.U, altered, refs['resource']['sha256'])
            with self.assertRaises(ValueError): P.qualification_inputs(self.U, refs, '0' * 64)
            (qualification / 'resource-v3-readback.json').write_bytes(b'{}')
            with self.assertRaises(ValueError): P.qualification_inputs(self.U, refs, refs['resource']['sha256'])

    def test_native_verify_branch_never_builds_package_or_mutates_root(self):
        source = (Path(__file__).resolve().parent / 'runtime_probe.py').read_text()
        self.assertNotIn('build_proposal_package', source)
        self.assertNotIn('owner_allocation', source)
        self.assertNotIn('sys.modules', source)
        self.assertIn('if args.verify_only or descriptor_path.exists():', source)
        self.assertIn('complete_old_task_replay', source)
        compile(source, 'runtime_probe.py', 'exec')

    def test_actual_renderer_dataframe_lag_no_fill_and_module_custody(self):
        expression = Path(__file__).resolve().parents[3]
        path = expression / 'candidate/10_scripts/deterministic_hypothesis_dsl.py'
        self.assertEqual(C.sha(path.read_bytes()), '7f92c67204eafea1e780ebba6ce4f60c02fb2b25f3b1ca8ae8f264259d135300')
        spec = importlib.util.spec_from_file_location('_inert_renderer_test', path)
        dsl = importlib.util.module_from_spec(spec); spec.loader.exec_module(dsl)
        value = json.loads((Path(__file__).resolve().parents[1] / 'v3-ratio-fixture.json').read_bytes())
        value['features'][1]['name'] = 'shape_only'
        for key in ('enter_long', 'exit_long'): value['signals'][key]['feature'] = 'shape_only'
        modules = dict(sys.modules)
        result = Probe.dataframe_behavior(dsl, value)
        self.assertTrue(result['causal_lag'])
        for name in ('freqtrade.strategy', 'active_root_contract', 'canonical_delivery_registry'):
            self.assertIs(sys.modules.get(name), modules.get(name))

    def test_activation_is_held_plan_only_and_preserves_original_pointer(self):
        with patch.object(Activation, 'ROOT', self.root), patch.object(Activation, 'HERE', self.here):
            pointer = {'path': 'policy11.json', 'sha256': C.POLICY_SHA, 'enabled': True,
                'material_reopen_admission_enabled': False, 'initial_material': {'original': True},
                'consumer_migration': {'path': str((self.here / 'accepted/consumer_migration.json').relative_to(self.root)), 'sha256': 'a'*64}}
            before = C.encoded({'development_supply': pointer, 'programs': []})
            scope = {'policy': {k: pointer[k] for k in ('path', 'sha256')}}
            ref = {'path': 'runtime/reopen.json', 'sha256': 'b'*64}
            after = json.loads(Activation.prospective_pointer(before, scope, ref))
            self.assertFalse(json.loads(before)['development_supply']['material_reopen_admission_enabled'])
            self.assertEqual(after['development_supply']['initial_material'], pointer['initial_material'])
            self.assertEqual(after['development_supply']['material_reopen'], ref)
            bad = json.loads(before); bad['development_supply']['material_reopen_admission_enabled'] = True
            with self.assertRaises(ValueError): Activation.prospective_pointer(C.encoded(bad), scope, ref)
        tree = ast.parse((Path(__file__).resolve().parent / 'activation.py').read_text())
        calls = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
        self.assertFalse({'atomic', 'register', 'sign'} & set(calls))
        self.assertNotIn('os.replace', ast.unparse(tree))

    def pins(self):
        prior = json.loads((Path(__file__).resolve().parents[3] / 'predecessor-source-r35/review/manifest.json').read_bytes())
        before = prior['consumer_migration_scope']['replacement_source_pins']
        after = dict(before)
        for name in C.NAMES:
            after[name] = C.sha(('synthetic replacement ' + name).encode())
        return before, after

    def test_six_only_and_renderer_unchanged(self):
        before, after = self.pins()
        C.source_delta(before, after)
        after['research_development_finite_allocation.py'] = '0' * 64
        with self.assertRaises(ValueError): C.source_delta(before, after)
        before, after = self.pins()
        after['deterministic_hypothesis_dsl.py'] = '0' * 64
        with self.assertRaises(ValueError): C.source_delta(before, after)

    def test_descriptor_exact_v2_addition_only(self):
        before, after = self.pins()
        value = {'schema_version': 'research_proposal_interface_v2', 'rules': {'no_loosen': True},
            'changes_old_requests': False, 'sources': [{'path': '10_scripts/' + n, 'sha256': before[n]} for n in sorted(C.NAMES)]}
        snapshot = copy.deepcopy(value)
        result = C.descriptor_delta(value, before, after, 'proposal_interface')
        self.assertEqual(value, snapshot)
        self.assertEqual(result['rules'], value['rules'])
        self.assertEqual(result['request_grammar'], C.GRAMMAR)
        bad = copy.deepcopy(value); bad['sources'].append(bad['sources'][0])
        with self.assertRaises(ValueError): C.descriptor_delta(bad, before, after, 'proposal_interface')

    def test_held_pointer_policy11_no_old_migration(self):
        pointer = {'path': 'policy11.json', 'sha256': C.POLICY_SHA, 'enabled': True,
                   'initial_material': {'path': 'old-initial.json', 'sha256': 'b' * 64}}
        registry = {'development_supply': pointer, 'programs': [{'unchanged': True}]}
        before = C.encoded(registry)
        scope = {'policy': {k: pointer[k] for k in ('path', 'sha256')}}
        migration = {'path': 'new-migration.json', 'sha256': 'a' * 64}
        after = json.loads(C.held_registry(before, scope, migration))
        self.assertIs(after['development_supply']['material_reopen_admission_enabled'], False)
        self.assertNotIn('material_reopen', after['development_supply'])
        self.assertEqual(after['programs'], registry['programs'])
        self.assertEqual(after['development_supply']['initial_material'], pointer['initial_material'])
        for field in ('consumer_migration', 'material_reopen'):
            bad = copy.deepcopy(registry); bad['development_supply'][field] = migration
            with self.assertRaises(ValueError): C.held_registry(C.encoded(bad), scope, migration)

    def test_launcher_prefix_only_duplicate_and_drift(self):
        body = b'#!/bin/sh\nexec OLD --entry same-owner\n'
        self.assertEqual(C.launcher_replacement(body, C.sha(body), 'OLD', 'NEW'), b'#!/bin/sh\nexec NEW --entry same-owner\n')
        for raw, pin in ((body + b'OLD', C.sha(body + b'OLD')), (body, '0' * 64)):
            with self.assertRaises(ValueError): C.launcher_replacement(raw, pin, 'OLD', 'NEW')

    def test_freeze_own_scope_and_conflict(self):
        path = self.here / 'review/item.json'
        P.freeze(path, {'one': 1}); P.freeze(path, {'one': 1})
        with self.assertRaises(ValueError): P.freeze(path, {'one': 2})
        with self.assertRaises(ValueError): P.freeze(self.root / 'not-owned.json', {})

    def test_host_guard_refuses_local_main(self):
        with self.assertRaises(ValueError): P.actual_only()

    def test_bounded_references_and_conflicting_pin(self):
        row = {'path': 'a', 'sha256': 'a' * 64, 'bytes': 1}
        self.assertEqual(C.unique_refs([row, row]), [row])
        with self.assertRaises(ValueError): C.unique_refs([row, row | {'sha256': 'b' * 64}])
        with self.assertRaises(ValueError): C.unique_refs([row | {'path': str(i)} for i in range(C.MAX_REFS + 1)])

    def test_code_only_rollback_and_later_writer_refusal(self):
        source, registry, database = [self.root / n for n in ('source.py', 'registry.json', 'database.db')]
        source.write_bytes(b'new'); registry.write_bytes(b'after'); database.write_bytes(b'NO_DB_RESTORE')
        outcome = D.guarded_recovery(self.U, self.R, {source: (b'old', 0o644)}, {source: b'new'}, registry, b'before', b'after', True, ValueError('synthetic'))
        self.assertFalse(outcome['database_restored'])
        self.assertEqual(source.read_bytes(), b'old')
        self.assertEqual(database.read_bytes(), b'NO_DB_RESTORE')
        source.write_bytes(b'foreign'); registry.write_bytes(b'after')
        with self.assertRaises(ValueError): D.guarded_recovery(self.U, self.R, {source: (b'old', 0o644)}, {source: b'new'}, registry, b'before', b'after', True, ValueError())
        self.assertEqual(source.read_bytes(), b'foreign')
        self.assertEqual(registry.read_bytes(), b'after')

    def test_registry_foreign_writer_refusal(self):
        source, registry = self.root / 'source', self.root / 'registry'
        source.write_bytes(b'new'); registry.write_bytes(b'foreign')
        with self.assertRaises(ValueError): D.guarded_recovery(self.U, self.R, {source: (b'old', 0o644)}, {source: b'new'}, registry, b'before', b'after', True, ValueError())
        self.assertEqual(source.read_bytes(), b'new')

    def run_probe_fixture(self, result=None, error=None):
        def child(*args, **kwargs):
            kwargs['stdout'].write(b'{"synthetic":true}\n')
            kwargs['stderr'].write(b'original diagnostic\n')
            if error: raise error
            return types.SimpleNamespace(returncode=result)
        with patch.object(D, 'probe_command', return_value=['NEVER_EXECUTED']), patch.object(D.subprocess, 'run', side_effect=child) as run:
            if error or result != 0:
                with self.assertRaises((ValueError, OSError)): D.run_probe(self.U)
            else:
                probe, proof = D.run_probe(self.U)
                self.assertTrue(proof['synthetic'])
            self.assertEqual(run.call_count, 1)
        self.assertEqual((self.here / 'review/runtime.stderr').read_bytes(), b'original diagnostic\n')
        return json.loads((self.here / 'review/runtime-exit.json').read_bytes())

    def test_probe_success_stream_custody_no_reentry(self):
        self.assertEqual(self.run_probe_fixture(result=0)['returncode'], 0)
        with patch.object(D, 'probe_command', return_value=['NEVER_EXECUTED']), patch.object(D.subprocess, 'run') as run:
            with self.assertRaises(FileExistsError): D.run_probe(self.U)
            run.assert_not_called()

    def test_probe_nonzero_preserved(self):
        self.assertEqual(self.run_probe_fixture(result=1)['returncode'], 1)

    def test_probe_timeout_preserved_without_retry(self):
        self.assertTrue(self.run_probe_fixture(error=subprocess.TimeoutExpired('mock', 240))['timeout'])

    def test_probe_spawn_error_has_exit_custody(self):
        self.assertEqual(self.run_probe_fixture(error=OSError('mock spawn failure'))['exception'], 'OSError')

    def test_runtime_receipt_last_resource_actor_and_held(self):
        for rel in ('review/manifest.json', 'review/runtime.stdout', 'review/runtime.stderr', 'review/runtime-exit.json',
                    'runtime/reopen-descriptor.json'):
            path = self.here / rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'{}\n')
        (self.here / 'review/runtime.stdout').write_bytes(C.encoded({'status': 'POLICY11_HELD_AUTHENTICATED_GRAMMAR_PASS',
            'verify_only': False, 'prospective_reopen': self.U.ref(self.here / 'runtime/reopen-descriptor.json')}))
        for name in ('signature.json', 'registry-event.json'):
            (self.root / name).write_bytes(b'{}\n')
        actor = self.root / 'actor.json'
        actor.write_bytes(C.encoded({'signature': self.U.ref(self.root / 'signature.json'), 'registry_readback': self.U.ref(self.root / 'registry-event.json')}))
        resource = {'limits': {'historical_debits': 56, 'global_total': 58}}
        manifest = {'manifest_id': 'synthetic', 'files': [], 'scoped_review_resource': resource,
            'scoped_review_resource_reference': {'path': 'protected-resource', 'sha256': 'a' * 64},
            'receiver_source_factory_dependency': {'status': 'PENDING'}, 'candidate_deployed': False}
        result = D.commit(self.U, self.R, manifest, actor, self.here / 'review/runtime-exit.json', {'synthetic_only': True})
        self.assertTrue(result['held'])
        self.assertEqual([p.name for p in self.R.events], ['manifest.json', 'deployment.json'])
        runtime = json.loads((self.here / 'runtime-review/manifest.json').read_bytes())
        self.assertEqual(runtime['scoped_review_resource'], resource)
        self.assertEqual(runtime['qualification_manifest'], self.U.ref(self.here / 'review/manifest.json'))
        self.assertEqual(runtime['qualification_acceptance'], self.U.ref(actor))
        receipt = json.loads((self.here / 'review/deployment.json').read_bytes())
        self.assertFalse(receipt['material_reopen_enabled'])
        self.assertFalse(receipt['database_restored'])

    def test_main_failure_phases_restore_only_code_registry(self):
        for phase in ('source', 'registry', 'probe', 'health', 'commit'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory(prefix='grammar-phase-', dir='/tmp') as tmp:
                root = Path(tmp).resolve()
                here = root / 'deployment'; (here / 'review').mkdir(parents=True)
                registry = root / '09_configs/research_programs_v1.json'; registry.parent.mkdir(parents=True)
                registry.write_bytes(b'before')
                database = root / 'database.db'; database.write_bytes(b'UNCHANGED')
                source = root / '10_scripts/source.py'; source.parent.mkdir(); source.write_bytes(b'old')
                (here / 'review/manifest.json').write_bytes(b'{}')
                actor = root / 'actor.json'; actor.write_bytes(b'{}')
                U, R = FakeU(root), FakeR(FakeU(root))
                fired = []
                original_atomic = R.atomic
                def atomic(path, body, mode=0o644):
                    if not fired and ((phase == 'source' and path == source) or (phase == 'registry' and path == registry)):
                        fired.append(phase); raise OSError('synthetic ' + phase)
                    original_atomic(path, body, mode)
                R.atomic = atomic
                R.stop_owners = lambda: None
                R.command = lambda *args: ''
                R.owner_readiness_budget = lambda: 1
                def health(seconds):
                    if phase == 'health': raise OSError('synthetic health')
                    return {'synthetic_only': True}
                R.start_owners_serialized = health
                U.retained_helpers = lambda: R
                retained = types.SimpleNamespace(quiescent=lambda *args: None)
                locked = [root / ('lock' + str(i)) for i in range(4)]
                transition = ({'synthetic_only': True}, {source: b'new'}, b'before', b'after', b'{}')
                proof = {'status': 'POLICY11_HELD_OFFLINE_FULL_PACKAGE_PASS', 'dispatch': False,
                         'raw_evidence_unchanged': True, 'material_reopen_enabled': False}
                with ExitStack() as stack:
                    for module, name, value in ((P, 'HERE', here), (D, 'HERE', here), (D, 'ROOT', root)):
                        stack.enter_context(patch.object(module, name, value))
                    stack.enter_context(patch.object(D, 'actual_only'))
                    stack.enter_context(patch.object(D, 'helpers', return_value=(retained, U)))
                    stack.enter_context(patch.object(D, 'transition', return_value=transition))
                    stack.enter_context(patch.object(D, 'lock_paths', return_value=locked))
                    stack.enter_context(patch.object(D.os, 'statvfs', return_value=types.SimpleNamespace(f_bavail=C.FLOOR, f_frsize=1)))
                    stack.enter_context(patch.object(D, 'run_probe', side_effect=ValueError('synthetic probe') if phase == 'probe' else None,
                                                     return_value=(here / 'review/probe.json', proof)))
                    stack.enter_context(patch.object(D, 'commit', side_effect=OSError('synthetic commit') if phase == 'commit' else None,
                                                     return_value={'synthetic_only': True}))
                    stack.enter_context(patch.object(sys, 'argv', ['deploy.py', '--acceptance', str(actor), '--acceptance-sha256', C.sha(b'{}')]))
                    with redirect_stdout(io.StringIO()), self.assertRaises((OSError, ValueError)):
                        D.main()
                self.assertEqual(source.read_bytes(), b'old')
                self.assertEqual(registry.read_bytes(), b'before')
                self.assertEqual(database.read_bytes(), b'UNCHANGED')
                self.assertTrue((here / 'review/deployment-attempt.json').exists())
                self.assertFalse((here / 'review/deployment.json').exists())

    def test_static_four_locks_qualification_and_no_actual_execution(self):
        paths = [str(p) for p in D.lock_paths()]
        self.assertEqual(len(paths), 4)
        source = Path(D.__file__).read_text()
        tree = ast.parse(source)
        main = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'main')
        calls = [ast.unparse(x.func) for x in ast.walk(main) if isinstance(x, ast.Call)]
        self.assertIn('R.stop_owners', calls)
        self.assertIn('R.start_owners_serialized', calls)
        self.assertIn('guarded_recovery', calls)
        self.assertIn('transition', calls)
        self.assertFalse(any(name.endswith('.sign') or name == 'sign' for name in calls))
        prepare_source = Path(P.__file__).read_text()
        self.assertIn('scoped_review_resource_reference=inputs', prepare_source)
        self.assertIn('source_CAS:', prepare_source)


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DeploymentTests))
    print(json.dumps({'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
                      'mock_only': True, 'Hub_operations': 0, 'paid_calls': 0, 'signatures': 0}))
    raise SystemExit(not result.wasSuccessful())
