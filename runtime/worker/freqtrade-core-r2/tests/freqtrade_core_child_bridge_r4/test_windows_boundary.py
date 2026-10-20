"""Bounded scratch/audit/platform-counterexample tests; no FT engine."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import patch

WORKER=Path(__file__).resolve().parents[2]/'runtime/worker'
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
core=load('windows_boundary_core',WORKER/'qf_freqtrade_backtesting_compare.py')
q=core.load_fixed('qf_freqtrade_engineering_compare',core.HELPER_SHA)

def real_audit_probe(root_arg):
    # Fresh subprocess keeps an irreversible audit hook out of the test parent.
    with nullcontext():
        # Parent owns this synthetic directory's cleanup after the audited
        # child exits. No outside-parent TemporaryDirectory finalizer runs
        # under the irreversible scratch-only hook.
        root=Path(root_arg).resolve();scratch=root/'scratch';scratch.mkdir();source=root/'synthetic_source';source.mkdir()
        record={'source_root':str(source)};core.prepare_child_scratch(scratch,q)
        denied,observed=core.install_core_boundary(record,scratch,q)
        socket.gethostname() # no value written to evidence
        with tempfile.NamedTemporaryFile() as f:
            assert Path(f.name).parent==scratch/'tmp';f.write(b'SYNTHETIC_TEMP')
        for action in (lambda:socket.socket(socket.AF_INET,socket.SOCK_STREAM),lambda:subprocess.Popen([sys.executable,'-c','raise SystemExit(99)']),lambda:(source/'blocked.py').write_bytes(b'BLOCKED'),lambda:(root/'outside.txt').write_bytes(b'BLOCKED')):
            try:action()
            except PermissionError:pass
            else:raise AssertionError('guard failed')
        assert not (source/'blocked.py').exists() and not (root/'outside.txt').exists()
        print(json.dumps({'profile':'REAL_STDLIB_LOCAL_HOSTNAME_AND_SCRATCH_ONLY','denied':denied,'observed':observed,'socket_created':False,'nested_process_started':False,'outside_write_completed':False,'native_engine_started':False}))

class WindowsBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.scratch=self.root/'scratch';self.scratch.mkdir();self.source=self.root/'synthetic-source';self.source.mkdir()
        self.record={'source_root':str(self.source)}
    def hook(self):
        hooks=[]
        with patch.object(core.sys,'addaudithook',side_effect=hooks.append):denied,observed=core.install_core_boundary(self.record,self.scratch,q)
        return hooks[0],denied,observed
    def test_local_hostname_only_is_metadata_without_hostname_value(self):
        hook,denied,observed=self.hook();hook('socket.gethostname',())
        self.assertEqual(denied,[]);self.assertEqual(observed,[{'event':'socket.gethostname','operation':'LOCAL_METADATA','hostname_value_recorded':False}])
    def test_socket_dns_connect_and_nested_process_remain_rejected(self):
        hook,denied,_=self.hook()
        for event in ('socket.__new__','socket.connect','socket.getaddrinfo','socket.gethostbyname','subprocess.Popen','os.system','os.exec','os.posix_spawn'):
            with self.assertRaisesRegex(PermissionError,'network_or_nested_process'):hook(event,('SYNTHETIC_SECRET_ENDPOINT',))
        self.assertEqual(len(denied),8);self.assertNotIn('SYNTHETIC_SECRET_ENDPOINT',json.dumps(denied))
    def test_nul_is_not_permitted_to_enable_shell_probe(self):
        hook,denied,_=self.hook()
        # Actual Windows nul opens are not executed on Linux; original event is
        # replayed through the identical path/write policy, with no device allow.
        with self.assertRaisesRegex(PermissionError,'write_outside_scratch'):hook('open',('nul','w',os.O_WRONLY))
        self.assertEqual(denied[0]['operation'],'WRITE')
        self.assertEqual(denied[0]['path']['role'],'OUTSIDE_BOUND_ROOTS')
    def test_source_venv_outside_project_writes_remain_rejected_with_roles(self):
        hook,denied,_=self.hook()
        paths=[self.source/'code.py',Path(sys.prefix)/'site-packages'/'blocked.py',self.root/'SYNTHETIC_SECRET_OUTSIDE.txt']
        for p in paths:
            with self.assertRaisesRegex(PermissionError,'write_outside_scratch'):hook('open',(str(p),'w',os.O_WRONLY))
        self.assertEqual([r['path']['role'] for r in denied],['SOURCE_ROOT','VENV','OUTSIDE_BOUND_ROOTS'])
        self.assertTrue(all(r['operation']=='WRITE' and r['callers'] for r in denied))
        self.assertNotIn('SYNTHETIC_SECRET_OUTSIDE',json.dumps(denied));self.assertNotIn(str(self.root),json.dumps(denied))
    def test_private_config_read_inside_scratch_still_rejected_redacted(self):
        hook,denied,_=self.hook()
        with self.assertRaisesRegex(PermissionError,'private_config_forbidden'):hook('open',(str(self.scratch/'.env'),'r',0))
        self.assertEqual(denied[0]['path'],{'role':'PRIVATE_CONFIG','relative_path':'<redacted>'})
    def test_denial_and_caller_diagnostics_bounded(self):
        hook,denied,_=self.hook()
        for _ in range(40):
            with self.assertRaises(PermissionError):hook('open',(str(self.root/'SYNTHETIC_SECRET.txt'),'w',os.O_WRONLY))
        self.assertEqual(len(denied),20);self.assertTrue(all(len(r['callers'])<=6 for r in denied))
        self.assertLess(len(json.dumps(denied).encode()),65536)
    def test_temp_cache_home_log_paths_rebound_inside_fresh_scratch(self):
        previous=tempfile.tempdir
        try:
            with patch.dict(os.environ,{'TEMP':str(self.root/'old-system-temp'),'TMP':str(self.root/'old-system-temp')},clear=False):
                tempfile.tempdir=str(self.root/'old-system-temp')
                result=core.prepare_child_scratch(self.scratch,q)
                for key,rel in result['environment_roles'].items():self.assertEqual(os.environ[key],str(self.scratch/rel))
                self.assertEqual(Path(tempfile.gettempdir()),self.scratch/'tmp')
                with tempfile.NamedTemporaryFile() as f:self.assertEqual(Path(f.name).parent,self.scratch/'tmp')
                enums=SimpleNamespace(RunMode=SimpleNamespace(BACKTEST='BACKTEST'),TradingMode=SimpleNamespace(FUTURES='FUTURES'),MarginMode=SimpleNamespace(ISOLATED='ISOLATED'),CandleType=SimpleNamespace(FUTURES='FUTURES'))
                cfg=core.config(self.scratch,enums);self.assertEqual(cfg['logfile'],str(self.scratch/'logs/core.log'));self.assertEqual(cfg['fee'],0.001)
                self.assertNotIn('old-system-temp',json.dumps(result))
        finally:tempfile.tempdir=previous
    def test_scratch_link_to_outside_is_rejected(self):
        outside=self.root/'outside-home';outside.mkdir()
        try:(self.scratch/'home').symlink_to(outside,target_is_directory=True)
        except (OSError,NotImplementedError):self.skipTest('symlink privilege unavailable')
        with self.assertRaisesRegex(ValueError,'scratch_link'):core.prepare_child_scratch(self.scratch,q)
        self.assertEqual(list(outside.iterdir()),[])
    def test_official_cpython311_win32_ver_falls_back_to_native_without_shell(self):
        class SyntheticNativeVersion(tuple):
            platform_version=(10,0,19045);service_pack_major=0;product_type=1
        winver=SyntheticNativeVersion((10,0,19045,2,''));namespace={'_syscmd_ver':core._without_platform_shell_probe,'_WIN32_CLIENT_RELEASES':{(10,0):'10'},'_WIN32_SERVER_RELEASES':{}}
        fragment=Path(__file__).with_name('cpython311_win32_ver_excerpt.py').read_text();exec(compile(fragment,'OFFICIAL_CPYTHON311_FIXED_EXCERPT','exec'),namespace)
        with patch.object(sys,'getwindowsversion',return_value=winver,create=True),patch.object(subprocess,'check_output',side_effect=AssertionError('SHELL_FORBIDDEN')) as shell:
            result=namespace['win32_ver']()
        self.assertEqual(result[:2],('10','10.0.19045'));shell.assert_not_called()
        self.assertEqual(core._without_platform_shell_probe('win32','existing','existing'),('win32','existing','existing'))
    def test_non_windows_does_not_override_platform(self):
        if sys.platform=='win32':self.skipTest('non-Windows branch only')
        restore,evidence=core.install_platform_metadata_probe(q);self.assertIsNone(restore);self.assertIs(evidence['shell_probe_override'],False)
    def test_real_audit_hook_local_metadata_temp_and_negative_controls(self):
        probe=self.root/'real-audit-probe';probe.mkdir()
        p=subprocess.run([sys.executable,'-B','-I',str(Path(__file__).resolve()),'--real-audit-probe',str(probe)],capture_output=True,text=True,timeout=15,env={'PATH':os.defpath,'PYTHONDONTWRITEBYTECODE':'1'})
        Path(__file__).with_name('REAL_AUDIT_EVIDENCE.json').write_text(json.dumps({'native_stdout':p.stdout[:65536],'native_stderr':p.stderr[:65536],'stdout_bytes':len(p.stdout.encode()),'stderr_bytes':len(p.stderr.encode()),'returncode':p.returncode,'scope':'Linux stdlib audit probe, not Windows or native Backtesting qualification'},indent=2)+'\n')
        self.assertEqual(p.returncode,0,p.stderr[:2048]);self.assertLessEqual(len(p.stdout.encode()),65536);self.assertLessEqual(len(p.stderr.encode()),65536);evidence=json.loads(p.stdout)
        self.assertEqual(len(evidence['denied']),4);self.assertTrue(any(r['event']=='socket.gethostname' for r in evidence['observed']))
        self.assertIs(evidence['native_engine_started'],False)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--real-audit-probe':real_audit_probe(sys.argv[2])
    else:unittest.main(verbosity=2)
