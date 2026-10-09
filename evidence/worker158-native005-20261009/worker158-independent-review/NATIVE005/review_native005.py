"""Read-only native evidence semantics; pure path predicate counterexamples only."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re

HERE=Path(__file__).resolve().parent
RUN=HERE.parents[1]
WORKER=RUN/'worker158'
sha=lambda b:hashlib.sha256(b).hexdigest()
encode=lambda x:(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
CAPTURE_SHA='de8549e0c876d2cfcf8068a1227e82701ab12d153e50e50be739d266aa40cee9'
raw=(WORKER/'NATIVE005-6573-6592.json').read_bytes()
assert sha(raw)==CAPTURE_SHA
d=json.loads(raw)
assert len(d['rows'])==6 and len(d['small_evidence_reports'])==1
assert d['intent_sha256']=='390a80d56c1ad0d9e737747e8f7f073fcdf92c7f5c049be17f6463ba0486ecb7'
assert d['actual_ingest_commit']['commit_seq']==6573
local_files={}
for name in ('ingest-005.intent.json','ingest-005.result.json','dryrun-005.result.json'):
    b=(WORKER/name).read_bytes();local_files[name]=dict(sha256=sha(b),bytes=len(b),value=json.loads(b))
assert local_files['ingest-005.intent.json']['sha256']==d['intent_sha256']
intent=local_files['ingest-005.intent.json']['value']
ingest=local_files['ingest-005.result.json']['value']
dryrun=local_files['dryrun-005.result.json']['value']
assert intent['bindings']==d['bindings']==ingest['bindings']==dryrun['bindings']
assert ingest['intent_sha256']==d['intent_sha256']
assert ingest['qualified'] is True and ingest['complete'] is True and ingest['canonical_commit']==6573
assert dryrun['qualified'] is True and dryrun['complete'] is True
assert ingest['manifest']['canonical_transaction']['commit_sha256']==d['actual_ingest_commit']['commit_sha256']
report=d['small_evidence_reports'][0]
rr=report['raw_utf8'].encode('utf-8')
assert sha(rr)==report['declared_sha256']=='0fddfe837f87066663bd3e254bc3ac45ad75bc6ff9056d831e54549c4189457a'
assert len(rr)==report['bytes']==7234 and json.loads(rr)==report['payload']
p=report['payload'];rows=[]
for r in d['rows']:
    assert json.loads(r['payload_json'])==r['payload']
    assert sha(r['payload_json'].encode())==r['projection_sha256']
    assert r['payload_sha256']==r['declared_payload_sha256']==r['payload']['_v8_payload_sha256']
    assert r['payload']['task_id']==d['task_id']
    assert r['payload']['_v8_commit_seq']==r['commit_seq']
    rows.append(dict(outbox_id=r['outbox_id'],commit_seq=r['commit_seq'],ledger=Path(r['ledger_path']).name,
                     status=r['payload'].get('status'),projected_at=r['projected_at'],
                     projection_sha256=r['projection_sha256'],declared_payload_sha256=r['declared_payload_sha256']))
tasks=[r['payload'] for r in d['rows'] if r['ledger_path'].endswith('/tasks.jsonl')]
assert [t['status'] for t in tasks]==['pending','claimed','running','failed']
claims={t['claim_id'] for t in tasks if t.get('claim_id')};assert len(claims)==1
claim=next(iter(claims));assert sha(claim.encode())==p['claim_id_sha256']
generation='138ebb4dac1a4662a68186265c4148f5'
assert p['runtime_instance_id']==d['worker_observation']['runtime_instance_id']==generation
assert sha(generation.encode())==p['generation_sha256']
assert p['worker_token_sid']=='S-1-5-18' and d['worker_observation']['runtime_pid']==7840
assert tasks[-1]['result_fence_status']=='lease_fence_match'
result=next(r['payload'] for r in d['rows'] if r['ledger_path'].endswith('/results.jsonl'))
eindex=next(r['payload'] for r in d['rows'] if r['ledger_path'].endswith('/evidence_index.jsonl'))
assert result['status']=='failed' and result['producer_attestation_status']=='VERIFIED'
assert eindex['producer_attestation_status']=='VERIFIED' and eindex['content_sha256']==sha(rr)
assert result['result_id']==tasks[-1]['result_id']
assert result['details']['evidence_upload']['content_sha256']==sha(rr)
for key,value in p.items(): assert result['details'][key]==value,key
manifest_raw=(WORKER/'local-worker-client_windows_v1.1.23.158_manifest.json').read_bytes()
assert sha(manifest_raw)==d['bindings']['manifest_sha256']
manifest=json.loads(manifest_raw)
identity=sha(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
assert identity==p['package_manifest_identity']
assert p['source_sha256']==d['bindings']['source_sha256']==manifest['source_hash']
assert d['worker_observation']['package_hash']==d['bindings']['package_sha256']==manifest['package_hash']
for who in (result,eindex):
    att=who['producer_attestation']
    assert att['runtime_identity_match'] is True
    assert att['runtime_identity']['manifest_identity_hash']==identity
    assert att['runtime_identity']['runtime_instance_id']==generation
custody=p['system_executable_custody'];sig=custody['signature_diagnostic'];cat=sig['catalog']
assert p['status_ok'] is False and p['phase']=='PREFLIGHT_HELD'
assert p['first_cause']=='system_executable_catalog_path_rejected'
assert sig['verify']['hex_u32']=='0x800B0100' and sig['close']['accepted'] is True
assert [x['stage'] for x in cat['api_calls']]==['acquire','hash','hash','enumerate','info']
assert all(x['nonzero'] is True for x in cat['api_calls'])
assert cat['catalog_path'] is None and cat['catalog_file_trust'] is None and cat['catalog_member_trust'] is None
assert cat['member_hash']=='aa8081b5700150d9bd06ac161f164b257f022b122f055b2707c64ec44b7517a1'
assert cat['admin_released'] is True and cat['catalog_context_released'] is True and not cat['cleanup_errors']
assert custody['handles_closed'] is True and not custody['cleanup_errors']
assert p['query_run']['pid'] is None and p['query_run']['validation']['query_process_started'] is False
assert p['network_sandbox']=='NOT_CLAIMED_JOB_IS_PROCESS_CONTAINMENT_ONLY'
source_path=WORKER/'runtime/worker/qf_system_executable_custody.py'
source=source_path.read_bytes()
assert sha(source)=='daad8f24af2c8e6a30cd3d63616b29dde7d889402df5735cffa9c6825e82c076'
tree=ast.parse(source)
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in ('need','catalog_path')) or
       (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('CATALOG_ROOT','CATALOG_SUBSYSTEM') for t in n.targets))]
class CustodyError(Exception): pass
ns=dict(PureWindowsPath=PureWindowsPath,re=re,CustodyError=CustodyError)
exec(compile(ast.Module(body=nodes,type_ignores=[]),'fixed_pure_catalog_path','exec'),ns)
base=ns['CATALOG_ROOT']+'\\{'+ns['CATALOG_SUBSYSTEM']+'}\\'
cases=[('control',base+'synthetic-os.cat',True),
       ('synthetic_tilde_filename',base+'Microsoft-Windows-Test~31bf3856ad364e35~amd64~~1.0.cat',False),
       ('synthetic_braced_filename',base+'{11111111-2222-3333-4444-555555555555}.cat',False),
       ('synthetic_125_char_stem',base+'x'*125+'.cat',False),
       ('synthetic_device_prefix','\\\\?\\'+base+'synthetic-os.cat',False),
       ('wrong_root','C:\\temp\\synthetic-os.cat',False),
       ('ads',base+'synthetic-os.cat:stream',False),
       ('escape',base+'..\\synthetic-os.cat',False)]
tested=[]
for label,path,expected in cases:
    try: value=ns['catalog_path'](path);passed=True;error=None
    except CustodyError as exc: passed=False;error=str(exc)
    assert passed==expected
    tested.append(dict(case=label,synthetic_not005_actual_path=True,path=path,accepted=passed,error=error))
lines=source.decode().splitlines()
validation_line=next(i for i,l in enumerate(lines,1) if 'path = catalog_path(info.path)' in l)
assignment_line=next(i for i,l in enumerate(lines,1) if 'catalog["catalog_path"] = path' in l)
assert validation_line<assignment_line
summary=dict(schema='native005_independent_semantic_review_v1',completed_utc=datetime.now(timezone.utc).isoformat(),
    verdict='AUTHENTIC_BOUND_FAILURE_CAPTURE__NATIVE_CUSTODY_HELD',
    capture=dict(path=str(WORKER/'NATIVE005-6573-6592.json'),sha256=CAPTURE_SHA,bytes=len(raw)),
    raw_report=dict(sha256=sha(rr),bytes=len(rr)),
    identities_verified=True,canonical_rows=rows,unique_claims_in_capture=1,result_fence='lease_fence_match',
    actual_ingest_commit=d['actual_ingest_commit'],local_invocation_files={k:{a:b for a,b in v.items() if a!='value'} for k,v in local_files.items()},
    worker=dict(version='1.1.23.158',pid=7840,generation=generation,sid=p['worker_token_sid'],manifest_identity=identity),
    outer_result='failed',inner_phase=p['phase'],first_cause=p['first_cause'],
    member_hash=cat['member_hash'],catalog_enumeration_and_info_returned_success=True,
    catalog_path_raw_not_recorded=True,catalog_file_and_member_trust='NOT_REACHED',
    query='NOT_STARTED',cleanup='ALL_RECORDED_SUCCESS',
    maintenance_network_qualification='NOT_TESTED',tailscale_login_qualification='NOT_TESTED',sshd_qualification='NOT_TESTED',
    windows_custody_qualification='FAILED_HELD',new_economic_results=0,
    source_path_diagnostic_gap=dict(validation_line=validation_line,assignment_line=assignment_line,
                                  precise_predicate_failure='UNKNOWN_RAW_PATH_ABSENT'),
    synthetic_path_cases=tested,network_calls=0,model_calls=0,dispatches=0,production_writes=0,
    evidence_scope='Local fixed capture and matching local artifacts only; no new remote read',
    no_redispatch=True,next_receiver='Main; original Cloud only when Main hands off precise source/observability repair scope')
assert sha((WORKER/'NATIVE005-6573-6592.json').read_bytes())==CAPTURE_SHA
(HERE/'RESULTS.json').write_bytes(encode(summary))
print(json.dumps({k:summary[k] for k in ('verdict','identities_verified','outer_result','inner_phase','first_cause','catalog_file_and_member_trust','query','cleanup','new_economic_results')}))
