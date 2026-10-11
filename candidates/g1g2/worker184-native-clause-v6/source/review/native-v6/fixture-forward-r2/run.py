"""Fixed original native function bodies; bottom query/DLL/volume fixtures only.

No Windows, child, native filesystem or runtime-source edits. This verifies the
ordered diagnostic split, not the actual reason for Main's 183 failure.
"""
import ast
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import hashlib
import io
import itertools
import json
import os
from pathlib import Path, PureWindowsPath
import struct
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parent / 'original-fixed'
MANIFEST = json.loads((SNAPSHOT / 'MANIFEST.json').read_text())
for row in MANIFEST['files']:
    raw = (SNAPSHOT / row['path']).read_bytes()
    if len(raw) != row['size_bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
        raise ValueError('fixed_original_native_source_CHANGED')

V5 = 'candidate/runtime/d_claimed_shared_preserving_r5/qf_d_project_native_pages_diagnostic_v5.py'
V6 = 'candidate/runtime/d_claimed_shared_preserving_r6/qf_d_project_native_pages_diagnostic_v6.py'
SAMPLER = 'inputs/worker174-d/runtime/qf_d_storage/sampler.py'
PAGES = 'inputs/worker174-d/runtime/qf_d_native_pages.py'
CONSUMER = 'inputs/worker174-d/runtime/qf_d_storage/consumer.py'
ALLOCATION = 'candidate/worker/qf_d_project_allocation.py'


def tree(relative):
    return ast.parse((SNAPSHOT / relative).read_bytes(), filename=str(SNAPSHOT / relative))


def execute_nodes(relative, names, namespace):
    nodes = [node for node in tree(relative).body
             if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    if {node.name for node in nodes} != set(names):
        raise ValueError('actual_source_named_body_missing')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SNAPSHOT / relative), 'exec'), namespace)


common = {'ctypes': ctypes, 'w': w, 'contextmanager': contextmanager,
          'os': os, 'time': time, 'struct': struct, 'hashlib': hashlib,
          'PureWindowsPath': PureWindowsPath}
execute_nodes(CONSUMER, {'require'}, common)
common['c'] = SimpleNamespace(require=common['require'])
execute_nodes(SAMPLER, {'reject_named_streams', 'WindowsHandles'}, common)
execute_nodes(ALLOCATION, {'need', 'directory_stream_upper_bound'}, common)
common['MAX_NAMES'] = 4096
execute_nodes(PAGES, {'Native'}, common)
OriginalNative = common['Native']
WindowsHandles = common['WindowsHandles']
require = common['require']


def diagnostic_namespace(relative):
    namespace = dict(common, OriginalNative=OriginalNative,
                     DIRECTORY_STREAM_SCHEMA='held_directory_stream_enumeration_v1',
                     ERROR_HANDLE_EOF=38, ERRORS={5: 'ACCESS_DENIED', 6: 'INVALID_HANDLE',
                         50: 'NOT_SUPPORTED', 87: 'INVALID_PARAMETER',
                         122: 'BUFFER_INSUFFICIENT', 234: 'BUFFER_MORE_DATA'},
                     PREFIX='readonly_native_directory_stream_')
    names = {'directory_stream_query', 'Native'}
    if relative == V6:
        names.add('object_allocation_guard')
    execute_nodes(relative, names, namespace)
    return namespace


old = diagnostic_namespace(V5)
new = diagnostic_namespace(V6)
# Execute the exact old require(expression) node, not a handwritten predicate.
directory = next(node for node in tree(V5).body
                 if isinstance(node, ast.ClassDef) and node.name == 'Native')
predicate = next(node for node in ast.walk(directory)
                 if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                 and len(node.value.args) > 1 and isinstance(node.value.args[1], ast.Constant)
                 and node.value.args[1].value == 'native_object_allocation_or_alias')
function = ast.FunctionDef(name='original_guard', args=ast.arguments(
    posonlyargs=[], args=[ast.arg(arg='info')], kwonlyargs=[], kw_defaults=[], defaults=[]),
    body=[predicate], decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
             str(SNAPSHOT / V5), 'exec'), old)


def outcome(function, value):
    try:
        function(value)
    except Exception as error:
        return type(error).__name__, str(error)
    return 'ACCEPTED', None


class BottomAPI:
    """Native query transport fixture; actual query/raw_info/info remain bodies.

    Host ctypes structure layout is not claimed to be Windows ABI validation.
    """
    def __init__(self, child):
        self.child = child
        self.calls = []
        self.closed = []
        self.error = 0

    def set_error(self, value):
        self.error = value

    def get_error(self):
        return self.error

    def values(self, handle):
        default = dict(directory=True, links=1, allocated=4096,
                       attributes=0, delete_pending=False, compressed=0,
                       volume_serial=17)
        if handle == 3:
            default.update(self.child)
        return default

    def GetFileInformationByHandleEx(self, handle, kind, pointer, size):
        self.calls.append((handle, kind))
        fields = self.values(handle)
        if kind == 7:
            if fields['directory']:
                self.error = 38
                return 0
            name = '::$DATA'.encode('utf-16-le')
            raw = struct.pack('<IIqq', 0, len(name), 0, fields['allocated']) + name
            ctypes.memmove(pointer, raw, len(raw))
            return 1
        result = pointer._obj
        if kind == 1:
            result.AllocationSize = fields['allocated']
            result.EndOfFile = 0
            result.NumberOfLinks = fields['links']
            result.DeletePending = fields['delete_pending']
            result.Directory = fields['directory']
        elif kind == 0:
            result.Attributes = fields['attributes']
            result.Write = 7
            result.Change = 8
        elif kind == 18:
            result.VolumeSerial = fields['volume_serial']
            result.FileId[:] = int(handle).to_bytes(8, 'little') + b'\x00' * 8
        elif kind == 8:
            result.Size = fields['compressed']
        else:
            raise AssertionError('fixture unexpected query kind')
        return 1

    def CloseHandle(self, handle):
        self.closed.append(handle.value if hasattr(handle, 'value') else handle)
        return 1


def native_fixture(child):
    api = BottomAPI(child)
    fs = WindowsHandles.__new__(WindowsHandles)
    fs.k = api
    fs.volume_id = 'EXPLICIT_NATIVE_VOLUME_FIXTURE'
    fs.initial = {}
    fs.initial[1] = fs.raw_info(1)
    # Only opening/enumeration/volume transport are seams, not info/query/body.
    def opened(parent, name):
        handle = 2 if parent == 1 else 3
        fs.initial[handle] = fs.raw_info(handle)
        return handle
    fs.open_volume = lambda drive: 1
    fs.volume = lambda handle: dict(filesystem='NTFS', drive_type=3)
    fs.open_child = opened
    fs.entries = lambda handle: ['fixture-child'] if handle == 2 else []
    return fs, api


def call_directory(namespace, child):
    fs, api = native_fixture(child)
    obj = namespace['Native'].__new__(namespace['Native'])
    obj.fs = fs
    obj.end = time.monotonic() + 6
    try:
        with patch.object(ctypes, 'set_last_error', api.set_error, create=True), \
             patch.object(ctypes, 'get_last_error', api.get_error, create=True):
            return obj.directory(r'D:\root'), api
    except BaseException as error:
        error.fixture_closed = api.closed
        raise



# Exact no-secret matcher body, with its actual static enum declarations.
bootrel='verification/d-claimed-shared-preserving-source-snapshot-r3/install/qf_d_readonly_bootstrap.py'
boottree=tree(bootrel)
bootns={}
nodes=[v for v in boottree.body if isinstance(v,ast.FunctionDef) and v.name=='diagnostic_failure' or isinstance(v,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('STAGES','CLASSES','FAILURE_CODES') for t in v.targets)]
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SNAPSHOT/bootrel),'exec'),bootns)
import types
bootmodule=types.ModuleType('qf_d_readonly_bootstrap');vars(bootmodule).update(bootns)
sys.modules['qf_d_readonly_bootstrap']=bootmodule
# Execute the actual new diagnostic and first-error bodies without app imports.
for assign in tree(V6).body:
 if isinstance(assign,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('NATIVE_FAILURE_CODES','OPERATIONS','CHILD_STAGES','FAILURE_SEAL') for t in assign.targets):exec(compile(ast.Module(body=[assign],type_ignores=[]),str(SNAPSHOT/V6),'exec'),new)
execute_nodes(V6,{'NativePageFailure','native_failure_projection','safe_child_failure'},new)
PARENT='candidate/runtime/d_claimed_shared_preserving_r6/qf_d_ft2026_8_unadopted_preflight_v6.py'
parentns={'boot':bootmodule,'readonly':SimpleNamespace(actual_pages=SimpleNamespace(native_failure_projection=new['native_failure_projection']))}
for node in tree(PARENT).body:
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('DIAGNOSTIC_FIELD','DIAGNOSTIC_SEAL','DIAGNOSTIC_STAGES','LOCAL_PREDICATES','PROJECTED_PREDICATES','SAFE_EXCEPTION_CLASSES') for t in node.targets):exec(compile(ast.Module(body=[node],type_ignores=[]),str(SNAPSHOT/PARENT),'exec'),parentns)
execute_nodes(PARENT,{'diagnostic_key','FailureReceipt','failure_projection','run'},parentns)
CONTRACT=json.loads((SNAPSHOT/'metadata/d-native-object-clause-v6-r1/DIAGNOSTIC_CONTRACT_FINAL.json').read_bytes())
DELTA=json.loads((SNAPSHOT/'metadata/d-native-object-clause-v6-r1/INSTALL_DELTA.json').read_bytes())
INSERT='candidate/runtime/d_claimed_shared_preserving_r6/qf_d_ft2026_8_preflight_diagnostic_insert_v6.py'
branch=ast.FunctionDef(name='actual_insert',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=v) for v in ('self','task','normalized_type','params')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=tree(INSERT).body[1:],decorator_list=[])
# The first node is only the module docstring; branch executes original insertion body unchanged.
insertns={}
exec(compile(ast.fix_missing_locations(ast.Module(body=[branch],type_ignores=[])),str(SNAPSHOT/INSERT),'exec'),insertns)
parentmodule=types.ModuleType('qf_d_ft2026_8_unadopted_preflight_v6');vars(parentmodule).update(parentns);sys.modules[parentmodule.__name__]=parentmodule
nativemodule=types.ModuleType('qf_d_project_native_pages_diagnostic_v6');vars(nativemodule).update(new);sys.modules[nativemodule.__name__]=nativemodule
class Independent(unittest.TestCase):
 def info(self,**kw):
  v=dict(directory=False,reparse=False,delete_pending=False,links=1,allocated_bytes=4096);v.update(kw);return v
 def test_exact_prior_expression_over_native_abi_domain(self):
  count=0
  for vals in itertools.product((False,True),(False,True),(False,True),(0,1,0xffffffff),(-1,0,4096)):
   v=dict(zip(('directory','reparse','delete_pending','links','allocated_bytes'),vals))
   self.assertEqual(outcome(old['original_guard'],v)[0],outcome(new['object_allocation_guard'],v)[0]);count+=1
  self.assertEqual(count,72)
 def test_shape_strict_types_and_precedence_finite_no_raw_values(self):
  for kw,code in ((dict(links=True),'native_object_NON_DIRECTORY_links_type_UNKNOWN'),(dict(links=-1),'native_object_NON_DIRECTORY_links_negative_UNKNOWN'),(dict(links=None),'native_object_NON_DIRECTORY_links_type_UNKNOWN'),(dict(allocated_bytes=True),'native_object_NON_DIRECTORY_allocation_type_UNKNOWN'),(dict(directory=1),'native_object_directory_type_UNKNOWN')):
   with self.assertRaises(ValueError) as caught:new['object_allocation_guard'](self.info(**kw))
   self.assertEqual(caught.exception.args,(code,));self.assertIn(code,new['NATIVE_FAILURE_CODES'])
  with self.assertRaisesRegex(ValueError,'NON_DIRECTORY_reparse_FORBIDDEN'):new['object_allocation_guard'](self.info(reparse=True,delete_pending=True,links=2,allocated_bytes=-1))
  new['object_allocation_guard'](dict(directory=True,reparse=False,allocated_bytes=0))
 def test_complete_native_class_ast_only_guard_changed_and_stream_exact(self):
  a=next(v for v in tree(V5).body if isinstance(v,ast.ClassDef) and v.name=='Native');b=next(v for v in tree(V6).body if isinstance(v,ast.ClassDef) and v.name=='Native')
  class Replace(ast.NodeTransformer):
   def visit_Expr(self,node):
    if isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id=='object_allocation_guard':return predicate
    return self.generic_visit(node)
  self.assertEqual(ast.dump(a),ast.dump(Replace().visit(b)))
  f=lambda p:next(v for v in tree(p).body if isinstance(v,ast.FunctionDef) and v.name=='directory_stream_query')
  self.assertEqual(ast.dump(f(V5)),ast.dump(f(V6)))
 def test_actual_directory_chain_original_raw_info_and_cleanup_boundary(self):
  value,api=call_directory(new,dict(directory=True,links=0,allocated=8192))
  self.assertEqual(value['allocated_bytes'],4096);self.assertEqual(value['allocated_upper_bound_bytes'],4096);self.assertEqual(api.closed,[3,2,1])
  for links in (0,2):
   with self.assertRaises(ValueError) as caught:call_directory(new,dict(directory=False,links=links,allocated=8192))
   self.assertEqual(caught.exception.fixture_closed,[3,2,1]);self.assertIn('NON_DIRECTORY_links_',caught.exception.args[0])
  fs,api=native_fixture(dict(directory=False,attributes=0x800,allocated=8192,compressed=4096));self.assertEqual(fs.info(3)['allocated_bytes'],4096)
 def test_finite_child_envelope_never_formats_private_error(self):
  class PrivateError(Exception):
   def __str__(self):raise AssertionError('exception formatting forbidden')
  for error in (PrivateError('SECRET'),ValueError('native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED'),ValueError('SECRET path argv token')):
   result=new['safe_child_failure']('CHILD_NATIVE','directory','a'*64,error)
   self.assertEqual(set(result),set(CONTRACT['child_fields']));self.assertNotIn('SECRET',json.dumps(result));self.assertIs(result['raw_error_exported'],False)
  self.assertEqual(new['safe_child_failure']('CHILD_NATIVE','directory','a'*64,ValueError('SECRET'))['predicate'],'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION')
 def test_versioned_imports_selector_contract_enums_pins_consistent(self):
  for stem in ('qf_d_project_readonly_diagnostic','qf_d_ft2026_8_unadopted_preflight','qf_d_ft2026_8_preflight_diagnostic_insert'):
   previous=(SNAPSHOT/f'candidate/runtime/d_claimed_shared_preserving_r5/{stem}_v5.py').read_text();current=(SNAPSHOT/f'candidate/runtime/d_claimed_shared_preserving_r6/{stem}_v6.py').read_text()
   self.assertEqual(ast.dump(ast.parse(previous)),ast.dump(ast.parse(current.replace('_v6','_v5'))))
  for key in ('NATIVE_FAILURE_CODES','OPERATIONS','CHILD_STAGES'):self.assertEqual(set(CONTRACT['native'][key]),set(new[key]))
  for key in ('DIAGNOSTIC_STAGES','LOCAL_PREDICATES','SAFE_EXCEPTION_CLASSES'):self.assertEqual(set(CONTRACT['parent'][key]),set(parentns[key]))
  self.assertEqual(CONTRACT['producer_source_pins'],DELTA['new_members']);self.assertEqual(CONTRACT['worker_insertion_sha256'],DELTA['insertion']['sha256']);self.assertEqual(DELTA['shared_modules_replaced'],[])
  self.assertEqual(CONTRACT['caller_contract']['params']['D_source_preflight'],'original_ft2026_8_claimed_source_preflight_v6_shared180')
  self.assertEqual(CONTRACT['caller_contract']['D_project_observer_mode_source_sha256'],DELTA['new_members'][0]['sha256'])
 def test_actual_parent_first_error_no_retry_and_worker_bounded_projection(self):
  w=SimpleNamespace(node_id='local-01',_runtime_instance_id='gen',_runtime_source_hash='a'*64);task=dict(task_id='t',claim_id='c',worker_generation='gen');calls=[]
  child=new['safe_child_failure']('CHILD_NATIVE','directory','b'*64,ValueError('native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED'))
  receipt=dict(schema='bounded_native_page_process_failure_v4',operation='directory',root_ordinal=10,source_sha256='b'*64,returncode=1,timeout=False,tree_exit_confirmed=True,process_outcome='TERMINAL_UNPROVEN',child=child,source_recheck='MATCH',raw_error_exported=False)
  primary=new['NativePageFailure'](receipt)
  def failing(worker,task,diag):calls.append(1);diag.advance('NATIVE_PAGES');raise primary
  parentns['_run']=failing
  for _ in range(2):
   with self.assertRaises(new['NativePageFailure']) as caught:parentns['run'](w,task)
   self.assertIs(caught.exception,primary)
  self.assertEqual(len(calls),1)
  projected=parentns['failure_projection'](w,task,primary);self.assertTrue(projected['first_failure_preserved']);self.assertEqual(projected['native_child']['child']['predicate'],child['predicate'])
  parentmodule._run=failing
  result=insertns['actual_insert'](w,task,'system_observability',{'D_source_preflight':CONTRACT['caller_contract']['params']['D_source_preflight']})
  self.assertEqual(result['status'],'failed');self.assertEqual(result['details']['D_preflight_failure'],projected);self.assertEqual(result['details']['automatic_retry'],False)
  getattr(w,parentns['DIAGNOSTIC_FIELD']).native_child['child']=dict(child,source_sha256='c'*64)
  result=insertns['actual_insert'](w,task,'system_observability',{'D_source_preflight':CONTRACT['caller_contract']['params']['D_source_preflight']})
  self.assertEqual(result['details']['D_preflight_failure']['predicate'],'UNAVAILABLE');self.assertIsNone(result['details']['D_preflight_failure']['native_child'])

effects=[]
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn','os.fork','ctypes.dlopen','sqlite3.connect'):
  effects.append(event);raise RuntimeError('review_forbidden_effect')
sys.addaudithook(audit)
text=io.StringIO();result=unittest.TextTestRunner(stream=text,verbosity=2).run(unittest.TestSuite([Independent('test_actual_parent_first_error_no_retry_and_worker_bounded_projection')]))
report=dict(tests_run=result.testsRun,passed=result.testsRun-len(result.failures)-len(result.errors),failures=len(result.failures),errors=len(result.errors),blocked=effects,network=0,Provider=0,DB=0,actual_child=0,Windows=False,production=0,actual_source_AST=True,fixture='Selected unchanged actual function/class/branch AST bodies; bottom DLL/open/enumeration/volume fixtures; parent _run raises an explicit native failure while actual first-error and insertion bodies execute. Application modules not imported; no native ABI/child/complete parent run qualification.',matrix_rows=72)
with (HERE/'RESULTS.json').open('x') as f:json.dump(report,f,indent=2);f.write('\n')
(HERE/'unittest.txt').open('x').write(text.getvalue());print(json.dumps(report));sys.exit(not result.wasSuccessful())
