"""Synthetic fixtures only. No production root, SSH, systemd or model calls."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualification_adapter34 as Q
import research_settlement_relay_r37 as R


class ReceivingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='synthetic-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.patches = []
        self.replace(R, 'ROOT', self.root)
        self.root.joinpath(R.STATE).mkdir(parents=True, mode=0o700)
        self.policy = dict(policy_id='synthetic-policy', finite_allocation=dict(
            schema_version='research_finite_allocation_v1', decision_id='synthetic-decision', resource_id='synthetic-resource'),
            budget=dict(max_proposals=2, max_economic_executions=1))
        policy_ref = self.save('11_packages/research_supply/synthetic-policy/policy.json', self.policy)
        original_decision = self.save('11_packages/research_supply/synthetic-policy/requests/001/decision.json',
                                      dict(status='PROPOSAL_REJECTED'))
        stable = dict(schema_version='research_settlement_event_v1', policy=policy_ref,
                      allocation=self.policy['finite_allocation'], kind='FINITE_ALLOCATION_SETTLED')
        self.event = dict(stable, decisions=[original_decision], event_id=R.sha(R.encoded(stable)))
        self.original = self.root / R.STATE / self.event['event_id']
        self.original.mkdir(mode=0o700)
        event_ref = self.save(str((self.original / 'event.json').relative_to(self.root)), self.event)
        self.old_received = dict(event_id=self.event['event_id'], trigger='NATURAL_OBSERVER',
            received_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            config_sha256='f' * 64, economic_allocation=False, receiver='observer_candidate_bridge')
        received_ref = self.save(str((self.original / 'received.json').relative_to(self.root)), self.old_received)
        self.original_bytes = {name: R.raw(self.original / name) for name in ('event.json', 'received.json')}
        self.directory = self.original / 'repairs' / R.CONTINUATION
        self.refs = {}
        for key in ('runner', 'relay', 'choices_contract', 'operating_resource_guard', 'operating_resource_revision',
                    'release', 'policy_template', 'evidence_index', 'research_feedback',
                    'governance_invocation', 'acceptor_invocation'):
            self.refs[key] = self.save('04_reports/' + key + '.json', dict(synthetic=key))
        self.refs['relay'] = self.save(R.R34+'relay-continuation-r37/research_settlement_relay_r37.py',
                                       dict(synthetic='relay'))
        for key, filename in (('intake_helper', 'prepare_native_intake34.py'),
                              ('qualification_adapter', 'qualification_adapter34.py'),
                              ('source_factory', 'installed_sources34.py')):
            self.refs[key] = self.save(R.R34 + filename, dict(synthetic=key))
        self.replace(R, 'ADAPTER_PIN', self.refs['qualification_adapter']['sha256'])
        self.replace(R, 'FACTORY_PIN', self.refs['source_factory']['sha256'])
        self.replace(R, '__file__', str(self.root / self.refs['relay']['path']))
        self.mode = dict(schema_version=R.CONTINUATION_SCHEMA, context_name=R.CONTINUATION,
                         original_event=event_ref, original_received=received_ref)
        self.snapshot = dict(schema_version='research_settlement_receiver_v1', enabled=True,
            **{k:v for k,v in self.refs.items() if k not in ('source_factory', 'operating_resource_revision')},
            receiving_continuation=self.mode, eligible_predecessors=[policy_ref], include_registered_descendants=False,
            max_events=2, authorization=dict(native_max_calls=6, automatic_paid_retries=0),
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            reports='04_reports/synthetic-events', repair_instructions=[],
            pinned_inputs=[v for k,v in self.refs.items() if k != 'operating_resource_revision'])
        snapshot_ref = self.save('04_reports/receiver-config-snapshot.json', self.snapshot)
        self.pins = {'research_development_finite_allocation.py': R.FINITE_PIN}
        self.refs['a1_qualification'] = self.save('04_reports/a1.json', Q.engineering_projection(self.refs['release'], self.pins))
        self.interfaces = dict(source_manifest=self.refs['release'], **{k:self.refs[k] for k in (
            'intake_helper', 'qualification_adapter', 'source_factory', 'a1_qualification', 'policy_template')})
        preimage = self.save(R.R34+'relay-continuation-r37/research_settlement_relay.readonly.py',
                             (HERE/'research_settlement_relay.readonly.py').read_bytes())
        self.manifest = dict(registry_role='CURRENT_FROZEN_DELIVERY',
            finite_receiver_source_binding_v2=self.interfaces,
            receiver_runtime_installation=dict(relay=dict(source=self.refs['relay'], destination=R.INSTALLED_RELAY,
                sha256=self.refs['relay']['sha256'], preimage=preimage)),
            settlement_receiving_continuation_v1=dict(self.mode, receiver_config=snapshot_ref),
            files=[snapshot_ref, event_ref, received_ref, preimage,
                   *[v for k,v in self.refs.items() if k != 'operating_resource_revision']])
        self.resource_body = dict(configuration=snapshot_ref, expires_at=self.snapshot['expires_at'],
                                  source_manifest=self.refs['release'], economic_allocation=False)
        self.freeze_manifest()
        self.h = types.SimpleNamespace(read=R.raw, decode=R.decode, checked_ref=R.checked,
            reference=R.reference, datetime=datetime)
        self.registry = types.SimpleNamespace(root_sha256=lambda:'0'*64,
            acceptance_contract_errors=lambda sig: [] if sig.get('synthetic_signature_valid') is True else ['refused'],
            manifest_identity=lambda path, root_binding: dict(manifest_path=str(path),
                manifest_sha256=R.sha(R.raw(path)), delivery_identity='synthetic-receiver'))
        self.signature_path = self.root / '15_hub_acceptance/synthetic-receiver.1.json'
        self.sign_fixture()
        identity = types.SimpleNamespace(original=lambda _: (self.h, types.SimpleNamespace(_accepted=Mock())),
                                         authority_registry=lambda *_:self.registry)
        self.adapter = types.SimpleNamespace(_module=Mock(return_value=identity),
            IDENTITY_PATH=Q.IDENTITY_PATH, IDENTITY_SHA=Q.IDENTITY_SHA, AUTHORITY_PINS=Q.AUTHORITY_PINS,
            _accepted=Q._accepted, engineering_projection=Q.engineering_projection)
        self.F = types.SimpleNamespace(settled_predecessor=Mock())
        self.source_proof = dict(source_manifest=self.refs['release'], signature=dict(path='synthetic-source-signature', sha256='1'*64),
            source_pins=self.pins, registry_event_id='synthetic-source-event', registry_event_sha256='2'*64,
            active_root_sha256='0'*64, candidate_independently_accepted=False, resource_reset=False)
        self.factory = types.SimpleNamespace(installed=Mock(return_value=(self.F, self.source_proof)), recheck=Mock())
        self.guard = types.SimpleNamespace(validate=Mock(), receiving_window=Mock())
        self.helper = types.SimpleNamespace(INSTALLED_SOURCES34_SHA256=R.FACTORY_PIN)
        self.module_calls = []

        def module(root, ref, name):
            R.checked(root, ref)
            self.module_calls.append(name)
            return {'_relay37_original_adapter':self.adapter, '_relay37_source_factory':self.factory,
                    '_relay37_intake_helper':self.helper, '_relay37_resource_guard':self.guard}[name]

        self.replace(R, 'pinned_module', side_effect=module)
        self.runner = Mock(return_value=types.SimpleNamespace(returncode=0, stdout='', stderr=''))
        self.replace(sys, 'modules', dict(sys.modules))
        sys.modules.pop('research_development_finite_allocation', None)
        self.program = self.save('11_packages/program/program.json', dict(program_id='synthetic-program'))
        publication = dict(program=self.program)
        folder = self.root / '11_packages/research_supply/synthetic-policy/requests/001/corrections/layout-v1' / ('a'*64)
        self.save(str((folder/'publication.json').relative_to(self.root)), publication)
        decision = dict(status='PROGRAM_PUBLISHED', program=publication)
        self.save(str((folder/'decision.json').relative_to(self.root)), decision)
        self.rows = [dict(sequence=1, directory=folder, decision=decision)]
        supply = types.SimpleNamespace(rounds_at=Mock(return_value=self.rows))
        sys.modules['research_development_supply'] = supply
        self.save('09_configs/research_programs_v1.json', dict(development_supply=dict(enabled=True, **policy_ref)))
        self.save('14_ledgers/research_development_supply_state.json', dict(policy_id='synthetic-policy',
            status='WAIT_BOUNDED_ALLOCATION_REVIEW', programs_published=1))
        self.save('14_ledgers/research_program_state.json', dict(programs=[dict(status='BUDGET_COMPLETE')]))
        self.replace(R, 'program_status', return_value='BUDGET_COMPLETE')

    def replace(self, obj, key, value=None, **kwargs):
        p = patch.object(obj, key, **kwargs) if kwargs else patch.object(obj, key, value)
        p.start()
        self.addCleanup(p.stop)
        return p

    def save(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else R.encoded(value))
        return R.reference(self.root, path)

    def freeze_manifest(self, *, refresh_bindings=True):
        if refresh_bindings:
            self.resource_body.update(configuration=self.manifest['settlement_receiving_continuation_v1']['receiver_config'],
                                      expires_at=self.snapshot['expires_at'])
            self.manifest['receiver_operating_config'] = copy.deepcopy(self.snapshot)
            self.manifest['receiver_operating_resource'] = copy.deepcopy(self.resource_body)
        manifest_ref = self.save('04_reports/receiver-manifest.json', self.manifest)
        revision_ref = self.save(R.STATE+'/resource-revisions/synthetic-revision.json',
            dict(self.resource_body, schema_version='receiver_source_continuation_resource_v1', manifest=manifest_ref))
        self.refs['operating_resource_revision'] = revision_ref
        self.config = dict(copy.deepcopy(self.snapshot), engineering_manifest=manifest_ref,
                           operating_resource_revision=revision_ref,
                           pinned_inputs=copy.deepcopy(self.snapshot['pinned_inputs']) + [manifest_ref, revision_ref])
        self.save(R.CONFIG, self.config)

    def sign_fixture(self, valid=True):
        identity = dict(manifest_path=str(self.root / '04_reports/receiver-manifest.json'),
            manifest_sha256=R.sha(R.raw(self.root / '04_reports/receiver-manifest.json')), delivery_identity='synthetic-receiver')
        sig = dict(identity, active_root_sha256='0'*64, reviewed_by='cloud-hub-01 / Hermes',
            reviewed_at='2026-09-30T00:00:00+00:00', decision='ACCEPT', synthetic_signature_valid=valid,
            p0_snapshot_sha256='3'*64, p1_snapshot_sha256='4'*64, p2_snapshot_sha256='5'*64)
        sig_ref = self.save(str(self.signature_path.relative_to(self.root)), sig)
        row = dict(identity, **{k:sig[k] for k in ('reviewed_by', 'reviewed_at', 'p0_snapshot_sha256',
            'p1_snapshot_sha256', 'p2_snapshot_sha256')}, event_id='synthetic-receiver-event',
            event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED', source='signed_hub_acceptance_v3',
            canonical_accepted=True, canonical_revalidation_required=False, canonical_decision=sig['decision'],
            acceptance_evidence_path=str(self.signature_path), acceptance_evidence_sha256=sig_ref['sha256'])
        self.row = row
        self.save('14_ledgers/canonical_delivery_registry_state.json', dict(deliveries=[row]))
        self.save('14_ledgers/canonical_delivery_registry.jsonl', R.encoded(row).replace(b'\n', b' ') + b'\n')

    def receive(self):
        return R.reconcile(self.root, runner=self.runner)

    def assert_old_unchanged(self):
        for name, expected in self.original_bytes.items():
            self.assertEqual(R.raw(self.original/name), expected)
        for name in ('config.json', 'launch-intent.json', 'completion.json'):
            self.assertFalse((self.original/name).exists())

    def freeze_snapshot(self):
        ref = self.save('04_reports/receiver-config-snapshot.json', self.snapshot)
        self.manifest['settlement_receiving_continuation_v1']['receiver_config'] = ref
        self.manifest['files'][0] = ref
        self.freeze_manifest()
        self.sign_fixture()

    def replace_revision(self, revision):
        old_ref = self.config['operating_resource_revision']
        new_ref = self.save(old_ref['path'], revision)
        self.config['operating_resource_revision'] = new_ref
        self.config['pinned_inputs'][-1] = new_ref
        self.save(R.CONFIG, self.config)

    def assert_no_source_or_resource_execution(self):
        self.assertTrue({'_relay37_source_factory', '_relay37_intake_helper',
                         '_relay37_resource_guard'}.isdisjoint(self.module_calls))
        self.factory.installed.assert_not_called()
        self.guard.validate.assert_not_called()
        self.guard.receiving_window.assert_not_called()
        self.runner.assert_not_called()
        self.assertFalse(self.directory.exists())

    def test_new_context_exact_config_original_event_and_native_inventory_location(self):
        result = self.receive()
        self.assertTrue(result['launched'])
        self.assertEqual(result['event_id'], self.event['event_id'])
        self.assertEqual(R.decode(R.raw(self.directory/'config.json')), self.config)
        proof = R.decode(R.raw(self.directory/'provenance.json'))
        self.assertEqual(proof['receiving_time_semantics'], 'NEW_RECEIVING_NOT_HISTORICAL')
        self.assertNotEqual(proof['received_at'], self.old_received['received_at'])
        self.assertEqual(proof['historical_config_sha256'], self.old_received['config_sha256'])
        self.assertFalse(proof['new_logical_event'])
        self.assertFalse(proof['resource_grant'])
        args = self.runner.call_args.args[0]
        self.assertEqual(args[args.index('--event')+1], str(self.original/'event.json'))
        self.assertEqual(args[args.index('--config')+1], str(self.directory/'config.json'))
        self.assertIn('--receiving-continuation', args)
        intent = self.directory/'native-attempts/governance/launch-intent.json'
        R.freeze(intent, dict(synthetic=True))
        self.assertIn(intent, list((self.root/R.STATE).glob('*/repairs/*/native-attempts/*/launch-intent.json')))
        self.assertFalse(self.receive()['launched'])
        self.assert_old_unchanged()

    def test_draft_receiver_fails_before_source_guard_or_submission(self):
        self.sign_fixture(valid=False)
        with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
            self.receive()
        self.factory.installed.assert_not_called()
        self.guard.validate.assert_not_called()
        self.runner.assert_not_called()
        self.assertFalse(self.directory.exists())
        self.assert_no_source_or_resource_execution()

    def test_signed_snapshot_mismatch_does_not_install_source(self):
        self.config['expires_at'] = (datetime.now(timezone.utc)+timedelta(days=5)).isoformat()
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'signed_receiver_actual_config'):
            self.receive()
        self.factory.installed.assert_not_called()

    def test_receiver_latest_registry_must_match_signature(self):
        later = dict(self.row, event_id='later', status='REVOKED')
        self.save('14_ledgers/canonical_delivery_registry.jsonl',
            R.encoded(self.row).replace(b'\n', b' ')+b'\n'+R.encoded(later).replace(b'\n', b' ')+b'\n')
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            self.receive()
        self.factory.installed.assert_not_called()

    def test_same_status_but_wrong_registry_signature_binding_rejected(self):
        self.row['acceptance_evidence_sha256'] = '9'*64
        self.save('14_ledgers/canonical_delivery_registry_state.json', dict(deliveries=[self.row]))
        with self.assertRaisesRegex(ValueError, 'event_signature'):
            self.receive()

    def test_unsigned_source_is_not_ready(self):
        self.factory.installed.side_effect = ValueError('synthetic_source_original_signature_refused')
        with self.assertRaisesRegex(ValueError, 'source_original_signature_refused'):
            self.receive()
        self.runner.assert_not_called()

    def test_old_config_or_intent_or_native_attempt_precludes_continuation(self):
        for name in ('config.json', 'launch-intent.json', 'registration-intent.json', 'completion.json'):
            with self.subTest(name=name):
                self.save(str((self.original/name).relative_to(self.root)), {})
                with self.assertRaisesRegex(ValueError, 'continuation_prelaunch_only'):
                    self.receive()
                (self.original/name).unlink()
        (self.original/'native-attempts').mkdir()
        with self.assertRaisesRegex(ValueError, 'continuation_prelaunch_only'):
            self.receive()

    def test_symlink_context_rejected(self):
        self.directory.parent.mkdir()
        target = self.root/'synthetic-other'
        target.mkdir()
        self.directory.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'continuation_physical_directory'):
            self.receive()

    def test_parent_escape_reference_rejected(self):
        self.config['receiving_continuation']['original_event']['path'] = '../event.json'
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'path_scope'):
            self.receive()

    def test_expiry_does_not_extend_or_dispatch(self):
        self.snapshot['expires_at'] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        self.manifest['settlement_receiving_continuation_v1']['receiver_config'] = self.save(
            '04_reports/receiver-config-snapshot.json', self.snapshot)
        self.manifest['files'][0] = self.manifest['settlement_receiving_continuation_v1']['receiver_config']
        self.freeze_manifest()
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'continuation_receiver_window'):
            self.receive()
        self.runner.assert_not_called()

    def test_exhausted_guard_and_missing_new_receiving_hook_fail_closed(self):
        self.guard.validate.side_effect = ValueError('synthetic_current61_equals_6_exhausted')
        with self.assertRaisesRegex(ValueError, 'exhausted'):
            self.receive()
        self.guard.validate.side_effect = None
        del self.guard.receiving_window
        with self.assertRaisesRegex(ValueError, 'separate_receiving_resource_gate_required'):
            self.receive()
        self.runner.assert_not_called()

    def test_legacy_received_inventory_not_ignored_by_resource_gate(self):
        for name in ('b'*64, 'c'*64):
            self.save(R.STATE+'/'+name+'/received.json', dict(event_id=name, synthetic=True))
        def deny(root, directory, config, proof):
            self.assertEqual(len(list((root/R.STATE).glob('*/received.json'))), 3)
            self.assertFalse(proof['new_logical_event'])
            raise ValueError('synthetic_receiver_upper_requires_separate_authority')
        self.guard.receiving_window.side_effect = deny
        with self.assertRaisesRegex(ValueError, 'separate_authority'):
            self.receive()
        self.runner.assert_not_called()
        self.assertFalse((self.directory/'launch-intent.json').exists())

    def test_f_settled_predecessor_failure_stops_without_layout_invention(self):
        self.F.settled_predecessor.side_effect = ValueError('synthetic_unsettled_custody')
        with self.assertRaisesRegex(ValueError, 'unsettled_custody'):
            self.receive()
        self.runner.assert_not_called()

    def test_projected_terminal_never_substitutes_original_program_runtime(self):
        R.program_status.return_value = 'ACTIVE'
        with self.assertRaisesRegex(ValueError, 'effective_program_terminal'):
            self.receive()
        self.F.settled_predecessor.assert_called_once()
        self.runner.assert_not_called()

    def test_real_effective_decision_readback_binds_program_publication(self):
        self.rows[0]['decision'] = dict(status='PROPOSAL_REJECTED')
        with self.assertRaisesRegex(ValueError, 'effective_round_readback'):
            self.receive()

    def test_repeat_and_restart_keep_same_custody_and_never_resubmit(self):
        self.receive()
        first = R.raw(self.directory/'provenance.json')
        for _ in range(3):
            result = self.receive()
            self.assertFalse(result['launched'])
            self.assertEqual(R.raw(self.directory/'provenance.json'), first)
        self.assertEqual(self.runner.call_count, 1)
        self.assert_old_unchanged()

    def test_failed_unknown_and_crash_after_intent_never_auto_resubmit(self):
        for failure in (subprocess.TimeoutExpired('synthetic', 20), OSError('synthetic-io')):
            self.runner.side_effect = failure
            result = self.receive()
            self.assertEqual(result['status'], 'SUBMISSION_UNKNOWN')
            self.assertFalse(self.receive()['launched'])
            break
        self.assertEqual(self.runner.call_count, 1)

    def test_oserror_is_unknown_and_no_repeat(self):
        self.runner.side_effect = OSError('synthetic-oserror')
        self.assertEqual(self.receive()['status'], 'SUBMISSION_UNKNOWN')
        self.receive()
        self.assertEqual(self.runner.call_count, 1)

    def test_crash_between_intent_and_submission_is_not_permission_to_repeat(self):
        self.runner.side_effect = KeyboardInterrupt('synthetic-process-crash')
        with self.assertRaises(KeyboardInterrupt):
            self.receive()
        self.assertTrue((self.directory/'launch-intent.json').exists())
        self.assertFalse((self.directory/'submission.json').exists())
        self.runner.side_effect = None
        self.assertFalse(self.receive()['launched'])
        self.assertEqual(self.runner.call_count, 1)

    def test_wrong_receiving_name_rejected_without_arbitrary_directories(self):
        self.config['receiving_continuation']['context_name'] = 'free-extra-budget'
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'continuation_fields'):
            self.receive()

    def test_changed_source_closure_is_refused(self):
        self.source_proof['source_pins']['research_development_finite_allocation.py'] = '9'*64
        with self.assertRaisesRegex(ValueError, 'required_r35_settled_predecessor'):
            self.receive()

    def test_repeat_after_pointer_switch_needs_only_custody_not_new_admission(self):
        self.receive()
        self.F.settled_predecessor.side_effect = ValueError('synthetic_pointer_advanced')
        self.guard.validate.side_effect = ValueError('synthetic_window_ended')
        self.assertFalse(self.receive()['launched'])
        R.continuation_context(self.root, self.config, self.directory/'provenance.json',
                               for_admission=False, require_intent=True)

    def test_legacy_receipt_without_config_cannot_backfill_current_config(self):
        config = copy.deepcopy(self.config)
        del config['receiving_continuation']
        self.save(R.CONFIG, config)
        with patch.object(R, 'event', return_value=self.event):
            result = self.receive()
        self.assertEqual(result['status'], 'WAIT_VERSIONED_RECEIVING_CONTINUATION')
        self.assert_old_unchanged()
        self.runner.assert_not_called()

    def test_signed_snapshot_cannot_add_an_ignored_extra_runtime_field(self):
        self.config['unreviewed_hook'] = 'synthetic'
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'signed_receiver_actual_config'):
            self.receive()

    def test_loaded_closure_recheck_never_reinstalls_factory(self):
        identity = self.adapter._module.return_value
        reader = types.SimpleNamespace(_accepted=Mock(return_value=(self.source_proof['signature'],
            R.encoded(dict(event_id='synthetic-source-event')))))
        identity.original = lambda _: (self.h, reader)
        identity.install_loader = Mock()
        self.factory.source_scope = Mock(return_value=(self.pins, {}))
        self.factory.provenance = Mock(return_value=self.source_proof)
        sys.modules['research_development_finite_allocation'] = self.F
        self.assertTrue(self.receive()['launched'])
        identity.install_loader.assert_called()
        self.factory.recheck.assert_called()
        self.factory.installed.assert_not_called()

    def test_partial_original_finder_reuse_must_pass_original_loader_check(self):
        identity = self.adapter._module.return_value
        identity.original = lambda _: (self.h, types.SimpleNamespace(_accepted=Mock(return_value=(
            self.source_proof['signature'], R.encoded(dict(event_id='synthetic-source-event'))))))
        identity.install_loader = Mock(side_effect=ValueError('synthetic_unverified_partial_finder'))
        self.factory.source_scope = Mock(return_value=(self.pins, {}))
        self.factory.provenance = Mock(return_value=self.source_proof)
        with patch.object(sys, 'meta_path', [types.SimpleNamespace(root=self.root), *sys.meta_path]):
            with self.assertRaisesRegex(ValueError, 'unverified_partial_finder'):
                self.receive()
        self.factory.installed.assert_not_called()
        self.runner.assert_not_called()

    def test_latest_signature_inventory_rejects_newer_same_identity(self):
        sig = R.decode(R.raw(self.signature_path))
        sig['reviewed_at'] = '2026-10-01T00:00:00+00:00'
        self.save('15_hub_acceptance/synthetic-receiver.2.json', sig)
        with self.assertRaisesRegex(ValueError, 'newer_or_ambiguous_signature'):
            self.receive()

    def test_nonzero_submission_is_preserved(self):
        self.runner.return_value.returncode = 1
        self.assertEqual(self.receive()['status'], 'SUBMISSION_FAILED')
        self.receive()
        self.assertEqual(self.runner.call_count, 1)

    def test_completed_result_needs_exact_provenance_not_status_only(self):
        self.receive()
        R.freeze(self.directory/'completion.json', dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER',
            receiving_continuation=R.reference(self.root, self.directory/'provenance.json')))
        self.assertFalse(self.receive()['launched'])
        (self.directory/'completion.json').write_bytes(R.encoded(dict(status='REGISTERED_AWAITING_ORIGINAL_OBSERVER',
            receiving_continuation=dict(path='wrong', sha256='0'*64))))
        with self.assertRaisesRegex(ValueError, 'receiving_completion_binding'):
            self.receive()

    def test_partial_custody_restart_config_only_is_same_new_context(self):
        self.directory.mkdir(parents=True, mode=0o700)
        self.directory.parent.chmod(0o700)
        R.freeze(self.directory/'config.json', self.config)
        self.assertTrue(self.receive()['launched'])
        self.assert_old_unchanged()

    def test_partial_custody_restart_provenance_without_receipt_uses_same_time(self):
        self.receive()
        (self.directory/'launch-intent.json').unlink()
        (self.directory/'submission.json').unlink()
        (self.directory/'received.json').unlink()
        provenance = R.raw(self.directory/'provenance.json')
        self.runner.reset_mock()
        self.assertTrue(self.receive()['launched'])
        self.assertEqual(R.raw(self.directory/'provenance.json'), provenance)

    def test_legacy_missing_config_recovery_does_not_read_current_as_history(self):
        result = R.recover_wrapper(self.root, self.original, self.runner)
        self.assertEqual(result['status'], 'WAIT_VERSIONED_RECEIVING_CONTINUATION')
        self.runner.assert_not_called()

    def test_changed_frozen_config_and_origin_rejected_on_repeat(self):
        self.receive()
        (self.directory/'config.json').write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError, 'immutable_conflict'):
            self.receive()

    def test_duplicate_json_keys_and_nonfinite_rejected(self):
        for data in (b'{"a":1,"a":2}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                R.decode(data)

    def test_baseline_sha_and_one_reconcile_no_main_or_paid_launch_api(self):
        self.assertEqual(R.sha((HERE/'research_settlement_relay.readonly.py').read_bytes()), R.BASE_RELAY_SHA256)
        tree = ast.parse((HERE/'research_settlement_relay_r37.py').read_bytes())
        self.assertEqual(sum(isinstance(n, ast.FunctionDef) and n.name == 'reconcile' for n in tree.body), 1)
        added = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {
            'receiving_authority', 'settled_evidence', 'receiving_window', 'continuation_context', 'continuation_pending'}]
        names = {n.func.attr for f in added for n in ast.walk(f) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute)}
        self.assertTrue({'register', 'reserve', 'publish_transaction'}.isdisjoint(names))

    def test_immutable_original_helpers_reused_without_reimplementation(self):
        original = ast.parse((HERE/'research_settlement_relay.readonly.py').read_bytes())
        candidate = ast.parse((HERE/'research_settlement_relay_r37.py').read_bytes())
        def functions(tree):
            return {n.name:ast.dump(n) for n in tree.body if isinstance(n, ast.FunctionDef)}
        before, after = functions(original), functions(candidate)
        changed = {'recover_wrapper', 'validate_config', 'event', 'reconcile'}
        self.assertEqual({k for k in before if before[k] != after[k]}, changed)

    def test_old_receipt_hash_mutation_cannot_be_promoted_into_new_provenance(self):
        self.receive()
        self.old_received['config_sha256'] = '0'*64
        self.save(str((self.original/'received.json').relative_to(self.root)), self.old_received)
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.receive()

    def test_duplicate_signed_file_entry_rejected_before_source(self):
        self.manifest['files'].append(copy.deepcopy(self.manifest['files'][0]))
        self.freeze_manifest()
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'signed_receiver_file'):
            self.receive()
        self.factory.installed.assert_not_called()

    def test_acyclic_snapshot_and_last_revision_binding_exact_two_refs(self):
        snapshot_ref = self.manifest['settlement_receiving_continuation_v1']['receiver_config']
        snapshot_raw = R.checked(self.root, snapshot_ref)
        manifest_ref = self.config['engineering_manifest']
        revision_ref = self.config['operating_resource_revision']
        revision = R.decode(R.checked(self.root, revision_ref))
        self.assertNotIn('engineering_manifest', self.snapshot)
        self.assertNotIn('operating_resource_revision', self.snapshot)
        self.assertEqual(R.encoded(self.manifest['receiver_operating_config']), snapshot_raw)
        self.assertEqual(self.manifest['receiver_operating_resource'],
            {k:v for k,v in revision.items() if k not in ('schema_version', 'manifest')})
        self.assertEqual(revision['manifest'], manifest_ref)
        self.assertEqual(revision['configuration'], snapshot_ref)
        self.assertEqual(self.config['pinned_inputs'], self.snapshot['pinned_inputs'] + [manifest_ref, revision_ref])
        projected = {k:v for k,v in self.config.items() if k not in ('engineering_manifest', 'operating_resource_revision')}
        projected['pinned_inputs'] = projected['pinned_inputs'][:-2]
        self.assertEqual(R.encoded(projected), snapshot_raw)
        self.assertTrue({manifest_ref['path'], revision_ref['path']}.isdisjoint(
            row['path'] for row in self.manifest['files']))
        self.assertTrue(self.receive()['launched'])
        R.continuation_context(self.root, self.config, self.directory/'provenance.json',
                               for_admission=False, require_intent=True)
        self.assert_old_unchanged()

    def test_snapshot_rejects_either_late_bound_field(self):
        original = copy.deepcopy(self.snapshot)
        for key in ('engineering_manifest', 'operating_resource_revision'):
            with self.subTest(key=key):
                self.snapshot = dict(copy.deepcopy(original), **{key:self.config[key]})
                self.freeze_snapshot()
                with self.assertRaisesRegex(ValueError, 'acyclic_receiver_snapshot'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_snapshot_rejects_late_bound_pin_paths_even_with_different_hash(self):
        original = copy.deepcopy(self.snapshot)
        for key in ('engineering_manifest', 'operating_resource_revision'):
            with self.subTest(key=key):
                self.snapshot = copy.deepcopy(original)
                self.snapshot['pinned_inputs'].append(dict(self.config[key], sha256='9'*64))
                self.freeze_snapshot()
                with self.assertRaisesRegex(ValueError, 'acyclic_receiver_snapshot'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_manifest_operating_config_must_equal_snapshot_not_partial_projection(self):
        self.manifest['receiver_operating_config']['max_events'] += 1
        self.freeze_manifest(refresh_bindings=False)
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'signed_receiver_operating_config'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_manifest_operating_config_cannot_contain_late_bound_refs(self):
        original = copy.deepcopy(self.snapshot)
        for key in ('engineering_manifest', 'operating_resource_revision'):
            with self.subTest(key=key):
                self.manifest['receiver_operating_config'] = dict(copy.deepcopy(original), **{key:self.config[key]})
                self.freeze_manifest(refresh_bindings=False)
                self.sign_fixture()
                with self.assertRaisesRegex(ValueError, 'signed_receiver_operating_config'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_actual_pin_suffix_is_exact_once_in_order_with_unchanged_prefix(self):
        original = copy.deepcopy(self.config)
        pins = original['pinned_inputs']
        cases = [pins[:-1], pins[:-2] + pins[-2:][::-1], pins + [pins[-1]],
                 pins[1:] + [pins[0]], pins[:-2] + [dict(pins[-2], sha256='9'*64), pins[-1]]]
        for changed in cases:
            with self.subTest(pins=changed):
                self.config = dict(copy.deepcopy(original), pinned_inputs=changed)
                self.save(R.CONFIG, self.config)
                with self.assertRaisesRegex(ValueError, 'signed_receiver_actual_config'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_snapshot_actual_and_manifest_keep_json_value_types(self):
        self.snapshot['authorization']['automatic_paid_retries'] = 0
        self.freeze_snapshot()
        self.config['authorization']['automatic_paid_retries'] = False
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'signed_receiver_actual_config'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_resource_body_change_cannot_be_rebound_by_only_actual_ref(self):
        revision = R.decode(R.checked(self.root, self.config['operating_resource_revision']))
        revision['economic_allocation'] = True
        self.replace_revision(revision)
        with self.assertRaisesRegex(ValueError, 'signed_receiver_resource_body'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_resource_schema_and_manifest_are_not_ignored_by_body_projection(self):
        original = R.decode(R.checked(self.root, self.config['operating_resource_revision']))
        for key, value in (('schema_version', 'unreviewed_schema'),
                           ('manifest', dict(self.config['engineering_manifest'], sha256='9'*64))):
            with self.subTest(key=key):
                revision = dict(original, **{key:value})
                self.replace_revision(revision)
                with self.assertRaisesRegex(ValueError, 'receiver_revision_manifest_binding'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_signed_resource_configuration_source_and_expiry_bind_snapshot(self):
        original = copy.deepcopy(self.resource_body)
        for key, value in (('configuration', dict(original['configuration'], sha256='9'*64)),
                           ('source_manifest', dict(original['source_manifest'], sha256='9'*64)),
                           ('expires_at', (datetime.now(timezone.utc)+timedelta(days=1)).isoformat())):
            with self.subTest(key=key):
                self.resource_body = dict(original, **{key:value})
                self.manifest['receiver_operating_resource'] = copy.deepcopy(self.resource_body)
                self.freeze_manifest(refresh_bindings=False)
                self.sign_fixture()
                with self.assertRaisesRegex(ValueError, 'receiver_revision_config_binding'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_unbound_resource_extra_field_is_not_ignored(self):
        revision = R.decode(R.checked(self.root, self.config['operating_resource_revision']))
        revision['unreviewed_hook'] = 'synthetic'
        self.replace_revision(revision)
        with self.assertRaisesRegex(ValueError, 'signed_receiver_resource_body'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_resource_revision_hash_mismatch_refuses_source_helper_and_guard(self):
        self.save(self.config['operating_resource_revision']['path'], b'{}\n')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_new_resource_ref_is_bound_by_context_config_and_provenance_hash(self):
        self.receive()
        proof = R.raw(self.directory/'provenance.json')
        config = copy.deepcopy(self.config)
        config['operating_resource_revision']['sha256'] = '9'*64
        config['pinned_inputs'][-1] = config['operating_resource_revision']
        with self.assertRaisesRegex(ValueError, 'hash:'):
            R.continuation_context(self.root, config, self.directory/'provenance.json', for_admission=False)
        self.assertEqual(R.raw(self.directory/'provenance.json'), proof)
        self.assertEqual(self.runner.call_count, 1)
        self.assert_old_unchanged()

    def test_context_rejects_noncanonical_config_even_if_provenance_hash_updated(self):
        self.receive()
        raw_config = R.encoded(self.config) + b'\n'
        (self.directory/'config.json').write_bytes(raw_config)
        proof = R.decode(R.raw(self.directory/'provenance.json'))
        proof['config_sha256'] = R.sha(raw_config)
        (self.directory/'provenance.json').write_bytes(R.encoded(proof))
        with self.assertRaisesRegex(ValueError, 'receiving_exact_authority_readback'):
            R.continuation_context(self.root, self.config, self.directory/'provenance.json', for_admission=False)
        self.assertEqual(self.runner.call_count, 1)

    def test_existing_context_reauthenticates_manifest_before_source_or_resource(self):
        self.receive()
        proof = R.raw(self.directory/'provenance.json')
        self.module_calls.clear()
        self.factory.installed.reset_mock()
        self.guard.validate.reset_mock()
        self.guard.receiving_window.reset_mock()
        self.sign_fixture(valid=False)
        with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
            R.continuation_context(self.root, self.config, self.directory/'provenance.json',
                                   for_admission=False, require_intent=True)
        self.assertTrue({'_relay37_source_factory', '_relay37_intake_helper',
                         '_relay37_resource_guard'}.isdisjoint(self.module_calls))
        self.factory.installed.assert_not_called()
        self.guard.validate.assert_not_called()
        self.assertEqual(R.raw(self.directory/'provenance.json'), proof)
        self.assertEqual(self.runner.call_count, 1)

    def test_signed_history_and_prior_result_remain_bytes_not_refunds(self):
        paid = self.save(R.STATE+'/'+'b'*64+'/native-attempts/governance/launch-intent.json',
                         dict(status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', synthetic=True))
        result = self.save('04_reports/synthetic-prior/result.json', dict(status='SUBMISSION_FAILED', returncode=1))
        history = self.save('04_reports/synthetic-prior/paidcall-history.json', [paid])
        before = {ref['path']:R.checked(self.root, ref) for ref in (paid, result, history)}
        self.resource_body['historical_intents'] = history
        self.resource_body['limits'] = dict(historical_debits=1, additional_calls=3, global_total=4,
                                           parallel=1, paid_retries=0)
        self.manifest['files'].extend([paid, result, history])
        self.freeze_manifest()
        self.sign_fixture()
        self.guard.receiving_window.side_effect = ValueError('synthetic_history_is_still_charged')
        with self.assertRaisesRegex(ValueError, 'history_is_still_charged'):
            self.receive()
        self.runner.assert_not_called()
        for path, value in before.items():
            self.assertEqual(R.raw(self.root/path), value)
        self.assert_old_unchanged()

    def test_signed_production_relay_uses_candidate_ref_and_exact_installed_bytes(self):
        production = self.save(R.INSTALLED_RELAY, R.checked(self.root, self.snapshot['relay']))
        self.replace(R, '__file__', str(self.root/production['path']))
        self.assertTrue(self.receive()['launched'])
        self.assertEqual(self.config['relay']['path'], R.CANDIDATE_RELAY)
        self.assertEqual(self.config['relay']['sha256'], R.reference(self.root, Path(R.__file__))['sha256'])
        self.assertNotIn(R.INSTALLED_RELAY, [row['path'] for row in self.manifest['files']])
        self.assert_old_unchanged()

    def test_missing_declared_installation_map_refuses_production_import(self):
        production = self.save('10_scripts/research_settlement_relay.py',
                               R.checked(self.root, self.config['relay']))
        self.replace(R, '__file__', str(self.root/production['path']))
        del self.manifest['receiver_runtime_installation']
        self.freeze_manifest()
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'receiver_relay_installation_required'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_arbitrary_report_path_is_not_review_candidate_identity(self):
        old_ref = self.snapshot['relay']
        other = self.save('04_reports/unowned/research_settlement_relay_r37.py', R.checked(self.root, old_ref))
        self.snapshot['relay'] = other
        self.snapshot['pinned_inputs'] = [other if ref == old_ref else ref for ref in self.snapshot['pinned_inputs']]
        self.manifest['files'] = [other if row == old_ref else row for row in self.manifest['files']]
        self.replace(R, '__file__', str(self.root/other['path']))
        self.freeze_snapshot()
        with self.assertRaisesRegex(ValueError, 'receiver_relay_installation_binding'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_stale_production_relay_hash_cannot_be_current_identity(self):
        production = self.save(R.INSTALLED_RELAY, R.checked(self.root, self.snapshot['relay']))
        self.replace(R, '__file__', str(self.root/production['path']))
        self.save(production['path'], b'changed deployment bytes\n')
        with self.assertRaisesRegex(ValueError, 'receiver_relay_self_identity'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_legacy_unconsumed_refs_do_not_enter_new_signed_snapshot(self):
        legacy = self.save('04_reports/legacy-unused.json', dict(synthetic='legacy'))
        self.snapshot['pinned_inputs'].append(legacy)
        self.manifest['files'].append(legacy)
        self.freeze_snapshot()
        with self.assertRaisesRegex(ValueError, 'receiver_unconsumed_snapshot_pin'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_resource_revision_cannot_leave_protected_resource_revisions(self):
        old_ref = self.config['operating_resource_revision']
        other = self.save('04_reports/unprotected-revision.json', R.checked(self.root, old_ref))
        self.config['operating_resource_revision'] = other
        self.config['pinned_inputs'][-1] = other
        self.save(R.CONFIG, self.config)
        with self.assertRaisesRegex(ValueError, 'receiver_revision_protected_scope'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_wrong_installation_destination_is_never_an_alternate_bus(self):
        self.manifest['receiver_runtime_installation']['relay']['destination'] = '10_scripts/new_relay_bus.py'
        self.freeze_manifest()
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'receiver_relay_installation_binding'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_installation_source_and_hash_must_be_exact_candidate_ref(self):
        original = copy.deepcopy(self.manifest['receiver_runtime_installation'])
        for key, value in (('source', dict(self.snapshot['relay'], sha256='9'*64)), ('sha256', '9'*64)):
            with self.subTest(key=key):
                self.manifest['receiver_runtime_installation'] = copy.deepcopy(original)
                self.manifest['receiver_runtime_installation']['relay'][key] = value
                self.freeze_manifest()
                self.sign_fixture()
                with self.assertRaisesRegex(ValueError, 'receiver_relay_installation_binding'):
                    self.receive()
                self.assert_no_source_or_resource_execution()

    def test_installation_preimage_must_be_frozen_exact_old_relay(self):
        preimage = self.manifest['receiver_runtime_installation']['relay']['preimage']
        self.save(preimage['path'], b'not the old relay\n')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_installation_cannot_sign_future_production_file_as_frozen_input(self):
        production = self.save(R.INSTALLED_RELAY, R.checked(self.root, self.snapshot['relay']))
        self.manifest['files'].append(production)
        self.freeze_manifest()
        self.sign_fixture()
        with self.assertRaisesRegex(ValueError, 'receiver_relay_future_file_cycle'):
            self.receive()
        self.assert_no_source_or_resource_execution()

    def test_natural_module_files_for_review_and_installed_import_no_identity_tags(self):
        old_ref = self.snapshot['relay']
        candidate = self.save(R.CANDIDATE_RELAY, (HERE/'research_settlement_relay_r37.py').read_bytes())
        self.snapshot['relay'] = candidate
        self.snapshot['pinned_inputs'] = [candidate if ref == old_ref else ref for ref in self.snapshot['pinned_inputs']]
        self.manifest['files'] = [candidate if row == old_ref else row for row in self.manifest['files']]
        self.manifest['receiver_runtime_installation']['relay'].update(source=candidate, sha256=candidate['sha256'])
        self.freeze_snapshot()
        self.save(R.INSTALLED_RELAY, R.checked(self.root, candidate))
        loaded = []
        for relative in (R.CANDIDATE_RELAY, R.INSTALLED_RELAY):
            path = self.root/relative
            spec = importlib.util.spec_from_file_location('synthetic_natural_relay_' + str(len(loaded)), path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(Path(module.__file__), path)
            self.replace(module, 'ROOT', self.root)
            self.replace(module, 'ADAPTER_PIN', R.ADAPTER_PIN)
            self.replace(module, 'FACTORY_PIN', R.FACTORY_PIN)
            self.replace(module, 'pinned_module', R.pinned_module)
            self.replace(module, 'program_status', R.program_status)
            result = module.reconcile(self.root, runner=self.runner)
            self.assertEqual(result['event_id'], self.event['event_id'])
            loaded.append(module)
        self.assertEqual(self.runner.call_count, 1)
        self.save(R.INSTALLED_RELAY, b'mutated live bytes\n')
        with self.assertRaisesRegex(ValueError, 'receiver_relay_self_identity'):
            loaded[-1].reconcile(self.root, runner=self.runner)
        self.assert_old_unchanged()


if __name__ == '__main__':
    unittest.main()
