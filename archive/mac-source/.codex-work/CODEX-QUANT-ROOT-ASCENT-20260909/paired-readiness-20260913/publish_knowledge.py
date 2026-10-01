"""Advance three existing knowledge roles using unchanged tested consumers."""
from datetime import datetime, timezone
import hashlib
import json
import sys
from context import B, REMOTE, run, save, stage_files

PARENT = REMOTE.rsplit('/', 1)[0]
TARGET = 'knowledge-closure-20260913-paired-readiness'


def ref(name):
    p = B / name
    return {'path':REMOTE+'/'+name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}


def preflight():
    code = 'D='+repr(PARENT)+r'''
from pathlib import Path
import hashlib,json,datetime
D=Path(D);R=Path('/opt/quant-fabric')
paths=[D/'knowledge/delivery-checkpoint.json',D/'offline-collaboration-20260911/existing_index_writer.py',R/'10_scripts/observer_knowledge_projection.py']
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{str(p):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in paths}}
present={n:(R/'09_configs/hermes'/n).exists() for n in ('google_token.json','google_client_secret.json')}
assert not any(present.values()),'AUTH_PROVENANCE_CHANGED_RECONCILE_FIRST'
x['Google_preflight']={'background_auth_verified':False,'status':'EXTERNAL_ACCOUNT_GAP_GOOGLE_OFFLINE_GRANT','files_present':present,'secret_values_read':False}
print(json.dumps(x))
'''
    p=save('knowledge-native-preflight.json',run(code,45))
    stage_files([p])


def prepare():
    frozen=json.loads((B/'frozen-receipt.json').read_bytes())
    cloud=json.loads((B/'cloud-delivery/builder-connector-receipt.json').read_bytes())
    raw=(B/'cloud-delivery/BUILDER_EVIDENCE.txt').read_bytes()
    assert raw==(B/'cloud-delivery/builder-readback.txt').read_bytes()
    native=json.loads((B/'knowledge-native-preflight.json').read_bytes())
    source={'mission':B.parent.name,'source_path':REMOTE+'/OWNER_CONTINUATION.txt',
        'source_sha256':ref('OWNER_CONTINUATION.txt')['sha256'],
        'source_url':'https://drive.google.com/file/d/13KiOl92CEBUSLkU5kvX54RXSBFWhrVw4/view',
        'receipt':ref('intake-receipt.json'),'operating_profile':ref('OPERATING_PROFILE.received.md')}
    coordination={'mission':B.parent.name,'frozen_manifest':frozen['manifest'],
        'canonical_acceptance':False,'whole_mission_complete':False,'qualified_review_claimed':False,
        'next_receiver':'Existing registry and QQ notice consumer -> qualified Hermes original-standard scope review. Notification is not a review claim; authorized delivery-bound agent ingress has not been established.',
        'registry_receipt':frozen['registry_discovery'],'economic_delta':0,
        'new_allocation':False,'reopen_granted':False,'engineering_status':'READY_FOR_GOVERNANCE',
        'actual_windows_engineering_chain':'3291 admission -> 3300 claim -> 3301 evidence -> 3302 result; recovery-only preserved original under new claim',
        'actual_windows_version':'1.1.23.116','Builder_entry':cloud['url'],
        'independent_handoff_evidence':ref('hub/hermes-handoff-discovery.json'),
        'next_economic_decision':'After qualified review, one explicit paired attempt allocation <=1800s, concurrency1, no model/paid calls/retry, lawful REOPEN. Not granted by this delivery.',
        'knowledge_consumer':'Existing observer and Mac900-second receiver; Hub unattended Google authorization remains unavailable',
        'report_evolution_schedules_changed':False}
    upload={'file_id':cloud['id'],'url':cloud['url'],'sha256':hashlib.sha256(raw).hexdigest(),
        'bytes':len(raw),'full_utf8_readback':True,'evidence_receipt':ref('cloud-delivery/builder-connector-receipt.json')}
    records={}
    for role,name,value in [('source_record','source-reference.json',source),('coordination','coordination.json',coordination),('google_upload','cloud-reference.json',upload)]:
        path='knowledge-inputs/'+name
        save(path,value);records[role]=ref(path)
    req={'schema':'qf_operating_knowledge_request_v1','mission':B.parent.name,
        'recorded_at':datetime.now(timezone.utc).isoformat(),
        'index_before_sha256':native['files'][PARENT+'/knowledge/delivery-checkpoint.json']['sha256'],
        'frozen_receipt':ref('frozen-receipt.json'),'records':records,
        'uploaded_content':ref('cloud-delivery/BUILDER_EVIDENCE.txt'),
        'google_readback_content':ref('cloud-delivery/builder-readback.txt'),
        'native_preflight':ref('knowledge-native-preflight.json'),
        'writer_sha256':native['files'][PARENT+'/offline-collaboration-20260911/existing_index_writer.py']['sha256'],
        'observer_sha256':native['files']['/opt/quant-fabric/10_scripts/observer_knowledge_projection.py']['sha256']}
    save('knowledge-inputs/request.json',req)
    stage_files([p for p in (B/'knowledge-inputs').iterdir() if p.is_file()]+[
        B/'cloud-delivery/BUILDER_EVIDENCE.txt',B/'cloud-delivery/builder-readback.txt',
        B/'cloud-delivery/builder-connector-receipt.json',B/'frozen-receipt.json'])
    print(json.dumps({'request':ref('knowledge-inputs/request.json')}))


def apply(mode):
    request=ref('knowledge-inputs/request.json')
    code='REQUEST='+repr(request)+'\nD='+repr(PARENT)+'\nTARGET='+repr(TARGET)+'\nMODE='+repr(mode)+r'''
from pathlib import Path
import importlib.util,json,sys,hashlib
D=Path(D);p=D/'research-operating-20260913/knowledge-finalization-r2/knowledge_finalize.py'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='b5d5ecfae4fe31cd7fcc9c3d37fad5743ff70e0cb2be42451019721dbc3bd485'
spec=importlib.util.spec_from_file_location('existing_finalizer',p);k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
k.PRIOR='knowledge-closure-20260913-operating';k.TARGET=TARGET
sys.argv=[str(p),'--root',str(D),'--request',REQUEST['path'],'--request-sha256',REQUEST['sha256']]
if MODE=='apply':sys.argv.append('--apply-index')
k.main()
'''
    result=run(code,90)
    save('knowledge-inputs/'+mode+'-receipt.json',result)
    stage_files([B/'knowledge-inputs'/ (mode+'-receipt.json')])
    print(json.dumps(result))


if __name__=='__main__':
    if sys.argv[1]=='preflight':preflight()
    elif sys.argv[1]=='prepare':prepare()
    elif sys.argv[1] in ('plan','apply'):apply(sys.argv[1])
    else:raise ValueError(sys.argv[1])
