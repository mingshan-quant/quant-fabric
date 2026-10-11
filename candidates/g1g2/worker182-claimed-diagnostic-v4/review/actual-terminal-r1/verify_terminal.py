"""Local exact evidence consumption only. Private result body never copied or printed."""
import ast
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import types

HERE=Path(__file__).resolve().parent
WORK=next(p for p in HERE.parents if p.name=='r10-r2-business-continuation-20261010')
TRANS=WORK/'windows-adoption/host177-handoff/release181-preflight-preparation-r3/main-transport/caller-final-r1/collector-v4-candidate-r1/transport182-r1'
ACTUAL=TRANS/'caller-template-r1/actual-bound-r1'
BASE=ACTUAL/'bundle'
CAPTURE=ACTUAL/'actual-capture1'
TASK='qf-r10r2-claimed-preflight182-v4-20261012-001'
GENERATION='4de80c3fb0264eaf8ce6652b947ffca9'
REVIEW_SHA='56700e58cb33336c23023df44e24b48e35b2377e5a691db6b8841ceafa7331f7'
SHA=lambda b:hashlib.sha256(b).hexdigest()
ENC=lambda x:(json.dumps(x,ensure_ascii=True,indent=2,sort_keys=True)+'\n').encode()
READS={}
CHECKS=[]

def audit(event,args):
    if event.startswith(('socket.','subprocess.')) or event in ('sqlite3.connect','os.system','os.fork','os.posix_spawn'):
        raise RuntimeError('NO_EXTERNAL_EFFECT')
    if event=='import' and str(args[0]).split('.')[0] in {'hermes','openai','requests','httpx','fastapi'}:
        raise RuntimeError('NO_APPLICATION_IMPORT')
    if event=='open' and isinstance(args[0],(str,bytes)):
        p=Path(os.fsdecode(args[0]));mode,flags=args[1:3]
        if str(p).startswith('/opt/quant-fabric/'):raise RuntimeError('NO_PRODUCTION_READ')
        if (any(c in (mode or '') for c in 'wax+') or flags&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR)) and not p.resolve().is_relative_to(HERE):
            raise RuntimeError('NO_FOREIGN_WRITE')
sys.addaudithook(audit)
def raw(p,expected=None):
    before=p.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_size<=256*1024
    b=p.read_bytes();after=p.lstat()
    assert (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
    if expected:assert SHA(b)==expected
    READS[str(p)]={'bytes':len(b),'sha256':SHA(b)}
    return b
def value(p,expected=None):return json.loads(raw(p,expected))
def load(p,digest):
    m=types.ModuleType('local_evidence_'+p.stem);m.__file__=str(p)
    exec(compile(raw(p,digest),str(p),'exec'),m.__dict__);return m
def record(name,detail):
    row={'name':name,'status':'PASS','detail':detail};CHECKS.append(row)
    print(json.dumps(row),flush=True)
def save(name,v):
    with (HERE/name).open('xb') as f:f.write(ENC(v))
    b=(HERE/name).read_bytes();return {'path':str(HERE/name),'bytes':len(b),'sha256':SHA(b)}

review=value(HERE.parent/'exact-caller-review-r1/REVIEW.json',REVIEW_SHA)
cfg=value(BASE/'preflight/CALLER_BINDING.json')
assert cfg['task_id']==TASK and cfg['input_sha256']=='bec8e84f89ef206356fb9cf95754470158a6a3853fc0d5f3f8bd07206f46ea23'
capture_raw=raw(CAPTURE/'runlogs__capture-1__stdout','2d524e7e4ba89bfd613995adf7e4b081ecf677cff7342bc84d46c6cde0b9a0cf')
assert len(capture_raw)==13860
capture=json.loads(capture_raw)
assert capture['task_id']==TASK and capture['read_status']=='COMPLETE_BOUNDED_WINDOW'
assert capture['canonical']['floor_exclusive']==7459 and capture['canonical']['ceiling_inclusive']==7463
assert capture['canonical']['mode']=='ro' and capture['canonical']['query_only'] is True
assert capture['canonical']['WAL']=='NORMAL_READ_TRANSACTION_NO_IMMUTABLE_NO_COPY'
assert capture['canonical']['complete_bounded_window'] is True
assert capture['canonical']['pages']==1 and capture['canonical']['metadata_rows_examined']==6
returned=value(CAPTURE/'runlogs__capture-1__RETURN.json')
assert returned['returncode']==0 and returned['owned_child_exit_proven'] is True
assert returned['state']=='CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION'
assert returned['stored_stdout_bytes']==returned['stdout']['observed_bytes']==len(capture_raw)
assert returned['stored_stdout_sha256']==returned['stdout']['observed_sha256']==SHA(capture_raw)
record('01_capture_exact_bytes_and_complete_bounded_window',{'bytes':13860,'floor':7459,'ceiling':7463,'rows_examined':6,'pages':1,'truncation':False,'live_DB_reread':False})

profile=raw(BASE/'reuse/original_profile_once.py','bccb0e53aa5b811ce91f1451492e90b76fdfb58d5ece92f90a7f4db8fffd1995')
functions=[n for n in ast.parse(profile).body if isinstance(n,ast.FunctionDef) and n.name in ('need','accepted')]
ns={'json':json,'TASK':TASK,'SOURCE':cfg['source'],'BASE':Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release182-v4/main-transport/preflight'),'INPUT':'INPUT.json'}
exec(compile(ast.Module(body=functions,type_ignores=[]),'pinned_original_response_parser','exec'),ns)
phases={}
for phase in ('dryrun','ingest'):
    root=ACTUAL/('actual-'+phase)
    intent_raw=raw(root/('preflight__'+phase+'.intent.json'));intent=json.loads(intent_raw)
    result=value(root/('preflight__'+phase+'.result.json'))
    stdout=raw(root/('preflight__'+phase+'.stdout'))
    wrapper_stdout=raw(root/('runlogs__'+phase+'-1__stdout'))
    wrapper=value(root/('runlogs__'+phase+'-1__RETURN.json'))
    assert result['task_id']==intent['task_id']==TASK and result['mode']==intent['mode']==phase
    assert result['review_sha256']==intent['review_sha256']==REVIEW_SHA
    assert result['intent_sha256']==SHA(intent_raw) and result['stdout_sha256']==SHA(stdout)
    assert result['state']=='RETURNED_CONFIRMED' and result['returncode']==0
    assert intent['worker']['generation']==GENERATION and intent['input_sha256']==cfg['input_sha256']
    assert json.loads(wrapper_stdout)==result
    assert wrapper['returncode']==0 and wrapper['owned_child_exit_proven'] is True
    assert wrapper['stored_stdout_sha256']==wrapper['stdout']['observed_sha256']==SHA(wrapper_stdout)
    assert wrapper['stored_stdout_bytes']==wrapper['stdout']['observed_bytes']==len(wrapper_stdout)
    parsed,commit=ns['accepted'](stdout,phase=='dryrun')
    assert result['commit_seq']==commit==(None if phase=='dryrun' else 7460)
    phases[phase]={'intent':intent,'result':result,'parsed':parsed}
assert phases['ingest']['intent']['pre_call_canonical_ceiling']==capture['canonical']['floor_exclusive']
assert capture['intent_source']['sha256']==phases['ingest']['result']['intent_sha256']
assert capture['ingest_result_source']['sha256']==READS[str(ACTUAL/'actual-ingest/preflight__ingest.result.json')]['sha256']
assert capture['ingest_returned_confirmed'] is True and capture['confirmed_ingest_commit_found'] is True
txn=phases['ingest']['parsed']['manifest']['canonical_transaction']
assert len(capture['registration'])==1 and capture['registration'][0]['commit_seq']==txn['commit_seq']==7460
assert capture['registration'][0]['commit_sha256']==txn['commit_sha256']
stage=value(ACTUAL/'MAIN_CALLER_STAGE_RECEIPT.json')
staged={r['path']:r for r in stage['members']}
for name,digest in review['files'].items():assert staged[name]['sha256']==digest
assert staged['preflight/REVIEW.json']['sha256']==REVIEW_SHA
record('02_stage_actual_review_dryrun_and_ingest_chain',{'review_sha256':REVIEW_SHA,'dryrun_no_commit':True,'ingest_commit':7460,'original_response_parser_accepted':True,'stderr_raw_not_read':'No local raw stderr files; empty digest retained, no content invented.'})

records=capture['records'];key=lambda r:(r['commit_seq'],r['ordinal'])
assert [key(r) for r in records]==[(7460,0),(7462,0),(7462,1),(7463,0),(7463,1)]
assert all(r['projection']['task_id']==TASK for r in records)
pending,claim,running,resultrow,terminal=records
rp=resultrow['projection'];tp=terminal['projection'];cp=claim['projection']
assert [r['projection']['status'] for r in records]==['pending','claimed','running','failed','failed']
assert cp['claim_id']==running['projection']['claim_id']==tp['claim_id']=='3834e6c5da51459b973ec8d8cb10b534'
assert cp['worker_generation']==tp['worker_generation']==GENERATION
assert tp['result_fence_status']=='lease_fence_match' and tp['result_id']==rp['result_id']
assert rp['producer_attestation_status']==tp['producer_attestation_status']=='VERIFIED'
att=rp['producer_attestation']
assert att['attestation_status']=='VERIFIED' and att['runtime_identity_match'] is True
assert att['lineage']=={'task_id':TASK,'claim_id':cp['claim_id'],'result_id':rp['result_id']}
assert att['attestation_hash']==tp['producer_attestation_hash']
for k,v in capture['expected_release_identity'].items():
    assert att['runtime_identity'][k]==v and att['expected_release_identity_comparison'][k]=='MATCH'
assert att['runtime_identity']['worker_generation']==GENERATION
assert att['runtime_identity']['startup_owner']=='task_scheduler_worker_host'
delta=datetime.fromisoformat(rp['timestamp'])-datetime.fromisoformat(cp['claimed_at'])
microseconds=(delta.days*86400+delta.seconds)*1000000+delta.microseconds
assert microseconds==8903209
assert datetime.fromisoformat(rp['timestamp'])<datetime.fromisoformat(cp['lease_expires_at'])
record('03_registration_claim_result_terminal_identity_fence',{'sequence':[7460,7462,7463],'same_claim_generation':True,'attestation':'VERIFIED','fence':'lease_fence_match','claim_to_result_microseconds':microseconds,'duration_scope':'Worker claim-to-result timestamps, not standalone child wall time.'})

private_path=CAPTURE/'PRIVATE_RESULT.json'
private_before=private_path.lstat()
assert stat.S_IMODE(private_before.st_mode)==0o600
private_raw=raw(private_path,'cbe7673a819fd3828c1dc961adcce5ec4d90c199b822086c4f372d61ef6e2624')
assert len(private_raw)==4343
private=json.loads(private_raw)
assert private['task_id']==TASK and private['status']=='failed'
assert resultrow['payload_utf8_bytes']==len(private_raw) and resultrow['payload_utf8_sha256']==SHA(private_raw)
archive=capture['raw_result_archives']
assert len(archive)==1 and archive[0]['commit_seq']==7463 and archive[0]['ordinal']==0
assert archive[0]['bytes']==len(private_raw) and archive[0]['sha256']==SHA(private_raw)
assert archive[0]['raw_exported_to_stdout'] is False and archive[0]['acceptance_inferred'] is False
collector=load(BASE/'collect_preflight182.py','0a5eabf9aeb83a84d963c2216e36173869ab3d6d7d782b11658c98a687e90ab0')
reader=load(BASE/'reuse/collect_metadata180.py','aad40044be7eb0796961e63805f37707d8bc7822f456533194f40a49c4472691')
reader.IDENTITY=capture['expected_release_identity']
reprojected=reader.project({k:v for k,v in private.items() if k not in ('details','reason')})
if 'reason' in private:reprojected['reason_identity']=collector.diagnostic(private['reason'])
reprojected['details']=collector.facts(private['details'])
attest=reprojected.get('producer_attestation')
if attest and 'expected180_identity_comparison' in attest:
    attest['expected_release_identity_comparison']=attest.pop('expected180_identity_comparison')
assert reprojected==rp
assert private['details']['D_preflight_failure']==rp['details']['D_preflight_failure']
assert 'source_predicates' not in private['details'] and 'source_predicates' not in rp['details']
assert private['details_hash']==rp['details_hash']==tp['result_details_hash']==collector.diagnostic(private['details'])['json_sha256']
diag=rp['details']['D_preflight_failure'];process=diag['native_child'];child=process['child']
collector.validate_v4_failure(diag,private['details'],collector.fixed_diagnostic_contract())
assert collector.diagnostic(diag)==rp['details']['collector_projection']['D_preflight_failure']['identity']
assert diag['stage']=='NATIVE_PAGES' and diag['predicate']=='UNMAPPED' and diag['exception_class']=='OTHER'
assert diag['first_failure_preserved'] is True
assert process['operation']=='directory' and type(process['root_ordinal']) is int and process['root_ordinal']==4
assert type(process['returncode']) is int and process['returncode']==1
assert process['timeout'] is False and process['tree_exit_confirmed'] is True
assert process['source_recheck']=='MATCH' and process['process_outcome']=='TERMINAL_UNPROVEN'
assert child['stage']=='CHILD_NATIVE' and child['exception_class']=='ValueError'
assert child['predicate']=='readonly_native_directory_stream_UNSUPPORTED'
assert child['source_sha256']==process['source_sha256']=='4afd0fb047a7ce03772bce7dab3d424b9f652673fa702959d883e5ac5440d0ed'
assert all(private['details'][k] is False for k in ('admission_issued','engine_started','automatic_retry','error_text_exported'))
assert all(diag[k] is False for k in ('admission_issued','engine_started','raw_error_exported'))
assert child['raw_error_exported'] is False and process['raw_error_exported'] is False
private_after=private_path.lstat()
assert (private_before.st_ino,private_before.st_size,private_before.st_mtime_ns,private_before.st_ctime_ns)==(private_after.st_ino,private_after.st_size,private_after.st_mtime_ns,private_after.st_ctime_ns)
record('04_private4343_exact_original_and_entire_projection_equality',{'private_sha256':SHA(private_raw),'private_mode':'0600','private_body_exported':False,'entire_result_projection_equal':True,'parent_process_child_diagnostic_deep_equal':True,'source_predicates_absent_not_synthesized':True,'large_integers_parsed_by_Python':True})

main=value(ACTUAL/'MAIN_NATIVE_COUNTEREXAMPLE.json')
assert main['canonical']=={'register':7460,'claim':7462,'result':7463}
assert main['reason']==diag and main['private_original']['sha256']==SHA(private_raw)
assert main['safe_original']['sha256']==SHA(capture_raw)
assert main['duration_seconds']==microseconds/1000000
assert capture['no_redispatch_authorized'] is True and capture['fullD_or_engine_qualification'] is False
assert capture['full_checkpoint_charge_global_pending_proven'] is False
assert capture['raw_DB_or_config_exported'] is False and capture['evidence']==[]
for path,identity in READS.items():
    b=Path(path).read_bytes();assert (len(b),SHA(b))==(identity['bytes'],identity['sha256'])
record('05_Main_summary_consistency_and_preservation',{'Main_counterexample_matches':True,'all_read_bytes_unchanged':True,'no_future_Cloud_repair_accepted':True,'no_replay_or_live_reads':True})

review={
    'schema':'independent182_actual_failed_terminal_consumption_v1',
    'reviewer_thread_id':'01a12469-ab95-7950-b017-861ed7189976',
    'verdict':'CONFIRMED_FAILED_TERMINAL_WITH_LOSSLESS_FIXED_V4_DIAGNOSTIC',
    'task_id':TASK,'generation':GENERATION,'canonical':{'registration':7460,'claim':7462,'result_and_failed_terminal':7463},
    'checks':CHECKS,'passed':5,'integrity_findings':[],
    'evidence_level':'Independent local consumption of Main original readbacks/private exact result; no independent live DB or Windows rerun. VERIFIED/fence are matched original records, not a new reviewer signature.',
    'actual_failure':{'parent_stage':diag['stage'],'parent_predicate':diag['predicate'],'parent_exception_class':diag['exception_class'],
       'first_failure_preserved':True,'operation':'directory','root_ordinal':4,'returncode':1,'timeout':False,'tree_exit_confirmed':True,
       'source_recheck':'MATCH','source_sha256':process['source_sha256'],'process_outcome':'TERMINAL_UNPROVEN',
       'child_stage':child['stage'],'child_predicate':child['predicate'],'child_exception_class':child['exception_class'],
       'claim_to_result_microseconds':microseconds,'standalone_child_duration_proven':False},
    'information_fidelity':{'capture_bytes':13860,'capture_sha256':SHA(capture_raw),'private_bytes':4343,'private_sha256':SHA(private_raw),
       'whole_private_payload_matches_original_archive':True,'public_result_projection_exact_recomputed':True,
       'new_diagnostic_fields_deep_equal':True,'full_details_identity_sha256':rp['details_hash'],
       'source_predicates_absent_not_empty':True,'private_body_copied':False,'private_body_printed':False},
    'interpretation':[
       'This is a real claimed and terminal FAILED task, not registration-only, NO_SEND, or collector failure. Capture exit0 proves successful bounded capture, not a business PASS.',
       'New diagnostic proves the authenticated Worker reported its fixed child directory path returning rc1 with timeout=false/tree_exit_confirmed=true/sourceMATCH and the exact UNSUPPORTED predicate. This distinguishes a reported native refusal from missing-source, silence, or timeout speculation.',
       'Preserve parent OTHER/UNMAPPED and process TERMINAL_UNPROVEN literally. The process diagnostic outcome is not the canonical task lifecycle; canonical task is FAILED. Do not replace parent exception with child ValueError.',
       'root_ordinal4 is retained as the integer ordinal. No filesystem/root name, Windows API root cause or erroneous-versus-intended-guard classification is inferred here.',
       '8.903209 seconds is exactly the claim-to-result timestamp difference, not a measured standalone child duration. No-timeout comes from the authenticated diagnostic field, not elapsed time alone.',
       'Fixed collector wire_validated=true confirms schema validation only. Its native_execution_proven=false marker is preserved; independent native execution was not performed by this reviewer.',
       'engine_started/admission_issued/automatic_retry/error_text_exported are false in the exact private details. No full11 stock success, checkpoint/charge/global pending closure, first-adopt, engine or grant qualification follows.',
       'Old181 task7427 and current182 failure remain consumed and preserved, never replayed. Cloud source repair is a next responsibility, not an accepted or deployed result in this receipt.'
    ],
    'not_qualified':['successful all11 native sample','stock<=2GB','fullD/day growth','engine','first-adopt','new research/resource grant','Hermes signature','future Cloud repair','zero bill/refund'],
    'consumption_and_cost':'One new registration/claim/result chain observed within the bounded window. Missing cost fields are not zero charge or refund; no old ledger/risk/HELD reset.',
    'read_identities':READS,
    'protection':{'private_original_local_only':True,'private_original_mode':'0600','raw_body_excluded_from_receipt_and_manifest':True,
       'Git_writes':0,'Google_exports':0,'Hub':0,'Windows':0,'Provider_calls_by_reviewer':0,'dispatch':0,'DB_connections':0,'candidate_source_edits':0},
    'scope_remaining':'No further evidence is required for this bounded terminal/diagnostic-integrity finding. Root-cause and implementation repair are outside this review.'}
receipt=save('REVIEW.json',review)
files=[]
for name in ('verify_terminal.py','isolation.sb','REVIEW.json'):
    b=(HERE/name).read_bytes();files.append({'path':name,'bytes':len(b),'sha256':SHA(b)})
manifest=save('MANIFEST.json',{'schema':'independent182_terminal_nonsecret_review_manifest_v1','files':files,'file_count':len(files),
    'total_bytes':sum(r['bytes'] for r in files),'private_payload_included':False,'originals_unchanged':True})
print(json.dumps({'review':receipt,'manifest':manifest,'verdict':review['verdict']}))
