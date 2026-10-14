import ast,hashlib,json,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;B=O.parent;R=B/'typed-current-eligible-p-r8-r3';sys.path.insert(0,str(R/'runtime'))
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_p_r8 as p
import qf_current_eligible_common_r8 as common
import qf_current_reader_binding_r8_r2 as binding
from qf_typed_migration_r2 import loaded
M='89a8a892d41ac4ba82287ac6a549acbd88e30d2c975e8c17ca8a936c8a3a3a3c'
def verify():
 raw=(R/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
 manifest=json.loads(raw);members=manifest['members'] if isinstance(manifest.get('members'),list) else manifest['files']
 for item in members:
  z=(R/item['path']).read_bytes();assert len(z)==item['bytes'] and hashlib.sha256(z).hexdigest()==item['sha256'] and hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==item['git_blob_sha1']
 assert len(members)==130 and sum(x['bytes'] for x in members)==1890123
 return {'manifest_sha256':M,'files':130,'bytes':1890123,'all_size_SHA_gitblob_match':True}
before=verify();cases=[]
def passcase(name):cases.append(dict(name=name,status='PASS'))
raw=(R/'inputs/actual986_selector_helpers.source.py').read_bytes();api=types.ModuleType('review_actual_target_helpers');api.__file__=str(R/'inputs/actual986_selector_helpers.source.py')
api.__dict__.update(Path=Path,json=json,hashlib=hashlib,datetime=datetime,api_logger=types.SimpleNamespace(warning=lambda *a,**k:None),READ_LEGACY_TASKS=True,_QUARANTINE_DIGEST_CACHE={})
exec(compile(raw,api.__file__,'exec',dont_inherit=True),vars(api))
proof=p.source_proof((R/'inputs/claim_task_atomically.source.py').read_bytes()+b'\n'+(R/'inputs/renew_worker_task_lease.source.py').read_bytes())
reader=binding.load();at='2026-10-14T08:00:00Z'
node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',runtime_source_hash='a'*64,timestamp=at)
body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=[])
with tempfile.TemporaryDirectory() as directory:
 api.PROJECT_ROOT=Path(directory);api.TASKS_LEDGER=Path(directory)/'14_ledgers/tasks.jsonl';api.LEGACY_TASKS_LEDGER=Path(directory)/'02_tasks/tasks.jsonl'
 for file in (api.TASKS_LEDGER,api.LEGACY_TASKS_LEDGER):file.parent.mkdir();file.write_bytes(b'')
 selector.qualify(api,raw,p.api_function)
 def project(task):
  api.TASKS_LEDGER.write_text(json.dumps(task)+'\n');states={};sizes={};dispatch={}
  eof=reader.fold_current_stream(api.TASKS_LEDGER,states,sizes,quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states=dispatch)
  assert eof['complete_eof'] is True
  evidence=dict(accepted_projection_complete_eof=True,original_last_record_selection=True,dispatch_fields_backfilled=False,physical_storage_obligation_coverage=False,historical_charge_released=False,original_dispatch_view=dict(schema='original_last_record_dispatch_view_r8_r2',states=dispatch,retirement_control_task_ids=[],historical_charge_released=False))
  view=selector.validate_reader_view(api,states,evidence,raw,p.api_function)
  result=p.project(states,node,body,proof,at=at,dispatch_view=view)
  return result,common.inventory(result['current_dispatch_cut'])
 for target in (False,0,0.0,[],{},None,'','NODE','OTHER',['NODE'],{'node':'NODE'}):
  task=dict(task_id='ONE',status='pending',task_type='freqtrade_min_backtest',params=dict(target_node=target,D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
  expected=api.task_matches_worker(task,'NODE');result,inv=project(task)
  assert len(result['rows'])==int(expected) and inv['current_potential_task_ids']==(['ONE'] if expected else []) and not inv['current_unproven_task_ids']
  passcase('actual_pending_target_'+type(target).__name__+'_'+str(len(cases))+'_same_original_domain')
 task=dict(task_id='ONE',status='pending',claimed_by='OTHER',task_type='freqtrade_min_backtest',params=dict(D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
 assert api.task_matches_worker(task,'NODE');result,inv=project(task);assert len(result['rows'])==1 and inv['current_potential_task_ids']==['ONE'];passcase('pending_unassigned_foreign_claimed_note_not_omitted')
 task['params']['D_storage_request']['persistent_growth_bound_bytes']=False
 result,inv=project(task);assert result['current_unproven_task_ids']==['ONE'] and inv['current_unproven_task_ids']==['ONE'] and not inv['current_potential_task_ids'];passcase('included_domain_boolean_growth_is_UNKNOWN_not_zero')
 task['params']['D_storage_request'].pop('persistent_growth_bound_bytes')
 result,inv=project(task);assert inv['current_unproven_task_ids']==['ONE'] and result['historical_unknown_storage_task_ids']==['ONE'];passcase('included_domain_missing_numeric_history_retained')
 task['status']=None
 try:project(task)
 except ValueError:passcase('included_domain_null_status_refused_not_terminal')
 else:raise AssertionError('null_status_accepted')
 binding.qualification(reader);selector.qualify(api,raw,p.api_function);loaded.module(p)
 passcase('restored_all_current_source_pins_qualified')
old=B/'typed-current-eligible-p-r8-r2';changed=[]
for path in sorted((R/'runtime').rglob('*.py')):
 rel=path.relative_to(R);prior=old/rel
 assert prior.is_file()
 if path.read_bytes()!=prior.read_bytes():changed.append(str(rel))
assert changed==['runtime/qf_current_eligible_p_r8.py','runtime/qf_typed_migration_r2/loaded.py']
a=ast.parse((old/changed[0]).read_bytes());z=ast.parse((R/changed[0]).read_bytes())
def projection(tree):return {n.name:ast.dump(n,include_attributes=False) for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
pa,pz=projection(a),projection(z);assert [k for k in pa if pa[k]!=pz[k]]==['project']
passcase('only_project_domain_and_loaded_index_runtime_bytes_changed')
index=(R/'TYPED_IMPLEMENTATION_PINS.json').read_bytes();assert hashlib.sha256(index).hexdigest()==loaded.INDEX_SHA=='021950be32d5b1e369d93703f2cd3e33f387f628d890b478d6685d2cbfe94b20'
passcase('implementation_index_exact_pin_forward')
after=verify();assert before==after
value=dict(schema='independent_target_domain_forward_r8_r3',actual_utc=datetime.now(timezone.utc).isoformat(),status='PASS',tests=len(cases),cases=cases,claim_called=False,application_started=False,native=False,production=False,source_changed=False)
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(value,indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(before=before,after=after),indent=2)+'\n')
print(json.dumps(dict(status='PASS',tests=len(cases))))
