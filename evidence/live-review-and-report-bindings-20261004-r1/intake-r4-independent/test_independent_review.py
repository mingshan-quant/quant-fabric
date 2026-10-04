"""Narrow independent state tests. Synthetic inputs NEVER establish authority.

Recovery harness bypasses authorize/native_resource solely to isolate state
transitions on an existing claim. Real capture parser/collect/finalize are used.
No signatures, reserve, submit, execute, provider or network calls are allowed.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from byte_graph_probe import Graph, forbidden
from original_contract_probe import Fixture


class IndependentReview(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch('subprocess.run', forbidden).start()
        patch('subprocess.Popen', forbidden).start()
        patch('socket.socket', forbidden).start()
        patch('os.system', forbidden).start()

    def fixture(self, epoch=False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Fixture(temporary.name, epoch)

    def recovery(self, f, execution=None, manifest=True, phase='UNKNOWN'):
        receiver, capture = f.receiver, f.capture
        dispatch = f.dispatch()
        command, args, invocation = receiver.qualified_invocation(
            f.root, f.guard, dispatch['native_resource'], f.context, dispatch, capture)
        request = dict(f.request, task_id='SYNTHETIC-state-only',
                       source_id='SYNTHETIC-state-only', prompt=f.prompt,
                       permission_acceptance={'SYNTHETIC_NOT_A_SIGNATURE': True})
        key = receiver.digest(receiver.encoded({
            'target_manifest_sha256': request['target_manifest']['sha256']}))
        resource_id = receiver.digest(receiver.encoded({
            'original_resource_path': f.revision_ref['path']}))
        record = {
            'claim_id': key, 'request': request, 'phase': phase,
            'claimed_at': f.now.isoformat(), 'resource_id': resource_id,
            'native_resource_revision': f.revision_ref,
            'permission_sha256': request['permission_manifest']['sha256'],
            'native_start_observed': False, 'native_review_id': args.run_id,
            'original_invocation': invocation,
        }
        ledger = {'resources': {resource_id: {
            'permission_sha256': request['permission_manifest']['sha256'],
            'used': 1, 'maximum': 1}}, 'claims': {key: record}}
        receiver.atomic(receiver.physical(f.root, receiver.STATE + '/claims.json'), ledger)
        binding, run_key = capture.identity(args)
        attempt = Path(args.state_dir) / run_key / capture.sha(args.attempt_id.encode())
        if manifest:
            attempt.mkdir(parents=True)
            (attempt.parent / 'lock').touch(mode=0o600)
            document = {
                'schema': capture.SCHEMA, 'mode': 'run',
                'binding': dict(binding, run_key=run_key, attempt_id=args.attempt_id,
                                authorization_ref=args.authorization_ref),
                'limits': dispatch['limits'], 'expected_session_id': None,
                'wrapper_pid': 1,
                'input': {'bytes': 0, 'sha256': receiver.digest(b''),
                          'argv_sha256': capture.sha(capture.encoded(args.command))},
            }
            capture.write_json(attempt / 'manifest.json', document)
            capture.write_json(attempt / 'process.json', {'pid': 1})
            (attempt / 'stdout.raw').write_bytes(capture.encoded({
                'type': 'result', 'session_id': 'SYNTHETIC-offline-session'}))
            (attempt / 'stderr.raw').write_bytes(b'')
            capture.write_json(attempt / 'execution.json', execution)
        registry = SimpleNamespace(refresh=lambda: {'canonical_accepted': []})
        # Deliberately NOT an authority/applicability test. Existing claim only.
        with patch.object(receiver, 'authorize', return_value=(dispatch, b'', {})), \
             patch.object(receiver, 'native_resource', return_value=(f.guard, dispatch['native_resource'], f.context)), \
             patch.object(receiver, 'module', return_value=capture), \
             patch.object(f.guard, 'reserve', forbidden), \
             patch.object(receiver, 'submit_original', forbidden), \
             patch.object(capture, 'execute', forbidden), \
             patch.object(capture, 'reserve', forbidden):
            result = receiver.handle(f.root, request, now=f.now.isoformat(), authority=registry)
        receipt = capture.read_json(attempt / 'receipt.json') if (attempt / 'receipt.json').exists() else None
        return result, receipt, capture

    def execution(self, reason='exited', exit_code=0, complete=True, origin='observed_process', signal=None):
        return {'origin': origin, 'native_exit_code': exit_code, 'reason': reason,
                'raw_complete': complete, 'wrapper_signal': signal, 'error': None}

    def test_acyclic_construction_and_separate_admission(self):
        for epoch in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                graph = Graph(directory, epoch)
                summary = graph.summary()
                self.assertEqual(summary['construction_order'], ['U', 'Q', 'C', 'M', 'R', 'B', 'A'])
                for ref in (graph.config_ref, graph.manifest_ref, graph.revision_ref):
                    self.assertNotIn(graph.admission_ref['sha256'].encode(), graph.guard.checked(graph.root, ref))
                self.assertNotIn('balance', graph.original_context()['configuration']['native_review_cost_bound'])

    def test_unstubbed_native_resource_refuses_temporary_root(self):
        for epoch in (False, True):
            f = self.fixture(epoch)
            with self.assertRaisesRegex(ValueError, 'actual_root'):
                f.receiver.native_resource(f.root, f.request, f.dispatch(), f.now)

    def test_no_manifest_existing_unknown_never_resubmits(self):
        for phase in ('RESERVING_ORIGINAL_RESOURCE', 'CLAIMED', 'DISPATCH_REQUESTED', 'UNKNOWN'):
            result, receipt, _ = self.recovery(self.fixture(), manifest=False, phase=phase)
            self.assertEqual(result['phase'], 'UNKNOWN')
            self.assertIsNone(receipt)

    def test_exit_unknown_stays_unknown_even_with_complete_result(self):
        result, receipt, _ = self.recovery(self.fixture(), self.execution(
            reason='unknown_after_interruption', exit_code=None, complete=None,
            origin='recovery_without_exit_evidence'))
        self.assertTrue(receipt['result_available'])
        self.assertEqual(result['phase'], 'UNKNOWN')

    def test_success_capture_is_not_acceptance(self):
        result, receipt, capture = self.recovery(self.fixture(), self.execution())
        self.assertEqual(capture.exit_code(receipt, 'run'), 0)
        self.assertEqual(result['phase'], 'CAPTURED_AWAITING_ACCEPTANCE')
        self.assertNotIn('acceptance_evidence_sha256', result)

    def test_timeout_zero_exit_counterexample(self):
        result, receipt, capture = self.recovery(self.fixture(), self.execution(reason='timeout'))
        self.assertEqual(capture.exit_code(receipt, 'run'), 124)
        print('COUNTEREXAMPLE timeout: native run exit=124; receiver=' + result['phase'])
        self.assertEqual(result['phase'], 'CAPTURE_FAILED')

    def test_interrupted_zero_exit_counterexample(self):
        result, receipt, capture = self.recovery(self.fixture(), self.execution(reason='interrupted', signal=15))
        self.assertEqual(capture.exit_code(receipt, 'run'), 143)
        print('COUNTEREXAMPLE interrupted: native run exit=143; receiver=' + result['phase'])
        self.assertEqual(result['phase'], 'CAPTURE_FAILED')

    def test_unknown_cannot_enter_result_acceptance(self):
        f = self.fixture()
        registry = SimpleNamespace(refresh=forbidden)
        record = {'phase': 'UNKNOWN'}
        self.assertIs(f.receiver.result_acceptance(f.root, registry, f.request, record), record)


if __name__ == '__main__':
    unittest.main()
