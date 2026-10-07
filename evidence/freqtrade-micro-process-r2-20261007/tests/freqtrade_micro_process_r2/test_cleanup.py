"""Post-spawn fault tests: controlled doubles, no provider/Freqtrade/Worker."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

MODULE=Path(__file__).resolve().parents[2]/'runtime/worker/qf_freqtrade_engineering_compare.py'
spec=importlib.util.spec_from_file_location('q',MODULE);q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)


class Process:
    pid=123;returncode=None
    def __init__(self,unknown=False,signal_error=False):self.unknown=unknown;self.signal_error=signal_error;self.calls=[]
    def poll(self):return self.returncode
    def terminate(self):
        self.calls.append('terminate')
        if self.signal_error:raise PermissionError('SYNTHETIC_SIGNAL_DENIAL')
    def kill(self):
        self.calls.append('kill')
        if self.signal_error:raise PermissionError('SYNTHETIC_SIGNAL_DENIAL')
    def wait(self,timeout):
        self.calls.append(('wait',timeout))
        if self.unknown:raise subprocess.TimeoutExpired('FIXED_CHILD',timeout)
        self.returncode=-15;return -15


class Tests(unittest.TestCase):
    def records(self):return [dict(version=v,python='/trusted/venv/python',python_sha256='a'*64,source_root='/trusted/source',sys_prefix='/trusted/venv') for v in ('2026.8','2026.9')]
    def run_case(self,proc,fault):
        with tempfile.TemporaryDirectory() as d:
            original_write=Path.write_bytes;original_stat=Path.stat;writes=[]
            def write(path,body):
                writes.append(path.name)
                if fault=='save' and path.name=='receipt.json' and b'RUNNING' in body:raise PermissionError('SYNTHETIC_SAVE_DENIAL')
                return original_write(path,body)
            def stat(path,*a,**kw):
                if fault=='stat' and path.name=='stdout.txt':raise OSError('SYNTHETIC_STAT_FAILURE')
                return original_stat(path,*a,**kw)
            times=iter([0,.1,.2,2,3])
            with patch.object(q,'validate_runtime',side_effect=lambda r:r),patch.object(q.subprocess,'Popen',return_value=proc) as launch,patch.object(Path,'write_bytes',write),patch.object(Path,'stat',stat),patch.object(q.time,'monotonic',side_effect=lambda:next(times,3)):
                r=q.run_comparison(self.records(),d,run_name='qf-ft-engineering-cleanup',timeout_seconds=1)
            self.assertEqual(launch.call_count,1)
            return r,writes

    def test_timeout_signal_permission_error_without_exit_is_unknown(self):
        p=Process(unknown=True,signal_error=True);r,_=self.run_case(p,'timeout')
        self.assertEqual(r['status'],'UNKNOWN');self.assertFalse(r['slots'][0]['exit_confirmed'])
        self.assertEqual(p.calls,['terminate',('wait',1),'kill',('wait',2)])

    def test_failed_signal_but_wait_confirms_exit_is_held(self):
        p=Process(signal_error=True);r,_=self.run_case(p,'timeout')
        self.assertEqual(r['status'],'HELD');self.assertTrue(r['slots'][0]['exit_confirmed'])
        self.assertEqual(r['slots'][0]['exit_code'],-15)

    def test_stat_failure_always_cleans_spawned_child(self):
        p=Process();r,_=self.run_case(p,'stat')
        self.assertEqual(r['status'],'HELD');self.assertTrue(r['slots'][0]['exit_confirmed'])
        self.assertIn('terminate',p.calls)

    def test_stat_failure_with_unconfirmed_exit_is_unknown(self):
        p=Process(unknown=True);r,_=self.run_case(p,'stat')
        self.assertEqual(r['status'],'UNKNOWN');self.assertFalse(r['slots'][0]['exit_confirmed'])

    def test_running_save_failure_cleans_and_never_retries_partial_write(self):
        p=Process();r,writes=self.run_case(p,'save')
        self.assertEqual(r['status'],'UNKNOWN');self.assertTrue(r['slots'][0]['exit_confirmed'])
        self.assertEqual(r['persistence'],'FAILED_OR_PARTIAL_NO_RETRY')
        self.assertEqual(writes.count('receipt.json'),3) # PRECHECK, PREPARED, failed RUNNING

    def test_running_save_failure_unconfirmed_process_stays_unknown(self):
        p=Process(unknown=True,signal_error=True);r,_=self.run_case(p,'save')
        self.assertEqual(r['status'],'UNKNOWN');self.assertFalse(r['slots'][0]['exit_confirmed'])

    def test_poll_oserror_falls_back_to_wait(self):
        p=Process();p.poll=lambda:(_ for _ in ()).throw(OSError('SYNTHETIC_POLL'))
        state={'status':'RUNNING'};self.assertTrue(q.confirm_child_exit(p,state))
        self.assertIn('poll:OSError',state['cleanup_errors']);self.assertEqual(state['status'],'EXIT_CONFIRMED')

    def test_wait_oserror_and_kill_permission_error_never_infer_exit(self):
        p=Process(signal_error=True);p.wait=lambda timeout:(_ for _ in ()).throw(OSError('SYNTHETIC_WAIT'))
        state={'status':'RUNNING'};self.assertFalse(q.confirm_child_exit(p,state))
        self.assertEqual(state['status'],'UNKNOWN_PROCESS_EXIT')

    def test_already_exited_child_not_signalled(self):
        p=Process();p.returncode=0;state={'status':'RUNNING'}
        self.assertTrue(q.confirm_child_exit(p,state));self.assertEqual(p.calls,[]);self.assertEqual(state['exit_code'],0)

    def test_noninteger_exit_not_confirmation(self):
        p=Process(unknown=True);p.returncode=True;state={}
        self.assertFalse(q.confirm_child_exit(p,state))


if __name__=='__main__':unittest.main(verbosity=2)
