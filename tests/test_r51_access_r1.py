"""R1 deterministic real guard spawn/drain tests; account effects remain doubles."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest import mock

BASE=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('r51_r1_common',BASE/'tests/test_r51_access_install.py')
common=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(common)
install=common.install


class GuardR1Tests(unittest.TestCase):
    setUp=common.InstallTests.setUp
    tearDown=common.InstallTests.tearDown
    write=common.InstallTests.write
    preflight_sha=common.InstallTests.preflight_sha

    @classmethod
    def setUpClass(cls):common.InstallTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):common.InstallTests.tearDownClass.__func__(cls)

    def native(self):
        host=install.Host()
        return host,install.Installer(self.files,host,self.package_path)

    def wait_file(self,path):
        deadline=time.monotonic()+4
        while not path.exists() and time.monotonic()<deadline:time.sleep(.02)
        self.assertTrue(path.exists(),'real child did not reach controlled fixture')

    def probe_lock(self,expected):
        code=('import fcntl,os,sys;f=os.open(sys.argv[1],os.O_RDWR)\n'
              'try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);print("ACQUIRED")\n'
              'except BlockingIOError:print("BUSY")\n'
              'finally:os.close(f)')
        result=subprocess.run([sys.executable,'-I','-B','-c',code,
            str(self.files.path(install.STATE+'/.access-install.lock'))],
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=4)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip().decode(),expected)

    def waiting_command(self,stem):
        ready=self.root/(stem+'-ready');release=self.root/(stem+'-release');done=self.root/(stem+'-done')
        code=('import sys,time;from pathlib import Path;'
              'ready,release,done=map(Path,sys.argv[1:]);ready.write_text("READY");'
              'deadline=time.monotonic()+8\n'
              'while not release.exists() and time.monotonic()<deadline:time.sleep(.02)\n'
              'assert release.exists(),"fixture release deadline"\n'
              'done.write_text("DONE")')
        return [sys.executable,'-I','-c',code,str(ready),str(release),str(done)],ready,release,done

    def test_T1_guard_spawned_then_constructor_interrupted_stays_pending_and_locked(self):
        host,instance=self.native();created=[];real=subprocess.Popen
        argv,ready,release,done=self.waiting_command('spawn')
        def spawned_then_interrupted(*args,**kwargs):
            created.append(real(*args,**kwargs))
            raise KeyboardInterrupt('SYNTHETIC Popen constructor fork-exec window')
        try:
            with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock():
                with mock.patch.object(install.subprocess,'Popen',side_effect=spawned_then_interrupted):
                    with self.assertRaises(KeyboardInterrupt):host.run(argv)
                self.assertTrue(getattr(host,'command_pending',False))
            self.wait_file(ready)
            self.probe_lock('BUSY')
        finally:
            release.write_text('RELEASE')
            for process in created:process.communicate(timeout=10)
        self.assertTrue(done.exists())
        self.probe_lock('ACQUIRED')
        # With no returned handle, run cannot itself claim the command drained.
        self.assertTrue(getattr(host,'command_pending',False))

    def test_T1_before_fork_failure_is_conservatively_pending_but_lock_is_recoverable(self):
        host,instance=self.native()
        with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock():
            with mock.patch.object(install.subprocess,'Popen',side_effect=FileNotFoundError('fixture no child')):
                with self.assertRaises(FileNotFoundError):host.run([sys.executable,'-V'])
            self.assertTrue(getattr(host,'command_pending',False))
        self.probe_lock('ACQUIRED')

    def test_T2_first_communicate_interrupt_drains_real_child_before_clearing_pending(self):
        host,instance=self.native();real=subprocess.Popen.communicate;calls=[]
        done=self.root/'drained-marker'
        argv=[sys.executable,'-I','-c','import sys,time;from pathlib import Path;time.sleep(.15);Path(sys.argv[1]).write_text("DONE")',str(done)]
        def interrupt_first(process,*args,**kwargs):
            calls.append('communicate')
            if len(calls)==1:raise KeyboardInterrupt('SYNTHETIC first drain interruption')
            return real(process,*args,**kwargs)
        with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock():
            with mock.patch.object(subprocess.Popen,'communicate',new=interrupt_first):
                with self.assertRaises(KeyboardInterrupt):host.run(argv)
            self.assertEqual(len(calls),2)
            self.assertTrue(done.exists())
            self.assertFalse(host.command_pending)
        self.probe_lock('ACQUIRED')

    def test_T2_second_drain_interrupt_keeps_pending_and_other_process_busy(self):
        host,instance=self.native();real_type=subprocess.Popen;real_communicate=real_type.communicate
        created=[];calls=[];argv,ready,release,done=self.waiting_command('double-interrupt')
        def create(*args,**kwargs):
            process=real_type(*args,**kwargs);created.append(process);return process
        def interrupt_twice(process,*args,**kwargs):
            calls.append('communicate')
            if len(calls)<=2:raise KeyboardInterrupt('SYNTHETIC repeated drain interruption')
            return real_communicate(process,*args,**kwargs)
        try:
            with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock():
                with mock.patch.object(real_type,'communicate',new=interrupt_twice),mock.patch.object(install.subprocess,'Popen',new=create):
                    with self.assertRaises(KeyboardInterrupt):host.run(argv)
                self.assertEqual(len(calls),2)
                self.assertTrue(getattr(host,'command_pending',False))
            self.wait_file(ready);self.probe_lock('BUSY')
        finally:
            release.write_text('RELEASE')
            for process in created:real_communicate(process,timeout=10)
        self.assertTrue(done.exists());self.probe_lock('ACQUIRED')
        self.assertTrue(getattr(host,'command_pending',False))

    def test_T3_pending_apply_preserves_files_and_retains_unknown_after_late_enable(self):
        late_enable=self.host.unexpire
        def interrupt_unexpire():
            self.host.command_pending=True
            raise KeyboardInterrupt('SYNTHETIC unexpire guard outcome unknown')
        before_signals=[]
        with mock.patch.object(self.host,'unexpire',side_effect=interrupt_unexpire),mock.patch.object(self.host,'expire',wraps=self.host.expire) as expire:
            with self.assertRaises(KeyboardInterrupt):self.instance.apply(self.preflight_sha())
            self.assertEqual(expire.call_count,0)
            self.assertEqual(self.instance.receipt()['phase'],'FAILED_ENABLE_COMPLETION_UNCONFIRMED_RESTRICTED_FILES_PRESERVED')
            for path,name,mode in install.SOURCES:self.assertEqual(self.files.read(path),(self.instance.package[name],mode))
            before_signals=list(self.host.signals)
            late_enable()  # Fixture models the already-spawned command landing late.
            self.host.command_pending=False
            self.assertFalse(self.host.is_expired(),'pending is not proof of expiry')
            raw=self.files.read(install.RECEIPT)[0]
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):
                self.instance.recover(install.digest(raw))
            self.assertEqual(expire.call_count,0)
        self.assertFalse(self.host.is_expired())
        self.assertEqual(self.host.signals,before_signals)
        self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
        for path,name,mode in install.SOURCES:
            self.assertEqual(self.files.read(path),(self.instance.package[name],mode))


if __name__=='__main__':unittest.main(verbosity=2)
