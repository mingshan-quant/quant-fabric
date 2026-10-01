"""Isolated failure-injection tests. Never imports production state or signer."""
import ast
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name('retire_epoch_r12.py')
spec = importlib.util.spec_from_file_location('retire_epoch_r12', SOURCE)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.active = self.root / r.ACTIVE
        self.active.parent.mkdir(parents=True)
        self.before = r.encode({'enabled': True, 'max_events': 4,
                                'receiving_epoch': {'epoch_id': 'successor11-terminal-r7-20261001'}})
        self.after = r.encode(dict(r.decode(self.before), enabled=False))
        self.active.write_bytes(self.before)
        self.live = self.root / r.LIVE
        self.live.parent.mkdir(parents=True, exist_ok=True)
        self.live.write_bytes(b'{"development_supply":"successor12"}\n')
        self.plan = {'qualification': {'signature': {'path': 'signed', 'sha256': 'abc'}},
                     'event_id': r.EVENT, 'config_before_sha256': r.digest(self.before),
                     'config_after_sha256': r.digest(self.after),
                     'registration_result_sha256': '', 'completion_sha256': '',
                     'original_H63_signature': {'path': 'h63', 'sha256': 'def'}}
        self.registration = r.encode({'status': 'REGISTERED_READ_BACK_NOT_ACCEPTANCE'})
        self.completion = r.encode({'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER',
                                    'event_id': r.EVENT, 'registration': 'originalF'})
        self.plan['registration_result_sha256'] = r.digest(self.registration)
        self.plan['completion_sha256'] = r.digest(self.completion)

    def run_phase(self, failure_after=None):
        return r.phase_write(self.root, self.plan, self.before, self.after,
                             self.registration, self.completion,
                             failure_after=failure_after)

    def assert_retired(self):
        self.assertEqual(self.active.read_bytes(), self.after)
        self.assertEqual((self.root / r.CONTROL / 'registration-result.json').read_bytes(),
                         self.registration)
        self.assertEqual((self.root / r.CONTROL / 'completion.json').read_bytes(),
                         self.completion)
        self.assertEqual(r.decode((self.root / r.OWNED / 'retirement-receipt.json').read_bytes())
                         ['status'], 'EXACT_ONE_EVENT_RETIRED_NO_NEW_AUTHORITY')

    def test_exact_success_and_idempotent_replay(self):
        first = self.run_phase()
        self.assert_retired()
        second = self.run_phase()
        self.assertEqual(first, second)
        self.assertEqual(len(list((self.root / r.OWNED).glob('retirement-receipt*'))), 1)

    def test_restart_after_every_append_and_after_config(self):
        for stage in ('intent', 'registration', 'completion', 'config'):
            with self.subTest(stage=stage):
                self.setUp()
                with self.assertRaisesRegex(RuntimeError, stage):
                    self.run_phase(stage)
                self.assertTrue((self.root / r.OWNED / 'retirement-intent.json').exists())
                self.run_phase()
                self.assert_retired()

    def test_conflicting_intent_fails_without_config_change(self):
        path = self.root / r.OWNED / 'retirement-intent.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{"not":"our intent"}\n')
        with self.assertRaisesRegex(ValueError, 'intent_conflict'):
            self.run_phase()
        self.assertEqual(self.active.read_bytes(), self.before)

    def test_unowned_receipt_fails_without_overwrite(self):
        path = self.root / r.CONTROL / 'completion.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'other completion')
        with self.assertRaisesRegex(ValueError, 'unowned_partial'):
            self.run_phase()
        self.assertEqual(path.read_bytes(), b'other completion')
        self.assertEqual(self.active.read_bytes(), self.before)

    def test_concurrent_config_change_cas_fails_closed(self):
        self.active.write_bytes(r.encode({'enabled': True, 'unrelated_writer': 1}))
        with self.assertRaisesRegex(ValueError, 'active_conflict'):
            self.run_phase()

    def test_same_path_different_registration_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, 'registration'):
            self.run_phase('registration')
        path = self.root / r.CONTROL / 'registration-result.json'
        path.write_bytes(b'conflicting result')
        with self.assertRaisesRegex(ValueError, 'append_conflict'):
            self.run_phase()
        self.assertEqual(self.active.read_bytes(), self.before)

    def test_foreign_retirement_receipt_after_intent_has_no_later_writes(self):
        with self.assertRaisesRegex(RuntimeError, 'intent'):
            self.run_phase('intent')
        receipt = self.root / r.OWNED / 'retirement-receipt.json'
        receipt.write_bytes(b'foreign retirement receipt')
        with self.assertRaisesRegex(ValueError, 'retirement_receipt_conflict'):
            self.run_phase()
        self.assertEqual(self.active.read_bytes(), self.before)
        self.assertFalse((self.root / r.CONTROL / 'completion.json').exists())
        self.assertFalse((self.root / r.CONTROL / 'registration-result.json').exists())
        self.assertEqual(receipt.read_bytes(), b'foreign retirement receipt')

    def test_foreign_rollback_receipt_does_not_reenable(self):
        self.run_phase()
        receipt = self.root / r.OWNED / 'rollback-receipt.json'
        receipt.write_bytes(b'foreign rollback receipt')
        with patch.object(r, 'AFTER_REGISTRY', r.digest(self.live.read_bytes())):
            with self.assertRaisesRegex(ValueError, 'rollback_receipt_conflict'):
                r.restore_config_only(self.root, self.plan, self.before, self.after)
        self.assertEqual(self.active.read_bytes(), self.after)
        self.assertEqual(receipt.read_bytes(), b'foreign rollback receipt')

    def test_rollback_only_owned_current_config_preserves_history(self):
        self.run_phase()
        original_completion = (self.root / r.CONTROL / 'completion.json').read_bytes()
        original_intent = (self.root / r.OWNED / 'retirement-intent.json').read_bytes()
        with patch.object(r, 'AFTER_REGISTRY', r.digest(self.live.read_bytes())):
            result = r.restore_config_only(self.root, self.plan, self.before, self.after)
            replay = r.restore_config_only(self.root, self.plan, self.before, self.after)
        self.assertEqual(result['status'], 'OWNED_ACTIVE_CONFIG_RESTORED')
        self.assertEqual(replay, result)
        self.assertEqual(self.active.read_bytes(), self.before)
        self.assertEqual((self.root / r.CONTROL / 'completion.json').read_bytes(), original_completion)
        self.assertEqual((self.root / r.OWNED / 'retirement-intent.json').read_bytes(), original_intent)
        with self.assertRaisesRegex(ValueError, 'rolled_back_epoch_not_rearmed'):
            self.run_phase()

    def test_rollback_rejects_later_writer(self):
        self.run_phase()
        self.active.write_bytes(r.encode({'enabled': False, 'new_owner': 1}))
        with patch.object(r, 'AFTER_REGISTRY', r.digest(self.live.read_bytes())):
            with self.assertRaisesRegex(ValueError, 'config_CAS_conflict'):
                r.restore_config_only(self.root, self.plan, self.before, self.after)

    def test_rollback_cannot_run_without_owned_receipt(self):
        self.active.write_bytes(self.after)
        with patch.object(r, 'AFTER_REGISTRY', r.digest(self.live.read_bytes())):
            with self.assertRaisesRegex(ValueError, 'physical_file'):
                r.restore_config_only(self.root, self.plan, self.before, self.after)

    def test_actual_r11_is_not_sufficient_qualification(self):
        source = SOURCE.parent.parent / 'registration-recovery-r10' / 'r11-lockless-inspection.actual.json'
        actual = json.loads(source.read_text())
        self.assertFalse(actual['acceptance'])
        self.assertFalse(actual['canonical_write'])
        self.assertFalse(actual['proof']['runtime_receiver_qualified'])
        self.assertEqual(len(actual['proof']['immutable_proof']), 54)
        self.assertEqual(len(actual['proof']['retained_native_intents']), 63)
        self.assertEqual(actual['proof']['registry_transition']['after_sha256'], r.AFTER_REGISTRY)

    def test_actual_five_fence_baseline_shape(self):
        source = SOURCE.parent.parent / 'closure-r12' / 'original-63-custody.fenced.actual.json'
        body = source.read_bytes()
        self.assertEqual(r.digest(body), r.BASELINE_SHA)
        fake = SimpleNamespace(raw=lambda root, path, sha: body)
        proof = r.fenced_baseline(self.root, fake)
        self.assertEqual(len(proof['immutable_proof']), 54)
        self.assertEqual(len(proof['retained_native_intents']), 63)

    def test_actual_driver_resource_and_unit_integration_countercase(self):
        driver_source = SOURCE.parent.parent / 'closure-r12' / 'scoped_review_r12.py'
        spec = importlib.util.spec_from_file_location('_r12_actual_driver_contract', driver_source)
        driver = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(driver)
        self.assertEqual(driver.RESOURCE.relative_to(r.ROOT), r.REVIEW_RESOURCE)
        self.assertEqual(driver.LIMITS, r.REVIEW_LIMITS)
        self.assertEqual(len(driver.LIMITS), 8)
        self.assertEqual(driver.PHASES, ('qualification', 'runtime'))
        with patch.object(driver, 'HERE', r.ROOT / r.REVIEW):
            for phase in driver.PHASES:
                purpose = driver.purpose(phase)
                self.assertEqual(purpose['run_id'], 'closure-r12-' + phase + '-qual')
                self.assertEqual(purpose['target_path'], str(r.REVIEW / phase / 'manifest.json'))
                self.assertEqual(purpose['request_path'], str(r.REVIEW / (phase + '-request.txt')))
                self.assertEqual(driver.intent(phase).relative_to(r.ROOT),
                    r.STATE / 'scoped-reviews-closure-r12' /
                    ('closure-r12-' + phase + '-qual') /
                    'native-attempts/acceptor/launch-intent.json')
        runner = SOURCE.parent.parent.parent / 'runner-fresh-process-r36' / 'research_settlement_runner_r36.py'
        parsed = ast.parse(runner.read_text())
        function = next(n for n in parsed.body if isinstance(n, ast.FunctionDef)
                        and n.name == 'inline_arguments')
        assignment = next(n for n in function.body if isinstance(n, ast.Assign)
                          and any(isinstance(t, ast.Name) and t.id == 'unit' for t in n.targets))
        self.assertIsInstance(assignment.value, ast.BinOp)
        self.assertEqual(assignment.value.left.value, 'qf-native-')
        self.assertEqual(assignment.value.right.id, 'run_id')

    def test_original_relay_disabled_branch_precedes_stale_guard(self):
        relay_source = SOURCE.parent.parent / 'future-receiver-r7' / 'candidate' / 'research_settlement_relay_r37.py'
        spec = importlib.util.spec_from_file_location('_r12_original_relay_test', relay_source)
        relay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(relay)
        self.active.write_bytes(self.after)
        with patch.object(relay, 'epoch_authority', side_effect=AssertionError('stale guard called')):
            self.assertEqual(relay.reconcile(self.root), {'status': 'DISABLED', 'launched': False})

    def test_recovery_floor_before_any_intent(self):
        with patch.object(r.os, 'statvfs', return_value=SimpleNamespace(f_bavail=1, f_frsize=1)):
            with self.assertRaisesRegex(ValueError, 'recovery_capacity_floor'):
                self.run_phase()
        self.assertFalse((self.root / r.OWNED / 'retirement-intent.json').exists())

    def test_scoped_acceptance_is_required_not_r11_observation(self):
        candidate = r.OWNED / 'retire_epoch_r12.py'
        candidate_path = self.root / candidate
        candidate_path.parent.mkdir(parents=True)
        candidate_path.write_bytes(b'candidate\n')
        manifest = r.REVIEW / 'qualification/manifest.json'
        signature = Path('15_hub_acceptance/independent.json')
        sig_path = self.root / signature
        sig_path.parent.mkdir(parents=True)
        sig_path.write_bytes(r.encode({'decision': 'ACCEPTED_WITH_NOTES'}))
        fake = SimpleNamespace(FREEZE=Path('04_reports/frozen-r7'),
            REPORT=Path('04_reports/frozen-r7/reports/event'),
            ENGINEERING_PIN='eng', CHILD_PIN='child')
        review = {'path': str(r.REVIEW_RESOURCE),
                  'sha256': 'revision65'}
        purposes = {phase: dict(run_id='closure-r12-' + phase + '-qual',
            target_path=str(r.REVIEW / phase / 'manifest.json'),
            request_path=str(r.REVIEW / (phase + '-request.txt')))
            for phase in ('qualification', 'runtime')}
        resource_body = dict(schema_version='same_mission_delta_review_resource_v2',
            mission='CODEX-QUANT-ROOT-ASCENT-20260909', limits=r.REVIEW_LIMITS,
            purposes=purposes, runtime={'path': str(r.REVIEW_DRIVER), 'sha256': 'driver'},
            economic_allocation=False, native_sandbox_unchanged=True,
            historical_charges_retained=True, automatic_retry=False, refund=False, refill=False,
            historical_intents=[{'path': str(n), 'sha256': str(n)} for n in range(63)])
        fake.checked = lambda root, reference: r.encode(resource_body)
        qualified = {'path': str(r.STATE / 'scoped-reviews-closure-r12/closure-r12-qualification-qual/native-attempts/acceptor/launch-intent.json'),
                     'unit': 'qf-native-closure-r12-qualification-qual'}
        runtime = {'path': str(r.STATE / 'scoped-reviews-closure-r12/closure-r12-runtime-qual/native-attempts/acceptor/launch-intent.json'),
                   'unit': 'qf-native-closure-r12-runtime-qual'}
        scope = dict(schema_version=r.SCHEMA, event_id=r.EVENT,
            candidate=r.ref(self.root, candidate),
            original_engineering_manifest={'path': str(fake.FREEZE / 'manifest.json'), 'sha256': 'eng'},
            original_child_manifest={'path': str(fake.REPORT / 'qualification/manifest.json'), 'sha256': 'child'},
            original_registration={
                'path': str(fake.REPORT / 'qualification/registration/registered-receipt.json'),
                'sha256': '729e38edaa8c7bbf4b4b55280200a32b40c0f27f2b0e819bd4a5eddef8cf82f7'},
            expected_registry_sha256=r.AFTER_REGISTRY,
            fenced_original_proof={'path': str(r.BASELINE), 'sha256': r.BASELINE_SHA},
            qualified_resource_revision=review,
            qualified_native_intent=qualified, optional_runtime_intent=runtime,
            expected_config_sha256='before', native_intents=63, max_events=4,
            action='RETIRE_EXHAUSTED_EXACT_EPOCH', paid_calls=0, database_restore=False)
        manifest_path = self.root / manifest
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        qualification_body = dict(receiver_terminal_r12=scope,
            scope='EXACT_POST_REGISTRATION_TERMINAL_ONLY',
            applicability='THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED',
            candidate_sources={'receiver_terminal_r12': r.ref(self.root, candidate)})
        manifest_path.write_bytes(r.encode(qualification_body))
        fake.original_authority = lambda root: (
            SimpleNamespace(_accepted=lambda *args: ({'path': str(signature), 'sha256': 's'}, b'event')),
            (object(), object(), object(), object(), object(), object()), None, None)
        with patch.object(r, 'load_helper', return_value=fake):
            _, result, _ = r.exact_scope(self.root, manifest, signature, 'accepted-id', candidate)
            self.assertEqual(result, scope)
            old_five = dict(resource_body,
                limits={key: resource_body['limits'][key] for key in (
                    'historical_debits', 'additional_calls', 'global_total',
                    'parallel', 'paid_retries')})
            fake.checked = lambda root, reference: r.encode(old_five)
            with self.assertRaisesRegex(ValueError, 'qualified_bounded_resource65'):
                r.exact_scope(self.root, manifest, signature, 'accepted-id', candidate)
            fake.checked = lambda root, reference: r.encode(resource_body)
            scope['qualified_resource_revision'] = dict(scope['qualified_resource_revision'],
                path=str(r.STATE / 'resource-revisions/r12-qualified/revision.json'))
            manifest_path.write_bytes(r.encode(qualification_body))
            with self.assertRaisesRegex(ValueError, 'qualified_bounded_resource65'):
                r.exact_scope(self.root, manifest, signature, 'accepted-id', candidate)
            scope['qualified_resource_revision'] = review
            scope['native_intents'] = 62
            manifest_path.write_bytes(r.encode(qualification_body))
            with self.assertRaisesRegex(ValueError, 'qualification_exact_one_event'):
                r.exact_scope(self.root, manifest, signature, 'accepted-id', candidate)
            sig_path.write_bytes(r.encode({'decision': 'REJECTED'}))
            with self.assertRaisesRegex(ValueError, 'independent_acceptance_required'):
                r.exact_scope(self.root, manifest, signature, 'accepted-id', candidate)

    def test_exact_native_63_plus_qualified_64_and_scoped_runtime_65(self):
        originals = [{'path': 'old/' + str(n), 'sha256': str(n)} for n in range(63)]
        proof = {'retained_native_intents': originals}
        review_path = self.root / r.REVIEW_RESOURCE
        review_path.parent.mkdir(parents=True)
        qualified_target = self.root / r.REVIEW / 'qualification/manifest.json'
        qualified_target.parent.mkdir(parents=True)
        runtime_target = self.root / r.REVIEW / 'runtime/manifest.json'
        runtime_target.parent.mkdir(parents=True)
        purposes = {phase: dict(run_id='closure-r12-' + phase + '-qual',
            target_path=str(r.REVIEW / phase / 'manifest.json'),
            request_path=str(r.REVIEW / (phase + '-request.txt')))
            for phase in ('qualification', 'runtime')}
        resource_body = dict(limits=r.REVIEW_LIMITS, purposes=purposes,
            runtime={'path': str(r.REVIEW_DRIVER), 'sha256': 'driver'})
        review_path.write_bytes(r.encode(resource_body))
        review = r.ref(self.root, r.REVIEW_RESOURCE)
        common = dict(scope='EXACT_POST_REGISTRATION_TERMINAL_ONLY',
            applicability='THIS_TARGET_AUTHORIZES_ONLY_EXACT_SPENT_RECEIVER_CLOSEOUT; TRANSPORT_IS_NOT_RELEASED',
            receiver_terminal_r12={'event_id': r.EVENT},
            consumer_migration_scope={'unchanged': True},
            consumer_owner_scope={'unchanged': True},
            candidate_sources={'receiver_terminal_r12': {'path': 'owned/candidate', 'sha256': 'pin'}},
            scoped_review_resource=resource_body, scoped_review_resource_reference=review)
        qualified_target.write_bytes(r.encode(common))
        qualified_ref = r.ref(self.root, r.REVIEW / 'qualification/manifest.json')
        runtime_body = dict(common, qualification_manifest=qualified_ref)
        runtime_target.write_bytes(r.encode(runtime_body))
        plan = {'qualification': {'manifest': {'path': '04_reports/qual.json', 'sha256': 'signed'}},
                'qualified_resource_revision': review,
                'qualified_native_intent': {'path': str(r.STATE / 'scoped-reviews-closure-r12/closure-r12-qualification-qual/native-attempts/acceptor/launch-intent.json'),
                                            'unit': 'qf-native-closure-r12-qualification-qual'},
                'optional_runtime_intent': {'path': str(r.STATE / 'scoped-reviews-closure-r12/closure-r12-runtime-qual/native-attempts/acceptor/launch-intent.json'),
                                            'unit': 'qf-native-closure-r12-runtime-qual'}}
        plan['qualification']['manifest'] = r.ref(self.root, r.REVIEW / 'qualification/manifest.json')
        inventory = {item['path']: {} for item in originals}
        def materialize(specification):
            path = self.root / specification['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.encode(dict(at='2026-10-01T15:00:00+00:00',
                authorization_ref='manifest-sha256:' + r.ref(self.root,
                    r.REVIEW / ('qualification' if specification is plan['qualified_native_intent']
                                else 'runtime') / 'manifest.json')['sha256'],
                resource_revision=review,
                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', unit=specification['unit'])))
            inventory[specification['path']] = {}
        materialize(plan['qualified_native_intent'])
        r.exact_native_inventory(self.root, inventory, proof, plan)
        materialize(plan['optional_runtime_intent'])
        with self.assertRaisesRegex(ValueError, 'new_or_missing_native_intent'):
            r.exact_native_inventory(self.root, inventory, proof, plan)
        with patch.object(r, 'load_review_driver', return_value=SimpleNamespace(validate=lambda *a, **k: None)):
            r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)
            runtime_body['qualification_manifest'] = {'path': qualified_ref['path'], 'sha256': 'other'}
            runtime_target.write_bytes(r.encode(runtime_body))
            runtime_intent = self.root / plan['optional_runtime_intent']['path']
            intent_body = r.decode(runtime_intent.read_bytes())
            intent_body['authorization_ref'] = 'manifest-sha256:' + r.ref(
                self.root, r.REVIEW / 'runtime/manifest.json')['sha256']
            runtime_intent.write_bytes(r.encode(intent_body))
            with self.assertRaisesRegex(ValueError, 'runtime_same_qualified_receiver_scope'):
                r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)
            runtime_body['qualification_manifest'] = qualified_ref
            runtime_body['consumer_owner_scope'] = {'changed': True}
            runtime_target.write_bytes(r.encode(runtime_body))
            with self.assertRaisesRegex(ValueError, 'runtime_same_qualified_receiver_scope'):
                r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)
            runtime_body['consumer_owner_scope'] = common['consumer_owner_scope']
            runtime_target.write_bytes(r.encode(runtime_body))
            intent_body['authorization_ref'] = 'manifest-sha256:' + r.ref(
                self.root, r.REVIEW / 'runtime/manifest.json')['sha256']
            runtime_intent.write_bytes(r.encode(intent_body))
            r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)
        inventory['foreign/intent'] = {}
        with self.assertRaisesRegex(ValueError, 'new_or_missing_native_intent'):
            r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)
        del inventory['foreign/intent']
        path = self.root / plan['qualified_native_intent']['path']
        value = r.decode(path.read_bytes())
        value['authorization_ref'] = 'manifest-sha256:other'
        path.write_bytes(r.encode(value))
        with self.assertRaisesRegex(ValueError, 'qualified_native_intent_identity'):
            r.exact_native_inventory(self.root, inventory, proof, plan, permit_runtime=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
