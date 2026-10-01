from probe import capture

CODE=r'''
from pathlib import Path
import ast,collections,datetime,hashlib,json,sqlite3
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'governance':[]}
def record(p,text=False):
 raw=p.read_bytes();assert len(raw)<1500000
 rec={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
 rec['text' if text else 'value']=raw.decode() if text else json.loads(raw)
 out['files'][str(p)]=rec;return rec
record(R/'14_ledgers/profit_evidence_orchestration_state.json')
for p in (R/'10_scripts').iterdir():
 if p.name in ('blind_hypothesis_admission.py','strategy_hypothesis_supply.py','profit_evidence_orchestrator.py','profit_evidence_orchestration.py','observer_candidate_bridge.py'):
  record(p,True)
for p in sorted((R/'11_packages/research_programs').glob('*/program.json')):
 prog=json.loads(p.read_bytes())
 for kind,ref in (prog.get('paired_governance') or {}).items():
  if not isinstance(ref,dict) or 'path' not in ref:continue
  path=R/ref['path'];path.resolve().relative_to(R)
  # Do not open grant or signing material: the audited registry carries these pins.
  out['governance'].append({'program_id':prog['program_id'],'kind':kind,'expected_sha256':ref['sha256'],'path':str(path),'bytes':path.stat().st_size,'body_read':False})
 if prog.get('owner_allocation'):
  ref=prog['owner_allocation'];path=R/ref['source'];path.resolve().relative_to(R)
  out['governance'].append({'program_id':prog['program_id'],'kind':'owner_source','expected_sha256':ref['sha256'],'path':str(path),'bytes':path.stat().st_size,'body_read':False})
for p in [R/'04_reports/paired_w118_consumption_receipt.json']:
 if p.is_file():
  assert p.stat().st_size<16000000
  raw=p.read_bytes();v=json.loads(raw)
  def compact(v):
   if isinstance(v,dict):return {k:compact(x) for k,x in v.items() if k not in ('report','result','paired_result','events','trades','cashflows','legs')}
   if isinstance(v,list):return [compact(x) for x in v[:30]]
   return v
  out['files'][str(p)]={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':compact(v),'economic_report_body_omitted':True}
api=R/'06_services/cloud-hub-api/app/main.py'
if not api.is_file():api=R/'06_services/cloud-hub-api/main.py'
raw=api.read_bytes();tree=ast.parse(raw.decode());lines=raw.decode().splitlines()
out['api']={'path':str(api),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'routes':[], 'matching_definitions':[]}
for n in tree.body:
 if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
  routes=[ast.unparse(d) for d in n.decorator_list if isinstance(d,ast.Call)]
  if routes:out['api']['routes'].append({'line':n.lineno,'name':n.name,'decorators':routes})
  if any(t in n.name for t in ('budget','allocation','program','grant','plan')):
   out['api']['matching_definitions'].append({'name':n.name,'start':n.lineno,'end':n.end_lineno,'source':'\n'.join(lines[n.lineno-1:n.end_lineno])})
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
tasks={}
for (raw,) in c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 t=json.loads(raw);tasks[t['task_id']]=t
out['selected_results']=[]
meta_keys={'schema','schema_version','status_ok','result_status','engine_started','economic_execution_performed','metering','model','provider','model_id','actual_model','actual_provider','token_usage','usage','latency_seconds','duration_seconds','research_contract_valid','abstain','decision','result_sha256','evidence_id','evidence_file','research_outcome','model_call_attempted','model_call_count','model_call_performed','tool_call_count','research_status','failure_reason','no_trade_guard','profile','profile_name','structured_output','harness_runtime','runtime_identity','dsh','five_dimension_score','deepseek_harness','research_result','freqtrade_version','freqtrade_client_version','evidence_authority_class'}
for raw,seq in c.execute('SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/results.jsonl'),)):
 row=json.loads(raw);task=tasks.get(row.get('task_id'),{});p=task.get('params') or {};typ=task.get('task_type','')
 allowed=typ in ('deepseek_harness_blind_hypothesis','deepseek_harness_real_research') or bool(p.get('research_program_id'))
 protected=p.get('oos_timerange') or p.get('forward_timerange') or p.get('candidate_stage') in ('oos','forward','independent_oos')
 if not allowed or protected:continue
 details=row.get('details') or {}
 item={'commit_seq':seq,'task_id':row['task_id'],'task_type':typ,'status':row.get('status'),'timestamp':row.get('timestamp'),'result_id':row.get('result_id'),'details_hash':row.get('details_hash'),'details_keys':list(details),'details':{k:v for k,v in details.items() if k in meta_keys},'task_scope':{k:p.get(k) for k in ('candidate_stage','evidence_authority_class','research_program_id','research_only','generated_by','max_tokens','max_model_calls','model_calls','timeout_seconds','budget_contract')}}
 # Original development outputs only; never protected OOS / forward payloads.
 if p.get('research_program_id') and p.get('candidate_stage')=='discovery' and p.get('evidence_authority_class')=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS':
  for k in ('paired_result','structured_backtest_result','trade_cashflow_evidence'):
   if k in details:item['details'][k]=details[k]
 out['selected_results'].append(item)
c.close()
out['job_inventory']=[{k:j.get(k) for k in ('id','name','state','enabled','schedule','last_run_at','last_status','next_run_at','script','command','paused','paused_at','paused_reason','no_agent')} for j in json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']]
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':capture('detail',CODE)
