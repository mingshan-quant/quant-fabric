"""Verify existing Main capture only. No candidate import, tests or remote actions."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

H=Path(__file__).resolve().parent
RUN=H.parent.parent
N=RUN/'worker161-repo-delivery/dryrun008-recovery-r2'
C=RUN/'worker161-candidate'
sha=lambda b:hashlib.sha256(b).hexdigest()
sources=[]
def read(p):
    raw=p.read_bytes();sources.append({'path':str(p),'bytes':len(raw),'sha256':sha(raw)})
    return raw
capture_raw=read(N/'NATIVE008-R2-6681-6685.json')
assert sha(capture_raw)=='a8662da9f563ad08092a78da7f6d6e263c6d619cf942599e5b1f587fd9670ce2'
d=json.loads(capture_raw)
review_raw=read(H.parent/'dryrun-r2/recovery-review.json')
assert sha(review_raw)=='b56d093584f941e9a84fbccc712ccb34039866aade3b1e4b9eff2d9bacbb2610'
review=json.loads(review_raw)
fixed=json.loads(read(N/'FIXED_INPUTS.json'))
assert sha((N/'FIXED_INPUTS.json').read_bytes())==review['fixed_inputs_sha256']
for name,digest in fixed['first_attempt'].items():assert sha(read(C/name))==digest
old=json.loads((C/'dryrun-008.result.json').read_bytes())
assert old['state']=='OUTCOME_UNKNOWN_RECONCILE_CANONICAL_NO_REDISPATCH' and not old['qualified']
receipts={}
for mode in ('dryrun','ingest'):
    raw_i=read(N/(mode+'-008-r2.intent.json'));i=json.loads(raw_i)
    raw_r=read(N/(mode+'-008-r2.result.json'));r=json.loads(raw_r)
    assert r['intent_sha256']==sha(raw_i)
    assert i['bindings']==r['bindings']==d['bindings']
    assert r['state']=='RETURNED_CONFIRMED' and r['complete'] is True and r['qualified'] is True and r['returncode']==0
    for stream in ('stdout','stderr'):
        raw=read(N/(mode+'-008-r2.'+stream))
        assert sha(raw)==r[stream+'_sha256']
        if stream=='stdout':assert json.loads(raw)['manifest']==r['manifest']
    assert r['manifest']['errors']==r['manifest']['skipped']==r['manifest']['post_write_confirmation_errors']==[]
    assert r['manifest']['dry_run'] is (mode=='dryrun')
    assert len(r['manifest']['ingested'])==1 and r['manifest']['ingested'][0]['task_id']==d['task_id']
    assert i['pool_snapshot']['gate']['dispatch_eligible'] is True and i['pool_snapshot']['gate']['blockers']==[]
    assert i['worker']['generation']==review['generation']
    receipts[mode]=(i,r,sha(raw_i),sha(raw_r))
di,dr,dih,drh=receipts['dryrun'];ii,ir,iih,irh=receipts['ingest']
assert dr['canonical_commit'] is None and dr['manifest']['canonical_transaction'] is None
assert ii['r2_dryrun']=={'result_sha256':drh,'intent_sha256':dih}
assert ir['canonical_commit']==6681 and d['intent_sha256']==iih
for k in ('commit_seq','command_id','commit_sha256'):
    assert d['actual_ingest_commit'][k]==ir['manifest']['canonical_transaction'][k]
assert ii['pre_call_canonical_ceiling']==6680 and d['maximum_commit']==6685
assert d['bindings']['recovery_review_sha256']==sha(review_raw)
for name,key in [('recovery008_r2.py','recovery_runner_sha256'),('collect008_recovery_r2.py','recovery_collector_sha256')]:assert sha(read(N/name))==d['bindings'][key]
for row in d['rows']:
    assert json.loads(row['payload_json'])==row['payload']
    assert sha(row['payload_json'].encode())==row['projection_sha256']
    assert row['payload']['task_id']==d['task_id']
tasks=[r for r in d['rows'] if r['ledger_path'].endswith('/tasks.jsonl')]
assert [(r['commit_seq'],r['payload']['status']) for r in tasks]==[(6681,'pending'),(6683,'claimed'),(6683,'running'),(6685,'failed')]
claims={r['payload']['claim_id'] for r in tasks if r['payload'].get('claim_id')}
assert claims=={'6d28e1b23a8b4339a77a9d64f9248fae'}
claim=next(iter(claims))
results=[r for r in d['rows'] if r['ledger_path'].endswith('/results.jsonl')]
assert len(results)==1 and results[0]['commit_seq']==6685
result=results[0]['payload'];assert result['status']=='failed'
assert tasks[-1]['payload']['result_id']==result['result_id'] and tasks[-1]['payload']['result_fence_status']=='lease_fence_match'
eindex=next(r['payload'] for r in d['rows'] if r['ledger_path'].endswith('/evidence_index.jsonl'))
assert len(d['small_evidence_reports'])==1
entry=d['small_evidence_reports'][0]
raw_report=entry['raw_utf8'].encode('utf-8')
assert len(raw_report)==entry['bytes']==eindex['size_bytes']==11947
assert sha(raw_report)==entry['declared_sha256']==eindex['content_sha256']=='5b55ea4e25571d29fc0c6661b2f9044061a8b874f548ddbf493eb9b335f2c3ca'
p=json.loads(raw_report);assert p==entry['payload']
assert p['claim_id_sha256']==sha(claim.encode()) and p['generation_sha256']==sha(review['generation'].encode())
manifest=json.loads(read(C/'local-worker-client_windows_v1.1.23.161_manifest.json'))
manifest_identity=sha(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
assert p['package_manifest_identity']==manifest_identity
for record in (eindex,result):
    a=record['producer_attestation']
    assert a['attestation_status']=='VERIFIED' and a['runtime_identity_match'] is True and a['conflicts']==[]
    assert a['lineage']['claim_id']==claim and a['lineage']['task_id']==d['task_id']
    rid=a['runtime_identity']
    assert rid['package_hash']==d['bindings']['package_sha256'] and rid['runtime_source_hash']==d['bindings']['source_sha256']
    assert rid['runtime_instance_id']==review['generation'] and rid['manifest_identity_hash']==manifest_identity
    assert rid['startup_owner']=='task_scheduler_worker_host' and rid['worker_version']=='1.1.23.161'
assert p['status_ok'] is False and p['phase']=='PREFLIGHT_HELD' and p['first_cause']=='system_executable_untrusted_write_acl'
assert p['failure_stage']=='FIXED_EXECUTABLE_NATIVE_CUSTODY'
assert p['system_executable_custody']==result['details']['system_executable_custody']
custody=p['system_executable_custody'];acl=custody['acl_failure'];ace=acl['first_rejected_ace']
assert acl==custody['acl_observation']
assert acl['object_path']==r'C:\WINDOWS\system32\CatRoot' and acl['object_role']=='CATALOG_ANCESTOR' and acl['stage']=='CATALOG_FIRST_READ'
assert acl['state']=='POLICY_REJECTED' and acl['native_phase']=='POLICY' and acl['policy_checked'] is True
assert acl['owner_sid']=='S-1-5-18' and acl['owner_trusted'] is True
assert (ace['index'],ace['kind'],ace['flags'],ace['mask_u32'],ace['matched_write_bits_u32'])==(0,0,0,2032127,852310)
assert ace['sid']=='S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459' and ace['sid_truncated'] is False
assert acl['get_security_info_return_u32']==0 and acl['get_ace_returned_nonzero'] is True and acl['sid_conversion']['returned_nonzero'] is True
source=read(C/'runtime/worker/qf_system_executable_custody.py')
assert sha(source)=='916d8245541c3f430faa6138c15a449dbb308153da370caeb82effc159c8b1ef'
tree=ast.parse(source)
assign={n.targets[0].id:n.value for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
trusted=ast.literal_eval(assign['TRUSTED'].args[0])
def bit_value(n):
    if isinstance(n,ast.Constant):return n.value
    assert isinstance(n,ast.BinOp) and isinstance(n.op,ast.BitOr)
    return bit_value(n.left)|bit_value(n.right)
assert acl['owner_sid'] in trusted and ace['sid'] not in trusted
assert ace['mask_u32']&bit_value(assign['WRITE'])==ace['matched_write_bits_u32']
assert custody['acl_diagnostic_errors']==[] and custody['handles_closed'] is True and custody['cleanup_errors']==[]
cat=custody['signature_diagnostic']['catalog']
assert cat['admin_released'] is True and cat['catalog_context_released'] is True and cat['cleanup_errors']==[]
assert all(cat[k] is None for k in ['catalog_identity','catalog_acl_sha256','catalog_raw_sha256','catalog_raw_size_bytes','catalog_file_trust','catalog_member_trust','member_hash_after'])
assert p['query_run']['pid'] is None and p['query_run']['validation']['query_process_started'] is False
assert p['private_channel_qualified'] is False and p['windows_tailscale_login_qualified'] is False
assert d['worker_observation']['timestamp'] < tasks[1]['payload']['claimed_at']
assert not any('release' in r['payload'].get('event','') for r in d['rows'])
with (H/'native-report.raw.json').open('xb') as f:f.write(raw_report)
summary={'verdict':'ACTUAL008_ACL_DIAGNOSTIC_LOCATED_POLICY_HELD_NO_NATIVE_QUALIFICATION',
 'capture_sha256':sha(capture_raw),'capture_bytes':len(capture_raw),'report_sha256':sha(raw_report),'report_bytes':len(raw_report),
 'reviewer_thread_id':'01a11dce-bbc0-7511-be32-efffc4bef0aa','checked_utc':datetime.now(timezone.utc).isoformat(),
 'scope':'Existing Main capture6681..6685 and its locally preserved invocation artifacts only',
 'ingests_in_capture':1,'claim_transactions_in_capture':1,'failed_result_rows_in_capture':1,'claim_id':claim,'result_id':result['result_id'],
 'timeline':[{'commit':r['commit_seq'],'ordinal':r['ordinal'],'ledger':Path(r['ledger_path']).name,'status':r['payload'].get('status'),'timestamp':r['payload'].get('timestamp')} for r in d['rows']],
 'r2_original_failure_preserved':True,'r2_dryrun_and_ingest_confirmed':True,'generation':review['generation'],'source_sha256':p['source_sha256'],'package_sha256':d['bindings']['package_sha256'],'manifest_identity':manifest_identity,
 'acl_failure':acl,'acl_observation_count':custody['acl_observation_count'],'diagnostic_errors':custody['acl_diagnostic_errors'],
 'write_mask_matched_against_fixed_source':True,'ace_sid_in_fixed_trusted_set':False,'unknown_sid_meaning':'NOT_RESOLVED_OR_INFERRED','trust_expansion_authorized':False,
 'query_process_started_reported':False,'cleanup_reported':{'handles_closed':custody['handles_closed'],'admin_released':cat['admin_released'],'catalog_context_released':cat['catalog_context_released'],'errors':[]},
 'terminal_release':'NOT_PRESENT_THROUGH6685; awaiting separate Main capture','worker_observation_precedes_claim':True,
 'native_qualification':False,'new_tasks_by_reviewer':0,'tests_rerun':0,'production_changes':False,'provider_calls':0,
 'unproved':['Native catalog file/member trust and final held recheck','PowerShell query completion/content validation','Private channel/login qualification','Actual terminal release after6685','OS-global process/handle absence','Unknown service SID identity or safety'],
 'source_receipts':sources}
raw=(json.dumps(summary,indent=2)+'\n').encode()
with (H/'ACTUAL008_RESULTS.json').open('xb') as f:f.write(raw)
print(json.dumps({'verification':'PASS','verdict':summary['verdict'],'results_sha256':sha(raw),'claim_id':claim,'terminal_release':summary['terminal_release']}))
