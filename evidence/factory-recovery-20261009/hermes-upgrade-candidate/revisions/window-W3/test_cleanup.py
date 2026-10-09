import ast
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

B=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('maintenance_window',B/'maintenance_window.py')
w=importlib.util.module_from_spec(s);sys.modules['maintenance_window']=w;s.loader.exec_module(w)
s=importlib.util.spec_from_file_location('observer_w3',B/'observe_window_service.py')
observer=importlib.util.module_from_spec(s);s.loader.exec_module(observer)


class CleanupTests(unittest.TestCase):
    def fake(self,wait):
        return SimpleNamespace(pid=987654,returncode=None,wait=wait)

    def test_esrch_keeps_primary_and_durable_failed(self):
        with tempfile.TemporaryDirectory(dir=B) as directory:
            path=Path(directory)/'receipt.json';out={}
            with patch.object(signal,'pidfd_send_signal',side_effect=ProcessLookupError('fixture ESRCH'),create=True):
                w.fail_window(path,out,RuntimeError('PRIMARY'),self.fake(lambda timeout:0),77)
            result=json.loads(path.read_text())
            self.assertEqual(result['error'],'PRIMARY')
            self.assertEqual(result['primary_error']['type'],'RuntimeError')
            self.assertIn('FAILED_KEEP_STOPPED',[e['event'] for e in result['events']])
            self.assertEqual(result['cleanup_errors'][0]['type'],'ProcessLookupError')
            self.assertTrue(result['native_cleanup']['reaped'])

    def test_term_kill_waits_are_finite_and_unreaped_is_held(self):
        waits=[]
        def wait(timeout):
            waits.append(timeout);raise subprocess.TimeoutExpired('fixture',timeout)
        with patch.object(signal,'pidfd_send_signal',create=True) as send:
            result=w.cleanup_child(self.fake(wait),77,.05,.05)
        self.assertEqual([c.args[1] for c in send.call_args_list],[signal.SIGTERM,signal.SIGKILL])
        self.assertEqual(len(waits),2)
        self.assertTrue(all(0<x<=.05 for x in waits))
        self.assertEqual(result['status'],'HELD_NATIVE_CHILD_NOT_REAPED')
        self.assertFalse(result['reaped'])

    def test_no_pidfd_never_signals_unrelated_numeric_pid(self):
        def wait(timeout):raise subprocess.TimeoutExpired('fixture',timeout)
        with patch.object(signal,'pidfd_send_signal',create=True) as send,patch.object(os,'killpg') as group:
            result=w.cleanup_child(self.fake(wait),None,.01,.01)
        send.assert_not_called();group.assert_not_called()
        self.assertTrue(result['held'])

    def test_already_reaped_is_not_signalled(self):
        child=SimpleNamespace(pid=987654,returncode=0)
        with patch.object(signal,'pidfd_send_signal',create=True) as send:
            result=w.cleanup_child(child,None)
        send.assert_not_called();self.assertTrue(result['reaped'])

    def test_exact_exception_finally_preserves_primary_and_held(self):
        tree=ast.parse((B/'maintenance_window.py').read_bytes())
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        boundary=next(n for n in main.body if isinstance(n,ast.Try))
        probe=ast.Try(body=[ast.Raise(exc=ast.Name(id='injected',ctx=ast.Load()))],
                      handlers=copy.deepcopy(boundary.handlers),orelse=[],finalbody=copy.deepcopy(boundary.finalbody))
        code=compile(ast.fix_missing_locations(ast.Module(body=[probe],type_ignores=[])),'exact_W3_failure_boundary','exec')
        def wait(timeout):raise subprocess.TimeoutExpired('fixture',timeout)
        with tempfile.TemporaryDirectory(dir=B) as directory:
            path=Path(directory)/'receipt.json';primary=RuntimeError('PRIMARY_TIMEOUT')
            env={'injected':primary,'proc':self.fake(wait),'pidfd':77,'primary':None,'out':{},'receipt':path,
                 'fds':[],'time':time,'t':time.monotonic(),'os':SimpleNamespace(close=lambda fd:None),
                 'fail_window':w.fail_window,'preserve_receipt':w.preserve_receipt,'error_record':w.error_record}
            with patch.object(signal,'pidfd_send_signal',side_effect=ProcessLookupError('ESRCH'),create=True),contextlib.redirect_stdout(io.StringIO()):
                try:exec(code,env)
                except BaseException as exc:self.assertIs(exc,primary)
                else:self.fail('primary swallowed')
            result=json.loads(path.read_text())
            self.assertEqual(result['stage'],'WINDOW_EXIT_HELD_NATIVE_CHILD_NOT_REAPED')
            self.assertEqual(result['error'],'PRIMARY_TIMEOUT')
            self.assertFalse(result['phase_sequence_passed'])

    def test_receipt_failure_does_not_replace_primary(self):
        out={}
        with patch.object(w,'durable_receipt',side_effect=OSError('disk fixture')):
            w.fail_window(Path('/unused-not-opened'),out,RuntimeError('PRIMARY'),None,None)
        self.assertEqual(out['error'],'PRIMARY')
        self.assertTrue(out['cleanup_errors'])

    @unittest.skipUnless(hasattr(os,'pidfd_open') and hasattr(signal,'pidfd_send_signal'),'Linux pidfd test requires actual Hub')
    def test_real_term_and_kill_owned_children_bounded(self):
        records=[]
        for ignore_term in (False,True):
            code='import signal,time;'+('signal.signal(signal.SIGTERM,signal.SIG_IGN);' if ignore_term else '')+'print("READY",flush=True);time.sleep(30)'
            child=subprocess.Popen([sys.executable,'-B','-c',code],stdout=subprocess.PIPE,text=True,start_new_session=True)
            fd=os.pidfd_open(child.pid,0)
            try:
                self.assertTrue(select.select([child.stdout],[],[],2)[0])
                self.assertEqual(child.stdout.readline().strip(),'READY')
                start=time.monotonic();result=w.cleanup_child(child,fd,.2,.3);elapsed=time.monotonic()-start
                self.assertTrue(result['reaped'],result)
                self.assertLess(elapsed,1.5)
                self.assertEqual(result['returncode'],-int(signal.SIGKILL if ignore_term else signal.SIGTERM))
                records.append({'case':'KILL_after_TERM_ignored' if ignore_term else 'TERM_responsive',
                    'elapsed_seconds':elapsed,'term_budget':.2,'kill_budget':.3,'result':result})
            finally:
                if child.returncode is None:
                    signal.pidfd_send_signal(fd,signal.SIGKILL)
                    child.wait(timeout=1)
                os.close(fd);child.stdout.close()
        (B/'REAL_CHILD_RESULTS.json').write_text(json.dumps(records,indent=2)+'\n')

    def test_frozen_w3_and_root_layout(self):
        raw=(B/'maintenance_window.py').read_bytes()
        root=B.parents[1]
        for path in (B/'maintenance_window.py',root/'maintenance_window.py'):
            namespace={'__file__':str(path),'__name__':'layout_fixture_not_main'}
            exec(compile(raw,str(path),'exec'),namespace)
            self.assertEqual(namespace['B'],root)

    def test_generation_mismatch_and_match_not_claimed_as_go(self):
        self.assertIs(observer.generation_observation('/old/python','/new/python')['generation_match'],False)
        self.assertIsNone(observer.generation_observation('/new/python','/new/python')['generation_match'])
        self.assertIs(observer.generation_observation('/new/python (deleted)','/new/python')['generation_match'],False)

    def test_actual_observer_receipt_marks_old_interpreter_mismatch(self):
        with tempfile.TemporaryDirectory(dir=B) as directory:
            root=Path(directory);base=root/'candidate';(base/'window-runs').mkdir(parents=True)
            (base/'production-transaction-R2').mkdir()
            target=root/'target';target.mkdir();qroot=root/'quant'
            pointer=qroot/'06_services/hermes/hermes-agent';pointer.parent.mkdir(parents=True);pointer.symlink_to(target)
            driver=base/'production-transaction-R2/journal.json'
            driver.write_text(json.dumps({'phase':'COMMITTED_SERVICE_STILL_STOPPED','candidate':{'source':str(target),'python_resolved':'/fixture/new-python'}}))
            receipt=base/'window-runs/own.json'
            receipt.write_text(json.dumps({'entry_sha256':w.digest(Path(w.__file__)),'entry_pid':100001,
                'driver_journal':{'path':str(driver),'sha256':w.digest(driver)}}))
            procroot=root/'proc';(procroot/'100002').mkdir(parents=True)
            original=Path;readlink=os.readlink
            def paths(*parts):
                p=original(*parts)
                return procroot.joinpath(*p.parts[2:]) if str(p).startswith('/proc/') else p
            def links(p,*args,**kwargs):
                return '/fixture/old-python' if str(p)=='/proc/100002/exe' else readlink(p,*args,**kwargs)
            service='ActiveState=active\nSubState=running\nMainPID=100002\nNRestarts=0\nExecMainStartTimestampMonotonic=1'
            with patch.object(w,'B',base),patch.object(w,'ROOT',qroot),patch.object(w,'readcmd',return_value=service),\
                 patch.object(observer,'Path',paths),patch.object(observer.os,'readlink',side_effect=links),\
                 patch.object(sys,'argv',['observe','--journal',str(receipt)]),contextlib.redirect_stdout(io.StringIO()):
                observer.main()
            out=json.loads(receipt.read_text())
            self.assertEqual(out['stage'],'SERVICE_STARTED_OBSERVED_GENERATION_MISMATCH')
            self.assertIs(out['service_observation']['generation_match'],False)
            self.assertFalse(out['whole_upgrade_accepted'])


if __name__=='__main__':unittest.main(verbosity=2)
