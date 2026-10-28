"""Independent stdlib regressions; all writes confined to temporary fixtures."""
import contextlib
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('independent_phase_driver', SOURCE / 'scoped_review_r14_v2.py')
Q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(Q)
with patch.dict('sys.modules', {'scoped_review_r14_v2': Q}):
    spec = importlib.util.spec_from_file_location('independent_assembler', SOURCE / 'assemble_review_r14.py')
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)


class FixtureGuard:
    def encoded(self, value):
        return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()

    def raw(self, path):
        Q.require(path.resolve() == path and path.is_file(), 'fixture_physical_file')
        with path.open('rb') as stream:
            data = stream.read(2097153)
        Q.require(len(data) <= 2097152, 'fixture_file_bound')
        return data

    def decode(self, raw):
        return json.loads(raw)

    def reference(self, root, path):
        return dict(path=str(path.relative_to(root)), sha256=hashlib.sha256(self.raw(path)).hexdigest())

    def checked(self, root, ref):
        Q.require(type(ref) is dict and set(ref) == {'path', 'sha256'}, 'fixture_ref_fields')
        relative = Path(ref['path'])
        Q.require(not relative.is_absolute() and '..' not in relative.parts, 'fixture_relative_path')
        Q.require(self.reference(root, root / relative) == ref, 'fixture_hash')
        return self.raw(root / relative)

    def freeze(self, path, value):
        Q.require(path.resolve() == path and path.parent.is_dir(), 'fixture_freeze_parent')
        data = value if type(value) is bytes else self.encoded(value)
        if path.exists():
            Q.require(self.raw(path) == data, 'fixture_freeze_conflict')
        else:
            with path.open('xb') as stream:
                stream.write(data)

    def quiet(self, *args):
        pass


class PrelaunchReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.temp.name).resolve()
        self.here = self.root / '04_reports/grammar/closure-r14'
        self.old = self.here.parent / 'closure-r13'
        self.control = self.root / '09_configs/research_settlement_receiver_state/scoped-reviews-closure-r14'
        self.control.mkdir(parents=True, mode=0o700)
        self.control.chmod(0o700)
        self.g = FixtureGuard()
        for name, value in dict(ROOT=self.root, HERE=self.here, OLD=self.old, CONTROL=self.control,
                                RESOURCE=self.control / 'resource-v2.json',
                                PREPARED_V1=self.control / 'resource-v1.json',
                                __file__=str(self.here / 'scoped_review_r14_v2.py')).items():
            self.stack.enter_context(patch.object(Q, name, value))
        self.stack.enter_context(patch.object(A, '__file__', str(self.here / 'assemble_review_r14.py')))
        self.process = self.stack.enter_context(patch.object(Q.subprocess, 'run', side_effect=AssertionError('subprocess forbidden')))
        self.stack.enter_context(patch.object(Q.os, 'statvfs', return_value=types.SimpleNamespace(f_bavail=4194304, f_frsize=4096)))
        self.relay = types.SimpleNamespace(locked=lambda _: contextlib.nullcontext(),
                                          sha=lambda data: hashlib.sha256(data).hexdigest(),
                                          now=lambda: datetime.now(timezone.utc).isoformat())
        self.runner = types.SimpleNamespace(inline_arguments=Mock(return_value=(['fixture-native'], 'qf-native-' + Q.purpose('qualification')['run_id'])),
                                            inline_capture=Mock(side_effect=AssertionError('capture forbidden')))
        self.inventory = {}
        self.old_guard = types.SimpleNamespace(inventory=lambda _: copy.deepcopy(self.inventory))
        self.stack.enter_context(patch.object(Q, 'helpers', return_value=(self.g, self.relay, self.runner, self.old_guard)))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.write(self.control.parent / '.native-call-reservations.lock', b'')
        old_driver = self.write(self.old / 'scoped_review_r13.py', b'old-driver')
        self.pin('OLD_DRIVER_SHA', old_driver)
        refs = []
        for index in range(64):
            path = self.root / f'historical/{index:02d}/launch-intent.json'
            payload = dict(unit=f'qf-native-old-{index}', status='charged')
            self.write(path, payload)
            ref = self.g.reference(self.root, path)
            refs.append(ref)
            self.inventory[ref['path']] = payload
        old_resource = self.control.parent / 'scoped-reviews-closure-r13/resource-v2.json'
        original = dict(historical_intents=refs, limits=dict(global_total=65), recovery_contract=dict(retired_epoch='R7'))
        self.write(old_resource, original)
        self.write(self.old / 'resource-readback-v2.json', original)
        self.pin('OLD_RESOURCE_SHA', old_resource)
        old_scope = dict(schema_version='receiver_terminal_r13_v1', candidate=dict(path='old.py', sha256='0' * 64),
                         qualified_resource_revision={}, qualified_native_intent={},
                         registry_cas='fixed-registry', config_cas='fixed-config', original_custody='fixed-63')
        prior = dict(registry_role='CURRENT_FROZEN_DELIVERY', scope='EXACT_POST_REGISTRATION_TERMINAL_ONLY',
                     receiver_terminal_r13=old_scope, files=[], source24_changed=False,
                     no_runtime_authority=True, recovery_contract=original['recovery_contract'])
        old_manifest = self.write(self.old / 'qualification-r2/manifest.json', prior)
        h65 = self.control.parent / 'scoped-reviews-closure-r13/closure-r13-corrective-qualification/native-attempts/acceptor/launch-intent.json'
        debit = dict(at=datetime.now(timezone.utc).isoformat(), unit='qf-native-closure-r13-corrective-qualification',
                     authorization_ref='manifest-sha256:' + self.g.reference(self.root, old_manifest)['sha256'],
                     resource_revision=self.g.reference(self.root, old_resource), status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        self.write(h65, debit)
        self.pin('OLD_H65_SHA', h65)
        h65_ref = self.g.reference(self.root, h65)
        self.inventory[h65_ref['path']] = debit
        capture = self.write(self.old / 'native/qualification/capture-proof.json', {})
        outcome = self.write(self.old / 'native/qualification/outcome.json', {})
        owner = self.write(self.here / 'OWNER_RECEIVED.txt', '\u4e0d\u590d\u6d3b\u5df2\u801765\u6b21\u65e7\u7968'.encode())
        sop = self.write(self.here / 'OPERATING_PROFILE_SOP-2.16.md', b'fixture-SOP')
        for name in ('scoped_review_r14.py', 'scoped_review_r14_v2.py', 'assemble_review_r14.py', 'consume_review_r14.py', 'request.txt', 'test_fixture.py'):
            self.write(self.here / name, ('fixture-' + name).encode())
        self.candidate = self.write(self.here.parent / 'receiver-terminal-r14/retire_epoch_r14.py', b'fixture-candidate')
        now = datetime.now(timezone.utc)
        self.value = dict(schema_version='same_mission_phase_legal_review_resource_v1', mission=Q.MISSION,
                          created_at=(now - timedelta(minutes=5)).isoformat(), expires_at=(now + timedelta(hours=3)).isoformat(),
                          owner_source=self.g.reference(self.root, owner), sop_source=self.g.reference(self.root, sop),
                          limits=copy.deepcopy(Q.LIMITS), historical_intents=sorted([*refs, h65_ref], key=lambda ref: ref['path']),
                          historical_qualification=dict(manifest=self.g.reference(self.root, old_manifest),
                              resource=self.g.reference(self.root, old_resource), intent=h65_ref,
                              capture=self.g.reference(self.root, capture), outcome=self.g.reference(self.root, outcome)),
                          recovery_contract=original['recovery_contract'], prior_prepared_resource=self.g.reference(self.root, old_resource),
                          purposes={'qualification': Q.purpose('qualification')}, driver=self.g.reference(self.root, Path(Q.__file__)),
                          native_sandbox_unchanged=True, historical_charges_retained=True,
                          old_runtime_authorization_retired=True, no_runtime_purpose=True,
                          automatic_retry=False, economic_allocation=False, refund=False, refill=False)
        prepared = copy.deepcopy(self.value)
        prepared['driver'] = self.g.reference(self.root, self.here / 'scoped_review_r14.py')
        self.write(Q.PREPARED_V1, prepared)
        self.pin('PREPARED_V1_SHA', Q.PREPARED_V1)
        self.value['superseded_unspent_resource'] = self.g.reference(self.root, Q.PREPARED_V1)
        self.write(Q.RESOURCE, self.value)
        self.template = self.write(self.root / 'template.json', dict(args=['--max-turns', '24', '--run-budget', '240', '--timeout', '270']))
        self.g.NATIVE_TEMPLATE = self.g.reference(self.root, self.template)
        A.main()
        self.target = self.root / Q.purpose('qualification')['target_path']
        self.manifest = self.g.decode(self.g.raw(self.target))

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if type(value) is bytes else self.g.encoded(value))
        return path

    def pin(self, name, path):
        self.stack.enter_context(patch.object(Q, name, self.g.reference(self.root, path)['sha256']))

    def test_assembler_and_validate_without_own_future_proofs(self):
        before = self.g.raw(Q.PREPARED_V1)
        Q.validate('qualification')
        self.assertFalse((self.here / 'native').exists())
        self.assertFalse((self.here / 'qualification/accepted').exists())
        self.assertFalse(Q.intent('qualification').exists())
        self.assertEqual(self.g.raw(Q.PREPARED_V1), before)
        self.assertEqual(self.manifest['candidate_sources'], {'receiver_terminal_r14': self.g.reference(self.root, self.candidate)})
        self.assertNotIn('receiver_terminal_r13', self.manifest)
        for row in self.manifest['files']:
            self.assertEqual(len(self.g.checked(self.root, {key: row[key] for key in ('path', 'sha256')})), row['bytes'])
        self.target.unlink()
        wrong_resource = copy.deepcopy(self.value)
        wrong_resource['historical_qualification']['manifest']['sha256'] = '0' * 64
        self.write(Q.RESOURCE, wrong_resource)
        with self.assertRaisesRegex(ValueError, 'fixture_hash'):
            A.main()
        self.assertFalse(self.target.exists())
        self.process.assert_not_called()

    def test_validate_rejects_wrong_manifest_candidate_scope_and_membership(self):
        def mutate(which, value):
            if which == 'role':
                value['registry_role'] = 'WRONG'
            elif which == 'candidate':
                value['candidate_sources']['receiver_terminal_r14'] = value['scoped_review_resource']['driver']
            elif which == 'scope':
                value['receiver_terminal_r14']['config_cas'] = 'WRONG'
            elif which == 'intent':
                value['receiver_terminal_r14']['qualified_native_intent']['unit'] = 'WRONG'
            elif which == 'resource':
                value['receiver_terminal_r14']['qualified_resource_revision'] = value['historical_qualification']['resource']
            else:
                ref = self.g.reference(self.root, self.candidate if which == 'candidate_missing' else self.here / 'consume_review_r14.py')
                value['files'] = [row for row in value['files'] if row['path'] != ref['path']]
        for which in ('role', 'candidate', 'scope', 'intent', 'resource', 'candidate_missing', 'consumer_missing'):
            with self.subTest(which=which):
                manifest = copy.deepcopy(self.manifest)
                mutate(which, manifest)
                self.write(self.target, manifest)
                with self.assertRaises(ValueError):
                    Q.validate('qualification')
        self.process.assert_not_called()

    def test_validate_rejects_own_future_proof_in_manifest(self):
        proof = self.write(self.here / 'native/qualification/capture-proof.json', {})
        manifest = copy.deepcopy(self.manifest)
        manifest['files'].append(dict(self.g.reference(self.root, proof), bytes=len(self.g.raw(proof))))
        self.write(self.target, manifest)
        with self.assertRaisesRegex(ValueError, 'no_own_future_proof_prereview'):
            Q.validate('qualification')

    def test_prepare_v2_preserves_exact_unspent_v1(self):
        Q.RESOURCE.unlink()
        v1_bytes = self.g.raw(Q.PREPARED_V1)
        v1_driver_bytes = self.g.raw(self.here / 'scoped_review_r14.py')
        real_checked = self.g.checked
        # Isolated SOP bytes cannot have the deployed SOP's fixed hash.
        def fixture_sop_reference(root, path):
            ref = FixtureGuard.reference(self.g, root, path)
            if path == self.here / 'OPERATING_PROFILE_SOP-2.16.md':
                ref['sha256'] = 'f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e'
            return ref
        def fixture_sop_checked(root, ref):
            if ref['path'] == str((self.here / 'OPERATING_PROFILE_SOP-2.16.md').relative_to(root)):
                return self.g.raw(root / ref['path'])
            return real_checked(root, ref)
        prepared = self.g.decode(v1_bytes)
        prepared['sop_source']['sha256'] = 'f5675939c00903a0c6587a0e1ac1f459d36001d695f5881b67ea0626e93a854e'
        self.write(Q.PREPARED_V1, prepared)
        self.pin('PREPARED_V1_SHA', Q.PREPARED_V1)
        v1_bytes = self.g.raw(Q.PREPARED_V1)
        with patch.object(self.g, 'reference', side_effect=fixture_sop_reference), patch.object(self.g, 'checked', side_effect=fixture_sop_checked):
            Q.prepare()
        value = self.g.decode(self.g.raw(Q.RESOURCE))
        for key in ('historical_intents', 'historical_qualification', 'created_at', 'expires_at', 'limits', 'owner_source', 'sop_source', 'purposes'):
            self.assertEqual(value[key], prepared[key], key)
        self.assertEqual(self.g.raw(Q.PREPARED_V1), v1_bytes)
        self.assertEqual(self.g.raw(self.here / 'scoped_review_r14.py'), v1_driver_bytes)
        self.assertEqual(prepared['driver'], self.g.reference(self.root, self.here / 'scoped_review_r14.py'))
        self.assertEqual(value['driver'], self.g.reference(self.root, self.here / 'scoped_review_r14_v2.py'))
        self.assertEqual(value['superseded_unspent_resource'], self.g.reference(self.root, Q.PREPARED_V1))
        self.assertFalse(Q.intent('qualification').exists())
        self.process.assert_not_called()

    def test_supersession_rejects_extension_scope_drift_and_wrong_pin(self):
        for key in ('created_at', 'expires_at', 'limits', 'owner_source', 'sop_source', 'purposes', 'superseded_unspent_resource'):
            with self.subTest(key=key):
                value = copy.deepcopy(self.value)
                if key in ('created_at', 'expires_at'):
                    value[key] = (datetime.fromisoformat(value[key]) + timedelta(seconds=1)).isoformat()
                elif key == 'limits':
                    value[key]['additional_calls'] = 2
                elif key == 'purposes':
                    value[key]['qualification']['run_id'] = 'WRONG'
                else:
                    value[key] = self.g.reference(self.root, self.candidate)
                self.write(Q.RESOURCE, value)
                with self.assertRaises(ValueError):
                    Q.validate('qualification')

    def test_anchored_history_rejects_resnapshot_and_H65_replacement(self):
        value = copy.deepcopy(self.value)
        index = next(index for index, ref in enumerate(value['historical_intents']) if ref['path'].startswith('historical/'))
        ref = value['historical_intents'][index]
        path = self.root / ref['path']
        original = self.g.raw(path)
        self.write(path, dict(unit='qf-native-replaced', status='charged'))
        value['historical_intents'][index] = self.g.reference(self.root, path)
        with self.assertRaisesRegex(ValueError, 'original_64_plus_exact_H65_not_resnapshot'):
            Q.anchored_history(self.g, value)
        self.write(path, original)
        value = copy.deepcopy(self.value)
        value['historical_qualification']['intent'] = self.g.reference(self.root, self.candidate)
        with self.assertRaisesRegex(ValueError, 'original_65_anchor_pins'):
            Q.anchored_history(self.g, value)

    def test_preintent_clean_and_exact_resume_are_idempotent(self):
        folder = self.here / 'native/qualification'
        invocation = dict(args=['fixture-native'], automatic_from_settlement=False)
        Q.preintent(self.g, 'qualification', folder, b'query', invocation)
        before = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        Q.preintent(self.g, 'qualification', folder, b'query', invocation)
        after = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        self.assertEqual(before, after)
        self.assertFalse(Q.intent('qualification').exists())

    def test_preintent_rejects_dirty_directories_content_and_symlink(self):
        folder = self.here / 'native/qualification'
        purpose_root = self.control / Q.purpose('qualification')['run_id']
        directories = (self.here / 'native', folder, purpose_root, purpose_root / 'native-attempts', Q.intent('qualification').parent)
        for directory in directories:
            with self.subTest(directory=str(directory)):
                leftover = self.write(directory / 'unexpected.json', {})
                with self.assertRaisesRegex(ValueError, 'dirty_preintent_directory'):
                    Q.preintent(self.g, 'qualification', folder, b'query', dict(args=[]))
                leftover.unlink()
        for path in (folder / 'request.txt', folder / 'invocation.json', Q.intent('qualification').parent / 'invocation.json'):
            with self.subTest(path=str(path)):
                self.write(path, b'wrong-bytes')
                with self.assertRaisesRegex(ValueError, 'preintent_existing_bytes'):
                    Q.preintent(self.g, 'qualification', folder, b'query', dict(args=[]))
                path.unlink()
        wrong = folder / 'request.txt'
        external = self.write(self.root / 'external.txt', b'query')
        wrong.symlink_to(external)
        with self.assertRaisesRegex(ValueError, 'fixture_physical_file'):
            Q.preintent(self.g, 'qualification', folder, b'query', dict(args=[]))
        self.assertFalse(Q.intent('qualification').exists())

    def test_existing_debit_requires_exact_payload(self):
        target = self.g.reference(self.root, self.target)
        debit = dict(at=datetime.now(timezone.utc).isoformat(), unit='qf-native-' + Q.purpose('qualification')['run_id'],
                     authorization_ref='manifest-sha256:' + target['sha256'], status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                     resource_revision=self.g.reference(self.root, Q.RESOURCE))
        path = Q.intent('qualification')
        self.write(path, debit)
        relative = str(path.relative_to(self.root))
        self.inventory[relative] = debit
        Q.validate('qualification', observe=True)
        for key in ('unit', 'authorization_ref', 'status', 'resource_revision', 'at', 'extra'):
            with self.subTest(key=key):
                bad = copy.deepcopy(debit)
                bad[key] = {} if key == 'resource_revision' else (self.value['expires_at'] if key == 'at' else 'WRONG')
                self.write(path, bad)
                self.inventory[relative] = bad
                with self.assertRaises(ValueError):
                    Q.validate('qualification', observe=True)
        self.process.assert_not_called()

    def test_run_rejects_dirty_preintent_and_paid_retry_before_submission(self):
        leftover = self.write(self.here / 'native/qualification/submission.json', dict(exit_code=99))
        with self.assertRaisesRegex(ValueError, 'dirty_preintent_directory'):
            Q.run('qualification')
        self.assertFalse(Q.intent('qualification').exists())
        self.process.assert_not_called()
        leftover.unlink()
        debit = dict(at=datetime.now(timezone.utc).isoformat(), unit='qf-native-' + Q.purpose('qualification')['run_id'],
                     authorization_ref='manifest-sha256:' + self.g.reference(self.root, self.target)['sha256'],
                     status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', resource_revision=self.g.reference(self.root, Q.RESOURCE))
        self.write(Q.intent('qualification'), debit)
        self.inventory[str(Q.intent('qualification').relative_to(self.root))] = debit
        with self.assertRaisesRegex(ValueError, 'no_paid_retry'):
            Q.run('qualification')
        self.process.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
