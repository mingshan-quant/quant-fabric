"""Exact v5 directory body; fake DLL ABI only, no Windows or child execution."""
from pathlib import Path
import ctypes, hashlib, importlib, io, json, struct, sys, time, unittest
from types import SimpleNamespace
from unittest.mock import patch
B=Path(__file__).resolve().parents[2];sys.dont_write_bytecode=True
sys.path[:0]=[str(B/'candidate/runtime/d_claimed_shared_preserving_r5'),
             str(B/'verification/d-claimed-shared-preserving-source-snapshot-r3/install')]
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

blocked=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn','os.fork','ctypes.dlopen','sqlite3.connect'):
        blocked.append(event);raise RuntimeError('forbidden_effect')
sys.addaudithook(audit)
out=io.StringIO();r=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
v=dict(schema='native_directory_eof_v5_author_r1',tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),
    native_source_sha256=hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest(),blocked=blocked,
    Windows=False,real_child_executed=False,actual182_win32_error_proven=False,Provider_calls=0,network_calls=0,
    doubles=['DLL BOOL and immediate last-error slot','directory metadata and handles; original chain/directory bodies execute'])
here=Path(__file__).parent;(here/'RESULTS.json').write_text(json.dumps(v,indent=2)+'\n');(here/'unittest.txt').write_text(out.getvalue())
print(json.dumps(v));print(out.getvalue());sys.exit(not r.wasSuccessful())
