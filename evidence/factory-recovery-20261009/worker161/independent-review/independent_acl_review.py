"""Offline independent ACL-diagnostic delta review, no native DLL/process/network."""
import ast
import copy
import ctypes as C
import difflib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import sys
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
RUN = HERE.parent
NEW = HERE / 'inputs'
OLD = RUN / 'worker160-candidate/runtime/worker'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
sys.dont_write_bytecode = True
DENIED = []
CASES = []


def audit(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn', 'ctypes.dlopen', 'sqlite3.connect'}:
        DENIED.append(event)
        raise PermissionError('offline_review_only')
    if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).absolute()
        mode, flags = args[1:3]
        if str(path).startswith('/opt/quant-fabric') or path.name in {'.env', 'google_token.json'}:
            raise PermissionError('no_production_or_secrets')
        write = isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        write = write or isinstance(mode, str) and any(x in mode for x in 'wax+')
        if write and not path.is_relative_to(HERE):
            DENIED.append('outside_write')
            raise PermissionError('review_write_scope')


sys.addaudithook(audit)
sys.path.insert(0, str(NEW / 'fixtures'))
import native_acl_doubles as d
g = d.g
spec = importlib.util.spec_from_file_location('actual160_custody_reference', OLD / 'qf_system_executable_custody.py')
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
capture_path = RUN / 'worker160-candidate/NATIVE007-6644-6656.json'
capture_raw = capture_path.read_bytes()
assert sha(capture_raw) == '16e8b78ef5c9fe326718202525e81cfacb2045a9f46ae6bdeeb7ab66544315c0'
capture = json.loads(capture_raw)
native = next(r['payload'] for r in capture['small_evidence_reports'] if r['index_commit'] == 6653)
ACTUAL_PATH = native['system_executable_custody']['signature_diagnostic']['catalog']['catalog_path']


def call_chain(module, fail_path, failure, recheck=False):
    with patch.object(d, 'g', module), patch.object(d.original, 'g', module), patch.object(d, 'NATIVE_CLASS', module.Native), patch.object(d.original, 'CAT', ACTUAL_PATH):
        h = d.ACLHarness()
        h.fail_path, h.failure, h.fail_recheck = fail_path, failure, recheck
        bound, error, signature = h.invoke(lambda b: b.check())
        evidence = bound.evidence if error is None else error.system_executable_diagnostics
        summary = {'error_type': type(error).__name__ if error else None, 'error': str(error) if error else None,
            'handles': h.handles, 'closed': h.closed, 'calls': h.calls, 'acl_handles': h.acl_handles,
            'freed_count': len(h.freed), 'digest_calls': h.digest_calls, 'hash_calls': h.hash_calls}
        return summary, evidence


class Vector:
    """Independent ACL parser buffers with multiple ACEs and exact native values."""
    def __init__(self, module, rows, owner='S-1-5-18', security_result=0, ace_result=1):
        self.m, self.rows, self.owner = module, rows, owner
        self.security_result, self.ace_result = security_result, ace_result
        self.buffers, self.sids, self.calls, self.freed = [], {}, [], []
        self.n = module.Native.__new__(module.Native)
        self.n._acl_observation = {}
        self.n.security, self.n.ace, self.n.free, self.n._sid = self.security, self.ace, self.free, self.sid

    def security(self, handle, kind, flags, owner, group, dacl, sacl, descriptor):
        self.calls.append(('GetSecurityInfo', handle, kind, flags))
        if self.security_result: return self.security_result
        header = C.create_string_buffer(struct.pack('<BBHHH', 2, 0, 8+24*len(self.rows), len(self.rows), 0))
        self.buffers.append(header)
        C.cast(dacl, C.POINTER(self.m.PTR)).contents.value = C.addressof(header)
        C.cast(owner, C.POINTER(self.m.PTR)).contents.value = 123
        C.cast(descriptor, C.POINTER(self.m.PTR)).contents.value = 456
        self.sids[123] = self.owner
        self.aces = []
        for kind, flags, mask, sid in self.rows:
            buf = C.create_string_buffer(struct.pack('<BBHI', kind, flags, 24, mask)+b'\0'*16)
            self.buffers.append(buf); self.aces.append(buf)
            self.sids[C.addressof(buf)+8] = sid
        return 0

    def ace(self, dacl, index, pointer):
        self.calls.append(('GetAce', index))
        if not self.ace_result: return self.ace_result
        C.cast(pointer, C.POINTER(self.m.PTR)).contents.value = C.addressof(self.aces[index])
        return self.ace_result

    def sid(self, pointer):
        return self.sids[pointer.value if isinstance(pointer, self.m.PTR) else pointer]

    def free(self, descriptor):
        self.freed.append(descriptor.value)

    def run(self):
        try:
            value = self.m.Native.acl(self.n, 42)
            error = None
        except BaseException as exc:
            value, error = None, exc
        return value, error


class Independent(unittest.TestCase):
    def test_01_exact_source_delta_and_actual007_boundary(self):
        a = (OLD / 'qf_system_executable_custody.py').read_bytes()
        b = (NEW / 'runtime/worker/qf_system_executable_custody.py').read_bytes()
        self.assertEqual(sha(a), 'fe403e147143970af2abc9423f880278361ad445606f155937f0a9e1032d11dd')
        self.assertEqual(sha(b), '916d8245541c3f430faa6138c15a449dbb308153da370caeb82effc159c8b1ef')
        (HERE/'actual160-to-r6.diff').write_text(''.join(difflib.unified_diff(a.decode().splitlines(True), b.decode().splitlines(True), fromfile='actual160', tofile='fixedCloudACL-R6')))
        def functions(tree):
            result = {}
            for n in tree.body:
                if isinstance(n, ast.FunctionDef): result[n.name] = n
                elif isinstance(n, ast.ClassDef):
                    for f in n.body:
                        if isinstance(f, ast.FunctionDef): result[n.name+'.'+f.name] = f
            return result
        ta, tb = ast.parse(a), ast.parse(b)
        fa, fb = functions(ta), functions(tb)
        changed = sorted(k for k in fa if ast.dump(fa[k]) != ast.dump(fb[k]))
        self.assertEqual(changed, ['Native._sid','Native.acl','PowerShellCustody.__enter__','PowerShellCustody.__init__','PowerShellCustody._check_held','PowerShellCustody._hold_catalog'])
        self.assertEqual(set(fb)-set(fa), {'_acl_note','_acl_sid_observation','_acl_policy_reason','PowerShellCustody._read_acl','PowerShellCustody._acl_diagnostic_error'})
        self.assertEqual([ast.dump(n) for n in ta.body if isinstance(n, (ast.Assign, ast.Import, ast.ImportFrom))], [ast.dump(n) for n in tb.body if isinstance(n, (ast.Assign, ast.Import, ast.ImportFrom))])
        for method in ('PowerShellCustody.__enter__','PowerShellCustody._check_held','PowerShellCustody._hold_catalog'):
            class Normalize(ast.NodeTransformer):
                def visit_Call(self, node):
                    if isinstance(node.func, ast.Attribute) and node.func.attr == '_read_acl':
                        return ast.Call(func=ast.Attribute(value=ast.Attribute(value=ast.Name(id='self',ctx=ast.Load()),attr='native',ctx=ast.Load()),attr='acl',ctx=ast.Load()),args=[node.args[0]],keywords=[])
                    return self.generic_visit(node)
            self.assertEqual(ast.dump(fa[method]), ast.dump(Normalize().visit(copy.deepcopy(fb[method]))))
        self.assertEqual(g.TRUSTED, old.TRUSTED); self.assertEqual(g.WRITE, old.WRITE)
        for name in ('qf_harness_maintenance.py','qf_process_scope.py','qf_worker_lifecycle.py'):
            self.assertEqual((NEW/'runtime/worker'/name).read_bytes(), (OLD/name).read_bytes())
        helper = (NEW/'runtime/worker/qf_windows_private_maintenance.py').read_bytes()
        self.assertEqual(sha(helper),'5ce13cccc5a98d88f3cd4f8ee753894d0d44bfc3d8699649957b442f957083b8')
        self.assertEqual(sha((OLD/'qf_windows_private_maintenance.py').read_bytes()),'5cb8c70a5f651a69f56027ffaec30a015fecc7744426339ccae191a9d0d867a9')
        self.assertEqual(native['first_cause'], 'system_executable_untrusted_write_acl')
        self.assertNotIn('acl_failure', native['system_executable_custody'])
        self.assertEqual(g.catalog_path(ACTUAL_PATH), old.catalog_path(ACTUAL_PATH))
        CASES.append({'case':'source_delta','changed_functions':changed,'actual007_missing_acl_not_invented':True,'bundled_private_helper_not_qualified_for_replacement':True})

    def test_02_actual_path_chain_old_new_behavior_and_cleanup_parity(self):
        contexts = [(g.CATALOG_ROOT,False),(str(g.PureWindowsPath(ACTUAL_PATH).parent),False),(ACTUAL_PATH,False),(r'C:\Windows',True),(g.PATH,False),(g.PATH,True)]
        conditions = [None,'policy','owner','security','null_dacl','count','get_ace','kind','length','sid','inherit_only','deny','readonly','max_count']
        for path, repeat in contexts:
            for condition in conditions:
                with self.subTest(path=path,recheck=repeat,condition=condition):
                    before,_ = call_chain(old,path,condition,repeat)
                    after,e = call_chain(g,path,condition,repeat)
                    self.assertEqual(before,after)
                    self.assertEqual(set(after['closed']),set(after['handles']))
                    if condition == 'policy':
                        record=e['acl_failure']
                        self.assertEqual(record['object_path'].casefold(),path.casefold())
                        self.assertEqual(record['stage'],'HELD_RECHECK' if repeat else ('EXECUTABLE_FIRST_READ' if path==g.PATH else 'CATALOG_FIRST_READ'))
                        self.assertEqual(record['first_rejected_ace']['sid'],'S-1-1-0')
                    self.assertLess(len(json.dumps(e)),20000)
        CASES.append({'case':'chain_parity','paired_cases':len(contexts)*len(conditions),'native_API':False,'actual007_path_used':True})

    def test_03_multiple_ace_index_exact_bits_and_return_types(self):
        rows=[(1,0,2,'S-1-1-0'),(0,8,2,'S-1-1-0'),(0,16,2,'S-1-1-0')]
        x=Vector(g,rows);value,error=x.run()
        self.assertIsInstance(error,g.CustodyError)
        record=x.n._acl_observation
        self.assertEqual(record['first_rejected_ace']['index'],2)
        self.assertEqual(record['first_rejected_ace']['matched_write_bits_u32'],2)
        self.assertEqual(record['first_rejected_ace']['flags'],16)
        self.assertEqual(x.freed,[456])
        controls=[[],[(0,0,2,'S-1-5-18')],[(0,0,2,'S-1-1-0')],rows,[(0,8,2,'S-1-1-0')],[(1,0,2,'S-1-1-0')],[(0,0,0x20000,'S-1-1-0')]]
        for values in controls:
            for status,ace in [(0,1),(5,1),(0,0),(0,7)]:
                a,b=Vector(old,values,security_result=status,ace_result=ace),Vector(g,values,security_result=status,ace_result=ace)
                av,ae=a.run();bv,be=b.run()
                self.assertEqual(av,bv)
                self.assertEqual((type(ae),str(ae)),(type(be),str(be)))
                self.assertEqual(a.calls,b.calls);self.assertEqual(a.freed,b.freed)
                if be is None:self.assertIs(type(bv),tuple)
        CASES.append({'case':'native_parser_vector_parity','paired_cases':28,'descriptor_freed_same':True})

    def test_04_native_note_sink_error_preserves_policy_and_acceptance(self):
        class Broken(dict):
            def update(self,*a,**k): raise KeyboardInterrupt('diagnostic sink')
        for sid in ['S-1-1-0','S-1-5-18']:
            v=Vector(g,[(0,0,2,sid)]);v.n._acl_observation=Broken()
            value,error=v.run()
            if sid=='S-1-1-0':self.assertEqual(str(error),'system_executable_untrusted_write_acl')
            else:self.assertIsNone(error);self.assertEqual(value,('S-1-5-18',[(0,0,2,sid)]))
            self.assertEqual(v.freed,[456])
            self.assertEqual(v.n._acl_diagnostic_error_type,'KeyboardInterrupt')

    def test_05_read_acl_sink_and_attachment_errors_preserve_primary_object(self):
        class Broken(dict):
            def __setitem__(self,key,value):
                if key in ('acl_observation','acl_failure'): raise SystemExit(41)
                super().__setitem__(key,value)
        primary=KeyboardInterrupt('independent primary')
        class Native:
            def __setattr__(self,key,value):
                if key=='_acl_observation': raise ValueError('diagnostic attach')
                super().__setattr__(key,value)
            def acl(self,handle): raise primary
        p=g.PowerShellCustody(g.PATH,time.monotonic()+10);p.native=Native();p.evidence=Broken(p.evidence)
        for _ in range(12):
            with self.assertRaises(KeyboardInterrupt) as caught:p._read_acl(7,g.PATH,False,(1,0,7,8,1,(0,1),0),'HELD_RECHECK')
            self.assertIs(caught.exception,primary)
        self.assertLessEqual(len(p.evidence['acl_diagnostic_errors']),8)

    def test_06_cancellation_keeps_cleanup_in_complete_custody_flow(self):
        with patch.object(d.original,'CAT',ACTUAL_PATH):
            h=d.ACLHarness();original_acl=h.native.acl
            primary=SystemExit(73)
            def failing(handle):
                if h.handles[handle][0].casefold()==ACTUAL_PATH.casefold():raise primary
                return original_acl(handle)
            h.native.acl=failing
            _,error,signature=h.invoke()
            self.assertIs(error,primary)
            self.assertEqual(set(h.closed),set(h.handles))
            self.assertTrue(signature['catalog']['admin_released'])
            self.assertTrue(signature['catalog']['catalog_context_released'])
            self.assertEqual(error.system_executable_diagnostics['acl_failure']['state'],'UNOBSERVED_NATIVE_OR_ADAPTER_EXCEPTION')
            self.assertNotIn(('trust',1,2),h.calls)

    def test_07_sid_conversion_actual_type_and_free_parity(self):
        for module in (old,g):
            n=module.Native.__new__(module.Native);n._acl_observation={};freed=[];calls=[]
            buf=C.create_unicode_buffer('S-1-5-18')
            def convert(pointer,out):
                calls.append(pointer);C.cast(out,C.POINTER(module.PTR)).contents.value=C.addressof(buf);return 2
            n.sid_string=convert;n.free=lambda pointer:freed.append(pointer.value)
            self.assertEqual(n._sid(101),'S-1-5-18');self.assertEqual(freed,[C.addressof(buf)])
            self.assertEqual(calls,[101])
            n.sid_string=lambda *a:0
            with self.assertRaisesRegex(module.CustodyError,'sid_unavailable'):n._sid(101)
            with self.assertRaisesRegex(module.CustodyError,'sid_unavailable'):n._sid(None)
            self.assertEqual(len(freed),1)

    def test_08_metadata_bound_and_no_raw_pointer_or_rows(self):
        rows=[(1,0,2,'S-1-1-0')]*127+[(0,16,2,'S'*1000)]
        v=Vector(g,rows);_,error=v.run();self.assertIsInstance(error,g.CustodyError)
        r=v.n._acl_observation;self.assertEqual(r['first_rejected_ace']['index'],127)
        self.assertEqual(len(r['first_rejected_ace']['sid']),256);self.assertTrue(r['first_rejected_ace']['sid_truncated'])
        self.assertNotIn('rows',r);self.assertNotIn('handle',r);self.assertLess(len(json.dumps(r)),8192)
        v=Vector(g,rows+[(0,0,2,'S-1-1-0')]);_,error=v.run()
        self.assertEqual(str(error),'system_executable_unsafe_acl')
        self.assertEqual(v.calls,[('GetSecurityInfo',42,1,5)])
        self.assertEqual(v.freed,[456])

    def test_09_trust_and_path_refusals_still_hold(self):
        with patch.object(d.original,'CAT',ACTUAL_PATH):
            for condition in ('publisher','file_trust','member_trust','hash_drift','catalog_drift','outside_path'):
                h=d.ACLHarness()
                if condition=='publisher':h.publisher='Not Microsoft'
                if condition=='file_trust':h.result[2]=-1
                if condition=='member_trust':h.result[3]=-1
                if condition=='hash_drift':h.changed_hash=True
                if condition=='catalog_drift':h.changed_catalog=True
                if condition=='outside_path':h.catalog_path=r'C:\Other\a~.cat'
                _,error,_=h.invoke();self.assertIsInstance(error,g.CustodyError)
                self.assertEqual(set(h.closed),set(h.handles))
                CASES.append({'case':condition,'error':str(error)})


if __name__ == '__main__':
    output=io.StringIO()
    result=unittest.TextTestRunner(stream=output,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Independent))
    (HERE/'INDEPENDENT_LOG.txt').write_text(output.getvalue())
    summary={'success':result.wasSuccessful(),'tests':result.testsRun,'errors':len(result.errors),'failures':len(result.failures),'cases':CASES,'audit_denials':DENIED,'native_windows':False,'network_calls':0,'task_dispatches':0,'provider_calls':0,'production_writes':0,'source_modified':False,'python':sys.version}
    (HERE/'INDEPENDENT_RESULTS.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(output.getvalue());print(json.dumps(summary))
    sys.exit(0 if result.wasSuccessful() and not DENIED else 1)
