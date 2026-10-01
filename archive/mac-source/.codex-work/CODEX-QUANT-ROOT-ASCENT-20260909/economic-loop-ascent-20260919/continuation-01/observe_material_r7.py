"""Bounded readback of the existing natural owner; no scheduling or retries."""
import datetime
import json
from context import B, run, save

value=run(r'''
import datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');P='economic-loop-supply-c01-20260919-repair4';T=P+'-idea-02'
directory=R/'11_packages/research_supply'/P/'requests/002'
def file(p):
 raw=p.read_bytes();return {'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'value':json.loads(raw)}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request':None,'decision':None,'publication':None,'tasks':[],'results':[],'evidence_index':[],'raw':[]}
for name in ('request','decision','publication'):
 if (directory/(name+'.json')).is_file():out[name]=file(directory/(name+'.json'))
out['supply']=file(R/'14_ledgers/research_development_supply_state.json')
out['program_state']=file(R/'14_ledgers/research_program_state.json')
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','worker_generation','current_task')}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
out['head']=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
for name in ('tasks','results','evidence_index'):
 rows=c.execute("SELECT payload_json,commit_seq FROM outbox WHERE commit_seq>=4348 AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",(str(R/'14_ledgers'/f'{name}.jsonl'),T)).fetchall()
 if len(rows)>100:raise ValueError('history_bound')
 out[name]=[dict(json.loads(raw),_v8_commit_seq=seq) for raw,seq in rows]
c.close()
seen=set()
for row in out['evidence_index']:
 name=row.get('stored_as')
 if not name or Path(name).name!=name or name in seen:continue
 seen.add(name);p=R/'03_evidence/inbox'/name
 if p.stat().st_size>2097152:raise ValueError('raw_size')
 observed=file(p)
 if observed['sha256']!=row['content_sha256']:raise ValueError('raw_identity')
 out['raw'].append(observed)
if out['request']:
 import sys
 sys.path.insert(0,str(R/'10_scripts'))
 from research_material_projection import request_transport_proof
 out['request_transport_proof']=request_transport_proof(out['request']['value']['task'])
print(json.dumps(out))
''',60)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
path='material-chain/'+stamp+'.json';save(path,value)
research=[r['value'] for r in value['raw'] if r['value'].get('task_type')=='deepseek_harness_real_research']
raw=research[-1] if research else {}
raw=raw.get('evidence',raw)
print(json.dumps({'saved':path,'at':value['at'],'head':value['head'],
 'request':{k:v for k,v in (value['request'] or {}).items() if k!='value'},
 'tasks':[{k:r.get(k) for k in ('timestamp','status','claim_id','_v8_commit_seq')} for r in value['tasks']],
 'results':[{k:r.get(k) for k in ('timestamp','status','summary','_v8_commit_seq')} for r in value['results']],
 'raw_status':raw.get('status_ok'),'failure':raw.get('failure_reason'),
 'abstain':raw.get('model_response',{}).get('abstain'),'usage':raw.get('usage'),
 'decision':(value['decision'] or {}).get('value'),'supply':value['supply']['value'],
 'worker':value['worker'],'request_transport_proof':value.get('request_transport_proof')},ensure_ascii=False,indent=2))
