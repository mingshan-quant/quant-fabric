from probe import capture

CODE=r'''
from pathlib import Path
import collections,datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'programs':[]}
def read(p,body=True):
 raw=p.read_bytes();record={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 if body: record['value']=json.loads(raw)
 out['files'][str(p)]=record;return record.get('value')
for name in ['profit_evidence_orchestration_state.json','strategy_hypothesis_supply_state.json','research_opportunity_compiler_state.json','research_trial_ledger_state.json','research_lifecycle_truth_state.json']:
 p=R/'14_ledgers'/name
 raw=p.read_bytes();v=json.loads(raw)
 if name=='profit_evidence_orchestration_state.json':
  out['orchestration_shape']={k:{'type':type(x).__name__,'len':len(x) if isinstance(x,(list,dict)) else None,'value':x if not isinstance(x,(list,dict)) else None} for k,x in v.items()}
  rows=v.get('lineages',[])
  if isinstance(rows,dict):rows=[dict(x,lineage_key=k) for k,x in rows.items()]
  out['lineage_keys']=list(rows[0]) if rows else []
  allowed={'lineage_key','lineage_id','research_id','candidate_id','status','state','terminal','reason','terminal_reason','blocker','blocking_evidence','blockers','next_action','next_consumer','task_id','task_ids','evidence_id','evidence_refs','updated_at','last_transition_at','created_at','source','contract_path','semantic_sha256','terminal_class','readiness','resume_status','source_task_id'}
  out['lineages']=[{k:x for k,x in row.items() if k in allowed} for row in rows]
  out['files'][str(p)]={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 else:
  # Public development supply projections, not raw protected validation results.
  out['files'][str(p)]={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'value':v}
registry=read(R/'09_configs/research_programs_v1.json')
out['config_candidates']=[{'path':str(p),'bytes':p.stat().st_size} for p in (R/'09_configs').iterdir() if p.is_file() and any(t in p.name.lower() for t in ('research','budget','allocation','grant','discovery','authority','hypothesis','value','source','mechanism'))]
for p in sorted((R/'11_packages/research_programs').glob('*/program.json')):
 raw=p.read_bytes();prog=json.loads(raw)
 out['programs'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':prog})
out['service_dirs']=[p.name for p in (R/'06_services').iterdir() if p.is_dir() and p.name!='hermes']
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['canonical_head']=c.execute('SELECT MAX(commit_seq) FROM outbox').fetchone()[0]
out['tasks']=[]
paramfields=('research_program_id','research_program_trial_id','research_semantic_sha256','candidate_id','candidate_stage','sample_class','evidence_authority_class','experiment_kind','experiment_type','generated_by','hypothesis_id','recipe_id','pair','timeframe','timerange','fee','slippage_assumption','timeout_seconds','model','provider','max_tokens','model_calls','economic_execution_forbidden','automatic_retry','research_only','paired_recovery_program_id')
for raw,seq in c.execute('SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 task=json.loads(raw);params=task.get('params') or {}
 row={k:task.get(k) for k in ('task_id','task_type','status','timestamp','created_at','claimed_at','completed_at','claim_id','worker_generation','target_node','source_metric','require_worker_version','required_capabilities','expires_at','lease_expires_at')}
 row.update(commit_seq=seq,params={k:params.get(k) for k in paramfields if k in params},params_keys=list(params),protected_scope=bool(params.get('oos_timerange') or params.get('forward_timerange') or params.get('candidate_stage') in ('oos','forward','independent_oos')))
 if params.get('paired_execution_contract'):row['paired_execution_contract']=params['paired_execution_contract']
 if params.get('require_cashflow_worker_identity'):row['runtime_identity']=params['require_cashflow_worker_identity']
 out['tasks'].append(row)
out['results']=[]
for raw,seq in c.execute('SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/results.jsonl'),)):
 row=json.loads(raw);out['results'].append({'commit_seq':seq,**{k:row.get(k) for k in ('task_id','result_id','task_type','status','timestamp','completed_at','duration_seconds','execution_time','node_id','worker_version')},'keys':list(row),'details_keys':list(row.get('details',{})) if isinstance(row.get('details'),dict) else None})
out['evidence_index']=[]
for raw,seq in c.execute('SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/evidence_index.jsonl'),)):
 row=json.loads(raw);out['evidence_index'].append({'commit_seq':seq,**{k:row.get(k) for k in ('task_id','evidence_id','evidence_type','stored_as','content_sha256','timestamp','received_at','status','source_node')}})
c.close()
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':capture('funnel',CODE)
