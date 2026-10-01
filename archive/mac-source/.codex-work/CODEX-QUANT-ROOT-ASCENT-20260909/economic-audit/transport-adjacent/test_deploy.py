"""One-shot mux transaction tests. All mutations and restart fakes are local."""
import importlib.util
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('mux_deploy', HERE / 'deploy.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mux-deploy-test-')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.target, self.candidate, self.stage = root / 'live/live.py', root / 'new.py', root / 'stage'
        self.target.parent.mkdir()
        self.stage.mkdir()
        shutil.copyfile(HERE / 'source/worker_transport_mux.py', self.target)
        shutil.copyfile(HERE / 'candidate/worker_transport_mux.py', self.candidate)
        os.chmod(self.target, 0o755)
        self.original = deploy.snapshot(self.target, deploy.BASE)
        self.calls = []
        self.generation = 0

    def state(self):
        return {'InvocationID': 'invocation-%d' % self.generation, 'MainPID': str(100 + self.generation)}

    def protocol(self, source=None, expected=None):
        if source:
            self.assertEqual(deploy.digest(source.read_bytes()), expected)
            self.calls.append(('isolated', expected))
            return {'source_sha256': expected, 'tls': 'full-body-pass', 'http': 'full-body-pass'}
        current = deploy.digest(self.target.read_bytes())
        self.calls.append(('public', current))
        return {'full_bytes': deploy.MANIFEST_BYTES, 'sha256': deploy.MANIFEST_SHA, 'source_at_probe': current}

    def restart(self):
        self.calls.append(('restart', deploy.digest(self.target.read_bytes())))
        self.generation += 1
        return self.state()

    def run_tx(self, **kw):
        options = dict(identity=lambda: dict(deploy.HOST), state=self.state,
                       protocol=self.protocol, restart=self.restart)
        options.update(kw)
        return deploy.transact(self.target, self.candidate, self.stage, **options)

    def assert_old(self):
        raw, meta = deploy.snapshot(self.target, deploy.BASE)
        self.assertEqual(raw, self.original[0])
        for key in ('mode', 'uid', 'gid', 'mtime_ns', 'xattrs'):
            self.assertEqual(meta[key], self.original[1][key])

    def test_success_has_isolated_restore_and_full_protocol_before_one_restart(self):
        report = self.run_tx()
        self.assertEqual(report['status'], 'DEPLOYED')
        self.assertEqual(self.calls, [('isolated', deploy.BASE), ('isolated', deploy.NEW),
            ('public', deploy.BASE), ('restart', deploy.NEW), ('public', deploy.NEW)])
        self.assertFalse(report['original_read_timeout_fixed'])
        archive = Path(report['preimage'])
        self.assertEqual((archive / 'worker_transport_mux.py').read_bytes(), self.original[0])
        self.assertEqual(json.loads((archive / 'metadata.json').read_bytes())['xattrs'], self.original[1]['xattrs'])
        events = [json.loads(line)['event'] for line in (archive / 'events.jsonl').read_bytes().splitlines()]
        self.assertLess(events.index('COMPLETE_PREIMAGE'), events.index('SOURCE_SWITCH_INTENT'))
        self.assertLess(events.index('ALL_PRECHECKS_PASS'), events.index('MUX_RESTART_INTENT'))
        self.assertTrue((archive / 'RECEIPT.json').is_file())

    def test_post_smoke_failure_restores_then_second_restart_same_full_probe(self):
        def probe(source=None, expected=None):
            result = self.protocol(source, expected)
            if source is None and deploy.digest(self.target.read_bytes()) == deploy.NEW:
                raise RuntimeError('full-body hash mismatch')
            return result
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(protocol=probe)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assertEqual([v for v in self.calls if v[0] == 'restart'], [('restart', deploy.NEW), ('restart', deploy.BASE)])
        self.assertEqual(self.calls[-1], ('public', deploy.BASE))
        self.assert_old()

    def test_isolated_old_protocol_failure_has_zero_production_restarts(self):
        def fail(source=None, expected=None):
            if expected == deploy.BASE:
                raise RuntimeError('old restore protocol failed')
            return self.protocol(source, expected)
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(protocol=fail)
        self.assertEqual(caught.exception.report['status'], 'ABORTED_BEFORE_SWITCH')
        self.assertEqual(self.generation, 0)
        self.assert_old()

    def test_candidate_isolated_and_public_precheck_fail_before_switch(self):
        for phase in ('candidate', 'public'):
            def fail(source=None, expected=None):
                if (phase == 'candidate' and expected == deploy.NEW) or (phase == 'public' and source is None):
                    raise RuntimeError('precheck failed')
                return self.protocol(source, expected)
            with self.assertRaises(deploy.TransactionFailed) as caught:
                self.run_tx(protocol=fail)
            self.assertEqual(caught.exception.report['status'], 'ABORTED_BEFORE_SWITCH')
            self.assertEqual(self.generation, 0)
            self.assert_old()

    def test_restart_failure_restores_and_restarts_old(self):
        count = 0
        def restart():
            nonlocal count
            count += 1
            if count == 1:
                raise subprocess.TimeoutExpired(['systemctl', 'restart', deploy.UNIT], 200)
            return self.restart()
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(restart=restart)
        self.assertEqual(count, 2)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_interruption_between_write_and_restart_rolls_back_with_one_restart(self):
        def stop(event):
            if event == 'CANDIDATE_SOURCE_DURABLE':
                raise KeyboardInterrupt('test SIGINT equivalent')
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=stop)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assertEqual([v for v in self.calls if v[0] == 'restart'], [('restart', deploy.BASE)])
        self.assert_old()

    def test_rollback_probe_failure_is_not_reported_as_restored_success(self):
        def fail(source=None, expected=None):
            if source is None and self.generation:
                raise RuntimeError('public probe unavailable')
            return self.protocol(source, expected)
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(protocol=fail)
        self.assertEqual(caught.exception.report['status'], 'ROLLBACK_FAILED')
        self.assertEqual(self.generation, 2)
        self.assertTrue(caught.exception.report['rollback_errors'])

    def test_restore_write_failure_visible_without_restart_wrong_source(self):
        real = deploy.atomic
        def fail(path, raw, meta):
            if path == self.target and deploy.digest(raw) == deploy.BASE:
                raise OSError('restore storage failure')
            return real(path, raw, meta)
        def checkpoint(event):
            if event == 'CANDIDATE_SOURCE_DURABLE':
                raise RuntimeError('trigger restore')
        with patch.object(deploy, 'atomic', side_effect=fail), self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=checkpoint)
        self.assertEqual(caught.exception.report['status'], 'ROLLBACK_FAILED')
        self.assertEqual(self.generation, 0)

    def test_cas_candidate_and_live_tamper_abort_no_restart(self):
        for path in (self.target, self.candidate):
            original = path.read_bytes()
            path.write_bytes(original + b'\n')
            with self.assertRaisesRegex(RuntimeError, 'CAS hash mismatch'):
                self.run_tx()
            path.write_bytes(original)
            self.assertEqual(self.generation, 0)

    def test_cas_drift_after_probe_preserved_not_overwritten(self):
        def checkpoint(event):
            if event == 'ALL_PRECHECKS_PASS':
                self.target.write_bytes(self.target.read_bytes() + b'# another owner\n')
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=checkpoint)
        self.assertEqual(caught.exception.report['status'], 'ABORTED_BEFORE_SWITCH')
        self.assertTrue(self.target.read_bytes().endswith(b'# another owner\n'))
        self.assertEqual(self.generation, 0)

    def test_unit_generation_drift_aborts(self):
        def checkpoint(event):
            if event == 'ALL_PRECHECKS_PASS':
                self.generation = 1
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=checkpoint)
        self.assertEqual(caught.exception.report['status'], 'ABORTED_BEFORE_SWITCH')
        self.assert_old()

    def test_partial_preimage_failure_does_not_touch_live(self):
        with patch.object(deploy, 'exclusive', side_effect=OSError('preimage full')):
            with self.assertRaisesRegex(OSError, 'preimage full'):
                self.run_tx()
        self.assert_old()
        self.assertEqual(self.generation, 0)

    def test_success_receipt_failure_triggers_full_rollback(self):
        real = deploy.exclusive
        def fail(path, raw):
            if path.name == 'RECEIPT.json':
                raise OSError('receipt write failed')
            return real(path, raw)
        with patch.object(deploy, 'exclusive', side_effect=fail), self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx()
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_probe_process_has_total_deadline_and_clean_environment(self):
        with patch.object(deploy.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', '')) as run:
            deploy.child_probe(self.target, deploy.BASE)
        self.assertEqual(run.call_args.kwargs['timeout'], 15)
        self.assertNotIn('QF_WORKER_TLS_BACKEND_HOST', run.call_args.kwargs['env'])
        self.assertIn('-I', run.call_args.args[0])

    def test_only_mux_restart_command_is_possible(self):
        with patch.object(deploy.subprocess, 'run') as run, patch.object(deploy, 'unit_state', return_value={}):
            deploy.restart_mux()
        self.assertEqual(run.call_args.args[0], ['systemctl', 'restart', deploy.UNIT])
        self.assertEqual(run.call_args.kwargs['timeout'], 200)

    def test_public_smoke_rejects_wrong_hash_length_status_and_missing_body(self):
        class Collector:
            def probe(self, *args, **kwargs):
                return {'reads': [self.row]}
        collector = Collector()
        good = {'status': 200, 'body_bytes': deploy.MANIFEST_BYTES, 'body_sha256': deploy.MANIFEST_SHA,
                'length_matches': True, 'header_hash_matches': True, 'chunked': False}
        def read(path):
            return (b'CA' if path == deploy.CA else b'M' * deploy.MANIFEST_BYTES), None
        def hash_(raw):
            return deploy.CA_SHA if raw == b'CA' else deploy.MANIFEST_SHA
        with patch.object(deploy, 'bounded', side_effect=read), patch.object(deploy, 'digest', side_effect=hash_), \
             patch.object(deploy, 'module', return_value=collector):
            collector.row = good
            self.assertEqual(deploy.full_probe()['reads'][0], good)
            for key, value in (('status', 302), ('body_bytes', 65536), ('body_sha256', deploy.BASE),
                               ('length_matches', False), ('header_hash_matches', False), ('chunked', True)):
                collector.row = {**good, key: value}
                with self.assertRaisesRegex(RuntimeError, 'manifest body/framing identity'):
                    deploy.full_probe()

    def test_nonempty_xattrs_modes_and_ownership_survive_rollback(self):
        meta = dict(self.original[1], mode=0o751,
                    xattrs={'user.mux.deploy.test': base64.b64encode(b'exact\x00preimage').decode()})
        deploy.metadata(self.target, meta)
        self.original = deploy.snapshot(self.target, deploy.BASE)
        def stop(event):
            if event == 'CANDIDATE_SOURCE_DURABLE':
                raise RuntimeError('restore attributes')
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=stop)
        self.assertEqual(caught.exception.report['status'], 'ROLLED_BACK')
        self.assert_old()

    def test_unchanged_rollback_runtime_identity_fails_visibly(self):
        def stop(event):
            if event == 'CANDIDATE_SOURCE_DURABLE':
                raise RuntimeError('force restore')
        with self.assertRaises(deploy.TransactionFailed) as caught:
            self.run_tx(checkpoint=stop, restart=self.state)
        self.assertEqual(caught.exception.report['status'], 'ROLLBACK_FAILED')
        self.assertIn('old mux was not restarted', str(caught.exception.report['rollback_errors']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
