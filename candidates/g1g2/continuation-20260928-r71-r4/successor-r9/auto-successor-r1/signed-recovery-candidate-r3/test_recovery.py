"""Original adapter with crypto/F doubles; local real pipes, fake kernel identity."""
import copy
import os
import subprocess
import sys
import unittest
import types
from unittest.mock import patch
import fixtures as T
import trusted_capture as W

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f = T.RecoveryTests(methodName='runTest')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def witness(self):
        f = self.f
        sources = {'invocation.json': f.attempt/'invocation.json',
                   'launch-intent.json': f.attempt/'launch-intent.json',
                   'qualification-manifest.raw': f.manifest,
                   'capture-manifest.raw': f.capture/'manifest.json', 'request.raw': f.out/'request.txt'}
        folder = f.attempt/'trusted-capture'
        def identity(proc, unit, argv):
            return dict(unit=unit, pid=proc.pid, start_ticks=42,
                        boot_id='00000000-0000-0000-0000-000000000001', invocation_id='a'*32,
                        argv_sha256=W.sha(W.encoded(argv)), native_uid=65000,
                        observer_uid=os.geteuid(), observer_pid=os.getpid(), native_caps=0, no_new_privs=True,
                        cgroup='/synthetic/'+unit+'.service', observer_cgroup='/synthetic-observer',
                        stdout_pipe=os.fstat(proc.stdout.fileno()).st_ino,
                        stderr_pipe=os.fstat(proc.stderr.fileno()).st_ino)
        emitter = 'import os,sys;os.write(1,bytes.fromhex(sys.argv[1]));os.write(2,bytes.fromhex(sys.argv[2]));sys.exit(1)'
        with patch.object(W,'now',return_value='2026-09-29T00:59:01+00:00'), \
                patch.object(W,'kernel_clock',return_value=dict(
                    boot_id='00000000-0000-0000-0000-000000000001',not_before_ticks=41)):
            writer = W.Witness(folder,sources,identity_probe=identity,owner=os.geteuid())
            with subprocess.Popen([sys.executable,'-B','-c',emitter,
                                   (f.capture/'stdout.raw').read_bytes().hex(),
                                   (f.capture/'stderr.raw').read_bytes().hex()],
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                execution = writer.drain(proc)
                f.put(f.capture/'process.json',{'pid':proc.pid})
                f.put(f.capture/'execution.json',W.read(folder/'execution.json'))
        self.assertEqual(execution,f.execution)
        return folder

    def deny(self,reason=None):
        f = self.f
        before = f.snapshot()
        with self.assertRaises((ValueError,OSError,KeyError,TypeError)) as caught:
            f.discover()
        if reason:
            self.assertIn(reason,str(caught.exception))
        self.assertEqual(before,f.snapshot())
        f.f.F.register.assert_not_called()

    def reseal_test_only(self,folder):
        complete = W.decode(W.read(folder/'complete.json'))
        for name in complete['files']:
            raw = W.read(folder/name)
            complete['files'][name] = dict(sha256=W.sha(raw),bytes=len(raw))
        (folder/'complete.json').write_bytes(W.encoded(complete))

    def test_historic_unwitnessed_signature_denied(self):
        self.deny('historic_provenance_unrecoverable')

    def test_posthoc_binding_not_witness(self):
        f = self.f
        f.put(f.attempt/'capture-binding.json',{'receipt':f.S.reference(f.root,f.capture/'receipt.json')})
        self.deny('historic_provenance_unrecoverable')

    def test_pipe_capture_discovery_is_readonly_failure_preserved(self):
        self.witness()
        f = self.f
        before = f.snapshot()
        proof = f.discover()
        self.assertEqual(proof,f.discover())
        self.assertEqual(before,f.snapshot())
        self.assertEqual(proof['native_exit_code'],1)
        self.assertEqual(proof['native_status'],'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(proof['provenance_kind'],'NEW_RUN_PIPE_WITNESS_NOT_HISTORIC_RESEAL')
        f.f.F.register.assert_not_called()

    def test_consistently_rehashed_session_relabel_denied(self):
        self.witness()
        f = self.f
        f.session = 'WRONG-NATIVE-SESSION'
        f.rows[0]['session_id'] = f.session
        f.result['session_id'] = f.session
        f.write_capture()
        self.deny('original_pipe_bytes')

    def test_original_manifest_invocation_launch_request_must_match(self):
        self.witness()
        f = self.f
        for path in (f.manifest,f.attempt/'invocation.json',f.attempt/'launch-intent.json',f.out/'request.txt',f.capture/'manifest.json'):
            with self.subTest(path=path):
                raw = path.read_bytes()
                path.write_bytes(b'{}\n')
                self.deny('original_bytes_identity')
                path.write_bytes(raw)

    def test_wrong_native_pid(self):
        self.witness()
        self.f.put(self.f.capture/'process.json',{'pid':1})
        self.deny('original_native_pid')

    def test_sealed_witness_mutation(self):
        folder = self.witness()
        (folder/'stdout.raw').write_bytes(b'forged\n')
        self.deny('sealed_file_changed')

    def test_crash_without_complete_marker(self):
        folder = self.witness()
        (folder/'complete.json').unlink()
        self.deny('historic_provenance_unrecoverable')

    def test_writable_witness_and_hardlink_denied(self):
        folder = self.witness()
        path = folder/'stdout.raw'
        path.chmod(0o666)
        self.deny('witness_file_protection')
        path.chmod(0o600)
        os.link(path,folder.parent/'alias')
        self.deny('witness_file_protection')

    def test_history_before_init_rejected_by_writer(self):
        f = self.f
        f.rows = [f.tool_use,f.tool_result,f.rows[0],f.result]
        f.write_capture()
        with self.assertRaisesRegex(ValueError,'current_init_first'):
            self.witness()
        self.deny('historic_provenance_unrecoverable')

    def test_history_timestamp_regression_rejected(self):
        f = self.f
        f.tool_use['timestamp'] = f.rows[0]['timestamp']-1
        f.write_capture()
        self.witness()
        self.deny('native_tool_order')

    def test_duplicate_init(self):
        f = self.f
        f.rows.insert(1,copy.deepcopy(f.rows[0]))
        f.write_capture()
        self.witness()
        self.deny('native_session_init')

    def test_later_reseal_not_historic_provenance(self):
        folder = self.witness()
        prepared = W.decode(W.read(folder/'prepared.json'))
        prepared['at'] = '2026-09-30T00:00:00+00:00'
        (folder/'prepared.json').write_bytes(W.encoded(prepared))
        self.reseal_test_only(folder)
        self.deny('witness_precedes_current_init')

    def test_unit_argv_privilege_invocation_boundary_rejections(self):
        folder = self.witness()
        path = folder/'process.json'
        original = W.decode(W.read(path))
        for key,val in [('unit','wrong'),('argv_sha256','0'*64),('invocation_id',''),
                        ('start_ticks',True),('native_uid',os.geteuid()),('native_uid',0),
                        ('native_caps',1),('no_new_privs',False),
                        ('observer_cgroup',original['cgroup']),('stdout_pipe',original['stderr_pipe'])]:
            with self.subTest(key=key):
                path.write_bytes(W.encoded(dict(original,**{key:val})))
                self.reseal_test_only(folder)
                self.deny()

    def test_original_registration_replay_no_registry_write_or_native_final(self):
        self.witness()
        f = self.f
        old = {p:p.read_bytes() for p in (f.f.state,f.f.ledger,f.capture/'stdout.raw',f.attempt/'launch-intent.json')}
        first = f.finish()
        second = f.finish(recovery=False)
        self.assertEqual(first,second)
        self.assertEqual(f.f.F.register.call_count,2)
        self.assertEqual(f.f.F.register.call_args_list[0],f.f.F.register.call_args_list[1])
        self.assertEqual(old,{p:p.read_bytes() for p in old})
        self.assertFalse(list(f.root.rglob('independent-final.txt')))
        self.assertFalse(first['autonomous_recovery_proven'])

    def test_identity_errors_never_route_as_recoverable(self):
        self.witness()
        f = self.f
        event = f.control/'event.json'
        f.put(event,f.event)
        for reason in ('native_template_identity','original_native_permissions','native_capture_binding','native_result_identity'):
            failure = f.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING','ValueError:settlement_receiver:'+reason)
            with patch.object(f.S,'recover_native',side_effect=failure),patch.object(f.S,'native',side_effect=AssertionError('NO_MODEL')):
                with self.assertRaises(f.S.RecoveryPending):
                    f.S.process(f.root,event,f.config)
        f.f.F.register.assert_not_called()
        self.assertFalse((f.control/'registration-intent.json').exists())

    def test_exact_terminal_failure_route_without_native_retry(self):
        self.witness()
        f = self.f
        event = f.control/'event.json'
        f.put(event,f.event)
        failure = f.S.RecoveryPending('EXISTING_NATIVE_CUSTODY_PENDING','ValueError:settlement_receiver:native_failure_preserved')
        with patch.object(f.S,'recover_native',side_effect=failure),patch.object(f.S,'native',side_effect=AssertionError('NO_MODEL')):
            result = f.S.process(f.root,event,f.config)
        self.assertEqual(result['native_status'],'FAILURE_PRESERVED_NO_MODEL_RETRY')

    def test_replay_witness_drift_blocked_before_register(self):
        folder = self.witness()
        self.f.finish()
        self.f.f.F.register.reset_mock()
        (folder/'stdout.raw').write_bytes(b'corruption')
        with self.assertRaises(self.f.S.RecoveryPending):
            self.f.finish(recovery=False)
        self.f.f.F.register.assert_not_called()

    def test_signature_registry_drift_denied(self):
        self.witness()
        f = self.f
        for path in (f.signature,f.f.ledger,f.f.state):
            with self.subTest(path=path):
                raw = path.read_bytes()
                path.write_bytes(b'{}\n')
                self.deny()
                path.write_bytes(raw)

    def test_no_recreation_of_consumed_witness_directory(self):
        self.witness()
        with self.assertRaises(FileExistsError):
            self.witness()

    def test_old_process_start_cannot_be_resealed(self):
        folder = self.witness()
        prepared = W.decode(W.read(folder/'prepared.json'))
        prepared['kernel_clock']['not_before_ticks'] = 42
        (folder/'prepared.json').write_bytes(W.encoded(prepared))
        self.reseal_test_only(folder)
        self.deny('process_must_start_after_prepare')

    def test_fsync_failure_never_creates_complete_witness(self):
        with patch.object(W.os,'fsync',side_effect=OSError('synthetic-fsync-failure')):
            with self.assertRaises(OSError):
                self.witness()
        self.deny('historic_provenance_unrecoverable')

    def test_pipe_bound_failure_never_completes(self):
        with patch.object(W,'LIMIT',64):
            with self.assertRaises(ValueError):
                self.witness()
        self.deny('historic_provenance_unrecoverable')

    def test_original_native_finalizer_bridge_uses_observed_bytes_and_exit(self):
        import capture_integration as bridge
        folder = self.witness()
        f = self.f
        native_path = T.BASE.parents[1]/'native-run/native_run.py'
        N = T.load('offline_original_native_capture',native_path)
        manifest = W.decode(W.read(f.capture/'manifest.json'))
        for name in ('stdout.raw','stderr.raw','execution.json','process.json','receipt.json','result.jsonl'):
            (f.capture/name).unlink()
        identity = W.decode(W.read(folder/'process.json'))
        proc = types.SimpleNamespace(pid=identity['pid'])
        drain = unittest.mock.Mock(return_value=f.execution)
        witness = types.SimpleNamespace(folder=folder,drain=drain)
        receipt = bridge.complete_observed(N,witness,proc,f.capture,manifest)
        drain.assert_called_once_with(proc,timeout=330)
        self.assertTrue(receipt['result_available'])
        self.assertEqual(receipt['execution']['native_exit_code'],1)
        self.assertEqual(W.read(f.capture/'stdout.raw'),W.read(folder/'stdout.raw'))
        proof = f.discover()
        self.assertEqual(proof['native_exit_code'],1)

if __name__ == '__main__':
    unittest.main(verbosity=2)
