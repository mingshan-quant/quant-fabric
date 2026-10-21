"""Rebuilt private loader plus actual API CodeTypes; no API initialization."""
from pathlib import Path
import ast,builtins,datetime,hashlib,importlib.util,json,logging,sys,types
ROOT=Path(__file__).resolve().parents[1]
REBUILD=ROOT/'tools/source_build/owned_v2/rebuild_A3_RUN101.py'
_spec=importlib.util.spec_from_file_location('offline_A3_rebuild',REBUILD)
_rebuild=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_rebuild)
import tempfile
_temp=tempfile.TemporaryDirectory(prefix='qf-A3-closure-')
_prepared=Path(_temp.name).resolve()/'prepared'
build=_rebuild.rebuild(ROOT,_prepared)
RUN=_prepared/build['source_directory'];sys.path.insert(0,str(RUN))

import qf_current_eligible_p_r8 as dispatch
import qf_current_eligible_issuer_r8 as issuer
from qf_typed_migration_r2 import loaded
from qf_typed_engine_r1.source import nested
checks=[]
for module in(dispatch,issuer,dispatch.common,dispatch.selector):
 loaded.module(module);checks.append('actual_original_loaded_module:'+module.__name__)
API=ROOT/'runtime/api/main.py';raw=API.read_bytes();api=types.ModuleType('actual_API_CodeType_fixture');api.__file__=str(API);api.__builtins__=vars(builtins);code=compile(raw,str(API),'exec',dont_inherit=True);nodes={n.name:n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
for name in set(dispatch.selector.HELPERS)|{'claim_task_atomically','renew_worker_task_lease','canonical_d_task_inventory'}:
 api.__dict__[name]=types.FunctionType(nested(code,name),vars(api),name,tuple(ast.literal_eval(x)for x in nodes[name].args.defaults)or None)
api.PROJECT_ROOT=Path('/opt/quant-fabric');api.READ_LEGACY_TASKS=False;api.Path=Path;api.json=json;api.hashlib=hashlib;api.datetime=datetime.datetime;api.TASKS_LEDGER=api.PROJECT_ROOT/'14_ledgers/tasks.jsonl';api.LEGACY_TASKS_LEDGER=api.PROJECT_ROOT/'02_tasks/tasks.jsonl';api._QUARANTINE_DIGEST_CACHE={};api.api_logger=logging.getLogger('Source-fixture-only')
proof,checker=dispatch.prove_api_and_checker(api);assert proof==dispatch.prove_api(api);assert checker(api,raw,'parse_iso')is api.parse_iso;checks.append('actual_original_module_qualification_to_new_proof_and_callback_full_Source_chain')
static=dispatch.source_proof(dispatch.read_API_source(api.__file__));assert set(proof)-set(static)=={'selector_legacy_reader_enabled'}and proof!=static;checks.append('actual_R2_latent_terminal_shape_mismatch_reproduced_exact_one_key')
terminal=dispatch.source_proof_for_api(api,dispatch.read_API_source(api.__file__));assert terminal==proof;checks.append('initial_terminal_complete_proof_equal_actual_false_bool')
api.READ_LEGACY_TASKS=True;assert dispatch.source_proof_for_api(api,raw)!=proof;checks.append('runtime_selector_flag_flip_proof_mismatch_not_discarded')
api.READ_LEGACY_TASKS=0
try:dispatch.source_proof_for_api(api,raw)
except ValueError:checks.append('integer_zero_does_not_pass_exact_bool_gate')
else:raise AssertionError('numeric false accepted')
del api.READ_LEGACY_TASKS
try:dispatch.source_proof_for_api(api,raw)
except AttributeError:checks.append('missing_runtime_selector_flag_refused')
else:raise AssertionError('missing flag accepted')
api.READ_LEGACY_TASKS=False;assert dispatch.source_proof_for_api(api,dispatch.read_API_source(api.__file__))==proof;checks.append('restored_actual_bool_and_fresh_whole_terminal_pass')
saved=dispatch._api_function_from_facts.__code__;dispatch._api_function_from_facts.__code__=(lambda *args:True).__code__
try:
 try:loaded.module(dispatch)
 except ValueError:checks.append('altered_factory_dynamic_body_refused_by_actual_original_module_qualification')
 else:raise AssertionError('changed helper accepted')
finally:dispatch._api_function_from_facts.__code__=saved
# All remaining consumer state/EOF/pending/terminal checks stay exact AST.
oldbuild=json.loads((ROOT/'evidence/root101-owned-v2-local10-build.original.json').read_bytes())
oldissuer=ROOT/'tests/source_fixtures/owned_v2/issuer.before-A3.original.py'
a=ast.parse(oldissuer.read_bytes());b=ast.parse((RUN/'qf_current_eligible_issuer_r8.py').read_bytes());a=next(n for n in a.body if isinstance(n,ast.FunctionDef)and n.name=='read_resources');b=next(n for n in b.body if isinstance(n,ast.FunctionDef)and n.name=='read_resources')
for call in ast.walk(b):
 if isinstance(call,ast.Call)and isinstance(call.func,ast.Attribute)and call.func.attr=='source_proof_for_api':call.func.attr='source_proof';call.args.pop(0)
for n in ast.walk(b):
 if isinstance(n,ast.Assign)and isinstance(n.targets[0],ast.Tuple)and [x.id for x in n.targets[0].elts]==['proof','api_checker']:
  n.targets=[ast.Name(id='proof',ctx=ast.Store())];n.value.func.attr='prove_api'
 if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='validate_reader_view'and isinstance(n.args[-1],ast.Name)and n.args[-1].id=='api_checker':n.args[-1]=ast.Attribute(value=ast.Name(id='dispatch',ctx=ast.Load()),attr='api_function',ctx=ast.Load())
assert ast.dump(a,include_attributes=False)==ast.dump(b,include_attributes=False);checks.append('issuer_body_AST_exact_after_two_callback_wires_and_unified_complete_proof')
assert all(hashlib.sha256((RUN/name).read_bytes()).hexdigest()==oldbuild['files'][name]['sha256'] for name in build['files'] if name not in build['changed']);assert len(build['changed'])==3 and build['unchanged_sources']==98;checks.append('actual101_whole_closure_3changed98reused')
report={'schema':'candidate_A_actual_original_RUN101_Source_closure_checks_r2','passed':len(checks),'checks':checks,'Root_execution':False,'API_business_initialization':False,'Native_boundary':'API namespace is explicit local fixture assembled from actual277265B CodeTypes; all loaded.module/selector/default/hash checks are original actual functions','backend':'UNKNOWN','fees':'UNKNOWN'};print(json.dumps({'passed':len(checks),'profile':build['profile'],'RUN':build['source_directory'],'scope':report['Native_boundary']}));_temp.cleanup()
