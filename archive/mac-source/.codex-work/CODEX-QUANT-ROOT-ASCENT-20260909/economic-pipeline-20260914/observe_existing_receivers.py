"""Bounded read-only observation of existing Hub/Mac consumers; starts no jobs."""
import datetime
import hashlib
import json
from pathlib import Path
import time
from context import B, run, save

expected = json.loads((B/'runtime/knowledge-index-update.json').read_text())
coord = next(r['sha256'] for r in expected['new_references'] if r['role']=='coordination')
entry = Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
runtime = B.parent/'knowledge/runtime'
code = 'COORD=' + repr(coord) + r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
pubraw=(D/'knowledge/publication.json').read_bytes();pub=json.loads(pubraw)
raw=(D/'knowledge/latest_handoff.md').read_bytes();sha=hashlib.sha256(raw).hexdigest()
assert pub['documents'][0]['sha256']==sha
text=raw.decode();header=text.splitlines()[0];meta=json.loads(header[len('<!-- quant-handoff '):-4])
log=R/'05_logs/cron/research_observer.log'
with log.open('rb') as f:
 start=max(0,log.stat().st_size-262144);f.seek(start);tail=f.read()
t=tail.decode(errors='replace');key='"knowledge_publication":';i=t.rfind(key)
helper,_=json.JSONDecoder().raw_decode(t[i+len(key):].lstrip()) if i>=0 else ({},0)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'publication_revision':pub['revision'],
'document_sha256':sha,'document_bytes':len(raw),'publication_sha256':hashlib.sha256(pubraw).hexdigest(),
'expected_coordination_sha256':COORD,'new_coordination_in_document':COORD in text,
'prepared_successor_visible':'R2 fourteen nonoverlapping exposed events' in text,
'native_helper':helper,'natural_log':{'path':str(log),'tail_sha256':hashlib.sha256(tail).hexdigest(),'tail_start':start},
'natural_receipt_matches':helper.get('revision')==pub['revision'] and helper.get('sha256')==sha and helper.get('readback_verified') is True,
'source_generated_at':meta.get('source_generated_at'),'projection_started_by_this_observer':False}
reg=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
out['delivery_registry']=[r for r in reg['deliveries'] if r.get('delivery_id')=='QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1']
out['native_google']=json.loads((D/'knowledge/native-publication/consumer-state.json').read_bytes())
assert (D/'knowledge/publication.json').read_bytes()==pubraw and (D/'knowledge/latest_handoff.md').read_bytes()==raw
print(json.dumps(out))
'''
deadline = time.monotonic()+720
while True:
    try:
        value = run(code, 90)
        state = json.loads((runtime/'pull-state.json').read_bytes())
        last = json.loads((runtime/'last-run.json').read_bytes())
        raw = entry.read_bytes()
        value['mac'] = {'path':str(entry),'entry_sha256':hashlib.sha256(raw).hexdigest(),
                        'bytes':len(raw),'pull_state':state,'last_run':last,
                        'explicit_pull_in_this_turn':False,
                        'content_matches_pull_state':hashlib.sha256(raw).hexdigest()==state['entry_sha256'],
                        'source_sha_matches_hub':state.get('remote_sha256')==value['document_sha256'],
                        'prepared_successor_visible':'R2 fourteen nonoverlapping exposed events' in raw.decode()}
        value['status'] = 'NATURAL_HUB_AND_MAC_RECEIPTS_MATCH' if all((
            value['new_coordination_in_document'],value['prepared_successor_visible'],value['natural_receipt_matches'],
            value['mac']['content_matches_pull_state'],value['mac']['source_sha_matches_hub'],value['mac']['prepared_successor_visible'])) else 'WAIT_EXISTING_NATURAL_CONSUMER'
    except Exception as exc:
        value={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'OBSERVATION_GAP','error':str(exc)[:400]}
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    save('runtime/receiver-observations/'+stamp+'.json',value)
    print(json.dumps({k:value.get(k) for k in ('at','status','publication_revision','new_coordination_in_document','prepared_successor_visible','natural_receipt_matches')}),flush=True)
    if value['status']=='NATURAL_HUB_AND_MAC_RECEIPTS_MATCH' or time.monotonic()>=deadline:
        save('runtime/post-freeze-receivers.json',value)
        break
    time.sleep(75)
