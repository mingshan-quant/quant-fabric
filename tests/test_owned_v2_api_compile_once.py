"""Actual pinned Source/API CodeTypes; SDK boundary is an explicit fixture."""
from pathlib import Path
import ast,builtins,copy,datetime,hashlib,importlib.util,json,logging,os,sys,tempfile,types
ROOT=Path(__file__).resolve().parents[1]
REBUILD=ROOT/'tools/source_build/owned_v2/rebuild_A3_RUN101.py'
_spec=importlib.util.spec_from_file_location('offline_A3_rebuild',REBUILD)
_rebuild=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_rebuild)
_temp=tempfile.TemporaryDirectory(prefix='qf-A3-api-')
_prepared=Path(_temp.name).resolve()/'prepared'
_build=_rebuild.rebuild(ROOT,_prepared)
RUN=_prepared/_build['source_directory']
sys.path.insert(0,str(RUN))
OLD=ROOT/'tests/source_fixtures/owned_v2/dispatch.before-A3.original.py'
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
candidate=load('local_candidate_A_dispatch',RUN/'qf_current_eligible_p_r8.py')
original=load('local_original_dispatch',OLD)
from qf_typed_engine_r1.source import nested
API=ROOT/'runtime/api/main.py'
raw=API.read_bytes();assert len(raw)==277265 and hashlib.sha256(raw).hexdigest()==candidate.API_SHA
checks=[]
def passed(name):checks.append(name)
def refusal(action,name):
 try:action()
 except (ValueError,OSError,KeyError,TypeError):passed(name)
 else:raise AssertionError(name)
def make_api(path):
 api=types.ModuleType('actual_API_CodeType_fixture');api.__file__=str(path);api.__builtins__=vars(builtins)
 code=compile(raw,str(path),'exec',dont_inherit=True);nodes={n.name:n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
 names=set(candidate.selector.HELPERS)|{'claim_task_atomically','renew_worker_task_lease','canonical_d_task_inventory','parse_iso'}
 for name in names:
  n=nodes[name];defaults=tuple(ast.literal_eval(x)for x in n.args.defaults)or None
  fn=types.FunctionType(nested(code,name),vars(api),name,defaults);setattr(api,name,fn)
 api.PROJECT_ROOT=Path('/opt/quant-fabric');api.READ_LEGACY_TASKS=False;api.Path=Path;api.json=json;api.hashlib=hashlib;api.datetime=datetime.datetime
 api.TASKS_LEDGER=api.PROJECT_ROOT/'14_ledgers/tasks.jsonl';api.LEGACY_TASKS_LEDGER=api.PROJECT_ROOT/'02_tasks/tasks.jsonl';api._QUARANTINE_DIGEST_CACHE={};api.api_logger=logging.getLogger('fixture-api-no-execution')
 return api
api=make_api(API)
# Count actual original physical/fullhash reader executions and parser calls.
counts={'physical_fullhash':0,'ast_parse':0,'compile':0}
def profile(frame,event,arg):
 if event=='call'and frame.f_code is candidate.read_API_source.__code__:counts['physical_fullhash']+=1
 if event=='call'and frame.f_code is ast.parse.__code__:counts['ast_parse']+=1
 if event=='c_call'and arg is builtins.compile:counts['compile']+=1
sys.setprofile(profile)
try:
 checker=candidate.api_function_factory(api,raw)
 for _ in range(25):assert checker(api,raw,'parse_iso')is api.parse_iso
finally:sys.setprofile(None)
assert counts=={'physical_fullhash':26,'ast_parse':26,'compile':27},counts
passed('actual277265B_API_factory_once_and_25_fresh_physical_fullhash_dynamic_checks')
# Original API function CodeTypes are taken from whole actual source, but no API
# initializer/route/business body executes. Only qualification logic runs.
for name in tuple(candidate.selector.HELPERS)+('claim_task_atomically','renew_worker_task_lease','canonical_d_task_inventory'):
 assert checker(api,raw,name)is original.api_function(api,raw,name)
passed('original_and_candidate_actual_CodeType_default_acceptance_agree')
assert candidate.source_proof(raw)==original.source_proof(raw);passed('actual_dispatch_source_predicate_proof_unchanged')
# Actual unchanged selector reads helper bodies/globals; its own loaded.module
# guard operates on original fixed local RUN Sources, not candidate production.
candidate.selector.qualify(api,raw,checker);passed('actual_unchanged_selector_callback_contract_and_global_binding_positive')
saved=api.json;api.json=object();refusal(lambda:candidate.selector.qualify(api,raw,checker),'actual_selector_foreign_JSON_global_rejected');api.json=saved
saved=api.read_jsonl.__defaults__;api.read_jsonl.__defaults__=(499,);refusal(lambda:checker(api,raw,'read_jsonl'),'changed_default_rejected_after_factory');api.read_jsonl.__defaults__=saved
saved=api.parse_iso;api.parse_iso=lambda value:value;refusal(lambda:checker(api,raw,'parse_iso'),'changed_code_rejected_after_factory');api.parse_iso=saved
api.parse_iso.__wrapped__=lambda v:v;refusal(lambda:checker(api,raw,'parse_iso'),'undeclared_wrapper_rejected_after_factory');del api.parse_iso.__wrapped__
api.parse_iso=types.FunctionType(saved.__code__,dict(vars(api)),'parse_iso');refusal(lambda:checker(api,raw,'parse_iso'),'foreign_function_globals_rejected_after_factory');api.parse_iso=saved
other=make_api(API);refusal(lambda:checker(other,raw,'parse_iso'),'different_module_same_path_rejected')
refusal(lambda:checker(api,raw+b'\n','parse_iso'),'different_source_argument_rejected')
refusal(lambda:checker(api,bytearray(raw),'parse_iso'),'bytearray_source_argument_rejected')
savedpath=api.__file__;api.__file__=str(API.parent/'other.py');refusal(lambda:checker(api,raw,'parse_iso'),'changed_API_path_rejected');api.__file__=savedpath
refusal(lambda:checker(api,raw,False),'nonstring_name_rejected')
with tempfile.TemporaryDirectory()as td:
 path=Path(td).resolve()/'main.py';path.write_bytes(raw);local=make_api(path);localchecker=candidate.api_function_factory(local,raw)
 path.write_bytes(raw.replace(b'from ',b'FROM ',1));refusal(lambda:localchecker(local,raw,'parse_iso'),'same_size_changed_physical_bytes_rejected');path.write_bytes(raw)
 alias=Path(td).resolve()/'alias.py';alias.symlink_to(path);other=make_api(alias);refusal(lambda:candidate.api_function_factory(other,raw),'symlink_API_rejected');alias.unlink();os.link(path,alias);refusal(lambda:localchecker(local,raw,'parse_iso'),'new_hardlink_API_rejected')
# New independent invocation must not reuse a previous checker/cache.
newchecker=candidate.api_function_factory(api,raw);assert newchecker is not checker;passed('new_invocation_owns_new_facts_no_crosscall_cache')
# Auth dependency recursion uses the same callback. SDK/Header construction here
# is explicitly a fixture; original special Header body is compared unchanged.
class Depends:
 def __init__(self,dependency):self.dependency=dependency;self.use_cache=True
oldparams=sys.modules.get('fastapi.params');sys.modules['fastapi.params']=types.SimpleNamespace(Depends=Depends)
code=compile(raw,api.__file__,'exec',dont_inherit=True);n=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name=='auth_required');api.verify_token=types.FunctionType(nested(code,'verify_token'),vars(api),'verify_token');dep=Depends(api.verify_token);api.auth_required=types.FunctionType(nested(code,'auth_required'),vars(api),'auth_required',(dep,))
header=candidate._original_verify_token_Header_None;visited=[]
def header_fixture(a,value,declaration,compiled):
 assert a is api and value is api.verify_token and declaration.name=='verify_token';visited.append(declaration.name);return value
candidate._original_verify_token_Header_None=header_fixture
try:
 assert checker(api,raw,'auth_required')is api.auth_required and visited==['verify_token'];passed('Depends_recursion_same_checker_SDK_Header_boundary_explicit_fixture')
 dep.dependency=object();refusal(lambda:checker(api,raw,'auth_required'),'Depends_target_changed_rejected');dep.dependency=api.verify_token;dep.use_cache=False;refusal(lambda:checker(api,raw,'auth_required'),'Depends_cache_flag_changed_rejected')
finally:
 candidate._original_verify_token_Header_None=header
 if oldparams is None:del sys.modules['fastapi.params']
 else:sys.modules['fastapi.params']=oldparams
# Prove exact original dynamic checker AST is retained except its input fact
# lookup and recursive callback call; no default/CodeType/global gate removed.
def node(raw,name):return next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name==name)
a=node(OLD.read_bytes(),'api_function');b=node((RUN/'qf_current_eligible_p_r8.py').read_bytes(),'_api_function_from_facts')
a.name=b.name;a.args=copy.deepcopy(b.args);a.body=a.body[3:]
for n in ast.walk(a):
 if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='api_function':n.func.id='checker'
assert ast.dump(a,include_attributes=False)==ast.dump(b,include_attributes=False);passed('original_dynamic_checker_all_gates_AST_exact_after_only_fact_lookup_and_recursion')
# R1 shared-AST counterexample no longer has mutable expected declarations.
closed=dict(zip(checker.__code__.co_freevars,(c.cell_contents for c in checker.__closure__)))
assert not any(isinstance(v,(ast.AST,dict,list))for k,v in closed.items()if k!='api')
entries=closed['entries'];assert type(entries)is tuple and all(type(x)is tuple and all(type(y)in(str,int,bytes)for y in x)for x in entries)
passed('R1_shared_AST_counterexample_surface_absent_immutable_tuple_only')
api.read_jsonl.__defaults__=(499,);refusal(lambda:checker(api,raw,'read_jsonl'),'R1_changed_defaults_still_refused_without_mutable_expected_AST');api.read_jsonl.__defaults__=(500,)
# Every exact API declaration retains full-source locations and decorators;
# fragments are slices of the same full pinned bytes, including UTF8/CRLF bytes.
full={n.name:n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
for name,first,start,stop,fragment in entries:
 assert fragment==raw[start:stop]
 n=next(n for n in ast.parse(fragment).body if isinstance(n,ast.FunctionDef)and n.name==name);ast.increment_lineno(n,first-1)
 assert ast.dump(n,include_attributes=True)==ast.dump(full[name],include_attributes=True)
passed('all_actual_API_complete_function_fragments_full_AST_locations_and_decorators_exact')
report={'schema':'candidate_A_original_API_compile_once_Source_checks_r2','passed':len(checks),'checks':checks,'counts_for_factory_plus25':counts,'Root_execution':False,'actual277265_API_sha256':hashlib.sha256(raw).hexdigest(),'API_initialization_or_business_body_executed':False,'fixtures':'Module namespace/SDK Header branch are explicit fixtures; CodeTypes/source/functions/selector checks and local physical/hash IO are actual. No Native authority or loaded Root proof.','configured_model':'gpt-6.1-sol/ultra inherited','backend':'UNKNOWN','fees':'UNKNOWN'}
print(json.dumps({'passed':len(checks),'counts':counts,'scope':report['fixtures']}));_temp.cleanup()
