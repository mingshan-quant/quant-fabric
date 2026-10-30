"""Local fixtures only: no Root/service/consumer DB/production network.

The deadline counterexample uses one disposable loopback HTTP server.
"""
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
import time
import threading
import socket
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
    def old_preimage(self, exact_ledger=False):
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
    wait_parent=new_parent

class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=str(Path.home()));self.root=Path(self.temp.name)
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
    def test_committed_assets_and_build_receipt_match_exact_builder_bytes(self):
        copies={'PARENT.py':'PARENT_py','SOURCE_MANIFEST.json':'SOURCE_MANIFEST_json','SOURCE_CUSTODY_RECEIPT.json':'SOURCE_CUSTODY_RECEIPT_json'}
        receipt=json.loads((HERE/'docs/RELEASES/r53-native-view-recheck-build-receipt.json').read_bytes())
        for name,raw in B.assets(REAL).items():
            self.assertEqual(raw,(HERE/('docs/RELEASES/r53-native-view-recheck-'+copies[name]+'.txt')).read_bytes())
            self.assertEqual(B.pin(raw),receipt['files']['payload/'+name])
        self.assertEqual(B.pin(B.metadata(REAL)),receipt['files']['DELIVERY.json'])
        self.assertEqual(B.pin(B.SPEC.read_bytes()),receipt['files']['SPEC.json'])
        self.assertEqual(B.pin(B.RUNTIME.read_bytes()),receipt['files']['controller.py'])
        for rel,pin in REAL['candidate_files'].items():self.assertEqual(pin,receipt['files']['payload/'+rel])
        expected={**{'payload/'+rel:pin for rel,pin in REAL['candidate_files'].items()},
          **{'payload/'+name:B.pin(raw)for name,raw in B.assets(REAL).items()},
          'DELIVERY.json':B.pin(B.metadata(REAL)),'SPEC.json':B.pin(B.SPEC.read_bytes()),
          'controller.py':B.pin(B.RUNTIME.read_bytes()),'operation.lock':B.pin(b'\n')}
        self.assertEqual(receipt['files'],expected)
    def test_original_service_scope_and_two_binds_retained(self):
        p=REAL['properties'];self.assertIn('MemoryMax=134217728',p);self.assertIn('CPUQuota=25%',p)
        self.assertIn('TasksMax=32',p);self.assertIn('NoNewPrivileges=yes',p);self.assertIn('ProtectHome=tmpfs',p)
        self.assertIn('TemporaryFileSystem=/root:ro',p)
        self.assertFalse(any(x.startswith('ReadOnlyPaths=')for x in p))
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
    def test_real_slow_header_has_total_deadline_and_restores_timer(self):
        # Real loopback HTTP only, never the production IMDS address.
        server=socket.socket();server.bind(('127.0.0.1',0));server.listen(1);server.settimeout(1)
        done=threading.Event()
        def drip():
            try:
                conn,_=server.accept()
                with conn:
                    conn.recv(4096)
                    for value in b'HTTP/1.1 200 OK\r\nX-Slow: '+b'x'*200:
                        if done.wait(.01):break
                        try:conn.sendall(bytes([value]))
                        except OSError:break
            finally:server.close()
        thread=threading.Thread(target=drip);thread.start()
        real=M.urllib.request.build_opener(M.urllib.request.ProxyHandler({}))
        class Opener:
            def open(self,url,timeout):return real.open('http://127.0.0.1:'+str(server.getsockname()[1]),timeout=timeout)
        started=time.monotonic();previous=M.signal.getsignal(M.signal.SIGALRM)
        try:
            with patch.object(M,'IMDS_SECONDS',.15),patch.object(M.urllib.request,'build_opener',return_value=Opener()):
                with self.assertRaisesRegex(M.Unknown,'IMDS_total_deadline'):M.Host(REAL,None).identity()
            self.assertLess(time.monotonic()-started,.75)
            self.assertEqual(M.signal.getitimer(M.signal.ITIMER_REAL),(0.0,0.0))
            self.assertEqual(M.signal.getsignal(M.signal.SIGALRM),previous)
        finally:done.set();thread.join(timeout=2)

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

class ParentMembers(unittest.TestCase):
    def setUp(self):
        self.h=M.Host(REAL,None);self.pid=3210301;self.born=173030584
        self.only={k:[self.pid]for k in ('memory','cpu,cpuacct','pids')}
        self.extra={k:[self.pid,3210400]for k in self.only}
        self.h.unit=lambda name:{'ActiveState':'active','SubState':'running','MainPID':str(self.pid),
          'ControlPID':'0','ControlGroup':'/system.slice/'+name,'Restart':'no','DropInPaths':''}
        self.child_born=self.born+1
        self.parent_cmd=(M.PYTHON+'\0-B\0-m\0executor.freqtrade_native_supervisor\0--supervise-fixed\0').encode()
        self.h.birth=lambda pid:self.born if pid==self.pid else self.child_born
        self.h.members=lambda name:self.extra
        def raw(path,cap=65536):
            if path.name=='stat':return ('3210400 (fixture) S '+str(self.pid)+' '+' '.join(['0']*17)+' '+str(self.child_born)+'\n').encode()
            if path.name=='cmdline':
                return self.parent_cmd if path.parent.name==str(self.pid) else b'/usr/bin/systemctl\0show\0'
            raise AssertionError(str(path))
        self.h.proc_raw=raw
    def test_original_exact_check_reproduces_legitimate_child_collision(self):
        # The unpatched controller reports process_identity_CHANGED here. The
        # corrected reader identifies the specific, bounded transient instead.
        with self.assertRaisesRegex(M.Unknown,'parent_transient_children_YET'):
            self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_unrecognized_command_is_not_a_transient(self):
        prior=self.h.proc_raw
        self.h.proc_raw=lambda path,cap=65536:b'/bin/sh\0'if path.name=='cmdline' and path.parent.name!=str(self.pid) else prior(path,cap)
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):
            self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_fork_preexec_or_exiting_command_is_only_a_transient(self):
        prior=self.h.proc_raw
        for command in (self.parent_cmd,b''):
            with self.subTest(command=command):
                self.h.proc_raw=lambda path,cap=65536:command if path.name=='cmdline' and path.parent.name!=str(self.pid) else prior(path,cap)
                with self.assertRaisesRegex(M.Unknown,'parent_transient_children_YET'):
                    self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_transient_requires_direct_ppid_stable_birth_not_older_than_parent(self):
        prior=self.h.proc_raw
        self.child_born=self.born-1
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):
            self.h.running(M.PARENT,self.pid,self.born,self.only)
        self.child_born=self.born+1
        for command in (self.parent_cmd,b''):
            with self.subTest(command=command):
                def wrong_ppid(path,cap=65536):
                    if path.name=='cmdline' and path.parent.name!=str(self.pid):return command
                    raw=prior(path,cap)
                    return raw.replace(str(self.pid).encode(),b'999999') if path.name=='stat' else raw
                self.h.proc_raw=wrong_ppid
                with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):
                    self.h.running(M.PARENT,self.pid,self.born,self.only)
        self.h.proc_raw=prior;birth_calls=[]
        def changing_birth(pid):
            if pid==self.pid:return self.born
            birth_calls.append(pid);return self.child_born+len(birth_calls)-1
        self.h.birth=changing_birth
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):
            self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_matching_parent_requires_full_cmdline_not_only_python_executable(self):
        prior=self.h.proc_raw
        altered=self.parent_cmd.replace(b'--supervise-fixed',b'--different-worker')
        self.h.proc_raw=lambda path,cap=65536:altered if path.name=='cmdline' and path.parent.name!=str(self.pid) else prior(path,cap)
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):
            self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_fork_or_exit_member_persists_to_bounded_timeout_without_command(self):
        prior=self.h.proc_raw
        self.h.new_parent=lambda identity,release=None:self.h.running(M.PARENT,identity['pid'],identity['birth'],self.only)
        for command in (self.parent_cmd,b''):
            with self.subTest(command=command):
                self.h.proc_raw=lambda path,cap=65536:command if path.name=='cmdline' and path.parent.name!=str(self.pid) else prior(path,cap)
                with patch.object(M,'PARENT_SETTLE_SECONDS',.02),patch.object(M,'bounded')as execute:
                    with self.assertRaisesRegex(M.Unknown,'parent_transient_children_timeout_UNKNOWN'):
                        self.h.wait_parent({'pid':self.pid,'birth':self.born})
                    execute.assert_not_called()
    def test_single_start_waits_fork_exit_and_known_helper_to_disappear(self):
        prior=self.h.proc_raw;original_unit=self.h.unit;queries=[];samples=[]
        def unit(name):
            queries.append(name)
            return {'LoadState':'not-found','MainPID':'0','ControlPID':'0'}if len(queries)==1 else original_unit(name)
        self.h.unit=unit;self.h.child=lambda:None;self.h.stopped_parent=(55,66);self.h.stopped_slot_empty=lambda *a:True
        def sample(name):
            samples.append(name);return self.extra if len(samples)<=3 else self.only
        self.h.members=sample
        def raw(path,cap=65536):
            if path.name=='cmdline' and path.parent.name!=str(self.pid):
                return self.parent_cmd if len(samples)==1 else b'' if len(samples)==2 else b'/usr/bin/systemctl\0show\0'
            return prior(path,cap)
        self.h.proc_raw=raw
        self.h.new_parent=lambda identity,release=None:self.h.running(M.PARENT,identity['pid'],identity['birth'],self.only)
        with patch.object(M,'bounded',return_value=(0,b'',b''))as execute:
            identity=self.h.start_once(REAL['new_parent_script'])
        self.assertEqual(execute.call_count,1);self.assertEqual(len(samples),4)
        self.assertEqual(identity,{'pid':self.pid,'birth':self.born})
    def test_child_members_remain_exact(self):
        with self.assertRaisesRegex(M.Unknown,'process_identity_CHANGED'):
            self.h.running(M.CHILD,self.pid,self.born,self.only)
    def test_wrong_ppid_or_too_many_members_refuse_without_wait(self):
        previous=self.h.proc_raw
        self.h.proc_raw=lambda path,cap=65536:previous(path,cap).replace(str(self.pid).encode(),b'999999')if path.name=='stat'else previous(path,cap)
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):self.h.running(M.PARENT,self.pid,self.born,self.only)
        self.h.members=lambda name:{k:[self.pid]+list(range(40))for k in self.only}
        with self.assertRaisesRegex(M.Unknown,'parent_member_identity_CHANGED'):self.h.running(M.PARENT,self.pid,self.born,self.only)
    def test_wait_rechecks_same_birth_only_and_rejects_long_lived_member(self):
        calls=[]
        def check(identity,release=None):
            calls.append(identity.copy())
            if len(calls)<3:raise M.Unknown('parent_transient_children_YET')
        self.h.new_parent=check
        self.h.wait_parent({'pid':self.pid,'birth':self.born})
        self.assertEqual(len(calls),3);self.assertEqual(calls,[calls[0]]*3)
        self.h.new_parent=lambda *a,**kw:(_ for _ in ()).throw(M.Unknown('parent_transient_children_YET'))
        with patch.object(M,'PARENT_SETTLE_SECONDS',.02):
            with self.assertRaisesRegex(M.Unknown,'children_timeout'):self.h.wait_parent({'pid':self.pid,'birth':self.born})
        self.h.birth=lambda pid:self.born+1
        with self.assertRaisesRegex(M.Unknown,'replaced_during_wait'):self.h.wait_parent({'pid':self.pid,'birth':self.born})
    def test_one_start_waits_for_transient_then_postcheck_waits_again(self):
        original_unit=self.h.unit;queries=[];samples=[]
        def unit(name):
            queries.append(name)
            return {'LoadState':'not-found','MainPID':'0','ControlPID':'0'}if len(queries)==1 else original_unit(name)
        self.h.unit=unit;self.h.child=lambda:None;self.h.stopped_parent=(55,66);self.h.stopped_slot_empty=lambda *a:True
        def sample(name):
            samples.append(name)
            return self.extra if len(samples)in (1,3)else self.only
        self.h.members=sample
        self.h.new_parent=lambda identity,release=None:self.h.running(M.PARENT,identity['pid'],identity['birth'],self.only)
        with patch.object(M,'bounded',return_value=(0,b'',b''))as command:
            identity=self.h.start_once(REAL['new_parent_script']);self.h.wait_parent(identity)
        self.assertEqual(command.call_count,1);self.assertEqual(len(samples),4)
        self.assertEqual(identity,{'pid':self.pid,'birth':self.born})
    @unittest.skipUnless(sys.platform=='linux','real /proc subprocess fixture on Linux')
    def test_real_direct_child_requires_fixed_argv0_and_eventually_disappears(self):
        self.h.proc_raw=lambda path,cap=65536:M.Host.proc_raw(self.h,path,cap)
        self.pid=os.getpid();self.born=M.Host.birth(self.h,self.pid)
        self.h.birth=lambda pid:M.Host.birth(self.h,pid)
        self.only={k:[self.pid]for k in self.only}
        for argv0,reason in (('/usr/bin/systemctl','parent_transient_children_YET'),('/bin/sh','parent_member_identity_CHANGED')):
            with self.subTest(argv0=argv0):
                p=subprocess.Popen([argv0,'-c','import time; time.sleep(1)'],executable=sys.executable)
                try:
                    self.h.members=lambda name:{k:sorted([self.pid,p.pid])for k in self.only}
                    with self.assertRaisesRegex(M.Unknown,reason):
                        self.h.running(M.PARENT,self.pid,self.born,self.only)
                finally:p.terminate();p.wait(timeout=2)
        self.h.members=lambda name:self.only
        self.h.running(M.PARENT,self.pid,self.born,self.only)

class TypedBindContract(unittest.TestCase):
    def setUp(self):
        self.h=M.Host(REAL,None)
        self.binds=[x.split('=',1)[1].split(':') for x in REAL['properties'] if x.startswith('BindReadOnlyPaths=')]
        self.expected=[(src,dst,False,16384) for src,dst,mode in self.binds]
        # Synthetic canonical v239 typed data, NOT captured Hub stdout.
        self.wire=('a(ssbt) 2 '+' '.join('"'+src+'" "'+dst+'" false 16384' for src,dst,mode in self.binds)+'\n').encode()
    def test_synthetic_canonical_typed_contract_has_all_four_fields(self):
        self.assertEqual(M.parse_parent_bind_paths(self.wire),self.expected)
        reverse=('a(ssbt) 2 '+' '.join('"'+src+'" "'+dst+'" false 16384' for src,dst,mode in reversed(self.binds))+'\n').encode()
        self.assertEqual(M.parse_parent_bind_paths(reverse),list(reversed(self.expected)))
    def test_signature_count_ignore_flags_escapes_or_tail_refuse(self):
        for raw in (self.wire.replace(b'a(ssbt)',b'a(ssbu)'),self.wire.replace(b' 2 ',b' 1 ',1),
          self.wire.replace(b'false',b'true',1),self.wire.replace(b'16384',b'0',1),
          self.wire.replace(b'16384',b'16385',1),self.wire.replace(b'16384',b'0x4000',1),
          self.wire.replace(b'"/root/',b'"\\x2froot/',1),self.wire[:-1],self.wire+b'EXTRA\n',
          b'a(ssbt) 0\n',b'BindReadOnlyPaths=[unprintable]\n',b'x'*8193):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(M.Unknown,'parent_bind_query_shape'):
                    M.parse_parent_bind_paths(raw)
    def test_duplicate_typed_tuple_refuses(self):
        src,dst,_=self.binds[0]
        duplicate=('a(ssbt) 2 '+' '.join(['"'+src+'" "'+dst+'" false 16384']*2)+'\n').encode()
        with self.assertRaisesRegex(M.Unknown,'parent_bind_query_duplicate'):
            M.parse_parent_bind_paths(duplicate)
    def test_fixed_getter_is_readonly_and_outer_bounded(self):
        with patch.object(M,'bounded',return_value=(0,self.wire,b''))as query:
            self.assertEqual(self.h.parent_bind_paths(),self.expected)
        query.assert_called_once_with(['/usr/bin/busctl','--system','get-property','org.freedesktop.systemd1',
          '/org/freedesktop/systemd1/unit/qf_2dnative_2dsupervisor_2eservice',
          'org.freedesktop.systemd1.Service','BindReadOnlyPaths'],timeout=6)
    def test_getter_failure_or_even_warning_stderr_is_unknown(self):
        for result in ((1,self.wire,b''),(0,self.wire,b'WARNING')):
            with self.subTest(result=result),patch.object(M,'bounded',return_value=result):
                with self.assertRaisesRegex(M.Unknown,'parent_bind_query_UNKNOWN'):
                    self.h.parent_bind_paths()
    def test_show_duplicate_still_refused_and_original_query_preserved(self):
        with patch.object(M,'bounded',return_value=(0,b'ActiveState=active\nActiveState=active\n',b''))as query:
            with self.assertRaisesRegex(M.Unknown,'unit_query_duplicate'):self.h.unit(M.PARENT)
        self.assertIn('BindReadOnlyPaths',query.call_args.args[0][3])
    def test_unprintable_display_is_not_authority_and_needs_typed_read(self):
        unit={'ProtectHome':'tmpfs','UMask':'0077','LimitCORE':'0','BindReadOnlyPaths':'[unprintable]','MainPID':'42'}
        rows=['10 1 0:1 / /root ro,nosuid - tmpfs tmpfs ro']
        rows += [str(11+i)+' 10 0:2 / '+dst+' ro,nosuid - ext4 /dev/vda1 rw'for i,(src,dst,mode)in enumerate(self.binds)]
        self.h.proc_raw=lambda path,cap=65536:('\n'.join(rows)+'\n').encode()
        self.h.birth=lambda pid:123
        self.h.mount_namespace=lambda pid:'mnt:[1]'if pid=='self'else'mnt:[2]'
        self.h.parent_tmpfs=lambda:[('/root','ro')]
        self.h.unit=lambda name:unit
        with patch.object(self.h,'parent_bind_paths',create=True,return_value=self.expected)as actual:
            self.h.parent_access(42,unit)
        actual.assert_called_once_with()

class Read407Originals(unittest.TestCase):
    def setUp(self):
        self.directory=HERE/'tests/fixtures/r53_systemd239_read407'
        self.origin=json.loads((self.directory/'ORIGIN.json').read_bytes())
        self.h=M.Host(REAL,None)
    def raw(self,name):
        raw=(self.directory/self.origin['fixture_files'][name]).read_bytes();pin=self.origin['raw_files'][name]
        self.assertEqual(len(raw),pin['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),pin['sha256'])
        return raw
    def test_immutable_capture_provenance_and_raw_byte_pins(self):
        for name in self.origin['raw_files']:self.raw(name)
        self.assertEqual(hashlib.sha256((self.directory/'CUSTODY.json').read_bytes()).hexdigest(),self.origin['source_custody_sha256'])
        self.assertEqual(self.origin['source_packet_sha256'],'679643daf5c999ae6e742f21175fda6024997178d9c8480271daa6093d93bf53')
        self.assertTrue(self.origin['source_collector_python_actual'].startswith('3.6.8 '))
        self.assertTrue(self.raw('systemd_version.stdout').startswith(b'systemd 239 (239-82.0.4.5.al8.5)\n'))
        self.assertEqual(self.origin['root_uid'],0);self.assertTrue(self.origin['readonly_capture'])
    def test_actual_parent_and_child_show_normal_read_path_exact_argv(self):
        for name,unit,pid in [('parent_show',M.PARENT,'3210301'),('child_show',M.CHILD,'3209920')]:
            with self.subTest(name=name),patch.object(M,'bounded',return_value=(0,self.raw(name+'.stdout'),self.raw(name+'.stderr')))as query:
                result=self.h.unit(unit)
            query.assert_called_once_with(self.origin['commands'][name]['argv'])
            self.assertEqual(result['MainPID'],pid);self.assertEqual(result['ActiveState'],'active')
            self.assertEqual(result['BindReadOnlyPaths'],'[unprintable]')
    def test_actual_typed_getter_normal_read_path_exact_argv_and_all_fields(self):
        with patch.object(M,'bounded',return_value=(0,self.raw('parent_typed_bind.stdout'),self.raw('parent_typed_bind.stderr')))as query:
            result=self.h.parent_bind_paths()
        query.assert_called_once_with(self.origin['commands']['parent_typed_bind']['argv'],timeout=6)
        expected=[tuple(x.split('=',1)[1].split(':')[:2])+(False,16384)for x in REAL['properties']if x.startswith('BindReadOnlyPaths=')]
        self.assertEqual(result,expected)
    def test_actual_original_mask_is_rw_while_both_whitelisted_targets_are_ro(self):
        rows={row.split(' - ',1)[0].split()[4]:row for row in self.raw('parent.mountinfo').decode('ascii').splitlines()}
        self.assertIn(' / /root rw,',rows['/root']);self.assertIn(' - tmpfs tmpfs rw',rows['/root'])
        for bind in REAL['properties']:
            if bind.startswith('BindReadOnlyPaths='):
                self.assertIn('ro',rows[bind.split(':')[1]].split(' - ',1)[0].split()[5].split(','))
        self.assertEqual(len(self.raw('parent.mountinfo')),6877)
        self.assertLess(len(self.raw('parent.mountinfo')),65536)
    def test_new_parent_strict_access_does_not_accept_original_rw_mask(self):
        unit=dict(row.split('=',1)for row in self.raw('parent_show.stdout').decode('ascii').splitlines())
        self.h.proc_raw=lambda path,cap=65536:self.raw('parent.mountinfo')
        self.h.birth=lambda pid:REAL['units'][M.PARENT]['birth']
        self.h.mount_namespace=lambda pid:'mnt:[1]'if pid=='self'else'mnt:[2]'
        self.h.parent_tmpfs=lambda:[('/root','ro')]  # Hypothetical new config; old kernel mask still must fail.
        self.h.unit=lambda name:unit
        with patch.object(M,'bounded',return_value=(0,self.raw('parent_typed_bind.stdout'),self.raw('parent_typed_bind.stderr'))):
            with self.assertRaisesRegex(M.Unknown,'parent_home_mount_CHANGED'):
                self.h.parent_access(3210301,unit)

class Read408Originals(unittest.TestCase):
    def setUp(self):
        self.directory=HERE/'tests/fixtures/r53_systemd239_read408'
        self.origin=json.loads((self.directory/'ORIGIN.json').read_bytes())
        self.h=M.Host(REAL,None)
    def raw(self,name):
        raw=(self.directory/self.origin['fixture_files'][name]).read_bytes();pin=self.origin['raw_files'][name]
        self.assertEqual(len(raw),pin['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),pin['sha256'])
        return raw
    def test_all_raw_and_custody_pins_are_unchanged(self):
        for name in self.origin['raw_files']:self.raw(name)
        for name,key in [('CUSTODY.json','source_custody'),('CUSTODY_TIMING_CORRECTION.json','source_custody_timing_correction')]:
            self.assertEqual(B.pin((self.directory/name).read_bytes()),self.origin[key])
        self.assertEqual(self.origin['source_packet'],{'bytes':20399,'sha256':'2fd501a3da02de54f952060f369cb6320b48697b47d9fc64f250729950c2e795'})
        self.assertEqual(self.origin['actual_parent_pid'],3210301);self.assertTrue(self.origin['readonly_capture'])
    def test_actual_tmpfs_getter_normal_read_path_empty_original_property(self):
        with patch.object(M,'bounded',return_value=(0,self.raw('parent_typed_tmpfs.stdout'),self.raw('parent_typed_tmpfs.stderr')))as query:
            self.assertEqual(self.h.parent_tmpfs(),[])
        query.assert_called_once_with(self.origin['commands']['parent_typed_tmpfs']['argv'],timeout=6)
    def test_actual_extra_scalar_stop_timeout_and_unprintable_are_original(self):
        fields=dict(row.split('=',1)for row in self.raw('parent_extra.stdout').decode('ascii').splitlines())
        self.assertEqual(fields['MainPID'],'3210301');self.assertEqual(fields['TimeoutStopUSec'],'1min 30s')
        self.assertEqual(fields['TemporaryFileSystem'],'[unprintable]');self.assertEqual(fields['ProtectHome'],'tmpfs')
        self.assertEqual(fields['ReadOnlyPaths'],'');self.assertEqual(self.raw('parent_extra.stderr'),b'')
    def test_actual_pid_birth_namespace_getters_and_mask_are_distinct_not_MS_PRIVATE(self):
        self.h.proc_raw=lambda path,cap=65536:self.raw('parent.stat')
        self.assertEqual(self.h.birth(3210301),REAL['units'][M.PARENT]['birth'])
        self.assertEqual(self.origin['namespace_before'],self.origin['namespace_after'])
        with patch.object(M.os,'readlink',side_effect=lambda path:self.origin['namespace_before'][path]):
            parent=self.h.mount_namespace(3210301);host=self.h.mount_namespace('self')
        self.assertNotEqual(parent,host)
        parent_rows=self.raw('parent.mountinfo').decode('ascii').splitlines()
        host_rows=self.raw('host.mountinfo').decode('ascii').splitlines()
        root=next(row for row in parent_rows if row.split(' - ',1)[0].split()[4]=='/root')
        self.assertIn('shared:407',root);self.assertIn(' - tmpfs tmpfs rw',root)
        self.assertFalse(any(row.split(' - ',1)[0].split()[4]=='/root'for row in host_rows))
        self.assertEqual(self.raw('parent.mountinfo'),(HERE/'tests/fixtures/r53_systemd239_read407/parent.mountinfo.txt').read_bytes())

class ParentAccess(unittest.TestCase):
    def setUp(self):
        self.h=M.Host(REAL,None)
        self.binds=[p.split('=',1)[1]for p in REAL['properties']if p.startswith('BindReadOnlyPaths=')]
        self.unit={'ProtectHome':'tmpfs','UMask':'0077','LimitCORE':'0','MainPID':'42'}
        self.typed=[(b.split(':')[0],b.split(':')[1],False,16384)for b in self.binds]
        self.h.parent_bind_paths=lambda:self.typed
        self.h.birth=lambda pid:123
        self.h.mount_namespace=lambda pid:'mnt:[1]'if pid=='self'else'mnt:[2]'
        self.h.parent_tmpfs=lambda:[('/root','ro')]
        self.h.unit=lambda name:self.unit
        self.rows=['10 1 0:1 / /root ro,nosuid - tmpfs tmpfs ro']
        self.rows += [str(11+i)+' 10 0:2 / '+b.split(':')[1]+' ro,nosuid - ext4 /dev/vda1 rw'for i,b in enumerate(self.binds)]
        self.h.proc_raw=lambda path,cap=65536:('\n'.join(self.rows)+'\n').encode()
    def test_injected_scalar_typed_bind_and_mount_contract(self):self.h.parent_access(42,self.unit)
    def test_any_missing_property_or_bind_refuses(self):
        for key in self.unit:
            with self.subTest(key=key):
                bad=dict(self.unit);bad.pop(key)
                with self.assertRaisesRegex(M.Unknown,'access_properties'):self.h.parent_access(42,bad)
    def test_missing_duplicate_altered_or_nonrecursive_typed_binds_refuse(self):
        original=list(self.typed)
        for wrong in ([],original[:1],[original[0],original[0]],
          [('/root/OTHER',*original[0][1:]),original[1]],
          [(*original[0][:2],True,16384),original[1]],
          [(*original[0][:3],0),original[1]]):
            with self.subTest(wrong=wrong):
                self.typed=wrong
                with self.assertRaisesRegex(M.Unknown,'access_properties'):self.h.parent_access(42,self.unit)
    def test_writable_bind_hidden_home_or_writable_submount_refuses(self):
        original=list(self.rows)
        for rows,reason in (([original[0].replace('tmpfs','ext4')]+original[1:],'home_mount'),
          ([original[0],original[1].replace(' ro,nosuid ',' rw,nosuid '),original[2]],'readonly_bind'),
          (original+['99 11 0:3 / '+self.binds[1].split(':')[1]+'/child rw - ext4 /dev/vdb rw'],'readonly_bind')):
            self.rows=rows
            with self.assertRaisesRegex(M.Unknown,reason):self.h.parent_access(42,self.unit)
    def test_root_mount_and_superblock_must_both_remain_readonly(self):
        original=list(self.rows)
        for first in (original[0].replace(' ro,nosuid ',' rw,nosuid '),
          original[0].replace(' tmpfs ro',' tmpfs rw'),original[0].replace(' / /root ',' /OTHER /root ')):
            self.rows=[first]+original[1:]
            with self.assertRaisesRegex(M.Unknown,'home_mount'):self.h.parent_access(42,self.unit)
    def test_missing_tmpfs_or_same_namespace_or_identity_change_refuses(self):
        self.h.parent_tmpfs=lambda:[]
        with self.assertRaisesRegex(M.Unknown,'tmpfs_properties'):self.h.parent_access(42,self.unit)
        self.h.parent_tmpfs=lambda:[('/root','ro')]
        self.h.mount_namespace=lambda pid:'mnt:[1]'
        with self.assertRaisesRegex(M.Unknown,'namespace_not_distinct'):self.h.parent_access(42,self.unit)
        self.h.mount_namespace=lambda pid:'mnt:[1]'if pid=='self'else'mnt:[2]'
        self.h.unit=lambda name:{**self.unit,'MainPID':'43'}
        with self.assertRaisesRegex(M.Unknown,'access_identity'):self.h.parent_access(42,self.unit)

class TemporaryMaskContract(unittest.TestCase):
    def test_only_empty_original_or_single_root_ro_typed_property(self):
        self.assertEqual(M.parse_parent_tmpfs(b'a(ss) 0\n'),[])
        self.assertEqual(M.parse_parent_tmpfs(b'a(ss) 1 "/root" "ro"\n'),[('/root','ro')])
        for raw in (b'a(ss) 1 "/root" "rw"\n',b'a(ss) 1 "/home" "ro"\n',
          b'a(ss) 1 "/root" "ro,mode=0700"\n',b'a(ss) 2 "/root" "ro" "/home" "ro"\n',
          b'a(s) 1 "/root"\n',b'a(ss) 1 "/root" "ro"\nEXTRA',b'a(ss) 1 /root ro\n'):
            with self.subTest(raw=raw),self.assertRaisesRegex(M.Unknown,'tmpfs_query_shape'):
                M.parse_parent_tmpfs(raw)
    def test_fixed_tmpfs_getter_has_no_override_and_keeps_outer_deadline(self):
        h=M.Host(REAL,None)
        with patch.object(M,'bounded',return_value=(0,b'a(ss) 1 "/root" "ro"\n',b''))as query:
            self.assertEqual(h.parent_tmpfs(),[('/root','ro')])
        query.assert_called_once_with(['/usr/bin/busctl','--system','get-property','org.freedesktop.systemd1',
          '/org/freedesktop/systemd1/unit/qf_2dnative_2dsupervisor_2eservice',
          'org.freedesktop.systemd1.Service','TemporaryFileSystem'],timeout=6)
        for response in ((1,b'a(ss) 0\n',b''),(0,b'a(ss) 0\n',b'WARNING')):
            with patch.object(M,'bounded',return_value=response),self.assertRaisesRegex(M.Unknown,'tmpfs_query_UNKNOWN'):
                h.parent_tmpfs()

class LegacyMaskPreimage(unittest.TestCase):
    """Real READ407 property/mount bytes; other authorization boundaries injected.

    This verifies legacy-window ordering, not a real Root or adoption operation.
    """
    def setUp(self):
        self.h=M.Host(REAL,None);self.pid=int(REAL['units'][M.PARENT]['MainPID']);self.born=REAL['units'][M.PARENT]['birth']
        d=HERE/'tests/fixtures/r53_systemd239_read407'
        self.unit=dict(row.split('=',1)for row in(d/'parent_show.stdout.txt').read_text().splitlines())
        self.mounts=(d/'parent.mountinfo.txt').read_bytes();self.binds=M.parse_parent_bind_paths((d/'parent_typed_bind.stdout.txt').read_bytes())
        self.calls=[];self.fail=None;owner=self
        class Files:
            def read(self,path,pin,**kwargs):
                owner.calls.append('unit_hash')
                owner.assertEqual(path,'/run/systemd/transient/'+M.PARENT)
                owner.assertEqual(pin,{'bytes':REAL['old_unit_bytes'],'sha256':REAL['old_unit_sha256']})
                if owner.fail=='unit':raise M.Unknown('fixture_unit_hash_CHANGED')
                return b'SYNTHETIC_PIN_BOUNDARY_NOT_ORIGINAL_UNIT_BYTES'
        self.h.files=Files()
        self.h.identity=lambda:self.calls.append('ECS_identity')
        self.h.ledger=lambda exact=False:self.calls.append('legal_Main')
        def sources():
            self.calls.append('original_sources')
            if self.fail=='source':raise M.Unknown('fixture_original_source_CHANGED')
        self.h.original_sources=sources;self.h.immutable=lambda:'UNVERIFIED';self.h.child=lambda:self.calls.append('unchanged_bot')
        self.h.parent_caps=lambda pid:self.calls.append('caps')
        self.h.birth=lambda pid:self.born if pid==self.pid else self.born+1
        d408=HERE/'tests/fixtures/r53_systemd239_read408'
        namespaces=json.loads((d408/'ORIGIN.json').read_bytes())['namespace_before']
        self.h.mount_namespace=lambda pid:namespaces['/proc/'+str(pid)+'/ns/mnt']if pid in ('self',self.pid)else'mnt:[SYNTHETIC_NEW_PID]'
        self.h.parent_bind_paths=lambda:self.binds
        self.h.parent_tmpfs=lambda:M.parse_parent_tmpfs((d408/'parent_typed_tmpfs.stdout.txt').read_bytes())
        self.h.unit=lambda name:self.unit;self.h.proc_raw=lambda path,cap=65536:self.mounts
        def wait(identity,release=None):
            self.calls.append('legacy_access')
            self.assertEqual(identity,{'pid':self.pid,'birth':self.born})
            self.assertEqual(release,REAL['old_controller_release'])
            self.assertEqual(self.h._legacy_parent_preimage,(self.pid,self.born))
            self.h.parent_access(self.pid,self.unit)
        self.h.wait_parent=wait
    def test_original_unit_and_source_checked_before_legacy_rw_and_window_clears(self):
        self.h.old_preimage(exact_ledger=True)
        self.assertLess(self.calls.index('original_sources'),self.calls.index('unit_hash'))
        self.assertLess(self.calls.index('unit_hash'),self.calls.index('legacy_access'))
        self.assertEqual(self.calls.count('unit_hash'),2)
        self.assertIsNone(self.h._legacy_parent_preimage)
    def test_same_original_pid_with_unit_or_source_drift_never_opens_window(self):
        for failure in ('unit','source'):
            with self.subTest(failure=failure):
                self.fail=failure;self.calls=[]
                with self.assertRaises(M.Unknown):self.h.old_preimage()
                self.assertNotIn('legacy_access',self.calls);self.assertIsNone(self.h._legacy_parent_preimage)
    def test_original_pid_with_changed_birth_or_failed_wait_cannot_leave_window(self):
        self.h.birth=lambda pid:self.born+1
        with self.assertRaisesRegex(M.Unknown,'preimage_birth'):self.h.old_preimage()
        self.assertIsNone(self.h._legacy_parent_preimage)
        self.h.birth=lambda pid:self.born
        self.h.wait_parent=lambda *a,**k:(_ for _ in()).throw(M.Unknown('fixture_wait_UNKNOWN'))
        with self.assertRaisesRegex(M.Unknown,'fixture_wait'):self.h.old_preimage()
        self.assertIsNone(self.h._legacy_parent_preimage)
    def test_new_pid_cannot_use_original_window_even_while_it_is_open(self):
        self.h._legacy_parent_preimage=(self.pid,self.born)
        self.h.parent_tmpfs=lambda:[('/root','ro')]
        with self.assertRaisesRegex(M.Unknown,'home_mount'):
            self.h.parent_access(424242,{**self.unit,'MainPID':'424242'})
        self.h._legacy_parent_preimage=None
    def test_rollback_old_code_new_pid_still_requires_strict_ro_mask(self):
        self.h.parent_tmpfs=lambda:[('/root','ro')]
        unit={**self.unit,'MainPID':'424242'}
        self.h.running=lambda *a,**k:unit
        command=b'\0'.join(x.encode()for x in(M.PYTHON,'-B','-m','executor.freqtrade_native_supervisor','--supervise-fixed'))+b'\0'
        env={**M.CLEAN,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':REAL['old_controller_release']}
        def raw(path,cap=65536):
            if path.name=='cmdline':return command
            if path.name=='environ':return b'\0'.join(k.encode()+b'='+v.encode()for k,v in env.items())+b'\0'
            return self.mounts
        self.h.proc_raw=raw
        with self.assertRaisesRegex(M.Unknown,'home_mount'):
            self.h.new_parent({'pid':424242,'birth':self.born+1},release=REAL['old_controller_release'])
        self.assertIsNone(self.h._legacy_parent_preimage)

class LedgerContract(Fixture):
    def setUp(self):
        super().setUp()
        self.cas=module('cas_readonly_contract',HERE/'tools/r51_main_cas.py')
        self.engineering=Path('/var/lib/quant-fabric-r51-engineering')
        self.f.path(self.engineering).mkdir(mode=0o700,parents=True)
        self.f.path(M.CAS_SOURCE).parent.mkdir(mode=0o700,parents=True)
        self.f.create(M.CAS_SOURCE,(HERE/'tools/r51_main_cas.py').read_bytes())
        self.f.create(self.engineering/self.cas.LOCK,b'\n')
        receipt={'schema':self.cas.RECEIPT_SCHEMA,'task_id':M.MAIN_TASK,'request_sha256':'1'*64,'nonce':'2'*64,
          'preflight_sha256':'3'*64,'previous_revision':231,'previous_ledger_sha256':self.cas.ORIGINAL_SHA,
          'committed_revision':232,'claimed_at':'2026-10-29T08:40:33Z','writer':dict(self.cas.WRITER),
          'prior_machine_CAS_lease':'NOT_IMPLEMENTED_NOT_CLAIMED'}
        receipt['receipt_id']=self.cas.sha(self.cas.canonical(receipt))
        self.receiptpatch=patch.object(M,'MAIN_RECEIPT',receipt['receipt_id']);self.receiptpatch.start();self.addCleanup(self.receiptpatch.stop)
        self.ledger={'schema':'original_Mission_operating_ledger_v1','revision':232,
          'engineering_handoff':{'schema':self.cas.HANDOFF_SCHEMA,'claims':{M.MAIN_TASK:receipt}},
          'current_engineering_writer':dict(self.cas.WRITER,task_id=M.MAIN_TASK,claim_receipt_id=receipt['receipt_id'],claim_revision=232)}
        self.writeledger()
        anchor=dict(B.pin(self.cas.canonical(self.ledger)),revision=232)
        p=patch.object(M,'LEDGER_ANCHOR',anchor);p.start();self.addCleanup(p.stop)
        self.h.files=self.f;self.h.ledger_floor=232
        self.h.ledger=M.Host.ledger.__get__(self.h)
        self.h.old_preimage=lambda exact_ledger=False:self.h.ledger(exact=exact_ledger)
        def immutable():self.h.ledger();return 'UNVERIFIED'
        self.h.immutable=immutable
    def writeledger(self):
        p=self.f.path(self.engineering/self.cas.LEDGER);p.write_bytes(self.cas.canonical(self.ledger));p.chmod(0o600)
    def test_initial_stage_exact_then_legal233_adopt_and234_rollback(self):
        self.stage();self.ledger['revision']=233;self.ledger['new_original_log']='SYNTHETIC';self.writeledger()
        self.op.adopt();self.assertEqual(self.state()['ledger_revision'],233)
        self.ledger['revision']=234;self.writeledger();self.op.rollback_code()
        self.assertEqual(self.state()['ledger_revision'],234)
        self.assertEqual([x[0]for x in self.h.actions],['stop','start','stop','start'])
    def test_status_uses_original_lock_and_writes_no_ledger_or_pending(self):
        before={str(p):p.read_bytes()for p in self.f.path(self.engineering).iterdir()}
        self.h.ledger(exact=True)
        after={str(p):p.read_bytes()for p in self.f.path(self.engineering).iterdir()}
        self.assertEqual(before,after)
        fd=os.open(str(self.f.path(self.engineering/self.cas.LOCK)),os.O_RDWR)
        try:
            M.fcntl.flock(fd,M.fcntl.LOCK_EX|M.fcntl.LOCK_NB)
            with self.assertRaisesRegex(M.Unknown,'transaction_busy'):self.h.ledger()
        finally:os.close(fd)
    def test_pending_empty_or_invalid_is_preserved_and_prevents_service_actions(self):
        self.stage();p=self.f.path(self.engineering/self.cas.PENDING)
        for raw in (b'',b'UNKNOWN'):
            p.write_bytes(raw);p.chmod(0o600)
            with self.assertRaises(M.Unknown):self.op.adopt()
            self.assertEqual(p.read_bytes(),raw);self.assertEqual(self.h.actions,[])
    def test_changed_writer_claim_revision_bool_or_regression_refuses(self):
        self.stage();original=copy.deepcopy(self.ledger)
        changes=[lambda x:x['current_engineering_writer'].update(principal='other'),
          lambda x:x['engineering_handoff']['claims'][M.MAIN_TASK].update(receipt_id='0'*64),
          lambda x:x.update(revision=True),lambda x:x.update(revision=231)]
        for change in changes:
            with self.subTest(change=change):
                self.ledger=copy.deepcopy(original);change(self.ledger);self.writeledger()
                with self.assertRaises((M.Unknown,self.cas.Denied)):self.op.adopt()
                self.assertEqual(self.h.actions,[])
    def test_stage_cannot_refresh_initial_anchor_to_unreviewed233(self):
        self.ledger['revision']=233;self.writeledger()
        with self.assertRaisesRegex(M.Unknown,'initial_ledger_preimage'):self.op.stage()
        self.assertIsNone(self.op.state);self.assertEqual(self.h.actions,[])
    def test_CAS_source_pin_change_denies_without_import_or_service(self):
        self.f.path(M.CAS_SOURCE).write_bytes(b'raise AssertionError("must not execute")\n')
        with self.assertRaisesRegex(M.Unknown,'file_pin_changed'):self.op.stage()
        self.assertEqual(self.h.actions,[])
    def test_rollback_latest_illegal_writer_or_pending_has_zero_new_service_calls(self):
        self.stage();self.op.adopt();before=list(self.h.actions)
        self.ledger['revision']=233;self.ledger['current_engineering_writer']['node']='other';self.writeledger()
        with self.assertRaises(M.Unknown):self.op.rollback_code()
        self.assertEqual(self.h.actions,before)
    def test_same_revision_bytes_changed_is_rejected_at232_and233(self):
        self.stage();original=copy.deepcopy(self.ledger)
        self.ledger['unrevisioned_change']='SYNTHETIC';self.writeledger()
        with self.assertRaisesRegex(M.Unknown,'same_revision_bytes'):self.op.adopt()
        self.assertEqual(self.h.actions,[])
        self.ledger=original;self.ledger['revision']=233;self.writeledger();self.op.adopt()
        before=list(self.h.actions);self.ledger['unrevisioned_change']='SYNTHETIC';self.writeledger()
        with self.assertRaisesRegex(M.Unknown,'same_revision_bytes'):self.op.rollback_code()
        self.assertEqual(self.h.actions,before)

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
    def test_state_next_is_reported_without_cleanup_or_service_replay(self):
        self.stage();self.f.create(M.STAGE/'STATE.next.json',b'UNKNOWN PARTIAL\n')
        self.assertTrue(self.op.inspect()['state_next_present_inspect_only'])
        self.assertEqual(self.f.read(M.STAGE/'STATE.next.json'),b'UNKNOWN PARTIAL\n')
        with self.assertRaises(FileExistsError):self.op.adopt()
        self.assertEqual(self.h.actions,[])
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
