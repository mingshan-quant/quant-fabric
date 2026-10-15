"""Offline byte/AST/index composition, original method slices; no app import."""
import ast
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

HERE=Path(__file__).resolve().parents[1];BASE=HERE.parent;sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE/'integration'));import compose_worker_delta as c
base=BASE/'preparation-ft9-common-resource-artifact-r8-r3-source-only'
packet=json.loads((HERE/'inputs/c1090b57/worker193-transport-original-slices.json').read_bytes())
body=next(x['original_utf8'] for x in packet['slices'] if x['symbol']=='LocalWorker._flush_evidence_outbox')
worker=('class LocalWorker:\n'+body+'\n    def original_fixture_sentinel(self):\n        return 7\n').encode()
cases=[]
def check(name,condition):assert condition,name;cases.append({'name':name,'status':'PASS'})
def rejects(name,fn,code):
 try:fn()
 except ValueError as error:
  assert code in str(error),(name,str(error));cases.append({'name':name,'status':'EXPECTED_REJECTION','predicate':str(error)})
 else:raise AssertionError(name)
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory);worker_path=root/'original193-method-slice-fixture.py';worker_path.write_bytes(worker)
 receipt=c.compose(base,base/'TYPED_IMPLEMENTATION_PINS.json',worker_path,root/'delta')
 new_worker=(root/'delta/local_worker_client.py').read_text()
 check('actual193_flush_slice_qualified_before_delta',receipt['base_worker_sha256']==c.sha(worker))
 check('bounded_typed_branch_before_original_unbounded_meta_read',new_worker.index('_ft9_evidence.replay')<new_worker.index('meta = json.loads(meta_path.read_text'))
 check('typed_failure_never_legacy_metadata_rewrite',new_worker.index("continue\n                        if not meta_valid")<new_worker.index('meta["attempts"]'))
 check('other_method_bytes_retained','    def original_fixture_sentinel(self):\n        return 7\n' in new_worker)
 old_index=json.loads((base/'TYPED_IMPLEMENTATION_PINS.json').read_bytes());new_index=json.loads((root/'delta/TYPED_IMPLEMENTATION_PINS.json').read_bytes())
 new={'qf_ft9_received_cost_r1','qf_ft9_evidence_transport_r1'}
 changed={p['path'][:-3].replace('/','.') for p in receipt['function_changes']}
 check('only_two_new_importable_source_names',set(new_index['members'])-set(old_index['members'])==new)
 check('all_other_index_members_exact',all(v==new_index['members'][k] for k,v in old_index['members'].items() if k not in changed))
 checker=(root/'delta/runtime/qf_typed_migration_r2/loaded.py').read_text()
 check('original_checker_fixed_index_hash_rebound',"INDEX_SHA='"+c.sha((root/'delta/TYPED_IMPLEMENTATION_PINS.json').read_bytes())+"'" in checker)
 for row in receipt['function_changes']:
  path=row['path'];old=(base/'runtime'/path).read_bytes();newraw=(root/'delta/runtime'/path).read_bytes()
  # Compare every original top-level definition except exactly one named change.
  declarations=lambda raw:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
  a,b=declarations(old),declarations(newraw)
  check('one_function_only_'+row['function'],{k:v for k,v in a.items() if k!=row['function']}=={k:v for k,v in b.items() if k!=row['function']})
 rejects('reusing_output_refused',lambda:c.compose(base,base/'TYPED_IMPLEMENTATION_PINS.json',worker_path,root/'delta'),'OUTPUT_EXISTS')
 rejects('changed_original_flush_not_whitelisted',lambda:c.flush_delta(worker.replace(b'meta_valid = False',b'meta_valid = True'),next(x['body_sha256'] for x in packet['slices'] if x['symbol']=='LocalWorker._flush_evidence_outbox')),'ACTUAL_FUNCTION_CHANGED')
 # Exact FT8 original operation inventory stays equal. New FT9 adds only bounded
 # names/ACK metadata retirement, still same96MiB reserve/64MiB payload/2GB day.
 original=(base/'runtime/qf_typed_migration_r2/contract.py').read_bytes();forward=(root/'delta/runtime/qf_typed_migration_r2/contract.py').read_bytes()
 env=lambda:{'deepcopy':deepcopy,'need':lambda ok,code:None if ok else (_ for _ in ()).throw(ValueError(code)),
             'SCHEMA':'typed_D_parent_effects_contract_r2','MODE':'original_typed_FT8_FT9_IO_migration_r2','RESERVATION_BYTES':96*1024**2,'PAYLOAD_LIMIT':64*1024**2,'SAFETY_MARGIN_BYTES':32*1024**2,'MAX_FILES':6,'MAX_DIRECTORIES':32,'MAX_METADATA_RECORDS':44,'MAX_RECORD_BYTES':512*1024,'digest':lambda v:c.sha(json.dumps(v,sort_keys=True,separators=(',',':')).encode())}
 def plan(raw):
  tree=ast.parse(raw);nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='parent_plan'];m=ast.Module(body=nodes,type_ignores=[]);ast.fix_missing_locations(m);e=env();exec(compile(m,'own_plan_slice','exec'),e);return e['parent_plan']
 old,newplan=plan(original),plan(forward)
 task={'task_id':'synthetic','params':{'freqtrade_version':'2026.8'}}
 check('FT8_parent_plan_exact_unchanged',old(task,'a'*64,'FT8')==newplan(task,'a'*64,'FT8'))
 task['params']={'freqtrade_version':'2026.9','D_ft_child_export':'typed-FT9-finite-backtesting-memory-r5'}
 p=newplan(task,'a'*64,'FT9');check('FT9_names_bound_16_not_new_money',p['max_created_files']==16 and p['reservation_bytes']==96*1024**2 and p['payload_limit_bytes']==64*1024**2 and p['safety_margin_bytes']==32*1024**2 and p['authority'] is False)
 # Pure current e9 profile with additive original material-role sources.
 spec=importlib.util.spec_from_file_location('_ft9_profile_delta',HERE/'forward_run/build_profile_candidate.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
 profile=json.loads(next((BASE/'inputs/new-subject-a16fd01/current-hub/11_packages/research_supply').glob('*/profile.json')).read_bytes())
 oldbytes={name:(BASE/'review-hub-contract-r1/sources'/name).read_bytes() for name in builder.OLD}
 sources={name:((HERE/'forward_run'/name) if name in builder.OLD else (HERE/'runtime'/name)).read_bytes() for name in builder.NEW}
 out=builder.candidate(profile,oldbytes,sources)
 check('original_RUN_roles_under_32',all(len(v)<=32 for v in out['profiles'].values()) and len(out['profiles']['material'])==30)
 check('new_content_address_and_original_v1_namespace_retained',out['source_directory']!=profile['source_directory'] and all(out['profiles'][role].get('qf_native_execution_contract.py')==items.get('qf_native_execution_contract.py') for role,items in profile['profiles'].items()))
 check('controller_has_required_received_cost_dependency','qf_ft9_received_cost_r1.py' in out['dependencies']['research_program_controller.py'])
 wrong=deepcopy(profile);wrong['profiles']['control']['research_program_controller.py']='0'*64
 rejects('wrong_actual_RUN_base_refused',lambda:builder.candidate(wrong,oldbytes,sources),'ACTUAL_BASE_SOURCE')
 # All original controller definitions except the actual receiver path remain
 # equal to the accepted R4 candidate; old v1 actual source route is untouched.
 defs=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 a=defs(BASE/'current-resource-reception-r9-ft9-subject-r4/forward_run/research_program_controller.py');b=defs(HERE/'forward_run/research_program_controller.py')
 check('controller_one_receiver_function_changed',{k:v for k,v in a.items() if k!='_program_runtime'}=={k:v for k,v in b.items() if k!='_program_runtime'})
print(json.dumps({'schema':'FT9_exact_original_assembly_source_checks_r1','tests':len(cases),'cases':cases,'Worker_input':'actual193 single function slice plus explicit inert sentinel; not a full native composition','original_qualification_not_reissued':True,'production_calls':0},sort_keys=True))
