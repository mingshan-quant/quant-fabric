"""Offline capture/permission/replay tests; never invokes a native process."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import resume as M

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'NEW/repair-r1'))
import settlement_relay as R


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name).resolve()
        self.capture = self.out / 'capture/r/a'
        self.capture.mkdir(parents=True)
        for target in ('subprocess.run', 'subprocess.Popen', 'socket.socket.connect', 'os.system'):
            patch = mock.patch(target, side_effect=AssertionError('offline only'))
            patch.start()
            self.addCleanup(patch.stop)
        self.binding = dict(task_id='t', source_id='s', run_id=M.RUN_ID,
                            attempt_id='explicit-remainder-once', authorization_ref='manifest-sha256:' + M.MANIFEST)
        args = []
        for key, value in self.binding.items():
            args += ['--' + key.replace('_', '-'), value]
        self.write(self.out / 'request.txt', b'unchanged independent criteria')
        self.write(self.out / 'invocation.json', {'args': args, 'request_sha256': R.sha(R.raw(self.out / 'request.txt'))})
        self.protected_invocation = R.raw(self.out / 'invocation.json')
        self.execution = dict(native_exit_code=0, raw_complete=True, reason='exited', origin='observed_process',
                              wrapper_signal=None, error=None)
        self.result = {'type': 'result', 'exit_code': 0, 'session_id': 'independent-native',
                       'text': json.dumps({'signature_path': '/opt/quant-fabric/15_hub_acceptance/actual.json',
                                          'registry_event_id': 'genuine'})}
        self.manifest = {'schema': 'native-run/v1', 'mode': 'run', 'binding': self.binding,
                         'expected_session_id': None}
        self.receipt = {'schema': 'native-run/v1', 'authority': 'capture_only_not_acceptance',
                        'binding': self.binding, 'execution': self.execution,
                        'result_available': True, 'session_id': 'independent-native'}
        self.persist()

    def write(self, path, value):
        data = value if isinstance(value, bytes) else R.encoded(value)
        path.write_bytes(data)
        return data

    def entry(self, name, data):
        self.write(self.capture / name, data)
        return {'file': name, 'sha256': R.sha(data), 'bytes': len(data), 'issues': []}

    def persist(self):
        result = R.encoded(self.result)
        stdout = b'{"type":"start"}\n' + result
        self.receipt['raw'] = {'stdout': self.entry('stdout.raw', stdout), 'stderr': self.entry('stderr.raw', b'')}
        self.receipt['result_slice'] = self.entry('result.jsonl', result)
        self.receipt['result_slice']['stdout_byte_range'] = [len(stdout) - len(result), len(stdout)]
        self.receipt['manifest_sha256'] = R.sha(self.write(self.capture / 'manifest.json', self.manifest))
        self.write(self.capture / 'execution.json', self.execution)
        self.write(self.capture / 'receipt.json', self.receipt)

    def rejects(self):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            M.capture_result(R, self.out, self.protected_invocation)

    def test_valid_capture_is_not_itself_acceptance(self):
        p, raw, final = M.capture_result(R, self.out, self.protected_invocation)
        self.assertEqual(p, self.capture / 'receipt.json')
        self.assertEqual(json.loads(final)['registry_event_id'], 'genuine')
        self.assertFalse((self.out / 'completion.json').exists())
        self.assertEqual(M.capture_result(R, self.out, self.protected_invocation), (p, raw, final))

    def test_nonzero_native_is_preserved(self):
        self.execution['native_exit_code'] = 1
        self.persist()
        self.rejects()

    def test_bool_exit_is_not_integer(self):
        self.execution['native_exit_code'] = False
        self.persist()
        self.rejects()

    def test_stream_mutation(self):
        (self.capture / 'stdout.raw').write_bytes(b'changed')
        self.rejects()

    def test_request_mutation(self):
        (self.out / 'request.txt').write_bytes(b'changed permission')
        self.rejects()

    def test_wrong_session(self):
        self.result['session_id'] = 'other'
        self.persist()
        self.rejects()

    def test_wrong_binding(self):
        self.receipt['binding'] = {**self.binding, 'authorization_ref': 'wrong'}
        self.persist()
        self.rejects()

    def test_manifest_mutation(self):
        (self.capture / 'manifest.json').write_bytes(b'{}')
        self.rejects()

    def test_execution_custody_conflict(self):
        self.write(self.capture / 'execution.json', {**self.execution, 'native_exit_code': 1})
        self.rejects()

    def test_truncation_rejected(self):
        self.receipt['raw']['stdout']['issues'] = ['truncated']
        self.write(self.capture / 'receipt.json', self.receipt)
        self.rejects()

    def test_result_span_type(self):
        self.receipt['result_slice']['stdout_byte_range'][0] = True
        self.write(self.capture / 'receipt.json', self.receipt)
        self.rejects()

    def test_path_escape(self):
        self.receipt['result_slice']['file'] = '../result.jsonl'
        self.write(self.capture / 'receipt.json', self.receipt)
        self.rejects()

    def test_partial_record_rejected(self):
        self.receipt['result_available'] = False
        self.write(self.capture / 'receipt.json', self.receipt)
        self.rejects()

    def test_ambiguous_receipt(self):
        other = self.out / 'capture/r/other'
        other.mkdir()
        self.write(other / 'receipt.json', self.receipt)
        self.rejects()

    def test_original_template_permissions_and_caps(self):
        template = ['systemd-run', '--unit=old', '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
                    '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS', 'capture',
                    '--query-file', '/old/request.txt', '--state-dir', '/old/capture', '--run-id', 'old',
                    '--attempt-id', 'old', '--authorization-ref', 'old', '--', 'hermes', '--max-turns', '8']
        args = M.argv_from_template(template, self.out)
        self.assertEqual(args[args.index('--max-turns') + 1], '8')
        self.assertIn('--property=ReadOnlyPaths=/opt/quant-fabric/09_configs/research_settlement_receiver_state', args)
        for value in ['true', '9']:
            bad = copy.deepcopy(template)
            bad[bad.index('--max-turns') + 1] = value
            with self.assertRaises(ValueError):
                M.argv_from_template(bad, self.out)
        bad = copy.deepcopy(template)
        bad[bad.index('HERMES_YOLO')] = 'OTHER'
        with self.assertRaises(ValueError):
            M.argv_from_template(bad, self.out)

    def collector_fixture(self):
        original, prior, control, report = (self.out / x for x in ['event', 'prior', 'control', 'report'])
        for path in [original, prior, control / 'native-attempts/acceptor', report / 'qualification']:
            path.mkdir(parents=True)
        invocation = (self.out / 'invocation.json').read_bytes()
        self.write(control / 'native-attempts/acceptor/invocation.json', invocation)
        self.write(control / 'native-attempts/acceptor/launch-intent.json', {
            'unit': 'qf-native-' + M.RUN_ID, 'authorization_ref': 'manifest-sha256:' + M.MANIFEST})
        self.write(prior / 'config.json', {'qualification_adapter': {'path': 'unchanged-adapter', 'sha256': 'pin'}})
        self.write(prior / 'instruction.json', {'original': True})
        self.write(original / 'event.json', {'event_id': M.EVENT})
        self.write(original / 'completion.json', {'status': 'OLD_FAILURE_PRESERVED'})
        self.write(report / 'qualification/manifest.json', {'same_frozen': True})
        S = mock.Mock()
        S.reference.side_effect = lambda root, path: {'path': str(path), 'sha256': R.sha(R.raw(path))}
        adapter = S.module.return_value
        adapter._runtime.return_value = (None, None, None, None, None)
        S.finish_registration.side_effect = lambda *a: {'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER'}
        for patch in [mock.patch.object(M, 'paths', return_value=(original, prior, control, report, self.out)),
                      mock.patch.object(M, 'original_failure', return_value=None)]:
            patch.start()
            self.addCleanup(patch.stop)
        return S, adapter, original, prior, control, report

    def test_signature_rejection_prevents_original_registration(self):
        S, adapter, original, prior, control, report = self.collector_fixture()
        adapter._accepted.side_effect = ValueError('no genuine independent acceptance')
        with self.assertRaises(ValueError):
            M.collect(R, S)
        S.finish_registration.assert_not_called()
        self.assertFalse((report / 'independent-final.txt').exists())
        self.assertEqual(R.decode(R.raw(original / 'completion.json'))['status'], 'OLD_FAILURE_PRESERVED')

    def test_collector_replays_same_custody_and_original_registration(self):
        S, adapter, original, prior, control, report = self.collector_fixture()
        first = M.collect(R, S)
        original_failure = R.raw(original / 'completion.json')
        first_bytes = R.raw(prior / 'completion.json')
        self.assertEqual(M.collect(R, S), first)
        self.assertEqual(R.raw(prior / 'completion.json'), first_bytes)
        self.assertEqual(R.raw(original / 'completion.json'), original_failure)
        self.assertEqual(S.finish_registration.call_count, 2)
        self.assertIn('NOT_NEW_ALLOCATION', first['registration_trigger'])
        self.assertEqual(R.raw(report / 'independent-final.txt'), self.result['text'].encode())

    def test_protected_invocation_mismatch_prevents_acceptor_consume(self):
        S, adapter, original, prior, control, report = self.collector_fixture()
        self.write(self.out / 'invocation.json', {'args': []})
        with self.assertRaises(ValueError):
            M.collect(R, S)
        adapter._accepted.assert_not_called()
        S.finish_registration.assert_not_called()

    def test_writable_invocation_swap_never_rebinds_capture(self):
        S, adapter, original, prior, control, report = self.collector_fixture()
        genuine = self.protected_invocation
        original_read = R.raw
        altered = json.loads(genuine)
        altered['args'][altered['args'].index('--authorization-ref') + 1] = 'another-allocation'
        altered_raw = R.encoded(altered)
        observed = []

        def swapped_read(path, *args):
            if path == self.out / 'invocation.json':
                observed.append(path)
                return genuine if len(observed) == 1 else altered_raw
            return original_read(path, *args)

        with mock.patch.object(R, 'raw', side_effect=swapped_read):
            with self.assertRaises(ValueError):
                M.collect(R, S)
        self.assertEqual(len(observed), 2)
        adapter._accepted.assert_not_called()
        S.finish_registration.assert_not_called()


if __name__ == '__main__':
    unittest.main()
