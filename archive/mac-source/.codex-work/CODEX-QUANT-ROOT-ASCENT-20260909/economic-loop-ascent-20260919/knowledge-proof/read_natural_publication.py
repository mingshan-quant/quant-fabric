"""Extract only knowledge objects from a bounded existing observer log tail."""
import json
from read_proof import HERE, context

CODE = r'''
import datetime,hashlib,json,re
from pathlib import Path
R=Path('/opt/quant-fabric');K=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge'
p=R/'05_logs/cron/research_observer.log'
with p.open('rb') as f:
    f.seek(0,2);size=f.tell();start=max(0,size-1000000);f.seek(start);tail=f.read(size-start)
out={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'log':{'path':str(p),'size_at_read':size,'start_byte':start,'bytes_read':len(tail),
            'tail_sha256':hashlib.sha256(tail).hexdigest()},'sections':[],'files':{}}
decoder=json.JSONDecoder()
for match in re.finditer(rb'^  "(knowledge_publication|knowledge_cloud_publication)": ',tail,re.M):
    value,chars=decoder.raw_decode(tail[match.end():].decode('utf-8'))
    raw=tail[match.end():].decode('utf-8')[:chars].encode('utf-8')
    if match.group(1)==b'knowledge_cloud_publication' and value.get('revision')!=569:continue
    out['sections'].append({'key':match.group(1).decode(),'value_start_byte':start+match.end(),
                            'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
                            'raw_text':raw.decode(),'value':value})
assert len(out['sections'])<=20
paths=[Path('/etc/cron.d/quant-fabric-research-observer'),K/'publication.json',K/'latest_handoff.md',
       K/'native-publication/consumer-state.json',K/'native-publication/publication-last-verified.json',
       K/'delivery-checkpoint.json']
for p in paths:
    raw=p.read_bytes();assert len(raw)<=20000
    out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps(out))
'''

if __name__ == "__main__":
    result=context.run(CODE,limit=35)
    with (HERE/'natural-publication-proof.json').open('x') as f:
        json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!='files'},indent=2))
