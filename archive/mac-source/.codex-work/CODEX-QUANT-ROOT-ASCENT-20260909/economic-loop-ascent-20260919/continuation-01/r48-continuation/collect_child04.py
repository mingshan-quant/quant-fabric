"""Read the natural successor's canonical custody without dispatching work."""
import datetime
import json
import sys
from pathlib import Path

W = Path(__file__).resolve().parent
sys.path.insert(0, str(W.parent))
from context import run, save, SSH

SSH.insert(1, "-C")
out = run(r'''
import datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric'); task='economic-loop-c01-governed-r10-child-04-run-02-trial-001'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON')
events=[{'commit':seq,'ledger':path,'record':json.loads(raw)} for seq,path,raw in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=4550 AND payload_json LIKE ? ORDER BY commit_seq,ordinal',('%'+task+'%',))]
c.close(); files={}
for e in events:
 r=e['record']
 if r.get('event')=='evidence_upload' and r.get('stored_as'):
  p=R/'03_evidence/inbox'/r['stored_as']; raw=p.read_bytes()
  assert hashlib.sha256(raw).hexdigest()==r['content_sha256']
  files[str(p)]={'sha256':r['content_sha256'],'bytes':len(raw),'format':'binary'}
  if raw.lstrip().startswith((b'{',b'[')):
   files[str(p)].update({'value':json.loads(raw),'format':'json'})
P=R/'11_packages/research_supply/economic-loop-c01-governed-r10-child-04'
for p in (P/'requests/002').glob('*.json'):
 raw=p.read_bytes(); files[str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':json.loads(raw)}
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':task,'events':events,'files':files,'program':json.loads((R/'14_ledgers/research_program_state.json').read_bytes()),'supply':json.loads((R/'14_ledgers/research_development_supply_state.json').read_bytes())}))
''',90)
name = 'r48-continuation/observations/child04-economic-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json'
save(name,out)
summary={'at':out['at'],'path':name,'events':[{'commit':e['commit'],'ledger':Path(e['ledger']).name,**{k:e['record'].get(k) for k in ('status','timestamp','task_id','result_id')}} for e in out['events']], 'files':[{'path':p,'sha256':v['sha256'],'bytes':v['bytes'],'keys':list(v.get('value',{}))} for p,v in out['files'].items()], 'program':out['program'], 'supply':out['supply']}
print(json.dumps(summary))
