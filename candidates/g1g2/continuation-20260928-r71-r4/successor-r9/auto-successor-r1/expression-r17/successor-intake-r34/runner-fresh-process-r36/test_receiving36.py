"""R36 receiving transport tests; all authority in these fixtures is synthetic."""
import ast
import copy
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
from test_runner36 import RunnerTests, HERE, RUNNER, load

CONTEXT = r'''
def reference(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': sha(raw(path))}
def continuation_context(root, config, provenance_path, *, for_admission=True, require_intent=False):
    mode = config['receiving_continuation']
    require(set(mode) == {'schema_version', 'context_name', 'original_event', 'original_received'}
            and mode['schema_version'] == CONTINUATION_SCHEMA
            and mode['context_name'] == CONTINUATION, 'synthetic_context_fields')
    original = physical(root, mode['original_event']['path']).parent
    directory = original / 'repairs' / CONTINUATION
    require(provenance_path == directory / 'provenance.json', 'synthetic_provenance_scope')
    frozen = decode(checked(root, mode['original_event']))
    checked(root, mode['original_received'])
    require(original.name == frozen['event_id'] and original.parent == root / STATE
            and not (original / 'config.json').exists()
            and not (directory / 'event.json').exists(), 'synthetic_original_custody')
    proof = decode(raw(provenance_path))
    require(proof == dict(event_id=frozen['event_id'], original_event=mode['original_event'],
            original_received=mode['original_received'], config_sha256=sha(encoded(config)),
            new_logical_event=False), 'synthetic_provenance_exact')
    require(decode(raw(directory / 'config.json')) == config, 'synthetic_config_exact')
    require(decode(raw(directory / 'received.json')) == dict(event_id=frozen['event_id'],
            config_sha256=proof['config_sha256'], provenance=reference(root, provenance_path)),
            'synthetic_received_exact')
    intent = decode(raw(directory / 'launch-intent.json'))
    require(intent == dict(event_id=frozen['event_id'], argv=continuation_argv(root, original, directory, config),
            provenance=reference(root, provenance_path), no_automatic_paid_retry=True), 'synthetic_intent_exact')
    require(decode(raw(root / 'synthetic-accepted.json')) == {'test_only_signature_valid': True},
            'synthetic_signature_gate')
    # Model the real R37 install boundary so a helper in this same process fails.
    import sys, types
    sys.modules['_synthetic_loaded_proof'] = types.ModuleType('_synthetic_loaded_proof')
    if for_admission:
        guard = pinned_module(root, config['operating_resource_guard'], '_synthetic_guard')
        guard.validate(root, config['operating_resource_revision'])
        guard.receiving_window(root, directory, config, proof)
    return original, directory, frozen, proof
def continuation_argv(root, original, directory, config):
    return [str(root / config['runner']['path']), '--event', str(original / 'event.json'),
            '--config', str(directory / 'config.json'), '--receiving-continuation', str(directory / 'provenance.json')]
def pinned_module(root, ref, name):
    import types
    value = types.ModuleType(name)
    value.__file__ = str(root / ref['path'])
    exec(compile(checked(root, ref), value.__file__, 'exec'), value.__dict__)
    return value
def validate_config(root, config, policy):
    continuation_context(root, config, physical(root, config['receiving_continuation']['original_event']['path']).parent
                         / 'repairs' / CONTINUATION / 'provenance.json',
                         for_admission=True, require_intent=True)
'''


class ReceivingRunnerTests(unittest.TestCase):
    # Reuse only fixture utilities, not the 26 test methods.
    setUp_base = RunnerTests.setUp
    rebind_helper = RunnerTests.rebind_helper

    def setUp(self):
        self.setUp_base()
        self.addCleanup(lambda: sys.modules.pop('_synthetic_loaded_proof', None))
        self.original = self.directory
        self.original_bytes = {name: self.r.raw(self.original / name) for name in ('event.json', 'received.json')}
        self.directory = self.original / 'repairs/receiver-source-r34'
        self.runner.protected(self.root, self.directory)
        (self.original / 'config.json').unlink()
        relay_path = self.root / self.config['relay']['path']
        source = relay_path.read_text() + CONTEXT
        relay_path.write_text(source)
        self.r = load(relay_path, 'synthetic_receiving37')
        self.runner.R = self.r
        self.config['relay'] = self.runner.reference(self.root, relay_path)
        self.runner.R37_SHA256 = self.config['relay']['sha256']
        entry_source = RUNNER.read_text().replace(
            load(RUNNER, 'read_constants').R37_SHA256, self.runner.R37_SHA256)
        entry_source = entry_source.replace("root = Path('/opt/quant-fabric')",
                                            "root = Path(" + repr(str(self.root)) + ")")
        self.entry.write_text(entry_source)
        self.config['runner'] = self.runner.reference(self.root, self.entry)
        self.config['receiving_continuation'] = dict(schema_version=self.r.CONTINUATION_SCHEMA,
            context_name=self.r.CONTINUATION, original_event=self.runner.reference(self.root, self.original / 'event.json'),
            original_received=self.runner.reference(self.root, self.original / 'received.json'))
        self.config['pinned_inputs'] = [v for v in self.config.values()
                                        if type(v) is dict and set(v) == {'path', 'sha256'}]
        self.report = self.root / self.config['reports'] / self.event['event_id'] / self.r.CONTINUATION
        self.r.freeze(self.report / 'evidence-index.json', {})
        self.receipt = self.report / 'governance/capture/x/y/receipt.json'
        self.r.freeze(self.receipt, {'synthetic': True})
        self.r.freeze(self.report / 'intake/choices.json', {})
        self.r.freeze(self.root / 'synthetic-accepted.json', {'test_only_signature_valid': True})
        self.refreeze_config()

    def refreeze_config(self):
        # Explicitly mutable fixture, never production freeze semantics.
        (self.directory / 'config.json').write_bytes(self.r.encoded(self.config))
        mode = self.config['receiving_continuation']
        proof = dict(event_id=self.event['event_id'], original_event=mode['original_event'],
                     original_received=mode['original_received'],
                     config_sha256=self.r.sha(self.r.encoded(self.config)), new_logical_event=False)
        (self.directory / 'provenance.json').write_bytes(self.r.encoded(proof))
        provenance = self.runner.reference(self.root, self.directory / 'provenance.json')
        (self.directory / 'received.json').write_bytes(self.r.encoded(dict(
            event_id=self.event['event_id'], config_sha256=proof['config_sha256'], provenance=provenance)))
        (self.directory / 'launch-intent.json').write_bytes(self.r.encoded(dict(
            event_id=self.event['event_id'], argv=self.r.continuation_argv(self.root, self.original, self.directory, self.config),
            provenance=provenance, no_automatic_paid_retry=True)))

    def phase(self, name, **kwargs):
        return self.runner.fresh_phase(self.root, self.directory, self.config, self.event, self.report, name, **kwargs)

    def assert_original(self):
        for name, data in self.original_bytes.items():
            self.assertEqual((self.original / name).read_bytes(), data)
        self.assertFalse((self.original / 'config.json').exists())
        self.assertFalse((self.directory / 'event.json').exists())

    def cli(self, extra=()):
        return subprocess.run([sys.executable, '-B', str(self.entry), '--event', str(self.original / 'event.json'),
            '--config', str(self.directory / 'config.json'), '--receiving-continuation',
            str(self.directory / 'provenance.json'), *extra], capture_output=True, text=True, timeout=8)

    def test_six_phases_exact_original_event_new_context_and_isolated_auth(self):
        for phase in ('event', 'prepare', 'current', 'pack', 'adapter-prepare'):
            self.phase(phase, **({'receipt': self.receipt} if phase == 'pack' else {}))
        sig = self.root / '04_reports/synthetic-signature.json'
        self.r.freeze(sig, {})
        final = self.report / 'independent-final.txt'
        self.r.freeze(final, {'signature_path': str(sig), 'registry_event_id': 'synthetic-event'})
        self.r.freeze(self.directory / 'registration-intent.json', dict(
            event_id=self.event['event_id'], adapter=self.config['qualification_adapter'],
            manifest=self.runner.reference(self.root, self.report / 'qualification/manifest.json'),
            signature=self.runner.reference(self.root, sig), independent_final=self.runner.reference(self.root, final),
            registry_event_id='synthetic-event'))
        self.phase('adapter-register')
        for phase in ('event', 'prepare', 'current', 'pack', 'adapter-prepare', 'adapter-register'):
            attempt = self.directory / 'fresh-phases' / phase / 'attempt-1'
            payload = self.r.decode(self.r.raw(attempt / 'request.json'))
            self.assertEqual(payload['event'], self.config['receiving_continuation']['original_event'])
            self.assertEqual(payload['relay'], self.config['relay'])
            self.assertTrue((attempt / 'authority-result.json').is_file())
            self.assertTrue((attempt / 'operation-result.json').is_file())
            self.assertEqual(self.r.decode(self.r.raw(attempt / 'exit.json'))['returncode'], 0)
        self.assert_original()

    def test_unsigned_context_prevents_helper_top_level_execution(self):
        (self.root / 'synthetic-accepted.json').write_bytes(self.r.encoded({'test_only_signature_valid': False}))
        with patch.object(self.runner, 'module', side_effect=AssertionError('unaudited helper')):
            with self.assertRaisesRegex(ValueError, 'synthetic_signature_gate'):
                self.phase('prepare')
        self.assertFalse((self.directory / 'fresh-phases').exists())

    def test_context_event_copy_rejected(self):
        self.r.freeze(self.directory / 'event.json', self.original_bytes['event.json'])
        with self.assertRaisesRegex(ValueError, 'original_custody'):
            self.phase('prepare')

    def test_report_suffix_required(self):
        with self.assertRaisesRegex(ValueError, 'receiving_report_scope'):
            self.runner.phase_context(self.root, self.directory, self.config, self.event, self.report.parent)

    def test_runner_version_not_matching_signed_context_rejected(self):
        self.config['runner'] = self.config['intake_helper']
        self.refreeze_config()
        with self.assertRaisesRegex(ValueError, 'reviewed_versioned_phase_runner'):
            self.phase('prepare')

    def test_parent_relay_path_hash_mismatch_rejected(self):
        self.config['relay'] = self.config['intake_helper']
        self.refreeze_config()
        with self.assertRaisesRegex(ValueError, 'phase_relay_identity'):
            self.phase('prepare')

    def test_bootstrap_wrong_hash_never_executes_relay(self):
        self.runner.R = None
        self.config['relay']['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'reviewed_relay_version'):
            self.runner.bootstrap_relay(self.root, self.config)
        self.assertIsNone(self.runner.R)

    def test_config_ref_cannot_be_future_production_path(self):
        self.config['relay']['path'] = '10_scripts/research_settlement_relay.py'
        self.runner.R = None
        with self.assertRaisesRegex(ValueError, 'exact_versioned_relay_path'):
            self.runner.bootstrap_relay(self.root, self.config)

    def test_exact_candidate_bootstrap_loads_without_old_import(self):
        self.runner.R = None
        with patch.dict(sys.modules, {'research_settlement_relay': None, 'settlement_relay': None}):
            self.runner.bootstrap_relay(self.root, self.config)
        self.assertEqual(Path(self.runner.R.__file__), self.root / self.config['relay']['path'])

    def test_original_received_drift_fails_before_child(self):
        (self.original / 'received.json').write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError, 'hash:'):
            self.phase('prepare')

    def test_provenance_boolean_not_authority(self):
        path = self.directory / 'provenance.json'
        data = self.r.decode(self.r.raw(path))
        data['accepted'] = True
        path.write_bytes(self.r.encoded(data))
        with self.assertRaisesRegex(ValueError, 'synthetic_provenance_exact'):
            self.phase('prepare')

    def test_config_drift_without_received_rebinding_rejected(self):
        self.config['reports'] = '04_reports/other'
        with self.assertRaisesRegex(ValueError, 'synthetic_provenance_exact'):
            self.phase('prepare')

    def test_child_wrong_request_hash_stops_before_authority(self):
        self.phase('prepare')
        request = self.directory / 'fresh-phases/prepare/attempt-1/request.json'
        result = subprocess.run([sys.executable, '-B', str(self.entry), '--fresh-phase', str(request),
            '--request-sha256', '0' * 64], capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('phase_request_hash', result.stderr)

    def test_provenance_drift_between_parent_and_child_is_rejected(self):
        spawn = self.runner.subprocess.Popen
        def launch(args, **kwargs):
            (self.directory / 'provenance.json').write_bytes(b'{}\n')
            return spawn(args, **kwargs)
        with patch.object(self.runner.subprocess, 'Popen', side_effect=launch):
            with self.assertRaises(self.runner.RecoveryPending):
                self.phase('prepare')
        self.assertFalse((self.report / 'intake/intake.json').exists())

    def test_request_registration_intent_drift_rejected_before_adapter(self):
        self.test_six_phases_exact_original_event_new_context_and_isolated_auth()
        intent = self.directory / 'registration-intent.json'
        spawn = self.runner.subprocess.Popen
        def launch(args, **kwargs):
            data = self.r.decode(self.r.raw(intent))
            data['registry_event_id'] = 'other'
            intent.write_bytes(self.r.encoded(data))
            return spawn(args, **kwargs)
        with patch.object(self.runner.subprocess, 'Popen', side_effect=launch):
            with self.assertRaises(self.runner.RecoveryPending):
                self.phase('adapter-register')
        attempt = self.directory / 'fresh-phases/adapter-register/attempt-2'
        self.assertIn('phase_registration_intent_binding', self.r.raw(attempt / 'stderr.raw').decode())

    def test_cli_rejects_repair_flag_and_context_event_path(self):
        for extra in (['--repair-instruction', str(self.directory / 'instruction.json')],
                      ['--event', str(self.directory / 'event.json')]):
            with self.subTest(extra=extra):
                result = self.cli(extra)
                self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.directory / 'fresh-phases').exists())

    def test_cli_failed_sdk_stays_exit1_and_never_registers(self):
        sig = self.root / '15_hub_acceptance/cli-signed.json'
        self.r.freeze(sig, {'test_only_signature_valid': True})
        self.r.freeze(self.directory / 'native-attempts/acceptor/launch-intent.json', {'charged': True})
        # A missing/failed capture, even beside a signature-shaped file, is not a final.
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('NOT_ESTABLISHED', result.stdout)
        self.assertFalse((self.directory / 'registration-intent.json').exists())
        self.assertFalse((self.directory / 'completion.json').exists())
        self.assert_original()

    def test_native_receipt_exit1_bool_zero_and_timeout_not_promoted(self):
        args = ['systemd-run', '--unit=old-unit', '--property=ProtectSystem=strict',
                '--property=ProtectHome=yes', '/usr/bin/env', '-u', 'HERMES_YOLO',
                '-u', 'HERMES_ACCEPT_HOOKS', 'synthetic-never-executed',
                '--task-id', 'mission', '--source-id', 'source', '--run-id', 'old',
                '--attempt-id', 'old', '--authorization-ref', 'old',
                '--query-file', str(self.root / 'old/request.txt'),
                '--state-dir', str(self.root / 'old/capture'), '--']
        template = self.root / '04_reports/native-template.json'
        self.r.freeze(template, {'args': args})
        template_ref = self.runner.reference(self.root, template)
        intent = self.directory / 'native-attempts/acceptor/launch-intent.json'
        self.r.freeze(intent, {'test_only_charged': True})
        run_id = self.event['event_id'][:20] + '-receiver-source-r34-qual'
        authorization = 'manifest-sha256:synthetic'
        binding = dict(task_id='mission', source_id='source', run_id=run_id,
                       attempt_id='event-bound-first-attempt', authorization_ref=authorization)
        folder = self.report / 'acceptor'
        capture = folder / 'capture/x/y'
        manifest = self.r.encoded(dict(schema='native-run/v1', mode='run', binding=binding))
        self.r.freeze(capture / 'manifest.json', manifest)
        # Exact original parser rejects int1, boolFalse and timeout before it
        # ever consumes signature-shaped result text.
        with patch.object(self.runner, 'reserve_native', return_value=False):
            with patch.object(self.runner.subprocess, 'run', side_effect=AssertionError('no paid submit')) as submit:
                for code, reason in ((1, 'exited'), (False, 'exited'), (0, 'timeout')):
                    execution = dict(native_exit_code=code, reason=reason, raw_complete=True,
                                     origin='observed_process', error=None, wrapper_signal=None)
                    receipt = dict(schema='native-run/v1', authority='capture_only_not_acceptance',
                                   binding=binding, manifest_sha256=self.r.sha(manifest),
                                   execution=execution, result_available=True)
                    capture.mkdir(parents=True, exist_ok=True)
                    (capture / 'execution.json').write_bytes(self.r.encoded(execution))
                    (capture / 'receipt.json').write_bytes(self.r.encoded(receipt))
                    with self.subTest(code=code, reason=reason):
                        with self.assertRaisesRegex(ValueError, 'native_failure_preserved'):
                            self.runner.native(self.root, folder, template_ref, 'exact request',
                                               authorization, run_id, control_dir=self.directory)
                submit.assert_not_called()
        self.assertFalse((intent.parent / 'capture-binding.json').exists())
        self.assertTrue(intent.is_file())

    def test_registration_requires_charged_native_and_exact_request(self):
        with patch.object(self.runner, 'fresh_phase', side_effect=AssertionError('no register')):
            with self.assertRaisesRegex(ValueError, 'requires_charged_acceptor'):
                self.runner.finish_registration(self.root, self.report, self.config, self.event, self.directory)
        self.r.freeze(self.directory / 'native-attempts/acceptor/launch-intent.json', {})
        self.r.freeze(self.report / 'acceptor/request.txt', b'wrong')
        self.r.freeze(self.report / 'qualification/request.txt', b'exact')
        with self.assertRaisesRegex(ValueError, 'receiving_acceptor_request_exact'):
            self.runner.finish_registration(self.root, self.report, self.config, self.event, self.directory)

    def test_exact_request_failed_sdk_no_signing_recovery_bypass(self):
        self.r.freeze(self.directory / 'native-attempts/acceptor/launch-intent.json', {})
        for path in ('acceptor/request.txt', 'qualification/request.txt'):
            self.r.freeze(self.report / path, b'exact')
        with patch.object(self.runner, 'recover_native', side_effect=self.runner.RecoveryPending(
                'EXISTING_NATIVE_CUSTODY_PENDING', 'native_failure_preserved:exit1')) as recover:
            with patch.object(self.runner, 'fresh_phase', side_effect=AssertionError('no register')):
                with self.assertRaises(self.runner.RecoveryPending):
                    self.runner.finish_registration(self.root, self.report, self.config, self.event, self.directory)
        recover.assert_called_once()
        self.assertFalse((self.directory / 'registration-intent.json').exists())

    def test_guard_receiving_window_called_only_for_fresh_admission(self):
        guard_path = self.root / self.config['operating_resource_guard']['path']
        guard_path.write_text(guard_path.read_text() + "\ndef receiving_window(root, directory, config, proof):\n    R.freeze(root / 'receiving-window.json', {'called':True})\n")
        self.config['operating_resource_guard'] = self.runner.reference(self.root, guard_path)
        self.config['pinned_inputs'] = [v for v in self.config.values()
                                       if type(v) is dict and set(v) == {'path', 'sha256'}]
        self.refreeze_config()
        self.runner.phase_context(self.root, self.directory, self.config, self.event, self.report)
        self.assertFalse((self.root / 'receiving-window.json').exists())
        self.r.continuation_context(self.root, self.config, self.directory / 'provenance.json',
                                    for_admission=True, require_intent=True)
        self.assertTrue((self.root / 'receiving-window.json').exists())

    def test_successful_completion_replay_requires_exact_provenance(self):
        provenance = self.runner.reference(self.root, self.directory / 'provenance.json')
        self.r.freeze(self.directory / 'completion.json', dict(status='synthetic-not-acceptance',
                                                               receiving_continuation=provenance))
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        value = self.r.decode(self.r.raw(self.directory / 'completion.json'))
        value['receiving_continuation']['sha256'] = '0' * 64
        (self.directory / 'completion.json').write_bytes(self.r.encoded(value))
        result = self.cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('receiving_completion_binding', result.stderr)

    def test_atomic_freeze_crash_boundary_and_restore_real_interpreter(self):
        path = self.root / '04_reports/atomic.json'
        script = """import os, sys
from pathlib import Path
sys.dont_write_bytecode=True
import research_settlement_relay as R
real=R.os.link
def crash(src, dst):
    real(src,dst)
    os._exit(91)
R.os.link=crash
R.freeze(Path(sys.argv[1]), b'{"exact":true}\\n')
"""
        result = subprocess.run([sys.executable, '-B', '-c', script, str(path)],
                                 env=os.environ, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 91)
        original = path.read_bytes()
        self.r.freeze(path, original)
        with self.assertRaisesRegex(ValueError, 'immutable_conflict'):
            self.r.freeze(path, b'{}\n')
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(list(path.parent.glob('atomic.json.tmp-*'))), 1)
        # Request/result restoration never changes the saved launch/exit evidence.
        self.phase('prepare')
        attempt = self.directory / 'fresh-phases/prepare/attempt-1'
        saved = {name: (attempt / name).read_bytes()
                 for name in ('request.json', 'result.json', 'launch-intent.json', 'exit.json')}
        with self.assertRaisesRegex(ValueError, 'immutable_conflict'):
            self.r.freeze(attempt / 'result.json', b'{}\n')
        for name, data in saved.items():
            self.r.freeze(attempt / name, data)
            self.assertEqual((attempt / name).read_bytes(), data)


if __name__ == '__main__':
    unittest.main(defaultTest='ReceivingRunnerTests', verbosity=2)
