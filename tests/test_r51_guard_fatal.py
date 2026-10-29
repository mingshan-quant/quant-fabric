"""Actual guard SIGKILL/orphan-tool fixtures; never native account mutations."""
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

BASE=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('fatal_common',BASE/'tests/test_r51_access_install.py')
common=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(common)
install=common.install


class GuardToolHost(common.PersistentFixtureHost):
    action='unexpire'

    def tool(self):
        code=('import json,sys,time;from pathlib import Path;'
            'state,ready,release,done=map(Path,sys.argv[1:5]);ready.write_text("TOOL_ALIVE");'
            'deadline=time.monotonic()+8\n'
            'while not release.exists() and time.monotonic()<deadline:time.sleep(.02)\n'
            'assert release.exists(),"fixture release deadline"\n'
            'value=json.loads(state.read_text());value["expired"]=(sys.argv[5]=="expire");'
            'state.write_text(json.dumps(value));done.write_text("TOOL_COMPLETED")')
        return install.Host.run(self,[sys.executable,'-I','-c',code,str(self.state),
            str(self.ready),str(self.release),str(self.done),self.action])

    def unexpire(self):
        if self.action=='unexpire':return self.tool()
        return super().unexpire()

    def expire(self):
        if self.action=='expire':return self.tool()
        return super().expire()


class GuardFatalTests(unittest.TestCase):
    setUp=common.InstallTests.setUp
    tearDown=common.InstallTests.tearDown
    write=common.InstallTests.write
    preflight_sha=common.InstallTests.preflight_sha
    persistent=common.InterruptedRecoveryTests.persistent
    reset_signal_fixture=common.InterruptedRecoveryTests.reset_signal_fixture
    kill_at=common.InterruptedRecoveryTests.kill_at

    @classmethod
    def setUpClass(cls):common.InstallTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):common.InstallTests.tearDownClass.__func__(cls)

    def wait_file(self,path):
        deadline=time.monotonic()+4
        while not path.exists() and time.monotonic()<deadline:time.sleep(.02)
        self.assertTrue(path.exists(),'controlled real process did not reach marker')

    def probe_lock(self,expected):
        code=('import fcntl,os,sys;f=os.open(sys.argv[1],os.O_RDWR)\n'
              'try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);print("ACQUIRED")\n'
              'except BlockingIOError:print("BUSY")\n'
              'finally:os.close(f)')
        result=subprocess.run([sys.executable,'-I','-c',code,
            str(self.files.path(install.STATE+'/.access-install.lock'))],stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,timeout=4)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip().decode(),expected)

    def guarded_host(self,action='unexpire'):
        host=GuardToolHost(self.files);host.action=action
        host.ready=self.root/(action+'-ready');host.release=self.root/(action+'-release');host.done=self.root/(action+'-done')
        return host

    def assert_sources_retained(self,instance):
        for path,name,mode in install.SOURCES:
            self.assertEqual(self.files.read(path),(instance.package[name],mode))

    def assert_fresh_apply_refuses_without_overwriting_unknown(self):
        raw=self.files.read(install.RECEIPT)[0]
        host=common.PersistentFixtureHost(self.files)
        fresh=install.Installer(self.files,host,self.package_path)
        with mock.patch.object(host,'expire',wraps=host.expire) as expire,mock.patch.object(host,'unexpire',wraps=host.unexpire) as unexpire:
            with self.assertRaisesRegex(ValueError,'existing_qfmain_requires_receipt_inspection|existing_bootstrap_requires_recovery'):
                fresh.apply('0'*64)
            self.assertEqual(expire.call_count,0);self.assertEqual(unexpire.call_count,0)
        self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
        self.assert_sources_retained(fresh)

    def kill_guard_communicate(self,host,interrupt_first=False):
        actual=subprocess.Popen.communicate;calls=[];killed=[]
        def communicate(process,*args,**kwargs):
            calls.append(1)
            if interrupt_first and len(calls)==1:raise KeyboardInterrupt('fixture first drain interruption')
            if not killed:
                self.wait_file(host.ready);os.kill(process.pid,signal.SIGKILL);killed.append(process.pid)
            return actual(process,*args,**kwargs)
        return communicate,killed

    def test_real_guard_SIGKILL_leaves_tool_alive_and_apply_cannot_claim_expired_or_restore(self):
        host=self.guarded_host();instance=install.Installer(self.files,host,self.package_path)
        self.host,self.instance=host,instance;communicate,killed=self.kill_guard_communicate(host)
        try:
            with mock.patch.object(install,'PYTHON',sys.executable),mock.patch.object(subprocess.Popen,'communicate',new=communicate),mock.patch.object(host,'expire',wraps=host.expire) as expire:
                with self.assertRaises(ValueError):instance.apply(self.preflight_sha())
                self.assertEqual(expire.call_count,0)
            self.assertEqual(len(killed),1);self.assertFalse(host.done.exists())
            self.assertTrue(host.command_pending);self.assertTrue(host.guard_signal_unknown)
            self.probe_lock('ACQUIRED')  # Mutex freedom is no longer completion proof.
            raw=self.files.read(install.RECEIPT)[0];receipt=json.loads(raw)
            self.assertTrue(receipt['guard_signal_unknown']);self.assertTrue(receipt['account_enable_completion_unconfirmed'])
            self.assertEqual(receipt['phase'],'FAILED_GUARD_SIGNAL_UNKNOWN_RESTRICTED_FILES_PRESERVED')
            self.assert_sources_retained(instance)
            fresh=install.Installer(self.files,common.PersistentFixtureHost(self.files),self.package_path)
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):fresh.recover(install.digest(raw))
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
            host.release.write_text('RELEASE');self.wait_file(host.done)
            self.assertFalse(host.is_expired(),'real orphan fixture tool landed late enable')
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):fresh.recover(install.digest(raw))
            self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
            self.assert_sources_retained(instance)
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
        finally:
            host.release.write_text('RELEASE');self.wait_file(host.done)

    def test_installer_SIGKILL_then_guard_SIGKILL_is_blocked_by_durable_enable_unknown(self):
        host=self.guarded_host();self.host=host;self.instance=install.Installer(self.files,host,self.package_path)
        guard_pid=self.root/'owned-guard-pid';real=subprocess.Popen
        def child():
            child_host=self.guarded_host();instance=install.Installer(self.files,child_host,self.package_path)
            def create(*args,**kwargs):
                process=real(*args,**kwargs);guard_pid.write_text(str(process.pid));return process
            with mock.patch.object(install,'PYTHON',sys.executable),mock.patch.object(install.subprocess,'Popen',new=create):
                instance.apply(self.preflight_sha())
        worker=multiprocessing.get_context('fork').Process(target=child);worker.start()
        try:
            self.wait_file(host.ready);self.wait_file(guard_pid)
            os.kill(worker.pid,signal.SIGKILL);worker.join(3);self.assertEqual(worker.exitcode,-signal.SIGKILL)
            self.probe_lock('BUSY')
            os.kill(int(guard_pid.read_text()),signal.SIGKILL)
            # Wait only for the owned guard to close its FD, not for tool expiry.
            deadline=time.monotonic()+4
            while True:
                code=('import fcntl,os,sys;f=os.open(sys.argv[1],os.O_RDWR)\n'
                      'try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)\n'
                      'except BlockingIOError:sys.exit(2)')
                result=subprocess.run([sys.executable,'-I','-c',code,str(self.files.path(install.STATE+'/.access-install.lock'))],timeout=3)
                if result.returncode==0:break
                self.assertLess(time.monotonic(),deadline);time.sleep(.02)
            raw=self.files.read(install.RECEIPT)[0];value=json.loads(raw)
            self.assertEqual(value['phase'],'ACCOUNT_ENABLE_PENDING')
            self.assertFalse(value['guard_signal_unknown'],'dead installer cannot observe guard signal')
            self.assertTrue(value['account_enable_completion_unconfirmed'])
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):self.instance.recover(install.digest(raw))
            self.assert_sources_retained(self.instance)
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
            host.release.write_text('RELEASE');self.wait_file(host.done)
            self.assertFalse(host.is_expired());self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):self.instance.recover(install.digest(raw))
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
        finally:
            host.release.write_text('RELEASE')
            if worker.is_alive():os.kill(worker.pid,signal.SIGKILL);worker.join(3)
            self.wait_file(host.done)

    def test_recovery_guard_signal_is_persisted_and_never_removes_restrictions(self):
        self.persistent();raw=self.kill_at('CONFIG_VALIDATED_ACCOUNT_STILL_EXPIRED')
        host=self.guarded_host('expire');instance=install.Installer(self.files,host,self.package_path)
        communicate,killed=self.kill_guard_communicate(host)
        try:
            with mock.patch.object(install,'PYTHON',sys.executable),mock.patch.object(subprocess.Popen,'communicate',new=communicate):
                with self.assertRaises(ValueError):instance.recover(install.digest(raw))
            self.assertEqual(len(killed),1);value=instance.receipt()
            self.assertTrue(value['guard_signal_unknown'])
            self.assertEqual(value['phase'],'FAILED_GUARD_SIGNAL_UNKNOWN_RESTRICTED_FILES_PRESERVED')
            self.assert_sources_retained(instance)
            blocked=self.files.read(install.RECEIPT)[0]
            fresh=install.Installer(self.files,common.PersistentFixtureHost(self.files),self.package_path)
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):fresh.recover(install.digest(blocked))
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
            host.release.write_text('RELEASE');self.wait_file(host.done)
            self.assert_fresh_apply_refuses_without_overwriting_unknown()
        finally:
            host.release.write_text('RELEASE');self.wait_file(host.done)

        with self.subTest(legacy_interrupted_enable_receipt_without_new_flags=True):
            # A fresh synthetic old-format input, never clearing a live flag.
            self.tearDown();self.setUp();self.host.create_expired_account()
            self.files.directory(install.STATE,0o700)
            legacy={'schema':'qf.r51.access-bootstrap.v1','reader_sha256':install.READER_SHA,
                'main_claim':False,'phase':'FAILED_EXPIRED_FILES_RESTORED',
                'interrupted_from_phase':'ACCOUNT_ENABLE_PENDING',
                'account_created':self.host.account()}
            self.instance.record(legacy);raw=self.files.read(install.RECEIPT)[0]
            with mock.patch.object(self.host,'expire',wraps=self.host.expire) as expire:
                with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):
                    self.instance.recover(install.digest(raw))
                with self.assertRaisesRegex(ValueError,'existing_qfmain_requires_receipt_inspection'):
                    self.instance.apply('0'*64)
                self.assertEqual(expire.call_count,0)
            self.assertEqual(self.files.read(install.RECEIPT)[0],raw)

    def test_signal_during_second_drain_keeps_pending_and_refuses_further_host_commands(self):
        host=self.guarded_host();instance=install.Installer(self.files,host,self.package_path)
        communicate,killed=self.kill_guard_communicate(host,interrupt_first=True)
        try:
            with mock.patch.object(install,'PYTHON',sys.executable),instance.install_lock(),mock.patch.object(subprocess.Popen,'communicate',new=communicate):
                with self.assertRaises(KeyboardInterrupt):host.tool()
                self.assertTrue(host.command_pending);self.assertTrue(host.guard_signal_unknown)
                with self.assertRaisesRegex(ValueError,'no_further_commands'):
                    install.Host.run(host,[sys.executable,'-V'])
            self.assertEqual(len(killed),1);self.probe_lock('ACQUIRED')
        finally:
            host.release.write_text('RELEASE');self.wait_file(host.done)

    def test_rollback_expire_guard_SIGKILL_refreshes_durable_unknown_before_final_phase(self):
        host=self.guarded_host('expire');instance=install.Installer(self.files,host,self.package_path)
        self.host,self.instance=host,instance;policy=host.check_policy
        def fail_after_live_config(controller,config):
            result=policy(controller,config)
            if config==str(self.files.path(install.CONFIG)):
                raise ValueError('SYNTHETIC unrelated validation failure before rollback expire')
            return result
        communicate,killed=self.kill_guard_communicate(host)
        try:
            with mock.patch.object(host,'check_policy',side_effect=fail_after_live_config),mock.patch.object(install,'PYTHON',sys.executable),mock.patch.object(subprocess.Popen,'communicate',new=communicate):
                with self.assertRaisesRegex(ValueError,'unrelated validation failure'):
                    instance.apply(self.preflight_sha())
            self.assertEqual(len(killed),1);self.assertFalse(host.done.exists())
            self.assertTrue(host.guard_signal_unknown);self.probe_lock('ACQUIRED')
            raw=self.files.read(install.RECEIPT)[0];value=json.loads(raw)
            self.assertTrue(value['guard_signal_unknown'])
            self.assertFalse(value['account_enable_completion_unconfirmed'])
            self.assertEqual(value['phase'],'FAILED_GUARD_SIGNAL_UNKNOWN_RESTRICTED_FILES_PRESERVED')
            self.assertTrue(any(item.startswith('expire:')for item in value['rollback_errors']))
            self.assert_sources_retained(instance)
            fresh=install.Installer(self.files,common.PersistentFixtureHost(self.files),self.package_path)
            with self.assertRaisesRegex(ValueError,'requires_independent_orphan_review'):
                fresh.recover(install.digest(raw))
            self.assertEqual(self.files.read(install.RECEIPT)[0],raw)
        finally:
            host.release.write_text('RELEASE');self.wait_file(host.done)


if __name__=='__main__':unittest.main(verbosity=2)
