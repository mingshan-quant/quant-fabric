"""Focused offline predicates/state machines, not independent acceptance.

Synthetic governance metadata below is an explicit local hash-graph fixture.
No Root/HMAC/Registry acceptance success, native launch, or paid call is mocked.
The genuine CLI is exercised only as a negative non-Hub namespace case.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = load('_offline_r14_terminal', BASE / 'receiver-terminal-r14/retire_epoch_r14.py')
C = load('_offline_r14_consumer', HERE / 'consume_review_r14.py')
PRIOR = load('_offline_r13_terminal', BASE / 'receiver-terminal-r13/retire_epoch_r13.py')


def function(path, name):
    return next(node for node in ast.parse(path.read_bytes()).body
        if isinstance(node, ast.FunctionDef) and node.name == name)


class LocalGraph(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.now = datetime.now(timezone.utc) - timedelta(seconds=10)
        self.original = []
        for index in range(63):
            self.original.append(self.put(f'unit-history/{index:02}.json', {'unit': f'old-{index}'}))
        failed = self.put('unit-history/h64.json', {'unit': 'failed-h64'})
        self.recovery = {'failed_intent': failed,
            'retired_unspent_runtime_intent_path': str(R.STATE /
                'scoped-reviews-closure-r12/closure-r12-runtime-qual/native-attempts/acceptor/launch-intent.json')}
        for name in ('old_resource', 'old_manifest', 'failed_outcome',
                     'failed_intent_copy', 'failed_invocation', 'failed_invocation_copy'):
            self.recovery[name] = self.put(f'unit-h64/{name}.json', {'unit_fixture': name})
        failed_raw = self.put(R.R4 / 'closure-r12/native/qualification/capture/unit/stdout.raw', b'h64 raw')
        self.recovery['failed_capture'] = self.put('unit-h64/capture.json',
            {'files': {'stdout': failed_raw}})
        owner = self.put('unit-governance/owner.json', {'not_real_authority': True})
        upper = self.put('unit-governance/upper.json', {'authorization': {
            'per_native_seconds': 240, 'parallel': 1, 'automatic_paid_retries': 0}})
        prior = self.put('unit-governance/prior.json', {'limits': {'global_total': 63}})
        self.metadata = SimpleNamespace(ROOT=self.root,
            UPPER=self.root / upper['path'], UPPER_SHA=upper['sha256'],
            PRIOR_RESOURCE=self.root / prior['path'], PRIOR_SHA=prior['sha256'])
        driver = self.put(R.REVIEW_DRIVER, b'# main-owned synthetic driver fixture\n')
        self.put(R.LEGACY_DRIVER, (BASE / 'closure-r13/scoped_review_r13.py').read_bytes())
        self.old = dict(schema_version='same_mission_corrective_qualification_resource_v1',
            mission='CODEX-QUANT-ROOT-ASCENT-20260909',
            limits=dict(R.REVIEW_LIMITS, historical_debits=64, global_total=65, max_turns=24),
            created_at=(self.now - timedelta(hours=6)).isoformat(),
            expires_at=(self.now - timedelta(hours=2)).isoformat(), owner_source=owner,
            upper_config=upper, prior_prepared_resource=prior,
            driver={'path': str(R.LEGACY_DRIVER), 'sha256': R.LEGACY_DRIVER_SHA},
            purposes={'qualification': dict(run_id='closure-r13-corrective-qualification',
                target_path=str(R.OLD_REVIEW / 'qualification-r2/manifest.json'),
                request_path=str(R.OLD_REVIEW / 'qualification-request.txt'))},
            historical_intents=sorted([*self.original, failed], key=lambda item: item['path']),
            recovery_contract=self.recovery, automatic_retry=False, economic_allocation=False,
            refund=False, refill=False, historical_charges_retained=True,
            native_sandbox_unchanged=True, old_runtime_authorization_retired=True, no_runtime_purpose=True)
        old_resource = self.put(R.OLD_REVIEW_RESOURCE, self.old)
        pin = patch.object(R, 'OLD_REVIEW_RESOURCE_SHA', old_resource['sha256'])
        pin.start()
        self.addCleanup(pin.stop)
        frozen_file = self.put(R.OLD_REVIEW / 'unit-original.txt', b'whole historical frozen file')
        old_manifest = self.put(R.OLD_REVIEW / 'qualification-r2/manifest.json', dict(
            scoped_review_resource=self.old, scoped_review_resource_reference=old_resource,
            recovery_contract=self.recovery, files=[dict(**frozen_file,
                bytes=len(b'whole historical frozen file'))]))
        old_debit = dict(at=(self.now - timedelta(hours=5)).isoformat(),
            authorization_ref='manifest-sha256:' + old_manifest['sha256'],
            resource_revision=old_resource, unit='qf-native-closure-r13-corrective-qualification',
            status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        old_intent = self.put(R.OLD_REVIEW_INTENT, old_debit)
        pin = patch.object(R, 'OLD_REVIEW_INTENT_SHA', old_intent['sha256'])
        pin.start()
        self.addCleanup(pin.stop)
        files = {}
        for name in ('receipt', 'manifest', 'execution', 'summary', 'result', 'stdout', 'stderr'):
            filename = name + ('.raw' if name in ('stdout', 'stderr') else '.json')
            files[name] = self.put(R.OLD_REVIEW / 'native/qualification/capture/unit' / filename,
                b'raw old65' if filename.endswith('.raw') else {'unit_capture': name})
        self.old_capture = dict(native_success=True, execution=dict(reason='exited',
            native_exit_code=0, raw_complete=True, error=None, wrapper_signal=None),
            binding=dict(task_id=self.old['mission'], run_id='closure-r13-corrective-qualification',
                authorization_ref=old_debit['authorization_ref']), files=files)
        old_capture_ref = self.put(R.OLD_REVIEW / 'native/qualification/capture-proof.json', self.old_capture)
        self.old_outcome = dict(status='NATIVE_SUCCESS_NOT_ACCEPTANCE',
            independent_text='unsigned historical review', receipt=files['receipt'],
            signature_checked=False, automatic_retry=False, registration=False)
        old_outcome_ref = self.put(R.OLD_REVIEW / 'native/qualification/outcome.json', self.old_outcome)
        for path in (R.OLD_REVIEW / 'native/qualification/invocation.json',
                     R.OLD_REVIEW_INTENT.parent / 'invocation.json'):
            self.put(path, {'unit_invocation': True})
        self.put(R.OLD_REVIEW / 'native/qualification/request.txt', b'original old request')
        self.historical = dict(manifest=old_manifest, resource=old_resource, intent=old_intent,
            capture=old_capture_ref, outcome=old_outcome_ref)
        new_owner = self.put(R.REVIEW / 'OWNER_RECEIVED.txt',
            '\u4e0d\u590d\u6d3b\u5df2\u801765\u6b21\u65e7\u7968'.encode('utf-8'))
        sop = self.put(R.REVIEW / 'OPERATING_PROFILE_SOP-2.16.md', b'unit current SOP fixture')
        pin = patch.object(R, 'SOP_SHA', sop['sha256'])
        pin.start()
        self.addCleanup(pin.stop)
        self.revision = dict(schema_version='same_mission_phase_legal_review_resource_v1',
            mission=self.old['mission'], limits=R.REVIEW_LIMITS.copy(),
            created_at=self.now.isoformat(), expires_at=(self.now + timedelta(hours=4)).isoformat(),
            driver=driver, purposes={'qualification': R.review_purpose()},
            historical_intents=sorted([*self.old['historical_intents'], old_intent],
                key=lambda item: item['path']), historical_qualification=self.historical,
            recovery_contract=self.recovery, owner_source=new_owner, sop_source=sop,
            prior_prepared_resource=old_resource, automatic_retry=False, economic_allocation=False,
            refund=False, refill=False, historical_charges_retained=True,
            native_sandbox_unchanged=True, old_runtime_authorization_retired=True, no_runtime_purpose=True)
        v1_driver = self.put(R.REVIEW / 'scoped_review_r14.py', b'# preserved v1 driver fixture\n')
        v1 = self.put(R.PREPARED_V1, dict(self.revision, driver=v1_driver))
        pin = patch.object(R, 'PREPARED_V1_SHA', v1['sha256'])
        pin.start()
        self.addCleanup(pin.stop)
        self.revision['superseded_unspent_resource'] = v1
        self.resource = self.put(R.REVIEW_RESOURCE, self.revision)
        target = self.put(R.REVIEW / 'qualification/manifest.json', {'not_real_acceptance': True})
        self.debit = dict(at=(self.now + timedelta(seconds=1)).isoformat(),
            authorization_ref='manifest-sha256:' + target['sha256'], resource_revision=self.resource,
            unit='qf-native-' + R.RUN_ID, status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        self.put(R.NEW_INTENT, self.debit)
        self.plan = dict(qualified_native_intent={'path': str(R.NEW_INTENT), 'unit': self.debit['unit']},
            failed_h64=failed, retired_old_runtime_intent_path=self.recovery['retired_unspent_runtime_intent_path'],
            recovery_contract=self.recovery, historical_qualification=self.historical,
            qualified_resource_revision=self.resource, qualification={'manifest': target})
        self.proof = {'retained_native_intents': self.original}
        self.inventory = {item['path']: R.decode(R.read(self.root / item['path']))
            for item in self.revision['historical_intents']}
        self.inventory[str(R.NEW_INTENT)] = self.debit.copy()

    def put(self, path, value):
        path = Path(path)
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(value if isinstance(value, bytes) else R.encode(value))
        return R.ref(self.root, path)

    def snapshot(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
            for path in self.root.rglob('*') if path.is_file()}

    def check(self):
        # Metadata/hash-graph boundary only; no real authority reader is replaced.
        with patch.object(R, 'legacy_driver', return_value=self.metadata):
            R.exact_native_inventory(self.root, self.inventory, self.proof, self.plan)

    def refresh_resource(self):
        self.resource = self.put(R.REVIEW_RESOURCE, self.revision)
        self.plan['qualified_resource_revision'] = self.resource
        self.debit['resource_revision'] = self.resource
        self.put(R.NEW_INTENT, self.debit)
        self.inventory[str(R.NEW_INTENT)] = self.debit.copy()

    def assert_reject_no_write(self, call=None):
        before = self.snapshot()
        with self.assertRaises((ValueError, KeyError, TypeError)):
            (call or self.check)()
        self.assertEqual(self.snapshot(), before)

    def test_exact_66_and_all_history_graph_references_retained(self):
        before = self.snapshot()
        self.check()
        refs = R.historical_references(self.root, self.revision)
        paths = {item['path'] for item in refs}
        self.assertTrue({item['path'] for item in self.revision['historical_intents']} <= paths)
        self.assertTrue({item['path'] for item in self.old_capture['files'].values()} <= paths)
        self.assertIn(str(R.OLD_REVIEW_INTENT.parent / 'invocation.json'), paths)
        self.assertIn(self.recovery['failed_capture']['path'], paths)
        self.assertEqual(self.snapshot(), before)

    def test_no_missing_h64_h65_original_or_extra_h67(self):
        for path in (self.original[0]['path'], self.plan['failed_h64']['path'],
                     self.historical['intent']['path']):
            saved = self.inventory.pop(path)
            self.assert_reject_no_write()
            self.inventory[path] = saved
        self.inventory['unit-h67/launch-intent.json'] = {}
        self.assert_reject_no_write()

    def test_no_refund_retry_reset_or_wrong_caps(self):
        for changes in ({'historical_debits': 64}, {'global_total': 65},
                        {'additional_calls': 2}, {'paid_retries': 1}, {'max_turns': 24},
                        {'parallel': 2}, {'run_seconds': 241}, {'timeout': 271},
                        {'parallel': True}):
            saved = self.revision['limits'].copy()
            self.revision['limits'].update(changes)
            self.refresh_resource()
            self.assert_reject_no_write()
            self.revision['limits'] = saved
        for key in ('refund', 'refill', 'automatic_retry', 'economic_allocation'):
            self.revision[key] = True
            self.refresh_resource()
            self.assert_reject_no_write()
            self.revision[key] = False

    def test_history_hash_drift_including_whole_frozen_files(self):
        for relative in (self.original[0]['path'], self.historical['intent']['path'],
                         self.historical['resource']['path'], self.recovery['failed_invocation']['path'],
                         str(R.OLD_REVIEW / 'unit-original.txt'),
                         self.old_capture['files']['stdout']['path'],
                         str(R.OLD_REVIEW_INTENT.parent / 'invocation.json')):
            path = self.root / relative
            old = path.read_bytes()
            path.write_bytes(b'tampered historical bytes')
            self.assert_reject_no_write()
            path.write_bytes(old)

    def test_old65_signature_or_incomplete_capture_is_never_recast_as_acceptance(self):
        path = R.OLD_REVIEW / 'qualification-r2/accepted/actor-receipt.json'
        self.put(path, {'fake_signature': True})
        self.assert_reject_no_write()
        (self.root / path).unlink()
        self.old_capture['execution']['raw_complete'] = False
        self.historical['capture'] = self.put(R.OLD_REVIEW /
            'native/qualification/capture-proof.json', self.old_capture)
        self.refresh_resource()
        self.assert_reject_no_write()

    def test_fresh_four_hours_never_extends_old65(self):
        old_bytes = (self.root / R.OLD_REVIEW_RESOURCE).read_bytes()
        for delta in (timedelta(hours=4, seconds=1), timedelta(hours=3)):
            self.revision['expires_at'] = (self.now + delta).isoformat()
            self.refresh_resource()
            self.assert_reject_no_write()
        self.revision['expires_at'] = (self.now + timedelta(hours=4)).isoformat()
        self.refresh_resource()
        self.check()
        self.assertEqual((self.root / R.OLD_REVIEW_RESOURCE).read_bytes(), old_bytes)

    def test_launch_must_be_new_exact_run_target_resource_and_window(self):
        for key, value in (('unit', 'qf-native-closure-r13-corrective-qualification'),
                           ('authorization_ref', 'manifest-sha256:old'),
                           ('resource_revision', self.historical['resource']),
                           ('at', (self.now - timedelta(seconds=1)).isoformat()),
                           ('at', (self.now + timedelta(hours=4)).isoformat()),
                           ('at', self.now.replace(tzinfo=None).isoformat())):
            saved = self.debit[key]
            self.debit[key] = value
            self.put(R.NEW_INTENT, self.debit)
            self.inventory[str(R.NEW_INTENT)] = self.debit.copy()
            self.assert_reject_no_write()
            self.debit[key] = saved

    def test_retired_old_runtime_and_wrong_legacy_code_reject(self):
        self.put(self.plan['retired_old_runtime_intent_path'], {'unit': 'revived old runtime'})
        self.assert_reject_no_write()
        (self.root / self.plan['retired_old_runtime_intent_path']).unlink()
        # Real immutable legacy source pin is checked, not the synthetic metadata.
        self.put(R.LEGACY_DRIVER, b'print("not retained driver")')
        self.assert_reject_no_write(lambda: R.legacy_driver(self.root))

    def test_v2_preserves_exact_v1_without_new_window_or_charge(self):
        before = (self.root / R.PREPARED_V1).read_bytes()
        for key, value in (('created_at', (self.now - timedelta(seconds=1)).isoformat()),
                           ('purposes', {'runtime': R.review_purpose()}),
                           ('historical_intents', self.revision['historical_intents'][:-1]),
                           ('prior_prepared_resource', self.old['prior_prepared_resource'])):
            saved = self.revision[key]
            self.revision[key] = value
            self.refresh_resource()
            self.assert_reject_no_write()
            self.revision[key] = saved
        self.refresh_resource()
        self.check()
        self.assertEqual((self.root / R.PREPARED_V1).read_bytes(), before)
        self.put(R.PREPARED_V1, {'reset': True})
        self.assert_reject_no_write()

    def test_new_owner_and_sop_bind_new_delegation_not_expired_old_owner(self):
        self.assertNotEqual(self.revision['owner_source'], self.old['owner_source'])
        self.assertNotIn('upper_config', self.revision)
        self.assertEqual(self.revision['prior_prepared_resource'], self.historical['resource'])
        self.check()
        self.put(self.revision['owner_source']['path'], b'old ticket reset permitted')
        self.assert_reject_no_write()

    def test_old65_expiry_is_not_reset_and_unspent_v1_driver_is_preserved(self):
        self.assertLess(datetime.fromisoformat(self.old['expires_at']), self.now)
        self.assertEqual(R.REVIEW_DRIVER.name, 'scoped_review_r14_v2.py')
        self.put(R.REVIEW_DRIVER, b'# changed new driver bytes')
        self.assert_reject_no_write()

    def test_rewriting_preserved_v1_driver_fails_closed(self):
        self.put(R.REVIEW / 'scoped_review_r14.py', b'# silently replaced old v1 source')
        self.assert_reject_no_write()

    def test_C2_foreign_completion_on_replay_has_no_partial_registration_append(self):
        before_config = R.encode({'enabled': True})
        after_config = R.encode({'enabled': False})
        self.put(R.ACTIVE, before_config)
        plan = {'original_H63_signature': {}, 'event_id': R.EVENT}
        with self.assertRaisesRegex(RuntimeError, 'intent'):
            R.phase_write(self.root, plan, before_config, after_config,
                b'own registration', b'own completion', failure_after='intent')
        self.put(R.CONTROL / 'completion.json', b'foreign completion')
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'append_conflict:completion.json'):
            R.phase_write(self.root, plan, before_config, after_config,
                b'own registration', b'own completion')
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / R.CONTROL / 'registration-result.json').exists())



def load_tests(loader, suite, pattern):
    selected = loader.loadTestsFromTestCase(LocalGraph)
    old = load('_offline_retained_lifecycle', BASE / 'receiver-terminal-r12/test_retire_epoch_r12.py')
    old.r = R
    old.SOURCE = Path(R.__file__)
    # Pure local failure-injection lifecycle tests only; no authority fixture tests.
    names = ('test_exact_success_and_idempotent_replay',
        'test_restart_after_every_append_and_after_config',
        'test_conflicting_intent_fails_without_config_change',
        'test_unowned_receipt_fails_without_overwrite',
        'test_concurrent_config_change_cas_fails_closed',
        'test_same_path_different_registration_fails_closed',
        'test_foreign_retirement_receipt_after_intent_has_no_later_writes',
        'test_foreign_rollback_receipt_does_not_reenable',
        'test_rollback_only_owned_current_config_preserves_history',
        'test_rollback_rejects_later_writer',
        'test_rollback_cannot_run_without_owned_receipt',
        'test_recovery_floor_before_any_intent')
    selected.addTests(old.Lifecycle(name) for name in names)
    return selected


if __name__ == '__main__':
    unittest.main(verbosity=2)
