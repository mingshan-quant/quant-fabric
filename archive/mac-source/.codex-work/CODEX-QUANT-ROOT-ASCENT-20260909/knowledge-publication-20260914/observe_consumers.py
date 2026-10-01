"""Read-only capture of existing natural consumers; never invokes a publisher."""
import datetime
import hashlib
import json
from pathlib import Path
import plistlib
import sys
from context import B, run, save

REMOTE = r'''
from pathlib import Path
import datetime, hashlib, json
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[]}
for p in [D/'knowledge/latest_handoff.md',D/'knowledge/publication.json',
          D/'knowledge/observer-publication-state.json',D/'knowledge/observer-publication-last-run.json',
          D/'knowledge/native-publication/consumer-state.json',
          R/'14_ledgers/research_program_state.json',R/'10_scripts/observer_knowledge_projection.py',
          R/'10_scripts/mission_live_facts.py',R/'10_scripts/qf_knowledge_publication/live_facts.py',
          Path('/etc/cron.d/quant-fabric-research-observer')]:
    if not p.exists():
        out['files'].append({'path':str(p),'status':'ABSENT'});continue
    raw=p.read_bytes();row={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'mtime_ns':p.stat().st_mtime_ns}
    if p.suffix in ('.md','.json') and len(raw)<=131072:row['text']=raw.decode()
    if p.name=='research_program_state.json':
        state=json.loads(raw);row['generated_at']=state.get('generated_at');row['programs']=len(state.get('programs',{}))
    out['files'].append(row)
p=R/'05_logs/cron/research_observer.log'
with p.open('rb') as f:
    f.seek(max(0,p.stat().st_size-262144));tail=f.read()
out['observer_log_tail']={'path':str(p),'file_bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns,
    'tail_sha256':hashlib.sha256(tail).hexdigest(),'tail_bytes':len(tail),
    'text':tail.decode(errors='replace')[-40000:]}
print(json.dumps(out))
'''

def local():
    home=Path.home(); knowledge=B.parent/'knowledge'; rows=[]
    paths=[knowledge/'runtime/last-run.json',knowledge/'runtime/pull-state.json',
           knowledge/'runtime/receiver-control.json',
           home/'Library/LaunchAgents/com.dengmingshan.quant-root-ascent-20260909.knowledge-pull.plist',
           home/'Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md']
    for path in paths:
        if not path.exists():
            rows.append({'path':str(path),'status':'ABSENT_OPTIONAL_RECEIVER_CONTROL' if path.name=='receiver-control.json' else 'ABSENT'})
            continue
        raw=path.read_bytes();row={'path':str(path),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'mtime_ns':path.stat().st_mtime_ns}
        if path.suffix=='.plist':row['configuration']=plistlib.loads(raw)
        else:row['text']=raw.decode()
        rows.append(row)
    return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':rows,'publisher_invoked':False}

if __name__=='__main__':
    label=sys.argv[1];assert label.replace('-','').isalnum()
    obj={'hub':run(REMOTE),'mac':local(),'capture_only':True,'new_scheduler':False}
    path=save('runtime/consumers-'+label+'.json',obj)
    print(json.dumps({'saved':str(path),'hub_at':obj['hub']['at'],'mac_at':obj['mac']['at'],
      'hub':[r for r in obj['hub']['files'] if r['path'].endswith(('publication.json','consumer-state.json'))],
      'mac_last_run':json.loads(obj['mac']['files'][0]['text'])},ensure_ascii=False))
