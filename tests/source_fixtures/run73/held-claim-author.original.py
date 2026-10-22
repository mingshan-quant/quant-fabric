"""Source contracts + real local flocks; Linux fdinfo/UID/API identity are fixtures.

No Root/API/issuer/grant/credential/ledger or business action. Native Linux
fdinfo and the complete loaded RUN qualification remain separate required gates.
"""
import ast,builtins,copy,fcntl,hashlib,io,json,os,stat,sys,tempfile,threading,types,unittest,importlib
from contextlib import contextmanager
from pathlib import Path,PosixPath

D=Path(__file__).resolve().parent
G=D/'research_deterministic_grant.py'
H=D/'qf_current_eligible_issuer_r8.py'
def need(ok,code):
    if not ok:raise ValueError(code)
def nested(code,*names):
    for name in names:code=next(c for c in code.co_consts if isinstance(c,types.CodeType)and c.co_name==name)
    return code
class RootStat:
    def __init__(self,value):
        for key in dir(value):
            if key.startswith('st_'):setattr(self,key,getattr(value,key))
        self.st_uid=0
        if stat.S_ISDIR(self.st_mode):self.st_mode&=~0o022
class FPath(PosixPath):
    def lstat(self):return RootStat(super().lstat())
class FOS:
    def __getattr__(self,key):return getattr(os,key)
    def fstat(self,fd):return RootStat(os.fstat(fd))

class Fixture:
    def __init__(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=FPath(self.tmp.name).resolve()
        (self.root/'14_ledgers').mkdir();self.path=self.root/'14_ledgers/task_claim.lock';self.path.write_bytes(b'')
        self.raw=None;self.reads=0;self.saved={}
        h=self.h=types.ModuleType('qf_current_eligible_issuer_r8');h.__file__=str(H)
        h.__dict__.update(need=need,ast=ast,io=io,fcntl=fcntl,hashlib=hashlib,os=FOS(),stat=stat,sys=sys,
            threading=threading,contextmanager=contextmanager,nested=nested,importlib=importlib,types=types)
        h.Path=lambda p:FPath(self.root if str(p)=='/opt/quant-fabric' else p)
        h.read_source=lambda p,pin: self.checked(p,pin)
        def source_function(value,code,node,module,compiled):
            assert value.__wrapped__.__code__==code and value.__wrapped__.__globals__ is vars(module)
            assert value.__code__ is contextmanager(lambda:None).__code__
        h.loaded=types.SimpleNamespace(function=source_function)
        source=(D/'held_claim_context.fragment.Source.py').read_bytes()
        exec(compile(source,str(D/'held_claim_context.fragment.Source.py'),'exec'),h.__dict__)
        self.original_stdlib_guard=h._claim_context_standard_bindings
        # Explicit UID/OS fixture only; production module qualification must use
        # the frozen original guard. Its rejection is separately tested below.
        h._claim_context_standard_bindings=lambda:None
        h.open=self.fdinfo_open
        g=self.g=types.ModuleType('research_deterministic_grant');g.__file__=str(G)
        g.__dict__.update(contextmanager=contextmanager,physical=lambda r,p:r/p)
        tree=ast.parse(G.read_bytes());guard=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='claim_guard')
        exec(compile(ast.Module(body=[guard],type_ignores=[]),str(G),'exec'),g.__dict__)
        h.ISSUER_SHA=hashlib.sha256(G.read_bytes()).hexdigest()
        supply=types.ModuleType('research_development_supply')
        @contextmanager
        def lock(p):
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('a')as f:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
        supply.lock=lock
        for name,module in [('qf_current_eligible_issuer_r8',h),('research_deterministic_grant',g),('research_development_supply',supply)]:
            self.saved[name]=sys.modules.get(name);sys.modules[name]=module
        api=self.api=types.ModuleType('EXPLICIT_SYNTHETIC_API_NOT_AUTHORITY')
        api.__file__=str(self.root/'EXPLICIT_SYNTHETIC_API_NOT_AUTHORITY.py');api.PROJECT_ROOT=self.root;api.TASK_CLAIM_LOCK=self.path
        api.__dict__.update(fcntl=fcntl)
        raw=b"def claim_task_atomically(root,call):\n with (root/'14_ledgers/task_claim.lock').open('a+b')as lock:\n  fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)\n  return call()\n"
        Path(api.__file__).write_bytes(raw);exec(compile(raw,api.__file__,'exec'),api.__dict__)
        def checker_factory(selected,source):
            assert selected is api and source==raw
            return lambda a,s,n:getattr(api,n)
        h.dispatch=types.SimpleNamespace(API_SOURCE_PATH=api.__file__,read_API_source=lambda p:raw,api_function_factory=checker_factory)
        h.selector=types.SimpleNamespace(loaded_api=lambda p:api)
    def checked(self,p,pin):
        raw=Path(p).read_bytes();assert hashlib.sha256(raw).hexdigest()==pin;return raw
    def fdinfo_open(self,p,*args,**kwargs):
        if str(p).startswith('/proc/self/fdinfo/'):
            self.reads+=1
            if self.raw is not None:return io.BytesIO(self.raw)
            fd=int(str(p).rsplit('/',1)[1]);s=os.fstat(fd)
            row='lock:\t1: FLOCK ADVISORY WRITE %d %x:%x:%d 0 EOF\n'%(os.getpid(),os.major(s.st_dev),os.minor(s.st_dev),s.st_ino)
            return io.BytesIO(row.encode())
        return builtins.open(p,*args,**kwargs)
    def capability(self,held):
        s=os.fstat(held.fileno());return held,self.root,os.getpid(),threading.get_ident(),s.st_dev,s.st_ino
    def close(self):
        for n,v in self.saved.items():
            if v is None:sys.modules.pop(n,None)
            else:sys.modules[n]=v
        self.tmp.cleanup()

class Tests(unittest.TestCase):
    def setUp(self):self.f=Fixture();self.h=self.f.h;self.g=self.f.g;self.addCleanup(self.f.close)
    def reject(self,fn):
        with self.assertRaises((ValueError,TypeError,OSError)):fn()
    def test_actual_Source_guard_rejects_our_explicit_OS_fixture(self):
        self.reject(self.f.original_stdlib_guard)
    def test_python_getframe_replacement_refuses_before_reading_any_frame(self):
        self.h.sys=types.SimpleNamespace(_getframe=lambda depth:types.SimpleNamespace())
        self.reject(lambda:self.h.original_api_claim_capability(self.f.root))
    def test_fake_frame_is_rejected_even_with_explicit_builtin_guard_fixture(self):
        self.h._claim_context_frame_binding=lambda:None
        self.h.sys=types.SimpleNamespace(_getframe=lambda depth:types.SimpleNamespace())
        self.reject(lambda:self.h.original_api_claim_capability(self.f.root))
    def test_actual_local_fd_EX_is_never_downgraded_or_released(self):
        with self.f.path.open('a+b')as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB);cap=self.f.capability(held)
            self.assertTrue(self.h.validate_original_claim_capability(self.f.root,cap))
            with self.f.path.open('rb')as other:
                with self.assertRaises(BlockingIOError):fcntl.flock(other,fcntl.LOCK_SH|fcntl.LOCK_NB)
    def test_wrong_pid_thread_inode_bool_or_root_refuses(self):
        with self.f.path.open('a+b')as held:
            cap=self.f.capability(held)
            for i,v in [(1,Path('/other')),(2,os.getpid()+1),(2,True),(3,threading.get_ident()+1),(4,cap[4]+1),(5,cap[5]+1)]:
                bad=list(cap);bad[i]=v;self.reject(lambda:self.h.validate_original_claim_capability(self.f.root,tuple(bad)))
    def test_closed_or_forged_file_object_refuses(self):
        with self.f.path.open('a+b')as held:cap=self.f.capability(held)
        self.reject(lambda:self.h.validate_original_claim_capability(self.f.root,cap))
        self.reject(lambda:self.h.validate_original_claim_capability(self.f.root,(1,*cap[1:])))
    def test_missing_lock_released_FD_and_wrong_owner_refuse_with_fdinfo_fixture(self):
        with self.f.path.open('a+b')as held:
            cap=self.f.capability(held);s=os.fstat(held.fileno())
            for raw in [b'pos: 0\n',b'lock: -> 1: FLOCK ADVISORY WRITE 1 0:0:1 0 EOF\n',
                    ('lock: 1: FLOCK ADVISORY READ %d %x:%x:%d 0 EOF\n'%(os.getpid(),os.major(s.st_dev),os.minor(s.st_dev),s.st_ino)).encode(),
                    ('lock: 1: FLOCK ADVISORY WRITE %d %x:%x:%d 0 EOF\n'%(os.getpid()+1,os.major(s.st_dev),os.minor(s.st_dev),s.st_ino)).encode(),b'x'*8193]:
                self.f.raw=raw;self.reject(lambda:self.h.validate_original_claim_capability(self.f.root,cap))
    def test_duplicate_fdinfo_rows_and_wrong_inode_refuse(self):
        with self.f.path.open('a+b')as held:
            cap=self.f.capability(held);s=os.fstat(held.fileno())
            row=('lock: 1: FLOCK ADVISORY WRITE %d %x:%x:%d 0 EOF\n'%(os.getpid(),os.major(s.st_dev),os.minor(s.st_dev),s.st_ino)).encode()
            for raw in [row+row,row.replace(str(s.st_ino).encode(),b'1')]:
                self.f.raw=raw;self.reject(lambda:self.h.validate_original_claim_capability(self.f.root,cap))
    def test_no_API_frame_mints_no_capability_and_ordinary_SH_remains(self):
        self.assertIsNone(self.h.original_api_claim_capability(self.f.root))
        with self.h._original_claim_resource_lock(self.f.root):pass
        with self.f.path.open('a+b')as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                with self.h._original_claim_resource_lock(self.f.root):pass
    def test_actual_g_guard_recheck_reuses_only_its_local_cap_and_keeps_EX(self):
        calls=[]
        def admission(*args,**kwargs):
            with self.h._original_claim_resource_lock(self.f.root):
                with self.f.path.open('rb')as other:
                    with self.assertRaises(BlockingIOError):fcntl.flock(other,fcntl.LOCK_SH|fcntl.LOCK_NB)
                calls.append(True)
        self.g.admission=admission
        def callback():
            with self.g.claim_guard(self.f.root,{'params':{'deterministic_grant':True}},{},'fixture','GEN')as recheck:recheck()
        self.f.api.claim_task_atomically(self.f.root,callback)
        self.assertEqual(calls,[True,True]);self.assertGreaterEqual(self.f.reads,6)
    def test_unknown_API_frame_cannot_supply_lock(self):
        def callback():self.assertIsNone(self.h.original_api_claim_capability(self.f.root))
        # Deliberately not a fixed API function; no externally supplied FD path.
        callback()
    def test_same_API_name_with_wrong_actual_Code_refuses(self):
        declaration=compile('def claim_task_atomically(root,call):\n return call()\n',self.f.api.__file__,'exec')
        fake=types.FunctionType(nested(declaration,'claim_task_atomically'),vars(self.f.api))
        self.reject(lambda:fake(self.f.root,lambda:self.h.original_api_claim_capability(self.f.root)))
    def test_same_Code_with_alien_API_globals_refuses(self):
        fn=self.f.api.claim_task_atomically
        fake=types.FunctionType(fn.__code__,dict(vars(self.f.api)))
        self.reject(lambda:fake(self.f.root,lambda:self.h.original_api_claim_capability(self.f.root)))
    def test_API_frame_beyond_eight_layers_cannot_mint(self):
        def deep(n):return deep(n-1)if n else self.h.original_api_claim_capability(self.f.root)
        self.assertIsNone(self.f.api.claim_task_atomically(self.f.root,lambda:deep(12)))
    def test_multiple_API_frames_refuse_before_minting(self):
        declaration=compile('def claim_task_atomically(root,call,held):\n lock=held\n return call()\n',self.f.api.__file__,'exec')
        fn=types.FunctionType(nested(declaration,'claim_task_atomically'),vars(self.f.api))
        self.f.api.claim_task_atomically=fn
        with self.f.path.open('a+b')as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.reject(lambda:fn(self.f.root,lambda:fn(self.f.root,lambda:self.h.original_api_claim_capability(self.f.root),held),held))
    def test_copied_capability_outside_source_recheck_does_not_bypass_SH(self):
        with self.f.path.open('a+b')as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.h.untrusted_copied_capability=self.f.capability(held)
            with self.assertRaises(BlockingIOError):
                with self.h._original_claim_resource_lock(self.f.root):pass
    def controller_guard(self):
        raw=(D/'research_program_controller.py').read_bytes()
        node=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name=='admission_guard')
        scope=dict(ROOT=self.f.root,SCHEMA='fixture_schema',contextmanager=contextmanager,fcntl=fcntl,os=os)
        exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_candidate_controller_guard_only','exec'),scope)
        return scope['admission_guard']
    def test_controller_materialization_original_guard_uses_T_SH_before_A_EX(self):
        called=[]
        with self.controller_guard()([{'task_id':'fixture','params':{'research_program_id':'fixture'}}],self.f.root):
            with self.f.path.open('rb')as compatible:fcntl.flock(compatible,fcntl.LOCK_SH|fcntl.LOCK_NB)
            with self.f.path.open('rb')as exclusive:
                with self.assertRaises(BlockingIOError):fcntl.flock(exclusive,fcntl.LOCK_EX|fcntl.LOCK_NB)
            called.append(True)
        self.assertEqual(called,[True])
    def test_controller_busy_T_refuses_before_admission_file_creation(self):
        p=self.f.root/'14_ledgers/.research_program_admission.lock'
        with self.f.path.open('a+b')as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                with self.controller_guard()([{'task_id':'fixture','params':{'research_program_id':'fixture'}}],self.f.root):self.fail('must refuse')
        self.assertFalse(p.exists())
    def test_g_has_exact_five_writer_order_sites_and_original_admission_context(self):
        tree=ast.parse(G.read_bytes());seen=[]
        for n in tree.body:
            if isinstance(n,ast.FunctionDef)and any(isinstance(x,ast.With)and any(isinstance(z.context_expr,ast.Call)and isinstance(z.context_expr.func,ast.Name)and z.context_expr.func.id=='original_resource_writer_claim_guard'for z in x.items)for x in ast.walk(n)):seen.append(n.name)
        self.assertEqual(seen,['prepare_k_published_recovery','issue','register','revoke','observe'])
        self.assertLessEqual(G.stat().st_size,131072)
    def test_no_dynamic_module_namespace_IO_state_or_ContextVar(self):
        fragment=(D/'held_claim_context.fragment.Source.py').read_text()
        self.assertNotIn('ContextVar',fragment)
        self.assertTrue(all(isinstance(n,ast.FunctionDef)for n in ast.parse(fragment).body))

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    print(json.dumps(dict(methods=result.testsRun,failures=len(result.failures),errors=len(result.errors),
        Root_actions=False,actual_local_flock=True,Linux_fdinfo_UID_and_API_identity='EXPLICIT_FIXTURES_NOT_LINUX_OR_RUN_QUALIFICATION')))
    raise SystemExit(not result.wasSuccessful())
