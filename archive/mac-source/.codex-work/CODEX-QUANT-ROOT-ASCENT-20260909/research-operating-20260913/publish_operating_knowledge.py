"""Bind real receipts, then invoke only the existing knowledge writer/observer."""
from datetime import datetime, timezone
import hashlib
import json
import sys
from context import B, REMOTE, run, save, stage_files


def ref(name):
    p = B / name
    return {'path': REMOTE + '/' + name, 'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}


def prepare():
    frozen = json.loads((B/'frozen-receipt.json').read_bytes())
    cloud = json.loads((B/'cloud-delivery/builder-connector-receipt.json').read_bytes())
    readback = json.loads((B/'cloud-delivery/full-readback-verification.json').read_bytes())['builder']
    assert readback['full_utf8_readback']
    assert (B/'cloud-delivery/BUILDER_EVIDENCE.txt').read_bytes() == (B/'cloud-delivery/builder-readback.txt').read_bytes()
    native = json.loads((B/'knowledge-native-preflight-final.json').read_bytes())
    assert not any(native['Google_preflight']['files_present'].values())
    source = {'mission':B.parent.name,'source_path':REMOTE+'/OWNER_CONTINUATION.txt',
              'source_sha256':'cd42108d101d70ddd6593c705d58659b0e0bc2a60e7656874f588bea3fd86015',
              'source_url':'https://drive.google.com/file/d/19E8FoE2EYnB2G7cdlO_YoGA6YF5XhO2w/view',
              'receipt':ref('intake-receipt.json'),'Owner_latest_scope':ref('OWNER_SCOPE_NOTE.txt')}
    coordination = {'mission':B.parent.name,'frozen_manifest':frozen['manifest'],
        'canonical_acceptance':False,'whole_mission_complete':False,'qualified_review_claimed':False,
        'next_receiver':'Existing canonical_delivery_registry / qualified Hermes scoped independent review; existing observer, evolution and 06:00/06:05 consumers continue',
        'registry_receipt':frozen['registry_discovery'],'economic_delta':0,
        'new_allocation':False,'reopen_granted':False,
        'private_publication':'Actual immutable Hub revision readback; Windows positive pending budget',
        'Windows_model':'SYSTEM launcher grammar unreviewed; no model call, no Flash claim',
        'report':'Seven sourced dimensions deployed; retained old seal; next natural seal pending',
        'evolution':'Actual natural observer consumer, unchanged original schedules',
        'remaining_conditions':ref('remaining-conditions.json'),
        'Builder_entry':cloud['upload']['url'],
        'learning_file':'https://drive.google.com/file/d/14bTCZBVy5Ac9OF6J6ALJYSJPQS2mjZwR/view',
        'deployment_lock_preview':'Initial dry-run refused lock; later apply performed fresh CAS/preimage under acquired lock'}
    upload = {'file_id':cloud['upload']['id'],'url':cloud['upload']['url'],
              'sha256':readback['sha256'],'bytes':readback['bytes'],'full_utf8_readback':True,
              'evidence_receipt':ref('cloud-delivery/builder-connector-receipt.json')}
    records = {}
    for role, name, value in [('source_record','source-reference.json',source),
                             ('coordination','coordination.json',coordination),
                             ('google_upload','cloud-reference.json',upload)]:
        path='knowledge-inputs/'+name
        save(path,value); records[role]=ref(path)
    req={'schema':'qf_operating_knowledge_request_v1','mission':B.parent.name,
        'recorded_at':datetime.now(timezone.utc).isoformat(),
        'index_before_sha256':native['files'][REMOTE.rsplit('/',1)[0]+'/knowledge/delivery-checkpoint.json']['sha256'],
        'frozen_receipt':ref('frozen-receipt.json'),'records':records,
        'uploaded_content':ref('cloud-delivery/BUILDER_EVIDENCE.txt'),
        'google_readback_content':ref('cloud-delivery/builder-readback.txt'),
        'native_preflight':ref('knowledge-native-preflight-final.json'),
        'writer_sha256':native['files'][REMOTE.rsplit('/',1)[0]+'/offline-collaboration-20260911/existing_index_writer.py']['sha256'],
        'observer_sha256':native['files']['/opt/quant-fabric/10_scripts/observer_knowledge_projection.py']['sha256']}
    save('knowledge-inputs/request.json',req)
    stage_files([B/v['path'].replace(REMOTE+'/', '') for v in records.values()]+[
        B/'frozen-receipt.json',B/'knowledge-inputs/request.json',B/'cloud-delivery/BUILDER_EVIDENCE.txt',
        B/'cloud-delivery/builder-readback.txt',B/'cloud-delivery/builder-connector-receipt.json',
        B/'knowledge-native-preflight-final.json',B/'knowledge-finalization/knowledge_finalize.py'])
    print(json.dumps({'status':'REQUEST_BOUND_TO_ACTUAL_RECEIPTS','request':ref('knowledge-inputs/request.json')}))


def apply(mode):
    request=ref('knowledge-inputs/request.json')
    code='REQUEST='+repr(request)+'\nBASE='+repr(REMOTE)+'\nMODE='+repr(mode)+r'''
import json,subprocess,sys
from pathlib import Path
B=Path(BASE)
args=[sys.executable,'-B',str(B/'knowledge-finalization/knowledge_finalize.py'),
 '--root',str(B.parent),'--request',REQUEST['path'],'--request-sha256',REQUEST['sha256']]
if MODE=='apply':args.append('--apply-index')
p=subprocess.run(args,capture_output=True,text=True,timeout=60)
print(json.dumps({'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}))
'''
    result=run(code,90)
    save('knowledge-inputs/'+mode+'-transport.json',result)
    print(json.dumps(result)); assert result['returncode']==0


if __name__=='__main__':
    action=sys.argv[1]
    if action=='prepare':prepare()
    elif action in ('plan','apply'):apply(action)
    else:raise ValueError(action)
