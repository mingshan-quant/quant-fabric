"""Own filesystem control tests; service/native admission observations are explicit stubs."""
import ast
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
import fcntl
import importlib.util
import io,json,os
from pathlib import Path
import sqlite3
import subprocess
import sys,tempfile,time,unittest
from types import SimpleNamespace
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('candidate_control',HERE/'control_support.py')
c=importlib.util.module_from_spec(spec);sys.modules[spec.name]=c;spec.loader.exec_module(c)
CHILDREN=[]
def audit(event,args):
    if event in ['socket.connect','socket.getaddrinfo','socket.sendto','socket.bind','sqlite3.connect']:
        raise PermissionError('control_test_no_network_or_DB')
sys.addaudithook(audit)
@contextmanager
def no_locks(_):yield

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=HERE);self.root=Path(self.temp.name)
        for n in ['home','service','old','new','oldpm','newpm','tx','host','locks']:(self.root/n).mkdir(mode=0o700)
        self.l=c.Layout(home=self.root/'home',pointer=self.root/'service/current',old=self.root/'old',new=self.root/'new',
            old_selection=self.root/'oldpm',new_selection=self.root/'newpm',writer_lock=self.root/'locks/writer',uid=os.getuid())
        for p in [self.l.writer_lock,self.l.old_selection/'.install.lock',self.l.new_selection/'.install.lock']:p.touch(mode=0o600)
        (self.l.home/'installs').mkdir();self.l.pm_link.symlink_to(self.l.new_selection)
        self.l.pointer.symlink_to(self.l.old);self.tx=self.root/'tx'
        self.unit=dict(Id=c.SERVICE,MainPID='0',ActiveState='inactive',SubState='dead',Result='success',
            Restart='always',RestartUSec='10s',TimeoutStopUSec='4min',KillMode='process',KillSignal='15',ControlGroup='/system.slice/'+c.SERVICE)
        self.process=dict(pid=123,start_time=456,exe='synthetic',cwd=str(self.l.old))
        self.save_hold()
        self.native=[]
        self.patches=[patch.object(c,'locks',no_locks),patch.object(c,'observed',side_effect=lambda _:self.before()),
            patch.object(c,'stopped',side_effect=lambda row,allow_failed=False:self.native.append(('stopped',allow_failed))),
            patch.object(c,'singleton_free',side_effect=lambda _:self.native.append(('singletons_empty',True))),
            patch.object(c,'system_show',side_effect=lambda:self.unit),patch.object(c,'epoch',return_value='synthetic-boot')]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def before(self):return dict(pointer=c.identity(self.l.pointer,self.l.uid),new_PM_link=c.identity(self.l.pm_link,self.l.uid),hold=c.identity(self.l.hold,self.l.uid),unit=dict(self.unit))
    def save(self,name,obj):c.create(self.tx/name,json.dumps(obj).encode(),self.l.uid)
    def save_hold(self):
        c.create(self.l.hold,json.dumps(dict(action='drain',epoch='synthetic-boot',requested_at=datetime.now(timezone.utc).isoformat(),suppress_notification=True)).encode(),self.l.uid)
        self.save('hold.result.json',dict(hold=c.identity(self.l.hold,self.l.uid)))
        before=self.before();before['runtime_status_projection']=dict(process=self.process)
        self.save('hold.intent.json',dict(before=before))
        self.save('bind-pm.result.json',dict(new_PM_link=before['new_PM_link']))
    def new_pointer(self):
        c.pointer_cas(self.l.pointer,c.identity(self.l.pointer,self.l.uid),self.l.new,'test',self.l.uid)
    def real_child(self,argv,**kwargs):
        CHILDREN.append(list(argv))
        return subprocess.Popen([sys.executable,'-I','-B','-c',"print('synthetic submission')"],**kwargs)
    def test_forward_uses_actual_owned_pointer_CAS(self):
        r=c.phase('forward',self.l,self.tx,main_drained=True)
        self.assertEqual(r['pointer']['target'],str(self.l.new));self.assertFalse(r['live_DB_opened_or_rewound'])
    def test_forward_requires_external_Main_ack(self):
        before=self.before()
        with self.assertRaisesRegex(ValueError,'Main_actual_drained'):c.phase('forward',self.l,self.tx)
        self.assertEqual(self.before(),before)
    def test_old_restore_action_is_unsupported(self):
        with self.assertRaisesRegex(ValueError,'unsupported_phase'):c.phase('restore',self.l,self.tx,True,True)
        self.assertEqual(os.readlink(self.l.pointer),str(self.l.old))
    def test_stale_pointer_CAS_refused(self):
        before=c.identity(self.l.pointer,self.l.uid);self.new_pointer()
        with self.assertRaisesRegex(ValueError,'pointer_preimage'):c.pointer_cas(self.l.pointer,before,self.l.new,'stale',self.l.uid)
    def test_forward_restore_keeps_new_pointer_and_data(self):
        c.phase('forward',self.l,self.tx,True)
        sentinel=self.l.home/'state.db';sentinel.write_bytes(b'SYNTHETIC_NEW_LEDGER_WRITES')
        before=(sentinel.read_bytes(),c.identity(self.l.pointer,self.l.uid),c.identity(self.l.pm_link,self.l.uid))
        r=c.phase('forward-restore',self.l,self.tx,main_recovery=True)
        self.assertEqual(before,(sentinel.read_bytes(),c.identity(self.l.pointer,self.l.uid),c.identity(self.l.pm_link,self.l.uid)))
        self.assertFalse(r['old_source_downgrade_permitted']);self.assertTrue(r['preserve_new_DB_writes'])
    def test_forward_restore_refuses_old_pointer(self):
        with self.assertRaisesRegex(ValueError,'recovery_only_fixed_new'):c.phase('forward-restore',self.l,self.tx,main_recovery=True)
    def test_start_exact_unit_once_after_forward(self):
        c.phase('forward',self.l,self.tx,True)
        # Capture only the service argument; the real child is a tiny local Python fixture.
        real=subprocess.Popen
        def popen(argv,**kwargs):
            CHILDREN.append(list(argv));return real([sys.executable,'-I','-B','-c',"print('synthetic submission')"],**kwargs)
        with patch.object(c.subprocess,'Popen',side_effect=popen):
            r=c.phase('start-new',self.l,self.tx)
            self.assertTrue(r['start_job_submitted']);self.assertFalse(r['startup_or_adoption_proven'])
            with self.assertRaises(FileExistsError):c.phase('start-new',self.l,self.tx)
        self.assertEqual(CHILDREN[-1],['/usr/bin/systemctl','start','--no-block',c.SERVICE])
    def test_failed_quiescence_only_recovery_path(self):
        c.phase('forward',self.l,self.tx,True)
        self.unit.update(ActiveState='failed',SubState='failed',Result='exit-code')
        c.phase('forward-restore',self.l,self.tx,main_recovery=True)
        real=subprocess.Popen
        def popen(argv,**kwargs):
            CHILDREN.append(list(argv));return real([sys.executable,'-I','-B','-c','pass'],**kwargs)
        with patch.object(c.subprocess,'Popen',side_effect=popen):c.phase('start-new-after-forward-restore',self.l,self.tx)
        self.assertIn(('stopped',True),self.native)
    def test_PID_changed_after_hold_refuses_stop(self):
        self.unit.update(MainPID='123',ActiveState='active',SubState='running')
        with patch.object(c,'fresh_drain_projection',return_value={}),patch.object(c,'process_binding',return_value=dict(self.process,pid=999)):
            with self.assertRaisesRegex(ValueError,'current_PID_changed'):c.phase('supervised-stop-old',self.l,self.tx,True)
        self.assertFalse((self.l.home/'.gateway-planned-stop.json').exists())
    def test_expired_hold_refused(self):
        self.l.hold.unlink();(self.tx/'hold.result.json').unlink()
        c.create(self.l.hold,json.dumps(dict(action='drain',epoch='synthetic-boot',requested_at=(datetime.now(timezone.utc)-timedelta(hours=2)).isoformat())).encode(),self.l.uid)
        self.save('hold.result.json',dict(hold=c.identity(self.l.hold,self.l.uid)))
        with self.assertRaisesRegex(ValueError,'expired'):c.active_owned_hold(self.l,self.tx)
    def test_hold_new_writes_canonical_owned_receipts(self):
        self.new_pointer();self.l.hold.unlink()
        for p in self.tx.iterdir():p.unlink()
        self.unit.update(MainPID='123',ActiveState='active',SubState='running')
        with patch.object(c,'status_projection',return_value={'process':self.process}):c.phase('hold-new',self.l,self.tx)
        self.assertTrue((self.tx/'hold.result.json').is_file());c.active_owned_hold(self.l,self.tx)
    def test_production_CAS_only_targets_fixed_new(self):
        tree=ast.parse((HERE/'control_support.py').read_bytes())
        phase=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='phase')
        calls=[n for n in ast.walk(phase) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='pointer_cas']
        self.assertEqual(len(calls),1);self.assertEqual(ast.unparse(calls[0].args[2]),'layout.new')
    def test_FIFO_swap_open_is_nonblocking(self):
        p=self.root/'control';p.write_bytes(b'fixed');p.chmod(0o600)
        real=os.open;opened=[]
        def opening(name,flags,*args,**kwargs):
            if name==p.name and kwargs.get('dir_fd') is not None:
                p.unlink();os.mkfifo(p,0o600)
                self.assertTrue(flags&os.O_NONBLOCK)
            fd=real(name,flags,*args,**kwargs);opened.append(fd);return fd
        start=time.monotonic()
        with patch.object(c.os,'open',side_effect=opening):
            with self.assertRaisesRegex(ValueError,'open_object_changed'):c.identity(p,self.l.uid)
        self.assertLess(time.monotonic()-start,1)
    def test_both_service_actions_refuse_before_child(self):
        with patch.object(c.subprocess,'Popen',side_effect=AssertionError('must not spawn')):
            with self.assertRaisesRegex(ValueError,'one_exact_service_action'):c.unit_command(stop=True,start=True)
    def test_original_lock_objects_nonblocking(self):
        self.patches[0].stop()
        try:
            with c.locks(self.l):
                with self.assertRaises(BlockingIOError):
                    with c.locks(self.l):pass
        finally:self.patches[0].start()

if __name__=='__main__':
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    data=dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),transcript=stream.getvalue(),
        original_service_argv=CHILDREN,actual_children='tiny local Python only',native_Linux_service_cgroup_and_drain='STUBBED_NOT_QUALIFIED',
        production_commands=0,network=False,DB_opens=0,source_only_downgrade=False,acceptance_signed=False)
    path=HERE/('AUTHOR_CONTROL_TESTS.json' if result.wasSuccessful() else 'AUTHOR_CONTROL_TESTS_FAILED.json')
    with path.open('x') as f:json.dump(data,f,indent=2);f.write('\n')
    print(json.dumps(data));raise SystemExit(0 if result.wasSuccessful() else 1)
