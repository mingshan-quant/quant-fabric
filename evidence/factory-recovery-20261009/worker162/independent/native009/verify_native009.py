"""Read only supplied native evidence; no collector/native/transport invocation."""
import hashlib,json
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent
CAND=HERE.parents[2]/'worker162-candidate'
sha=lambda b:hashlib.sha256(b).hexdigest()
def read(name):return (CAND/name).read_bytes()
def write(name,obj):
    raw=(json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
    with (HERE/name).open('xb') as f:f.write(raw)
    return sha(raw)
capraw=read('NATIVE009-6696-6703.json')
assert sha(capraw)=='79b9a0a7051912f2a0d1f35654022c66cbc8aaacb7afa7658c4624561d85e370'
d=json.loads(capraw);task=d['task_id'];bindings=d['bindings']
qraw=(HERE.parent/'caller-r2/maintenance-ingestion-162.json').read_bytes();q=json.loads(qraw)
assert sha(qraw)==bindings['review_sha256']=='08508283ac2e3185293d845a1c6c654bd30ac701012fb9b0a131324b8631c3fd'
pkgraw=(HERE.parent/'results.json').read_bytes()
assert sha(pkgraw)==bindings['package_review_sha256']==q['package_review_sha256']
assert bindings['pins']==q['pins']
for field,key in [('package_sha256','worker_package_sha256'),('manifest_sha256','worker_manifest_sha256'),('source_sha256','worker_source_sha256')]:assert bindings[field]==q[key]
for field,name in [('runner_sha256','run_maintenance009.py'),('common_sha256','maintenance009_common.py'),('collector_sha256','collect_maintenance009_r2.py'),('pool_sha256','pool009.py')]:assert bindings[field]==q['caller_sha256'][name]
assert q['approved_input_sha256']=={task+'.json':bindings['input_sha256']}
assert sha(read(task+'.json'))==bindings['input_sha256']
provenance={}
phase={}
for mode in ('dryrun','ingest'):
    for suffix in ('intent.json','result.json','stdout','stderr'):
        n=f'{mode}-009.{suffix}';provenance[n]=sha(read(n))
    i=json.loads(read(f'{mode}-009.intent.json'));r=json.loads(read(f'{mode}-009.result.json'))
    stdout=read(f'{mode}-009.stdout');stderr=read(f'{mode}-009.stderr');wire=json.loads(stdout)
    assert i['bindings']==r['bindings']==bindings and i['task_id']==r['task_id']==task
    assert r['intent_sha256']==provenance[f'{mode}-009.intent.json']
    assert r['stdout_sha256']==sha(stdout) and r['stderr_sha256']==sha(stderr)
    assert r['manifest']==wire['manifest'] and r['qualified'] is True and r['state']=='RETURNED_CONFIRMED' and r['returncode']==0
    assert wire['manifest']['errors']==[] and wire['manifest']['skipped']==[]
    if mode=='dryrun':assert wire['manifest']['canonical_transaction'] is None and wire['manifest']['post_write_confirmations']==[]
    else:assert r['canonical_commit']==6696 and wire['manifest']['canonical_transaction']['commit_seq']==6696
    phase[mode]={'intent_sha256':r['intent_sha256'],'state':r['state'],'generation':i['worker']['generation'],'canonical_commit':r['canonical_commit']}
assert d['intent_sha256']==phase['ingest']['intent_sha256'] and phase['dryrun']['generation']==phase['ingest']['generation']
generation=phase['ingest']['generation']
assert d['requested_read_floor']==6696 and d['maximum_commit']==6703
rows=d['rows']
for r in rows:
    p=json.loads(r['payload_json']);assert p==r['payload'] and p['task_id']==task
    assert sha(r['payload_json'].encode())==r['projection_sha256']
    assert r['commit_seq']==p['_v8_commit_seq']
pending=[r for r in rows if r['payload'].get('status')=='pending']
claimed=[r for r in rows if r['payload'].get('status')=='claimed']
running=[r for r in rows if r['payload'].get('status')=='running']
results=[r for r in rows if r['payload'].get('event')=='task_result']
terminal=[r for r in rows if r['ledger_path'].endswith('/tasks.jsonl') and r['payload'].get('status')=='failed']
assert len(pending)==len(claimed)==len(running)==len(results)==len(terminal)==1
assert pending[0]['commit_seq']==6696 and claimed[0]['commit_seq']==running[0]['commit_seq']==6699
assert results[0]['commit_seq']==terminal[0]['commit_seq']==6701
claim=claimed[0]['payload']['claim_id']
assert {r['payload']['claim_id'] for r in rows if 'claim_id' in r['payload']}=={claim}
assert all(r['payload']['worker_generation']==generation for r in (claimed[0],running[0],terminal[0]))
rp=results[0]['payload'];tp=terminal[0]['payload']
assert rp['status']=='failed' and tp['result_fence_status']=='lease_fence_match' and tp['result_id']==rp['result_id']
att=rp['producer_attestation'];ident=att['runtime_identity']
assert att['runtime_identity_match'] and att['attestation_status']=='VERIFIED'
assert att['lineage']['claim_id']==claim and ident['runtime_instance_id']==generation
assert ident['worker_version']=='1.1.23.162' and ident['package_hash']==bindings['package_sha256'] and ident['runtime_source_hash']==bindings['source_sha256']
reports=d['small_evidence_reports'];assert len(reports)==1
e=reports[0];raw=e['raw_utf8'].encode();report=json.loads(raw)
assert sha(raw)==e['declared_sha256']=='47872a87c20f78e08540887262b8922bfbf83b96911f89c94ab7de80bb90dcbc'
assert len(raw)==e['bytes']==12219 and report==e['payload']
assert all(rp['details'][k]==v for k,v in report.items())
assert report['generation_sha256']==sha(generation.encode()) and report['claim_id_sha256']==sha(claim.encode())
assert report['runtime_instance_id']==generation and report['source_sha256']==bindings['source_sha256'] and report['worker_token_sid']=='S-1-5-18'
manifest=json.loads(read('local-worker-client_windows_v1.1.23.162_manifest.json'))
canonical_manifest=sha(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
assert report['package_manifest_identity']==ident['manifest_identity_hash']==canonical_manifest
assert report['phase']=='PREFLIGHT_HELD' and report['status_ok'] is False
cust=report['system_executable_custody'];fail=cust['acl_failure'];ace=fail['first_rejected_ace'];cat=cust['signature_diagnostic']['catalog']
assert cust['acl_observation']==fail and cust['acl_observation_count']==17 and 'acl_observations' not in cust
assert fail['object_path'].lower().endswith('catroot\\{f750e6c3-38ee-11d1-85e5-00c04fc295ee}')
assert fail['stage']=='CATALOG_FIRST_READ' and fail['object_role']=='CATALOG_ANCESTOR' and fail['owner_trusted']
assert (ace['index'],ace['kind'],ace['flags'],ace['mask_u32'],ace['matched_write_bits_u32'])==(0,0,0,2032127,852310)
assert ace['sid']=='S-1-5-80-242729624-280608522-2219052887-3187409060-2225943459'
assert fail['cryptsvc_writer_bound'] is False and fail['acl_policy']=='ORIGINAL_FIXED_SYSTEM_WRITERS'
assert report['first_cause']=='system_executable_untrusted_write_acl'
assert report['query_run']['pid'] is None and report['query_run']['validation']['query_process_started'] is False
assert cat['catalog_file_trust'] is None and cat['catalog_member_trust'] is None
obs=d['worker_observation']
assert obs['runtime_instance_id']==generation and obs['package_hash']==bindings['package_sha256'] and obs['runtime_source_hash']==bindings['source_sha256']
assert not obs['current_task'] and not obs['current_claim_id']
assert datetime.fromisoformat(obs['last_seen'])>datetime.fromisoformat(tp['completed_at'])
source=read('runtime/worker/qf_system_executable_custody.py')
assert sha(source)=='652b47eb11873eecab7bd10cb8578b6f7682b79045e3346ca79be6a0f7e85951'
with (HERE/'native-report.raw.json').open('xb') as f:f.write(raw)
out={'schema':'actual009_independent_receipt_v1','verdict':'ACTUAL009_FAILED_ACL_SUBSYSTEM_DIRECTORY_NOT_NATIVE_QUALIFIED','reviewer_thread_id':'01a11dce-bbc0-7511-be32-efffc4bef0aa','capture':{'path':str(CAND/'NATIVE009-6696-6703.json'),'sha256':sha(capraw),'bytes':len(capraw),'observed_utc':d['observed_utc'],'bounded_commits':[6696,6703]},'report':{'sha256':sha(raw),'bytes':len(raw),'stored_as':e['stored_as'],'index_commit':e['index_commit']},'bindings':bindings,'phase_receipts':phase,'receipt_source_hashes':provenance,'generation':generation,'worker_version':'1.1.23.162','worker_pid_observed':obs['runtime_pid'],'worker_token_sid':report['worker_token_sid'],'single_execution_evidence':{'ingest_commit':6696,'claim_commit':6699,'claim_id':claim,'claimed_and_running_are_same_claim':True,'failed_result_commit':6701,'result_id':rp['result_id'],'result_fence_status':tp['result_fence_status'],'scope':'Captured6696..6703 exact009 rows only; not a scan of all historical commands/results'},'failure':fail,'phase':report['phase'],'first_cause':report['first_cause'],'root_passage':{'classification':'CONTROL_FLOW_INFERENCE_ONLY','basis':'R7 _hold_catalog walks parents before GUID child; _read_acl only scopes exactCatRoot; reaching child rejection implies preceding root acquisition/ACL returned','full_observations_present':False,'observation_count_not_success_count':17,'root_native_account_binding_fields_retained':False},'catalog_unproved':{'identity':cat['catalog_identity'],'raw_sha256':cat['catalog_raw_sha256'],'file_trust':cat['catalog_file_trust'],'member_trust':cat['catalog_member_trust'],'member_hash_after':cat['member_hash_after']},'query':report['query_run'],'cleanup_reported':{'handles_closed':cust['handles_closed'],'errors':cust['cleanup_errors'],'catalog_admin_released':cat['admin_released'],'catalog_context_released':cat['catalog_context_released'],'catalog_errors':cat['cleanup_errors']},'later_worker_observation':obs,'terminal_release_scope':'Later same-generation empty task/claim supports scheduler state release; not independent Windows process-exit observation','cost':{'new_fees':0,'economic_results':0,'basis':'Main zero-fee maintenance scope; report no_model_call=true engine_started=false economic_rerun=false; not a billing-ledger audit'},'unqualified':['Full native custody','CatRoot subsystem-directory ACL compatibility','Catalog/member trust and final recheck','Query process/content validation','Private channel/login'],'no_redispatch_authorized':True,'production_tests':0,'reviewer_network_calls':0,'source_sha256':sha(source)}
assert report['no_model_call'] is True and report['engine_started'] is False and report['economic_rerun'] is False
digest=write('RESULTS.json',out)
print(json.dumps({'results_sha256':digest,'claim':claim,'report_hash':sha(raw),'root':'INFERENCE_ONLY','release':'LATER_SAME_GENERATION_EMPTY_STATE_ONLY'}))
