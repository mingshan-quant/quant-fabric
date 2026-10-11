from pathlib import Path
import ast,ctypes,hashlib,importlib,io,json,os,struct,sys,time,threading,unittest
from types import SimpleNamespace
from unittest.mock import patch
sys.dont_write_bytecode=True
OUT=Path(__file__).resolve().parent
B=OUT.parents[1]
S=B/'verification/d-native-directory-eof-v5-source-snapshot-r1'
sys.path[:0]=[str(S/'runtime'),str(S/'install')]
blocked=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.fork','os.posix_spawn','ctypes.dlopen','sqlite3.connect'):
        blocked.append(event);raise RuntimeError('forbidden_effect')
    if event=='open':
        path,mode,flags=args
        if isinstance(path,(str,bytes,os.PathLike)) and (flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)):
            if not Path(os.fsdecode(path)).resolve().is_relative_to(OUT):raise RuntimeError('write_outside_review')
sys.addaudithook(audit)
n=importlib.import_module('qf_d_project_native_pages_diagnostic_v5')
def stream(name=':x:$DATA',allocation=4096):
    raw=name.encode('utf-16-le')
    return struct.pack('<IIqq',0,len(raw),1,allocation)+raw

class ABI:
    def __init__(self,replies):self.replies=list(replies);self.error=999;self.calls=[];self.closed=[];self.checked=[]
    def set_error(self,v):self.error=v
    def get_error(self):return self.error
    def GetFileInformationByHandleEx(self,h,cls,buffer,size):
        self.calls.append((h,cls,size,self.error));ok,error,raw=self.replies.pop(0)
        if error is not None:self.error=error
        if raw:ctypes.memmove(buffer,raw,len(raw))
        return ok
    @property
    def k(self):return self
    def open_volume(self,drive):assert drive=='D:';return 1
    def volume(self,h):return dict(filesystem='NTFS',drive_type=3)
    def open_child(self,h,name):assert (h,name)==(1,'root');return 2
    def info(self,h):return dict(directory=True,reparse=False,file_id=('1' if h==1 else '2')*16+'0'*16,allocated_bytes=4096)
    def entries(self,h):assert h==2;return []
    def verify_unchanged(self,h):self.checked.append(h)
    def close(self,h):self.closed.append(h)

class Cases(unittest.TestCase):
    def call(self,replies,directory=False):
        fs=ABI(replies)
        with patch.object(ctypes,'set_last_error',fs.set_error,create=True),patch.object(ctypes,'get_last_error',fs.get_error,create=True):
            if directory:
                native=n.Native.__new__(n.Native);native.fs=fs;native.end=time.monotonic()+6
                value=native.directory(r'D:\root')
            else:value=n.directory_stream_query(fs,17,lambda:None)
        return value,fs
    def test_exact_eof_only_and_directory_allocation_retained(self):
        value,fs=self.call([(0,38,b''),(0,38,b'')],True)
        self.assertEqual(value['allocated_bytes'],4096);self.assertEqual(value['allocated_upper_bound_bytes'],4096)
        self.assertFalse(value['absent']);self.assertEqual(value['directory_stream_enumeration']['query_error'],38)
        self.assertEqual(fs.calls,[(2,7,65536,0)]*2);self.assertEqual(fs.closed,[2,1]);self.assertEqual(fs.checked,[2,1,2])
    def test_finite_native_errors_not_zero(self):
        for code,label in n.ERRORS.items():
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,'^'+n.PREFIX+label+'$'):
                self.call([(0,code,b'')])
    def test_stale_eof_slot_is_cleared_and_unknown_rejected(self):
        for code in (0,999,None):
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,'OTHER_NATIVE_ERROR$'):
                self.call([(0,code,b'')])
    def test_success_uses_actual_buffer_even_if_last_error_eof(self):
        value,fs=self.call([(1,38,stream())]);self.assertEqual(value['allocated_upper_bound_bytes'],4096)
        self.assertEqual(value['outcome'],'NATIVE_STREAMS_RETURNED');self.assertIsNone(value['query_error'])
    def test_success_empty_or_malformed_is_rejected(self):
        for raw in (b'',stream('arbitrary'),struct.pack('<IIqq',0,2,0,-1)+b'x\0'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):self.call([(1,0,raw)])
    def test_buffer_failure_partial_records_not_parsed(self):
        for error in (122,234):
            with self.subTest(error=error),self.assertRaises(ValueError):self.call([(0,error,stream())])
    def test_success_adds_stream_allocation_without_subtracting_native(self):
        value,fs=self.call([(1,0,stream()),(1,0,stream())],True)
        self.assertEqual(value['allocated_bytes'],4096);self.assertEqual(value['allocated_upper_bound_bytes'],8192)
        self.assertEqual(fs.closed,[2,1])
    def test_initial_final_outcome_drift_same_upper_rejected(self):
        with self.assertRaisesRegex(ValueError,'readonly_native_directory_stream_changed'):
            self.call([(0,38,b''),(1,0,stream(allocation=0))],True)
    def test_initial_final_name_drift_same_allocation_rejected(self):
        with self.assertRaisesRegex(ValueError,'readonly_native_directory_stream_changed'):
            self.call([(1,0,stream(':a:$DATA')),(1,0,stream(':b:$DATA'))],True)
    def test_late_error_keeps_original_refusal_and_handles_close(self):
        fs=ABI([(0,38,b''),(0,5,b'')]);native=n.Native.__new__(n.Native);native.fs=fs;native.end=time.monotonic()+6
        with patch.object(ctypes,'set_last_error',fs.set_error,create=True),patch.object(ctypes,'get_last_error',fs.get_error,create=True):
            with self.assertRaisesRegex(ValueError,'ACCESS_DENIED$'):native.directory(r'D:\root')
        self.assertEqual(fs.closed,[2,1])
    def test_finite_child_projection_covers_errors_and_parser_only(self):
        sha=hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest()
        for code in [n.PREFIX+v for v in (*n.ERRORS.values(),'OTHER_NATIVE_ERROR')]+['D_project_allocation:directory_stream_shape_UNKNOWN']:
            child=n.safe_child_failure('CHILD_NATIVE','directory',sha,ValueError(code))
            self.assertEqual(child['predicate'],code);self.assertEqual(len(child),7)
        child=n.safe_child_failure('CHILD_NATIVE','directory',sha,ValueError('private raw path'))
        self.assertEqual(child['predicate'],'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION');self.assertNotIn('private',json.dumps(child))


class Independent(unittest.TestCase):
    def test_terminal_own_info_drift_closes_handles(self):
        fs=ABI([(0,38,b''),(0,38,b'')]);old=fs.info;calls=0
        def info(h):
            nonlocal calls
            if h==2:
                calls+=1
                if calls>=3:return {**old(h),'allocated_bytes':8192}
            return old(h)
        fs.info=info
        native=n.Native.__new__(n.Native);native.fs=fs;native.end=time.monotonic()+6
        with patch.object(ctypes,'set_last_error',fs.set_error,create=True),patch.object(ctypes,'get_last_error',fs.get_error,create=True):
            with self.assertRaisesRegex(ValueError,'readonly_native_directory_changed'):native.directory(r'D:\root')
        self.assertEqual(fs.closed,[2,1])
    def test_close_failure_never_returns_eof_success(self):
        fs=ABI([(0,38,b''),(0,38,b'')]);old=fs.close
        def close(h):
            old(h)
            if h==2:raise ValueError('handle_close_failed')
        fs.close=close;native=n.Native.__new__(n.Native);native.fs=fs;native.end=time.monotonic()+6
        with patch.object(ctypes,'set_last_error',fs.set_error,create=True),patch.object(ctypes,'get_last_error',fs.get_error,create=True):
            with self.assertRaisesRegex(ValueError,'handle_close_failed'):native.directory(r'D:\root')
        self.assertEqual(fs.closed,[2]) # Original chain stops on the first close failure; no success is claimed.
    def test_duplicate_stream_and_sum_overflow_refuse(self):
        first=stream(':a:$DATA');stride=(len(first)+7)//8*8
        first=struct.pack('<I',stride)+first[4:]+b'\0'*(stride-len(first))
        for raw in (first+stream(':A:$DATA'),first+stream(':b:$DATA',2**63-1)):
            with self.subTest(raw=raw),self.assertRaises(ValueError):Cases().call([(1,0,raw)])
    def test_final_deadline_rejects_before_second_native_query(self):
        fs=ABI([(0,38,b''),(0,38,b'')]);native=n.Native.__new__(n.Native);native.fs=fs;native.end=time.monotonic()+6
        old=fs.entries
        def entries(h):native.end=0;return old(h)
        fs.entries=entries
        with patch.object(ctypes,'set_last_error',fs.set_error,create=True),patch.object(ctypes,'get_last_error',fs.get_error,create=True):
            with self.assertRaisesRegex(ValueError,'native_page_deadline'):native.directory(r'D:\root')
        self.assertEqual(len(fs.calls),1);self.assertEqual(fs.closed,[2,1])
    def entry(self):
        tree=ast.parse((S/'integration/qf_d_ft2026_8_preflight_diagnostic_insert_v5.py').read_bytes())
        fn=ast.FunctionDef(name='entry',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg='self'),ast.arg(arg='task')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=ast.parse("normalized_type='system_observability'\nparams=task['params']").body+tree.body,decorator_list=[])
        ns={};exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'<actual_insert>','exec'),ns);return ns['entry']
    def test_actual_selector_bad_contract_sticky_no_retry(self):
        p=importlib.import_module('qf_d_ft2026_8_unadopted_preflight_v5');w=SimpleNamespace(node_id='node',_runtime_instance_id='gen',_runtime_source_hash='a'*64,_research_d_io=None)
        task={'task_id':'t','claim_id':'c','worker_generation':'gen','task_type':'system_observability','params':{'D_source_preflight':p.MODE,'read_only':False}}
        fn=self.entry();result=fn(w,task);first=getattr(w,p.DIAGNOSTIC_FIELD).first_error
        self.assertEqual(result['details']['D_preflight_failure']['stage'],'ENTRY_CONTRACT');self.assertFalse(result['details']['automatic_retry']);self.assertEqual(fn(w,task),result);self.assertIs(getattr(w,p.DIAGNOSTIC_FIELD).first_error,first)
    def test_v4_selector_does_not_enter_v5(self):
        result=self.entry()(SimpleNamespace(),{'params':{'D_source_preflight':'original_ft2026_8_claimed_source_preflight_v4_shared180'}})
        self.assertIsNone(result)

selected=['test_exact_eof_only_and_directory_allocation_retained','test_finite_native_errors_not_zero','test_stale_eof_slot_is_cleared_and_unknown_rejected','test_success_uses_actual_buffer_even_if_last_error_eof','test_success_empty_or_malformed_is_rejected','test_initial_final_outcome_drift_same_upper_rejected','test_initial_final_name_drift_same_allocation_rejected','test_late_error_keeps_original_refusal_and_handles_close']
suite=unittest.TestSuite([Cases(name) for name in selected]);suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(Independent))
log=io.StringIO();r=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
v={'tests_run':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'blocked_effects':blocked,'selected_author_cases':len(selected),'new_independent_cases':6,'Windows':False,'real_child':False,'native_authority':False,'program_network_calls':0,'program_provider_calls':0,'program_db_calls':0,'engineering_model_activity':'NOT_ZERO','engineering_usage_and_fee':'UNKNOWN'}
for name,data in [('RESULTS.json',json.dumps(v,indent=2)+'\n'),('unittest.txt',log.getvalue())]:
    with (OUT/name).open('x') as f:f.write(data)
print(json.dumps(v));print(log.getvalue());sys.exit(not r.wasSuccessful())
