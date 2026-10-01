"""Validate captured bytes and assemble a local, non-publishing handoff."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
REMOTE='/opt/quant-fabric/04_reports/'+MISSION

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def load(name):
    return json.loads((HERE/name).read_bytes())

def ref(name):
    p=HERE/name
    raw=p.read_bytes()
    return {'path':str(p),'sha256':sha(raw),'bytes':len(raw)}

def output(name,value):
    with (HERE/name).open('x') as f:
        json.dump(value,f,ensure_ascii=True,indent=2)
        f.write('\n')

natural=load('natural-publication-proof.json')
mac=load('mac-proof-20260919T172346Z.json')
checks=[]
for evidence in (natural,mac):
    for path,row in evidence['files'].items():
        raw=row['text'].encode()
        assert sha(raw)==row['sha256'] and len(raw)==row['bytes'],path
checks.append('All captured Hub and Mac raw text bytes match recorded hashes and lengths')
for section in natural['sections']:
    raw=section['raw_text'].encode()
    assert sha(raw)==section['sha256'] and len(raw)==section['bytes']
    assert json.loads(raw)==section['value']
checks.append('Every extracted observer JSON object matches its raw bytes and offset receipt')
manifest=json.loads(natural['files'][REMOTE+'/knowledge/publication.json']['text'])
document=natural['files'][REMOTE+'/knowledge/latest_handoff.md']
digest=document['sha256']
assert manifest['revision']==mac['revision']==569
assert manifest['documents'][0]['sha256']==digest==mac['hub_payload_sha256']
assert mac['pull_state']['remote_sha256']==digest
entry=next(row for path,row in mac['files'].items() if path.endswith('/'+MISSION+'.md'))
assert entry['text'].count(document['text'])==1
assert entry['sha256']==mac['mirror_sha256']==mac['pull_state']['entry_sha256']
checks.append('Revision569 manifest, exact embedded Hub payload and managed Obsidian hash agree')
cloud=[s for s in natural['sections'] if s['key']=='knowledge_cloud_publication']
assert [s['value']['attempts'] for s in cloud]==[559,560,561]
assert [s['value']['documents'][0]['outcome'] for s in cloud]==['UPDATED','DEDUP_NOOP','DEDUP_NOOP']
for s in cloud:
    v=s['value'];d=v['documents'][0]
    assert v['status']=='VERIFIED' and v['readback_verified'] and d['readback_verified']
    assert d['sha256']==digest and d['file_id']==manifest['documents'][0]['drive_file_id']
checks.append('Natural observer attempt559 uploaded once; attempts560/561 verified without a write')
indexfile=natural['files'][REMOTE+'/knowledge/delivery-checkpoint.json']
index=json.loads(indexfile['text'])
indexed={e['role']:e for e in index['entries']}
snapshot=HERE/'snapshot'/'04_reports'/MISSION
for role,e in indexed.items():
    if role!='native_approval':
        assert sha((snapshot/e['path']).read_bytes())==e['sha256']
checks.append('Four stale indexed inputs match current index hashes; native approval body not reread')
spec=importlib.util.spec_from_file_location('captured_live_facts',HERE/'snapshot/10_scripts/mission_live_facts.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
coord=json.loads((snapshot/indexed['coordination']['path']).read_bytes())
view=module.coordination_view(coord,indexed['coordination'],datetime.fromisoformat(natural['observed_at']))
assert view['status']=='HASH_BOUND_ATTRIBUTED_CLAIMS' and view['freshness']=='STALE'
checks.append('Actual captured coordination consumer classifies September14 record as STALE')

events=[]
for s in cloud:
    v=s['value']
    events.append({'at':datetime.fromtimestamp(v['observed_at'],timezone.utc).isoformat(),
                   'attempt':v['attempts'],'outcome':v['documents'][0]['outcome'],
                   'write_attempts':v['documents'][0]['write_attempts'],
                   'source_path':natural['log']['path'],
                   'source_value_start_byte':s['value_start_byte'],
                   'source_value_bytes':s['bytes'],'source_value_sha256':s['sha256']})
proof={
    'schema':'builder-knowledge-proof/v1','mission':MISSION,'canonical':False,
    'scope':'Existing knowledge publication and mirror only; no research or dispatch',
    'observed_at':natural['observed_at'],'revision':569,'payload_sha256':digest,
    'payload_bytes':document['bytes'],'hub_manifest_path':REMOTE+'/knowledge/publication.json',
    'hub_manifest_sha256':natural['files'][REMOTE+'/knowledge/publication.json']['sha256'],
    'hub_payload_path':REMOTE+'/knowledge/latest_handoff.md',
    'google_file_id':manifest['documents'][0]['drive_file_id'],
    'hub_consumer_publication_events':events,
    'natural_route':{'schedule_file':'/etc/cron.d/quant-fabric-research-observer',
        'schedule':'4-59/10 * * * *','observer':'/opt/quant-fabric/10_scripts/observer_candidate_bridge.py',
        'publication_consumer':'qf_knowledge_publication.consumer',
        'classification':'Existing cron route and matching observer log support unattended publication; no invocation by this subtask',
        'per_event_trigger_id':'NOT_RECORDED'},
    'google_connector_readback':{'custodian':'Main','store_key':'ascent_20260919_knowledge_readback_1',
        'status':'MAIN_REPORTED_ACTUAL_FETCH_NOT_READ_BY_THIS_SUBTASK',
        'required_export':'Sanitized original connector response/body plus file ID, fetched_at, revision and exact content hash; do not substitute Hub receipt'},
    'mac':{'evidence':ref('mac-proof-20260919T172346Z.json'),
        'payload_matches':True,'mirror_sha256':mac['mirror_sha256'],
        'last_content_received':mac['pull_state']['last_content_received'],
        'last_verified_check':mac['pull_state']['last_verified_check'],
        'check_status':mac['last_run']['status'],'transferred_bytes':0,
        'entry_modified':True,'reason':'Reconciliation footer changes independently of unchanged Hub payload',
        'natural_check_overdue':False,'manual_pull_by_this_subtask':False,
        'trigger_scope':mac['invocation_scope']},
    'current_coordination':view,
    'projection_issue':{'status':'OBSERVED_NOT_REPAIRED','code':'MANAGED_HANDOFF_CONTENT_CONFLICT',
        'observed_with_cloud_attempts':[560,561],
        'source':'/opt/quant-fabric/10_scripts/observer_knowledge_projection.py:651',
        'exact_condition':'Same semantic SHA but render(preserve_published_provenance(projection, meta), revision) differs from current document bytes',
        'root_cause':'Not determined from knowledge-only evidence; do not infer external modification or missing Google authorization',
        'implication':'Google/Mac consistency of revision569 does not establish healthy future projection updates'},
    'other_locator_gap':{'embedded_stable_link_file_id':'1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB',
        'manifest_published_file_id':'1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg',
        'same_document_proven':False},
    'validation':checks,
    'actions':{'hub_writes':0,'dispatches':0,'manual_pulls':0,'new_external_paid_or_model_calls':0,
        'current_files_modified':False,'protected_outcome_bodies_read':False,
        'note':'This statement excludes normal assistant inference and pre-existing natural consumers'},
    'evidence':[ref(n) for n in ['hub-proof-read.json','consumer-source-read.json','index-source-read.json','natural-publication-proof.json']]
}
output('proof.json',proof)

closure='knowledge-closure-20260919-economic-loop'
replacements=[]
requirements={
    'source_record':('source-reference.json',[
        'Main finalized batch source/report absolute Hub path and raw SHA256, not just a program status label',
        'Separate original raw source from sanitized revision569 derivative; preserve existing acceptance boundaries']),
    'coordination':('coordination.json',[
        'schema=qf_coordination_v1; mission='+MISSION+'; at=actual source reconciliation time in timezone-aware ISO8601',
        'Replace Sep14 state/preferred_successor/existing_candidate_pool using Main current completed two-run trajectory; do not merely retimestamp the old R2 waiting/grant claims',
        'Available fields: state, corrected_reconciliation, withdrawn_inferences, preferred_successor, unselected_route, existing_candidate_pool',
        'Each text 1..1000 characters with no control characters or secrets; withdrawn_inferences list length<=8',
        'State native Google revision569 proof separately from Main connector fetch and Mac mirror; no new authority or independent acceptance']),
    'google_upload':('cloud-reference.json',[
        'Bind revision569, published file ID1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg and payload SHA256 '+digest,
        'Include exact attempt559 UPDATED raw log locator from proof.json, not attempt560/561 as a new upload',
        'Main exports store ascent_20260919_knowledge_readback_1 into sanitized immutable receipt with raw-body hash and actual fetched_at; attach its path/hash',
        'Do not equate embedded stable reading link ID1VYAe6GUlAPjjma-3LfloA9OFZyt1HxuB with the manifest file without an actual readback']),
    'mac_mirror':('mac-source-readback.json',[
        'Bind captured Mac proof path/hash from proof.json.mac.evidence and exact Obsidian entry path in that evidence',
        'Preserve payload hash separately from mirror hash; last_content_received=17:07:57.937267Z and last_verified_check=17:23:02.263651Z on 2026-09-19',
        'Use natural LaunchAgent-owned observed check; manual_pull=false; no assertion of Owner human read'])}
for role,(filename,fields) in requirements.items():
    replacements.append({'role':role,'current':indexed[role],
        'proposed_hub_relative_path':closure+'/'+filename,'required_body_inputs':fields})
inputs={
    'schema':'knowledge-index-update-inputs/v1','owner':'Main','status':'INPUT_SPEC_ONLY_NOT_APPLIED',
    'mission':MISSION,'hub_base':REMOTE,
    'target_index':REMOTE+'/knowledge/delivery-checkpoint.json',
    'observed_index_preimage_sha256':indexfile['sha256'],
    'replace_roles':replacements,'preserve_entry_exactly':indexed['native_approval'],
    'index_contract':{'exact_top_level_keys':['schema','mission','entries'],'schema':'mission-knowledge-index/v1',
        'max_entries':8,'unique_roles':True,'exact_entry_keys':['role','path','sha256','recorded_at'],
        'path':'Mission-relative, safe ASCII, no symlink or traversal; first component knowledge-closure-* or approval-*',
        'body_max_bytes':65536,'index_max_bytes':16384,
        'sha256':'SHA256 of exact finalized file bytes, not semantic hash',
        'recorded_at':'Actual record time; timezone-aware ISO8601',
        'coordination_freshness_seconds':1800},
    'consumer_chain':['mission_live_facts.knowledge_records','mission_live_facts.coordination_view',
        'mission_live_facts.render','observer_knowledge_projection.render',
        'existing observer cron epilogue','qf_knowledge_publication.consumer','existing Mac mac_handoff_pull.py'],
    'main_apply_requirements':[
        'Use existing Main publication/index control path; this package creates no new writer',
        'Check fresh preimage before index replacement and preserve old immutable files',
        'B/knowledge-proof is not an allowed Hub index target; publish finalized support files under the proposed knowledge-closure directory',
        'Do not write latest_handoff.md/current or manufacture a revision; let existing projection own publication',
        'Observe next natural cycle after Main update; DEDUP_NOOP of569 alone does not close the projection conflict',
        'A changed index may produce a new semantic publication but does not prove the same-semantic conflict resolved; verify subsequent natural dedup too',
        'No SOP/publisher redesign, grant/controller changes, new model calls, protected reads or economic executions'],
    'exact_missing_custody':['Main connector-fetch immutable export and its actual raw hash',
        'Main finalized current batch source and coordinated claims; these are not created or accepted by this side task'],
    'proof':ref('proof.json')}
output('required-inputs.json',inputs)
print(json.dumps({'checks_passed':len(checks),'proof':ref('proof.json'),'inputs':ref('required-inputs.json')},indent=2))
