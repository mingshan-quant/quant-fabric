"""Isolated tests of Main's exact adapter; never launch or authenticate production.

The actual deployed signed_receipt function is extracted from local source. Its
HMAC/active-root primitives are test doubles, not signatures or acceptance proof.
All state, manifests, Registry rows and captures are tiny temporary fixtures.
"""
import ast
from contextlib import contextmanager, nullcontext
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('main_runtime_adapter_tested', HERE / 'runtime_entry_adapter.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


class RuntimeAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.here = self.root / 'reports/resource-revision-r13'
        self.put(self.here / 'runtime_entry_adapter.py', (HERE / 'runtime_entry_adapter.py').read_bytes())
        self.out = self.root / 'reports/finite-migration-r13/review-r13'
        self.state = self.root / '09_configs/research_settlement_receiver_state'
        self.event = self.state / 'original-event'
        self.control = self.event / 'repairs/consumer-migration-r13-runtime'
        self.intent = self.control / 'native-attempts/acceptor/launch-intent.json'
        self.manifest = self.out / 'manifest.json'
        self.revision = self.state / 'resource-revisions/r13/revision.json'
        self.put(self.revision, {'limits': {'historical_debits': 11, 'global_total': 13,
            'max_turns': 48, 'per_native_seconds': 450, 'parallel': 1, 'paid_retries': 0}})
        self.put(self.here / 'baseline-config.json', {'original': True})
        self.put(self.here / 'request-runtime.txt', b'original exact runtime request')
        self.put(self.here / 'native-invocation.json', {'args': ['/usr/bin/env', '-u', 'HERMES_YOLO']})
        self.pins = {}
        for i in range(20):
            name = 'source_' + str(i) + '.py'
            self.put(self.root / '10_scripts' / name, b'# isolated source\n')
            self.pins[name] = self.digest(self.root / '10_scripts' / name)
        self.verifier_path = self.root / '10_scripts/research_supply_migration.py'
        self.put(self.verifier_path, b'from _runtime_entry_test_receipt_bridge import signed_receipt\n')
        self.pins[self.verifier_path.name] = self.digest(self.verifier_path)
        self.policy_path = self.root / '09_configs/registered-policy09.json'
        self.put(self.policy_path, {'policy_id': 'original-policy09'})
        self.scope = {'replacement_source_pins': self.pins,
                      'policy': self.reference(self.policy_path), 'policy_id': 'original-policy09'}
        self.put(self.out / 'consumer_migration_scope.json', self.scope)
        self.put(self.manifest, {'consumer_migration_scope': self.scope,
            'files': [self.reference(self.root / '10_scripts' / name) for name in self.pins]})
        self.identity = 'a' * 64
        self.signature_path = self.root / '15_hub_acceptance' / (self.identity + '.original.json')
        self.signature = {'delivery_identity': self.identity, 'manifest_path': str(self.manifest),
            'manifest_sha256': self.digest(self.manifest), 'active_root_sha256': 'b' * 64,
            'reviewed_by': 'cloud-hub-01 / Hermes', 'reviewed_at': '2026-09-30T01:46:00+00:00',
            'decision': 'ACCEPTED'}
        for label in ('p0', 'p1', 'p2'):
            path = self.root / '15_hub_acceptance/review_snapshots' / (self.identity + '.' + label + '.json')
            self.put(path, {'label': label})
            self.signature[label + '_snapshot_sha256'] = self.digest(path)
        self.put(self.signature_path, self.signature)
        self.row = dict(self.signature, event_id='original-event', event_type='CANONICAL_ACCEPTED',
            status='CANONICAL_ACCEPTED', source='signed_hub_acceptance_v3', canonical_accepted=True,
            canonical_revalidation_required=False, canonical_decision='ACCEPTED',
            acceptance_evidence_path=str(self.signature_path), acceptance_evidence_sha256=self.digest(self.signature_path))
        self.row_path = self.out / 'registry-readback.json'
        self.put(self.row_path, self.row)
        self.ledger = self.root / '14_ledgers/canonical_delivery_registry.jsonl'
        self.put(self.ledger, (json.dumps(self.row) + '\n').encode())
        self.put(self.root / '14_ledgers/canonical_delivery_registry_state.json', {'deliveries': [self.row]})
        self.accepted_path = self.out / 'acceptance.json'
        self.put(self.accepted_path, {'schema_version': 'research_supply_migration_acceptance_v1',
            'signature': self.reference(self.signature_path), 'registry_readback': self.reference(self.row_path)})
        self.migration_path = self.out / 'accepted-consumer-migration.json'
        self.put(self.migration_path, {'scope': self.scope, 'acceptance': self.reference(self.accepted_path)})
        self.pointer_path = self.root / '09_configs/research_programs_v1.json'
        self.pointer = dict(self.scope['policy'], enabled=True,
                            consumer_migration=self.reference(self.migration_path))
        for key in ('initial_material', 'material_reopen'):
            path = self.root / '09_configs' / (key + '.json')
            self.put(path, {'existing_registered_reference': key})
            self.pointer[key] = self.reference(path)
        self.put(self.pointer_path, {'development_supply': self.pointer})
        self.config = self.root / '09_configs/research_settlement_receiver.json'
        self.put(self.config, {'signed_deployed': True})
        self.deployment = {'status': 'DEPLOYED_HEALTHY_PENDING_BOUND_RUNTIME_ACCEPTANCE',
            'manifest_sha256': self.digest(self.manifest), 'migration': self.reference(self.migration_path),
            'receiver_config_sha256': self.digest(self.config)}
        self.put(self.out / 'deployment.json', self.deployment)
        self.x = SimpleNamespace(ROOT=self.root, BASE=self.root / 'reports', HERE=self.here,
            STATE=self.state, EVENT=self.event, REVISION=self.revision, MANIFEST=self.manifest,
            MANIFEST_PIN=self.digest(self.manifest), SCOPE_PIN=self.digest(self.out / 'consumer_migration_scope.json'),
            CONFIG_PIN=self.digest(self.here / 'baseline-config.json'),
            RUNS={'runtime': 'consumer-migration-r13-runtime-qual'}, checked=self.checked,
            reference=self.reference, validate_revision=Mock(return_value=({}, {str(i): {} for i in range(12)})),
            require_quiet=Mock(), availability=Mock(return_value={'available': True}))
        self.signature_check = Mock(return_value=[])
        identity = {k: self.signature[k] for k in
                    ('delivery_identity', 'manifest_path', 'manifest_sha256', 'active_root_sha256')}
        self.registry = SimpleNamespace(ROOT=self.root, acceptance_contract_errors=self.signature_check,
            root_sha256=lambda: 'b' * 64, manifest_identity=lambda *a, **kw: identity)
        source = HERE.parent / 'finite-migration-r13/10_scripts/research_supply_migration.py'
        tree = ast.parse(source.read_text())
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name in {'require', 'signed_receipt'}]
        namespace = {'json': json, 'Path': Path, 'reference': self.read_ref}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        self.receipt_function = namespace['signed_receipt']
        self.verifier = Mock(side_effect=self.signed_receipt)
        bridge = ModuleType('_runtime_entry_test_receipt_bridge')
        bridge.signed_receipt = self.verifier
        old_path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), old_path))
        self.patches = [patch.object(A, 'HERE', self.here),
            patch.object(A, '__file__', str(self.here / 'runtime_entry_adapter.py')),
            patch.object(A, 'REVISION_PIN', self.digest(self.revision)),
            patch.dict(sys.modules, {'_runtime_entry_test_receipt_bridge': bridge})]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.R = SimpleNamespace(locked=lambda path: nullcontext(), freeze=self.freeze,
                                 sha=lambda raw: hashlib.sha256(raw).hexdigest())
        self.runner = SimpleNamespace(R=self.R, protected=self.protected, check_native_window=Mock(), native=Mock())
        self.x.load_runner = lambda: (self.runner, {})
        self.receipt_path = self.root / 'reports/fake-capture/receipt.json'
        self.put(self.receipt_path, {'capture': 'isolated only'})
        self.eligibility_intent = self.event / 'repairs/consumer-migration-r13/native-attempts/acceptor/launch-intent.json'
        inventory = {}
        for index in range(11):
            path = self.event / ('repairs/historical-' + str(index)) / 'native-attempts/acceptor/launch-intent.json'
            self.put(path, {'unit': 'qf-native-historical-' + str(index), 'status': 'FAILED_PRESERVED'})
            inventory[str(path.relative_to(self.root))] = self.reference(path)
        self.put(self.eligibility_intent, {'unit': 'qf-native-consumer-migration-r13-qual',
            'authorization_ref': 'manifest-sha256:' + self.x.MANIFEST_PIN,
            'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
            'resource_revision': self.reference(self.revision)})
        inventory[str(self.eligibility_intent.relative_to(self.root))] = self.reference(self.eligibility_intent)
        self.inventory = inventory
        self.x.validate_revision.return_value = ({}, inventory)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())

    def digest(self, path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def checked(self, path, pin=None):
        if path.resolve() != path or not path.is_file():
            raise ValueError('physical_input')
        raw = path.read_bytes()
        if pin is not None and hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError('input_hash')
        return raw

    def reference(self, path):
        return {'path': str(path.relative_to(self.root)), 'sha256': self.digest(path)}

    def read_ref(self, root, ref):
        return json.loads(self.checked(root / ref['path'], ref['sha256']))

    def signed_receipt(self, *args):
        with patch.dict(sys.modules, {'canonical_delivery_registry': self.registry}):
            return self.receipt_function(*args)

    def freeze(self, path, value):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        if path.exists() and path.read_bytes() != raw:
            raise ValueError('immutable_conflict')
        self.put(path, raw)

    def protected(self, root, path):
        path.mkdir(parents=True, exist_ok=True)
        return path

    def main(self, observe=False):
        with patch.object(A, 'parent_module', return_value=self.x), patch('builtins.print'):
            return A.main(observe=True) if observe else A.main()

    def simulate_native(self, root, report, template, request, authorization, run_id, **kw):
        value = {'at': 'isolated', 'unit': 'qf-native-' + run_id,
            'authorization_ref': authorization, 'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'}
        self.runner.reserve_native(root, kw['control_dir'], self.intent, value)
        self.runner.check_native_window(kw['control_dir'])
        return self.receipt_path, 'isolated native result'

    def test_existing_intent_rejected_before_all_preflight_and_provider_calls(self):
        self.put(self.intent, {'old': True})
        with self.assertRaisesRegex(ValueError, 'existing_intent'):
            self.main()
        self.x.validate_revision.assert_not_called()
        self.x.availability.assert_not_called()
        self.runner.native.assert_not_called()

    def test_wrong_parent_hash_rejected_without_import(self):
        self.put(self.here / 'native_resource_extension.py', b'not original helper')
        with self.assertRaisesRegex(ValueError, 'unchanged_resource_parent'):
            A.parent_module()

    def test_wrong_authoritative_revision_hash_rejected(self):
        self.put(self.revision, {'changed': True})
        with self.assertRaisesRegex(ValueError, 'input_hash'):
            A.deployed_binding(self.x)

    def test_failed_deployment_rejected(self):
        self.deployment['status'] = 'ROLLED_BACK'
        self.put(self.out / 'deployment.json', self.deployment)
        with self.assertRaisesRegex(ValueError, 'successful_bound_deployment'):
            A.deployed_binding(self.x)

    def test_manifest_mutation_rejected(self):
        self.put(self.manifest, {'changed': True})
        with self.assertRaisesRegex(ValueError, 'input_hash'):
            A.deployed_binding(self.x)

    def test_live_source21_mutation_rejected(self):
        self.put(self.root / '10_scripts/source_19.py', b'changed')
        with self.assertRaisesRegex(ValueError, 'input_hash'):
            A.deployed_binding(self.x)

    def test_wrong_deployed_config_rejected(self):
        self.put(self.config, {'different': True})
        with self.assertRaisesRegex(ValueError, 'input_hash'):
            A.deployed_binding(self.x)

    def test_original_hmac_error_propagates_before_native(self):
        self.signature_check.return_value = ['hmac_invalid']
        with self.assertRaisesRegex(ValueError, 'signature_invalid'):
            self.main()
        self.runner.native.assert_not_called()
        self.x.availability.assert_not_called()

    def test_exact_registered_acceptance_and_five_readonly_paths(self):
        revision, protected, pins = A.deployed_binding(self.x)
        self.assertEqual(len(protected), 5)
        self.assertIn(str(self.signature_path), protected)
        self.assertEqual(revision['limits']['global_total'], 13)
        self.verifier.assert_called_once_with(self.root, self.reference(self.accepted_path), self.scope)
        self.assertIn(self.reference(self.config), pins)

    def test_active_registered_policy_pointer_is_phase_pinned(self):
        _, _, pins = A.deployed_binding(self.x)
        self.assertIn(self.reference(self.pointer_path), pins)
        self.assertEqual(self.pointer['consumer_migration'], self.deployment['migration'])

    def test_disabled_active_pointer_rejected_before_native(self):
        self.pointer['enabled'] = False
        self.put(self.pointer_path, {'development_supply': self.pointer})
        with self.assertRaises(ValueError):
            self.main()
        self.runner.native.assert_not_called()
        self.x.availability.assert_not_called()

    def test_different_current_migration_pointer_rejected(self):
        self.pointer['consumer_migration'] = dict(self.pointer['consumer_migration'], sha256='f' * 64)
        self.put(self.pointer_path, {'development_supply': self.pointer})
        with self.assertRaises(ValueError):
            A.deployed_binding(self.x)

    def test_active_pointer_mutation_after_preflight_prevents_reservation(self):
        def changed_pointer(*args, **kwargs):
            self.pointer['enabled'] = False
            self.put(self.pointer_path, {'development_supply': self.pointer})
            return self.simulate_native(*args, **kwargs)
        self.runner.native.side_effect = changed_pointer
        self.main()
        self.assertFalse(self.intent.exists())
        self.x.availability.assert_not_called()
        result = json.loads(next(self.control.glob('entry-observation-*.json')).read_bytes())
        self.assertFalse(result['qualification_acceptance'])

    def test_pointer_and_deployment_pins_use_the_validated_bytes_not_later_reread(self):
        for path in (self.pointer_path, self.out / 'deployment.json'):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                changed = json.loads(original)
                if path == self.pointer_path:
                    changed['development_supply']['enabled'] = False
                else:
                    changed['status'] = 'ROLLED_BACK'
                mutated = []
                def racing_checked(target, pin=None):
                    raw = self.checked(target, pin)
                    if target == path and pin is None and not mutated:
                        self.put(path, changed)
                        mutated.append(True)
                    return raw
                self.x.checked = racing_checked
                try:
                    _, _, pins = A.deployed_binding(self.x)
                    ref = next(r for r in pins if r['path'] == str(path.relative_to(self.root)))
                    self.assertEqual(ref['sha256'], hashlib.sha256(original).hexdigest())
                    self.assertNotEqual(ref['sha256'], self.digest(path))
                    with self.assertRaisesRegex(ValueError, 'input_hash'):
                        self.checked(path, ref['sha256'])
                finally:
                    self.put(path, original)
                    self.x.checked = self.checked

    def test_latest_registry_revalidated_at_lock_and_after_durable_intent_before_submit(self):
        newer = dict(self.row, event_id='new-event', canonical_accepted=False)
        state = self.root / '14_ledgers/canonical_delivery_registry_state.json'
        def change_latest():
            self.put(self.ledger, (json.dumps(self.row) + '\n' + json.dumps(newer) + '\n').encode())
            self.put(state, {'deliveries': [newer]})
        first_lock = []
        @contextmanager
        def locked(path):
            if path == self.state / '.lock' and not first_lock:
                first_lock.append(True)
                change_latest()
            yield
        self.R.locked = locked
        with self.subTest(stage='outer_lock'):
            with self.assertRaisesRegex(ValueError, 'current_registry_identity|exact_latest_event'):
                self.main()
            self.assertFalse(self.intent.exists())
            self.runner.native.assert_not_called()
            self.x.availability.assert_not_called()
        self.put(self.ledger, (json.dumps(self.row) + '\n').encode())
        self.put(state, {'deliveries': [self.row]})
        def provider_then_new_event():
            change_latest()
            return {'available': True}
        self.x.availability.side_effect = provider_then_new_event
        submitted = Mock()
        def before_submit(*args, **kwargs):
            result = self.simulate_native(*args, **kwargs)
            submitted()
            return result
        self.runner.native.side_effect = before_submit
        with self.subTest(stage='submit_window'):
            self.main()
            submitted.assert_not_called()
            self.assertTrue(self.intent.exists(), 'already reserved debit must remain consumed')
            self.assertEqual(json.loads(self.intent.read_bytes())['resource_revision'], self.reference(self.revision))
            result = json.loads(next(self.control.glob('entry-observation-*.json')).read_bytes())
            self.assertEqual(result['status'], 'NATIVE_FAILURE_PRESERVED')
            self.assertFalse(result['paid_retry'])
            self.assertFalse(result['qualification_acceptance'])

    def test_observe_existing_receipt_never_creates_reservation_or_provider_call(self):
        self.put(self.intent, {'unit': 'qf-native-consumer-migration-r13-runtime-qual',
            'authorization_ref': 'manifest-sha256:' + self.x.MANIFEST_PIN,
            'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
            'resource_revision': self.reference(self.revision)})
        self.inventory[str(self.intent.relative_to(self.root))] = self.reference(self.intent)
        intent_bytes = self.intent.read_bytes()
        receipt_bytes = self.receipt_path.read_bytes()
        original_freeze = self.freeze
        def freeze_without_new_reservation(path, value):
            self.assertNotEqual(path, self.intent, 'observe must not write any launch intent')
            original_freeze(path, value)
        self.R.freeze = freeze_without_new_reservation
        def observe_native(root, report, template, request, authorization, run_id, **kwargs):
            value = {'at': 'fresh-observation', 'unit': 'qf-native-' + run_id,
                'authorization_ref': authorization, 'status': 'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'}
            self.assertFalse(self.runner.reserve_native(root, kwargs['control_dir'], self.intent, value))
            return self.receipt_path, 'existing capture only'
        self.runner.native.side_effect = observe_native
        self.main(observe=True)
        self.assertEqual(self.runner.native.call_count, 1)
        self.assertEqual(self.runner.native.call_args.args[5], 'consumer-migration-r13-runtime-qual')
        self.assertEqual(self.intent.read_bytes(), intent_bytes)
        self.assertEqual(self.receipt_path.read_bytes(), receipt_bytes)
        self.x.availability.assert_not_called()
        self.assertFalse((self.control / 'provider-availability-before-call.json').exists())

    def test_changed_snapshot_must_match_original_signed_hash(self):
        path = self.root / '15_hub_acceptance/review_snapshots' / (self.identity + '.p0.json')
        self.put(path, {'substituted': True})
        with self.assertRaises(ValueError):
            A.deployed_binding(self.x)

    def test_newer_registry_event_must_reject_old_accepted_event(self):
        newer = dict(self.row, event_id='new-event', canonical_accepted=False)
        self.put(self.ledger, (json.dumps(self.row) + '\n' + json.dumps(newer) + '\n').encode())
        self.put(self.root / '14_ledgers/canonical_delivery_registry_state.json', {'deliveries': [newer]})
        with self.assertRaises(ValueError):
            A.deployed_binding(self.x)

    def test_equal_time_signature_must_reject_ambiguous_acceptance(self):
        self.put(self.signature_path.with_name(self.identity + '.other.json'), self.signature)
        with self.assertRaises(ValueError):
            A.deployed_binding(self.x)

    def test_same_runtime_purpose_authority_limits_and_parent_revision(self):
        self.runner.native.side_effect = self.simulate_native
        self.main()
        self.assertEqual(self.runner.native.call_args.args[5], 'consumer-migration-r13-runtime-qual')
        self.assertEqual(self.runner.native.call_args.kwargs['max_turns'], 48)
        intent = json.loads(self.intent.read_bytes())
        self.assertEqual(intent['resource_revision'], self.reference(self.revision))
        self.assertEqual(intent['authorization_ref'], 'manifest-sha256:' + self.x.MANIFEST_PIN)
        received = json.loads((self.control / 'received.json').read_bytes())
        self.assertFalse(received['new_budget'])
        self.assertTrue(received['original_purpose_preserved'])
        self.assertEqual(self.x.availability.call_count, 1)
        with self.assertRaisesRegex(ValueError, 'existing_intent'):
            self.main()
        self.assertEqual(self.runner.native.call_count, 1)

    def test_global13_exhausted_prevents_intent_and_provider(self):
        self.x.validate_revision.return_value = ({}, {str(i): {} for i in range(13)})
        self.runner.native.side_effect = self.simulate_native
        self.main()
        self.assertFalse(self.intent.exists())
        self.x.availability.assert_not_called()
        observation = json.loads(next(self.control.glob('entry-observation-*.json')).read_bytes())
        self.assertEqual(observation['status'], 'NATIVE_FAILURE_PRESERVED')

    def test_missing_twelfth_debit_must_not_make_runtime_call(self):
        self.eligibility_intent.unlink()
        inventory = dict(self.inventory)
        del inventory[str(self.eligibility_intent.relative_to(self.root))]
        self.x.validate_revision.return_value = ({}, inventory)
        self.runner.native.side_effect = self.simulate_native
        try:
            self.main()
        except ValueError:
            pass
        self.assertFalse(self.intent.exists())
        self.x.availability.assert_not_called()

    def test_native_failure_preserved_without_retry_or_acceptance(self):
        old = self.event / 'completion.json'
        self.put(old, {'status': 'ORIGINAL_NATIVE_FAILURE'})
        original = old.read_bytes()
        self.runner.native.side_effect = RuntimeError('isolated timeout')
        self.main()
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(self.runner.native.call_count, 1)
        result = json.loads(next(self.control.glob('entry-observation-*.json')).read_bytes())
        self.assertFalse(result['paid_retry'])
        self.assertFalse(result['qualification_acceptance'])


if __name__ == '__main__':
    unittest.main()
