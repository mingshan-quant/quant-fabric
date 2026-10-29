"""Local private fixture only; no Root, systemctl, service, DB or network calls."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
def module(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
M = module('fixed_forward', HERE/'tools/r53_native_view_recheck.py')
B = module('fixed_builder', HERE/'tools/r53_native_view_recheck_build.py')
REAL = json.loads(B.SPEC.read_bytes())

class Host:
    def __init__(self):
        self.actions=[];self.op=None;self.fail=None;self.checks=[]
    def old_preimage(self):
        self.checks.append('preimage')
        if self.fail=='CAS':raise M.Unknown('CAS_CHANGED')
    def identity(self):return {'instance-id':'SYNTHETIC_NOT_DEPLOYED'}
    def original_sources(self):self.checks.append('old_sources')
    def immutable(self):self.checks.append('immutable');return 'UNVERIFIED'
    def child(self):self.checks.append('child');return {'MainPID':'3209920','birth':173023173}
    def unit(self, name):return {'LoadState':'not-found','MainPID':'0','ControlPID':'0'}
    def stop_once(self, pid, birth):
        self.actions.append(('stop',pid,birth,self.op.state['phase']))
        if self.fail=='stop':raise M.Unknown('stop_UNKNOWN')
        if self.fail=='stop_interrupt':raise KeyboardInterrupt()
    def start_once(self, script):
        self.actions.append(('start',script,self.op.state['phase']))
        if self.fail=='start':raise M.Unknown('start_UNKNOWN')
        if self.fail=='start_interrupt':raise KeyboardInterrupt()
        return {'pid':424242,'birth':999999}
    def new_parent(self, identity, release=None):
        self.checks.append(('new',identity,release))
        if self.fail=='parent':raise M.Unknown('parent_CHANGED')

class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.f=M.Files(self.root,os.getuid());self.s=copy.deepcopy(REAL)
        self.raws={k:('SYNTHETIC_NOT_DEPLOYED:'+k+'\n').encode()for k in REAL['candidate_files']}
        self.s['candidate_files']={k:B.pin(v)for k,v in self.raws.items()}
        self.raws.update(B.assets(self.s));self.delivery=B.metadata(self.s)
        self.pinpatch=patch.object(M,'DELIVERY_SHA256',M.sha(self.delivery));self.pinpatch.start()
        for path in (M.STAGE,Path(self.s['new_release']).parent,Path(self.s['new_parent_script']).parent):
            self.f.path(path).mkdir(mode=0o700,parents=True,exist_ok=True)
        self.f.create(M.STAGE/'DELIVERY.json',self.delivery)
        for rel,raw in self.raws.items():
            self.f.path(M.STAGE/'payload'/rel).parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            self.f.create(M.STAGE/'payload'/rel,raw)
        self.h=Host();self.op=M.Operation(self.s,self.f,self.h);self.h.op=self.op
    def tearDown(self):self.pinpatch.stop();self.temp.cleanup()
    def stage(self):self.op.stage();self.assertEqual(self.op.state['phase'],'STAGED_NO_SERVICE_ACTION')
    def state(self):return M.decode(self.f.read(M.STAGE/'STATE.json',private=True))

class FixedContract(unittest.TestCase):
    def test_spec_and_delivery_wholepins(self):
        self.assertEqual(M.sha(B.SPEC.read_bytes()),M.SPEC_SHA256)
        self.assertEqual(M.sha(B.metadata(REAL)),M.DELIVERY_SHA256)
        self.assertEqual(len(REAL['actual_files']),27)
        changed=[k for k in REAL['actual_files']if REAL['actual_files'][k]!=REAL['candidate_files'][k]]
        self.assertEqual(changed,['executor/account_native_root.py'])
    def test_actual_mixed_sources_not_whole_HEAD(self):
        self.assertEqual(REAL['actual_files']['executor/intake_v1.py']['sha256'],'b587b3391e904ccd3b3c3074e2ef697dc1801eb4f697cd82d6b58c6880c4efa0')
        self.assertEqual(REAL['actual_files']['executor/rejected_retention_v1.py']['bytes'],33245)
        self.assertFalse(REAL['whole_HEAD_claimed'])
    def test_wrapper_and_manifest_are_deterministic_and_compile(self):
        assets=B.assets(REAL);self.assertEqual(assets,B.assets(REAL))
        compile(assets['PARENT.py'],'fixed-wrapper','exec')
        manifest=json.loads(assets['SOURCE_MANIFEST.json']);self.assertFalse(manifest['whole_HEAD_claimed'])
        self.assertEqual(manifest['files'],REAL['candidate_files'])
        self.assertIn(REAL['config']['sha256'].encode(),assets['PARENT.py'])
        self.assertIn(REAL['execution_manifest']['sha256'].encode(),assets['PARENT.py'])
    def test_original_service_scope_and_two_binds_retained(self):
        p=REAL['properties'];self.assertIn('MemoryMax=134217728',p);self.assertIn('CPUQuota=25%',p)
        self.assertIn('TasksMax=32',p);self.assertIn('NoNewPrivileges=yes',p);self.assertIn('ProtectHome=tmpfs',p)
        self.assertEqual(sum(x.startswith('BindReadOnlyPaths=')for x in p),2)
        self.assertEqual(REAL['units'][M.PARENT]['MainPID'],'3210301')
        self.assertEqual(REAL['units'][M.CHILD]['birth'],173023173)
        self.assertFalse(REAL['incident']['target_is_selected'])
    def test_fixed_cli_rejects_path_or_retry_override(self):
        for argv in (['--root','/tmp'],['--adopt','--force'],['--restart'],['--rollback']):
            with self.assertRaisesRegex(M.Unknown,'fixed_cli'):M.main(argv)
    def test_JSON_duplicate_and_nonfinite_refused(self):
        for raw in (b'{"x":1,"x":2}',b'{"x":NaN}'):
            with self.assertRaises(M.Unknown):M.decode(raw)

class FixedIdentity(unittest.TestCase):
    def identity(self, values):
        class Response:
            status=200
            def __init__(self,url,raw):self.url,self.raw=url,raw
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def geturl(self):return self.url
            def read(self,n):self.bound=n;return self.raw[:n]
        class Opener:
            def __init__(self):self.calls=[]
            def open(self,url,timeout):
                self.calls.append((url,timeout));return Response(url,values[url.rsplit('/',1)[1]])
        op=Opener()
        with patch.object(M.urllib.request,'build_opener',return_value=op)as factory,patch.object(M.socket,'gethostname',return_value='cloud-hub-01'):
            result=M.Host(REAL,None).identity()
            self.assertEqual(factory.call_args.args[0].proxies,{})
            self.assertEqual(len(op.calls),3);self.assertTrue(all(x[1]==3 for x in op.calls))
            return result
    def test_existing_three_fixed_IMDS_fields_match_only_actual_ECS(self):
        d={'instance-id':b'i-j6c5p1lit9c8w4oq4wlr','region-id':b'cn-hongkong','eipv4':b'47.239.19.85'}
        self.assertEqual(self.identity(d)['eipv4'],'47.239.19.85')
    def test_wrong_instance_is_refused_despite_same_ledger_or_EIP(self):
        d={'instance-id':b'i-other','region-id':b'cn-hongkong','eipv4':b'47.239.19.85'}
        with self.assertRaisesRegex(M.Unknown,'ECS_identity'):self.identity(d)
    def test_IMDS_257byte_reply_refused(self):
        with self.assertRaisesRegex(M.Unknown,'IMDS_bound'):self.identity({'instance-id':b'x'*257})

class Staging(Fixture):
    def test_stage_is_create_only_and_has_no_service_action(self):
        self.stage();self.op.installed();self.assertEqual(self.h.actions,[])
        with self.assertRaisesRegex(M.Unknown,'existing_receipt'):self.op.stage()
    def test_wrong_delivery_wholehash_rejected_before_install(self):
        M.DELIVERY_SHA256='0'*64
        with self.assertRaisesRegex(M.Unknown,'fixed_delivery'):self.op.stage()
        self.assertFalse(self.f.path(self.s['new_release']).exists());self.assertEqual(self.h.actions,[])
    def test_one_source_wrong_rejected_before_install(self):
        p=self.f.path(M.STAGE/'payload'/next(iter(self.s['candidate_files'])));p.write_bytes(b'WRONG')
        with self.assertRaisesRegex(M.Unknown,'file_pin'):self.op.stage()
        self.assertFalse(self.f.path(self.s['new_release']).exists());self.assertEqual(self.h.actions,[])
    def test_existing_partial_install_is_inspect_only(self):
        self.f.path(self.s['new_release']).mkdir()
        with self.assertRaisesRegex(M.Unknown,'existing_install'):self.op.stage()
        self.assertIsNone(self.op.state)
    def test_symlink_source_or_parent_rejected(self):
        rel=next(iter(self.s['candidate_files']));p=self.f.path(M.STAGE/'payload'/rel);p.unlink();p.symlink_to(self.root/'unknown')
        with self.assertRaises(OSError):self.op.stage()
        self.assertEqual(self.h.actions,[])
    def test_nonroot_writable_directory_rejected_without_output(self):
        p=self.f.path(M.STAGE/'payload');p.chmod(0o777)
        with self.assertRaisesRegex(M.Unknown,'untrusted_directory'):self.op.stage()
        self.assertFalse(self.f.path(self.s['new_release']).exists())
    def test_installed_extra_module_refuses_adoption(self):
        self.stage();self.f.create(Path(self.s['new_release'])/'sitecustomize.py',b'UNKNOWN\n')
        with self.assertRaisesRegex(M.Unknown,'extra_or_missing'):self.op.adopt()
        self.assertEqual(self.h.actions,[])

class CgroupLayout(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        for name in ('memory','cpu,cpuacct','pids'):(self.root/name/'system.slice').mkdir(parents=True)
        self.h=M.Host(REAL,None,cgroup_root=self.root)
        self.h.unit=lambda _: {'LoadState':'not-found','ActiveState':'inactive','MainPID':'0','ControlPID':'0'}
        self.h.birth=lambda _: (_ for _ in ()).throw(FileNotFoundError())
    def tearDown(self):self.temp.cleanup()
    def group(self,name,raw=b''):
        p=self.root/name/'system.slice'/M.PARENT;p.mkdir();(p/'cgroup.procs').write_bytes(raw)
    def test_three_removed_cgroup_dirs_with_absent_unit_and_dead_birth_are_empty(self):
        self.assertTrue(self.h.stopped_slot_empty(3210301,173030584))
    def test_three_visible_empty_cgroups_are_empty(self):
        for name in ('memory','cpu,cpuacct','pids'):self.group(name)
        self.assertTrue(self.h.stopped_slot_empty(3210301,173030584))
    def test_partial_missing_cgroup_not_accepted(self):
        self.group('memory');self.assertFalse(self.h.stopped_slot_empty(3210301,173030584))
    def test_any_visible_member_refuses_even_if_unit_absent(self):
        self.group('memory',b'123\n')
        with self.assertRaisesRegex(M.Unknown,'nonempty'):self.h.stopped_slot_empty(3210301,173030584)
    def test_absent_cgroups_cannot_hide_loaded_unit_or_original_birth(self):
        self.h.unit=lambda _: {'LoadState':'loaded','ActiveState':'inactive','MainPID':'0','ControlPID':'0'}
        with self.assertRaises(M.Unknown):self.h.stopped_slot_empty(3210301,173030584)
        self.h.unit=lambda _: {'LoadState':'not-found','ActiveState':'inactive','MainPID':'0','ControlPID':'0'}
        self.h.birth=lambda _:173030584
        with self.assertRaisesRegex(M.Unknown,'still_alive'):self.h.stopped_slot_empty(3210301,173030584)

class Transition(Fixture):
    def test_CAS_failure_has_zero_service_calls(self):
        self.stage();self.h.fail='CAS'
        with self.assertRaisesRegex(M.Unknown,'CAS_CHANGED'):self.op.adopt()
        self.assertEqual(self.h.actions,[]);self.assertEqual(self.state()['phase'],'STAGED_NO_SERVICE_ACTION')
    def test_single_stop_then_single_start_and_no_health_claim(self):
        self.stage();self.op.adopt()
        self.assertEqual([x[0]for x in self.h.actions],['stop','start'])
        self.assertEqual(self.h.actions[0][-1],'STOP_PENDING');self.assertEqual(self.h.actions[1][-1],'START_PENDING')
        self.assertEqual(self.state()['phase'],'ADOPTED_NOT_HEALTH_ASSERTED')
        with self.assertRaises(M.Unknown):self.op.adopt()
        self.assertEqual(len(self.h.actions),2)
    def test_stop_unknown_never_sends_start_or_auto_rollback(self):
        self.stage();self.h.fail='stop'
        with self.assertRaises(M.Unknown):self.op.adopt()
        self.assertEqual([x[0]for x in self.h.actions],['stop']);self.assertEqual(self.state()['phase'],'UNKNOWN_INSPECT_ONLY')
        self.assertEqual(self.state()['interrupted_from'],'STOP_PENDING')
        with self.assertRaises(M.Unknown):self.op.adopt()
        with self.assertRaises(M.Unknown):self.op.rollback_code()
    def test_start_unknown_never_retries_or_rolls_back(self):
        self.stage();self.h.fail='start'
        with self.assertRaises(M.Unknown):self.op.adopt()
        self.assertEqual([x[0]for x in self.h.actions],['stop','start'])
        self.assertEqual(self.state()['interrupted_from'],'START_PENDING')
        self.op.inspect();self.assertEqual(len(self.h.actions),2)
        with self.assertRaises(M.Unknown):self.op.adopt()
    def test_keyboard_interrupt_keeps_pending_meaning_and_no_auto_recovery(self):
        for where in ('stop_interrupt','start_interrupt'):
            with self.subTest(where=where):
                # Independent receipts for the two interrupted sends.
                with tempfile.TemporaryDirectory()as temp:
                    f=M.Files(Path(temp),os.getuid());f.path(M.STAGE).mkdir(parents=True)
                    h=Host();op=M.Operation(self.s,f,h);h.op=op
                    op.installed=lambda:None;op.mark('STAGED_NO_SERVICE_ACTION');h.fail=where
                    with self.assertRaises(KeyboardInterrupt):op.adopt()
                    self.assertEqual(op.state['phase'],'UNKNOWN_INSPECT_ONLY')
                    self.assertIn(op.state['interrupted_from'],('STOP_PENDING','START_PENDING'))
                    self.assertLessEqual(len(h.actions),2)
    def test_explicit_code_rollback_only_after_known_adoption(self):
        self.stage();self.op.adopt();self.op.rollback_code()
        self.assertEqual([x[0]for x in self.h.actions],['stop','start','stop','start'])
        self.assertEqual(self.h.actions[-1][1],self.s['old_parent_script'])
        self.assertEqual(self.state()['phase'],'ROLLED_BACK_CODE_ONLY_NOT_STATE')
    def test_receipt_spec_changed_refuses_every_mutation(self):
        self.stage();x=self.state();x['spec_sha256']='0'*64;self.f.state(x)
        with self.assertRaisesRegex(M.Unknown,'receipt_spec'):self.op.adopt()
        self.assertEqual(self.h.actions,[])
    @unittest.skipUnless(os.name=='posix','actual local SIGKILL fixture needs POSIX')
    def test_real_process_SIGKILL_after_start_pending_cannot_replay(self):
        self.stage()
        code='''import importlib.util,json,os,signal
from pathlib import Path
sp=importlib.util.spec_from_file_location('m',%r);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
f=m.Files(Path(%r),os.getuid());s=json.loads(Path(%r).read_bytes());op=m.Operation(s,f,None)
class H:
 def old_preimage(self):pass
 def stop_once(self,*a):pass
 def immutable(self):pass
 def child(self):pass
 def start_once(self,*a):
  assert op.state['phase']=='START_PENDING'
  os.kill(os.getpid(),signal.SIGKILL)
op.h=H();op.installed=lambda:None;op.adopt()
'''%(str(HERE/'tools/r53_native_view_recheck.py'),str(self.root),str(B.SPEC))
        p=subprocess.run([sys.executable,'-I','-B','-c',code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
        self.assertEqual(p.returncode,-signal.SIGKILL);self.assertEqual(self.state()['phase'],'START_PENDING')
        with self.assertRaisesRegex(M.Unknown,'not_staged'):self.op.adopt()
        self.assertEqual(self.h.actions,[])

if __name__=='__main__':unittest.main()
