"""Select nonsecret facts from the complete, immutable diagnostic capture."""
from datetime import datetime
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
p=B/'WORKER168_DIAGNOSTIC_57256cc071ddbd2a.private.json'
raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
assert digest=='57256cc071ddbd2a15bec7a0e1158be2d4a3b2464ddd1560c8951f9c61b8d732'
x=json.loads(raw);rows=x['rows'];task=x['task_id']
assert task=='qf-worker168-D-readonly-20261010-001'
assert len(rows)==5 and all(r['payload']['task_id']==task for r in rows)
claims={r['payload']['claim_id'] for r in rows if 'claim_id' in r['payload']}
assert len(claims)==1
result=next(r for r in rows if r['ledger_path'].endswith('/results.jsonl'))
rp=result['payload'];details=rp['details'];sample=details['D_allocated_observation']
assert details['claim_id'] in claims and rp['producer_attestation']['runtime_identity_match'] is True
assert details['worker_generation']=='11f7a7f66d294bc2bac50c486f589b2c'
assert rp['status']=='success' and sample['status']=='PARTIAL' and sample['allocated_bytes'] is None
assert len(sample['root_observations'])==8
states=[{'commit_seq':r['commit_seq'],'ledger':Path(r['ledger_path']).name,
         'status':r['payload']['status'],'timestamp':r['payload']['timestamp']} for r in rows]
timing=lambda s:datetime.fromisoformat(s.replace('Z','+00:00'))
body={'schema':'worker168_actual_diagnostic_public_selection_v1','task_id':task,
      'raw_source':{'custodian':'Hub original canonical and Main restricted local capture',
                    'hub_file':str(Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/worker168-d-once')/('COLLECT_'+digest+'.json')),
                    'bytes':len(raw),'sha256':digest,'full_readback_equal':True,
                    'private_claim_and_full_process_list_excluded_from_this_selection':True},
      'states':states,'unique_claim_count':1,'claim_sha256':hashlib.sha256(next(iter(claims)).encode()).hexdigest(),
      'result_id':rp['result_id'],'original_details_hash':rp['details_hash'],
      'actual_runtime':rp['producer_attestation']['runtime_identity'],
      'attestation_status':rp['producer_attestation']['attestation_status'],
      'installed_material_binding':details['installed_material_binding'],
      'sample':{k:v for k,v in sample.items() if k!='records'},
      'sample_record_count':len(sample['records']),
      'business_qualification':{k:details[k] for k in ('first_window_status','engine_started',
          'SDK_or_model_construct','coherence_granted','admission_issued','independent_writer_coverage')},
      'diagnostic_timing_seconds':{
          'pending_to_claim':(timing(states[1]['timestamp'])-timing(states[0]['timestamp'])).total_seconds(),
          'claim_to_result':(timing(states[3]['timestamp'])-timing(states[1]['timestamp'])).total_seconds()},
      'timing_is_not_research_throughput':True,
      'reports_array_empty_reason':'Original result is inline canonical details, not a missing external report.',
      'new_economic_results':0,'new_Provider_calls':0,'Freqtrade_switch':False,
      'interpretation':'Native root/component status is now observable. Seven controlled roots did not open; temp opened. Missing-status is not a proof of project total zero or a valid two-GB growth window. No capacity-shortage claim is supported.'}
out=B/'WORKER168_DIAGNOSTIC_PUBLIC.json'
data=(json.dumps(body,ensure_ascii=False,indent=2)+'\n').encode()
with out.open('xb') as f:f.write(data)
print(json.dumps({'path':str(out),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
    'root_statuses':[r['status'] for r in sample['root_observations']],
    'timing':body['diagnostic_timing_seconds']}))
