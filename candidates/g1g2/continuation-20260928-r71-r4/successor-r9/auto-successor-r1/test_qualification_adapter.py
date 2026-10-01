"""Small offline fixtures, NEVER real authority. Signatures/F/runtime are doubles.

Real pack fill/custody and the original qualification verifier are exercised;
no Hub, keys, network, engine, or full deployment fixture is used.
"""
import ast
import contextlib
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
import qualification_adapter as A

R9 = Path(__file__).resolve().parent.parent
line = lambda value: (json.dumps(value, sort_keys=True) + '\n').encode()


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.event = self.root / '04_reports/event-TEST'
        self.intake_path = self.event / 'intake/intake.json'
        self.packed_path = self.event / 'intake/native/packing-receipt.json'
        self.out = self.event / 'qualification'
        self.h = A._module(R9 / 'deploy-versioned-r1/qualification-integration-r1/handoff.py', A.HANDOFF_SHA)
        self.p = A._module(R9 / 'allocation-integration-r1/prepare_native_intake.py', self.h.PINS['intake_helper'])
        contract_path = R9 / 'allocation-integration-r1/10_scripts/research_development_supply_contract.py'
        contract = A._module(contract_path, hashlib.sha256(contract_path.read_bytes()).hexdigest())
        names = json.loads((R9 / 'allocation-integration-r1/intake-release.json').read_bytes())['source_pins']
        self.pins = {name: self.put(self.root / '10_scripts' / name, b'TEST_SOURCE:' + name.encode())['sha256'] for name in names}
        self.h.PINS['signer'] = self.put(self.root / '10_scripts/hub_canonical_accept.py', b'TEST_NOT_A_SIGNER')['sha256']
        adapter_path = self.root / A.HUB / 'auto-successor-r1/qualification_adapter.py'
        self.put(adapter_path, Path(A.__file__).read_bytes())
        self.F = types.SimpleNamespace(MISSION=self.h.MISSION, BATCH=self.h.BATCH,
            SCHEMA='research_finite_allocation_v1', RESOURCE_SCHEMA='hermes_exclusive_finite_resource_v1',
            DECISION_SCHEMA='hermes_versioned_finite_decision_v1', ROLE='OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR',
            directory=lambda policy: Path('11_packages/research_supply') / policy['policy_id'],
            validate_policy=contract.validate_policy,
            read_decision=lambda root, bindings: self.obj(bindings['decision']),
            resource=lambda root, native: self.obj(native['resource_evidence']))
        self.R = types.SimpleNamespace(ROOT=self.root, root_sha256=lambda: 'a' * 64,
            manifest_identity=self.identity, acceptance_contract_errors=Mock(return_value=[]))
        self.ledger = self.root / '14_ledgers/canonical_delivery_registry.jsonl'
        self.state = self.ledger.parent / 'canonical_delivery_registry_state.json'
        self.put(self.ledger, b'')
        self.put(self.state, dict(deliveries=[]))
        source = self.put(self.event / 'source.json', {'TEST_ONLY': True})
        a1 = self.put(self.event / 'a1.json', dict(status='QUALIFIED', economic_execution=False, source_pins=self.pins))
        old_scope = {key: source for key in self.h.BINDINGS}
        old_scope.update(source_pins=self.pins, a1_qualification=a1)
        self.engineering = self.event / 'engineering/manifest.json'
        self.put(self.engineering, dict(qualification_bindings=old_scope))
        self.accept(self.engineering, 'engineering')
        old = {key: None for key in self.p.SAFE_FIELDS}
        old.update(schema_version=contract.SCHEMA, sample_class=contract.SAMPLE,
            research_only=True, no_real_funds=True, no_automatic_promotion=True, no_automatic_economic_retry=True,
            mission_source=source, sop_source=source, template=source, review_consumer='TEST_ONLY')
        descriptors = {key: source for key in ('proposal_interface', 'material_contract', 'consumer_version')}
        skeletons = self.p.skeletons(self.F, old, {'TEST_MATERIAL': source}, 'b' * 64, 1, descriptors, source)
        self.intake = dict(schema_version='finite_native_intake_v1', not_authority=True,
            root=str(self.root), code_root=str(self.root), source_identity_status='INSTALLED_BYTES_VERIFIED',
            helper_sha256=self.h.PINS['intake_helper'], source_pins=self.pins, active_root_sha256='a' * 64,
            skeletons=skeletons, evidence=[dict(id='governance_candidates:1', role='governance_candidates', reference=source)])
        intake_ref = self.put(self.intake_path, self.intake)
        self.choices = dict(allocate=True, exclusive_new_reservation=True,
            policy_id='economic-loop-c01-finite-TEST-NOT-08', decision_id='TEST_DECISION', resource_id='TEST_RESOURCE',
            at_utc='2026-01-01T00:00:00+00:00', not_before='2026-01-01T00:00:00+00:00',
            expires_at='2099-01-01T00:00:00+00:00', resource_source_ids=['governance_candidates:1'],
            caps=dict(max_proposals=1, max_economic_executions=0, max_model_seconds=300,
                max_task_seconds=60, max_concurrent_executions=1, max_output_tokens_per_call=8192))
        choices_ref = self.put(self.intake_path.parent / 'choices.json', self.choices)
        capture = self.capture(self.h.read(self.root / choices_ref['path']), intake_ref['sha256'])
        values = self.p.fill(self.F, self.intake, self.choices)
        refs = {name: self.put(self.packed_path.parent / (name + '.json'), values[name]) for name in ('policy', 'resource')}
        values['decision']['resource_evidence'] = refs['resource']
        refs['decision'] = self.put(self.packed_path.parent / 'decision.json', values['decision'])
        refs['receiving'] = self.put(self.packed_path.parent / 'receiving.json', dict(
            schema_version='hermes_versioned_finite_receiving_v1', mission=self.F.MISSION, batch=self.F.BATCH,
            decision=refs['decision'], status='RECEIVED_NOT_ACCEPTANCE'))
        self.packed = dict(status='NATIVE_BODY_PACKED_NOT_SIGNED_NOT_REGISTERED',
            source_identity_status='INSTALLED_BYTES_VERIFIED', source_pins=self.pins,
            signed=False, registered=False, acceptance=False, intake=intake_ref,
            native_choices=choices_ref, native_capture=capture, **refs)
        self.put(self.packed_path, self.packed)
        self.held = False

        @contextlib.contextmanager
        def locks(paths):
            self.held = True
            try:
                yield lambda: self.assertTrue(self.held)
            finally:
                self.held = False

        self.site = types.SimpleNamespace(ROOT=self.root, LOCKS=[self.root / 'TEST_LOCK'], active_tasks=Mock(return_value=[]))
        self.fence = types.SimpleNamespace(existing_locks=locks)
        self.F.register = Mock(side_effect=self.register_result)
        self.F.verify_policy = Mock()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        for item in (patch.object(A, '__file__', str(adapter_path)),
                     patch.object(A, '_runtime', return_value=(self.h, self.p, self.F, self.R, self.pins)),
                     patch.object(A, '_module', side_effect=lambda path, pin: self.site if path.name == 'site_window_checked.py' else self.fence),
                     patch.object(self.p, 'current'), patch.dict(sys.modules, canonical_delivery_registry=self.R),
                     patch.object(socket, 'socket', side_effect=AssertionError('NO_NETWORK')),
                     patch.object(subprocess, 'run', side_effect=AssertionError('NO_SUBPROCESS'))):
            stack.enter_context(item)
        # Execute the original verifier function unchanged, with only I/O/crypto dependencies doubled.
        source_ast = ast.parse((R9 / 'hub-versioned-source/snapshot/10_scripts/research_proposal_interface.py').read_text())
        tree = ast.Module(body=[node for node in source_ast.body if isinstance(node, ast.FunctionDef)
                               and node.name == 'verify_registration_qualification'], type_ignores=[])
        namespace = dict(Path=Path, json=json, require=A.require, json_reference=lambda root, ref: self.obj(ref))
        exec(compile(tree, 'original_verify_registration_qualification', 'exec'), namespace)
        self.original_verify = namespace['verify_registration_qualification']

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else self.h.encoded(value))
        return self.h.reference(self.root, path)

    def obj(self, ref):
        return self.h.decode(self.h.checked_ref(self.root, ref))

    def identity(self, path, root_binding=None):
        digest = self.h.digest(self.h.read(path))
        return dict(manifest_path=str(path), manifest_sha256=digest, active_root_sha256=root_binding,
                    delivery_id=str(path), delivery_identity=self.h.digest((str(path) + digest).encode()))

    def accept(self, manifest, name, reviewed='2026-09-29T01:00:00+00:00'):
        identity = self.identity(manifest, 'a' * 64)
        signature_path = self.root / '15_hub_acceptance' / (identity['delivery_identity'] + '.' + name + '.json')
        signature = dict(**identity, decision='ACCEPTED_WITH_NOTES', reviewed_by='cloud-hub-01 / Hermes',
            reviewed_at=reviewed, signature='TEST_DOUBLE_NOT_AUTHORITY',
            p0_snapshot_sha256='0' * 64, p1_snapshot_sha256='1' * 64, p2_snapshot_sha256='2' * 64)
        self.put(signature_path, signature)
        row = dict(**identity, event_id=name, event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED',
            source='signed_hub_acceptance_v3', canonical_accepted=True, canonical_revalidation_required=False,
            acceptance_evidence_path=str(signature_path), acceptance_evidence_sha256=self.h.digest(self.h.read(signature_path)),
            canonical_decision=signature['decision'])
        row.update({key: signature[key] for key in ('reviewed_at', 'reviewed_by', 'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256')})
        self.put(self.ledger, self.ledger.read_bytes() + line(row))
        rows = self.h.decode(self.state.read_bytes())['deliveries']
        self.put(self.state, dict(deliveries=[x for x in rows if x['manifest_path'] != str(manifest)] + [row]))
        return signature_path, name

    def capture(self, choices_raw, intake_sha):
        folder = self.event / 'governance/capture'
        binding = dict(task_id=self.F.MISSION, source_id='existing-hermes-governance-acceptor',
                       authorization_ref='intake-sha256:' + intake_sha)
        execution = dict(raw_complete=True, native_exit_code=0, origin='observed_process',
                         reason='exited', error=None, wrapper_signal=None)
        result = self.h.encoded(dict(type='result', session_id='TEST_SESSION', exit_code=0, text=choices_raw.decode()))

        def part(name, raw):
            ref = self.put(folder / name, raw)
            return dict(file=name, sha256=ref['sha256'], bytes=len(raw))

        manifest = part('manifest.json', self.h.encoded(dict(schema='native-run/v1', mode='run', binding=binding)))
        part('execution.json', self.h.encoded(execution))
        receipt = dict(schema='native-run/v1', authority='capture_only_not_acceptance', binding=binding,
            execution=execution, manifest_sha256=manifest['sha256'], session_id='TEST_SESSION', result_available=True,
            raw=dict(stdout={**part('stdout.raw', result), 'issues': []}, stderr={**part('stderr.raw', b''), 'issues': []}),
            result_slice={**part('result.jsonl', result), 'stdout_byte_range': [0, len(result)]})
        ref = self.put(folder / 'receipt.json', receipt)
        return self.p.native_capture(self.root, folder / 'receipt.json', ref['sha256'], intake_sha, choices_raw, self.F.MISSION)

    def prepare(self):
        return A.prepare(self.root, self.out, self.packed_path, self.engineering)

    def register_result(self, root, bindings):
        self.assertTrue(self.held)
        self.assertEqual(set(bindings), {'decision', 'receiving', 'qualification'})
        q = self.obj(bindings['qualification'])
        self.assertEqual(set(q), self.h.BINDINGS | {'schema_version', 'policy_id', 'adapter_qualification'})
        self.original_verify(root, bindings['qualification'], expected=q)
        return dict(status='REGISTERED_READ_BACK_NOT_ACCEPTANCE', acceptance=False, economic_evidence=False)

    def ready(self):
        self.prepare()
        return self.accept(self.out / 'manifest.json', 'new-finite')

    def test_prepare_is_deterministic_no_old_identity_repair_and_request_contract(self):
        first = self.prepare()
        self.assertEqual(first, self.prepare())
        request = (self.out / 'request.txt').read_text()
        self.assertIn('"signature_path"', request)
        self.assertIn('"registry_event_id"', request)
        self.assertIn('do not re-run or re-accept unchanged R9', request)
        self.assertEqual(first['bindings']['a1_qualification'], self.obj(first['manifest'])['qualification_bindings']['a1_qualification'])
        self.assertFalse((self.out / 'registration').exists())
        self.F.register.assert_not_called()

    def test_register_original_consumer_schema_locks_and_same_input_replay(self):
        sig, event = self.ready()
        result = A.register(self.root, self.out / 'manifest.json', sig, event)
        self.assertFalse(result['acceptance'])
        self.assertEqual(A.register(self.root, self.out / 'manifest.json', sig, event), result)
        self.assertEqual(self.F.register.call_args_list[0], self.F.register.call_args_list[1])
        self.assertEqual(self.h.decode((self.out / 'registration/registered-receipt.json').read_bytes()), result)

    def test_pack_source_and_native_custody_fail_closed(self):
        for key, value in [('source_identity_status', 'STAGED_NOT_INSTALLED'), ('signed', True),
                           ('source_pins', {}), ('native_capture', {**self.packed['native_capture'], 'session_id': 'WRONG'})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.put(self.packed_path, {**self.packed, key: value})
                self.prepare()
        self.assertFalse(self.out.exists())

    def test_frozen_prepare_and_committed_replay_do_not_recheck_current_or_live_time(self):
        sig, event = self.ready()
        before = self.prepare()
        A.register(self.root, self.out / 'manifest.json', sig, event)
        self.p.current.reset_mock()
        self.p.current.side_effect = ValueError('TEST_CURRENT_REGISTRY_ADVANCED')
        self.put(self.root / '09_configs/research_programs_v1.json', {'current': 'TEST_LATER_POLICY'})
        policy = self.obj(self.packed['policy'])
        self.put(self.root / self.F.directory(policy) / 'publication.json', {'TEST_COMMITTED': True})
        self.site.active_tasks.side_effect = AssertionError('NO_LIVE_TASK_GATE_FOR_AUTHENTICATED_RECEIPT')
        validate = self.F.validate_policy

        def historical_only(policy, now):
            A.require(now == self.h.datetime.fromisoformat(policy['not_before']), 'TEST_EXPIRED_NOW')
            return validate(policy, now)

        self.F.validate_policy = historical_only
        self.assertEqual(self.prepare(), before)
        original = self.F.register.side_effect
        self.F.register.side_effect = lambda *args: {**original(*args), 'replay': True, 'registry_mutated': False}
        replay = A.register(self.root, self.out / 'manifest.json', sig, event)
        self.assertTrue(replay['replay'])
        self.F.verify_policy.assert_called_once_with(self.root, policy, {}, for_admission=False)
        self.p.current.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'TEST_EXPIRED_NOW'):
            A.prepare(self.root, self.event / 'fresh-output', self.packed_path, self.engineering)

    def test_resource_tamper_even_with_updated_hash_is_not_native_choice(self):
        resource = self.obj(self.packed['resource'])
        resource['no_refund'] = False
        self.packed['resource'] = self.put(self.root / self.packed['resource']['path'], resource)
        self.put(self.packed_path, self.packed)
        with self.assertRaisesRegex(ValueError, 'packed_body:'):
            self.prepare()

    def test_wrong_engineering_pins_and_installed_source_drift(self):
        code = self.root / '10_scripts' / next(iter(self.pins))
        original = code.read_bytes()
        code.write_bytes(b'DRIFT')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.prepare()
        code.write_bytes(original)
        eng = self.h.decode(self.engineering.read_bytes())
        eng['qualification_bindings']['source_pins'] = {}
        self.put(self.engineering, eng)
        self.accept(self.engineering, 'changed-engineering')
        with self.assertRaisesRegex(ValueError, 'engineering_scope'):
            self.prepare()

    def test_current_projection_cannot_replace_original_or_latest_event(self):
        sig, event = self.ready()
        original = self.ledger.read_bytes()
        rows = self.h.decode(self.state.read_bytes())['deliveries']
        row = next(x for x in rows if x['event_id'] == event)
        for ledger in (b'', original + line(row),
                       original + line({**row, 'event_id': 'later-revocation', 'canonical_accepted': False})):
            with self.subTest(ledger=ledger[-80:]), self.assertRaisesRegex(ValueError, 'exact_latest_event'):
                self.put(self.ledger, ledger)
                A._accepted(self.h, self.R, self.root, self.out / 'manifest.json', sig, event)
        self.F.register.assert_not_called()

    def test_invalid_signature_wrong_event_and_new_unconsumed_signature(self):
        sig, event = self.ready()
        self.R.acceptance_contract_errors.return_value = ['TEST_BAD_SIGNATURE']
        with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.R.acceptance_contract_errors.return_value = []
        with self.assertRaisesRegex(ValueError, 'event_id'):
            A.register(self.root, self.out / 'manifest.json', sig, 'wrong-event')
        value = self.h.decode(sig.read_bytes())
        value['reviewed_at'] = '2026-09-29T02:00:00+00:00'
        self.put(sig.with_name(value['delivery_identity'] + '.newer.json'), value)
        with self.assertRaisesRegex(ValueError, 'newer_or_ambiguous_signature'):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.F.register.assert_not_called()

    def test_long_registry_line_is_parsed_and_limits_fail_explicitly(self):
        sig, event = self.ready()
        original = self.ledger.read_bytes()
        padding = 'x' * 1740637
        long_row = dict(event_id='TEST_LONG_UNRELATED', manifest_path='/TEST_OTHER', notes=padding)
        self.put(self.ledger, line(long_row) + original)
        A._accepted(self.h, self.R, self.root, self.out / 'manifest.json', sig, event)
        long_row.update(manifest_path=str(self.out / 'manifest.json'), canonical_accepted=False)
        self.put(self.ledger, original + line(long_row))
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            A._accepted(self.h, self.R, self.root, self.out / 'manifest.json', sig, event)
        self.ledger.write_bytes(line({'notes': 'x' * 16777216}))
        with self.assertRaisesRegex(ValueError, 'ledger_bound'):
            A._accepted(self.h, self.R, self.root, self.out / 'manifest.json', sig, event)
        self.put(self.ledger, b'{"TEST_MALFORMED":' + padding.encode() + b'\n' + original)
        with self.assertRaises(json.JSONDecodeError):
            A._accepted(self.h, self.R, self.root, self.out / 'manifest.json', sig, event)
        self.F.register.assert_not_called()

    def test_active_tasks_and_replaced_lock_prevent_registration(self):
        sig, event = self.ready()
        self.site.active_tasks.return_value = ['TEST_ACTIVE']
        with self.assertRaisesRegex(ValueError, 'active_tasks'):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.site.active_tasks.return_value = []

        @contextlib.contextmanager
        def lost_lock(paths):
            self.held = True
            yield lambda: A.require(False, 'TEST_LOCK_REPLACED')

        self.fence.existing_locks = lost_lock
        with self.assertRaisesRegex(ValueError, 'TEST_LOCK_REPLACED'):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.F.register.assert_not_called()

    def test_source_changes_after_prepare_and_partial_write_preserve_attempt(self):
        sig, event = self.ready()
        freeze = A._freeze

        def disk_full(h, root, path, value):
            if path.name == 'registered-receipt.json':
                raise OSError('TEST_DISK_FULL')
            return freeze(h, root, path, value)

        with patch.object(A, '_freeze', side_effect=disk_full), self.assertRaisesRegex(OSError, 'TEST_DISK_FULL'):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.assertTrue((self.out / 'registration/registration-attempt.json').exists())
        self.assertEqual(self.F.register.call_count, 1)
        self.put(self.root / self.packed['native_choices']['path'], {'allocate': False})
        with self.assertRaises(ValueError):
            A.register(self.root, self.out / 'manifest.json', sig, event)
        self.assertEqual(self.F.register.call_count, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
