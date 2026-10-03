"""NEW retirement candidate tests only; every write is in TemporaryDirectory.

The original acceptance/Registry parser, mutation/CAS/rollback and locks are
real pinned code. Root cryptographic signature verification and historical
R14 qualification/proof/inventory material boundaries are explicit mocks.
Synthetic signature-shaped JSON is never genuine acceptance or a grant.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import functools
import hashlib
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PREWRITE = HERE.parent / 'loader-integration-r1'


def module(path):
    body = path.read_bytes()
    value = types.ModuleType('_offline_' + path.stem)
    value.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


class Fixture:
    """Synthetic authority/material context around the REAL filesystem kernel."""
    def __init__(self, root):
        self.root = root
        self.entry = module(HERE / 'retire_r14_versioned.py')
        self.e = module(PREWRITE / 'prewrite_r14.py')
        self.adapter = module(PREWRITE / 'qualification_adapter34.py')
        e = self.e
        self.calls = []
        self.phase_calls = 0
        self.recheck_hook = None
        self.phase_failure = None
        self.root_sha = '0' * 64
        for relative, raw in (
                (self.entry.ENGINE, (PREWRITE / 'prewrite_r14.py').read_bytes()),
                (self.entry.NAMESPACE / 'retire_r14_versioned.py', (HERE / 'retire_r14_versioned.py').read_bytes()),
                (self.entry.ENGINE.parent / 'loader-binding-manifest.json', (PREWRITE / 'loader-binding-manifest.json').read_bytes())):
            self.write(relative, raw)
        self.before = e.encode(dict(OFFLINE_SYNTHETIC=True, enabled=True, max_events=4))
        self.after = e.encode(dict(e.decode(self.before), enabled=False))
        self.write(e.ACTIVE, self.before)
        self.write(e.CONTROL / 'config.json', self.before)
        self.live = b'OFFLINE_SYNTHETIC_LIVE_UNCHANGED\n'
        self.write(e.LIVE, self.live)
        e.AFTER_REGISTRY = e.digest(self.live)  # Explicit historical material-pin seam only.
        self.publication = dict(OFFLINE_SYNTHETIC=True, status='REGISTERED_READ_BACK_NOT_ACCEPTANCE')
        policy = Path('11_packages/OFFLINE_SYNTHETIC_POLICY')
        self.write(policy / 'publication.json', e.encode(self.publication))
        self.reg_bytes = e.encode(self.publication)
        self.completion_bytes = e.encode(dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER', event_id=e.EVENT,
            registration=dict(path=str(e.CONTROL / 'registration-result.json'), sha256=e.digest(self.reg_bytes)),
            next_consumer='observer_candidate_bridge -> existing Worker API/lease/result',
            economic_result=False, autonomous_research_execution_proven=False))
        self.write(e.REVIEW / 'qualification/manifest.json', b'{"OFFLINE_SYNTHETIC":true}\n')
        self.write(Path('15_hub_acceptance/OFFLINE_R14.json'), b'{"OFFLINE_SYNTHETIC":true}\n')
        self.qualification = dict(manifest=e.ref(root, e.REVIEW / 'qualification/manifest.json'),
            signature=e.ref(root, Path('15_hub_acceptance/OFFLINE_R14.json')),
            registry_event_id='OFFLINE_R14_EVENT', consumption_chain=[])
        self.proof = dict(OFFLINE_SYNTHETIC=True)
        keys = ('fenced_original_proof', 'qualified_resource_revision', 'qualified_native_intent',
                'failed_h64', 'retired_old_runtime_intent_path', 'recovery_contract', 'historical_qualification')
        self.scope = {key: dict(OFFLINE_SYNTHETIC=True) for key in keys}
        self.scope['qualified_resource_revision'] = dict(path=str(e.REVIEW_RESOURCE), sha256='f' * 64)
        self.scope['expected_config_sha256'] = e.digest(self.before)
        self.plan = dict(self.scope, qualification=self.qualification, event_id=e.EVENT,
            proof_sha256=e.digest(e.encode(self.proof)), config_before_sha256=e.digest(self.before),
            config_after_sha256=e.digest(self.after), registration_result_sha256=e.digest(self.reg_bytes),
            completion_sha256=e.digest(self.completion_bytes), original_H63_signature=dict(OFFLINE_SYNTHETIC=True))
        fixture = self

        class H:
            datetime = datetime
            decode = staticmethod(json.loads)
            read = staticmethod(e.read)

            @staticmethod
            def reference(root, path):
                return e.ref(root, Path(path).relative_to(root))

            @staticmethod
            def checked_ref(root, ref):
                return e.checked_ref(root, ref)

        class RegistryMock:
            # ONLY cryptographic Root/acceptance verification is a seam.
            def acceptance_contract_errors(self, signature):
                assert signature['OFFLINE_SYNTHETIC_NOT_A_SIGNATURE'] is True
                return []

            def root_sha256(self):
                return fixture.root_sha

            def manifest_identity(self, path, **kwargs):
                return fixture.identity(path)

        self.h, self.registry = H(), RegistryMock()
        self.helper = types.SimpleNamespace(POLICY=policy)
        def authority(root):
            self.calls.append('authority')
            return self.adapter, (self.h, None, None, self.registry, {}, {}), None, None
        self.helper.original_authority = authority
        e.exact_scope = lambda *args: (self.helper, self.scope, self.qualification)
        e.fenced_baseline = lambda *args: self.proof
        e.make_plan = lambda *args: (dict(self.plan), self.proof, self.before, self.after,
                                    self.reg_bytes, self.completion_bytes)
        def recheck(*args, **kwargs):
            self.calls.append('original_recheck_material_mock')
            if self.recheck_hook:
                self.recheck_hook()
        e.recheck = recheck
        e.wrapper_quiet = lambda *args: self.calls.append('wrapper_quiet_read_mock')
        self.locks = [root / 'OFFLINE_LOCKS' / str(n) for n in range(5)]
        for lock in self.locks:
            self.write(lock.relative_to(root), b'')
        e.fences = functools.partial(e.fences, paths=self.locks)  # REAL flock, existing temp files
        original_phase = e.phase_write
        def phase(*args, **kwargs):
            self.phase_calls += 1
            self.calls.append('phase_write')
            self.assert_locks_held()
            return original_phase(*args, failure_after=self.phase_failure, **kwargs)
        e.phase_write = phase
        e.LOADER_BINDING_REF = e.ref(root, self.entry.ENGINE.parent / 'loader-binding-manifest.json')
        self.entry.load_engine = lambda root: e  # ONLY production-path seam; fixed engine bytes above
        self.args = types.SimpleNamespace(qualified_manifest='OFFLINE', qualified_signature='OFFLINE',
            qualified_event_id='OFFLINE', loader_binding_path=e.LOADER_BINDING_REF['path'],
            loader_binding_sha256=e.LOADER_BINDING_REF['sha256'], rollback_config=False)
        self.records = []
        self.prepare_authority('retire-v1')

    def write(self, relative, body):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)

    def identity(self, path):
        e = self.e
        pin = e.digest(path.read_bytes())
        return dict(delivery_id='OFFLINE_SYNTHETIC/' + path.parent.name,
                    manifest_path=str(path), manifest_sha256=pin,
                    active_root_sha256=self.root_sha,
                    delivery_identity=e.digest((str(path) + pin).encode()))

    def prepare_authority(self, version, change=None):
        e = self.e
        directory = self.entry.NAMESPACE / 'qualification' / version
        candidate = e.ref(self.root, self.entry.NAMESPACE / 'retire_r14_versioned.py')
        qualification = {key: self.qualification[key] for key in ('manifest', 'signature', 'registry_event_id')}
        targets = dict(active_config=str(e.ACTIVE), owned=str(e.OWNED),
            registration=str(e.CONTROL / 'registration-result.json'), completion=str(e.CONTROL / 'completion.json'))
        actions = ['RETIRE_EXHAUSTED_EXACT_EPOCH', 'ROLLBACK_OWNED_CONFIG_ONLY']
        rollback = e.ref(self.root, e.OWNED / 'retirement-intent.json') if self.args.rollback_config else None
        now = datetime.now(timezone.utc)
        resource = dict(OFFLINE_SYNTHETIC_NOT_A_GRANT=True, schema_version=self.entry.RESOURCE_SCHEMA,
            mission='CODEX-QUANT-ROOT-ASCENT-20260909', issued_by='cloud-hub-01 / Hermes', status='AUTHORIZED',
            resource_id='OFFLINE_SYNTHETIC_' + version, active_root_sha256=self.root_sha,
            event_id=e.EVENT, candidate=candidate, original_qualification=qualification,
            actions=actions, targets=targets, config_before_sha256=e.digest(self.before),
            config_after_sha256=e.digest(self.after), rollback_intent=rollback,
            created_at=(now - timedelta(minutes=1)).isoformat(), expires_at=(now + timedelta(minutes=30)).isoformat(),
            limits=dict(retirements=1, owned_config_rollbacks=1, paid_calls=0, Worker_runs=0),
            **{key: False for key in ('resource_reuse','new_allocation','refill','refund',
                                      'economic_allocation','transport_release','automatic_retry')})
        if change:
            change(resource)
        self.write(directory / 'resource-decision.json', e.encode(resource))
        resource_ref = e.ref(self.root, directory / 'resource-decision.json')
        refs = [candidate, dict(path=str(self.entry.ENGINE), sha256=self.entry.ENGINE_SHA),
                e.LOADER_BINDING_REF, resource_ref]
        value = dict(OFFLINE_SYNTHETIC=True, scope=self.entry.SCOPE, registry_role='CURRENT_FROZEN_DELIVERY',
            production_execution=True, transport_release=False, economic_allocation=False,
            resource_reuse=False, new_allocation=False, active_root_sha256=self.root_sha,
            candidate_sources=dict(loader_retirement_r1=candidate),
            files=[dict(ref, bytes=(self.root / ref['path']).stat().st_size) for ref in refs],
            loader_retirement_r1=dict(candidate=candidate, engine=refs[1], loader_binding=e.LOADER_BINDING_REF,
                original_qualification=qualification, event_id=e.EVENT, targets=targets, actions=actions,
                config_before_sha256=e.digest(self.before), config_after_sha256=e.digest(self.after),
                resource_decision=resource_ref, resource_snapshot=resource, rollback_intent=rollback))
        self.value, self.directory = value, directory
        self.publish_synthetic()

    def publish_synthetic(self):
        e = self.e
        relative = self.directory / 'manifest.json'
        self.write(relative, e.encode(self.value))
        path = self.root / relative
        identity = self.identity(path)
        signature_path = Path('15_hub_acceptance') / (identity['delivery_identity'] + '.OFFLINE.json')
        signature = dict(identity, OFFLINE_SYNTHETIC_NOT_A_SIGNATURE=True, decision='ACCEPTED_WITH_NOTES',
            reviewed_by='cloud-hub-01 / Hermes', reviewed_at=datetime.now(timezone.utc).isoformat(),
            p0_snapshot_sha256='0' * 64, p1_snapshot_sha256='1' * 64, p2_snapshot_sha256='2' * 64)
        self.write(signature_path, e.encode(signature))
        event_id = e.digest(('OFFLINE_EVENT' + str(path) + identity['manifest_sha256']).encode())
        record = dict(identity, event_id=event_id, event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED',
            source='signed_hub_acceptance_v3', canonical_accepted=True, canonical_revalidation_required=False,
            acceptance_evidence_path=str(self.root / signature_path),
            acceptance_evidence_sha256=e.digest((self.root / signature_path).read_bytes()),
            canonical_decision=signature['decision'],
            **{k:signature[k] for k in ('reviewed_by','reviewed_at',
                'p0_snapshot_sha256','p1_snapshot_sha256','p2_snapshot_sha256')})
        self.records = [r for r in self.records if r['manifest_path'] != str(path)] + [record]
        self.sync_registry()
        self.args.retirement_manifest = str(relative)
        self.args.retirement_signature = str(signature_path)
        self.args.retirement_event_id = event_id

    def sync_registry(self, extra=None):
        e = self.e
        self.write(Path('14_ledgers/canonical_delivery_registry_state.json'), e.encode(dict(deliveries=self.records)))
        self.write(Path('14_ledgers/canonical_delivery_registry.jsonl'),
            b''.join((json.dumps(r, sort_keys=True) + '\n').encode()
                     for r in self.records + (extra or [])))

    def assert_locks_held(self):
        for path in self.locks:
            with path.open('rb') as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    raise AssertionError('Original fence not held')

    def run(self, capacity=4294967296):
        # Keep original 4GiB guard; mock ONLY available capacity in the fixture.
        with patch.object(self.e.os, 'statvfs', return_value=types.SimpleNamespace(f_bavail=capacity, f_frsize=1)):
            return self.entry.run(self.root, self.args)

    def assert_no_phase(self, case):
        case.assertEqual(self.phase_calls, 0)
        case.assertEqual((self.root / self.e.ACTIVE).read_bytes(), self.before)
        case.assertFalse((self.root / self.e.OWNED / 'retirement-intent.json').exists())


class RetirementEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='source24-retirement-offline-')
        self.addCleanup(self.temp.cleanup)
        self.f = Fixture(Path(self.temp.name).resolve())

    def test_readonly_source_and_original_write_kernel_remain_exact(self):
        self.assertEqual(hashlib.sha256((PREWRITE / 'prewrite_r14.py').read_bytes()).hexdigest(), self.f.entry.ENGINE_SHA)
        self.assertEqual(hashlib.sha256((PREWRITE / 'loader-binding-manifest.json').read_bytes()).hexdigest(),
                         'f38a2de010c07d506658d55e2a2faa19dfb80d31bfb36dd94a0017ee7343eac5')

    def test_fixed_engine_pin_rejects_drift_before_import(self):
        entry = module(HERE / 'retire_r14_versioned.py')
        entry.ROOT = self.f.root  # Explicit production path seam only.
        self.assertEqual(entry.load_engine(self.f.root).phase_write.__code__.co_filename,
                         str(self.f.root / entry.ENGINE))
        with (self.f.root / entry.ENGINE).open('ab') as stream:
            stream.write(b'\n# drift\n')
        with self.assertRaisesRegex(ValueError, 'fixed_engine_pin'):
            entry.load_engine(self.f.root)

    def test_accepted_readonly_scope_is_not_retirement_authority(self):
        self.f.value['scope'] = 'SOURCE24_LOADER_READ_ONLY_PREWRITE_V1'
        self.f.value['production_execution'] = False
        self.f.publish_synthetic()
        with self.assertRaisesRegex(ValueError, 'distinct_retirement_scope_not_prewrite'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_nonaccepted_registry_blocks_phase(self):
        self.f.records[-1]['canonical_accepted'] = False
        self.f.sync_registry()
        with self.assertRaisesRegex(ValueError, 'canonical_event_required'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_newer_registry_event_blocks_old_accepted_projection(self):
        latest = dict(self.f.records[-1], event_id='OFFLINE_NEWER', canonical_accepted=False)
        self.f.sync_registry(extra=[latest])
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_expired_resource_and_paid_or_reused_limits_block_phase(self):
        cases = (
            lambda r: r.update(expires_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()),
            lambda r: r['limits'].update(paid_calls=1),
            lambda r: r.update(resource_reuse=True),
            lambda r: r['limits'].update(retirements=True),
        )
        for index, change in enumerate(cases):
            with self.subTest(index=index):
                self.f.prepare_authority('invalid-' + str(index), change)
                with self.assertRaisesRegex(ValueError, 'current_resource_window|resource_exact_zero_call_bounds'):
                    self.f.run()
                self.f.assert_no_phase(self)

    def test_resource_drift_after_original_fenced_recheck_blocks_phase(self):
        resource = self.f.root / self.f.value['loader_retirement_r1']['resource_decision']['path']
        self.f.recheck_hook = lambda: resource.write_bytes(b'{"OFFLINE_DRIFT":true}\n')
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_missing_signed_resource_file_row_blocks_phase(self):
        self.f.value['files'] = self.f.value['files'][:-1]
        self.f.publish_synthetic()
        with self.assertRaisesRegex(ValueError, 'signed_file'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_original_recheck_rejection_blocks_phase(self):
        def reject():
            raise ValueError('OFFLINE_ORIGINAL_FULL_RECHECK_REJECTED')
        self.f.recheck_hook = reject
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_FULL_RECHECK_REJECTED'):
            self.f.run()
        self.f.assert_no_phase(self)

    def test_real_phase_write_holds_all_fences_and_replay_is_idempotent(self):
        result = self.f.run()
        self.assertEqual(result['status'], 'EXACT_ONE_EVENT_RETIRED_NO_NEW_AUTHORITY')
        e, root = self.f.e, self.f.root
        self.assertEqual((root / e.ACTIVE).read_bytes(), self.f.after)
        self.assertFalse(result['transport_released'])
        names = [e.OWNED / 'retirement-intent.json', e.OWNED / 'retirement-receipt.json',
                 e.CONTROL / 'registration-result.json', e.CONTROL / 'completion.json']
        before = {str(n):(root/n).read_bytes() for n in names}
        again = self.f.run()
        self.assertEqual(again, result)
        self.assertEqual(before, {str(n):(root/n).read_bytes() for n in names})
        self.assertEqual((root/e.LIVE).read_bytes(), self.f.live)
        self.assertIn('original_recheck_material_mock', self.f.calls)

    def test_real_partial_config_write_resumes_using_owned_signed_intent(self):
        self.f.phase_failure = 'config'
        with self.assertRaisesRegex(RuntimeError, 'injected_after_config'):
            self.f.run()
        self.assertFalse((self.f.root/self.f.e.OWNED/'retirement-receipt.json').exists())
        self.f.phase_failure = None
        self.assertEqual(self.f.run()['status'], 'EXACT_ONE_EVENT_RETIRED_NO_NEW_AUTHORITY')

    def test_capacity_floor_unchanged_and_config_conflict_stops_initial_write(self):
        with self.assertRaisesRegex(ValueError, 'recovery_capacity_floor'):
            self.f.run(capacity=4294967295)
        self.assertFalse((self.f.root/self.f.e.OWNED/'retirement-intent.json').exists())
        self.f.recheck_hook = lambda: (self.f.root/self.f.e.ACTIVE).write_bytes(b'OFFLINE_CONCURRENT_CONFIG')
        with self.assertRaisesRegex(ValueError, 'active_conflict'):
            self.f.run()
        self.assertFalse((self.f.root/self.f.e.OWNED/'retirement-intent.json').exists())

    def test_real_CAS_rejects_change_before_replace_retains_partial_history(self):
        e, root = self.f.e, self.f.root
        original = e.read
        calls = []
        def read(path, *args):
            if path == root/e.ACTIVE:
                calls.append(path)
                if len(calls) == 3:
                    path.write_bytes(b'OFFLINE_RACE_BEFORE_REPLACE')
            return original(path, *args)
        e.read = read
        with self.assertRaisesRegex(ValueError, 'config_changed_before_replace'):
            self.f.run()
        self.assertTrue((root/e.OWNED/'retirement-intent.json').exists())
        self.assertTrue((root/e.CONTROL/'registration-result.json').exists())
        self.assertFalse((root/e.OWNED/'retirement-receipt.json').exists())
        self.assertEqual((root/e.ACTIVE).read_bytes(), b'OFFLINE_RACE_BEFORE_REPLACE')
        self.assertFalse(list((root/e.ACTIVE).parent.glob('*.r12-*')))

    def test_fresh_explicit_rollback_preserves_receipts_and_does_not_rearm(self):
        self.f.run()
        e, root = self.f.e, self.f.root
        intent = (root/e.OWNED/'retirement-intent.json').read_bytes()
        receipt = (root/e.OWNED/'retirement-receipt.json').read_bytes()
        original_args = dict(vars(self.f.args))
        self.f.args.rollback_config = True
        self.f.prepare_authority('rollback-v1')  # Synthetic current rollback authority binds old intent.
        result = self.f.run()
        self.assertEqual(result['status'], 'OWNED_ACTIVE_CONFIG_RESTORED')
        self.assertEqual((root/e.ACTIVE).read_bytes(), self.f.before)
        self.assertEqual((root/e.OWNED/'retirement-intent.json').read_bytes(), intent)
        self.assertEqual((root/e.OWNED/'retirement-receipt.json').read_bytes(), receipt)
        self.assertEqual((root/e.LIVE).read_bytes(), self.f.live)
        self.f.args = types.SimpleNamespace(**original_args)
        with self.assertRaisesRegex(ValueError, 'rolled_back_epoch_not_rearmed'):
            self.f.run()

    def test_rollback_requires_signed_exact_existing_intent_and_receipt(self):
        self.f.run()
        self.f.args.rollback_config = True
        self.f.prepare_authority('rollback-v1')
        actual = self.f.value['loader_retirement_r1']['rollback_intent']
        self.f.value['loader_retirement_r1']['rollback_intent'] = dict(actual, sha256='0' * 64)
        self.f.publish_synthetic()
        with self.assertRaisesRegex(ValueError, 'explicit_owned_rollback_intent'):
            self.f.run()
        self.f.prepare_authority('rollback-v2')
        (self.f.root/self.f.e.OWNED/'retirement-receipt.json').unlink()
        with self.assertRaisesRegex(ValueError, 'physical_file'):
            self.f.run()
        self.assertEqual((self.f.root/self.f.e.ACTIVE).read_bytes(), self.f.after)

    def test_rollback_crash_after_CAS_blocks_retirement_and_recovers_receipt_only(self):
        f, e, root = self.f, self.f.e, self.f.root
        f.run()
        retirement_args = dict(vars(f.args))
        f.args.rollback_config = True
        f.prepare_authority('rollback-crash')
        rollback_args = dict(vars(f.args))
        def snapshot():
            return {str(p.relative_to(root)): p.read_bytes()
                    for p in root.rglob('*') if p.is_file()}
        before = snapshot()
        original_append = e.append_exact
        def append(path, body):
            if path == root/e.OWNED/'rollback-receipt.json':
                self.assertEqual((root/e.ACTIVE).read_bytes(), f.before)
                f.assert_locks_held()
                raise RuntimeError('OFFLINE_AFTER_RESTORE_CAS_BEFORE_RECEIPT')
            return original_append(path, body)
        with patch.object(e, 'append_exact', side_effect=append):
            with self.assertRaisesRegex(RuntimeError, 'AFTER_RESTORE_CAS_BEFORE_RECEIPT'):
                f.run()
        crashed = snapshot()
        self.assertEqual({p for p in before.keys() | crashed.keys()
                          if before.get(p) != crashed.get(p)}, {str(e.ACTIVE)})
        self.assertFalse((root/e.OWNED/'rollback-receipt.json').exists())
        f.args = types.SimpleNamespace(**retirement_args)
        phases = f.phase_calls
        with self.assertRaisesRegex(ValueError, 'loader_retirement:rolled_back_epoch_not_rearmed'):
            f.run()
        self.assertEqual(f.phase_calls, phases)
        self.assertEqual(snapshot(), crashed)  # Every durable byte unchanged.
        f.args = types.SimpleNamespace(**rollback_args)
        self.assertEqual(f.run()['status'], 'OWNED_ACTIVE_CONFIG_RESTORED')
        recovered = snapshot()
        self.assertEqual({p for p in crashed.keys() | recovered.keys()
                          if crashed.get(p) != recovered.get(p)},
                         {str(e.OWNED/'rollback-receipt.json')})
        f.args = types.SimpleNamespace(**retirement_args)
        with self.assertRaisesRegex(ValueError, 'rolled_back_epoch_not_rearmed'):
            f.run()
        self.assertEqual(snapshot(), recovered)

    def test_completed_receipt_guard_reads_config_inside_original_fences(self):
        f, e, root = self.f, self.f.e, self.f.root
        f.run()
        phases = f.phase_calls
        def restore_during_recheck():
            f.assert_locks_held()
            e.atomic_exact(root/e.ACTIVE, f.after, f.before)
        f.recheck_hook = restore_during_recheck
        with self.assertRaisesRegex(ValueError, 'loader_retirement:rolled_back_epoch_not_rearmed'):
            f.run()
        self.assertEqual(f.phase_calls, phases)
        self.assertEqual((root/e.ACTIVE).read_bytes(), f.before)
        self.assertFalse((root/e.OWNED/'rollback-receipt.json').exists())

    def test_partial_retirement_before_config_without_receipt_can_still_resume(self):
        f, e, root = self.f, self.f.e, self.f.root
        f.phase_failure = 'completion'
        with self.assertRaisesRegex(RuntimeError, 'injected_after_completion'):
            f.run()
        self.assertEqual((root/e.ACTIVE).read_bytes(), f.before)
        self.assertFalse((root/e.OWNED/'retirement-receipt.json').exists())
        f.phase_failure = None
        self.assertEqual(f.run()['status'], 'EXACT_ONE_EVENT_RETIRED_NO_NEW_AUTHORITY')
        self.assertEqual((root/e.ACTIVE).read_bytes(), f.after)

    def test_inventory_missing_debit_and_intent_drift_rejected_before_phase(self):
        # Actual original 66-debit inventory comparison; only historical
        # resource validation/ancestry is mocked, no source classification claim.
        e, root = self.f.e, self.f.root
        refs, inventory = [], {}
        for n in range(65):
            path = Path('OFFLINE_NATIVE_HISTORY') / ('%02d.json' % n)
            value = dict(OFFLINE_SYNTHETIC=True, n=n)
            self.f.write(path, e.encode(value));refs.append(e.ref(root,path));inventory[str(path)] = value
        history = sorted(refs,key=lambda r:r['path'])
        plan = dict(qualified_native_intent=dict(path=str(e.NEW_INTENT),unit='qf-native-'+e.RUN_ID),
            failed_h64=refs[63],historical_qualification=dict(intent=refs[64]),
            retired_old_runtime_intent_path='OFFLINE_RETIRED_UNUSED',
            qualified_resource_revision=dict(OFFLINE_SYNTHETIC=True), recovery_contract=dict(OFFLINE_SYNTHETIC=True),
            qualification=dict(manifest=e.ref(root,e.REVIEW/'qualification/manifest.json')))
        now = datetime.now(timezone.utc)
        revision = dict(historical_intents=history,recovery_contract=plan['recovery_contract'],
            historical_qualification=plan['historical_qualification'],created_at=(now-timedelta(minutes=1)).isoformat(),
            expires_at=(now+timedelta(minutes=1)).isoformat())
        value = dict(at=now.isoformat(),authorization_ref='manifest-sha256:'+plan['qualification']['manifest']['sha256'],
            resource_revision=plan['qualified_resource_revision'],status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
            unit='qf-native-'+e.RUN_ID)
        self.f.write(e.NEW_INTENT,e.encode(value));inventory[str(e.NEW_INTENT)] = value
        e.validate_resource = lambda *args: revision
        e.historical_references = lambda *args: None
        proof = dict(retained_native_intents=refs[:63])
        e.exact_native_inventory(root,inventory,proof,plan)
        missing = dict(inventory);missing.pop(refs[0]['path'])
        with self.assertRaisesRegex(ValueError,'exact_63_plus_failed_h64_old_h65_new_h66'):
            e.exact_native_inventory(root,missing,proof,plan)
        self.f.write(Path(refs[0]['path']),b'{"OFFLINE_DRIFT":true}')
        with self.assertRaisesRegex(ValueError,'historical_debit_changed'):
            e.exact_native_inventory(root,inventory,proof,plan)
        self.f.assert_no_phase(self)


if __name__ == '__main__':
    unittest.main()
