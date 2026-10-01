"""Offline synthetic custody; original _accepted/register, doubled crypto/F.

All fixture writes are inside this candidate directory. No production authority.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(BASE))
import qualification_adapter as A
import signed_recovery as K
import integration as I


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = load('recovery_original_relay', BASE / 'NEW/repair-r1/settlement_relay.py')
C = load('recovery_original_choices', BASE / 'NEW/repair-r1/settlement_choices_contract.py')
B = load('recovery_adapter_fixtures', BASE / 'test_qualification_adapter.py')


@unittest.skip('r1 positive recovery expectations superseded by r2 NO_DEPLOY gate')
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        factory = tempfile.TemporaryDirectory
        self.f = B.AdapterTests(methodName='runTest')
        with patch.object(tempfile, 'TemporaryDirectory', side_effect=lambda: factory(dir=HERE)):
            self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root
        self.report = self.f.event
        self.out = self.report / 'acceptor'
        self.manifest = self.f.out / 'manifest.json'
        self.signature, self.event_id = self.f.ready()
        self.control = self.root / R.STATE / 'TEST-event'
        self.attempt = self.control / 'native-attempts/acceptor'
        (self.root / R.STATE).mkdir(mode=0o700, parents=True)
        self.session = 'TEST-session-not-Hermes'
        self.run = 'TEST-event-qual'
        self.put = self.f.put
        self.request = self.put(self.out / 'request.txt', b'Existing independent criteria; TEST ONLY.')
        self.args = ['systemd-run', '--unit=qf-native-' + self.run,
                     '--property=ReadOnlyPaths=' + str(self.root / R.STATE),
                     '--task-id', 'TEST-mission', '--source-id', 'existing-hermes-governance-acceptor',
                     '--run-id', self.run, '--attempt-id', 'event-bound-first-attempt',
                     '--authorization-ref', 'manifest-sha256:' + R.sha(self.manifest.read_bytes()),
                     '--state-dir', str(self.out / 'capture'), '--', 'TEST-NOT-EXECUTED',
                     '--query-file', str(self.out / 'request.txt')]
        invocation = dict(args=self.args, request_sha256=self.request['sha256'])
        self.put(self.out / 'invocation.json', invocation)
        self.put(self.attempt / 'invocation.json', invocation)
        self.put(self.attempt / 'launch-intent.json', dict(at='2026-09-29T00:59:00+00:00',
                 unit='qf-native-' + self.run, authorization_ref=K.flag(self.args, '--authorization-ref'),
                 status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'))
        self.sig = R.decode(self.signature.read_bytes())
        self.sources = {}
        for layer in ('p0', 'p1', 'p2'):
            source = self.out / ('independent-' + layer.upper() + '.json')
            snap = self.root / '15_hub_acceptance/review_snapshots' / (self.sig['delivery_identity'] + '.' + layer + '.json')
            ref = self.put(source, {'TEST_ONLY': True, 'layer': layer, 'session': self.session})
            self.put(snap, source.read_bytes())
            self.sig[layer + '_snapshot_path'] = str(snap)
            self.sig[layer + '_snapshot_sha256'] = ref['sha256']
            self.sources[layer] = source
        self.sync_signature()
        self.capture = self.out / 'capture/TEST-run-key/TEST-attempt-key'
        self.binding = {key: K.flag(self.args, '--' + key.replace('_', '-')) for key in K.BINDING}
        command = ['PYTHONPATH=' + str(self.root / '10_scripts'),
                   str(self.root / '06_services/cloud-hub-api/venv/bin/python'), '-B',
                   str(self.root / '10_scripts/hub_canonical_accept.py'), '--manifest', str(self.manifest)]
        for key, value in self.sources.items():
            command.extend(['--' + key, str(value)])
        command.extend(['--decision', self.sig['decision'], '--notes', 'TEST_ONLY'])
        self.tool_use = dict(type='tool_use', name='terminal', input=dict(command=__import__('shlex').join(command)),
                            timestamp=1790643599000)
        self.recorded = dict(status='HUB_ACCEPTANCE_RECORDED', acceptance_path=str(self.signature),
                             acceptance_sha256=R.sha(self.signature.read_bytes()), delivery_identity=self.sig['delivery_identity'])
        self.tool_result = dict(type='tool_result', name='terminal', is_error=False, timestamp=1790643601000,
                               output=json.dumps(dict(output=json.dumps(self.recorded), exit_code=0, error=None)))
        self.result = dict(type='result', exit_code=1, session_id=self.session,
                           text='Refresh failed; this is NOT a successful independent final.')
        self.rows = [dict(type='system', subtype='init', session_id=self.session, timestamp=1790643550000),
                     self.tool_use, self.tool_result, self.result]
        self.execution = dict(native_exit_code=1, raw_complete=True, origin='observed_process',
                              reason='exited', error=None, wrapper_signal=None)
        self.write_capture()
        self.S = types.ModuleType('in_memory_candidate_runner')
        self.S.__file__ = str(HERE / 'not-installed-candidate.py')
        with patch.dict(sys.modules, research_settlement_relay=R, research_settlement_choices_contract=C):
            exec(compile(I.candidate_source()[1], self.S.__file__, 'exec'), self.S.__dict__)
        self.adapter_ref = self.put(self.root / 'inputs/qualification_adapter.py', (BASE / 'qualification_adapter.py').read_bytes())
        self.helper_ref = self.put(self.root / 'inputs/signed_recovery.py', (HERE / 'signed_recovery.py').read_bytes())
        self.config = dict(qualification_adapter=self.adapter_ref, signed_recovery=self.helper_ref,
                           pinned_inputs=[self.adapter_ref, self.helper_ref], reports='04_reports')
        self.event = dict(event_id=self.report.name)
        original_module = self.S.module
        self.enterContext(patch.object(self.S, 'module', side_effect=lambda root, ref, name:
                          A if ref == self.adapter_ref else original_module(root, ref, name)))
        self.enterContext(patch.object(socket, 'create_connection', side_effect=AssertionError('NO_NETWORK')))
        self.enterContext(patch.object(subprocess, 'Popen', side_effect=AssertionError('NO_SUBPROCESS')))

    def sync_signature(self):
        self.put(self.signature, self.sig)
        rows = R.decode(self.f.state.read_bytes())['deliveries']
        row = next(row for row in rows if row['event_id'] == self.event_id)
        row.update(acceptance_evidence_sha256=R.sha(self.signature.read_bytes()))
        for key in ('reviewed_at', 'p0_snapshot_sha256', 'p1_snapshot_sha256', 'p2_snapshot_sha256'):
            row[key] = self.sig[key]
        self.put(self.f.state, dict(deliveries=rows))
        ledger = [R.decode(line) for line in self.f.ledger.read_bytes().splitlines()]
        self.put(self.f.ledger, b''.join(B.line(row if item['event_id'] == self.event_id else item) for item in ledger))

    def write_capture(self):
        def part(name, raw):
            ref = self.put(self.capture / name, raw)
            return dict(file=name, sha256=ref['sha256'], bytes=len(raw))
        argv_raw = (json.dumps(self.args[self.args.index('--') + 1:], sort_keys=True, ensure_ascii=True,
                              separators=(',', ':'), allow_nan=False) + '\n').encode('ascii')
        capture_manifest = dict(schema='native-run/v1', mode='run', binding=self.binding, expected_session_id=None,
                                input=dict(argv_sha256=R.sha(argv_raw)))
        manifest = part('manifest.json', R.encoded(capture_manifest))
        stdout = b''.join(B.line(row) for row in self.rows)
        result_raw = B.line(self.result)
        result_entry = part('result.jsonl', result_raw)
        self.receipt = dict(schema='native-run/v1', authority='capture_only_not_acceptance',
                            binding=self.binding, session_id=self.session, result_available=True,
                            execution=self.execution, manifest_sha256=manifest['sha256'],
                            raw=dict(stdout={**part('stdout.raw', stdout), 'issues': []},
                                     stderr={**part('stderr.raw', b'failed refresh\n'), 'issues': []}),
                            result_slice={**result_entry, 'stdout_byte_range': [len(stdout) - len(result_raw), len(stdout)]})
        part('execution.json', R.encoded(self.execution))
        self.save_receipt()

    def save_receipt(self):
        self.put(self.capture / 'receipt.json', self.receipt)

    def discover(self):
        return K.discover(R, A, self.root, self.manifest, self.out, self.attempt)

    def finish(self, recovery=True):
        return self.S.finish_registration(self.root, self.report, self.config, self.event, self.control,
                                           signed_recovery=recovery)

    def rejected(self, reason=None):
        with self.assertRaises((ValueError, KeyError, OSError, TypeError)) as raised:
            self.discover()
        if reason:
            self.assertIn(reason, str(raised.exception))
        self.f.F.register.assert_not_called()

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_discovery_is_readonly_deterministic_and_not_native_success(self):
        before = self.snapshot()
        proof = self.discover()
        self.assertEqual(proof, self.discover())
        self.assertEqual(before, self.snapshot())
        self.assertEqual(proof['native_exit_code'], 1)
        self.assertEqual(proof['native_status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(proof['signature']['sha256'], R.sha(self.signature.read_bytes()))
        self.f.F.register.assert_not_called()

    def test_snapshot_copies_need_identical_bytes_not_identical_paths(self):
        for layer, source in self.sources.items():
            snapshot = Path(self.sig[layer + '_snapshot_path'])
            self.assertNotEqual(source, snapshot)
            self.assertEqual(source.read_bytes(), snapshot.read_bytes())
        self.discover()

    def test_original_registration_locks_and_replay_no_registry_mutation_no_final(self):
        before = {p: p.read_bytes() for p in (self.f.ledger, self.f.state, self.capture / 'receipt.json')}
        first = self.finish()
        original = self.f.F.register.side_effect
        self.f.F.register.side_effect = lambda *a: dict(original(*a), replay=True, registry_mutated=False)
        second = self.finish(recovery=False)
        self.assertEqual(first, second)
        self.assertEqual(self.f.F.register.call_count, 2)
        self.assertEqual(self.f.F.register.call_args_list[0], self.f.F.register.call_args_list[1])
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertFalse(list(self.root.rglob('independent-final.txt')))
        self.assertEqual(first['native_status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertFalse(first['autonomous_recovery_proven'])
        self.assertNotIn('independent_final', R.decode((self.control / 'registration-intent.json').read_bytes()))

    def test_process_existing_failed_attempt_uses_original_registration_without_native_launch(self):
        event_path = self.control / 'event.json'
        self.put(event_path, self.event)
        def failed(*args, **kwargs):
            raise self.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING', 'native_failure_preserved')
        with patch.object(self.S, 'recover_native', side_effect=failed), \
                patch.object(self.S, 'native', side_effect=AssertionError('NO_MODEL_CALL')):
            result = self.S.process(self.root, event_path, self.config)
        self.assertEqual(result['native_status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertFalse(list(self.root.rglob('independent-final.txt')))

    def test_native_implementation_and_adapter_are_unchanged(self):
        original, candidate = map(ast.parse, I.candidate_source())
        function = lambda tree, name: next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        for name in ('native', 'reserve_native', 'check_native_window', 'recover_native', 'main'):
            self.assertEqual(ast.dump(function(original, name)), ast.dump(function(candidate, name)))
        self.assertEqual(hashlib.sha256((BASE / 'qualification_adapter.py').read_bytes()).hexdigest(), I.ADAPTER_SHA)
        self.assertEqual((HERE / 'runner-integration.diff').read_text(), I.diff())

    def test_incomplete_signaled_or_successful_native_cannot_recover(self):
        original = dict(self.execution)
        for key, value in [('raw_complete', False), ('native_exit_code', 0), ('native_exit_code', True),
                           ('native_exit_code', -9), ('origin', 'imported'), ('reason', 'timeout'),
                           ('error', 'refused'), ('wrapper_signal', 15)]:
            with self.subTest(key=key, value=value):
                self.execution = dict(original, **{key: value})
                self.write_capture()
                self.rejected('terminal_native_failure_required')

    def test_raw_execution_mismatch(self):
        self.put(self.capture / 'execution.json', dict(self.execution, native_exit_code=0))
        self.rejected('terminal_native_failure_required')

    def test_wrong_task_source_run_attempt_manifest_authorization(self):
        original = dict(self.binding)
        for key in K.BINDING:
            with self.subTest(key=key):
                self.binding = dict(original, **{key: 'WRONG'})
                self.write_capture()
                self.rejected('native_capture_binding')

    def test_request_or_public_invocation_mutation(self):
        for path in (self.out / 'request.txt', self.out / 'invocation.json'):
            with self.subTest(path=path):
                before = path.read_bytes()
                self.put(path, b'{}')
                self.rejected()
                self.put(path, before)

    def test_missing_launch_intent_cannot_discover_other_attempt(self):
        (self.attempt / 'launch-intent.json').unlink()
        self.rejected()

    def test_capture_hash_mutation(self):
        self.put(self.capture / 'stdout.raw', b'changed\n')
        self.rejected('capture_file_hash')

    def test_result_span_bytecount_and_stream_issues(self):
        original = copy.deepcopy(self.receipt)
        for target, key, value in [('result_slice', 'stdout_byte_range', [True, 2]),
                                    ('result_slice', 'bytes', True), ('stdout', 'issues', ['truncated']),
                                    ('stderr', 'issues', ['truncated'])]:
            with self.subTest(key=key, target=target):
                self.receipt = copy.deepcopy(original)
                entry = self.receipt[target] if target == 'result_slice' else self.receipt['raw'][target]
                entry[key] = value
                self.save_receipt()
                self.rejected()

    def test_missing_failed_result_or_mismatching_exit_and_session(self):
        original = dict(self.result)
        for key, value in [('exit_code', 0), ('session_id', 'OTHER')]:
            self.result.update(original)
            self.result[key] = value
            self.write_capture()
            self.rejected('failed_result_identity')

    def test_mixed_session_inside_stream(self):
        self.tool_result['session_id'] = 'OTHER'
        self.write_capture()
        self.rejected('mixed_native_sessions')

    def test_duplicate_receipt(self):
        self.put(self.capture.parent / 'other/receipt.json', self.receipt)
        self.rejected('unique_native_receipt')

    def test_duplicate_result_even_with_rehashed_capture(self):
        self.rows.insert(1, dict(self.result))
        self.write_capture()
        self.rejected('stream_result_count')

    def test_wrong_native_argv_hash(self):
        path = self.capture / 'manifest.json'
        value = R.decode(path.read_bytes())
        value['input']['argv_sha256'] = 'a' * 64
        self.receipt['manifest_sha256'] = self.put(path, value)['sha256']
        self.save_receipt()
        self.rejected('capture_manifest_identity')

    def test_no_signer_output_and_final_prose_are_not_authority(self):
        self.rows = [self.rows[0], dict(type='text', text=json.dumps(self.recorded)), self.result]
        self.result['text'] = json.dumps(self.recorded)
        self.write_capture()
        self.rejected('unique_completed_signer_output_required')

    def test_ambiguous_or_incomplete_tool_pairs(self):
        original = list(self.rows)
        for rows in ([original[0], self.tool_result, self.result],
                     [original[0], self.tool_use, self.tool_use, self.tool_result, self.result],
                     [original[0], self.tool_use, self.result]):
            self.rows = rows
            self.write_capture()
            self.rejected()

    def test_multiple_completed_signers_cannot_choose_latest(self):
        self.rows[3:3] = [dict(self.tool_use), dict(self.tool_result)]
        self.write_capture()
        self.rejected('unique_completed_signer_output_required')

    def test_failed_signer_and_validate_only_cannot_be_accepted(self):
        self.tool_result['is_error'] = True
        self.write_capture()
        self.rejected('signer_tool_failed')
        self.tool_result['is_error'] = False
        self.tool_use['input']['command'] += ' --validate-only'
        self.write_capture()
        self.rejected('signer_argument_pairs')

    def test_shell_scripts_substitution_and_other_signer_are_unsupported(self):
        original = self.tool_use['input']['command']
        for command in (original + '; true', original + ' --notes $(echo OK)',
                        original.replace('hub_canonical_accept.py', 'other_signer.py'), 'python driver.py'):
            self.tool_use['input']['command'] = command
            self.write_capture()
            self.rejected()

    def test_older_signature_in_current_output_stays_failure(self):
        self.sig['reviewed_at'] = '2026-09-29T00:00:00+00:00'
        self.sync_signature()
        self.recorded['acceptance_sha256'] = R.sha(self.signature.read_bytes())
        self.tool_result['output'] = json.dumps(dict(output=json.dumps(self.recorded), exit_code=0, error=None))
        self.write_capture()
        self.rejected('signature_not_from_this_tool_call')

    def test_wrong_signature_hash_or_mutation(self):
        self.sig['notes'] = ['MUTATED']
        self.sync_signature()
        self.rejected('captured_signature_hash')

    def test_review_source_or_snapshot_mutation_and_symlink_escape(self):
        source = self.sources['p0']
        snap = Path(self.sig['p0_snapshot_path'])
        for path in (source, snap):
            before = path.read_bytes()
            self.put(path, b'{"MUTATED":true}\n')
            self.rejected('review_snapshot_identity')
            self.put(path, before)
        before = source.read_bytes()
        source.unlink()
        source.symlink_to(snap)
        self.rejected('review_output_scope')
        source.unlink()
        self.put(source, before)

    def test_review_from_other_invocation_directory_is_not_same_output(self):
        self.tool_use['input']['command'] = self.tool_use['input']['command'].replace(
            str(self.sources['p0']), str(self.report / 'older-invocation/p0.json'))
        self.write_capture()
        self.rejected('review_output_scope')

    def test_original_signature_validation_failure(self):
        self.f.R.acceptance_contract_errors.return_value = ['TEST_BAD_SIGNATURE']
        self.rejected('original_signature_invalid')

    def test_missing_current_state_duplicate_or_superseded_ledger_event(self):
        before = self.f.ledger.read_bytes()
        row = next(row for row in R.decode(self.f.state.read_bytes())['deliveries'] if row['event_id'] == self.event_id)
        for data in (b'', before + B.line(row), before + B.line(dict(row, event_id='revocation', canonical_accepted=False))):
            self.put(self.f.ledger, data)
            self.rejected('exact_latest_event')
        self.put(self.f.ledger, before)
        self.put(self.f.state, dict(deliveries=[]))
        self.rejected('current_registry_identity')

    def test_newer_same_manifest_signature_cannot_replace_exact_captured_signature(self):
        other = dict(self.sig, reviewed_at='2026-09-29T02:00:00+00:00')
        self.put(self.signature.with_name(self.sig['delivery_identity'] + '.other-session.json'), other)
        self.rejected('newer_or_ambiguous_signature')

    def test_replay_drift_blocks_before_original_register(self):
        self.finish()
        self.f.F.register.reset_mock()
        self.put(self.sources['p1'], b'{"MUTATED":true}\n')
        with self.assertRaises(self.S.RecoveryPending):
            self.finish(recovery=False)
        self.f.F.register.assert_not_called()

    def test_crash_before_register_replays_exact_intent_without_model_or_final(self):
        original = self.f.F.register.side_effect
        self.f.F.register.side_effect = OSError('TEST_CRASH_BEFORE_COMMIT')
        with self.assertRaises(self.S.RecoveryPending):
            self.finish()
        intent = (self.control / 'registration-intent.json').read_bytes()
        self.f.F.register.side_effect = original
        self.finish(recovery=False)
        self.assertEqual(intent, (self.control / 'registration-intent.json').read_bytes())
        self.assertFalse(list(self.root.rglob('independent-final.txt')))

    def test_crash_after_register_before_result_readback_reuses_original_register(self):
        freeze = R.freeze
        def fail(path, value):
            if path == self.control / 'registration-result.json':
                raise OSError('TEST_CRASH_AFTER_COMMIT')
            return freeze(path, value)
        with patch.object(R, 'freeze', side_effect=fail), self.assertRaises(self.S.RecoveryPending):
            self.finish()
        original = self.f.F.register.side_effect
        self.f.F.register.side_effect = lambda *a: dict(original(*a), replay=True, registry_mutated=False)
        self.finish(recovery=False)
        self.assertEqual(self.f.F.register.call_count, 2)
        self.assertFalse(list(self.root.rglob('independent-final.txt')))

    def test_changed_during_discovery_fails_closed(self):
        accepted = A._accepted
        def mutate(*args):
            value = accepted(*args)
            self.put(self.sources['p2'], b'{"MUTATED":true}\n')
            return value
        with patch.object(A, '_accepted', side_effect=mutate):
            self.rejected('evidence_changed_during_read')


if __name__ == '__main__':
    unittest.main(verbosity=2)
