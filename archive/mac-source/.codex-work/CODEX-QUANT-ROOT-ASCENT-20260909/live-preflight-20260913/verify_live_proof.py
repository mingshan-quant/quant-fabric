"""Deterministic binding verification; no original economic result is computed."""
from datetime import datetime
import hashlib,json
from context import B,REMOTE,run,save,stage_files

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

source=next((B/'runtime-proof').glob('canonical-*.json'));d=json.loads(source.read_bytes())
task=json.loads((B/'runtime-proof/task.json').read_bytes());rows=d['records']
claims=[r for r in rows if r['ledger'].endswith('/tasks.jsonl') and r['record'].get('status')=='claimed']
results=[r for r in rows if r['ledger'].endswith('/results.jsonl')]
assert len(claims)==len(results)==len(d['artifacts'])==1
claim=claims[0]['record'];result=results[0]['record'];artifact=d['artifacts'][0];e=artifact['evidence']
assert hashlib.sha256(artifact['raw_utf8'].encode()).hexdigest()==artifact['sha256']
assert result['status']=='success' and e['status_ok'] is True
assert e['task_type']==task['task_type']=='research_paired_calibration'
assert e['preflight_binding']['params_sha256']==digest(task['params'])
assert e['preflight_binding']['original']==task['params']['paired_live_preflight']
assert e['preflight_binding']['current_claim']=={k:claim[k] for k in ('task_id','claim_id','worker_generation')}
assert e['quality']['pins']==task['params']['paired_input']['pins']
assert e['quality']['events']==73 and e['quality']['no_economic_results_computed'] is True
assert e['loaded_engine_source_sha256']==task['params']['paired_execution_contract']['engine_sha256']
for field in ('engine_started','economic_execution_performed','allocation_created','reservation_created','settlement_performed','original_execution_custody_modified','formal_acceptance'):
    assert e[field] is False,field
assert all(e['metering'][k]==0 for k in ('execution_attempts','model_calls','external_paid_calls','market_source_requests'))
att=result['producer_attestation'];assert att['attestation_status']=='VERIFIED' and att['runtime_identity_match'] is True and not att['conflicts']
assert att['artifact_binding']['hub_computed'] is True and att['authenticated_scope']=='node_bound'
assert e['diagnostic']['task']['require_worker_version']['value']=='V1.1.23.117'
assert e['diagnostic']['phase']=='quality_complete'
admitted=next(r['record']['timestamp'] for r in rows if r['record'].get('status')=='pending')
parse=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
out={'scope':'BUILDER_VERIFIED_LIVE_ENGINEERING_PREFLIGHT_NOT_ECONOMIC_ACCEPTANCE','fact_cutoff':d['at'],
 'task_id':task['task_id'],'original_task_id':task['params']['paired_live_preflight']['original_task_id'],
 'canonical_commits':[3365,3367,3368,3369],'claim_id':claim['claim_id'],'worker_generation':claim['worker_generation'],
 'result_id':result['result_id'],'evidence':{k:artifact[k] for k in ('path','sha256','bytes')},
 'real_authenticated117_same_handler':True,'frozen73_quality_complete':True,
 'economic_result_increment':0,'economic_execution_attempts':0,'models_called':0,
 'original_custody':e['original_custody_snapshot'],'original_custody_absence_proves_never_executed':False,
 'allocation_renewed_or_spent_by_this_probe':False,'formal_acceptance':False,
 'admission_to_claim_seconds':(parse(claim['timestamp'])-parse(admitted)).total_seconds(),
 'claim_to_result_seconds':(parse(result['timestamp'])-parse(claim['timestamp'])).total_seconds(),
 'admission_to_result_seconds':(parse(result['timestamp'])-parse(admitted)).total_seconds()}
p=save('runtime-proof/verified-live-chain.json',out)
raw=B/'runtime-proof/worker-original-evidence.json';raw.write_bytes(artifact['raw_utf8'].encode())
stage_files([p,raw,B/'verify_live_proof.py']);print(json.dumps(out))
